"""Hedge instruments for 2027 copper sales: pricing (risk-neutral, smile-consistent), payoffs, costs, margin.

All instruments settle monthly against the monthly average price of the segment's pricing reference
(COMEX for U.S. sales, LME for South America / Indonesia) - i.e. average-price swaps / average-price (Asian)
options as banks quote them to producers. Exchange alternative: COMEX HG futures and listed HXE options
(European-equivalent Black-76 cost shown for comparison).

Pricing measure: the 'market_skew' scenario set (risk-neutral, matches IB settlement smile). Premiums are the
discounted expected payoff under that measure (+ bid/ask from IB quotes). Outcomes are then evaluated under every
real-world approach - "a pricing exercise under model inputs, separate from the real-world simulation"
(course notebook, Part II, section 3).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import market as mk
from .exposure import MONTHS, SEG, PRICE_BASIS, hedge_base
from .facts import add

# --- cost assumptions (registered) -------------------------------------------------------------------------
COST = dict(
    swap_spread_cents=0.5,         # bank bid/offer on average-price swaps, cents/lb (OTC, large size)
    fut_half_tick_cents=0.025,     # COMEX HG half-spread ~ 1/2 tick (0.05 c) + fees
    fut_fee_per_contract=2.5,      # USD per contract per side (exchange + clearing + broker)
    im_rate=0.065,                 # initial margin ~6.5% of notional (SPAN-like 99%/2-day estimate, see report)
    otc_threshold_bn=1.0,          # unsecured CSA threshold across bank counterparties (USD bn)
    option_half_spread=None,       # taken from IB quotes by moneyness bucket (market.option_spread_table)
)
for k, v in COST.items():
    if v is not None:
        add(f"cost_{k}", v, "-", "assumption", "own (hedges.py)",
            {"im_rate": "est.: 2.33 sd x sqrt(2/252) x 27% vol x ~1.15 add-on; CME publishes exact SPAN margins",
             "swap_spread_cents": "large producer hedges are executed OTC; banks charge credit/capital + spread"}.get(k, ""))

CONTRACT_LBS = 25_000.0


@dataclass
class Strategy:
    key: str
    label: str
    kind: str                       # none | swap | futures | put | putspread | collar | seagull
    k1: float = 1.0                 # strike (or upper strike) as share of forward
    k2: float | None = None         # lower strike (put spread / seagull)
    reference: str = "matched"      # matched (COMEX for US, LME for SA/ID) | comex (all on COMEX)
    note: str = ""


STRATEGIES = [
    Strategy("unhedged", "Unhedged", "none"),
    Strategy("swap", "Average-price swaps (matched COMEX/LME)", "swap"),
    Strategy("futures_comex", "COMEX futures for all volumes (basis risk on LME sales)", "futures", reference="comex"),
    Strategy("put_atm", "Bought puts, K = forward (ATM)", "put", 1.00),
    Strategy("put_90", "Bought puts, K = 90% forward", "put", 0.90),
    Strategy("put_80", "Bought puts, K = 80% forward", "put", 0.80),
    Strategy("put_70", "Tail puts, K = 70% forward", "put", 0.70),
    Strategy("ps_90_70", "Put spread 90/70", "putspread", 0.90, 0.70),
    Strategy("collar_90", "Zero-cost collar, put 90% / call solved", "collar", 0.90),
    Strategy("collar_80", "Zero-cost collar, put 80% / call solved", "collar", 0.80),
    Strategy("seagull_90_70", "Seagull 90/70 put spread + call solved (zero cost)", "seagull", 0.90, 0.70),
]
S_BY_KEY = {s.key: s for s in STRATEGIES}


def payment_dfs() -> np.ndarray:
    """Discount factor (UST zero curve) to each month's settlement (~5 days after month end)."""
    curve, _ = mk.ust_curve()
    t = np.array([((m.to_timestamp(how="end") + pd.Timedelta(days=5)).date() - mk.ASOF).days / 365 for m in MONTHS])
    return curve.df(t)


def _ref_avg(sc, ref: str) -> np.ndarray:
    return sc.comex_avg if ref == "COMEX" else sc.lme_avg


def option_half_spread(moneyness: float) -> float:
    t = mk.option_spread_table()
    edges = [0, 0.75, 0.85, 0.95, 1.05, 1.15, 1.3, 9]
    i = int(np.clip(np.searchsorted(edges, moneyness) - 1, 0, len(t) - 1))
    return float(t["half_spread_rel_median"].iloc[i])


class Pricer:
    """Risk-neutral prices of monthly average-price options/swaps from the smile-consistent scenario set."""

    def __init__(self, q_scen):
        self.q = q_scen
        self.df = payment_dfs()
        self.F = q_scen.F0
        self._cache: dict = {}

    def put(self, k: float, ref: str = "COMEX") -> np.ndarray:            # $/lb per month, PV
        key = ("P", round(k, 4), ref)
        if key not in self._cache:
            S = _ref_avg(self.q, ref)
            self._cache[key] = (np.maximum(k * self.F[None, :] - S, 0).mean(axis=0)) * self.df
        return self._cache[key]

    def call(self, k: float, ref: str = "COMEX") -> np.ndarray:
        key = ("C", round(k, 4), ref)
        if key not in self._cache:
            S = _ref_avg(self.q, ref)
            self._cache[key] = (np.maximum(S - k * self.F[None, :], 0).mean(axis=0)) * self.df
        return self._cache[key]

    def solve_call(self, target: np.ndarray, ref: str = "COMEX") -> np.ndarray:
        """Per month: call strike (share of F) whose premium equals target premium (zero-cost)."""
        S = _ref_avg(self.q, ref)
        out = np.empty(12)
        for m in range(12):
            lo, hi = 1.0, 3.0
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                c = np.maximum(S[:, m] - mid * self.F[m], 0).mean() * self.df[m]
                lo, hi = (mid, hi) if c > target[m] else (lo, mid)
            out[m] = 0.5 * (lo + hi)
        return out

    def listed_european_put(self, k: float) -> np.ndarray:
        """Cost of the exchange alternative: HXE put on month m's future expiring ~ end of month m-1 (Black-76, smile)."""
        out = np.empty(12)
        curve, _ = mk.ust_curve()
        for m, mo in enumerate(MONTHS):
            T = ((mo.to_timestamp(how="start") - pd.Timedelta(days=4)).date() - mk.ASOF).days / 365
            iv = mk.implied_vol(k, T)
            out[m] = float(mk.black76(self.F[m], k * self.F[m], T, iv, float(curve.df(T)), False))
        return out


@dataclass
class HedgeResult:
    strategy: Strategy
    ratio: float
    base: str
    payoff: dict                        # seg -> (n,12) pre-tax settlement cash ($m), excluding upfront premium
    premium: dict                       # seg -> upfront premium + costs paid at inception ($m, positive = paid)
    volume: dict                        # seg -> (12,) hedged Mlbs per month
    strikes: dict = field(default_factory=dict)
    margin_peak: np.ndarray | None = None      # (n,) peak cumulative variation margin outflow ($m), futures only
    im: float = 0.0                             # initial margin at inception ($m)
    collateral_peak: np.ndarray | None = None   # (n,) OTC collateral need above threshold ($m)

    @property
    def total_premium(self) -> float:
        return float(sum(self.premium.values()))

    @property
    def total_volume(self) -> float:
        return float(sum(v.sum() for v in self.volume.values()))


def build(sc, strat: Strategy, ratio: float, pricer: Pricer, base: str = "secure") -> HedgeResult:
    """Hedge payoffs for scenario set `sc` (any approach)."""
    vol_base = hedge_base(base)
    payoff, prem, vols, strikes = {}, {}, {}, {}
    F = sc.F0
    zero = np.zeros((sc.n, 12))
    for s in SEG:
        V = vol_base[s].values * ratio                           # Mlbs per month
        vols[s] = V
        ref = PRICE_BASIS[s] if strat.reference == "matched" else "COMEX"
        S_settle = _ref_avg(sc, ref)                              # what the hedge settles on
        k = strat.kind
        if k == "none" or ratio == 0:
            payoff[s], prem[s] = zero.copy(), 0.0
            continue
        if k in ("swap", "futures"):
            fwd = F if ref == "COMEX" else F                       # assumption: LME forward = COMEX forward (exp. basis 0)
            payoff[s] = (fwd[None, :] - S_settle) * V[None, :]
            if k == "swap":
                prem[s] = float((COST["swap_spread_cents"] / 100 * V * pricer.df).sum())
            else:
                ncon = V * 1e6 / CONTRACT_LBS
                prem[s] = float((COST["fut_half_tick_cents"] / 100 * V + 2 * COST["fut_fee_per_contract"] * ncon / 1e6).sum())
            strikes[s] = fwd
            continue
        P1 = pricer.put(strat.k1, ref)
        if k == "put":
            pay = np.maximum(strat.k1 * F[None, :] - S_settle, 0)
            cost = P1 * (1 + option_half_spread(strat.k1))
            strikes[s] = {"put": strat.k1 * F}
        elif k == "putspread":
            P2 = pricer.put(strat.k2, ref)
            pay = np.maximum(strat.k1 * F[None, :] - S_settle, 0) - np.maximum(strat.k2 * F[None, :] - S_settle, 0)
            cost = P1 * (1 + option_half_spread(strat.k1)) - P2 * (1 - option_half_spread(strat.k2))
            strikes[s] = {"put_long": strat.k1 * F, "put_short": strat.k2 * F}
        elif k == "collar":
            kc = pricer.solve_call(P1, ref)
            pay = np.maximum(strat.k1 * F[None, :] - S_settle, 0) - np.maximum(S_settle - kc[None, :] * F[None, :], 0)
            cost = P1 * option_half_spread(strat.k1) + pricer.call(float(np.median(kc)), ref) * option_half_spread(float(np.median(kc)))
            strikes[s] = {"put": strat.k1 * F, "call": kc * F, "call_pct": kc}
        elif k == "seagull":
            P2 = pricer.put(strat.k2, ref)
            kc = pricer.solve_call(P1 - P2, ref)
            pay = (np.maximum(strat.k1 * F[None, :] - S_settle, 0) - np.maximum(strat.k2 * F[None, :] - S_settle, 0)
                   - np.maximum(S_settle - kc[None, :] * F[None, :], 0))
            cost = (P1 * option_half_spread(strat.k1) + P2 * option_half_spread(strat.k2)
                    + pricer.call(float(np.median(kc)), ref) * option_half_spread(float(np.median(kc))))
            strikes[s] = {"put_long": strat.k1 * F, "put_short": strat.k2 * F, "call": kc * F, "call_pct": kc}
        else:
            raise ValueError(k)
        payoff[s] = pay * V[None, :]
        prem[s] = float((cost * V).sum())
    res = HedgeResult(strat, ratio, base, payoff, prem, vols, strikes)
    if strat.kind in ("futures", "swap") and ratio > 0:
        res.margin_peak, res.im = variation_margin(sc, vols)
        if strat.kind == "swap":                                   # OTC: collateral only above CSA threshold
            res.collateral_peak = np.maximum(res.margin_peak - COST["otc_threshold_bn"] * 1000, 0)
            res.im = 0.0
    if strat.kind in ("collar", "seagull") and ratio > 0:
        res.collateral_peak = short_call_exposure(sc, res)
    return res


def variation_margin(sc, vols: dict) -> tuple[np.ndarray, float]:
    """Peak cumulative variation-margin outflow (short futures) over the 2027 path, $m; initial margin $m."""
    V = sum(vols[s] for s in SEG)                                  # Mlbs per month
    D = len(sc.dates)
    days_in = np.array([(sc.month_idx == m).sum() for m in range(12)])
    open_frac = np.ones((D, 12))
    for m in range(12):
        idx = np.where(sc.month_idx == m)[0]
        after = np.arange(D) > idx[-1]
        open_frac[after, m] = 0.0
        open_frac[idx, m] = 1 - (np.arange(len(idx)) + 1) / days_in[m]
    open_vol = open_frac @ (V * sc.F0)                             # $m per unit of exp(Y)
    E = np.exp(sc.Y.astype(np.float64))
    dE = np.diff(np.concatenate([np.ones((sc.n, 1)), E], axis=1), axis=1)
    held = np.concatenate([[open_vol[0]], open_vol[:-1]])          # position held over each day's move
    cum = np.cumsum(dE * held[None, :], axis=1)                    # + = margin paid by FCX (price up)
    peak = np.maximum(cum.max(axis=1), 0)
    im = COST["im_rate"] * float((V * sc.F0).sum())
    return peak, im


def short_call_exposure(sc, res: HedgeResult) -> np.ndarray:
    """Lower-bound proxy for collateral on the short-call legs: peak intrinsic value of the sold calls above the CSA
    threshold ($m). (Full MTM would add time value.)"""
    E = np.exp(sc.Y.astype(np.float64))
    peak = np.zeros(sc.n)
    for s in SEG:
        kc = res.strikes[s].get("call_pct") if isinstance(res.strikes.get(s), dict) else None
        if kc is None:
            continue
        intr = np.zeros(sc.n)
        for m in range(12):
            before = np.where((sc.month_idx < m) | (sc.month_idx == -1))[0]
            if len(before) == 0:
                continue
            mx = E[:, before].max(axis=1)
            intr += np.maximum(mx - kc[m], 0) * sc.F0[m] * res.volume[s][m]
        peak = np.maximum(peak, intr)
    return np.maximum(peak - COST["otc_threshold_bn"] * 1000, 0)


def pricing_table(pricer: Pricer) -> pd.DataFrame:
    """Premium per lb and in $m for a 1,000 Mlbs annual programme, per structure (COMEX reference)."""
    w = hedge_base("total")[SEG].sum(axis=1).values
    w = w / w.sum()
    rows = []
    for s in STRATEGIES[3:]:
        if s.kind == "put":
            p = pricer.put(s.k1)
            rows.append({"structure": s.label, "avg_cents_per_lb": float((p * w).sum() * 100),
                         "pct_of_forward": float((p * w).sum() / (pricer.F * w).sum()),
                         "listed_european_cents": float((pricer.listed_european_put(s.k1) * w).sum() * 100),
                         "bid_ask_cost_cents": float((p * w).sum() * 100 * option_half_spread(s.k1)),
                         "cost_1000mlbs_musd": float((p * w).sum() * 1000)})
        elif s.kind == "putspread":
            p = pricer.put(s.k1) - pricer.put(s.k2)
            rows.append({"structure": s.label, "avg_cents_per_lb": float((p * w).sum() * 100),
                         "pct_of_forward": float((p * w).sum() / (pricer.F * w).sum()),
                         "listed_european_cents": float(((pricer.listed_european_put(s.k1) - pricer.listed_european_put(s.k2)) * w).sum() * 100),
                         "bid_ask_cost_cents": float((pricer.put(s.k1) * option_half_spread(s.k1) + pricer.put(s.k2) * option_half_spread(s.k2)) @ w * 100),
                         "cost_1000mlbs_musd": float((p * w).sum() * 1000)})
        elif s.kind in ("collar", "seagull"):
            target = pricer.put(s.k1) - (pricer.put(s.k2) if s.k2 else 0)
            kc = pricer.solve_call(target)
            rows.append({"structure": s.label, "avg_cents_per_lb": 0.0, "pct_of_forward": 0.0,
                         "call_strike_pct_avg": float((kc * w).sum()),
                         "call_strike_usd_avg": float((kc * pricer.F * w).sum()),
                         "listed_european_cents": None,
                         "bid_ask_cost_cents": None, "cost_1000mlbs_musd": 0.0})
    return pd.DataFrame(rows)

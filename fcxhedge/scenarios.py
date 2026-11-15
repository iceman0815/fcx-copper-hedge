"""Concentration-risk and market event library, replayed on 2027.

Market legs are HISTORICAL REPLAYS: the actual 12-month paths (log change vs. the start date) of COMEX copper,
gold, WTI and FX after each event are applied to today's 2027 forwards (data: Yahoo/LME, 2000-2026).
Company legs (volumes, idle costs, insurance, duties) are calibrated to FCX's own disclosures where available
(10-K FY2025, Q3-2026 release) and otherwise ASSUMPTIONS (flagged in the table).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import market as mk
from . import firm, hedges as hg
from .exposure import MONTHS, SEG, monthly_plan
from .prices import forwards_2027, trading_days, _month_index


@dataclass
class Event:
    key: str
    name: str
    kind: str                         # demand | supply-own | regulatory | basis | combined | upside
    start: str | None                 # replay start date (None = synthetic)
    story: str
    vol: dict = field(default_factory=dict)          # seg -> (12,) volume multipliers
    extra_cost_bn: float = 0.0
    insurance_bn: float = 0.0
    gold_duty: float = 0.0            # share of PTFI gold revenue lost (export duty)
    cu_override: np.ndarray | None = None            # (12,) multipliers vs forward (synthetic)
    basis_override: np.ndarray | None = None         # (12,) COMEX premium over LME (log)
    spread_bp: float = 0.0
    source: str = ""


def _replay(start: str, months: int = 12) -> dict:
    """Monthly average multipliers vs. the start-date level for the 12 months after `start` (historical)."""
    h = mk.history()
    s = pd.Timestamp(start)
    cols = {"comex": "comex", "gold": "gold", "wti": "wti", "usd_idr": "usd_idr", "usd_pen": "usd_pen",
            "usd_clp": "usd_clp", "aud_usd": "aud_usd", "eur_usd": "eur_usd", "lme": "lme_cash"}
    out = {}
    for k, c in cols.items():
        x = h[c].dropna()
        if x.empty or x.index[0] > s:
            out[k] = np.ones(months)
            continue
        base = float(x.loc[:s].iloc[-1])
        m = x.loc[s: s + pd.DateOffset(months=months)].resample("MS").mean().iloc[:months] / base
        v = m.values
        if len(v) < months:
            v = np.concatenate([v, np.full(months - len(v), v[-1] if len(v) else 1.0)])
        out[k] = v
    return out


def _ones():
    return np.ones(12)


def library() -> list[Event]:
    ramp = lambda m0, depth, n: np.array([1 - depth if m0 <= i < m0 + n else 1.0 for i in range(12)])
    ev = [
        Event("gfc", "Global financial crisis (from Jul-2008)", "demand", "2008-07-01",
              "Demand collapse: COMEX -65% peak to trough within 6 months; FCX cut dividend, capex and issued equity.",
              source="replay HG=F/GC=F/CL=F/FX; volumes unchanged"),
        Event("euro_2011", "Euro crisis / China slowdown (from Aug-2011)", "demand", "2011-08-01",
              "Copper -25% in two months; EM currencies weaken (natural cost hedge).", source="replay"),
        Event("rout_2015", "Commodity rout (from May-2015)", "demand", "2015-05-01",
              "China slowdown, strong USD; copper -30% over 8 months; FCX sold assets and issued equity in 2015/16.",
              source="replay"),
        Event("covid", "COVID shock (from mid-Jan-2020)", "combined", "2020-01-15",
              "Copper -25% in 2 months then V-shaped recovery; Cerro Verde ran at reduced rates (Peru lockdown).",
              vol={"SA": ramp(2, 0.30, 2)}, source="replay; SA -30% for 2 months = assumption based on 2020 disclosures"),
        Event("lockdown_2022", "Rate shock / China lockdowns (from Mar-2022)", "demand", "2022-03-07",
              "Copper -30% from record into July 2022 as central banks hiked.", source="replay"),
        Event("mudrush_2025", "Grasberg outage repeat (2025 mud-rush analogue)", "supply-own", "2025-09-05",
              "PTFI loses ~50% of 2027 volume for 6 months, then ramps; copper RISES (supply shock) - wrong-way risk.",
              vol={"ID": np.array([1, 1, 0.3, 0.3, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.9, 0.95])},
              extra_cost_bn=0.8, insurance_bn=0.5,
              source="replay of Sep-2025 market; 2025: ID output 1,015 vs 1,800 Mlbs plan, idle costs $743m (10-K), "
                     "insurance $1.0bn cap after $0.5bn deductible ($0.7bn settled 2026)"),
        Event("indo_export", "Indonesia export halt + gold export duty (2014/2017 type)", "regulatory", None,
              "Exports halted for 5 months (as Jan-Jul 2014, Jan-Apr 2017); 10% duty on refined gold (current dispute).",
              vol={"ID": ramp(0, 0.6, 5) * np.array([1] * 5 + [1.1, 1.15, 1.15, 1.1, 1, 1, 1])},
              gold_duty=0.10, cu_override=np.full(12, 1.02),
              source="history of PTFI export halts; Q3-2026 release p.4 (10% duty conflict with IUPK)"),
        Event("peru", "Peru unrest (2022/23 type)", "supply-own", None,
              "Road blockades / protests cut Cerro Verde supplies for 3 months.",
              vol={"SA": ramp(1, 0.25, 3)}, cu_override=np.full(12, 1.0), source="assumption"),
        Event("tariff_2025", "COMEX tariff premium spike and collapse (Jul-2025 replay)", "basis", "2025-03-03",
              "COMEX rose to ~30% over LME as traders front-ran a US tariff, then fell 20% in one day (30-31 Jul 2025) "
              "when refined copper was exempted.", source="replay HG=F vs LME cash"),
        Event("tariff_on", "US imposes the 15% refined-copper tariff from Jan-2027", "basis", None,
              "COMEX re-prices ~14% above LME for all of 2027 while LME is unchanged (10-K: 15% from Jan-2027 under "
              "reassessment). Hedging LME-priced sales with COMEX futures then loses the premium.",
              cu_override=np.full(12, 1.14), basis_override=np.full(12, np.log(1.14)),
              source="synthetic; magnitude = tariff less ~1pt arbitrage cost (2025 premium peaked ~30%)"),
        Event("storm_down", "Perfect storm: demand crash + Grasberg outage + credit stress", "combined", "2008-07-01",
              "GFC market replay combined with the PTFI outage legs and BBB->BB spread widening (+300 bp).",
              vol={"ID": np.array([1, 1, 0.3, 0.3, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.9, 0.95])},
              extra_cost_bn=0.8, insurance_bn=0.5, spread_bp=300, source="combination (assumption)"),
        Event("storm_up", "Supply storm: Grasberg outage while copper rallies +30%", "combined", None,
              "Own-supply loss coincides with a tight market: copper +30% over the year - worst case for linear hedges.",
              vol={"ID": np.array([1, 1, 0.3, 0.3, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.9, 0.95])},
              extra_cost_bn=0.8, insurance_bn=0.5, cu_override=np.linspace(1.05, 1.30, 12), source="synthetic"),
        Event("bull_2020", "Bull market replay (from May-2020)", "upside", "2020-05-01",
              "Copper +80% within 12 months (stimulus, EV demand): opportunity cost and margin calls for hedgers.",
              source="replay"),
    ]
    return ev


def materialise(e: Event):
    """Build a 1-path scenario object for the firm model and a daily copper path for margin."""
    F0 = forwards_2027()
    rp = _replay(e.start) if e.start else {k: _ones() for k in
                                           ("comex", "gold", "wti", "usd_idr", "usd_pen", "usd_clp", "aud_usd", "eur_usd", "lme")}
    cu = rp["comex"] if e.cu_override is None else e.cu_override
    s = firm._flat_scen(6.5)
    s.comex_avg = (F0 * cu)[None, :]
    if e.basis_override is not None:
        basis = e.basis_override
    elif e.key == "tariff_2025":                   # the event IS the COMEX-LME basis: replay both legs
        basis = np.log(rp["comex"] / rp["lme"])
    else:                                          # other replays: basis noise of the past is irrelevant for 2027
        basis = np.zeros(12)
    s.lme_avg = s.comex_avg * np.exp(-basis)[None, :]
    lv = {"gold": 4000.0, "wti": 1.0}
    s.gold_avg = (lv["gold"] * rp["gold"])[None, :] * (1 - e.gold_duty)
    s.moly_avg = (32.0 * cu)[None, :]
    s.wti_avg = rp["wti"][None, :]
    s.fx = {"usd_idr": (1 / rp["usd_idr"])[None, :], "usd_pen": (1 / rp["usd_pen"])[None, :],
            "usd_clp": (1 / rp["usd_clp"])[None, :], "aud_usd": rp["aud_usd"][None, :], "eur_usd": rp["eur_usd"][None, :]}
    s.vol = {k: np.asarray(e.vol.get(k, np.ones(12)), float)[None, :] for k in SEG}
    s.meta = {"levels": {"wti": 1.0}}
    # daily path for margin: piecewise-linear in log through the monthly multipliers
    dates = trading_days()
    midx = _month_index(dates)
    s.dates, s.month_idx, s.F0 = dates, midx, F0
    anchors_t = [0] + [int(np.where(midx == m)[0].mean()) for m in range(12)]
    anchors_y = [0.0] + list(np.log(cu))
    s.Y = np.interp(np.arange(len(dates)), anchors_t, anchors_y)[None, :].astype(np.float32)
    return s


def run_events(pricer, strategies: list[str], ratio: float = 0.5, base: str = "secure") -> pd.DataFrame:
    rows = []
    for e in library():
        sc = materialise(e)
        b = firm.run(sc)
        ex = -(e.extra_cost_bn - e.insurance_bn)
        for key in ["unhedged"] + strategies:
            st = hg.S_BY_KEY[key]
            h = hg.build(sc, st, 0.0 if key == "unhedged" else ratio, pricer, base)
            o = firm.run(sc, h)
            ocf = float(o["ocf"][0]) + ex * 0.7
            acf = float(o["acf"][0]) + ex * 0.7
            nd = float(o["nd_end"][0]) - ex * 0.7
            rows.append({"event": e.key, "name": e.name, "kind": e.kind, "strategy": key,
                         "cu_avg_2027": float(sc.comex_avg.mean()), "cu_min_month": float(sc.comex_avg.min()),
                         "lme_avg_2027": float(sc.lme_avg.mean()),
                         "cu_volume": float(o["cu_volume"][0]), "ebitda": float(o["ebitda"][0]) + ex,
                         "ocf": ocf, "acf": acf, "nd_end": nd, "sh_returns": float(o["sh_returns"][0]),
                         "hedge_pretax": float(o["hedge_pretax"][0]),
                         "margin_peak": float(h.margin_peak[0]) if h.margin_peak is not None else 0.0,
                         "spread_bp": e.spread_bp, "story": e.story, "source": e.source})
    df = pd.DataFrame(rows)
    base_ocf = df[df.strategy == "unhedged"].set_index("event")["ocf"]
    df["delta_ocf_vs_unhedged"] = df.apply(lambda r: r["ocf"] - base_ocf[r["event"]], axis=1)
    return df

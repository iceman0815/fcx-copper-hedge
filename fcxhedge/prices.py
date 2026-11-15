"""Joint 2027 scenario generator with competing price models.

Common structure (all approaches):
  * Copper: one common log-factor Y_t moves the whole COMEX curve, F_m(t) = F_m(0) * exp(Y_t)  (single-factor curve).
    Realised monthly COMEX average for month m = mean of F_m(t) over the trading days of month m.
  * LME = COMEX * exp(-b_t); basis b_t is an Ornstein-Uhlenbeck process fitted on 2008-2024 daily data, plus a
    tariff-regime jump (assumption) - see 'basis' parameters.
  * Gold, WTI, FX (IDR, PEN, CLP, AUD, EUR), molybdenum: correlated factors (zero drift).
  * Volumes: segment shocks + PTFI outage jump; an outage lifts copper (supply shock, calibrated to Sep-2025).

Approaches (copper/joint return generator):
  market       risk-neutral, Gaussian, ATM implied-vol term structure (IB settlements)       -> pricing measure
  market_skew  as 'market' but each month's marginal mapped onto the SABR smile (fat left tail priced by the market)
  hist_gbm     Gaussian, 26-year realised vol (2000-2026), zero drift
  ewma         Gaussian, current EWMA(0.94) vol
  garch        GARCH(1,1) with Student-t innovations, fitted 2000-2026, starts at today's conditional vol
  bootstrap    stationary block bootstrap of joint daily returns 2000-2026 (demeaned); weighting views of the
               history: equal / half-life 10y / 5y / ex-crises / similar-vol regime
Zero drift everywhere (unbiased-futures hypothesis); a drift sensitivity is reported separately.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.stats import norm

from . import market as mk
from .exposure import MONTHS, SEG
from .facts import add

FACTORS = ["gold", "wti", "usd_idr", "usd_pen", "usd_clp", "aud_usd", "eur_usd"]

# --- registered assumptions ---------------------------------------------------------------------------------
P = dict(
    moly_vol=0.35, moly_corr=0.50,
    vol_sd={"US": 0.04, "SA": 0.05, "ID": 0.08},                 # annual volume uncertainty (1 sd)
    peru_p=0.10, peru_hit=0.08,                                  # SA disruption: prob / share of annual volume lost
    id_outage_p=0.08, id_outage_sev=(0.20, 0.60),                # PTFI outage: prob p.a., share of remaining volume
    supply_elasticity=6.0,                                       # +6% copper per 1% of world mine supply lost
    world_supply_mlbs=50_700.0,                                  # ~23 Mt
    tariff_p=0.10, tariff_basis=0.10,                            # prob. of a tariff regime in 2027 / COMEX premium
    block=20,                                                    # mean block length (days) in the bootstrap
)
for k, v in P.items():
    add(f"sim_{k}", str(v), "-", "assumption", "own (prices.py)",
        {"moly_vol": "no free daily moly series; Platts dealer oxide is subscription",
         "supply_elasticity": "Sep-2025 mud rush: COMEX +11-13% within a month (Yahoo HG=F) for ~1-1.5% of world supply",
         "tariff_p": "10-K: refined-copper tariff 15% from Jan-2027 under reassessment; 2025 premium avg 7%, peak ~30%",
         "id_outage_p": "PTFI disruptions 2011 strike, 2013 Big Gossan, 2014/2017 export halts, 2025 mud rush"}.get(k, ""))


def trading_days(start=dt.date(2026, 11, 12), end=dt.date(2027, 12, 31)) -> pd.DatetimeIndex:
    return pd.bdate_range(start, end)


@dataclass
class Scen:
    name: str
    n: int
    dates: pd.DatetimeIndex
    month_idx: np.ndarray                 # per day: 0..11 for 2027 months, -1 for 2026 days
    F0: np.ndarray                        # (12,) COMEX forwards for 2027 months
    Y: np.ndarray                         # (n, D) common copper log-factor (float32)
    comex_avg: np.ndarray                 # (n, 12)
    lme_avg: np.ndarray                   # (n, 12)
    gold_avg: np.ndarray                  # (n, 12) $/oz
    moly_avg: np.ndarray                  # (n, 12) $/lb
    wti_avg: np.ndarray                   # (n, 12) $/bbl
    fx: dict                              # name -> (n,12) ratio of USD per local currency vs today (>1 = local stronger)
    vol: dict                             # seg -> (n,12) multiplier on planned monthly volume
    outage: np.ndarray                    # (n,) bool, PTFI outage in 2027
    meta: dict = field(default_factory=dict)

    def summary(self) -> dict:
        a = self.comex_avg.mean(axis=1)                       # 2027 average COMEX price per path
        q = np.quantile(a, [0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99])
        return {"approach": self.name, "mean": float(a.mean()), "sd": float(a.std()),
                **{f"q{int(p * 100):02d}": float(v) for p, v in zip([0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99], q)},
                "p_below_5": float((a < 5).mean()), "p_below_4": float((a < 4).mean()),
                "p_above_8": float((a > 8).mean()), "vol_dec": float(np.log(self.comex_avg[:, -1] / self.F0[-1]).std())}


# ----------------------------------------------------------------------------------------------- calibration
def forwards_2027() -> np.ndarray:
    return np.array([mk.forward_for_month(m) for m in MONTHS])


def atm_daily_vols(dates: pd.DatetimeIndex) -> np.ndarray:
    """Daily vol per step such that cumulative variance matches the ATM implied total variance curve."""
    T = np.array([(d.date() - mk.ASOF).days / 365 for d in dates])
    tv = np.array([mk.implied_vol(1.0, t) ** 2 * t for t in T])
    inc = np.diff(np.concatenate([[0.0], tv]))
    return np.sqrt(np.maximum(inc, 1e-10))


def weekly_corr(start="2016-01-01") -> pd.DataFrame:
    h = mk.history()[["comex"] + FACTORS].loc[start:]
    w = np.log(h.resample("W-FRI").last()).diff().dropna()
    return w.corr()


def factor_vols(start="2021-11-01") -> dict:
    h = mk.history()
    out = {}
    for f in FACTORS:
        r = mk.clean_returns(h[f].loc[start:])
        out[f] = float(r.std() * math.sqrt(252))
    # gold: use COMEX gold option ATM IV where available (IB, near expiries)
    try:
        g = pd.read_csv(mk.IB / "options_GC.csv")
        g = g[(g["strike"] / g["und_close"]).between(0.97, 1.03)]
        out["gold_iv"] = float(g["model_iv"].median())
    except Exception:  # noqa: BLE001
        pass
    return out


def basis_params(start="2008-01-01", end="2024-12-31") -> dict:
    b = mk.comex_lme_basis()["basis"].loc[start:end]
    x, y = b.values[:-1], b.values[1:]
    phi, c = np.polyfit(x, y, 1)
    resid = y - (phi * x + c)
    kappa = -math.log(max(min(phi, 0.9999), 1e-4)) * 252
    return {"kappa": kappa, "mu": c / (1 - phi), "sigma_daily": float(resid.std()), "phi": float(phi),
            "b0": float(mk.comex_lme_basis()["basis"].iloc[-1])}


def spot_levels() -> dict:
    h = mk.history()
    last = h.ffill().iloc[-1]
    return {f: float(last[f]) for f in FACTORS}


# ----------------------------------------------------------------------------------------------- generators
def _month_index(dates: pd.DatetimeIndex) -> np.ndarray:
    idx = np.full(len(dates), -1, dtype=int)
    for i, m in enumerate(MONTHS):
        idx[(dates.year == m.year) & (dates.month == m.month)] = i
    return idx


def _monthly_mean(X: np.ndarray, month_idx: np.ndarray) -> np.ndarray:
    out = np.empty((X.shape[0], 12), dtype=np.float64)
    for m in range(12):
        out[:, m] = X[:, month_idx == m].mean(axis=1)
    return out


def _gaussian_joint(n, D, rng, cu_vol_daily: np.ndarray, corr: pd.DataFrame, vols: dict):
    """Correlated daily Gaussian shocks for copper + FACTORS (+ moly). Returns dict of (n,D) log-return arrays."""
    names = ["comex"] + FACTORS
    C = corr.loc[names, names].values
    L = np.linalg.cholesky(C + 1e-10 * np.eye(len(names)))
    out = {}
    Z = rng.standard_normal((n, D, len(names))).astype(np.float32) @ L.T.astype(np.float32)
    out["comex"] = Z[:, :, 0] * cu_vol_daily[None, :].astype(np.float32)
    for j, f in enumerate(FACTORS, start=1):
        v = vols.get("gold_iv", vols["gold"]) if f == "gold" else vols[f]
        out[f] = Z[:, :, j] * np.float32(v / math.sqrt(252))
    zc = Z[:, :, 0]
    zm = (P["moly_corr"] * zc + math.sqrt(1 - P["moly_corr"] ** 2) * rng.standard_normal((n, D)).astype(np.float32))
    out["moly"] = zm * np.float32(P["moly_vol"] / math.sqrt(252))
    return out


def _garch_copper(n, D, rng, zg: np.ndarray):
    """GARCH(1,1)-t on daily copper returns. Innovations: Student-t via a Gaussian copula on the correlated
    Gaussian copper shock zg (keeps the cross-factor rank correlation, adds fat tails and vol clustering)."""
    from arch import arch_model
    from scipy.stats import t as student_t
    r = mk.clean_returns(mk.history()["comex"]) * 100
    res = arch_model(r, mean="Zero", vol="GARCH", p=1, q=1, dist="t").fit(disp="off")
    om, al, be, nu = (float(res.params[k]) for k in ("omega", "alpha[1]", "beta[1]", "nu"))
    s2 = float(res.conditional_volatility.iloc[-1] ** 2)
    z = student_t.ppf(np.clip(norm.cdf(zg), 1e-12, 1 - 1e-12), nu) / math.sqrt(nu / (nu - 2))
    out = np.empty((n, D), dtype=np.float32)
    var = np.full(n, s2)
    for t in range(D):
        eps = np.sqrt(var) * z[:, t]
        out[:, t] = eps / 100
        var = om + al * eps ** 2 + be * var
    meta = {"omega": om, "alpha": al, "beta": be, "nu": nu, "cond_vol_now": math.sqrt(s2 * 252) / 100,
            "uncond_vol": math.sqrt(om / max(1 - al - be, 1e-6) * 252) / 100,
            "mean_ann_vol_sim": float(out.std() * math.sqrt(252))}
    return out, meta


def _bootstrap_joint(n, D, rng, view: str = "equal"):
    h = mk.history()[["comex"] + FACTORS].loc["2000-09-01":].ffill()
    R = np.log(h).diff().dropna()
    R = R[(R["comex"].abs() < 0.25)]
    for c in R.columns:                                           # FX/data glitches
        R.loc[R[c].abs() > 0.25, c] = 0.0
    R = R - R.mean()                                              # zero drift
    dates = R.index
    T = len(R)
    w = np.ones(T)
    years_ago = np.asarray((dates[-1] - dates).days, dtype=float) / 365.25
    if view == "hl10":
        w = 0.5 ** (years_ago / 10)
    elif view == "hl5":
        w = 0.5 ** (years_ago / 5)
    elif view == "ex_crises":
        bad = np.asarray(((dates >= "2008-07-01") & (dates <= "2009-06-30")) | ((dates >= "2020-02-01") & (dates <= "2020-06-30")))
        w = np.where(bad, 0.0, 1.0)
    elif view == "similar_vol":
        rv = R["comex"].rolling(63).std() * math.sqrt(252)
        now = mk.realized_vols()["ewma_094"]
        w = np.where(((rv > 0.7 * now) & (rv < 1.3 * now)).values, 1.0, 0.0)
    w = w / w.sum()
    # stationary bootstrap: new block start with prob 1/L, else continue
    L = P["block"]
    idx = np.empty((n, D), dtype=np.int64)
    idx[:, 0] = rng.choice(T, size=n, p=w)
    newb = rng.random((n, D)) < 1.0 / L
    starts = rng.choice(T, size=(n, D), p=w)
    for t in range(1, D):
        nxt = idx[:, t - 1] + 1
        nxt = np.where(nxt >= T, 0, nxt)
        idx[:, t] = np.where(newb[:, t], starts[:, t], nxt)
    Rv = R.values.astype(np.float32)
    out = {c: Rv[idx, j] for j, c in enumerate(R.columns)}
    zc = out["comex"] / max(float(R["comex"].std()), 1e-9)
    zm = P["moly_corr"] * zc + math.sqrt(1 - P["moly_corr"] ** 2) * rng.standard_normal((n, D)).astype(np.float32)
    out["moly"] = zm * np.float32(P["moly_vol"] / math.sqrt(252))
    ess = 1.0 / float((w ** 2).sum())
    return out, {"view": view, "days_used": int((w > 0).sum()), "ess_days": ess}


def _smile_map(comex_avg: np.ndarray, F0: np.ndarray, mid_T: np.ndarray, atm: np.ndarray) -> tuple[np.ndarray, list]:
    """Map each month's (lognormal) average onto the market smile marginal at mid-month (risk-neutral)."""
    out = comex_avg.copy()
    notes = []
    for m in range(12):
        T = mid_T[m]
        F = F0[m]
        K = F * np.exp(np.linspace(-6, 6, 1201) * atm[m] * math.sqrt(T))
        iv = np.array([mk.implied_vol(k / F, T) for k in K])
        C = mk.black76(F, K, T, iv, 1.0, True)
        cdf = 1 + np.gradient(C, K)                                # undiscounted: P(F_T < K) = 1 + dC/dK
        cdf = np.clip(np.maximum.accumulate(np.clip(cdf, 0, 1)), 0, 1)
        x = comex_avg[:, m]
        lx = np.log(x / F)
        s = lx.std()
        u = norm.cdf((lx - lx.mean()) / s)
        tgt = np.interp(u, cdf, K)
        # keep the averaging-variance reduction: scale log-deviation of the smile quantile by s / (atm*sqrt(T))
        ltgt = np.log(tgt / F) * (s / (atm[m] * math.sqrt(T)))
        y = F * np.exp(ltgt)
        y = y * F / y.mean()                                       # martingale: E[avg] = F
        out[:, m] = y
        notes.append({"month": str(MONTHS[m]), "skew_mapped_q05": float(np.quantile(y, 0.05) / F),
                      "lognormal_q05": float(np.quantile(x, 0.05) / F)})
    return out, notes


def generate(approach: str = "market", n: int = 20_000, seed: int = 202627, view: str = "equal",
             with_events: bool | None = None, drift_ann: float = 0.0) -> Scen:
    rng = np.random.default_rng(seed)
    dates = trading_days()
    D = len(dates)
    midx = _month_index(dates)
    F0 = forwards_2027()
    corr = weekly_corr()
    vols = factor_vols()
    meta = {"approach": approach, "n": n, "seed": seed, "days": D}
    with_events = (approach not in ("market", "market_skew")) if with_events is None else with_events

    # ---- copper log-returns + joint factors
    if approach in ("market", "market_skew"):
        cu_d = atm_daily_vols(dates)
        sh = _gaussian_joint(n, D, rng, cu_d, corr, vols)
    elif approach == "hist_gbm":
        v = mk.realized_vols()["full_2000"]
        sh = _gaussian_joint(n, D, rng, np.full(D, v / math.sqrt(252)), corr, vols)
        meta["vol"] = v
    elif approach == "ewma":
        v = mk.realized_vols()["ewma_094"]
        sh = _gaussian_joint(n, D, rng, np.full(D, v / math.sqrt(252)), corr, vols)
        meta["vol"] = v
    elif approach == "garch":
        unit = 0.25 / math.sqrt(252)
        sh = _gaussian_joint(n, D, rng, np.full(D, unit), corr, vols)
        g, gm = _garch_copper(n, D, rng, sh["comex"].astype(np.float64) / unit)
        sh["comex"] = g
        meta.update(gm)
    elif approach == "bootstrap":
        sh, bm = _bootstrap_joint(n, D, rng, view)
        meta.update(bm)
    else:
        raise ValueError(approach)

    r = sh["comex"].astype(np.float64)
    var_d = r.var(axis=0)
    Y = np.cumsum(r - 0.5 * var_d[None, :], axis=1) + drift_ann / 252 * np.arange(1, D + 1)[None, :]

    # ---- PTFI outage (wrong-way): copper jump on the outage day
    outage = np.zeros(n, dtype=bool)
    vol = {s: np.ones((n, 12)) for s in SEG}
    for s in SEG:
        vol[s] *= (1 + rng.normal(0, P["vol_sd"][s], n))[:, None]
    if with_events:
        peru = rng.random(n) < P["peru_p"]
        pm = rng.integers(0, 12, n)
        for m in range(12):
            hit = peru & (pm == m)
            vol["SA"][hit, m:] *= 1 - P["peru_hit"] * 12 / max(12 - m, 1) / 3   # ~4-month disruption
        outage = rng.random(n) < P["id_outage_p"]
        om = rng.integers(0, 12, n)
        sev = rng.uniform(*P["id_outage_sev"], n)
        from .exposure import monthly_plan
        plan_id = monthly_plan()["ID"].values
        lost = np.zeros(n)
        for m in range(12):
            hit = outage & (om == m)
            vol["ID"][hit, m:] *= (1 - sev[hit])[:, None]
            lost[hit] = sev[hit] * plan_id[m:].sum()
        jump = P["supply_elasticity"] * lost / P["world_supply_mlbs"]
        day_of = np.array([np.argmax(midx == m) for m in range(12)])
        for m in range(12):
            hit = outage & (om == m)
            if hit.any():
                Y[hit, day_of[m]:] += jump[hit][:, None]
        meta["outage_rate"] = float(outage.mean())
    for s in SEG:
        vol[s] = np.maximum(vol[s], 0.0)

    E = np.exp(Y).astype(np.float32)
    comex_avg = _monthly_mean(E, midx) * F0[None, :]

    if approach == "market_skew":
        mid_T = np.array([((m.to_timestamp(how="start") + pd.Timedelta(days=14)).date() - mk.ASOF).days / 365 for m in MONTHS])
        atm = np.array([mk.implied_vol(1.0, t) for t in mid_T])
        comex_avg, notes = _smile_map(comex_avg, F0, mid_T, atm)
        meta["smile_map"] = notes

    # ---- basis (LME = COMEX * exp(-b))
    bp = basis_params()
    b = np.full(n, bp["b0"])
    B = np.empty((n, D), dtype=np.float32)
    phi = bp["phi"]
    tariff = rng.random(n) < (P["tariff_p"] if with_events else 0.0)
    tm = rng.integers(0, 12, n)
    mu = np.zeros(n)
    for t in range(D):
        m = midx[t]
        if m >= 0:
            mu = np.where(tariff & (tm <= m), P["tariff_basis"], 0.0)
        b = mu + phi * (b - mu) + bp["sigma_daily"] * rng.standard_normal(n)
        B[:, t] = b
    lme_avg = _monthly_mean(E * np.exp(-B), midx) * F0[None, :]
    if approach == "market_skew":
        lme_avg = comex_avg * (lme_avg / (_monthly_mean(E, midx) * F0[None, :]))
    meta["basis"] = bp
    meta["tariff_rate"] = float(tariff.mean())

    # ---- other factors (levels: monthly average of today's level * exp(cumulative return))
    lv = spot_levels()
    def avg_of(name, level):
        rr = sh[name].astype(np.float64)
        X = np.exp(np.cumsum(rr - 0.5 * rr.var(axis=0)[None, :], axis=1)).astype(np.float32)
        return _monthly_mean(X, midx) * level
    gold = avg_of("gold", lv["gold"])
    wti = avg_of("wti", lv["wti"])
    moly = avg_of("moly", 32.0)
    fx = {}
    for f in ("usd_idr", "usd_pen", "usd_clp"):
        fx[f] = 1.0 / avg_of(f, 1.0)            # local currency per USD -> USD per local ratio
    for f in ("aud_usd", "eur_usd"):
        fx[f] = avg_of(f, 1.0)                  # USD per local ratio
    meta["levels"] = lv
    meta["factor_vols"] = vols
    return Scen(approach if approach != "bootstrap" else f"bootstrap_{view}", n, dates, midx, F0,
                Y.astype(np.float32), comex_avg, lme_avg, gold, moly, wti, fx, vol, outage, meta)


APPROACHES = [("market", "equal"), ("market_skew", "equal"), ("hist_gbm", "equal"), ("ewma", "equal"),
              ("garch", "equal"), ("bootstrap", "equal")]
BOOT_VIEWS = ["equal", "hl10", "hl5", "ex_crises", "similar_vol"]

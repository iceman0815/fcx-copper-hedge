"""'What if FCX had run a hedge programme every year since 2002?' (illustrative backtest on COMEX data).

Each year Y: on the last trading day of November Y-1 hedge 50% of a constant 3,700 Mlbs (2027 plan, US+SA in full
and half of Indonesia = 'secure' base) monthly for calendar Y. Settlement against the realised monthly COMEX
average of Y. Approximations (flagged in the report):
  * forward_m = spot x exp(r x T_m), r = 1y UST yield then (no historical forward curves in the free data)
  * implied vol = trailing 1y realised vol + 2 vol points (vol risk premium); skew add-ons from today's smile
    (+1.0 pt at 90%, +3.0 pts at 80%, +5.0 pts at 70% moneyness, relative to ATM)
  * options priced Black-76 on the forward to mid-month; zero-cost collar call solved on the same model
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import market as mk
from .exposure import hedge_base

SKEW = {1.0: 0.0, 0.9: 0.010, 0.8: 0.030, 0.7: 0.050}


def _iv(atm, k):
    keys = sorted(SKEW)
    return atm + float(np.interp(k, keys, [SKEW[x] for x in keys])) if k < 1 else atm + 0.0


def run(ratio: float = 0.5, start_year: int = 2002, end_year: int = 2026) -> pd.DataFrame:
    h = mk.history()
    cu = h["comex"].dropna()
    r = mk.clean_returns(cu)
    ust = pd.read_csv(mk.PUB / "ust_par_curve.csv", index_col=0, parse_dates=True)["1 Yr"] / 100
    vol_m = hedge_base("secure").sum(axis=1).values * ratio            # Mlbs per month
    rows = []
    for Y in range(start_year, end_year + 1):
        t0 = cu.loc[:f"{Y - 1}-11-30"].index[-1]
        S0 = float(cu.loc[t0])
        rf = float(ust.loc[:t0].iloc[-1]) if len(ust.loc[:t0]) else 0.03
        atm = float(r.loc[:t0].iloc[-252:].std() * math.sqrt(252)) + 0.02
        avg = cu.loc[f"{Y}-01-01":f"{Y}-12-31"].resample("ME").mean().values
        if len(avg) < 12:
            avg = np.concatenate([avg, np.full(12 - len(avg), np.nan)])
        T = np.array([(pd.Timestamp(f"{Y}-{m:02d}-15") - t0).days / 365 for m in range(1, 13)])
        Fw = S0 * np.exp(rf * T)
        df = np.exp(-rf * T)
        ok = ~np.isnan(avg)
        res = {"year": Y, "spot_at_hedge": S0, "realised_avg": float(np.nanmean(avg)), "fwd_avg": float(Fw.mean()),
               "iv_atm_proxy": atm, "rf": rf}
        res["unhedged_rev_vs_fwd_bn"] = float(((avg - Fw) * vol_m)[ok].sum() / 1000)
        res["swap_bn"] = float(((Fw - avg) * vol_m)[ok].sum() / 1000)
        for k, lab in ((0.9, "put90"), (0.8, "put80"), (0.7, "put70")):
            prem = mk.black76(Fw, k * Fw, T, _iv(atm, k), df, False)
            pay = np.maximum(k * Fw - avg, 0)
            res[f"{lab}_bn"] = float(((pay - prem / df) * vol_m)[ok].sum() / 1000)
        p90 = mk.black76(Fw, 0.9 * Fw, T, _iv(atm, 0.9), df, False)
        p70 = mk.black76(Fw, 0.7 * Fw, T, _iv(atm, 0.7), df, False)
        res["ps_90_70_bn"] = float((((np.maximum(0.9 * Fw - avg, 0) - np.maximum(0.7 * Fw - avg, 0)) - (p90 - p70) / df) * vol_m)[ok].sum() / 1000)
        kc = np.empty(12)
        for m in range(12):
            lo, hi = 1.0, 3.0
            for _ in range(50):
                mid = 0.5 * (lo + hi)
                c = float(mk.black76(Fw[m], mid * Fw[m], T[m], atm + 0.005 * (mid - 1) * 10, df[m], True))
                lo, hi = (mid, hi) if c > p90[m] else (lo, mid)
            kc[m] = 0.5 * (lo + hi)
        res["collar90_call_pct"] = float(kc.mean())
        res["collar90_bn"] = float(((np.maximum(0.9 * Fw - avg, 0) - np.maximum(avg - kc * Fw, 0)) * vol_m)[ok].sum() / 1000)
        rows.append(res)
    return pd.DataFrame(rows)


def run_layered(ratio: float = 0.5, start: str = "2002-01", end: str = "2026-10", lags=(12, 9, 6, 3)) -> pd.DataFrame:
    """Rolling layered programme: each delivery month is hedged in equal tranches 12/9/6/3 months ahead
    (how producers that hedge actually do it - avoids locking in only at one date). Aggregated by calendar year."""
    h = mk.history()
    cu = h["comex"].dropna()
    r = mk.clean_returns(cu)
    vol = r.rolling(252).std() * math.sqrt(252) + 0.02
    ust = (pd.read_csv(mk.PUB / "ust_par_curve.csv", index_col=0, parse_dates=True)["1 Yr"] / 100).reindex(cu.index).ffill()
    mavg = cu.resample("MS").mean()
    vol_m = float(hedge_base("secure").sum(axis=1).mean()) * ratio
    rows = []
    for M in pd.period_range(start, end, freq="M"):
        mt = M.to_timestamp()
        if mt not in mavg.index:
            continue
        realised = float(mavg.loc[mt])
        res = {"month": M, "year": M.year, "realised": realised}
        acc = {k: 0.0 for k in ("swap", "put90", "put80", "put70", "ps_90_70")}
        for L in lags:
            t = cu.loc[:(mt - pd.DateOffset(months=L))].index
            if len(t) < 260:
                continue
            t = t[-1]
            S, rf, iv = float(cu.loc[t]), float(ust.loc[t]) if pd.notna(ust.loc[t]) else 0.02, float(vol.loc[t])
            T = (mt + pd.Timedelta(days=14) - t).days / 365
            Fw, d = S * math.exp(rf * T), math.exp(-rf * T)
            w = vol_m / len(lags)
            acc["swap"] += (Fw - realised) * w
            for k, lab in ((0.9, "put90"), (0.8, "put80"), (0.7, "put70")):
                prem = float(mk.black76(Fw, k * Fw, T, _iv(iv, k), d, False)) / d
                acc[lab] += (max(k * Fw - realised, 0) - prem) * w
            p90 = float(mk.black76(Fw, 0.9 * Fw, T, _iv(iv, 0.9), d, False)) / d
            p70 = float(mk.black76(Fw, 0.7 * Fw, T, _iv(iv, 0.7), d, False)) / d
            acc["ps_90_70"] += ((max(0.9 * Fw - realised, 0) - max(0.7 * Fw - realised, 0)) - (p90 - p70)) * w
        res.update({f"{k}_bn": v / 1000 for k, v in acc.items()})
        rows.append(res)
    m = pd.DataFrame(rows)
    y = m.groupby("year")[[c for c in m.columns if c.endswith("_bn")]].sum()
    y["realised_avg"] = m.groupby("year")["realised"].mean()
    return y.reset_index()


def summary(bt: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in bt.columns if c.endswith("_bn") and c != "unhedged_rev_vs_fwd_bn"]
    rows = []
    for c in cols:
        x = bt[c]
        rows.append({"strategy": c.replace("_bn", ""), "total_bn": x.sum(), "mean_bn": x.mean(), "sd_bn": x.std(),
                     "years_paid": int((x > 0).sum()), "best_year": int(bt.loc[x.idxmax(), "year"]), "best_bn": x.max(),
                     "worst_year": int(bt.loc[x.idxmin(), "year"]), "worst_bn": x.min(),
                     "corr_with_unhedged": float(np.corrcoef(x, bt["unhedged_rev_vs_fwd_bn"])[0, 1])})
    return pd.DataFrame(rows)

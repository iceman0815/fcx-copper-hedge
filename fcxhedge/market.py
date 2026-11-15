"""Market data: COMEX futures curve and options (IB), LME (Westmetall), US Treasury curve, daily history.

Valuation snapshot: settlement prices of 11 Nov 2026 (IB 'close' = last settlement; option settlements and futures
settlements are from the same session, so implied vols are computed consistently from settlement prices).
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.optimize import brentq, least_squares
from scipy.stats import norm

from . import DATA

LB_PER_T = 2204.62262
ASOF = dt.date(2026, 11, 11)          # settlement date of the snapshot (pulled 12 Nov 2026)
IB = DATA / "ib"
PUB = DATA / "public"


def ymd(x) -> dt.date:
    s = str(int(x))
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def yearfrac(d0: dt.date, d1: dt.date) -> float:
    return max((d1 - d0).days, 0) / 365.0


# ----------------------------------------------------------------------------------------------- Black-76
def black76(F, K, T, sigma, df, is_call: bool):
    F, K, sigma = np.asarray(F, float), np.asarray(K, float), np.asarray(sigma, float)
    T = np.maximum(np.asarray(T, float), 1e-8)
    sd = sigma * np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * sd ** 2) / sd
    d2 = d1 - sd
    if is_call:
        return df * (F * norm.cdf(d1) - K * norm.cdf(d2))
    return df * (K * norm.cdf(-d2) - F * norm.cdf(-d1))


def black76_delta(F, K, T, sigma, df, is_call: bool):
    sd = sigma * np.sqrt(max(T, 1e-8))
    d1 = (np.log(F / K) + 0.5 * sd ** 2) / sd
    return df * (norm.cdf(d1) if is_call else norm.cdf(d1) - 1)


def black76_iv(price, F, K, T, df, is_call: bool) -> float | None:
    intrinsic = df * max((F - K) if is_call else (K - F), 0.0)
    if price is None or not np.isfinite(price) or price <= intrinsic + 1e-7:
        return None
    try:
        return brentq(lambda s: float(black76(F, K, T, s, df, is_call)) - price, 1e-3, 4.0)
    except ValueError:
        return None


# ----------------------------------------------------------------------------------------------- UST curve
@lru_cache(maxsize=4)
def ust_par(asof: dt.date | None = None) -> pd.Series:
    df = pd.read_csv(PUB / "ust_par_curve.csv", index_col=0, parse_dates=True).sort_index()
    row = df.loc[: pd.Timestamp(asof or ASOF)].iloc[-1]
    ten = {"1 Mo": 1 / 12, "2 Mo": 2 / 12, "3 Mo": 0.25, "4 Mo": 4 / 12, "6 Mo": 0.5, "1 Yr": 1, "2 Yr": 2, "3 Yr": 3,
           "5 Yr": 5, "7 Yr": 7, "10 Yr": 10, "20 Yr": 20, "30 Yr": 30}
    s = pd.Series({t: row[c] / 100 for c, t in ten.items() if c in row and pd.notna(row[c])})
    s.name = row.name.date()
    return s


def ust_curve(asof: dt.date | None = None):
    """Nelson-Siegel-Svensson zero curve fitted to US Treasury par yields -> tools.Curve."""
    from .tools import Curve
    par = ust_par(asof)
    tt, yy = par.index.values.astype(float), par.values.astype(float)

    def zero(p, t):
        b0, b1, b2, b3, t1, t2 = p
        t = np.maximum(t, 1e-6)
        x1, x2 = t / t1, t / t2
        e1, e2 = np.exp(-x1), np.exp(-x2)
        f1 = (1 - e1) / x1
        return b0 + b1 * f1 + b2 * (f1 - e1) + b3 * ((1 - e2) / x2 - e2)

    def par_from_zero(p, T):
        # semi-annual par yield from continuous zero curve (bills: zero ~ par)
        if T <= 0.5:                       # bills: bond-equivalent yield of a zero (semi-annual compounding)
            z = zero(p, np.array([T]))[0]
            return 2 * (math.exp(z / 2) - 1)
        n = int(round(T * 2))
        ts = np.arange(1, n + 1) / 2
        d = np.exp(-zero(p, ts) * ts)
        return 2 * (1 - d[-1]) / d.sum()

    def resid(p):
        return np.array([par_from_zero(p, T) - y for T, y in zip(tt, yy)]) * 1e4

    p0 = [yy[-1], yy[0] - yy[-1], 0.0, 0.0, 2.0, 10.0]
    sol = least_squares(resid, p0, bounds=([0, -0.2, -0.3, -0.3, 0.05, 0.5], [0.2, 0.2, 0.3, 0.3, 30, 60]))
    b0, b1, b2, b3, t1, t2 = sol.x
    curve = Curve(par.name, b0, b1, b2, b3, t1, t2, kind="UST", source="US Treasury par curve (NSS fit)")
    curve_fit_bp = float(np.sqrt(np.mean(resid(sol.x) ** 2)))
    return curve, curve_fit_bp


# ----------------------------------------------------------------------------------------------- futures
@lru_cache(maxsize=4)
def futures(sym: str = "HG") -> pd.DataFrame:
    f = pd.read_csv(IB / f"futures_{sym}.csv")
    f["expiry_date"] = f["expiry"].map(ymd)
    # contract month from local symbol (e.g. HGH7 -> 2027-03)
    codes = dict(F=1, G=2, H=3, J=4, K=5, M=6, N=7, Q=8, U=9, V=10, X=11, Z=12)
    def cm(local: str):
        code, y = local[-2], int(local[-1])
        year = 2020 + y if 2020 + y >= 2026 else 2030 + y
        return pd.Period(year=year, month=codes[code], freq="M")
    f["month"] = f["local"].map(cm)
    f["settle"] = f["close"]
    f["mid"] = np.where(f["bid"].notna() & f["ask"].notna(), (f["bid"] + f["ask"]) / 2, np.nan)
    f["spread_rel"] = (f["ask"] - f["bid"]) / f["mid"]
    return f.sort_values("expiry_date").reset_index(drop=True)


def forward_for_month(month: pd.Period, sym: str = "HG", field: str = "settle") -> float:
    f = futures(sym)
    row = f[f["month"] == month]
    if len(row) and pd.notna(row[field].iloc[0]):
        return float(row[field].iloc[0])
    # interpolate log-linearly by expiry
    x = np.array([(d - ASOF).days for d in f["expiry_date"]], float)
    y = np.log(f[field].astype(float).values)
    t = (month.to_timestamp(how="end").date() - ASOF).days
    return float(np.exp(np.interp(t, x, y)))


# ----------------------------------------------------------------------------------------------- options / vol surface
@dataclass
class SmileSlice:
    expiry: dt.date
    T: float
    F: float
    und: str
    strikes: np.ndarray
    ivs: np.ndarray            # Black-76 IV from settlement prices (OTM side)
    ib_ivs: np.ndarray         # IB model IV (validation)
    sabr: object | None        # tools.SabrSmile
    df: float

    def iv(self, K) -> np.ndarray:
        K = np.atleast_1d(np.asarray(K, float))
        if self.sabr is not None:
            out = self.sabr.iv(K)
            lo, hi = self.strikes.min(), self.strikes.max()
            # flat extrapolation in vol beyond the quoted wings
            out = np.where(K < lo, self.sabr.iv([lo])[0], out)
            out = np.where(K > hi, self.sabr.iv([hi])[0], out)
            return out
        return np.interp(K, self.strikes, self.ivs)

    @property
    def atm(self) -> float:
        return float(self.iv([self.F])[0])


@lru_cache(maxsize=2)
def smiles(sym: str = "HG", min_points: int = 6) -> list[SmileSlice]:
    from .tools import fit_sabr
    o = pd.read_csv(IB / f"options_{sym}.csv")
    curve, _ = ust_curve()
    out = []
    for e, g in o.groupby("expiry"):
        exp = ymd(e)
        T = yearfrac(ASOF, exp)
        F = float(g["und_close"].iloc[0])
        df = float(curve.df(T))
        rows = []
        for _, r in g.iterrows():
            K, is_call = float(r["strike"]), r["right"] == "C"
            if is_call != (K >= F):                     # OTM side only
                continue
            iv = black76_iv(float(r["close"]), F, K, T, df, is_call)
            if iv is None or not (0.05 < iv < 1.5):
                continue
            # skip quotes at the tick floor (deep OTM, price ~ 1 tick): unreliable IV
            if float(r["close"]) <= 0.0010:
                continue
            rows.append((K, iv, r["model_iv"]))
        if len(rows) < min_points:
            continue
        rows.sort()
        K = np.array([x[0] for x in rows]); iv = np.array([x[1] for x in rows]); ib = np.array([x[2] for x in rows], float)
        sabr = fit_sabr(K, iv, F, T, beta=1.0)
        out.append(SmileSlice(exp, T, F, str(g["und_local"].iloc[0]), K, iv, ib, sabr, df))
    return sorted(out, key=lambda s: s.expiry)


def implied_vol(K_over_F: float, T: float, sym: str = "HG") -> float:
    """Implied vol at moneyness K/F and maturity T: total-variance interpolation between expiries."""
    sl = smiles(sym)
    Ts = np.array([s.T for s in sl])
    if T <= Ts[0]:
        s = sl[0]
        return float(s.iv([K_over_F * s.F])[0])
    if T >= Ts[-1]:
        s = sl[-1]
        return float(s.iv([K_over_F * s.F])[0])
    i = int(np.searchsorted(Ts, T))
    a, b = sl[i - 1], sl[i]
    va = a.iv([K_over_F * a.F])[0] ** 2 * a.T
    vb = b.iv([K_over_F * b.F])[0] ** 2 * b.T
    w = (T - a.T) / (b.T - a.T)
    return float(math.sqrt(max(((1 - w) * va + w * vb) / T, 1e-8)))


def option_spread_table(sym: str = "HG") -> pd.DataFrame:
    """Relative bid/ask half-spread of quoted options (delayed quotes, 12 Nov 2026) by moneyness bucket."""
    o = pd.read_csv(IB / f"options_{sym}.csv")
    o = o[o["bid"].notna() & o["ask"].notna() & (o["bid"] > 0)].copy()
    o["mid"] = (o["bid"] + o["ask"]) / 2
    o["half_spread_rel"] = (o["ask"] - o["bid"]) / 2 / o["mid"]
    o["half_spread_cents"] = (o["ask"] - o["bid"]) / 2 * 100
    o["m"] = o["strike"] / o["und_close"]
    o["bucket"] = pd.cut(o["m"], [0, 0.75, 0.85, 0.95, 1.05, 1.15, 1.3, 9],
                         labels=["<75%", "75-85%", "85-95%", "95-105%", "105-115%", "115-130%", ">130%"])
    return o.groupby("bucket", observed=True).agg(n=("mid", "size"), half_spread_rel_median=("half_spread_rel", "median"),
                                                 half_spread_cents_median=("half_spread_cents", "median")).reset_index()


# ----------------------------------------------------------------------------------------------- history
@lru_cache(maxsize=1)
def history() -> pd.DataFrame:
    """Daily panel: COMEX front (Yahoo HG=F, $/lb), LME cash & 3M ($/lb), gold, WTI, FX, FCX, VIX."""
    y = pd.read_csv(PUB / "yahoo_close.csv", index_col=0, parse_dates=True)
    lme = pd.read_csv(PUB / "lme_copper_daily.csv", parse_dates=["date"]).set_index("date")
    df = pd.DataFrame({
        "comex": y["copper_comex"], "gold": y["gold_comex"], "wti": y["wti_front"], "silver": y["silver"],
        "usd_idr": y["usd_idr"], "usd_pen": y["usd_pen"], "usd_clp": y["usd_clp"], "aud_usd": y["aud_usd"],
        "eur_usd": y["eur_usd"], "fcx": y["FCX"], "vix": y["vix"], "spy": y["spy"], "copx": y["copx"],
    })
    df["lme_cash"] = lme["lme_cash_usd_t"] / LB_PER_T
    df["lme_3m"] = lme["lme_3m_usd_t"] / LB_PER_T
    df["lme_stock_t"] = lme["lme_stock_t"]
    df = df.sort_index()
    df.index = pd.to_datetime(df.index).normalize()
    df = df[~df.index.duplicated(keep="last")]
    return df


def clean_returns(s: pd.Series, max_abs: float = 0.25) -> pd.Series:
    """Daily log returns; drops data errors (|r| > 25%, e.g. Yahoo roll artefacts)."""
    r = np.log(s.dropna()).diff().dropna()
    return r[r.abs() < max_abs]


def comex_lme_basis() -> pd.DataFrame:
    """ln(COMEX front / LME cash) daily, where both exist."""
    h = history()[["comex", "lme_cash"]].dropna()
    h["basis"] = np.log(h["comex"] / h["lme_cash"])
    return h


def realized_vols(s: pd.Series | None = None) -> dict:
    r = clean_returns(history()["comex"] if s is None else s)
    out = {f"{lab}": float(r[-n:].std() * math.sqrt(252)) for lab, n in
           [("full_2000", len(r)), ("10y", 2520), ("5y", 1260), ("2y", 504), ("1y", 252), ("3m", 63)]}
    lam = 0.94
    out["ewma_094"] = float(math.sqrt(r.pow(2).ewm(alpha=1 - lam).mean().iloc[-1] * 252))
    return out

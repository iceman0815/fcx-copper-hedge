"""Rates and credit: FCX debt bond by bond (DV01 / CS01), refinancing, floating exposure, spread behaviour,
Merton cross-check. Bond analytics in tools.py (FinancePy schedules, Z-spread, CS01, DV01) on a US-Treasury
NSS curve.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd
from scipy.optimize import brentq, fsolve
from scipy.stats import norm

from . import market as mk
from .facts import F, add

# 10-K FY2025 Note 6 (PDF p.143): principal ($m), coupon, maturity; IB description for quote matching
DEBT = [
    ("FCX", "5.00% 2027", 450, 0.0500, dt.date(2027, 9, 1), "FCX 5 09/01/27"),
    ("FCX", "4.125% 2028", 484, 0.04125, dt.date(2028, 3, 1), "FCX 4 1/8 03/01/28"),
    ("FCX", "4.375% 2028", 431, 0.04375, dt.date(2028, 8, 1), "FCX 4 3/8 08/01/28"),
    ("FCX", "5.25% 2029", 471, 0.0525, dt.date(2029, 9, 1), "FCX 5 1/4 09/01/29"),
    ("FCX", "4.25% 2030", 447, 0.0425, dt.date(2030, 3, 1), "FCX 4 1/4 03/01/30"),
    ("FCX", "4.625% 2030", 590, 0.04625, dt.date(2030, 8, 1), "FCX 4 5/8 08/01/30"),
    ("FCX", "5.40% 2034", 724, 0.0540, dt.date(2034, 11, 14), "FCX 5.4 11/14/34"),
    ("FCX", "5.450% 2043", 1690, 0.0545, dt.date(2043, 3, 15), "FCX 5.45 03/15/43"),
    ("PTFI", "4.763% 2027", 748, 0.04763, dt.date(2027, 4, 14), None),
    ("PTFI", "5.315% 2032", 1492, 0.05315, dt.date(2032, 4, 14), None),
    ("PTFI", "6.200% 2052", 745, 0.0620, dt.date(2052, 4, 14), None),
    ("FMC", "7 1/8% 2027", 115, 0.07125, dt.date(2027, 11, 1), "FCX 7 1/8 11/01/27"),
    ("FMC", "9 1/2% 2031", 118, 0.0950, dt.date(2031, 6, 1), "FCX 9 1/2 06/01/31"),
    ("FMC", "6 1/8% 2034", 119, 0.06125, dt.date(2034, 3, 15), "FCX 6 1/8 03/15/34"),
]
PTFI_SPREAD_ADD_BP = 25.0
add("ptfi_spread_add", PTFI_SPREAD_ADD_BP, "bp", "assumption", "own (credit.py)",
    "PTFI notes not quoted at IB: Z-spread = FCX curve at same maturity + 25 bp (subsidiary/Indonesia risk)")


def bond_quotes() -> pd.DataFrame:
    b = pd.read_csv(mk.IB / "bonds_FCX.csv")
    b = b[b["bid"].notna()].copy()
    b["mid"] = np.where(b["ask"].notna(), (b["bid"] + b["ask"]) / 2, b["bid"])
    return b[["desc", "conId", "bid", "ask", "mid"]]


def analyse_debt() -> tuple[pd.DataFrame, dict]:
    from .tools import FixedBond, _fp_date, analyse, pv_on_curve, settle_date
    curve, fit_bp = mk.ust_curve()
    q = bond_quotes().set_index("desc")
    asof = dt.date(2026, 11, 12)
    rows = []
    for issuer, name, amt, cpn, mat, desc in DEBT:
        if mat <= asof:
            continue
        issue = dt.date(2016, mat.month, min(mat.day, 28))
        px = float(q.loc[desc, "mid"]) if desc and desc in q.index else None
        b = FixedBond(f"{issuer} {name}", cpn, mat, issue, price=px if px else 100.0, frequency=2,
                      day_count="THIRTY_360_BOND", issuer=issuer)
        a = analyse(b, curve, asof)
        rows.append({"issuer": issuer, "bond": name, "principal_musd": amt, "coupon": cpn, "maturity": mat,
                     "quoted": px is not None, "price": px, "years": a["years"], "ytm": a["ytm"],
                     "z_spread_bp": a["z_spread"] * 1e4, "mod_duration": a["modified"],
                     "dv01_per100": -a["dv01_curve"], "cs01_per100": -a["cs01"], "dirty": a["dirty"],
                     "_bond": b})
    df = pd.DataFrame(rows)
    # PTFI (and any unquoted): spread from the FCX quoted curve (linear in maturity) + add-on; reprice
    qd = df[df["quoted"]]
    for i, r in df[~df["quoted"]].iterrows():
        z = float(np.interp(r["years"], qd["years"], qd["z_spread_bp"])) + PTFI_SPREAD_ADD_BP
        b = r["_bond"]
        st = settle_date(asof)
        dirty = pv_on_curve(b, curve, st, z / 1e4)
        acc = float(b.fp().accrued_interest(_fp_date(st), 100.0))
        b.price = dirty - acc
        a = analyse(b, curve, asof)
        df.loc[i, ["price", "ytm", "z_spread_bp", "mod_duration", "dv01_per100", "cs01_per100", "dirty"]] = [
            b.price, a["ytm"], a["z_spread"] * 1e4, a["modified"], -a["dv01_curve"], -a["cs01"], a["dirty"]]
    df["market_value_musd"] = df["principal_musd"] * df["dirty"] / 100
    df["dv01_musd"] = df["principal_musd"] * df["dv01_per100"] / 100          # $m per 1 bp
    df["cs01_musd"] = df["principal_musd"] * df["cs01_per100"] / 100
    tot = {"principal_bonds_musd": float(df["principal_musd"].sum()), "market_value_musd": float(df["market_value_musd"].sum()),
           "dv01_musd": float(df["dv01_musd"].sum()), "cs01_musd": float(df["cs01_musd"].sum()),
           "wavg_mod_duration": float((df["mod_duration"] * df["market_value_musd"]).sum() / df["market_value_musd"].sum()),
           "wavg_z_spread_bp": float((df["z_spread_bp"] * df["market_value_musd"]).sum() / df["market_value_musd"].sum()),
           "curve_fit_bp": fit_bp, "curve_date": str(curve.asof),
           "floating_debt_musd": F("variable_debt") * 1000,
           "cash_musd": 5530.0}
    tot["cash_dv01_musd_pa"] = (tot["floating_debt_musd"] - tot["cash_musd"]) * 1e-4       # + = cost rises per bp
    return df.drop(columns=["_bond"]), tot


def shock_table(df: pd.DataFrame) -> pd.DataFrame:
    """Instant revaluation of the bond portfolio and refinancing cost of 2027 maturities."""
    from .tools import FixedBond, pv_on_curve, settle_date
    curve, _ = mk.ust_curve()
    st = settle_date(dt.date(2026, 11, 12))
    rows = []
    ref27 = float(df[df["maturity"] < dt.date(2028, 1, 1)]["principal_musd"].sum())
    for dr, ds in [(0, 0), (100, 0), (200, 0), (-100, 0), (0, 100), (0, 250), (0, 400), (100, 250), (200, 400)]:
        mv = 0.0
        for issuer, name, amt, cpn, mat, desc in DEBT:
            r = df[(df["issuer"] == issuer) & (df["bond"] == name)].iloc[0]
            b = FixedBond(name, cpn, mat, dt.date(2016, mat.month, min(mat.day, 28)), price=r["price"],
                          frequency=2, day_count="THIRTY_360_BOND")
            mv += amt * pv_on_curve(b, curve, st, r["z_spread_bp"] / 1e4 + ds / 1e4, shift_bp=dr) / 100
        new_cpn = float(curve.zero(5)) + dr / 1e4 + (df["z_spread_bp"].median() + ds) / 1e4
        old_cpn = float((df[df["maturity"] < dt.date(2028, 1, 1)]["coupon"] * df[df["maturity"] < dt.date(2028, 1, 1)]["principal_musd"]).sum() / ref27)
        rows.append({"rate_bp": dr, "spread_bp": ds, "debt_mv_musd": mv,
                     "refi_2027_principal_musd": ref27, "refi_coupon": new_cpn,
                     "extra_interest_pa_musd": ref27 * (new_cpn - old_cpn),
                     "floating_net_interest_pa_musd": (F("variable_debt") * 1000 - 5530) * dr * 1e-4})
    out = pd.DataFrame(rows)
    out["debt_mv_change_musd"] = out["debt_mv_musd"] - out["debt_mv_musd"].iloc[0]
    return out


def spread_history() -> pd.DataFrame | None:
    """IB daily bid yields (Apr-Nov 2026) minus interpolated UST par yield -> spread; vs copper."""
    p = mk.IB / "bond_hist_FCX.csv"
    if not p.exists():
        return None
    h = pd.read_csv(p, parse_dates=["date"])
    h = h[h["what"] == "YIELD_BID"]
    ust = pd.read_csv(mk.PUB / "ust_par_curve.csv", index_col=0, parse_dates=True)
    cols = {"2 Yr": 2, "3 Yr": 3, "5 Yr": 5, "7 Yr": 7, "10 Yr": 10, "20 Yr": 20, "30 Yr": 30}
    mats = {d: m for _, _, _, _, m, d in DEBT if d}
    out = []
    for desc, g in h.groupby("desc"):
        if desc not in mats:
            continue
        for _, r in g.iterrows():
            d = r["date"].normalize()
            if d not in ust.index:
                continue
            T = (mats[desc] - d.date()).days / 365
            xs = list(cols.values()); ys = [ust.loc[d, c] for c in cols]
            u = float(np.interp(T, xs, ys))
            out.append({"date": d, "bond": desc, "yield": float(r["close"]), "ust": u, "spread_bp": (float(r["close"]) - u) * 100})
    if not out:
        return None
    s = pd.DataFrame(out)
    panel = s.pivot_table(index="date", columns="bond", values="spread_bp")
    cu = mk.history()["comex"]
    panel["avg_spread_bp"] = panel.mean(axis=1)
    panel["comex"] = cu.reindex(panel.index).ffill()
    return panel


def merton(E: float, sigma_E: float, D: float, r: float, T: float = 1.0) -> dict:
    """Merton (1974): solve asset value / vol from equity value and vol; distance to default, PD, spread."""
    def eqs(x):
        V, sV = x
        d1 = (math.log(V / D) + (r + 0.5 * sV ** 2) * T) / (sV * math.sqrt(T))
        d2 = d1 - sV * math.sqrt(T)
        return [V * norm.cdf(d1) - D * math.exp(-r * T) * norm.cdf(d2) - E, norm.cdf(d1) * V * sV - sigma_E * E]
    V, sV = fsolve(eqs, [E + D, sigma_E * E / (E + D)])
    d2 = (math.log(V / D) + (r - 0.5 * sV ** 2) * T) / (sV * math.sqrt(T))
    debt_val = V - E
    y = -math.log(debt_val / D) / T
    return {"V": float(V), "sigma_V": float(sV), "DD": float(d2), "PD": float(norm.cdf(-d2)),
            "spread_bp": float((y - r) * 1e4)}


def merton_table(hedge_vol_reduction: float) -> pd.DataFrame:
    """FCX today and a 'hedged' FCX whose asset vol is reduced by the hedge's share of asset variance."""
    iv = pd.read_csv(mk.IB / "stock_iv_FCX.csv")
    px = pd.read_csv(mk.IB / "stock_px_FCX.csv")
    sigma_E = float(iv["close"].iloc[-1])
    E = F("shares_out") * float(px["close"].iloc[-1])
    D = 1.680 + 0.5 * 7.718                       # KMV default point: ST debt + 0.5 LT debt ($bn, Q3R p.V)
    curve, _ = mk.ust_curve()
    r = float(curve.zero(1.0))
    base = merton(E, sigma_E, D, r)
    rows = [{"case": "FCX today (equity IV30 from IB)", "E_bn": E, "sigma_E": sigma_E, **base}]
    for k in (0.5, 1.0, 2.0):
        sV = base["sigma_V"] * (1 - hedge_vol_reduction * k)
        d2 = (math.log(base["V"] / D) + (r - 0.5 * sV ** 2)) / sV
        rows.append({"case": f"asset vol x (1 - {k:g} x hedge effect)", "E_bn": E, "sigma_E": None, "V": base["V"],
                     "sigma_V": sV, "DD": d2, "PD": float(norm.cdf(-d2)), "spread_bp": None})
    # stress: equity -60% and IV 90% (2015/16-like)
    st = merton(E * 0.4, 0.90, D, r)
    rows.append({"case": "stress: equity -60%, IV 90% (2015/16-like)", "E_bn": E * 0.4, "sigma_E": 0.90, **st})
    return pd.DataFrame(rows)

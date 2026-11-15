"""2027 exposure pathway: monthly copper, gold, molybdenum sales by segment, price basis and ownership.

Reported anchors: 2027 copper ~3.7 bn lbs (Q3 2026 call), Grasberg ~1.2 bn lbs (call summary), PTFI ramp 67% of
capacity in Q3 2026 -> 80% mid-2027 -> ~100% YE2027, H2 > H1 and Q1 lowest (call), gold +>50% vs 2026's 649 koz,
moly flat ~93 Mlbs. Segment split US/SA and the monthly profile are our ASSUMPTIONS, chosen to match the anchors.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .facts import F, add

MONTHS = pd.period_range("2027-01", "2027-12", freq="M")

# --- assumptions (registered) -------------------------------------------------------------------------------
SEG = ["US", "SA", "ID"]
SEG_NAME = {"US": "U.S. copper mines", "SA": "South America (Cerro Verde, El Abra)", "ID": "Indonesia (PTFI, Grasberg)"}
SEG_VOL_2027 = {"US": 1400.0, "SA": 1100.0, "ID": 1200.0}       # Mlbs; sums to the reported 3,700
PRICE_BASIS = {"US": "COMEX", "SA": "LME", "ID": "LME"}            # 10-K PDF p.87 / Q3 release p.IX
# FCX economic share of segment cash flows (US already net of Morenci JV via proportionate consolidation)
OWN = {"US": 1.0, "SA": 0.5566 * (1000 / 1100) + 0.51 * (100 / 1100), "ID": 0.4876}
ID_RAMP = np.array([0.74, 0.76, 0.78, 0.80, 0.82, 0.84, 0.88, 0.91, 0.94, 0.96, 0.98, 1.00])  # share of capacity
AU_2027_KOZ = 1000.0          # 649 koz * (1 + >50%) ~ 975-1,000 koz; ~97% from PTFI
MO_2027_MLBS = 93.0

add("seg_vol_2027", str(SEG_VOL_2027), "Mlbs", "assumption", "own split",
    "US 1.4 / SA 1.1 / ID 1.2 bn lbs; ID from call summary, US incl. ~300 Mlbs leach initiative target")
add("id_ramp_profile", "74%->100% of capacity through 2027", "share", "assumption", "own",
    "linear-ish path through reported milestones (80% mid-2027, ~full YE2027)")
add("au_2027", AU_2027_KOZ, "koz", "derived", "649 koz x (1+>50%) (Q3 call)", "rounded to 1.0 Moz")
add("mo_2027", MO_2027_MLBS, "Mlbs", "reported", "Q3 call: moly unchanged", "")
add("own_sa_blend", OWN["SA"], "share", "derived", "Cerro Verde 55.66% x 1.0bn + El Abra 51% x 0.1bn", "")


def monthly_plan() -> pd.DataFrame:
    """Monthly 2027 sales plan (Mlbs Cu, koz Au, Mlbs Mo) by segment."""
    days = np.array([m.days_in_month for m in MONTHS], float)
    w_flat = days / days.sum()
    w_id = ID_RAMP * days
    w_id = w_id / w_id.sum()
    rows = []
    for i, m in enumerate(MONTHS):
        rows.append({"month": m,
                     "US": SEG_VOL_2027["US"] * w_flat[i],
                     "SA": SEG_VOL_2027["SA"] * w_flat[i],
                     "ID": SEG_VOL_2027["ID"] * w_id[i],
                     "AU_koz": AU_2027_KOZ * w_id[i],
                     "MO": MO_2027_MLBS * w_flat[i]})
    df = pd.DataFrame(rows).set_index("month")
    df["CU_total"] = df[SEG].sum(axis=1)
    return df


def quarterly(df: pd.DataFrame | None = None) -> pd.DataFrame:
    df = monthly_plan() if df is None else df
    q = df.groupby(df.index.quarter).sum()
    q.index = [f"Q{i} 2027" for i in q.index]
    return q


def attributable(df: pd.DataFrame | None = None) -> pd.DataFrame:
    df = monthly_plan() if df is None else df
    out = df.copy()
    for s in SEG:
        out[s] = df[s] * OWN[s]
    out["CU_total"] = out[SEG].sum(axis=1)
    return out


def hedge_base(kind: str = "secure") -> pd.DataFrame:
    """Volume a hedge ratio refers to (Mlbs per month and segment).
    'total'        = all consolidated 2027 sales
    'secure'       = US + SA in full, Indonesia 50% (ramp and outage risk; see concentration analysis)
    'attributable' = FCX economic share (parent perspective)
    """
    df = monthly_plan()[SEG].copy()
    if kind == "total":
        return df
    if kind == "secure":
        df["ID"] = df["ID"] * 0.5
        return df
    if kind == "attributable":
        return attributable()[SEG]
    raise ValueError(kind)


def check() -> dict:
    df = monthly_plan()
    return {"cu_total": float(df["CU_total"].sum()), "reported": F("cu_sales_2027_guid"),
            "h1": float(df["CU_total"].iloc[:6].sum()), "h2": float(df["CU_total"].iloc[6:].sum()),
            "q1_lowest": bool(quarterly(df)["CU_total"].idxmin() == "Q1 2027")}

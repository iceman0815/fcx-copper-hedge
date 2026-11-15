"""FCX 2027 cash-flow and balance-sheet model (vectorised over scenario paths).

Bridge (per segment US / SA / ID, monthly):
  copper revenue      = volume x reference price (COMEX for US, LME for SA/ID) x (1 + realised premium)
  by-products         = gold (PTFI ~97%), molybdenum (US mines, Cerro Verde, Colorado moly mines), silver/other
  site cash costs     = unit cost x plan volume x [fixed share + variable share x volume ratio]
                        x energy adjustment (WTI) + local-currency cost changes (10-K FX table)
  treatment/tolling, royalties (PTFI ~5.5% of revenue), SG&A, moly-mine costs, calibration residual
  -> EBITDA; cash taxes by jurisdiction on EBIT; net interest; other operating items -> OCF
  capex (2027 guidance $5.2bn, segment split assumed); distributions to non-controlling interests (NCI)
  -> available cash flow (ACF, FCX definition); shareholder returns (financial policy); net debt at YE2027.
Hedge settlements enter segment revenue (pre-tax, taxed at the segment rate, shared with NCI like any cash flow).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .exposure import MONTHS, SEG, PRICE_BASIS, monthly_plan, OWN
from .facts import F, add

A = dict(
    site_cost={"US": 3.70, "SA": 3.15, "ID": 1.80},        # $/lb at plan volume, before by-product credits
    fixed_share={"US": 0.70, "SA": 0.70, "ID": 0.80},
    tc={"US": 0.12, "SA": 0.03, "ID": 0.40},                 # treatment/tolling $/lb
    premium={"US": 0.01, "SA": 0.0, "ID": 0.0},             # realised vs reference (rod premium)
    id_royalty=0.055, sa_royalty=0.003,
    us_gold_koz=25.0,
    moly_split={"US": 0.40, "SA": 0.20, "MO": 0.40},
    moly_mine_cost_bn=0.64,
    other_byproduct_bn={"US": 0.25, "SA": 0.20, "ID": 0.15},
    sga_bn=0.78,
    energy_share=0.17, energy_oil_link=0.60,
    dda_bn={"US": 0.62, "SA": 0.43, "ID": 1.25, "MO": 0.25},
    tax={"US": 0.10, "SA": 0.40, "ID": 0.30, "MO": 0.10},
    net_interest_bn=0.40, other_operating_bn=-0.30,
    capex_bn={"US": 1.33, "SA": 0.77, "ID": 2.30, "MO": 0.80},
    nci_payout=0.90,
    base_div_bn=0.30 * 1.437, payout_share=0.50, nd_target=(3.0, 4.0),
    cash_start=5.53, debt=9.40, smelter_debt=3.24, min_cash=1.5, revolvers=4.85,
    fx_pay={"usd_idr": ("ID", 1102.0), "aud_usd": ("ID", 236.0), "usd_pen": ("SA", 653.0),
            "usd_clp": ("SA", 298.0), "eur_usd": ("MO", 203.0)},
    wti_ref=None,
)
_NOTES = {
    "site_cost": "Q3-2026 site cost US $3.93, SA $3.14, PTFI $1.92 (Q3R p.5-8); 2027: US leach volumes, PTFI ramp",
    "fixed_share": "mine costs largely fixed in the short run (labour, maintenance, contracts)",
    "id_royalty": "PTFI royalties $0.36-0.42/lb Cu incl. gold share (Q3R p.8) ~5.5% of revenue",
    "capex_bn": "2027 guidance $5.2bn (call); split scaled from 9M-2026 segment capex (Q3R p.VI)",
    "tax": "Q3R p.VIII-IX: US ~10% (CAMT), Peru 40%, Indonesia 30-36% (smelter incentive 2025-30)",
    "cash_start": "projection YE2026: Q3 cash 4.34 + Q4 OCF ~3.0 - Q4 capex ~1.2 - dividends 0.22 - NCI ~0.3 - buybacks ~0.1",
    "nci_payout": "subsidiaries distribute ~90% of free cash flow pro rata",
    "base_div_bn": "base dividend $0.30/share p.a. x 1.437bn shares (Q3R p.11)",
    "fx_pay": "10-K PDF p.114 estimated annual local-currency payments",
}
for k, v in A.items():
    if k != "wti_ref":
        add(f"firm_{k}", str(v), "-", "assumption", "own (firm.py)", _NOTES.get(k, ""))

CAL = {"ebitda_resid_bn": 0.0, "ocf_resid_bn": 0.0}


def _plan():
    return monthly_plan()


def run(sc, hedge=None, lam: float = 0.10, wti_ref: float | None = None) -> dict:
    """Evaluate all paths. Returns dict of (n,) arrays ($bn) and the hedge cash flows used."""
    plan = _plan()
    n = sc.n
    wti0 = wti_ref or sc.meta["levels"]["wti"]
    energy = 1 + A["energy_share"] * A["energy_oil_link"] * (sc.wti_avg / wti0 - 1)          # (n,12)
    seg = {}
    for s in SEG:
        V = plan[s].values[None, :] * sc.vol[s]                                             # Mlbs (n,12)
        ref = sc.comex_avg if PRICE_BASIS[s] == "COMEX" else sc.lme_avg
        rev_cu = V * ref * (1 + A["premium"][s]) / 1000                                     # $bn
        Vp = plan[s].values[None, :]
        ratio = np.where(Vp > 0, V / Vp, 0)
        site = A["site_cost"][s] * Vp * (A["fixed_share"][s] + (1 - A["fixed_share"][s]) * ratio) * energy / 1000
        tc = A["tc"][s] * V / 1000
        seg[s] = {"V": V, "rev_cu": rev_cu.sum(1), "site": site.sum(1), "tc": tc.sum(1)}
    # by-products
    au_id = plan["AU_koz"].values[None, :] * sc.vol["ID"] * sc.gold_avg / 1e6                # $bn
    au_us = A["us_gold_koz"] / 12 * sc.gold_avg.mean(1) * 12 / 1e6
    mo = plan["MO"].values[None, :] * sc.moly_avg / 1000
    mo_tot = mo.sum(1)
    seg["ID"]["byp"] = au_id.sum(1) + A["other_byproduct_bn"]["ID"]
    seg["US"]["byp"] = au_us + A["moly_split"]["US"] * mo_tot + A["other_byproduct_bn"]["US"]
    seg["SA"]["byp"] = A["moly_split"]["SA"] * mo_tot + A["other_byproduct_bn"]["SA"]
    mo_rev = A["moly_split"]["MO"] * mo_tot
    # royalties
    seg["ID"]["roy"] = A["id_royalty"] * (seg["ID"]["rev_cu"] + au_id.sum(1))
    seg["SA"]["roy"] = A["sa_royalty"] * seg["SA"]["rev_cu"]
    seg["US"]["roy"] = np.zeros(n)
    # FX on local-currency costs
    fxc = {"US": np.zeros(n), "SA": np.zeros(n), "ID": np.zeros(n), "MO": np.zeros(n)}
    for f, (s, pay) in A["fx_pay"].items():
        fxc[s] += pay / 1000 * (sc.fx[f].mean(1) - 1)
    # hedge settlements (pre-tax, $bn) by segment
    hcf = {s: np.zeros(n) for s in SEG}
    hprem = {s: 0.0 for s in SEG}
    if hedge is not None:
        for s in SEG:
            hcf[s] = hedge.payoff[s].sum(1) / 1000
            hprem[s] = hedge.premium[s] / 1000
    total_rev = sum(seg[s]["rev_cu"] + seg[s]["byp"] for s in SEG) + mo_rev
    total_rev_w = total_rev + 1e-12
    resid = CAL["ebitda_resid_bn"]
    out = {}
    ebitda_seg, tax_seg, ocf_seg = {}, {}, {}
    for s in SEG:
        share = (seg[s]["rev_cu"] + seg[s]["byp"]) / total_rev_w
        e = (seg[s]["rev_cu"] + seg[s]["byp"] - seg[s]["site"] - seg[s]["tc"] - seg[s]["roy"] - fxc[s]
             - share * (A["sga_bn"] + resid) + hcf[s] - hprem[s])
        ebitda_seg[s] = e
        ebit = e - A["dda_bn"][s]
        tax_seg[s] = A["tax"][s] * np.maximum(ebit, 0)
    e_mo = mo_rev - A["moly_mine_cost_bn"] - fxc["MO"]
    ebitda_seg["MO"] = e_mo
    tax_seg["MO"] = A["tax"]["MO"] * np.maximum(e_mo - A["dda_bn"]["MO"], 0)
    ebitda = sum(ebitda_seg.values())
    tax = sum(tax_seg.values())
    ocf = ebitda - tax - A["net_interest_bn"] + A["other_operating_bn"] + CAL["ocf_resid_bn"]
    capex = sum(A["capex_bn"].values())
    # NCI distributions: share of subsidiary free cash flow
    nci = np.zeros(n)
    for s in ("SA", "ID"):
        fcf_s = ebitda_seg[s] - tax_seg[s] - A["capex_bn"][s] - (0.17 if s == "ID" else 0.0)
        nci += (1 - OWN[s]) * A["nci_payout"] * np.maximum(fcf_s, 0)
    acf = ocf - capex - nci
    nd_start = A["debt"] - A["smelter_debt"] - A["cash_start"]
    nd_pre = nd_start - (acf - A["base_div_bn"])
    sh = np.where(nd_pre <= A["nd_target"][0], np.maximum(A["base_div_bn"], A["payout_share"] * acf), A["base_div_bn"])
    nd_end = nd_start - (acf - sh)
    nd_total = nd_end + A["smelter_debt"]
    cash_end = A["debt"] - nd_total
    shortfall = np.maximum(0, A["base_div_bn"] - acf)                  # external funding needed for base dividend
    out.update(dict(revenue=total_rev + sum(hcf.values()), ebitda=ebitda, tax=tax, ocf=ocf, capex=np.full(n, capex),
                    nci=nci, acf=acf, sh_returns=sh, nd_end=nd_end, nd_total=nd_total, cash_end=cash_end,
                    nd_ebitda=nd_total / np.maximum(ebitda, 0.1), ffo_debt=(ocf) / A["debt"],
                    shortfall=shortfall, deadweight=lam * shortfall,
                    hedge_pretax=sum(hcf.values()) - sum(hprem.values()),
                    attributable_fcf=acf - 0.0,
                    cu_avg=sc.comex_avg.mean(1), lme_avg=sc.lme_avg.mean(1),
                    cu_volume=sum(seg[s]["V"].sum(1) for s in SEG)))
    for s in SEG + ["MO"]:
        out[f"ebitda_{s}"] = ebitda_seg[s]
    return out


def _flat_scen(cu: float, au: float = 4000.0, mo: float = 32.0, n: int = 1, lme_eq: bool = True, fx: float = 1.0):
    """Deterministic scenario object with constant prices (for calibration / sensitivities)."""
    class _S:  # minimal duck-typed scenario
        pass
    s = _S()
    s.n = n
    s.comex_avg = np.full((n, 12), cu)
    s.lme_avg = np.full((n, 12), cu)
    s.gold_avg = np.full((n, 12), au)
    s.moly_avg = np.full((n, 12), mo)
    s.wti_avg = np.full((n, 12), 1.0)
    s.fx = {f: np.full((n, 12), fx) for f in ("usd_idr", "usd_pen", "usd_clp", "aud_usd", "eur_usd")}
    s.vol = {k: np.ones((n, 12)) for k in SEG}
    s.meta = {"levels": {"wti": 1.0}}
    return s


def calibrate() -> pd.DataFrame:
    """Set the two calibration residuals so 2027 EBITDA/OCF at $5 and $7 match management's 2027/28 figures
    adjusted to 2027's lower volumes (derived targets), then report the fit and sensitivities."""
    CAL["ebitda_resid_bn"] = 0.0
    CAL["ocf_resid_bn"] = 0.0
    # derived 2027 targets: mgmt avg 2027/28 minus volume gap (3.85 vs 3.70 bn lbs Cu; ~1.1 vs 1.0 Moz Au)
    tgt_e = {5.0: F("ebitda_2728_at5") - 0.15 * 2.0 - 0.38, 7.0: F("ebitda_2728_at7") - 0.15 * 4.0 - 0.38}
    tgt_o = {5.0: F("ocf_2728_at5") - 0.15 * 2.0 * 0.78 - 0.27, 7.0: F("ocf_2728_at7") - 0.15 * 4.0 * 0.78 - 0.27}
    e = {p: float(run(_flat_scen(p))["ebitda"][0]) for p in tgt_e}
    CAL["ebitda_resid_bn"] = float(np.mean([e[p] - tgt_e[p] for p in tgt_e]))
    o = {p: float(run(_flat_scen(p))["ocf"][0]) for p in tgt_o}
    CAL["ocf_resid_bn"] = float(np.mean([tgt_o[p] - o[p] for p in tgt_o]))
    add("cal_ebitda_resid", round(CAL["ebitda_resid_bn"], 3), "USD bn", "derived", "calibration (firm.calibrate)",
        "other cash costs / scope residual so 2027 EBITDA matches management-derived targets at $5 and $7")
    add("cal_ocf_resid", round(CAL["ocf_resid_bn"], 3), "USD bn", "derived", "calibration (firm.calibrate)",
        "deferred tax / working-capital residual to match OCF targets")
    rows = []
    for p in (4.0, 5.0, 6.0, 6.5, 7.0, 8.0):
        r = run(_flat_scen(p))
        rows.append({"copper_usd_lb": p, "ebitda_model": float(r["ebitda"][0]), "ocf_model": float(r["ocf"][0]),
                     "acf_model": float(r["acf"][0]), "nd_end_model": float(r["nd_end"][0]),
                     "ebitda_target": tgt_e.get(p), "ocf_target": tgt_o.get(p)})
    df = pd.DataFrame(rows)
    d = run(_flat_scen(6.6)); u = run(_flat_scen(6.5))
    sens = {"ebitda_per_0.10": float(d["ebitda"][0] - u["ebitda"][0]) * 1000,
            "ocf_per_0.10": float(d["ocf"][0] - u["ocf"][0]) * 1000,
            "acf_per_0.10": float(d["acf"][0] - u["acf"][0]) * 1000}
    au = run(_flat_scen(6.5, au=4100)); mo = run(_flat_scen(6.5, mo=33))
    sens["ebitda_per_100_gold"] = float(au["ebitda"][0] - u["ebitda"][0]) * 1000
    sens["ebitda_per_1_moly"] = float(mo["ebitda"][0] - u["ebitda"][0]) * 1000
    df.attrs["sens"] = sens
    return df


def metrics(o: dict, base: dict | None = None) -> dict:
    """Risk metrics of a run (all $bn unless stated)."""
    acf, ocf, ebitda, nd = o["acf"], o["ocf"], o["ebitda"], o["nd_end"]
    q = lambda x, p: float(np.quantile(x, p))
    def es(x, p=0.05):
        t = np.quantile(x, p)
        return float(x[x <= t].mean())
    m = {"ebitda_mean": float(ebitda.mean()), "ebitda_sd": float(ebitda.std()), "ebitda_p05": q(ebitda, 0.05),
         "ocf_mean": float(ocf.mean()), "ocf_sd": float(ocf.std()), "ocf_p05": q(ocf, 0.05), "ocf_p01": q(ocf, 0.01),
         "cfar95_ocf": float(ocf.mean() - q(ocf, 0.05)),
         "acf_mean": float(acf.mean()), "acf_sd": float(acf.std()), "acf_p05": q(acf, 0.05), "acf_es05": es(acf),
         "p_acf_neg": float((acf < 0).mean()),
         "p_nd_gt3": float((nd > 3.0).mean()), "p_nd_gt4": float((nd > 4.0).mean()),
         "nd_end_p95": q(nd, 0.95), "nd_ebitda_p95": q(o["nd_ebitda"], 0.95),
         "p_nd_ebitda_gt1": float((o["nd_ebitda"] > 1.0).mean()),
         "sh_returns_mean": float(o["sh_returns"].mean()), "sh_returns_p05": q(o["sh_returns"], 0.05),
         "shortfall_mean": float(o["shortfall"].mean()), "p_shortfall": float((o["shortfall"] > 0).mean()),
         "hedge_pretax_mean": float(o["hedge_pretax"].mean()), "hedge_pretax_p05": q(o["hedge_pretax"], 0.05),
         "hedge_pretax_p95": q(o["hedge_pretax"], 0.95), "ocf_upside_p95": q(ocf, 0.95)}
    if base is not None:
        m["var_reduction_ocf"] = float(1 - ocf.var() / base["ocf"].var())
        m["delta_mean_ocf"] = float(ocf.mean() - base["ocf"].mean())
        m["delta_p05_ocf"] = float(q(ocf, 0.05) - q(base["ocf"], 0.05))
        m["delta_p95_ocf"] = float(q(ocf, 0.95) - q(base["ocf"], 0.95))
        m["delta_acf_es05"] = float(es(acf) - es(base["acf"]))
    return m

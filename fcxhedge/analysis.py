"""Run the full case: every table and number of the report comes out of `run()` (saved to out/)."""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import pickle
import time

import numpy as np
import pandas as pd

from . import OUT, backtest, credit, exposure as ex, facts, firm, hedges as hg, market as mk, peers, prices as pr
from . import scenarios as scn

RATIOS = [0.25, 0.50, 0.75, 1.00]
KEY_STRATS = ["swap", "futures_comex", "put_80", "put_70", "ps_90_70", "collar_90", "seagull_90_70"]


def _freeze(sc, keep: set[str]):
    """Copy of a scenario set where only the factors in `keep` vary (others at their expected values)."""
    s = copy.copy(sc)
    n = sc.n
    ratio_path = sc.lme_avg / sc.comex_avg                         # path-wise LME/COMEX (basis)
    if "copper" not in keep:
        s.comex_avg = np.broadcast_to(sc.F0, (n, 12)).copy()
        s.Y = np.zeros_like(sc.Y)
    if "basis" in keep:
        s.lme_avg = s.comex_avg * ratio_path
    else:
        s.lme_avg = s.comex_avg * ratio_path.mean(0)[None, :]
    if "gold" not in keep:
        s.gold_avg = np.broadcast_to(sc.gold_avg.mean(0), (n, 12)).copy()
    if "moly" not in keep:
        s.moly_avg = np.broadcast_to(sc.moly_avg.mean(0), (n, 12)).copy()
    if "energy" not in keep:
        s.wti_avg = np.broadcast_to(sc.wti_avg.mean(0), (n, 12)).copy()
    if "fx" not in keep:
        s.fx = {k: np.ones((n, 12)) for k in sc.fx}
    if "volume" not in keep:
        s.vol = {k: np.ones((n, 12)) for k in sc.vol}
    return s


def risk_attribution(sc) -> pd.DataFrame:
    full = firm.run(sc)["ocf"]
    rows = []
    for f in ["copper", "gold", "moly", "energy", "fx", "basis", "volume"]:
        o = firm.run(_freeze(sc, {f}))["ocf"]
        rows.append({"factor": f, "ocf_sd_bn": float(o.std()), "ocf_p05_loss_bn": float(o.mean() - np.quantile(o, 0.05))})
    df = pd.DataFrame(rows)
    df["share_of_sum_var"] = df["ocf_sd_bn"] ** 2 / (df["ocf_sd_bn"] ** 2).sum()
    df.attrs["total_sd"] = float(full.std())
    return df.sort_values("ocf_sd_bn", ascending=False).reset_index(drop=True)


def risk_register(attr: pd.DataFrame, debt_tot: dict) -> pd.DataFrame:
    gc = mk.futures("GC")
    hg_oi = mk.futures("HG")
    oi_hg_2027 = float(hg_oi[hg_oi["month"].astype(str).str.startswith("2027")]["oi"].sum())
    oi_gc = float(gc["oi"].sum())
    sd = attr.set_index("factor")["ocf_sd_bn"]
    rows = [
        ("Copper price", sd["copper"], "COMEX HG futures/options (2027 OI %d contracts = %.1f bn lbs), LME futures/TAPOs, "
         "bank average-price swaps & options" % (oi_hg_2027, oi_hg_2027 * 25000 / 1e9), "high", "COMEX vs LME basis; volume",
         "Hedge (chosen)"),
        ("Gold price (by-product)", sd["gold"], f"COMEX GC futures/options (total OI {oi_gc:,.0f} contracts), LBMA forwards",
         "high", "~97% of gold from one mine (PTFI): volume/outage correlated", "Second hedgeable risk - not hedged"),
        ("Molybdenum price", sd["moly"], "no liquid exchange market (LME moly futures illiquid; Platts-based OTC only)",
         "low", "large basis to any proxy", "Not practically hedgeable"),
        ("Energy (diesel/power)", sd["energy"], "NYMEX WTI/ULSD futures & swaps (deep market)", "high",
         "energy only ~17% of site costs; power under long-term contracts", "Hedgeable, small"),
        ("FX on local costs (IDR, PEN, CLP, AUD, EUR)", sd["fx"], "FX forwards / NDFs (IDR, PEN, CLP non-deliverable)", "medium",
         "natural hedge: commodity FX rise with copper", "Hedgeable, small"),
        ("COMEX-LME basis (tariffs)", sd["basis"], "COMEX/LME spread trades", "medium", "policy jump risk", "Managed by matching the reference"),
        ("Volume / operations (Grasberg)", sd["volume"], "none in financial markets: property & BI insurance (cap $1.0bn after $0.5bn "
         "deductible), no political-risk insurance (10-K)", "-", "-", "Not hedgeable - drives hedge SIZE"),
        ("Interest rates", abs(debt_tot["cash_dv01_musd_pa"]) * 100 / 1000, "IRS/futures (deep)", "high",
         "93% fixed debt; net floating ASSET position (cash > floating debt)", "Cash-flow risk negligible"),
        ("Credit spread (refinancing)", debt_tot["cs01_musd"] * 0 + 1313 * 0.01 / 1000, "CDS on own name not meaningful", "-",
         "$1.3bn 2027 maturities: +100bp = +$13m p.a.", "Negligible for 2027"),
    ]
    df = pd.DataFrame(rows, columns=["risk", "ocf_sd_bn_2027", "instruments", "liquidity", "basis_or_issue", "verdict"])
    return df


def liquidity_table(base: str = "secure") -> pd.DataFrame:
    f = mk.futures("HG")
    f27 = f[f["month"].astype(str).str.startswith("2027")][["local", "month", "settle", "oi", "volume"]].copy()
    plan = ex.hedge_base(base).sum(axis=1)
    tot = ex.hedge_base("total").sum(axis=1)
    f27["fcx_secure_mlbs"] = [float(plan.loc[m]) for m in f27["month"]]
    f27["fcx_total_mlbs"] = [float(tot.loc[m]) for m in f27["month"]]
    for r in (0.25, 0.5, 1.0):
        f27[f"contracts_{int(r * 100)}pct_secure"] = f27["fcx_secure_mlbs"] * 1e6 * r / hg.CONTRACT_LBS
    f27["contracts_100pct_total"] = f27["fcx_total_mlbs"] * 1e6 / hg.CONTRACT_LBS
    f27["share_of_oi_50pct_secure"] = f27["contracts_50pct_secure"] / f27["oi"]
    return f27


def vol_table(garch_meta: dict) -> pd.DataFrame:
    rv = mk.realized_vols()
    rows = [("Implied ATM, Mar-2027 options", mk.implied_vol(1.0, 0.36)), ("Implied ATM, Jun-2027", mk.implied_vol(1.0, 0.62)),
            ("Implied ATM, Dec-2027", mk.implied_vol(1.0, 1.13)), ("Implied 80% put, Dec-2027", mk.implied_vol(0.8, 1.13)),
            ("Realised 1y", rv["1y"]), ("Realised 2y", rv["2y"]), ("Realised 5y", rv["5y"]), ("Realised 10y", rv["10y"]),
            ("Realised 2000-2026", rv["full_2000"]), ("EWMA (lambda 0.94) today", rv["ewma_094"]),
            ("GARCH(1,1)-t conditional today", garch_meta.get("cond_vol_now")),
            ("GARCH(1,1)-t long-run", garch_meta.get("uncond_vol"))]
    return pd.DataFrame(rows, columns=["measure", "vol"])


def smile_table() -> pd.DataFrame:
    rows = []
    for s in mk.smiles():
        if s.expiry.year != 2027 or s.expiry.month not in (3, 6, 9, 12):
            continue
        r = {"expiry": s.expiry, "underlying": s.und, "F": s.F, "T": s.T}
        for k in (0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3):
            r[f"iv_{int(k * 100)}"] = float(s.iv([k * s.F])[0])
        r["sabr_rho"] = s.sabr.rho if s.sabr else None
        r["sabr_rmse_volpts"] = s.sabr.rmse_pts if s.sabr else None
        r["ib_minus_own_iv_median"] = float(np.nanmedian(s.ib_ivs - s.ivs))
        rows.append(r)
    return pd.DataFrame(rows)


def implied_moments() -> pd.DataFrame:
    """qmoms (Vilkov) risk-neutral moments per 2027 quarter-end expiry: model-free variance, semi-variances, skew."""
    from .tools import qmoms_moments
    curve, _ = mk.ust_curve()
    rows = []
    for s in mk.smiles():
        if s.expiry.year != 2027:
            continue
        mnes = np.linspace(0.5, 1.6, 45)
        iv = s.iv(mnes * s.F)
        days = (s.expiry - mk.ASOF).days
        m = qmoms_moments(mnes, iv, days, float(curve.zero(s.T)))
        if not m:
            continue
        rows.append({"expiry": s.expiry, "days": days, **{k: m.get(k) for k in
                     ("mfiv_bkm", "mfiv_bjn", "smfiv", "mfis", "mfik", "rix", "tlm_sigma", "slopedn", "slopeup",
                      "up_mfiv", "dn_mfiv") if k in m}})
    return pd.DataFrame(rows)


def density_dec27() -> dict | None:
    from .tools import chain_density
    s = [x for x in mk.smiles() if x.expiry.year == 2027 and x.expiry.month == 12][0]
    curve, _ = mk.ust_curve()
    r = float(curve.zero(s.T))
    S = s.F * math.exp(-r * s.T)
    return chain_density(s.strikes, s.ivs, S, s.T, r)


def strategy_grid(scens: dict, pricer, base: str = "secure") -> pd.DataFrame:
    rows = []
    for name, sc in scens.items():
        b = firm.run(sc)
        bm = firm.metrics(b)
        rows.append({"approach": name, "strategy": "unhedged", "ratio": 0.0, "base": base, "premium_musd": 0.0,
                     "hedged_mlbs": 0.0, **bm, "margin_p95": 0.0, "margin_p99": 0.0, "im_musd": 0.0, "collateral_p95": 0.0})
        for st in hg.STRATEGIES[1:]:
            for r in RATIOS:
                h = hg.build(sc, st, r, pricer, base)
                o = firm.run(sc, h)
                m = firm.metrics(o, b)
                rows.append({"approach": name, "strategy": st.key, "ratio": r, "base": base,
                             "premium_musd": h.total_premium, "hedged_mlbs": h.total_volume, **m,
                             "margin_p95": float(np.quantile(h.margin_peak, 0.95)) if h.margin_peak is not None else 0.0,
                             "margin_p99": float(np.quantile(h.margin_peak, 0.99)) if h.margin_peak is not None else 0.0,
                             "im_musd": h.im,
                             "collateral_p95": float(np.quantile(h.collateral_peak, 0.95)) if h.collateral_peak is not None else 0.0})
    return pd.DataFrame(rows)


def min_variance(sc, pricer) -> pd.DataFrame:
    """Minimum-variance hedge ratio (Topic 3) in cash-flow terms: regress OCF(unhedged) on the after-tax OCF effect of a
    100% matched swap, per segment and in total. h* = -Cov(OCF_u, X) / Var(X)."""
    base = firm.run(sc)
    h = hg.build(sc, hg.S_BY_KEY["swap"], 1.0, pricer, "total")
    out = []
    for seg in ["US", "SA", "ID", "ALL"]:
        if seg == "ALL":
            y = base["ocf"]
            X = firm.run(sc, h)["ocf"] - y                             # after-tax effect on group OCF
        else:                                                          # segment's own pre-tax cash flow
            y = base[f"ebitda_{seg}"]
            X = h.payoff[seg].sum(1) / 1000 - h.premium[seg] / 1000
        hstar = -np.cov(y, X)[0, 1] / X.var()
        out.append({"segment": seg, "h_star": float(hstar),
                    "var_reduction_at_h_star": float(1 - np.var(y + hstar * X) / np.var(y)),
                    "var_reduction_at_1": float(1 - np.var(y + X) / np.var(y)),
                    "corr": float(np.corrcoef(y, X)[0, 1])})
    return pd.DataFrame(out)


def drift_sensitivity(pricer) -> pd.DataFrame:
    rows = []
    for d in (-0.10, 0.0, 0.05, 0.10):
        sc = pr.generate("hist_gbm", n=10000, seed=11, drift_ann=d)
        b = firm.run(sc)
        for key in ("swap", "put_80", "put_70", "collar_90", "ps_90_70"):
            h = hg.build(sc, hg.S_BY_KEY[key], 0.5, pricer, "secure")
            o = firm.run(sc, h)
            rows.append({"drift": d, "strategy": key, "delta_mean_ocf_bn": float(o["ocf"].mean() - b["ocf"].mean()),
                         "delta_p05_ocf_bn": float(np.quantile(o["ocf"], 0.05) - np.quantile(b["ocf"], 0.05))})
    return pd.DataFrame(rows)


def balance_sheet_view(sc, pricer, strategies=("unhedged", "swap", "put_80", "put_70", "ps_90_70", "collar_90")) -> pd.DataFrame:
    """'Hedged version of our balance sheet': YE2027 cash, net debt, ND/EBITDA, shareholder returns, attributable FCF."""
    rows = []
    b = firm.run(sc)
    for key in strategies:
        h = None if key == "unhedged" else hg.build(sc, hg.S_BY_KEY[key], 0.5, pricer, "secure")
        o = b if h is None else firm.run(sc, h)
        for q in (0.01, 0.05, 0.25, 0.5, 0.75, 0.95):
            rows.append({"strategy": key, "quantile": q, "cash_end": float(np.quantile(o["cash_end"], q)),
                         "nd_end_ex_smelter": float(np.quantile(o["nd_end"], 1 - q)),
                         "nd_ebitda": float(np.quantile(o["nd_ebitda"], 1 - q)),
                         "ocf": float(np.quantile(o["ocf"], q)), "acf": float(np.quantile(o["acf"], q)),
                         "sh_returns": float(np.quantile(o["sh_returns"], q)), "ebitda": float(np.quantile(o["ebitda"], q))})
    return pd.DataFrame(rows)


def deadweight_value(grid: pd.DataFrame, approach: str = "bootstrap_equal") -> pd.DataFrame:
    """Cost-benefit with a deadweight cost of external finance (Froot-Scharfstein-Stein): value = dE[OCF] + lam x dE[shortfall]."""
    g = grid[(grid.approach == approach) & (grid.ratio.isin([0.0, 0.5]))]
    base = g[g.strategy == "unhedged"].iloc[0]
    rows = []
    for _, r in g.iterrows():
        for lam in (0.0, 0.1, 0.25, 0.5, 1.0):
            v = (r["ocf_mean"] - base["ocf_mean"]) + lam * (base["shortfall_mean"] - r["shortfall_mean"])
            rows.append({"strategy": r["strategy"], "ratio": r["ratio"], "lambda": lam, "net_value_bn": v,
                         "expected_cost_bn": base["ocf_mean"] - r["ocf_mean"],
                         "shortfall_reduction_bn": base["shortfall_mean"] - r["shortfall_mean"]})
    return pd.DataFrame(rows)


def run(n: int = 20_000, n_q: int = 60_000, save: bool = True) -> dict:
    t0 = time.time()
    OUT.mkdir(exist_ok=True)
    R: dict = {"meta": {"asof_settlement": str(mk.ASOF), "pulled": "2026-11-12", "n_paths": n, "n_pricing": n_q}}
    R["calibration"] = firm.calibrate()
    R["calibration_sens"] = R["calibration"].attrs["sens"]
    R["exposure_monthly"] = ex.monthly_plan()
    R["exposure_quarterly"] = ex.quarterly()
    R["exposure_check"] = ex.check()
    R["futures_HG"] = mk.futures("HG")
    R["futures_GC"] = mk.futures("GC")
    R["lme_last"] = mk.history()[["lme_cash", "lme_3m"]].dropna().iloc[-1].to_dict()
    R["basis_by_year"] = mk.comex_lme_basis()["basis"].resample("YE").mean()
    R["smile_table"] = smile_table()
    R["option_spreads"] = mk.option_spread_table()
    R["ust_par"] = mk.ust_par()
    try:
        R["implied_moments"] = implied_moments()
    except Exception as e:  # noqa: BLE001
        R["implied_moments"] = pd.DataFrame({"error": [repr(e)]})
    R["density_dec27"] = density_dec27()
    R["liquidity"] = liquidity_table()
    print(f"[{time.time() - t0:5.0f}s] market done", flush=True)

    q = pr.generate("market_skew", n=n_q, seed=7)
    pricer = hg.Pricer(q)
    R["pricing"] = hg.pricing_table(pricer)
    R["pricing_puts_by_month"] = pd.DataFrame({"month": [str(m) for m in ex.MONTHS], "F": pricer.F,
                                               **{f"put_{int(k * 100)}": pricer.put(k) for k in (1.0, 0.9, 0.8, 0.7)},
                                               "listed_put_80": pricer.listed_european_put(0.8)})
    R["skew_map"] = q.meta.get("smile_map")
    print(f"[{time.time() - t0:5.0f}s] pricing done", flush=True)

    scens = {}
    for a, v in pr.APPROACHES:
        sc = pr.generate(a, n=n, view=v)
        scens[sc.name] = sc
    R["approach_summary"] = pd.DataFrame([s.summary() for s in scens.values()])
    R["approach_meta"] = {k: {kk: vv for kk, vv in s.meta.items() if kk not in ("smile_map",)} for k, s in scens.items()}
    views = []
    for v in pr.BOOT_VIEWS:
        s = pr.generate("bootstrap", n=10000, view=v, seed=5)
        d = s.summary(); d.update({"view": v, "ess_days": s.meta.get("ess_days")})
        b = firm.run(s)
        d.update({"ocf_mean": float(b["ocf"].mean()), "ocf_p05": float(np.quantile(b["ocf"], 0.05)),
                  "p_acf_neg": float((b["acf"] < 0).mean())})
        views.append(d)
    R["bootstrap_views"] = pd.DataFrame(views)
    R["vol_table"] = vol_table(scens["garch"].meta)
    R["corr"] = pr.weekly_corr()
    R["basis_params"] = pr.basis_params()
    print(f"[{time.time() - t0:5.0f}s] scenarios done", flush=True)

    P = scens["bootstrap_equal"]
    R["risk_attribution"] = risk_attribution(P)
    debt, dtot = credit.analyse_debt()
    R["risk_register"] = risk_register(R["risk_attribution"], dtot)
    R["unhedged_dist"] = {k: firm.metrics(firm.run(s)) for k, s in scens.items()}
    R["grid"] = strategy_grid(scens, pricer, "secure")
    R["grid_total"] = strategy_grid({"bootstrap_equal": P}, pricer, "total")
    R["grid_attrib"] = strategy_grid({"bootstrap_equal": P}, pricer, "attributable")
    print(f"[{time.time() - t0:5.0f}s] grid done", flush=True)
    R["min_variance"] = {k: min_variance(s, pricer) for k, s in scens.items() if k in ("market", "bootstrap_equal", "garch")}
    R["drift"] = drift_sensitivity(pricer)
    R["balance_sheet"] = balance_sheet_view(P, pricer)
    R["deadweight"] = deadweight_value(R["grid"])
    R["events"] = scn.run_events(pricer, KEY_STRATS, 0.5, "secure")
    R["debt"] = debt
    R["debt_totals"] = dtot
    R["debt_shocks"] = credit.shock_table(debt)
    R["spread_hist"] = credit.spread_history()
    vr = R["grid"].query("approach=='bootstrap_equal' and strategy=='swap' and ratio==0.5")["var_reduction_ocf"].iloc[0]
    # 2027 cash flows are ~5% of enterprise value -> share of asset variance a one-year hedge can remove
    R["merton"] = credit.merton_table(hedge_vol_reduction=0.05 * vr)
    R["peers"] = peers.stats()
    R["fqm_beta"] = peers.rolling_beta()
    R["fqm_bonds"] = peers.fqm_bonds()
    R["backtest_annual"] = backtest.run()
    R["backtest_layered"] = backtest.run_layered()
    lay = R["backtest_layered"].copy(); lay["unhedged_rev_vs_fwd_bn"] = -lay["swap_bn"]
    R["backtest_summary_annual"] = backtest.summary(R["backtest_annual"])
    R["backtest_summary_layered"] = backtest.summary(lay)
    R["facts"] = facts.table()
    # keep a few paths for charts
    R["paths"] = {k: {"comex_avg_mean": s.comex_avg.mean(1)[:20000], "ocf_unhedged": firm.run(s)["ocf"]} for k, s in scens.items()}
    for key in ("swap", "put_80", "put_70", "ps_90_70", "collar_90"):
        h = hg.build(P, hg.S_BY_KEY[key], 0.5, pricer, "secure")
        R["paths"]["bootstrap_equal"][f"ocf_{key}"] = firm.run(P, h)["ocf"]
        if key == "swap":
            R["paths"]["bootstrap_equal"]["margin_swap"] = h.margin_peak
    R["fan"] = {"dates": [str(d.date()) for d in P.dates],
                "q": np.quantile(P.comex_avg, [0.05, 0.25, 0.5, 0.75, 0.95], axis=0).tolist(),
                "q_market": np.quantile(scens["market_skew"].comex_avg, [0.05, 0.25, 0.5, 0.75, 0.95], axis=0).tolist(),
                "F0": P.F0.tolist()}
    R["strike_schedule"] = {key: hg.build(P, hg.S_BY_KEY[key], 0.5, pricer, "secure").strikes for key in
                            ("put_80", "put_70", "ps_90_70", "collar_90", "seagull_90_70")}
    R["meta"]["runtime_s"] = time.time() - t0
    if save:
        with open(OUT / "results.pkl", "wb") as f:
            pickle.dump(R, f)
        xl = OUT / "FCX_hedge_tables.xlsx"
        with pd.ExcelWriter(xl) as w:
            for k, v in R.items():
                if isinstance(v, pd.DataFrame) and len(v):
                    v2 = v.copy()
                    for c in v2.columns:
                        if v2[c].dtype == object:
                            v2[c] = v2[c].astype(str)
                    v2.to_excel(w, sheet_name=k[:31], index=False)
    print(f"[{time.time() - t0:5.0f}s] all done", flush=True)
    return R

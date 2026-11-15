"""Figures for the report (PNG, 200 dpi) from out/results.pkl."""
from __future__ import annotations

import math

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import OUT, market as mk, exposure as ex, hedges as hg

FIG = OUT / "figs"
C = {"navy": "#1f3b5a", "teal": "#2a7f7f", "amber": "#d08c1a", "red": "#b03a2e", "grey": "#7f8c8d",
     "green": "#2e7d4f", "light": "#c9d6df", "purple": "#6c4f8f"}
SC = {"unhedged": C["grey"], "swap": C["navy"], "futures_comex": "#4a6fa5", "put_80": C["teal"], "put_70": C["green"],
      "ps_90_70": C["amber"], "collar_90": C["red"], "seagull_90_70": C["purple"], "put_90": "#3c9d9b",
      "put_atm": "#155e63", "collar_80": "#d9776c"}
LBL = {s.key: s.label for s in hg.STRATEGIES}
SHORT = {"unhedged": "Unhedged", "swap": "Swaps", "futures_comex": "COMEX futures", "put_atm": "Put ATM", "put_90": "Put 90%",
         "put_80": "Put 80%", "put_70": "Put 70%", "ps_90_70": "Put spread 90/70", "collar_90": "Collar 90%",
         "collar_80": "Collar 80%", "seagull_90_70": "Seagull 90/70"}


def _style():
    plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.25, "legend.fontsize": 8,
                         "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200, "font.family": "DejaVu Sans"})


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight")
    plt.close(fig)
    return FIG / f"{name}.png"


def exposure(R):
    m = R["exposure_monthly"]
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    x = np.arange(12)
    b = np.zeros(12)
    for s, col in zip(ex.SEG, [C["navy"], C["teal"], C["amber"]]):
        ax.bar(x, m[s].values, bottom=b, color=col, label=ex.SEG_NAME[s], width=0.75)
        b += m[s].values
    ax.set_xticks(x, [p.strftime("%b") for p in m.index])
    ax.set_ylabel("Mlbs copper sold")
    ax2 = ax.twinx(); ax2.plot(x, ex.ID_RAMP * 100, color=C["red"], marker="o", ms=3, lw=1.2, label="PTFI capacity (rhs)")
    ax2.set_ylim(60, 105); ax2.set_ylabel("% of PTFI capacity"); ax2.grid(False)
    ax.set_title("2027 sales pathway: 3,700 Mlbs (guidance) - monthly by segment")
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", ncol=2)
    return _save(fig, "01_exposure")


def curve(R):
    f = R["futures_HG"]; f = f[f["settle"].notna()]
    fig, ax = plt.subplots(figsize=(7.2, 2.9))
    ax.plot(f["expiry_date"], f["settle"], color=C["navy"], marker="o", ms=3, label="COMEX HG settlement 11-Nov-2026")
    l = R["lme_last"]
    ax.scatter([pd.Timestamp("2026-11-13"), pd.Timestamp("2027-02-11")], [l["lme_cash"], l["lme_3m"]], color=C["amber"], zorder=5,
               label="LME cash / 3-month (11-Nov-2026)")
    ax2 = ax.twinx(); ax2.bar(f["expiry_date"], f["oi"] / 1000, width=12, color=C["light"], alpha=0.8, label="open interest (k, rhs)")
    ax2.grid(False); ax2.set_ylabel("open interest, '000 contracts")
    ax.set_zorder(ax2.get_zorder() + 1); ax.patch.set_visible(False)
    ax.set_ylabel("$/lb"); ax.set_title("Copper forward curve: contango on COMEX, liquidity concentrated in Mar/May/Jul/Dec")
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left")
    return _save(fig, "02_curve")


def vols(R):
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.9))
    sl = [s for s in mk.smiles()]
    axs[0].plot([s.expiry for s in sl], [s.atm for s in sl], color=C["navy"], marker="o", ms=3, label="implied ATM (IB settlements)")
    vt = R["vol_table"].set_index("measure")["vol"]
    for lab, col in (("Realised 1y", C["teal"]), ("Realised 2000-2026", C["grey"]), ("EWMA (lambda 0.94) today", C["amber"])):
        axs[0].axhline(vt[lab], color=col, ls="--", lw=1, label=lab)
    axs[0].set_title("Vol term structure"); axs[0].set_ylabel("annualised vol"); axs[0].legend(fontsize=7)
    axs[0].tick_params(axis="x", rotation=45)
    for s, col in zip([x for x in sl if x.expiry.month in (3, 6, 12) and x.expiry.year == 2027], [C["teal"], C["amber"], C["navy"]]):
        k = np.linspace(0.6, 1.45, 60)
        axs[1].plot(k * 100, s.iv(k * s.F), color=col, label=f"{s.expiry:%b-%Y} (SABR)")
        axs[1].scatter(s.strikes / s.F * 100, s.ivs, color=col, s=8)
    axs[1].set_title("Smile: puts priced richer (crash insurance)"); axs[1].set_xlabel("strike, % of forward"); axs[1].legend()
    return _save(fig, "03_vols")


def density(R):
    d = R["density_dec27"]
    if not d:
        return None
    K, f = np.array(d["strikes"]), np.array(d["density"])
    F, T, sd = d["forward"], d["T"], d["sd_log"]
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    ax.plot(K, f, color=C["navy"], label="risk-neutral density from smile (Breeden-Litzenberger)")
    ln = 1 / (K * sd * np.sqrt(2 * np.pi)) * np.exp(-(np.log(K / F) + 0.5 * sd ** 2) ** 2 / (2 * sd ** 2))
    ax.plot(K, ln / np.trapezoid(ln, K), color=C["grey"], ls="--", label="lognormal, same ATM vol")
    ax.axvline(F, color=C["amber"], lw=1, label=f"forward {F:.2f}")
    ax.set_xlim(2.5, 13); ax.set_xlabel("HGH8 price at Dec-2027 option expiry ($/lb)"); ax.legend(fontsize=7)
    ax.set_title("What the option market prices for end-2027")
    return _save(fig, "04_density")


def approaches(R):
    paths = R["paths"]
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 3.0))
    names = list(paths)
    cols = [C["navy"], C["teal"], C["grey"], C["amber"], C["purple"], C["red"]]
    bins = np.linspace(2.5, 11, 70)
    for nme, col in zip(names, cols):
        axs[0].hist(paths[nme]["comex_avg_mean"], bins=bins, histtype="step", density=True, color=col, label=nme)
    axs[0].set_xlabel("2027 average COMEX price ($/lb)"); axs[0].set_title("Price distribution by approach"); axs[0].legend(fontsize=7)
    s = R["approach_summary"].set_index("approach")
    y = np.arange(len(s))
    axs[1].hlines(y, s["q01"], s["q99"], color=C["light"], lw=6)
    axs[1].hlines(y, s["q05"], s["q95"], color=C["teal"], lw=6)
    axs[1].plot(s["q50"], y, "|", color="k", ms=12)
    axs[1].set_yticks(y, s.index); axs[1].set_xlabel("$/lb: 1-99% (light), 5-95% (dark), median")
    axs[1].set_title("Tails differ - the centre does not")
    return _save(fig, "05_approaches")


def risk_bar(R):
    a = R["risk_attribution"]
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    col = [C["navy"] if f == "copper" else (C["amber"] if f == "gold" else C["light"]) for f in a["factor"]]
    ax.barh(a["factor"][::-1], a["ocf_sd_bn"][::-1], color=col[::-1])
    for i, (v, sh) in enumerate(zip(a["ocf_sd_bn"][::-1], a["share_of_sum_var"][::-1])):
        ax.text(v + 0.03, i, f"${v:.2f}bn  ({sh:.0%} of variance)", va="center", fontsize=8)
    ax.set_xlabel("standard deviation of 2027 operating cash flow if only this factor moves ($bn)")
    ax.set_xlim(0, a["ocf_sd_bn"].max() * 1.45)
    ax.set_title("Risk identification: copper dominates; gold is the largest liquid second risk")
    return _save(fig, "06_risk")


def payoffs(R):
    S = np.linspace(3, 10, 300); F = 6.5
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    pr = R["pricing"].set_index("structure")
    def put(k): return np.maximum(k * F - S, 0)
    ax.plot(S, S, color=C["grey"], ls=":", label="unhedged revenue")
    ax.plot(S, np.full_like(S, F), color=C["navy"], label="swap / future at forward")
    p80 = pr.loc[LBL["put_80"], "avg_cents_per_lb"] / 100
    ax.plot(S, S + put(0.8) - p80, color=C["teal"], label="put 80% (net of premium)")
    p70 = pr.loc[LBL["put_70"], "avg_cents_per_lb"] / 100
    ax.plot(S, S + put(0.7) - p70, color=C["green"], label="put 70% (net)")
    pps = pr.loc[LBL["ps_90_70"], "avg_cents_per_lb"] / 100
    ax.plot(S, S + put(0.9) - put(0.7) - pps, color=C["amber"], label="put spread 90/70 (net)")
    kc = pr.loc[LBL["collar_90"], "call_strike_pct_avg"]
    ax.plot(S, np.clip(S, 0.9 * F, kc * F), color=C["red"], label=f"zero-cost collar 90/{kc * 100:.0f}")
    ax.set_xlabel("monthly average price ($/lb)"); ax.set_ylabel("effective realised price ($/lb)")
    ax.set_title("Hedged price per lb: linear vs. asymmetric payoffs (forward 6.50)"); ax.legend(ncol=2, fontsize=7)
    return _save(fig, "07_payoffs")


def ocf_dist(R):
    p = R["paths"]["bootstrap_equal"]
    fig, ax = plt.subplots(figsize=(7.2, 3.0))
    bins = np.linspace(0, 26, 90)
    for k in ("ocf_unhedged", "ocf_swap", "ocf_put_80", "ocf_collar_90"):
        key = k.replace("ocf_", "")
        ax.hist(p[k], bins=bins, histtype="step", density=True, color=SC.get(key, C["grey"]), lw=1.4,
                label=SHORT.get(key, key) + ("" if key == "unhedged" else " (50% of secure volume)"))
    ax.set_xlabel("2027 operating cash flow ($bn)"); ax.set_title("2027 OCF distribution (historical-bootstrap world)")
    ax.legend()
    return _save(fig, "08_ocf_dist")


def ratio_curves(R):
    g = R["grid"]; g = g[g.approach == "bootstrap_equal"]
    u = g[g.strategy == "unhedged"].iloc[0]
    fig, axs = plt.subplots(1, 3, figsize=(7.4, 2.8))
    for key in ("swap", "put_80", "put_70", "ps_90_70", "collar_90", "seagull_90_70"):
        d = g[g.strategy == key].sort_values("ratio")
        r = np.concatenate([[0], d["ratio"]])
        axs[0].plot(r, np.concatenate([[u["ocf_p05"]], d["ocf_p05"]]), marker="o", ms=3, color=SC[key], label=SHORT[key])
        axs[1].plot(r, np.concatenate([[u["ocf_upside_p95"]], d["ocf_upside_p95"]]), marker="o", ms=3, color=SC[key])
        axs[2].plot(r, np.concatenate([[0], d["premium_musd"] / 1000]), marker="o", ms=3, color=SC[key])
    axs[0].set_title("Downside: OCF 5% quantile"); axs[1].set_title("Upside: OCF 95% quantile"); axs[2].set_title("Premium + costs ($bn)")
    for a in axs:
        a.set_xlabel("hedge ratio (of secure volume)")
    axs[0].set_ylabel("$bn"); axs[0].legend(fontsize=6.5)
    return _save(fig, "09_ratios")


def frontier(R):
    g = R["grid"]; g = g[g.approach == "bootstrap_equal"]
    fig, ax = plt.subplots(figsize=(7.2, 3.2))
    u = g[g.strategy == "unhedged"].iloc[0]
    for key, d in g[g.strategy != "unhedged"].groupby("strategy"):
        d = d.sort_values("ratio")
        ax.plot(d["delta_p95_ocf"], d["delta_p05_ocf"], marker="o", ms=3, color=SC.get(key, C["grey"]), label=SHORT.get(key, key))
        r = d[d.ratio == 0.5].iloc[0]
        ax.annotate("50%", (r["delta_p95_ocf"], r["delta_p05_ocf"]), fontsize=6, xytext=(3, 2), textcoords="offset points")
    ax.axhline(0, color="k", lw=0.6); ax.axvline(0, color="k", lw=0.6)
    ax.set_xlabel("Δ OCF 95% quantile ($bn) = upside given up")
    ax.set_ylabel("Δ OCF 5% quantile ($bn)\n= downside protected")
    ax.set_title("Protection vs. upside sacrificed (points: 25/50/75/100% of secure volume)")
    ax.legend(fontsize=6.5, ncol=2)
    return _save(fig, "10_frontier")


def events(R):
    e = R["events"]
    p = e.pivot_table(index="name", columns="strategy", values="delta_ocf_vs_unhedged")
    order = e.drop_duplicates("name").set_index("name")["cu_avg_2027"].sort_values().index
    cols = ["swap", "futures_comex", "collar_90", "seagull_90_70", "put_80", "put_70", "ps_90_70"]
    p = p.loc[order, cols]
    fig, ax = plt.subplots(figsize=(7.4, 4.2))
    im = ax.imshow(p.values, cmap="RdYlGn", vmin=-3.5, vmax=3.5, aspect="auto")
    ax.set_xticks(range(len(cols)), [SHORT[c] for c in cols], rotation=30, ha="right")
    lab = [f"{n[:46]}  (Cu {e[e.name == n]['cu_avg_2027'].iloc[0]:.2f})" for n in p.index]
    ax.set_yticks(range(len(p)), lab, fontsize=7)
    for i in range(p.shape[0]):
        for j in range(p.shape[1]):
            ax.text(j, i, f"{p.values[i, j]:+.1f}", ha="center", va="center", fontsize=7)
    ax.set_title("Concentration & event scenarios: hedge effect on 2027 OCF vs. unhedged ($bn, 50% of secure volume)")
    ax.grid(False)
    fig.colorbar(im, ax=ax, shrink=0.6)
    return _save(fig, "11_events")


def margin(R):
    p = R["paths"]["bootstrap_equal"]["margin_swap"] / 1000
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    ax.hist(p[p > 0], bins=60, color=C["navy"], alpha=0.8)
    for q, col in ((0.95, C["amber"]), (0.99, C["red"])):
        v = np.quantile(p, q); ax.axvline(v, color=col, label=f"{int(q * 100)}% quantile ${v:.1f}bn")
    ax.set_xlabel("peak cumulative variation margin during 2027 ($bn), linear hedge on 50% of secure volume")
    ax.set_title("Liquidity risk of linear hedges: margin calls arrive before the higher revenue"); ax.legend()
    return _save(fig, "12_margin")


def debt(R):
    d = R["debt"].sort_values("maturity")
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 2.8))
    col = {"FCX": C["navy"], "PTFI": C["amber"], "FMC": C["teal"]}
    axs[0].bar([f"{m.year}" for m in d["maturity"]], d["principal_musd"], color=[col[i] for i in d["issuer"]])
    axs[0].set_title("Senior notes by maturity ($m)"); axs[0].tick_params(axis="x", rotation=60)
    axs[1].scatter(d["years"], d["z_spread_bp"], c=[col[i] for i in d["issuer"]], s=d["dv01_musd"] * 40 + 10)
    for _, r in d.iterrows():
        axs[1].annotate(r["bond"].split()[0], (r["years"], r["z_spread_bp"]), fontsize=6)
    axs[1].set_xlabel("years to maturity"); axs[1].set_ylabel("Z-spread to UST (bp)"); axs[1].set_title("Spread curve (size = DV01)")
    return _save(fig, "13_debt")


def spreads(R):
    sh = R["spread_hist"]
    if sh is None:
        return None
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    ax.plot(sh.index, sh["avg_spread_bp"], color=C["navy"], label="avg FCX bond spread to UST (bp, IB bid yields)")
    ax2 = ax.twinx(); ax2.plot(sh.index, sh["comex"], color=C["amber"], label="COMEX copper ($/lb, rhs)"); ax2.grid(False)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax.legend(h1 + h2, l1 + l2, loc="upper right")
    ax.set_title("FCX credit spread vs. copper, Apr-Nov 2026")
    return _save(fig, "14_spreads")


def peers_fig(R):
    p = R["peers"]
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 3.0))
    hedger = p["hedging_policy"].str.contains("ollar|edg", case=False) & ~p["hedging_policy"].str.contains("No |not hedge|unhedged|does not", case=False)
    axs[0].scatter(p["nd_ebitda"].clip(-0.5, 8), p["beta_copper"], c=np.where(hedger, C["amber"], C["navy"]), s=30)
    for _, r in p.iterrows():
        axs[0].annotate(r["ticker"], (min(max(r["nd_ebitda"], -0.5), 8), r["beta_copper"]), fontsize=6.5, xytext=(2, 2), textcoords="offset points")
    axs[0].set_xlabel("net debt / EBITDA"); axs[0].set_ylabel("equity beta to copper (5y weekly)")
    axs[0].set_title("Peers: amber = hedges / has hedged")
    fb = R["fqm_beta"]
    axs[1].plot(fb.index, fb["beta"], color=C["amber"], label="First Quantum")
    axs[1].plot(fb.index, fb["fcx_beta"], color=C["navy"], label="FCX")
    axs[1].axvspan(pd.Timestamp("2024-01-01"), pd.Timestamp("2026-03-31"), color=C["light"], alpha=0.5, label="FQM collar programme (approx.)")
    axs[1].set_title("52-week beta to copper"); axs[1].legend(fontsize=7)
    return _save(fig, "15_peers")


def backtest_fig(R):
    b = R["backtest_layered"]
    fig, ax = plt.subplots(figsize=(7.4, 2.9))
    x = b["year"].values; w = 0.27
    ax.bar(x - w, b["swap_bn"], width=w, color=C["navy"], label="swaps")
    ax.bar(x, b["put80_bn"], width=w, color=C["teal"], label="put 80%")
    ax.bar(x + w, b["put70_bn"], width=w, color=C["green"], label="put 70%")
    ax2 = ax.twinx(); ax2.plot(x, b["realised_avg"], color=C["amber"], marker="o", ms=3, label="COMEX avg (rhs)"); ax2.grid(False)
    ax.axhline(0, color="k", lw=0.6)
    ax.set_ylabel("hedge P&L, net of premium ($bn)"); ax2.set_ylabel("$/lb")
    ax.set_title("What if FCX had hedged? Rolling 12/9/6/3-month layered programme on 50% of secure volume")
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax.legend(h1 + h2, l1 + l2, loc="upper left", ncol=4)
    return _save(fig, "16_backtest")


def balance(R):
    bs = R["balance_sheet"]
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 2.8))
    for key in ("unhedged", "swap", "put_80", "put_70", "ps_90_70", "collar_90"):
        d = bs[bs.strategy == key].sort_values("quantile")
        axs[0].plot(d["quantile"] * 100, d["nd_end_ex_smelter"], marker="o", ms=3, color=SC[key], label=SHORT[key])
        axs[1].plot(d["quantile"] * 100, d["sh_returns"], marker="o", ms=3, color=SC[key])
    axs[0].axhline(3.0, color=C["red"], ls="--", lw=1, label="net-debt target floor $3bn")
    axs[0].set_xlabel("adverse quantile (%)"); axs[0].set_ylabel("$bn"); axs[0].set_title("YE2027 net debt (ex smelter debt)")
    axs[0].legend(fontsize=6.5); axs[1].set_xlabel("quantile (%)"); axs[1].set_title("2027 shareholder distributions ($bn)")
    return _save(fig, "17_balance")


def fan(R):
    f = R["fan"]
    q = np.array(f["q"]); qm = np.array(f["q_market"])
    x = np.arange(12)
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    ax.fill_between(x, q[0], q[4], color=C["light"], alpha=0.7, label="historical bootstrap 5-95%")
    ax.fill_between(x, q[1], q[3], color=C["teal"], alpha=0.4, label="historical bootstrap 25-75%")
    ax.plot(x, qm[0], color=C["red"], ls="--", lw=1, label="market (smile) 5% / 95%")
    ax.plot(x, qm[4], color=C["red"], ls="--", lw=1)
    ax.plot(x, f["F0"], color=C["navy"], marker="o", ms=3, label="COMEX forward")
    ax.set_xticks(x, [m.strftime("%b") for m in ex.MONTHS]); ax.set_ylabel("monthly average $/lb")
    ax.set_title("2027 price pathway: forward and uncertainty bands"); ax.legend(fontsize=7, ncol=2)
    return _save(fig, "18_fan")


def all_figs(R) -> dict:
    _style()
    out = {}
    for fn in (exposure, curve, vols, density, approaches, risk_bar, payoffs, ocf_dist, ratio_curves, frontier, events,
               margin, debt, spreads, peers_fig, backtest_fig, balance, fan):
        try:
            out[fn.__name__] = fn(R)
        except Exception as e:  # noqa: BLE001
            print("chart failed", fn.__name__, repr(e))
    return out

"""Sensitivity of FCX's 2027 revenue and operating cash flow to copper ($/lb) and gold ($/oz): eight chart options.

Deterministic runs of the calibrated firm model at constant prices (firm.run on firm._flat_scen), as in
fcxhedge/sensitivity.py. One input moves, everything else stays at its base. The hedged lines use the recommended
programme (80% average-price puts on 50% of secure volume) and swaps with strikes and premia stored in
out/results.pkl - nothing is re-simulated.

Outputs: out/figs/sens/A_heat.png ... H_contour.png and the gallery out/FCX_Sensitivity_Options.pdf.
Run from the repository root:  python -m fcxhedge.sens_gallery
"""
from __future__ import annotations

import pickle

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer

from . import OUT, firm
from . import exposure as ex
from .hedges import COST

FIG = OUT / "figs" / "sens"
PDF = OUT / "FCX_Sensitivity_Options.pdf"
BLUE, AMBER, PURPLE, TEAL = "#2a5f96", "#b8740c", "#7a5cb8", "#00a3a3"     # validated categorical set (CVD-safe)
INK, MUTED, RED = "#333333", "#8a8a8a", "#b5452f"
DIV = LinearSegmentedColormap.from_list("div", [RED, "#f1f1ee", BLUE])      # diverging: two hues, neutral midpoint
SEQ = LinearSegmentedColormap.from_list("seq", ["#eef2f7", BLUE, "#16314f"])
REG = {"US": ("U.S. (COMEX)", BLUE), "SA": ("South America (LME)", TEAL), "ID": ("Indonesia (LME)", PURPLE)}


# ------------------------------------------------------------------------------------------------ model
def _scen(cu, au, mo=32.0, wti=1.0, fx=1.0, vol=1.0):
    s = firm._flat_scen(cu, au=au, mo=mo, fx=fx)
    s.wti_avg = np.full((1, 12), wti)
    s.vol = {k: np.full((1, 12), vol) for k in ex.SEG}
    return s


def _run(cu, au, hedge=None, **kw) -> dict:
    r = firm.run(_scen(cu, au, **kw), hedge=hedge)
    return {k: float(v[0]) for k, v in r.items() if isinstance(v, np.ndarray) and v.shape == (1,)}


class _Hedge:
    """Hedge cash flows for one constant-price scenario, in the format firm.run expects ($m)."""
    def __init__(self, payoff, premium):
        self.payoff, self.premium = payoff, premium


def _hedges(R: dict):
    vol = ex.hedge_base("secure") * 0.5                                  # recommended: 50% of secure volume
    pr = R["pricing"].set_index("structure")
    put_c = float(pr.loc["Bought puts, K = 80% forward", "avg_cents_per_lb"]
                  + pr.loc["Bought puts, K = 80% forward", "bid_ask_cost_cents"]) / 100
    K = {s: np.asarray(R["strike_schedule"]["put_80"][s]["put"]) for s in ex.SEG}
    F0 = np.asarray(R["fan"]["F0"])

    def puts(S):
        return _Hedge({s: (np.maximum(K[s] - S, 0) * vol[s].values)[None, :] for s in ex.SEG},
                      {s: put_c * float(vol[s].sum()) for s in ex.SEG})

    def swaps(S):
        return _Hedge({s: ((F0 - S) * vol[s].values)[None, :] for s in ex.SEG},
                      {s: COST["swap_spread_cents"] / 100 * float(vol[s].sum()) for s in ex.SEG})
    info = {"volume": float(vol.values.sum()), "premium": put_c * float(vol.values.sum()),
            "k_avg": float(np.mean(K["US"])), "k_min": float(K["US"].min()), "k_max": float(K["US"].max())}
    return puts, swaps, info


def compute(R: dict) -> dict:
    firm.calibrate()                                                     # deterministic; same residuals as the model run
    cu0 = float(np.mean(R["fan"]["F0"]))
    g = R["futures_GC"]
    au0 = float(g[g["month"].astype(str).str.startswith("2027")]["settle"].mean())
    base = _run(cu0, au0)
    D = {"cu0": cu0, "au0": au0, "base": base}

    # A / H: two-way grid of levels
    cu_rows = np.round(np.arange(8.50, 4.49, -0.50), 2)
    au_cols = au0 + np.arange(-1500, 1501, 500)
    D["heat"] = {m: np.array([[_run(c, a)[m] for a in au_cols] for c in cu_rows]) for m in ("revenue", "ocf")}
    D["cu_rows"], D["au_cols"] = cu_rows, au_cols
    cg, ag = np.linspace(3.75, 9.25, 45), np.linspace(au0 - 1700, au0 + 1700, 35)
    D["contour"] = (cg, ag, np.array([[_run(c, a)["ocf"] for a in ag] for c in cg]))

    # B: lines in price levels
    cu_x, au_x = np.arange(4.00, 9.001, 0.05), np.arange(au0 - 1500, au0 + 1501, 50)
    D["line_cu"] = pd.DataFrame([{"price": c, **{m: _run(c, au0)[m] - base[m] for m in ("revenue", "ocf")}} for c in cu_x])
    D["line_au"] = pd.DataFrame([{"price": a, **{m: _run(cu0, a)[m] - base[m] for m in ("revenue", "ocf")}} for a in au_x])

    # unit steps (gross -> net, by region)
    def step(cu, au):
        r = _run(cu, au)
        return {k: (r[k] - base[k]) * 1000 for k in base}               # $m
    D["d_cu1"], D["d_au100"], D["d_au1"] = step(cu0 + 1, au0), step(cu0, au0 + 100), step(cu0, au0 + 1)
    D["d_cu1pct"], D["d_au1pct"] = step(cu0 * 1.01, au0), step(cu0, au0 * 1.01)

    # C: hedged vs unhedged
    puts, swaps, info = _hedges(R)
    hx = np.arange(3.50, 9.001, 0.05)
    D["hedge"] = pd.DataFrame([{"price": c, "unhedged": _run(c, au0)["ocf"], "puts": _run(c, au0, hedge=puts(c))["ocf"],
                                "swaps": _run(c, au0, hedge=swaps(c))["ocf"]} for c in hx])
    D["hedge_info"] = info

    # E: tornado, +-10% of each driver, effect on OCF ($bn)
    drivers = [("Copper price", dict(cu=cu0 * 1.1), dict(cu=cu0 * 0.9), True),
               ("Sales volume (copper, Grasberg gold)", dict(vol=1.1), dict(vol=0.9), False),
               ("Gold price", dict(au=au0 * 1.1), dict(au=au0 * 0.9), True),
               ("Molybdenum price", dict(mo=32 * 1.1), dict(mo=32 * 0.9), False),
               ("Local currencies vs USD", dict(fx=1.1), dict(fx=0.9), True),
               ("Oil / energy cost", dict(wti=1.1), dict(wti=0.9), True)]
    rows = []
    for name, up, dn, hedgeable in drivers:
        u = _run(up.pop("cu", cu0), up.pop("au", au0), **up)["ocf"] - base["ocf"]
        d = _run(dn.pop("cu", cu0), dn.pop("au", au0), **dn)["ocf"] - base["ocf"]
        rows.append({"driver": name, "up10": u, "down10": d, "hedgeable": hedgeable})
    D["tornado"] = pd.DataFrame(rows).assign(rng=lambda x: (x.up10 - x.down10).abs()).sort_values("rng")

    # F: regional split of +$1/lb copper ($m), exact decomposition of the model's bridge
    plan = ex.monthly_plan()
    reg = {}
    for s in ex.SEG:
        rev = float(plan[s].sum()) * (1 + firm.A["premium"][s])
        de = D["d_cu1"][f"ebitda_{s}"]
        tax = firm.A["tax"][s] * de
        nci = (1 - ex.OWN[s]) * firm.A["nci_payout"] * (de - tax) if s != "US" else 0.0
        reg[s] = {"revenue": rev, "ebitda": de, "ocf": de - tax, "acf": de - tax - nci}
    D["region"] = pd.DataFrame(reg).T
    chk = D["region"].sum()
    assert abs(chk["ocf"] - D["d_cu1"]["ocf"]) < 0.5 and abs(chk["acf"] - D["d_cu1"]["acf"]) < 0.5, chk
    return D


# ------------------------------------------------------------------------------------------------ charts
def _style():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.22, "grid.linewidth": 0.6,
                         "axes.edgecolor": "#9a9a9a", "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
                         "legend.frameon": False, "legend.fontsize": 7, "axes.titlesize": 9, "axes.titlelocation": "left",
                         "axes.titleweight": "bold", "axes.titlecolor": INK, "text.parse_math": False})


def _save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    p = FIG / name
    fig.savefig(p, dpi=220, bbox_inches="tight"); plt.close(fig)
    return p


def fig_heat(D):
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 3.6))
    cu, au = D["cu_rows"], D["au_cols"]
    for ax, (m, name) in zip(axs, (("revenue", "Revenue 2027, $bn"), ("ocf", "Operating cash flow 2027, $bn"))):
        Z = D["heat"][m]
        b = D["base"][m]
        lim = np.abs(Z - b).max()
        ax.imshow(Z - b, cmap=DIV, norm=TwoSlopeNorm(0, -lim, lim), aspect="auto")
        for i in range(Z.shape[0]):
            for j in range(Z.shape[1]):
                dark = abs(Z[i, j] - b) > 0.55 * lim
                ax.text(j, i, f"{Z[i, j]:.1f}", ha="center", va="center", fontsize=6.6,
                        color="white" if dark else INK, fontweight="bold" if (cu[i] == round(D["cu0"], 2) and j == 3) else None)
        i0 = int(np.where(np.isclose(cu, round(D["cu0"], 2)))[0][0])
        ax.add_patch(plt.Rectangle((2.5, i0 - 0.5), 1, 1, fill=False, ec=INK, lw=1.4))
        ax.set_xticks(range(len(au)), [f"{a:,.0f}" for a in au], fontsize=6.5)
        ax.set_yticks(range(len(cu)), [f"{c:.2f}" for c in cu], fontsize=6.8)
        ax.set_xlabel("gold, $/oz (forward $%s in the middle)" % f"{D['au0']:,.0f}")
        ax.set_ylabel("copper, $/lb")
        ax.grid(False)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.set_title(name)
    fig.suptitle(f"Rows: +$0.50/lb copper = +${D['d_cu1']['revenue'] / 2000:.2f}bn revenue, +${D['d_cu1']['ocf'] / 2000:.2f}bn OCF. "
                 f"Columns: +$500/oz gold = +${D['d_au100']['revenue'] * 5 / 1000:.2f}bn revenue, "
                 f"+${D['d_au100']['ocf'] * 5 / 1000:.2f}bn OCF. Box = 2027 forwards.", fontsize=7.2, color=MUTED, y=0.0)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    return _save(fig, "A_heat.png")


def fig_lines(D):
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 3.0), sharey=True)
    for ax, df, col, x0, unit, step, lab in (
            (axs[0], D["line_cu"], BLUE, D["cu0"], "$/lb", 1.0, "copper"),
            (axs[1], D["line_au"], AMBER, D["au0"], "$/oz", 100.0, "gold")):
        ax.plot(df.price, df.revenue, color=col, lw=2.0, label="Revenue")
        ax.plot(df.price, df.ocf, color=col, lw=1.6, ls=(0, (4, 2)), label="Operating cash flow")
        ax.axhline(0, color="#9a9a9a", lw=0.7); ax.axvline(x0, color="#9a9a9a", lw=0.7, ls=":")
        ax.legend(loc="lower right")
        ax.set_xlabel(f"{lab} price, {unit} (dotted = 2027 forward)")
    d1, da = D["d_cu1"], D["d_au100"]
    axs[0].set_title("Copper: per +$1/lb")
    axs[0].text(0.03, 0.97, f"revenue  +${d1['revenue'] / 1000:.2f}bn\nOCF        +${d1['ocf'] / 1000:.2f}bn",
                transform=axs[0].transAxes, va="top", fontsize=7.5, color=INK, family="DejaVu Sans Mono")
    axs[1].set_title("Gold: per +$100/oz (same scale)")
    axs[1].text(0.03, 0.97, f"revenue  +${da['revenue']:.0f}m\nOCF        +${da['ocf']:.0f}m\n(+$1/oz: ${D['d_au1']['revenue']:.1f}m / "
                f"${D['d_au1']['ocf']:.1f}m)", transform=axs[1].transAxes, va="top", fontsize=7.5, color=INK,
                family="DejaVu Sans Mono")
    axs[1].xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axs[0].set_ylabel("change vs forward, $bn")
    fig.tight_layout()
    return _save(fig, "B_lines.png")


def fig_hedge(D):
    h, info = D["hedge"], D["hedge_info"]
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 3.0), gridspec_kw={"width_ratios": [1.25, 1]})
    ax = axs[0]
    for key, col, ls, name in (("unhedged", INK, "-", "Unhedged"), ("puts", BLUE, "-", "80% puts (recommended)"),
                               ("swaps", PURPLE, (0, (4, 2)), "Swaps")):
        ax.plot(h.price, h[key], color=col, lw=1.8 if key != "unhedged" else 1.4, ls=ls, label=name)
    ax.axvspan(info["k_min"], info["k_max"], color=BLUE, alpha=0.10, lw=0)
    ax.axvline(D["cu0"], color="#9a9a9a", lw=0.7, ls=":")
    ax.text(info["k_max"] + 0.05, ax.get_ylim()[0] + 0.4, "put strikes\n$%.2f-%.2f" % (info["k_min"], info["k_max"]),
            fontsize=6.5, color=MUTED, va="bottom", ha="left")
    ax.set_xlabel("average 2027 copper price, $/lb (dotted = forward)"); ax.set_ylabel("operating cash flow 2027, $bn")
    ax.set_title("OCF across copper prices")
    ax.legend(loc="upper left")
    ax = axs[1]
    ax.plot(h.price, h.puts - h.unhedged, color=BLUE, lw=1.8, label="80% puts")
    ax.plot(h.price, h.swaps - h.unhedged, color=PURPLE, lw=1.8, ls=(0, (4, 2)), label="Swaps")
    ax.axhline(0, color="#9a9a9a", lw=0.7); ax.axvline(D["cu0"], color="#9a9a9a", lw=0.7, ls=":")
    lo = h.iloc[(h.price - 4.0).abs().argmin()]
    hi = h.iloc[(h.price - 8.0).abs().argmin()]
    ax.annotate(f"at $4.00: +${lo.puts - lo.unhedged:.1f}bn", (4.0, lo.puts - lo.unhedged), xytext=(3.55, -1.3),
                textcoords="data", fontsize=6.8, color=INK, ha="left",
                arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.6))
    ax.annotate(f"above the strikes: -${-(hi.puts - hi.unhedged) * 1000:,.0f}m\n(premium after tax)",
                (8.0, hi.puts - hi.unhedged), xytext=(0, 8), textcoords="offset points", fontsize=6.8, color=INK,
                ha="center", va="bottom")
    ax.set_xlabel("average 2027 copper price, $/lb"); ax.set_ylabel("hedged minus unhedged OCF, $bn")
    ax.set_title("What the hedge adds"); ax.legend(loc="upper right")
    fig.tight_layout()
    return _save(fig, "C_hedge.png")


def _waterfall(ax, steps, col, unit_fmt):
    run_, xs = 0.0, np.arange(len(steps))
    for i, (name, val, total) in enumerate(steps):
        if total:
            ax.bar(i, val, color=col, width=0.62)
            run_ = val
            ax.text(i, val, unit_fmt(val), ha="center", va="bottom", fontsize=7, color=INK, fontweight="bold")
        else:
            ax.bar(i, val, bottom=run_, color="#b9b9b4", width=0.62)
            ax.text(i, run_ + val, unit_fmt(val), ha="center", va="top", fontsize=7, color=INK)
            ax.plot([i - 0.31 - 0.38, i + 0.31], [run_, run_], color="#9a9a9a", lw=0.6)
            run_ += val
    ax.set_xticks(xs, [s[0] for s in steps], fontsize=6.8)
    ax.grid(axis="x", visible=False)
    ax.set_ylim(0, steps[0][1] * 1.12)


def fig_waterfall(D):
    c, a = D["d_cu1"], D["d_au100"]

    def steps(d):
        return [("Revenue", d["revenue"], True), ("Royal-\nties", d["ebitda"] - d["revenue"], False),
                ("EBITDA", d["ebitda"], True), ("Taxes", d["ocf"] - d["ebitda"], False),
                ("OCF", d["ocf"], True), ("Minori-\nties", d["acf"] - d["ocf"], False),
                ("Avail.\nCF", d["acf"], True)]
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 3.0))
    _waterfall(axs[0], steps(c), BLUE, lambda v: f"{v / 1000:+.2f}" if v < 0 else f"{v / 1000:.2f}")
    axs[0].set_title("Copper +$1/lb, $bn"); axs[0].set_ylabel("change in 2027, $bn")
    axs[0].yaxis.set_major_locator(matplotlib.ticker.MultipleLocator(1000))
    axs[0].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1000:.0f}"))
    _waterfall(axs[1], steps(a), AMBER, lambda v: f"{v:+.0f}" if v < 0 else f"{v:.0f}")
    axs[1].set_title("Gold +$100/oz, $m"); axs[1].set_ylabel("change in 2027, $m")
    fig.tight_layout()
    return _save(fig, "D_waterfall.png")


def fig_tornado(D):
    t = D["tornado"]
    fig, ax = plt.subplots(figsize=(7.4, 2.8))
    y = np.arange(len(t))
    lo = np.minimum(t.up10, t.down10); hi = np.maximum(t.up10, t.down10)
    ax.barh(y, lo, color=RED, height=0.56, label="worse case of the two")
    ax.barh(y, hi, color=BLUE, height=0.56, label="better case")
    for i, r in enumerate(t.itertuples()):
        l, h_ = min(r.up10, r.down10), max(r.up10, r.down10)
        ax.text(l - 0.04, i, f"{l:+.2f}", ha="right", va="center", fontsize=7, color=INK)
        ax.text(h_ + 0.04, i, f"{h_:+.2f}", ha="left", va="center", fontsize=7, color=INK)
    labs = [f"{r.driver.split(' (')[0]}{'' if r.hedgeable else ' (not hedgeable)'}" for r in t.itertuples()]
    ax.set_yticks(y, labs, fontsize=7.4)
    ax.axvline(0, color=INK, lw=0.8)
    m = max(abs(lo.min()), hi.max()) * 1.25
    ax.set_xlim(-m, m); ax.grid(axis="y", visible=False)
    ax.set_xlabel("change in 2027 operating cash flow, $bn (red = worse of +10% / -10%)")
    ax.set_title("Which driver moves cash flow most? (+/-10% each)")
    fig.tight_layout()
    return _save(fig, "E_tornado.png")


def fig_region(D):
    r = D["region"]
    fig, ax = plt.subplots(figsize=(7.4, 2.9))
    cols = [("revenue", "Revenue"), ("ebitda", "EBITDA"), ("ocf", "Operating\ncash flow"), ("acf", "Available cash flow\n(FCX share)")]
    x = np.arange(len(cols))
    bottom = np.zeros(len(cols))
    for s in ex.SEG:
        v = np.array([r.loc[s, k] for k, _ in cols]) / 1000
        ax.bar(x, v, bottom=bottom, color=REG[s][1], width=0.58, label=REG[s][0], edgecolor="white", linewidth=1.2)
        for i, (vi, bi) in enumerate(zip(v, bottom)):
            if vi > 0.18:
                ax.text(i, bi + vi / 2, f"{vi:.2f}", ha="center", va="center", fontsize=7, color="white")
        bottom += v
    for i, b in enumerate(bottom):
        ax.text(i, b + 0.04, f"{b:.2f}", ha="center", va="bottom", fontsize=7.5, color=INK, fontweight="bold")
    ax.set_xticks(x, [c[1] for c in cols]); ax.grid(axis="x", visible=False)
    ax.set_ylabel("change per +$1/lb copper, $bn"); ax.set_ylim(0, bottom.max() * 1.15)
    ax.set_title("Where the copper sensitivity sits (+$1/lb)")
    ax.legend(loc="upper right", ncol=3)
    fig.tight_layout()
    return _save(fig, "F_region.png")


def fig_elasticity(D):
    b = D["base"]
    keys = [("revenue", "Revenue"), ("ebitda", "EBITDA"), ("ocf", "Operating\ncash flow"), ("acf", "Available\ncash flow")]
    cu = [D["d_cu1pct"][k] / (b[k] * 1000) * 100 for k, _ in keys]
    au = [D["d_au1pct"][k] / (b[k] * 1000) * 100 for k, _ in keys]
    fig, ax = plt.subplots(figsize=(7.4, 2.8))
    x, w = np.arange(len(keys)), 0.36
    for off, v, col, name in ((-w / 2, cu, BLUE, "Copper +1%"), (w / 2, au, AMBER, "Gold +1%")):
        bars = ax.bar(x + off, v, w, color=col, label=name, edgecolor="white", linewidth=1.2)
        for bb, vi in zip(bars, v):
            ax.text(bb.get_x() + bb.get_width() / 2, vi + 0.03, f"{vi:.2f}%", ha="center", va="bottom", fontsize=7, color=INK)
    ax.axhline(1.0, color="#9a9a9a", lw=0.7, ls=":"); ax.text(len(keys) - 0.5, 1.02, "1:1", fontsize=6.5, color=MUTED, ha="right")
    ax.set_xticks(x, [k[1] for k in keys]); ax.grid(axis="x", visible=False)
    ax.set_ylabel("% change per 1% price move"); ax.set_ylim(0, max(cu) * 1.2)
    ax.set_title("Operating leverage: a 1% copper move changes cash flow by more than 1%")
    ax.legend(loc="upper left")
    fig.tight_layout()
    return _save(fig, "G_elasticity.png")


def fig_contour(D):
    cg, ag, Z = D["contour"]
    fig, ax = plt.subplots(figsize=(7.4, 3.1))
    cf = ax.contourf(ag, cg, Z, levels=np.arange(np.floor(Z.min()), np.ceil(Z.max()) + 0.5, 0.5), cmap=SEQ)
    cs = ax.contour(ag, cg, Z, levels=np.arange(np.ceil(Z.min()), np.floor(Z.max()) + 1, 1.0), colors="white", linewidths=0.8)
    ax.clabel(cs, fmt=lambda v: f"${v:.0f}bn", fontsize=6.8, inline_spacing=3)
    ax.plot(D["au0"], D["cu0"], "o", ms=7, mfc="white", mec=INK, mew=1.2)
    ax.annotate(f"2027 forwards: OCF ${D['base']['ocf']:.1f}bn", (D["au0"], D["cu0"]), xytext=(9, -4),
                textcoords="offset points", fontsize=7, color=INK, fontweight="bold", va="top",
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.9))
    ratio = D["d_cu1"]["ocf"] / D["d_au1"]["ocf"]
    ax.set_title(f"Same OCF along each line: offsetting -$1/lb copper takes about +${ratio:,.0f}/oz gold")
    ax.set_xlabel("gold, $/oz"); ax.set_ylabel("copper, $/lb"); ax.grid(False)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    cb = fig.colorbar(cf, ax=ax, pad=0.02); cb.set_label("operating cash flow 2027, $bn", fontsize=7); cb.ax.tick_params(labelsize=6.5)
    fig.tight_layout()
    return _save(fig, "H_contour.png")


# ------------------------------------------------------------------------------------------------ gallery
OPTIONS = [
    ("A", "Heat matrix: revenue and OCF for every copper/gold combination", fig_heat,
     "Levels in $bn; colour = change against the 2027 forwards (box). Reads row by row: each $0.50/lb of copper moves "
     "a cell far more than $500/oz of gold. Good as the central table-figure of the sensitivity section.", 3.6),
    ("B", "Price lines on the same scale: per +$1/lb copper and per +$100/oz gold", fig_lines,
     "Change of revenue (solid) and OCF (dashed) in $bn against the price in its own unit. Both panels share the "
     "y-axis, so the flat gold lines show directly how small gold is. The numbers in the corner are the slopes.", 3.0),
    ("C", "Hedged vs unhedged: OCF across copper prices", fig_hedge,
     "Bridge from the sensitivity to the hedge. The puts cut the slope below the strikes (shaded) and cost the "
     "premium above; swaps flatten the whole line and give up the upside. Same firm model, strikes and premia "
     "from the stored run.", 3.0),
    ("D", "Waterfall from revenue to cash: what is left of +$1/lb copper and +$100/oz gold", fig_waterfall,
     "Gross to net in one picture: royalties, cash taxes and the minorities' share. Copper keeps 56% of the revenue "
     "effect as available cash flow, gold only 38% (almost all gold comes from Indonesia).", 3.0),
    ("E", "Tornado: which driver moves 2027 OCF most (+/-10% each)", fig_tornado,
     "Puts the copper sensitivity in context of the other risks from the risk map: copper price and volume dominate, "
     "gold, molybdenum, currencies and energy are small. Fits the risk-identification part.", 2.8),
    ("F", "Regional split of the copper sensitivity (+$1/lb)", fig_region,
     "Where the exposure sits: U.S. sells on COMEX, South America and Indonesia on LME. Indonesia is big in revenue "
     "but small in FCX's share of cash flow (royalty, 30% tax, 51% minority). Supports the hedge sizing by region.", 2.9),
    ("G", "Operating leverage: % change per 1% price move", fig_elasticity,
     "Elasticities instead of dollars: a 1% copper move changes revenue by about 0.9% but OCF by about 2%, because "
     "costs are largely fixed. Gold stays below 0.5% everywhere. Compact argument for why the cash flow is fragile.", 2.8),
    ("H", "Iso-cash-flow lines: copper vs gold", fig_contour,
     "Each line = same 2027 OCF. The lines run almost horizontally: gold barely offsets copper. A more visual "
     "alternative to the heat matrix A.", 3.1),
]


def gallery(D) -> str:
    small = ParagraphStyle("s", fontName="Helvetica", fontSize=7.8, leading=10, textColor=colors.HexColor("#444444"))
    h1 = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=colors.HexColor(BLUE))
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=colors.HexColor(INK), spaceAfter=2)
    st = [Paragraph("Copper and gold sensitivity: chart options", h1),
          Paragraph(f"Calibrated 2027 firm model, constant prices, one input moved at a time; base = average 2027 COMEX "
                    f"forward (copper ${D['cu0']:.2f}/lb, gold ${D['au0']:,.0f}/oz, settlement 11 Nov 2026). Copper is "
                    f"quoted per pound, gold per troy ounce. Per +$1/lb copper: revenue +${D['d_cu1']['revenue']:,.0f}m, "
                    f"OCF +${D['d_cu1']['ocf']:,.0f}m. Per +$1/oz gold: revenue +${D['d_au1']['revenue']:.1f}m, "
                    f"OCF +${D['d_au1']['ocf']:.1f}m (per +$100/oz: +${D['d_au100']['revenue']:.0f}m / "
                    f"+${D['d_au100']['ocf']:.0f}m). Pick the options that fit; each is also a PNG in out/figs/sens/.", small),
          Spacer(1, 0.3 * cm)]
    for i, (key, title, fn, note, hgt) in enumerate(OPTIONS):
        png = fn(D)
        block = [Paragraph(f"Option {key} - {title}", h2), Image(str(png), width=17 * cm, height=17 * cm * hgt / 7.4 * 1.03),
                 Paragraph(note, small), Spacer(1, 0.45 * cm)]
        st.append(KeepTogether(block))
    doc = SimpleDocTemplate(str(PDF), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.5 * cm,
                            bottomMargin=1.3 * cm, title="FCX sensitivity chart options", author="FCX case team")
    doc.build(st)
    return str(PDF)


def build(R=None) -> str:
    if R is None:
        with open(OUT / "results.pkl", "rb") as fh:
            R = pickle.load(fh)
    _style()
    D = compute(R)
    return gallery(D)


if __name__ == "__main__":
    print(build())

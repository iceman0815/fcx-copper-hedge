"""Copper and gold price sensitivity of FCX's 2027 revenue (and EBITDA, OCF, available cash flow).

Deterministic runs of the calibrated firm model (firm.run on constant prices): one price moves, everything else
(other prices, volumes, costs, FX) stays at its base. Base = average 2027 COMEX forward of copper and gold.
Output: out/figs/19_sensitivity.png and a one-page PDF out/FCX_Sensitivity_Copper_Gold.pdf.
Run from the repository root:  python -m fcxhedge.sensitivity
"""
from __future__ import annotations

import pickle

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import OUT, firm
from . import exposure as ex
from .facts import F

PDF = OUT / "FCX_Sensitivity_Copper_Gold.pdf"
PNG = OUT / "figs" / "19_sensitivity.png"
NAVY, AMBER, GREY = "#1f3b5a", "#d08c1a", "#7f8c8d"
METRICS = [("revenue", "Revenue"), ("ebitda", "EBITDA"), ("ocf", "Operating cash flow"),
           ("acf", "Available cash flow (after minorities)")]
PCTS = np.round(np.arange(-0.30, 0.3001, 0.05), 2)


def _run(cu: float, au: float) -> dict:
    r = firm.run(firm._flat_scen(cu, au=au))
    return {k: float(r[k][0]) * 1000 for k, _ in METRICS}            # $m


def compute(R: dict) -> dict:
    firm.calibrate()                                                   # deterministic; same residuals as the model run
    cu0 = float(np.mean(R["fan"]["F0"]))
    g = R["futures_GC"]
    au0 = float(g[g["month"].astype(str).str.startswith("2027")]["settle"].mean())
    base = _run(cu0, au0)

    def delta(cu, au):
        r = _run(cu, au)
        return {k: r[k] - base[k] for k, _ in METRICS}

    unit = {"cu_0.01": delta(cu0 + 0.01, au0), "cu_0.10": delta(cu0 + 0.10, au0), "cu_1.00": delta(cu0 + 1.00, au0),
            "cu_10pct": delta(cu0 * 1.10, au0), "au_1": delta(cu0, au0 + 1), "au_100": delta(cu0, au0 + 100),
            "au_10pct": delta(cu0, au0 * 1.10)}
    grid = []
    for p in PCTS:
        dc, dg = delta(cu0 * (1 + p), au0), delta(cu0, au0 * (1 + p))
        grid.append({"pct": p, **{f"cu_{k}": dc[k] / 1000 for k, _ in METRICS}, **{f"au_{k}": dg[k] / 1000 for k, _ in METRICS}})
    m = ex.monthly_plan()
    vol = {"cu_mlbs": float(m[ex.SEG].values.sum()), "au_koz": float(m["AU_koz"].sum()) + firm.A["us_gold_koz"]}
    return {"cu0": cu0, "au0": au0, "base": base, "unit": unit, "grid": pd.DataFrame(grid), "vol": vol,
            "mgmt_cu": F("sens_ebitda_cu_2728"), "mgmt_au": F("sens_ebitda_au_2728")}


def figure(S: dict) -> str:
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.alpha": 0.25, "legend.frameon": False, "legend.fontsize": 7})
    g = S["grid"]
    fig, axs = plt.subplots(1, 2, figsize=(7.4, 3.0), gridspec_kw={"width_ratios": [1.15, 1]})
    x = g["pct"] * 100
    for pre, col, name in (("cu", NAVY, "Copper"), ("au", AMBER, "Gold")):
        axs[0].plot(x, g[f"{pre}_revenue"], color=col, lw=2, label=f"{name}: revenue")
        axs[0].plot(x, g[f"{pre}_ocf"], color=col, lw=1.3, ls="--", label=f"{name}: operating cash flow")
    axs[0].axhline(0, color="k", lw=0.6); axs[0].axvline(0, color="k", lw=0.6)
    axs[0].set_xlabel("price change vs 2027 forward (%)"); axs[0].set_ylabel("change in 2027, $bn")
    ratio = S["unit"]["cu_10pct"]["revenue"] / S["unit"]["au_10pct"]["revenue"]
    axs[0].set_title(f"Same % move: copper moves revenue ~{ratio:.0f}x more than gold", fontsize=9, loc="left")
    axs[0].legend(loc="upper left")
    u = S["unit"]
    labs = ["Revenue", "EBITDA", "OCF", "Avail. CF"]
    keys = [k for k, _ in METRICS]
    xx = np.arange(4); w = 0.38
    cu = [u["cu_0.10"][k] for k in keys]; au = [u["au_100"][k] for k in keys]
    b1 = axs[1].bar(xx - w / 2, cu, w, color=NAVY, label="Copper per $0.10/lb")
    b2 = axs[1].bar(xx + w / 2, au, w, color=AMBER, label="Gold per $100/oz")
    for bars in (b1, b2):
        for b in bars:
            axs[1].text(b.get_x() + b.get_width() / 2, b.get_height() + 4, f"{b.get_height():.0f}", ha="center", fontsize=7)
    axs[1].set_xticks(xx, labs); axs[1].set_ylabel("$m per price step")
    axs[1].set_title("Per price step: gross to net", fontsize=9, loc="left")
    axs[1].legend(loc="upper right"); axs[1].set_ylim(0, max(cu) * 1.18)
    fig.tight_layout()
    PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(PNG, dpi=220, bbox_inches="tight"); plt.close(fig)
    return str(PNG)


def pdf(S: dict) -> str:
    body = ParagraphStyle("b", fontName="Helvetica", fontSize=8.6, leading=11.2, alignment=TA_LEFT, spaceAfter=3)
    small = ParagraphStyle("s", parent=body, fontSize=7, leading=9, textColor=colors.HexColor("#555555"))
    h = ParagraphStyle("h", parent=body, fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=colors.HexColor(NAVY))
    u, v, cu0, au0 = S["unit"], S["vol"], S["cu0"], S["au0"]
    st = [Paragraph("Copper and gold: how much does FCX's 2027 revenue move?", h),
          Paragraph(f"Calibrated 2027 firm model, one price moved at a time; base = average 2027 COMEX forward "
                    f"(copper ${cu0:.2f}/lb, gold ${au0:,.0f}/oz, settlement 11 Nov 2026). Volumes: copper "
                    f"{v['cu_mlbs']:,.0f} Mlbs (U.S. 1,400 on COMEX; South America 1,100 and Indonesia 1,200 on LME), "
                    f"gold {v['au_koz']:,.0f} koz (1,000 from Grasberg, 25 from the U.S.). All other prices, volumes, costs "
                    f"and FX are held fixed; no hedge.", small),
          Spacer(1, 0.15 * cm), Image(str(PNG), width=17 * cm, height=17 * cm * 3.0 / 7.4 * 1.02), Spacer(1, 0.2 * cm)]

    def f(x):
        return f"{x:,.0f}" if abs(x) >= 9.5 else f"{x:,.1f}"
    hdr = ["2027, $m", "Copper\nper $0.01/lb", "Copper\nper $0.10/lb", "Copper\nper $1.00/lb",
           f"Copper\nper 10% (${cu0 * 0.1:.2f}/lb)", "Gold\nper $1/oz", "Gold\nper $100/oz", f"Gold\nper 10% (${au0 * 0.1:,.0f}/oz)"]
    rows = [hdr]
    for k, name in METRICS:
        rows.append([name, f(u["cu_0.01"][k]), f(u["cu_0.10"][k]), f(u["cu_1.00"][k]), f(u["cu_10pct"][k]),
                     f(u["au_1"][k]), f(u["au_100"][k]), f(u["au_10pct"][k])])
    rows.append(["Management: EBITDA at 2027/28 average volume (Q3-2026 call)", "", f"{S['mgmt_cu']:,.0f}", "", "", "",
                 f"{S['mgmt_au']:,.0f}", ""])
    cell = ParagraphStyle("c", fontName="Helvetica", fontSize=7.4, leading=9)
    num = ParagraphStyle("n", parent=cell, alignment=2)
    head = ParagraphStyle("hh", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    data = [[Paragraph(str(c).replace("\n", "<br/>"), head if i == 0 else (cell if j == 0 else num))
             for j, c in enumerate(r)] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[4.3 * cm] + [1.82 * cm] * 7)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f8")]),
                           ("BACKGROUND", (1, 1), (4, 1), colors.HexColor("#e3eaf1")),
                           ("BACKGROUND", (5, 1), (7, 1), colors.HexColor("#f7ecd9")),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d6df")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("ALIGN", (1, 1), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    st += [t, Spacer(1, 0.25 * cm)]
    ratio = u["cu_10pct"]["revenue"] / u["au_10pct"]["revenue"]
    st += [Paragraph(f"<b>Revenue is volume x price.</b> Every $0.10/lb on copper changes 2027 revenue by "
                     f"<b>${u['cu_0.10']['revenue']:,.0f}m</b> (3.7 bn lbs, plus the small U.S. rod premium); every $100/oz "
                     f"on gold by <b>${u['au_100']['revenue']:,.0f}m</b>. Per pound that is ${u['cu_0.01']['revenue']:,.0f}m "
                     f"per cent; per ounce ${u['au_1']['revenue']:,.1f}m per dollar.", body),
           Paragraph(f"<b>Comparable moves.</b> A 10% price move shifts revenue by ${u['cu_10pct']['revenue'] / 1000:,.1f}bn for "
                     f"copper but only ${u['au_10pct']['revenue'] / 1000:,.1f}bn for gold - copper is about <b>{ratio:.0f}x</b> "
                     f"as large. This is why copper is the risk to hedge and gold the second, smaller one.", body),
           Paragraph(f"<b>Gross to net.</b> EBITDA loses the Indonesian royalty (~5.5% of PTFI revenue): copper "
                     f"${u['cu_0.10']['ebitda']:,.0f}m, gold ${u['au_100']['ebitda']:,.0f}m. Operating cash flow is after cash "
                     f"taxes (U.S. ~10%, Peru 40%, Indonesia 30%): ${u['cu_0.10']['ocf']:,.0f}m and ${u['au_100']['ocf']:,.0f}m. "
                     f"Available cash flow is after the minorities' share in South America (~45%) and in PTFI (~51%): "
                     f"${u['cu_0.10']['acf']:,.0f}m and ${u['au_100']['acf']:,.0f}m. Gold shrinks most because it sits almost "
                     f"entirely in Indonesia (royalty, 30% tax, 51% minority).", body),
           Paragraph(f"<b>Check against management.</b> FCX guides ${S['mgmt_cu']:,.0f}m EBITDA per $0.10/lb copper and "
                     f"${S['mgmt_au']:,.0f}m per $100/oz gold for the 2027/28 average, with more volume (~3.85 bn lbs, "
                     f"~1.1 Moz). Our 2027 values are lower by roughly that volume difference.", body),
           Spacer(1, 0.1 * cm),
           Paragraph("Model: fcxhedge/firm.py (calibrated to management's EBITDA/OCF guidance at $5 and $7 copper); "
                     "computation: fcxhedge/sensitivity.py. Regional volume split, cost and tax rates are own assumptions "
                     "(fcxhedge/facts.py). Linear within this range; taxes and minority payouts make the net lines slightly "
                     "non-linear for very low prices.", small)]
    doc = SimpleDocTemplate(str(PDF), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.6 * cm,
                            bottomMargin=1.4 * cm, title="FCX copper and gold sensitivity", author="FCX case team")
    doc.build(st)
    return str(PDF)


def build(R=None) -> tuple[str, str]:
    if R is None:
        with open(OUT / "results.pkl", "rb") as fh:
            R = pickle.load(fh)
    S = compute(R)
    return figure(S), pdf(S)


if __name__ == "__main__":
    print(build())

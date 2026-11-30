"""All report figures as native, editable Excel charts: one sheet per figure with its data table and the chart.

Values come from the stored model run (out/results.pkl) - nothing is re-simulated. Sheet 07 (payoffs) uses formulas
on blue input cells, so strikes and premia can be changed there. Run from the repository root:
    python -m fcxhedge.excel_charts            -> out/FCX_charts.xlsx
"""
from __future__ import annotations

import datetime as dt
import pickle

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import AreaChart, BarChart, BubbleChart, LineChart, Reference, ScatterChart, Series
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.series import SeriesLabel
from openpyxl.chart.marker import DataPoint, Marker
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title
from openpyxl.drawing.text import CharacterProperties, Font as DFont, Paragraph, ParagraphProperties, RegularTextRun
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import OUT
from . import exposure as ex
from . import hedges as hg

XLSX = OUT / "FCX_charts.xlsx"
C = {"navy": "1F3B5A", "teal": "2A7F7F", "amber": "D08C1A", "red": "B03A2E", "grey": "7F8C8D", "green": "2E7D4F",
     "light": "C9D6DF", "purple": "6C4F8F", "blue2": "4A6FA5"}
SC = {"unhedged": C["grey"], "swap": C["navy"], "futures_comex": C["blue2"], "put_80": C["teal"], "put_70": C["green"],
      "ps_90_70": C["amber"], "collar_90": C["red"], "seagull_90_70": C["purple"], "put_90": "3C9D9B",
      "put_atm": "155E63", "collar_80": "D9776C"}
SHORT = {"unhedged": "Unhedged", "swap": "Swaps", "futures_comex": "COMEX futures", "put_atm": "Put ATM", "put_90": "Put 90%",
         "put_80": "Put 80%", "put_70": "Put 70%", "ps_90_70": "Put spread 90/70", "collar_90": "Collar 90%",
         "collar_80": "Collar 80%", "seagull_90_70": "Seagull 90/70"}
A = "bootstrap_equal"

F_CELL = Font(name="Arial", size=9)
F_HEAD = Font(name="Arial", size=9, bold=True, color="FFFFFF")
F_TITLE = Font(name="Arial", size=12, bold=True, color=C["navy"])
F_NOTE = Font(name="Arial", size=8, italic=True, color="555555")
F_INPUT = Font(name="Arial", size=9, color="0000FF")
FILL_HEAD = PatternFill("solid", fgColor=C["navy"])
FILL_INPUT = PatternFill("solid", fgColor="FFF2CC")

INDEX: list[tuple[str, str, str, str]] = []           # sheet, figure file, title, chart type


# ------------------------------------------------------------------------------------------------ chart helpers
def _cp(sz, bold=False, color="333333"):
    return CharacterProperties(latin=DFont(typeface="Arial"), sz=sz, b=bold, solidFill=color)


def _title(text, sz=1050, bold=True, color=C["navy"]) -> Title:
    cp = _cp(sz, bold, color)
    para = Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=text)])
    return Title(tx=Text(rich=RichText(p=[para])), overlay=False)


def _txt(sz=800) -> RichText:
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=_cp(sz)), endParaRPr=_cp(sz))])


def finish(ch, title, xt=None, yt=None, w=17.0, h=8.5, legend="b", xfmt=None, yfmt=None):
    ch.title = _title(title)
    ch.roundedCorners = False
    if legend is None:
        ch.legend = None
    else:
        ch.legend.position = legend
        ch.legend.overlay = False
        ch.legend.txPr = _txt(800)
    for ax, t, fmt in ((ch.x_axis, xt, xfmt), (ch.y_axis, yt, yfmt)):
        ax.delete = False
        ax.txPr = _txt(800)
        if t:
            ax.title = _title(t, 850, False, "333333")
        if fmt:
            ax.number_format = fmt
            ax.numFmt.sourceLinked = False if ax.numFmt is not None else None
    ch.width, ch.height = w, h
    return ch


def secondary(ch, yt=None, yfmt=None):
    ch.y_axis.axId = 200
    ch.y_axis.crosses = "max"
    ch.y_axis.delete = False
    ch.y_axis.majorGridlines = None
    ch.y_axis.txPr = _txt(800)
    if yt:
        ch.y_axis.title = _title(yt, 850, False, "333333")
    if yfmt:
        ch.y_axis.number_format = yfmt
    return ch


def sty(s, color, width=1.75, marker=None, size=5, line=True, dash=None, smooth=False):
    gp = s.graphicalProperties
    if gp is None:
        s.graphicalProperties = gp = GraphicalProperties()
    if line:
        gp.line.solidFill = color
        gp.line.width = int(width * 12700)
        if dash:
            gp.line.dashStyle = dash
    else:
        gp.line.noFill = True
    if marker:
        s.marker = Marker(symbol=marker, size=size)
        s.marker.graphicalProperties = GraphicalProperties(solidFill=color)
        s.marker.graphicalProperties.line.solidFill = color
    else:
        s.marker = Marker(symbol="none")
    s.smooth = smooth
    return s


def labels(s, val=True, ser=False, cat=False, fmt=None, sz=800, pos=None):
    s.dLbls = DataLabelList(showVal=val, showSerName=ser, showCatName=cat, showLegendKey=False, showPercent=False,
                            showBubbleSize=False)
    if fmt:
        s.dLbls.numFmt = fmt
    if pos:
        s.dLbls.position = pos
    s.dLbls.txPr = _txt(sz)
    return s


def bar_sty(s, color, invisible=False):
    s.invertIfNegative = False
    gp = s.graphicalProperties
    if gp is None:
        s.graphicalProperties = gp = GraphicalProperties()
    if invisible:
        gp.noFill = True
        gp.line.noFill = True
    else:
        gp.solidFill = color
        gp.line.solidFill = color
    return s


def xy(ws, xcol, ycol, r1, r2, name):
    return Series(Reference(ws, min_col=ycol, min_row=r1, max_row=r2), Reference(ws, min_col=xcol, min_row=r1, max_row=r2),
                  title=name)


# ------------------------------------------------------------------------------------------------ sheet helpers
def sheet(wb, name, title, note, figure, kind):
    ws = wb.create_sheet(name)
    ws["A1"] = title; ws["A1"].font = F_TITLE
    ws["A2"] = note; ws["A2"].font = F_NOTE
    ws.sheet_view.showGridLines = False
    INDEX.append((name, figure, title, kind))
    return ws


def table(ws, r, c, header, rows, fmts=None, widths=None) -> int:
    """Header at row r, data below; returns the last data row."""
    for j, h in enumerate(header):
        cell = ws.cell(row=r, column=c + j, value=h)
        cell.font, cell.fill = F_HEAD, FILL_HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            if isinstance(v, (np.floating, np.integer)):
                v = v.item()
            if isinstance(v, float) and not np.isfinite(v):
                v = None
            cell = ws.cell(row=r + i, column=c + j, value=v)
            cell.font = F_CELL
            if fmts and fmts[j]:
                cell.number_format = fmts[j]
    ws.row_dimensions[r].height = 30
    for j in range(len(header)):
        w = widths[j] if widths else 12
        ws.column_dimensions[get_column_letter(c + j)].width = max(ws.column_dimensions[get_column_letter(c + j)].width or 0, w)
    return r + len(rows)


def place(ws, ch, col, row):
    ws.add_chart(ch, f"{get_column_letter(col)}{row}")


# ------------------------------------------------------------------------------------------------ figures
def f01_exposure(wb, R):
    ws = sheet(wb, "01 Exposure", "2027 sales pathway: 3,700 Mlbs (guidance), monthly by segment",
               "Mlbs copper sold per month (2027 guidance; regional split = own assumption); PTFI capacity ramp in %.",
               "figs/01_exposure.png", "stacked column + line (right axis)")
    m = R["exposure_monthly"]
    rows = [[p.strftime("%b-%y"), m.loc[p, "US"], m.loc[p, "SA"], m.loc[p, "ID"], float(ex.ID_RAMP[i])]
            for i, p in enumerate(m.index)]
    last = table(ws, 4, 1, ["Month", "U.S. (COMEX) Mlbs", "South America (LME) Mlbs", "Indonesia (LME) Mlbs",
                            "PTFI capacity"], rows, [None, "#,##0", "#,##0", "#,##0", "0%"], [9, 12, 14, 13, 11])
    bar = BarChart(); bar.type = "col"; bar.grouping = "stacked"; bar.overlap = 100; bar.gapWidth = 40
    bar.add_data(Reference(ws, min_col=2, max_col=4, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    for s, col in zip(bar.series, (C["navy"], C["teal"], C["amber"])):
        bar_sty(s, col)
    ln = LineChart(); ln.add_data(Reference(ws, min_col=5, min_row=4, max_row=last), titles_from_data=True)
    sty(ln.series[0], C["red"], 1.5, "circle", 4)
    secondary(ln, "% of PTFI capacity", "0%"); ln.y_axis.scaling.min = 0.6; ln.y_axis.scaling.max = 1.05
    finish(bar, "2027 sales pathway by segment", yt="Mlbs copper sold", yfmt="#,##0")
    bar += ln
    place(ws, bar, 8, 4)


def f02_curve(wb, R):
    ws = sheet(wb, "02 Forward curve", "Copper forward curve and open interest (COMEX settlement 11 Nov 2026)",
               "COMEX HG futures settlements and open interest (IB); LME cash and 3-month (Westmetall) for comparison.",
               "figs/02_curve.png", "scatter with lines + column chart")
    f = R["futures_HG"]; f = f[f["settle"].notna()]
    rows = [[r["local"], pd.Timestamp(r["expiry_date"]).to_pydatetime(), r["settle"], r["oi"] / 1000] for _, r in f.iterrows()]
    last = table(ws, 4, 1, ["Contract", "Expiry", "Settlement $/lb", "Open interest ('000)"], rows,
                 [None, "dd-mmm-yy", "0.000", "#,##0.0"], [9, 11, 11, 12])
    l = R["lme_last"]
    l_last = table(ws, 4, 6, ["LME", "Date", "$/lb"], [["Cash", dt.datetime(2026, 11, 13), l["lme_cash"]],
                                                      ["3-month", dt.datetime(2027, 2, 11), l["lme_3m"]]],
                   [None, "dd-mmm-yy", "0.000"], [9, 11, 9])
    sc = ScatterChart(); sc.style = 13
    sc.series.append(sty(xy(ws, 2, 3, 5, last, "COMEX HG settlement"), C["navy"], 1.5, "circle", 4))
    sc.series.append(sty(xy(ws, 7, 8, 5, l_last, "LME cash / 3-month"), C["amber"], line=False, marker="diamond", size=7))
    finish(sc, "Copper forward curve: contango on COMEX", "expiry", "$/lb", xfmt="mmm-yy", yfmt="0.00")
    sc.x_axis.scaling.min = 46300; sc.y_axis.scaling.min = 6.0
    place(ws, sc, 10, 4)
    bar = BarChart(); bar.type = "col"; bar.gapWidth = 30
    bar.add_data(Reference(ws, min_col=4, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    bar_sty(bar.series[0], C["light"])
    finish(bar, "Open interest by contract: liquidity in Mar/May/Jul/Dec", yt="'000 contracts", legend=None)
    place(ws, bar, 10, 22)


def f03_vols(wb, R):
    from . import market as mk
    ws = sheet(wb, "03 Vols", "Volatility: term structure and smile",
               "Implied ATM vols from COMEX option settlements (Black-76) vs realised vols; SABR smiles with market points.",
               "figs/03_vols.png", "scatter with lines (2 charts)")
    sl = list(mk.smiles())
    vt = R["vol_table"].set_index("measure")["vol"]
    r1, r2, r3 = vt["Realised 1y"], vt["Realised 2000-2026"], vt["EWMA (lambda 0.94) today"]
    rows = [[dt.datetime.combine(s.expiry, dt.time()), s.atm, r1, r2, r3] for s in sl]
    last = table(ws, 4, 1, ["Expiry", "Implied ATM", "Realised 1y", "Realised 2000-2026", "EWMA today"], rows,
                 ["dd-mmm-yy", "0.0%", "0.0%", "0.0%", "0.0%"], [11, 10, 10, 11, 10])
    sc = ScatterChart(); sc.style = 13
    for col, name, color, dash, mk_ in ((2, "Implied ATM (IB settlements)", C["navy"], None, "circle"),
                                        (3, "Realised 1y", C["teal"], "dash", None),
                                        (4, "Realised 2000-2026", C["grey"], "dash", None),
                                        (5, "EWMA (0.94) today", C["amber"], "dash", None)):
        sc.series.append(sty(xy(ws, 1, col, 5, last, name), color, 1.5, mk_, 4, dash=dash))
    finish(sc, "Vol term structure", "option expiry", "annualised vol", xfmt="mmm-yy", yfmt="0%")
    place(ws, sc, 8, 4)
    # smiles
    pick = [x for x in sl if x.expiry.month in (3, 6, 12) and x.expiry.year == 2027]
    k = np.linspace(0.6, 1.45, 60)
    r0 = last + 3
    ws.cell(row=r0 - 1, column=1, value="SABR smile (curve) and market points by expiry").font = Font(name="Arial", bold=True, size=9)
    head = ["Strike % of fwd"] + [f"{s.expiry:%b-%Y} SABR" for s in pick]
    rows = [[kk] + [float(s.iv([kk * s.F])[0]) for s in pick] for kk in k]
    l2 = table(ws, r0, 1, head, rows, ["0%"] + ["0.0%"] * len(pick), [10] + [11] * len(pick))
    sc2 = ScatterChart(); sc2.style = 13
    colors_ = [C["teal"], C["amber"], C["navy"]]
    for j, (s, col) in enumerate(zip(pick, colors_)):
        sc2.series.append(sty(xy(ws, 1, 2 + j, r0 + 1, l2, f"{s.expiry:%b-%Y} (SABR)"), col, 1.75))
    cpos = 2 + len(pick) + 1
    for j, (s, col) in enumerate(zip(pick, colors_)):
        pts = sorted(zip(s.strikes / s.F, s.ivs))
        lp = table(ws, r0, cpos, [f"{s.expiry:%b-%y} strike %", f"{s.expiry:%b-%y} market IV"], [list(p) for p in pts],
                   ["0%", "0.0%"], [10, 10])
        sc2.series.append(sty(xy(ws, cpos, cpos + 1, r0 + 1, lp, f"{s.expiry:%b-%Y} market"), col, line=False,
                              marker="circle", size=3))
        cpos += 2
    finish(sc2, "Smile: puts priced richer (crash insurance)", "strike, % of forward", "implied vol", xfmt="0%", yfmt="0%")
    sc2.x_axis.scaling.min = 0.55; sc2.x_axis.scaling.max = 1.5
    place(ws, sc2, cpos + 1, r0)


def f04_density(wb, R):
    d = R["density_dec27"]
    ws = sheet(wb, "04 Density", "What the option market prices for end-2027 (risk-neutral density)",
               "Breeden-Litzenberger density from the SABR smile of the Dec-2027 expiry vs a lognormal with the same ATM vol.",
               "figs/04_density.png", "scatter with lines")
    K, f = np.array(d["strikes"]), np.array(d["density"])
    F, sd = d["forward"], d["sd_log"]
    ln = 1 / (K * sd * np.sqrt(2 * np.pi)) * np.exp(-(np.log(K / F) + 0.5 * sd ** 2) ** 2 / (2 * sd ** 2))
    ln = ln / np.trapezoid(ln, K)
    keep = (K >= 2.5) & (K <= 13)
    rows = [[k_, a, b] for k_, a, b in zip(K[keep], f[keep], ln[keep])][::2]
    last = table(ws, 4, 1, ["Price $/lb", "Risk-neutral density", "Lognormal, same ATM vol"], rows,
                 ["0.00", "0.0000", "0.0000"], [10, 12, 13])
    fl = table(ws, 4, 5, ["Forward", "y"], [[F, 0.0], [F, float(max(f[keep].max(), ln[keep].max()))]], ["0.00", "0.00"], [9, 7])
    sc = ScatterChart(); sc.style = 13
    sc.series.append(sty(xy(ws, 1, 2, 5, last, "Risk-neutral density (smile)"), C["navy"], 2))
    sc.series.append(sty(xy(ws, 1, 3, 5, last, "Lognormal, same ATM vol"), C["grey"], 1.5, dash="dash"))
    sc.series.append(sty(xy(ws, 5, 6, 5, fl, f"Forward {F:.2f}"), C["amber"], 1.25))
    finish(sc, "Market-implied distribution of copper at the Dec-2027 expiry", "$/lb", "density", xfmt="0", yfmt="0.00")
    sc.x_axis.scaling.min = 2; sc.x_axis.scaling.max = 13; sc.x_axis.majorUnit = 1
    place(ws, sc, 8, 4)


def f05_approaches(wb, R):
    ws = sheet(wb, "05 Price models", "2027 average COMEX price under six price models",
               "Distribution of the simulated 2027 average price (20,000 paths per model; density of a histogram) and its "
               "quantiles. Grey helper columns build the floating bars (formulas).", "figs/05_approaches.png",
               "scatter with lines + stacked bar (floating)")
    paths = R["paths"]; names = list(paths)
    bins = np.linspace(2.5, 11, 70)
    centers = (bins[:-1] + bins[1:]) / 2
    dens = {n: np.histogram(paths[n]["comex_avg_mean"], bins=bins, density=True)[0] for n in names}
    rows = [[c] + [dens[n][i] for n in names] for i, c in enumerate(centers)]
    last = table(ws, 4, 1, ["$/lb"] + names, rows, ["0.00"] + ["0.000"] * len(names), [8] + [11] * len(names))
    sc = ScatterChart(); sc.style = 13
    cols = [C["navy"], C["teal"], C["grey"], C["amber"], C["purple"], C["red"]]
    for j, (n, col) in enumerate(zip(names, cols)):
        sc.series.append(sty(xy(ws, 1, 2 + j, 5, last, n), col, 1.5))
    finish(sc, "Price distribution by model", "2027 average COMEX price ($/lb)", "density", xfmt="0", yfmt="0.0")
    place(ws, sc, 10, 4)
    s = R["approach_summary"].set_index("approach")
    r0 = last + 3
    rows = []
    for i, (n, r) in enumerate(s.iterrows()):
        rr = r0 + 1 + i
        rows.append([n, r["q01"], r["q05"], r["q50"], r["q95"], r["q99"], f"=B{rr}", f"=C{rr}-B{rr}", f"=D{rr}-C{rr}",
                     f"=E{rr}-D{rr}", f"=F{rr}-E{rr}"])
    l2 = table(ws, r0, 1, ["Model", "1%", "5%", "Median", "95%", "99%", "base (hidden)", "1-5%", "5%-median", "median-95%",
                           "95-99%"], rows, [None] + ["0.00"] * 10, [12] + [8] * 10)
    for rr in range(r0 + 1, l2 + 1):
        for cc in range(7, 12):
            ws.cell(row=rr, column=cc).font = Font(name="Arial", size=9, color="7F7F7F")
    bar = BarChart(); bar.type = "bar"; bar.grouping = "stacked"; bar.overlap = 100; bar.gapWidth = 60
    bar.add_data(Reference(ws, min_col=7, max_col=11, min_row=r0, max_row=l2), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=r0 + 1, max_row=l2))
    bar_sty(bar.series[0], None, invisible=True)
    for s_, col in zip(bar.series[1:], (C["light"], C["teal"], C["teal"], C["light"])):
        bar_sty(s_, col)
    finish(bar, "Tails differ - the centre does not (1-99% light, 5-95% dark, split at the median)", yt="$/lb", legend=None,
           yfmt="0.0")
    bar.y_axis.scaling.min = 2.0
    place(ws, bar, 10, 24)


def f06_risk(wb, R, name="06 Risk", figure="figs/06_risk.png", short=False):
    a = R["risk_attribution"]
    lab_map = {"copper": "copper", "volume": "volume/outages", "moly": "molybdenum", "gold": "gold", "energy": "energy",
              "basis": "COMEX-LME basis", "fx": "FX"} if short else {}
    ws = sheet(wb, name, "Risk identification: 2027 OCF risk by factor",
               "Standard deviation of 2027 operating cash flow if only this factor moves ($bn); share of the summed variance.",
               figure, "bar with data labels")
    rows = [[lab_map.get(r["factor"], r["factor"]), r["ocf_sd_bn"], r["share_of_sum_var"]] for _, r in a.iloc[::-1].iterrows()]
    last = table(ws, 4, 1, ["Factor", "OCF sd $bn", "Share of variance"], rows, [None, "0.00", "0%"], [16, 10, 10])
    bar = BarChart(); bar.type = "bar"; bar.gapWidth = 40
    bar.add_data(Reference(ws, min_col=2, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    s = bar_sty(bar.series[0], C["light"])
    for i, r in enumerate(rows):
        pt = DataPoint(idx=i)
        pt.graphicalProperties = GraphicalProperties(
            solidFill=C["navy"] if r[0] == "copper" else (C["amber"] if r[0] == "gold" else C["light"]))
        s.dPt.append(pt)
    labels(s, fmt="0.00", pos="outEnd")
    finish(bar, "Copper dominates; gold is the largest liquid second risk" if not short else "2027 OCF risk by factor (1 sd, $bn)",
           yt="OCF standard deviation ($bn)", legend=None, yfmt="0.0", w=15 if short else 17, h=7.5)
    place(ws, bar, 6, 4)


def f07_payoffs(wb, R):
    ws = sheet(wb, "07 Payoffs", "Hedged price per lb: linear vs asymmetric payoffs",
               "Effective realised price = monthly average price + hedge payoff - premium. Blue cells are inputs (from the "
               "pricing table, $/lb); the curves are formulas and update when you change them.", "figs/07_payoffs.png",
               "scatter with lines (formulas)")
    pr = R["pricing"].set_index("structure")
    lab = {s.key: s.label for s in hg.STRATEGIES}
    inputs = [("Forward F ($/lb)", 6.5), ("Put 80%: strike share", 0.8),
              ("Put 80%: premium $/lb", pr.loc[lab["put_80"], "avg_cents_per_lb"] / 100),
              ("Put 70%: strike share", 0.7), ("Put 70%: premium $/lb", pr.loc[lab["put_70"], "avg_cents_per_lb"] / 100),
              ("Put spread: long strike", 0.9), ("Put spread: short strike", 0.7),
              ("Put spread: premium $/lb", pr.loc[lab["ps_90_70"], "avg_cents_per_lb"] / 100),
              ("Collar: put strike", 0.9), ("Collar: call strike (zero cost)", pr.loc[lab["collar_90"], "call_strike_pct_avg"])]
    for i, (k, v) in enumerate(inputs):
        ws.cell(row=4 + i, column=1, value=k).font = F_CELL
        c = ws.cell(row=4 + i, column=2, value=float(v)); c.font = F_INPUT; c.fill = FILL_INPUT
        c.number_format = "0.000" if v < 1.5 and "share" not in k and "strike" not in k else ("0%" if v < 1.5 else "0.00")
    ws.column_dimensions["A"].width = 28
    r0 = 4 + len(inputs) + 2
    S = np.round(np.arange(3.0, 10.0001, 0.1), 2)
    rows = []
    for i, s in enumerate(S):
        r = r0 + 1 + i
        rows.append([float(s), f"=A{r}", "=$B$4", f"=A{r}+MAX($B$5*$B$4-A{r},0)-$B$6",
                     f"=A{r}+MAX($B$7*$B$4-A{r},0)-$B$8",
                     f"=A{r}+MAX($B$9*$B$4-A{r},0)-MAX($B$10*$B$4-A{r},0)-$B$11",
                     f"=MIN(MAX(A{r},$B$12*$B$4),$B$13*$B$4)"])
    last = table(ws, r0, 1, ["Average price $/lb", "Unhedged", "Swap / future", "Put 80% (net)", "Put 70% (net)",
                             "Put spread 90/70 (net)", "Zero-cost collar"], rows, ["0.00"] * 7, [28, 10, 10, 10, 10, 11, 10])
    sc = ScatterChart(); sc.style = 13
    for j, col, dash in ((2, C["grey"], "sysDot"), (3, C["navy"], None), (4, C["teal"], None), (5, C["green"], None),
                         (6, C["amber"], None), (7, C["red"], None)):
        sc.series.append(sty(xy(ws, 1, j, r0 + 1, last, ws.cell(row=r0, column=j).value), col, 1.75, dash=dash))
    finish(sc, "Effective realised price per lb (forward 6.50)", "monthly average price ($/lb)",
           "effective realised price ($/lb)", xfmt="0", yfmt="0")
    sc.x_axis.scaling.min = 3; sc.x_axis.scaling.max = 10
    place(ws, sc, 9, 4)


def _dist_sheet(wb, R, name, title, figure, keys, bins, short=False):
    ws = sheet(wb, name, title, "Density of 2027 operating cash flow over 20,000 paths (historical-bootstrap world); "
                                "hedges on 50% of secure volume. Legend: 5% quantile in brackets.", figure, "scatter with lines")
    p = R["paths"][A]
    centers = (bins[:-1] + bins[1:]) / 2
    cols, names = [], []
    for k in keys:
        x = p[f"ocf_{k}"]
        cols.append(np.histogram(x, bins=bins, density=True)[0])
        names.append(f"{SHORT[k]} (5%: {np.quantile(x, 0.05):.1f})")
    rows = [[c] + [col[i] for col in cols] for i, c in enumerate(centers)]
    last = table(ws, 4, 1, ["OCF $bn"] + names, rows, ["0.00"] + ["0.000"] * len(keys), [9] + [14] * len(keys))
    sc = ScatterChart(); sc.style = 13
    for j, k in enumerate(keys):
        sc.series.append(sty(xy(ws, 1, 2 + j, 5, last, names[j]), SC[k], 1.75))
    finish(sc, "2027 OCF distribution" + (", 50% of secure volume" if short else " (historical-bootstrap world)"),
           "2027 operating cash flow ($bn)", "density", xfmt="0", yfmt="0.00", w=15 if short else 17, h=7.5 if short else 8.5)
    sc.x_axis.scaling.min = 0; sc.x_axis.scaling.max = 26
    place(ws, sc, 3 + len(keys), 4)


def f08_ocf(wb, R):
    _dist_sheet(wb, R, "08 OCF distribution", "2027 OCF distribution: unhedged vs hedged", "figs/08_ocf_dist.png",
                ("unhedged", "swap", "put_80", "collar_90"), np.linspace(0, 26, 90))


def f09_ratios(wb, R):
    ws = sheet(wb, "09 Hedge ratios", "Hedge ratio: downside, upside and cost",
               "OCF 5% and 95% quantiles and premium + costs by hedge ratio (share of secure volume), historical-bootstrap world.",
               "figs/09_ratios.png", "line charts (3)")
    g = R["grid"]; g = g[g.approach == A]
    u = g[g.strategy == "unhedged"].iloc[0]
    keys = ("swap", "put_80", "put_70", "ps_90_70", "collar_90", "seagull_90_70")
    ratios = [0.0, 0.25, 0.5, 0.75, 1.0]
    blocks = [("OCF 5% quantile ($bn)", lambda d, r: u["ocf_p05"] if r == 0 else d.loc[r, "ocf_p05"], "Downside: OCF 5% quantile"),
              ("OCF 95% quantile ($bn)", lambda d, r: u["ocf_upside_p95"] if r == 0 else d.loc[r, "ocf_upside_p95"],
               "Upside: OCF 95% quantile"),
              ("Premium + costs ($bn)", lambda d, r: 0.0 if r == 0 else d.loc[r, "premium_musd"] / 1000, "Premium + costs ($bn)")]
    r0 = 4
    for bi, (lab, fn, ctitle) in enumerate(blocks):
        ws.cell(row=r0 - 1, column=1, value=lab).font = Font(name="Arial", bold=True, size=9)
        rows = []
        for r in ratios:
            row = [f"{r:.0%}"]
            for k in keys:
                d = g[g.strategy == k].set_index("ratio")
                row.append(float(fn(d, r)))
            rows.append(row)
        last = table(ws, r0, 1, ["Hedge ratio"] + [SHORT[k] for k in keys], rows, [None] + ["0.00"] * len(keys),
                     [11] + [11] * len(keys))
        ch = LineChart()
        ch.add_data(Reference(ws, min_col=2, max_col=1 + len(keys), min_row=r0, max_row=last), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=r0 + 1, max_row=last))
        for s, k in zip(ch.series, keys):
            sty(s, SC[k], 1.75, "circle", 4)
        finish(ch, ctitle, "hedge ratio (of secure volume)", "$bn", yfmt="0.0", w=13, h=8)
        place(ws, ch, 10 + bi * 8, 4)
        r0 = last + 3


def f10_frontier(wb, R):
    ws = sheet(wb, "10 Frontier", "Protection vs upside sacrificed",
               "Change vs unhedged of the OCF 5% quantile (downside protected) and 95% quantile (upside given up), $bn; "
               "points = 25/50/75/100% of secure volume.", "figs/10_frontier.png", "scatter with lines")
    g = R["grid"]; g = g[(g.approach == A) & (g.strategy != "unhedged")].sort_values(["strategy", "ratio"])
    rows = [[SHORT.get(r["strategy"], r["strategy"]), f"{r['ratio']:.0%}", r["delta_p95_ocf"], r["delta_p05_ocf"]]
            for _, r in g.iterrows()]
    last = table(ws, 4, 1, ["Strategy", "Hedge ratio", "Δ OCF 95% ($bn)", "Δ OCF 5% ($bn)"], rows,
                 [None, None, "0.00", "0.00"], [16, 9, 12, 12])
    sc = ScatterChart(); sc.style = 13
    r = 5
    for key, d in g.groupby("strategy", sort=False):
        n = len(d)
        sc.series.append(sty(xy(ws, 3, 4, r, r + n - 1, SHORT.get(key, key)), SC.get(key, C["grey"]), 1.5, "circle", 4))
        r += n
    finish(sc, "Protection vs upside sacrificed (25/50/75/100% of secure volume)", "Δ OCF 95% quantile ($bn) = upside given up",
           "Δ OCF 5% quantile ($bn) = downside protected", xfmt="0.0", yfmt="0.0", h=10)
    place(ws, sc, 7, 4)


def f11_events(wb, R):
    ws = sheet(wb, "11 Events", "Concentration and event scenarios: hedge effect on 2027 OCF vs unhedged ($bn)",
               "Historical replays and stress tests applied to today's 2027 forwards; hedges on 50% of secure volume. The "
               "table has a colour scale (Excel's version of the heat map); the chart shows three strategies.",
               "figs/11_events.png", "colour-scale table + clustered bar")
    e = R["events"]
    p = e.pivot_table(index="name", columns="strategy", values="delta_ocf_vs_unhedged")
    cu = e.drop_duplicates("name").set_index("name")["cu_avg_2027"]
    order = cu.sort_values().index
    cols = ["swap", "futures_comex", "collar_90", "seagull_90_70", "put_80", "put_70", "ps_90_70"]
    rows = [[n, cu[n]] + [p.loc[n, c] for c in cols] for n in order]
    last = table(ws, 4, 1, ["Event", "Cu avg 2027 $/lb"] + [SHORT[c] for c in cols], rows,
                 [None, "0.00"] + ["+0.0;-0.0;0.0"] * len(cols), [46, 10] + [10] * len(cols))
    rng = f"C5:{get_column_letter(2 + len(cols))}{last}"
    ws.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=-3.5, start_color="F8696B",
                                                      mid_type="num", mid_value=0, mid_color="FFEB84",
                                                      end_type="num", end_value=3.5, end_color="63BE7B"))
    bar = BarChart(); bar.type = "bar"; bar.gapWidth = 50
    for c_idx, key in ((3, "swap"), (7, "put_80"), (5, "collar_90")):
        bar.add_data(Reference(ws, min_col=c_idx, min_row=4, max_row=last), titles_from_data=True)
        bar_sty(bar.series[-1], SC[key])
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    finish(bar, "Hedge effect in event scenarios (Δ OCF vs unhedged, $bn)", yt="$bn", yfmt="0.0", w=18, h=12)
    bar.x_axis.tickLblPos = "low"
    place(ws, bar, 11, 4)


def f12_margin(wb, R):
    ws = sheet(wb, "12 Margin", "Liquidity risk of linear hedges: peak variation margin in 2027",
               "Peak cumulative variation-margin outflow of a swap/futures hedge on 50% of secure volume ($bn), paths with "
               "a margin call; share of paths per bin.", "figs/12_margin.png", "column (histogram)")
    m = R["paths"][A]["margin_swap"] / 1000
    pos = m[m > 0]
    h, e = np.histogram(pos, bins=60)
    rows = [[(e[i] + e[i + 1]) / 2, h[i] / len(m)] for i in range(len(h))]
    last = table(ws, 4, 1, ["Peak margin $bn (bin centre)", "Share of paths"], rows, ["0.00", "0.00%"], [14, 11])
    table(ws, 4, 4, ["Quantile", "Peak margin $bn"], [["95%", float(np.quantile(m, 0.95))], ["99%", float(np.quantile(m, 0.99))]],
          [None, "0.0"], [9, 12])
    bar = BarChart(); bar.type = "col"; bar.gapWidth = 10
    bar.add_data(Reference(ws, min_col=2, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    bar_sty(bar.series[0], C["navy"])
    finish(bar, f"Peak variation margin, swaps on 50% of secure volume (95%: ${np.quantile(m, 0.95):.1f}bn)",
           "peak cumulative variation margin ($bn)", "share of paths", legend=None, xfmt="0.0", yfmt="0.0%")
    place(ws, bar, 7, 4)


def f13_debt(wb, R):
    ws = sheet(wb, "13 Debt", "FCX senior notes: maturities and spread curve",
               "Principal by maturity ($m) and Z-spread to the US Treasury curve (bp); bubble size = DV01 ($m per bp).",
               "figs/13_debt.png", "stacked column + bubble")
    d = R["debt"].sort_values("maturity")
    iss = ["FCX", "PTFI", "FMC"]
    rows = [[f"{r['issuer']} {r['bond']}"] + [r["principal_musd"] if r["issuer"] == i else None for i in iss]
            for _, r in d.iterrows()]
    last = table(ws, 4, 1, ["Bond", "FCX $m", "PTFI $m", "FMC $m"], rows, [None, "#,##0", "#,##0", "#,##0"], [20, 9, 9, 9])
    bar = BarChart(); bar.type = "col"; bar.grouping = "stacked"; bar.overlap = 100; bar.gapWidth = 40
    bar.add_data(Reference(ws, min_col=2, max_col=4, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    for s, col in zip(bar.series, (C["navy"], C["amber"], C["teal"])):
        bar_sty(s, col)
    finish(bar, "Senior notes by maturity ($m)", yt="$m", yfmt="#,##0", w=15)
    place(ws, bar, 7, 4)
    r0 = last + 3
    d2 = R["debt"].sort_values(["issuer", "years"])
    rows = [[r["issuer"], r["bond"], r["years"], r["z_spread_bp"], r["dv01_musd"]] for _, r in d2.iterrows()]
    l2 = table(ws, r0, 1, ["Issuer", "Bond", "Years to maturity", "Z-spread bp", "DV01 $m/bp"], rows,
               [None, None, "0.0", "0", "0.000"], [9, 12, 10, 10, 10])
    bub = BubbleChart(); bub.style = 18
    r = r0 + 1
    for i, col in zip(iss, (C["navy"], C["amber"], C["teal"])):
        n = int((d2["issuer"] == i).sum())
        s = Series(values=Reference(ws, min_col=4, min_row=r, max_row=r + n - 1),
                   xvalues=Reference(ws, min_col=3, min_row=r, max_row=r + n - 1),
                   zvalues=Reference(ws, min_col=5, min_row=r, max_row=r + n - 1), title=i)
        bar_sty(s, col)
        bub.series.append(s)
        r += n
    finish(bub, "Spread curve (bubble size = DV01)", "years to maturity", "Z-spread to UST (bp)", xfmt="0", yfmt="0", w=15)
    bub.bubbleScale = 60
    place(ws, bub, 7, 23)


def f14_spreads(wb, R):
    sh = R["spread_hist"]
    ws = sheet(wb, "14 Spreads", "FCX credit spread vs copper, Apr-Nov 2026",
               "Average spread of FCX bonds to US Treasuries (bp, from IB bid yields) and COMEX copper ($/lb, right axis).",
               "figs/14_spreads.png", "scatter with lines, two axes")
    rows = [[pd.Timestamp(i).to_pydatetime(), r["avg_spread_bp"], r["comex"]] for i, r in sh.iterrows()]
    last = table(ws, 4, 1, ["Date", "Avg FCX spread bp", "COMEX $/lb"], rows, ["dd-mmm-yy", "0", "0.000"], [11, 11, 10])
    s1 = ScatterChart(); s1.style = 13
    s1.series.append(sty(xy(ws, 1, 2, 5, last, "Avg FCX bond spread to UST (bp)"), C["navy"], 1.75))
    s2 = ScatterChart(); s2.style = 13
    s2.series.append(sty(xy(ws, 1, 3, 5, last, "COMEX copper ($/lb, right axis)"), C["amber"], 1.75))
    secondary(s2, "$/lb", "0.00")
    finish(s1, "FCX credit spread vs copper", "date", "bp", xfmt="mmm-yy", yfmt="0")
    s1 += s2
    place(ws, s1, 5, 4)


def f15_peers(wb, R):
    ws = sheet(wb, "15 Peers", "Peers: leverage, copper beta and hedging",
               "Equity beta to copper (5y weekly, USD) vs net debt / EBITDA (clipped to -0.5...8); amber = hedges or has "
               "hedged. Right: 52-week beta to copper, First Quantum vs FCX (FQM collar programme ~2024 - Q1-2026).",
               "figs/15_peers.png", "scatter (one series per peer) + scatter with lines")
    p = R["peers"]
    hedger = p["hedging_policy"].str.contains("ollar|edg", case=False) & ~p["hedging_policy"].str.contains(
        "No |not hedge|unhedged|does not", case=False)
    rows = [[r["ticker"], r["company"], float(np.clip(r["nd_ebitda"], -0.5, 8)), r["beta_copper"], "yes" if h else "no"]
            for (_, r), h in zip(p.iterrows(), hedger)]
    last = table(ws, 4, 1, ["Ticker", "Company", "Net debt / EBITDA", "Beta to copper", "Hedges / has hedged"], rows,
                 [None, None, "0.0", "0.00", None], [9, 22, 10, 10, 10])
    sc = ScatterChart(); sc.style = 13
    for i, (row, h) in enumerate(zip(rows, hedger)):
        r = 5 + i
        s = sty(xy(ws, 3, 4, r, r, row[0]), C["amber"] if h else C["navy"], line=False, marker="circle", size=7)
        labels(s, val=False, ser=True, sz=700, pos="r")
        sc.series.append(s)
    finish(sc, "Peers: amber = hedges / has hedged", "net debt / EBITDA", "equity beta to copper", legend=None,
           xfmt="0", yfmt="0.0", w=15, h=9)
    place(ws, sc, 7, 4)
    fb = R["fqm_beta"]
    r0 = last + 3
    rows = [[pd.Timestamp(i).to_pydatetime(), r["beta"], r["fcx_beta"]] for i, r in fb.iterrows()]
    l2 = table(ws, r0, 1, ["Week", "First Quantum beta", "FCX beta"], rows, ["dd-mmm-yy", "0.00", "0.00"], [11, 11, 10])
    sc2 = ScatterChart(); sc2.style = 13
    sc2.series.append(sty(xy(ws, 1, 2, r0 + 1, l2, "First Quantum"), C["amber"], 1.5))
    sc2.series.append(sty(xy(ws, 1, 3, r0 + 1, l2, "FCX"), C["navy"], 1.5))
    finish(sc2, "52-week beta to copper (FQM collar programme ~2024 - Q1-2026)", "week", "beta", xfmt="yyyy", yfmt="0.0",
           w=15, h=8)
    place(ws, sc2, 7, 24)


def f16_backtest(wb, R):
    b = R["backtest_layered"]
    ws = sheet(wb, "16 Backtest", "What if FCX had hedged? Layered 12/9/6/3-month programme on 50% of secure volume",
               "Hedge P&L net of premium per year ($bn, approximations: forwards = spot x carry, vols = trailing realised + 2 "
               "pts); COMEX annual average ($/lb, right axis).", "figs/16_backtest.png", "clustered column + line (right axis)")
    rows = [[str(int(r["year"])), r["swap_bn"], r["put80_bn"], r["put70_bn"], r["realised_avg"]] for _, r in b.iterrows()]
    last = table(ws, 4, 1, ["Year", "Swaps $bn", "Put 80% $bn", "Put 70% $bn", "COMEX avg $/lb"], rows,
                 [None, "0.00", "0.00", "0.00", "0.00"], [7, 10, 10, 10, 10])
    bar = BarChart(); bar.type = "col"; bar.gapWidth = 60
    bar.add_data(Reference(ws, min_col=2, max_col=4, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    for s, col in zip(bar.series, (C["navy"], C["teal"], C["green"])):
        bar_sty(s, col)
    ln = LineChart(); ln.add_data(Reference(ws, min_col=5, min_row=4, max_row=last), titles_from_data=True)
    sty(ln.series[0], C["amber"], 1.5, "circle", 4)
    secondary(ln, "$/lb", "0")
    finish(bar, "Hedge P&L by year, net of premium", yt="$bn", yfmt="0.0", w=20, h=9)
    bar.x_axis.tickLblPos = "low"
    bar += ln
    place(ws, bar, 7, 4)


def f17_balance(wb, R):
    bs = R["balance_sheet"]
    ws = sheet(wb, "17 Balance sheet", "Hedged vs unhedged balance sheet: YE2027 net debt and distributions",
               "Net debt excluding PTFI smelter debt at the adverse quantile (1% = worst) and 2027 shareholder distributions "
               "by quantile ($bn); hedges on 50% of secure volume.", "figs/17_balance.png", "line charts (2)")
    keys = ("unhedged", "swap", "put_80", "put_70", "ps_90_70", "collar_90")
    qs = sorted(bs["quantile"].unique())
    rows = [[f"{q:.0%}"] + [float(bs[(bs.strategy == k) & np.isclose(bs["quantile"], q)]["nd_end_ex_smelter"].iloc[0])
                            for k in keys] + [3.0] for q in qs]
    last = table(ws, 4, 1, ["Adverse quantile"] + [SHORT[k] for k in keys] + ["Target floor"], rows,
                 [None] + ["0.00"] * (len(keys) + 1), [10] + [10] * (len(keys) + 1))
    ch = LineChart()
    ch.add_data(Reference(ws, min_col=2, max_col=2 + len(keys), min_row=4, max_row=last), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    for s, k in zip(ch.series, keys):
        sty(s, SC[k], 1.75, "circle", 4)
    sty(ch.series[-1], C["red"], 1.25, dash="dash")
    finish(ch, "YE2027 net debt (ex smelter debt), $bn", "adverse quantile", "$bn", yfmt="0.0", w=15)
    ch.x_axis.tickLblPos = "low"
    place(ws, ch, 11, 4)
    r0 = last + 3
    rows = [[f"{q:.0%}"] + [float(bs[(bs.strategy == k) & np.isclose(bs["quantile"], q)]["sh_returns"].iloc[0]) for k in keys]
            for q in qs]
    l2 = table(ws, r0, 1, ["Quantile"] + [SHORT[k] for k in keys], rows, [None] + ["0.00"] * len(keys), [10] + [10] * len(keys))
    ch2 = LineChart()
    ch2.add_data(Reference(ws, min_col=2, max_col=1 + len(keys), min_row=r0, max_row=l2), titles_from_data=True)
    ch2.set_categories(Reference(ws, min_col=1, min_row=r0 + 1, max_row=l2))
    for s, k in zip(ch2.series, keys):
        sty(s, SC[k], 1.75, "circle", 4)
    finish(ch2, "2027 shareholder distributions, $bn", "quantile", "$bn", yfmt="0.0", w=15)
    place(ws, ch2, 11, 22)


def f18_fan(wb, R):
    f = R["fan"]
    q = np.array(f["q"]); qm = np.array(f["q_market"])
    ws = sheet(wb, "18 Price fan", "2027 price pathway: forward and uncertainty bands",
               "Monthly average COMEX price: forward and quantile bands (historical bootstrap) vs the market (smile) 5%/95%. "
               "Grey helper columns build the stacked bands (formulas).", "figs/18_fan.png", "stacked area + lines")
    rows = []
    for i, m in enumerate(ex.MONTHS):
        r = 5 + i
        rows.append([m.strftime("%b-%y"), f["F0"][i], q[0][i], q[1][i], q[3][i], q[4][i], qm[0][i], qm[4][i],
                     f"=C{r}", f"=D{r}-C{r}", f"=E{r}-D{r}", f"=F{r}-E{r}"])
    last = table(ws, 4, 1, ["Month", "Forward", "Bootstrap 5%", "Bootstrap 25%", "Bootstrap 75%", "Bootstrap 95%",
                            "Market 5%", "Market 95%", "base (hidden)", "5-25% band", "25-75% band", "75-95% band"], rows,
                 [None] + ["0.00"] * 11, [8] + [10] * 11)
    for rr in range(5, last + 1):
        for cc in range(9, 13):
            ws.cell(row=rr, column=cc).font = Font(name="Arial", size=9, color="7F7F7F")
    area = AreaChart(); area.grouping = "stacked"
    area.add_data(Reference(ws, min_col=9, max_col=12, min_row=4, max_row=last), titles_from_data=True)
    area.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    bar_sty(area.series[0], None, invisible=True)
    for s, col in zip(area.series[1:], (C["light"], "8FC1C1", C["light"])):
        bar_sty(s, col)
    ln = LineChart()
    ln.add_data(Reference(ws, min_col=7, max_col=8, min_row=4, max_row=last), titles_from_data=True)
    ln.add_data(Reference(ws, min_col=2, min_row=4, max_row=last), titles_from_data=True)
    sty(ln.series[0], C["red"], 1.25, dash="dash"); sty(ln.series[1], C["red"], 1.25, dash="dash")
    sty(ln.series[2], C["navy"], 1.75, "circle", 4)
    finish(area, "2027 price pathway: forward and uncertainty bands", yt="monthly average $/lb", yfmt="0.0", w=18, h=9)
    area.series[0].tx = SeriesLabel(v=" ")                      # helper series: no legend text (key is invisible)
    area.y_axis.scaling.min = 3
    area += ln
    place(ws, area, 14, 4)


def fs_events(wb, R):
    ws = sheet(wb, "S-c Event replays", "Event replays (concentration risk): hedge effect on 2027 OCF",
               "Δ OCF vs unhedged ($bn), hedges on 50% of secure volume (summary figure c).", "figs_short/c_events.png",
               "clustered bar")
    ev = {"gfc": "2008 crash", "storm_down": "Perfect storm", "rout_2015": "2015 rout", "tariff_on": "15% US tariff",
          "mudrush_2025": "Grasberg outage", "bull_2020": "2020-21 rally"}
    e = R["events"]
    keys = ("put_80", "swap", "futures_comex")
    rows = [[lab] + [float(e[(e.event == k) & (e.strategy == s)]["delta_ocf_vs_unhedged"].iloc[0]) for s in keys]
            for k, lab in list(ev.items())[::-1]]
    last = table(ws, 4, 1, ["Event"] + [SHORT[s] for s in keys], rows, [None, "+0.00;-0.00;0.00", "+0.00;-0.00;0.00",
                                                                        "+0.00;-0.00;0.00"], [16, 10, 10, 12])
    bar = BarChart(); bar.type = "bar"; bar.gapWidth = 50
    bar.add_data(Reference(ws, min_col=2, max_col=4, min_row=4, max_row=last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last))
    for s, col in zip(bar.series, (SC["put_80"], SC["swap"], "9FB3C8")):
        bar_sty(s, col)
    finish(bar, "Event replays: Δ 2027 OCF vs unhedged ($bn)", yt="$bn", yfmt="0", w=15, h=8)
    bar.x_axis.tickLblPos = "low"
    place(ws, bar, 6, 4)


def f19_sensitivity(wb, R):
    from . import sensitivity as se
    S = se.compute(R)
    ws = sheet(wb, "19 Sensitivity", "Copper and gold: sensitivity of 2027 revenue, EBITDA, OCF and available cash flow",
               f"Calibrated 2027 firm model, one price moved at a time; base = average 2027 COMEX forward (copper "
               f"${S['cu0']:.2f}/lb, gold ${S['au0']:,.0f}/oz); volumes, costs, FX and other prices fixed; no hedge. $m.",
               "figs/19_sensitivity.png", "clustered column + scatter with lines")
    u = S["unit"]
    keys = [k for k, _ in se.METRICS]
    cols = ("cu_0.01", "cu_0.10", "cu_1.00", "cu_10pct", "au_1", "au_100", "au_10pct")
    rows = [[name] + [u[c][k] for c in cols] for k, name in se.METRICS]
    rows.append(["Management: EBITDA, 2027/28 avg volume (Q3-2026 call)", None, S["mgmt_cu"], None, None, None,
                 S["mgmt_au"], None])
    last = table(ws, 4, 1, ["2027, $m", "Copper per $0.01/lb", "Copper per $0.10/lb", "Copper per $1.00/lb",
                            f"Copper per 10% (${S['cu0'] * 0.1:.2f}/lb)", "Gold per $1/oz", "Gold per $100/oz",
                            f"Gold per 10% (${S['au0'] * 0.1:,.0f}/oz)"], rows, [None] + ["#,##0.0"] * 7,
                 [44, 11, 11, 11, 12, 10, 10, 12])
    bar = BarChart(); bar.type = "col"; bar.gapWidth = 60
    bar.add_data(Reference(ws, min_col=3, min_row=4, max_row=last - 1), titles_from_data=True)
    bar.add_data(Reference(ws, min_col=7, min_row=4, max_row=last - 1), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=last - 1))
    bar_sty(bar.series[0], C["navy"]); bar_sty(bar.series[1], C["amber"])
    for s_ in bar.series:
        labels(s_, fmt="#,##0", pos="outEnd")
    finish(bar, "Per price step: gross to net ($m)", yt="$m per price step", yfmt="#,##0", w=15, h=8.5)
    place(ws, bar, 10, 4)
    g = S["grid"]
    r0 = last + 4
    ws.cell(row=r0 - 1, column=1, value="Change in 2027 vs base, $bn").font = Font(name="Arial", bold=True, size=9)
    rows = [[float(p)] + [float(g.loc[i, f"{pre}_{k}"]) for pre in ("cu", "au") for k in keys] for i, p in enumerate(g["pct"])]
    l2 = table(ws, r0, 1, ["Price change"] + [f"{n} {lab}" for n in ("Copper", "Gold")
                                              for lab in ("revenue", "EBITDA", "OCF", "avail. CF")], rows,
               ["0%"] + ["0.00"] * 8, [44] + [11] * 8)
    sc = ScatterChart(); sc.style = 13
    for col, name, color, dash in ((2, "Copper: revenue", C["navy"], None), (4, "Copper: operating cash flow", C["navy"], "dash"),
                                   (6, "Gold: revenue", C["amber"], None), (8, "Gold: operating cash flow", C["amber"], "dash")):
        sc.series.append(sty(xy(ws, 1, col, r0 + 1, l2, name), color, 2.0 if dash is None else 1.5, dash=dash))
    ratio = u["cu_10pct"]["revenue"] / u["au_10pct"]["revenue"]
    finish(sc, f"Same % move: copper moves revenue ~{ratio:.0f}x more than gold", "price change vs 2027 forward",
           "change in 2027, $bn", xfmt="0%", yfmt="0", w=15, h=8.5)
    sc.x_axis.tickLblPos = "low"; sc.y_axis.tickLblPos = "low"
    sc.x_axis.scaling.min = -0.3; sc.x_axis.scaling.max = 0.3
    place(ws, sc, 10, 22)


def build_sensitivity(R=None) -> str:
    """Stand-alone workbook with the sensitivity sheet (does not touch FCX_charts.xlsx)."""
    if R is None:
        with open(OUT / "results.pkl", "rb") as fh:
            R = pickle.load(fh)
    INDEX.clear()
    wb = Workbook()
    wb.remove(wb.active)
    f19_sensitivity(wb, R)
    path = OUT / "FCX_Sensitivity_Copper_Gold.xlsx"
    wb.save(path)
    return str(path)


# ------------------------------------------------------------------------------------------------ build
def build(R=None) -> str:
    if R is None:
        with open(OUT / "results.pkl", "rb") as fh:
            R = pickle.load(fh)
    INDEX.clear()
    wb = Workbook()
    idx = wb.active; idx.title = "Index"
    for fn in (f01_exposure, f02_curve, f03_vols, f04_density, f05_approaches, f06_risk, f07_payoffs, f08_ocf, f09_ratios,
               f10_frontier, f11_events, f12_margin, f13_debt, f14_spreads, f15_peers, f16_backtest, f17_balance, f18_fan,
               f19_sensitivity):
        fn(wb, R)
    f06_risk(wb, R, "S-a Risk", "figs_short/a_risk.png", short=True)
    _dist_sheet(wb, R, "S-b OCF", "2027 OCF distribution (summary figure b)", "figs_short/b_ocf.png",
                ("unhedged", "put_80", "swap"), np.arange(0, 26.5, 0.5), short=True)
    fs_events(wb, R)
    # index
    idx["A1"] = "FCX copper hedge - figures as Excel charts"; idx["A1"].font = F_TITLE
    idx["A2"] = ("One sheet per figure: data table on the left, native Excel chart on the right - edit the cells or the "
                 "chart formatting freely. Values from the model run of 12 Nov 2026 (out/results.pkl, COMEX settlement "
                 "11 Nov 2026); nothing re-simulated. Sheet 07: blue cells are inputs, the curves are formulas.")
    idx["A2"].font = F_NOTE
    idx.merge_cells("A2:E2"); idx["A2"].alignment = Alignment(wrap_text=True, vertical="top"); idx.row_dimensions[2].height = 42
    last = table(idx, 4, 1, ["Sheet", "Figure (PNG in out/)", "Title", "Chart type"], [list(r) for r in INDEX], None,
                 [20, 26, 70, 34])
    for i in range(5, last + 1):
        c = idx.cell(row=i, column=1)
        c.hyperlink = f"#'{c.value}'!A1"
        c.font = Font(name="Arial", size=9, color="0563C1", underline="single")
    idx.sheet_view.showGridLines = False
    wb.calculation.fullCalcOnLoad = True
    XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(XLSX)
    return str(XLSX)


if __name__ == "__main__":
    print(build())

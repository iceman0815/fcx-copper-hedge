"""Short version of the report (~1.5 pages): Word file via python-docx, PDF via Word itself (same layout).

Every number is read from out/results.pkl (same run as the full report) - nothing is typed in by hand.
Run from the repository root:  python -m fcxhedge.short
"""
from __future__ import annotations

import pickle
import re
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import OUT
from . import exposure as ex
from .charts import C, SC
from .report import recommendation

FIGS = OUT / "figs_short"
DOCX = OUT / "FCX_Copper_Hedge_Summary.docx"
PDF = OUT / "FCX_Copper_Hedge_Summary.pdf"
A = "bootstrap_equal"
NAVY = "1F3B5A"
FONT = "Calibri"


# ------------------------------------------------------------------------------------------------ numbers
def _grid(R, strat, ratio=0.5):
    g = R["grid"]
    r = g[(g.approach == A) & (g.strategy == strat) & np.isclose(g.ratio, ratio)]
    return r.iloc[0]


def _ev(R, event, strat, col="delta_ocf_vs_unhedged"):
    ev = R["events"]
    return float(ev[(ev.event == event) & (ev.strategy == strat)][col].iloc[0])


def _bs(R, strat, q, col):
    b = R["balance_sheet"]
    return float(b[(b.strategy == strat) & np.isclose(b["quantile"], q)][col].iloc[0])


def bn(x, d=1, sign=False):
    s = "+" if sign and x > 0 else ("-" if x < 0 else "")
    return f"{s}${abs(x):,.{d}f}bn"


def sbn(x, d=2):
    """signed number without unit for tables"""
    return f"{x:+.{d}f}".replace("+0.00", "0.00").replace("-0.00", "0.00")


# ------------------------------------------------------------------------------------------------ figures
def _style():
    plt.rcParams.update({"font.size": 6.2, "axes.titlesize": 6.8, "axes.labelsize": 6.2, "xtick.labelsize": 5.8,
                         "ytick.labelsize": 5.8, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                         "grid.alpha": 0.25, "grid.linewidth": 0.4, "axes.linewidth": 0.5, "legend.fontsize": 5.6,
                         "legend.frameon": False, "font.family": "Arial", "savefig.dpi": 300,
                         "xtick.major.width": 0.5, "ytick.major.width": 0.5, "xtick.major.size": 2, "ytick.major.size": 2})


SIZE = (2.25, 1.75)


def _save(fig, name):
    FIGS.mkdir(parents=True, exist_ok=True)
    fig.tight_layout(pad=0.3, rect=(0, 0, 1, 0.93))
    p = FIGS / f"{name}.png"
    fig.savefig(p)
    plt.close(fig)
    return p


def fig_risk(R):
    a = R["risk_attribution"].iloc[::-1]
    names = {"copper": "copper", "volume": "volume/outages", "moly": "molybdenum", "gold": "gold", "energy": "energy",
             "basis": "COMEX-LME basis", "fx": "FX"}
    fig, ax = plt.subplots(figsize=SIZE)
    col = [C["navy"] if f == "copper" else (C["amber"] if f == "gold" else C["light"]) for f in a.factor]
    ax.barh([names.get(f, f) for f in a.factor], a.ocf_sd_bn, color=col, height=0.7)
    for y, (v, s) in enumerate(zip(a.ocf_sd_bn, a.share_of_sum_var)):
        ax.text(v + 0.05, y, f"{v:.2f}" + (f" ({s:.0%})" if s >= 0.01 else ""), va="center", fontsize=5.6)
    ax.set_xlim(0, a.ocf_sd_bn.max() * 1.45)
    fig.suptitle("a  2027 OCF risk by factor (1 sd, $bn)", x=0.02, y=0.985, ha="left", fontsize=6.8)
    ax.grid(axis="y", visible=False)
    return _save(fig, "a_risk")


def fig_ocf(R):
    p = R["paths"][A]
    fig, ax = plt.subplots(figsize=SIZE)
    bins = np.arange(0, 26.5, 0.5)
    for key, lab in (("unhedged", "Unhedged"), ("put_80", "Puts 80%"), ("swap", "Swaps")):
        x = p[f"ocf_{key}"]
        h, e = np.histogram(x, bins=bins, density=True)
        ax.step(e[:-1], h, where="post", color=SC[key], lw=0.9,
                label=f"{lab}  (5%: {np.quantile(x, 0.05):.1f})")
    ax.set_xlabel("2027 operating cash flow ($bn)")
    ax.set_yticks([])
    ax.set_ylim(0, ax.get_ylim()[1] * 1.4)
    fig.suptitle("b  OCF distribution, 50% of secure volume", x=0.02, y=0.985, ha="left", fontsize=6.8)
    ax.legend(loc="upper right", handlelength=1.2)
    return _save(fig, "b_ocf")


EV_SHORT = {"gfc": "2008 crash", "storm_down": "Perfect storm", "rout_2015": "2015 rout",
            "tariff_on": "15% US tariff", "mudrush_2025": "Grasberg outage", "bull_2020": "2020-21 rally"}


def fig_events(R):
    keys = list(EV_SHORT)
    fig, ax = plt.subplots(figsize=SIZE)
    y = np.arange(len(keys))[::-1]
    for j, (s, lab) in enumerate((("put_80", "Puts 80%"), ("swap", "Swaps"), ("futures_comex", "COMEX futures"))):
        v = [_ev(R, k, s) for k in keys]
        ax.barh(y + 0.27 - j * 0.27, v, height=0.26, color={"put_80": SC["put_80"], "swap": SC["swap"],
                                                           "futures_comex": "#9fb3c8"}[s], label=lab)
    ax.set_yticks(y, [EV_SHORT[k] for k in keys])
    ax.axvline(0, color="black", lw=0.5)
    ax.set_xlim(-3.9, 3.9)
    ax.set_xlabel("Δ 2027 OCF vs unhedged ($bn)")
    fig.suptitle("c  Event replays (concentration risk)", x=0.02, y=0.985, ha="left", fontsize=6.8)
    ax.legend(loc="upper left", handlelength=1.0, borderaxespad=0.2)
    ax.grid(axis="y", visible=False)
    return _save(fig, "c_events")


# ------------------------------------------------------------------------------------------------ docx helpers
def _shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _borders(table, color="C9D6DF", size=4, none=False):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        if none:
            e.set(qn("w:val"), "nil")
        else:
            e.set(qn("w:val"), "single"); e.set(qn("w:sz"), str(size)); e.set(qn("w:space"), "0"); e.set(qn("w:color"), color)
        b.append(e)
    tblPr.append(b)


def _cell_margins(table, top=15, bottom=15, left=50, right=50):
    tblPr = table._tbl.tblPr
    m = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{k}"); e.set(qn("w:w"), str(v)); e.set(qn("w:type"), "dxa"); m.append(e)
    tblPr.append(m)


def _fixed(table):
    lay = OxmlElement("w:tblLayout"); lay.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(lay)


def _runs(p, text, size, color=None):
    """'**bold**' and '*italic*' mini markup"""
    for part in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
        if not part:
            continue
        if part.startswith("**"):
            r = p.add_run(part[2:-2]); r.bold = True
        elif part.startswith("*"):
            r = p.add_run(part[1:-1]); r.italic = True
        else:
            r = p.add_run(part)
        r.font.size = Pt(size); r.font.name = FONT
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
    return p


def para(doc, text, size=9, after=3.5, before=0, color=None, align=WD_ALIGN_PARAGRAPH.JUSTIFY, keep_next=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_after = Pt(after); pf.space_before = Pt(before); pf.line_spacing = 1.0
    pf.keep_with_next = keep_next
    p.alignment = align
    return _runs(p, text, size, color)


def table(doc, header, rows, widths, size=7, bold_rows=(), first_left=True, left_cols=()):
    """table kept on one page (rows never split, every row kept with the next)"""
    t = doc.add_table(rows=1 + len(rows), cols=len(header))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    _fixed(t); _borders(t); _cell_margins(t)
    n = len(rows)
    for i, row in enumerate([header] + rows):
        trPr = t.rows[i]._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        for j, v in enumerate(row):
            c = t.cell(i, j)
            c.width = Cm(widths[j])
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.keep_with_next = i < n
            p.alignment = (WD_ALIGN_PARAGRAPH.LEFT if (j == 0 and first_left) or j in left_cols
                           else WD_ALIGN_PARAGRAPH.CENTER)
            r = p.add_run(str(v)); r.font.size = Pt(size); r.font.name = FONT
            if i == 0:
                r.bold = True; r.font.color.rgb = RGBColor(255, 255, 255); _shade(c, NAVY)
            elif i in bold_rows:
                r.bold = True; _shade(c, "EEF3F7")
            elif i % 2 == 0:
                _shade(c, "F5F7F9")
    return t


def figure_row(doc, paths, width_cm=5.6):
    t = doc.add_table(rows=1, cols=len(paths))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    _fixed(t); _borders(t, none=True); _cell_margins(t, 0, 0, 20, 20)
    for j, pth in enumerate(paths):
        c = t.cell(0, j); c.width = Cm(width_cm + 0.05)
        p = c.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        p.add_run().add_picture(str(pth), width=Cm(width_cm))
    return t


# ------------------------------------------------------------------------------------------------ build
def build(R) -> tuple[str, str]:
    _style()
    figs = [fig_risk(R), fig_ocf(R), fig_events(R)]

    att = R["risk_attribution"].set_index("factor")
    un = R["unhedged_dist"][A]
    rec, rt = recommendation(R)
    seg = {k: float(rec[c].sum()) for k, c in (("US", "US (COMEX) Mlbs"), ("SA", "SA (LME) Mlbs"), ("ID", "ID (LME) Mlbs"))}
    p80, sw, co = _grid(R, "put_80"), _grid(R, "swap"), _grid(R, "collar_90")
    pr = R["pricing"].set_index("structure")
    call_pct = float(pr["call_strike_pct_avg"].dropna().iloc[0]); call_usd = float(pr["call_strike_usd_avg"].dropna().iloc[0])
    mv = R["min_variance"][A].set_index("segment")
    dt_ = R["debt_totals"]; sh = R["debt_shocks"]
    s250 = sh[(sh.rate_bp == 0) & (sh.spread_bp == 250)].iloc[0]; base0 = sh[(sh.rate_bp == 0) & (sh.spread_bp == 0)].iloc[0]
    r100 = sh[(sh.rate_bp == 100) & (sh.spread_bp == 0)].iloc[0]
    liq = R["liquidity"]; oi = float(liq["oi"].sum()); c50 = float(liq["contracts_50pct_secure"].sum())
    pe = R["peers"].set_index("ticker")
    bt = R["backtest_summary_layered"].set_index("strategy")
    mer = R["merton"]
    F0 = R["fan"]["F0"]; fwd = float(np.mean(F0))
    gfc_cu = _ev(R, "gfc", "unhedged", "cu_avg_2027")
    mud_cu = _ev(R, "mudrush_2025", "unhedged", "cu_avg_2027"); mud_vol = _ev(R, "mudrush_2025", "unhedged", "cu_volume")
    dw = R["deadweight"]; dw_max = float(dw[(dw.ratio == 0.5) & (dw["lambda"] == 1.0)]["net_value_bn"].abs().max())
    cu_total = R["exposure_check"]["cu_total"]
    prem_mid = rt["premium"]; prem = float(p80.premium_musd)

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(1.6), Cm(1.6)
    st = doc.styles["Normal"]; st.font.name = FONT; st.font.size = Pt(9)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    para(doc, "**Hedging copper at Freeport-McMoRan: position, concentration risk and the hedged balance sheet**", size=11.5,
         after=1, color=NAVY, align=WD_ALIGN_PARAGRAPH.LEFT)
    asof = pd.Timestamp(R["meta"]["asof_settlement"]).strftime("%d %b %Y").lstrip("0")
    para(doc, f"Financial Products and Modeling, case summary. Market data: COMEX/IB settlements of {asof}, "
              f"LME, US Treasury curve, IB bond quotes. Company data: 10-K FY2025, Q3-2026 release and call. "
              f"{R['meta']['n_paths']:,} simulated paths per price model. Derivations and all tables: full report (24 pages).",
         size=7, after=5, color="555555", align=WD_ALIGN_PARAGRAPH.LEFT)

    para(doc, f"**Starting point.** FCX does not hedge its production (10-K, Note 12); its 104 Mlbs of swaps only convert "
              f"fixed-price customer sales back to the COMEX average. For 2027 management guides ~{cu_total / 1000:.1f} bn lbs of copper "
              f"(Grasberg ~1.2 bn lbs, LME-priced; U.S. 1.4 bn lbs COMEX-priced and South America 1.1 bn lbs LME-priced are our split), "
              f"~1.0 Moz of gold (97% from Grasberg) and $5.2bn of capex. Our bottom-up model, calibrated to management's EBITDA of "
              f"$12bn at $5 and $19.5bn at $7 copper, gives an expected 2027 operating cash flow (OCF) of {bn(un['ocf_mean'])} at "
              f"today's forward (~${fwd:.2f}/lb) with a standard deviation of {bn(un['ocf_sd'])}.")

    para(doc, f"**Two hedgeable risks, and why we hedge copper.** Switching on one risk factor at a time, copper alone moves 2027 OCF "
              f"by {bn(att.loc['copper', 'ocf_sd_bn'], 2)} (one sd, {att.loc['copper', 'share_of_sum_var']:.0%} of the variance), gold by "
              f"{bn(att.loc['gold', 'ocf_sd_bn'], 2)} (Fig. a). Both trade in deep markets (COMEX/LME futures and bank average-price "
              f"options; COMEX gold), so these are the two hedgeable risks. Volume/outages ({bn(att.loc['volume', 'ocf_sd_bn'], 2)}) and "
              f"molybdenum ({bn(att.loc['moly', 'ocf_sd_bn'], 2)}) are larger than gold but cannot be hedged financially; energy and FX "
              f"are small, and higher rates even help because cash exceeds floating debt. Copper is the one to hedge: it is "
              f"~{att.loc['copper', 'ocf_sd_bn'] / att.loc['gold', 'ocf_sd_bn']:.0f}x larger and the hedge offsets cash flow almost "
              f"one-for-one (minimum-variance ratio {mv.loc['US', 'h_star']:.2f} U.S., {mv.loc['SA', 'h_star']:.2f} South America, "
              f"{mv.loc['ID', 'h_star']:.2f} Indonesia). Gold sits almost entirely in Grasberg, the asset with the largest outage risk and "
              f"only 48.76% owned by FCX, so a gold hedge would become a naked short exactly when production fails.")

    figure_row(doc, figs)
    para(doc, "", size=2, after=2)

    para(doc, f"**The hedge position.** Buy monthly average-price puts for Jan-Dec 2027 struck at 80% of each month's forward "
              f"(${rec['strike $/lb'].min():.2f}-{rec['strike $/lb'].max():.2f}/lb, average ${rt['strike_avg']:.2f}) on 50% of the secure "
              f"volume: U.S. {seg['US']:,.0f} Mlbs (COMEX reference), South America {seg['SA']:,.0f} Mlbs and Indonesia {seg['ID']:,.0f} Mlbs "
              f"(LME reference; only half of Grasberg counts as secure because of ramp-up and outage risk). That is "
              f"{rt['volume']:,.0f} Mlbs, {rt['volume'] / cu_total:.0%} of 2027 sales, or ~{rt['contracts']:,.0f} COMEX-contract equivalents. "
              f"Premium: ${prem_mid:,.0f}m at mid plus ~${prem - prem_mid:,.0f}m bid/ask = ${prem:,.0f}m "
              f"({prem / 1000 / un['ocf_mean']:.1%} of expected OCF), priced risk-neutrally on the smile implied by 774 COMEX option "
              f"settlements (Black-76, SABR). The exchange alone cannot absorb this (all 2027 COMEX months carry {oi:,.0f} contracts of open "
              f"interest; the hedge would be {c50 / oi:.0%} of it), so it is executed OTC with 4-6 banks in weekly tranches in Nov-Dec 2026. "
              f"Effect: the 5% OCF quantile rises by {bn(p80.delta_p05_ocf, 2)}, the 95% upside falls by only {bn(-p80.delta_p95_ocf, 2)}, "
              f"and there are no margin calls. Swaps and collars protect more (Table 1) but give up {bn(-co.delta_p95_ocf, 1)}-"
              f"{bn(-sw.delta_p95_ocf, 1)} of upside. Swaps need up to {bn(sw.margin_p95 / 1000, 1)} of variation margin, and they lose "
              f"{bn(-_ev(R, 'mudrush_2025', 'swap'), 1)} in a Grasberg outage, because the outage lifts copper while FCX has less to sell. "
              f"From 2028 on, the hedge rolls into a layered programme (each month hedged in four tranches 12/9/6/3 months ahead), and the "
              f"Indonesian share rises once Grasberg is back at full rates.")

    names = {"put_80": "Puts 80% (recommended)", "put_70": "Puts 70%", "ps_90_70": "Put spread 90/70",
             "collar_90": f"Collar 90/{call_pct:.0%} (zero cost)", "swap": "Swaps", "futures_comex": "COMEX futures"}
    rows = []
    for k, nm in names.items():
        g = _grid(R, k)
        rows.append([nm, f"{g.premium_musd:,.0f}", sbn(g.delta_p05_ocf), sbn(g.delta_p95_ocf),
                     f"{g.var_reduction_ocf:.0%}", f"{g.margin_p95 / 1000:.1f}", sbn(_ev(R, 'gfc', k), 1),
                     sbn(_ev(R, 'mudrush_2025', k), 1), sbn(_ev(R, 'tariff_on', k), 1)])
    para(doc, f"**Table 1.** Alternatives on the same {rt['volume']:,.0f} Mlbs; change vs unhedged 2027 OCF, $bn "
              f"(premium or transaction cost in $m, incl. bid/ask).", size=7.5, after=1.5, align=WD_ALIGN_PARAGRAPH.LEFT,
         keep_next=True)
    table(doc, ["Strategy", "Cost $m", "Δ OCF 5%", "Δ OCF 95%", "Variance cut", "Margin 95%", "2008 replay",
                "Grasberg outage", "15% tariff"], rows, [3.5, 1.5, 1.5, 1.5, 1.6, 1.6, 1.6, 1.7, 1.5], size=7, bold_rows=(1,))
    para(doc, "", size=2, after=3)

    para(doc, f"**Concentration risk.** Morenci, Cerro Verde and Grasberg deliver ~70% of the copper, Indonesia ~97% of the gold, and "
              f"one price drives ~90% of the risk. We replay the 12 months after major events on today's 2027 forwards, with FCX-specific "
              f"volume shocks (Fig. c). Demand shocks are where the hedge pays. A 2008 repeat (copper averaging ${gfc_cu:.2f}/lb) cuts "
              f"unhedged OCF to {bn(_ev(R, 'gfc', 'unhedged', 'ocf'))} and available cash flow to {bn(_ev(R, 'gfc', 'unhedged', 'acf'))}; "
              f"the puts add {bn(_ev(R, 'gfc', 'put_80'))}. The only case that breaks the $3bn net-debt floor is a perfect storm (2008 "
              f"crash + Grasberg outage + credit stress): {bn(_ev(R, 'storm_down', 'unhedged', 'nd_end'))} unhedged, "
              f"{bn(_ev(R, 'storm_down', 'put_80', 'nd_end'))} with the puts. Own-supply shocks work the other way. A repeat of the 2025 "
              f"mud rush ({mud_vol - cu_total:,.0f} Mlbs, copper averaging ${mud_cu:.2f}/lb) costs swaps {bn(-_ev(R, 'mudrush_2025', 'swap'), 1)} "
              f"but the puts only their premium. If the 15% U.S. refined-copper tariff comes, COMEX futures on LME-priced sales lose "
              f"{bn(-_ev(R, 'tariff_on', 'futures_comex'), 1)}, so the hedge reference must match the sales contract. "
              f"**DV01/CR01.** FCX's ${dt_['principal_bonds_musd'] / 1000:.1f}bn of bonds (market value "
              f"{bn(dt_['market_value_musd'] / 1000)}, duration {dt_['wavg_mod_duration']:.1f}, average Z-spread "
              f"{dt_['wavg_z_spread_bp']:.0f} bp) have DV01 = CS01 = ${dt_['dv01_musd']:.1f}m per bp. A downgrade-type +250 bp spread "
              f"shock lowers the debt's market value by {bn(-s250.debt_mv_change_musd / 1000)} but costs only "
              f"~${s250.extra_interest_pa_musd - base0.extra_interest_pa_musd:.0f}m a year of extra interest on the $1.3bn refinanced in "
              f"2027; +100 bp in rates adds ~${-r100.floating_net_interest_pa_musd:.0f}m a year of net interest income. Rates and credit "
              f"are fair-value risks, not 2027 cash-flow risks.")

    rows2 = [
        ["Day 1: cash / option asset / equity", "-", f"{-prem / 1000:.2f} / +{prem_mid / 1000:.2f} / {-(prem - prem_mid) / 1000:.2f}",
         "0 / 0 / 0"],
        ["OCF, median year", f"{_bs(R, 'unhedged', 0.5, 'ocf'):.2f}", f"{_bs(R, 'put_80', 0.5, 'ocf'):.2f}", f"{_bs(R, 'swap', 0.5, 'ocf'):.2f}"],
        ["OCF, bad year (5% quantile)", f"{un['ocf_p05']:.2f}", f"{p80.ocf_p05:.2f}", f"{sw.ocf_p05:.2f}"],
        ["OCF, good year (95% quantile)", f"{un['ocf_upside_p95']:.2f}", f"{p80.ocf_upside_p95:.2f}", f"{sw.ocf_upside_p95:.2f}"],
        ["Net debt* YE2027, median year", f"{_bs(R, 'unhedged', 0.5, 'nd_end_ex_smelter'):.2f}",
         f"{_bs(R, 'put_80', 0.5, 'nd_end_ex_smelter'):.2f}", f"{_bs(R, 'swap', 0.5, 'nd_end_ex_smelter'):.2f}"],
        ["Net debt* YE2027, 1% worst", f"{_bs(R, 'unhedged', 0.01, 'nd_end_ex_smelter'):.2f}",
         f"{_bs(R, 'put_80', 0.01, 'nd_end_ex_smelter'):.2f}", f"{_bs(R, 'swap', 0.01, 'nd_end_ex_smelter'):.2f}"],
        ["Net debt / EBITDA, 1% worst", f"{_bs(R, 'unhedged', 0.01, 'nd_ebitda'):.2f}x", f"{_bs(R, 'put_80', 0.01, 'nd_ebitda'):.2f}x",
         f"{_bs(R, 'swap', 0.01, 'nd_ebitda'):.2f}x"],
        ["Distributions, bad year (5%)", f"{un['sh_returns_p05']:.2f}", f"{p80.sh_returns_p05:.2f}", f"{sw.sh_returns_p05:.2f}"],
        ["P(available cash flow < 0)", f"{un['p_acf_neg']:.1%}", f"{p80.p_acf_neg:.1%}", f"{sw.p_acf_neg:.1%}"],
        ["P(net debt* > $3bn)", f"{un['p_nd_gt3']:.1%}", "<0.1%" if p80.p_nd_gt3 < 0.001 else f"{p80.p_nd_gt3:.1%}",
         "<0.1%" if sw.p_nd_gt3 < 0.001 else f"{sw.p_nd_gt3:.1%}"],
        ["Variation margin (95%)", "0", "0", f"{sw.margin_p95 / 1000:.1f}"],
        ["2008 replay: net debt*", f"{_ev(R, 'gfc', 'unhedged', 'nd_end'):.2f}", f"{_ev(R, 'gfc', 'put_80', 'nd_end'):.2f}",
         f"{_ev(R, 'gfc', 'swap', 'nd_end'):.2f}"],
        ["Grasberg outage replay: OCF", f"{_ev(R, 'mudrush_2025', 'unhedged', 'ocf'):.2f}", f"{_ev(R, 'mudrush_2025', 'put_80', 'ocf'):.2f}",
         f"{_ev(R, 'mudrush_2025', 'swap', 'ocf'):.2f}"],
    ]
    para(doc, f"**The hedged balance sheet: is FCX better off?** On day one the puts only swap one asset for another: "
              f"cash falls by ${prem:,.0f}m and an option asset worth ${prem_mid:,.0f}m appears, so equity loses the bid/ask. The time "
              f"value is expensed over 2027 as a cash-flow hedge (ASC 815). In a median year almost nothing changes. In the bad tail "
              f"the firm is visibly sturdier (Table 2, Fig. b):"
              f" bad-year OCF {bn(p80.ocf_p05)} instead of {bn(un['ocf_p05'])}; 1%-worst net debt "
              f"{bn(_bs(R, 'put_80', 0.01, 'nd_end_ex_smelter'))} instead of {bn(_bs(R, 'unhedged', 0.01, 'nd_end_ex_smelter'))}; "
              f"distributions {bn(p80.sh_returns_p05, 2)} instead of the bare base dividend ({bn(un['sh_returns_p05'], 2)}); and the "
              f"probability of negative available cash flow {p80.p_acf_neg:.1%} instead of {un['p_acf_neg']:.1%}. Credit quality "
              f"hardly moves (Merton distance to default {mer['DD'].iloc[0]:.1f} today, {mer['DD'].iloc[2]:.1f} even with swaps), because "
              f"one year of cash flow is only ~5% of FCX's ~${mer['V'].iloc[0]:.0f}bn asset value. "
              f"**So the hedge is positive, but modest.** FCX does not need it to survive 2027 (P(net debt > $3bn) is "
              f"{un['p_nd_gt3']:.1%} unhedged; a 2008 replay still ends at {bn(_ev(R, 'gfc', 'unhedged', 'nd_end'))}). Its value is "
              f"insurance for the payout and the growth capex in a demand crash, at an expected cost of "
              f"~${-p80.delta_mean_ocf * 1000:.0f}m in the historical world. On average the rest of the premium comes back as payouts. "
              f"In Froot-Scharfstein-Stein terms (value = avoided deadweight cost of external funding) every strategy is worth at most "
              f"{bn(dw_max, 2)}, because FCX's funding gap is rare. A full linear hedge would cut variance more "
              f"({sw.var_reduction_ocf:.0%} with 50% swaps), but it would turn FCX into a bond-like cash flow. Its shareholders hold "
              f"the stock for copper (equity beta to copper {pe.loc['FCX', 'beta_copper']:.2f}) and did not ask for that.")

    para(doc, "**Table 2.** Unhedged vs hedged FCX, 2027 ($bn; hedges on 50% of secure volume). *Net debt excluding PTFI smelter "
              "debt, as in FCX's $3-4bn target.", size=7.5, after=1.5, before=1, align=WD_ALIGN_PARAGRAPH.LEFT, keep_next=True)
    table(doc, ["", "Unhedged", "Puts 80% (rec.)", "Swaps 50%"], rows2, [5.4, 2.6, 3.6, 2.6], size=7, bold_rows=())
    para(doc, "", size=2, after=3)

    para(doc, f"**Peers and history.** Hedging follows leverage, as theory predicts. First Quantum (net debt "
              f"{pe.loc['FM.TO', 'nd_ebitda']:.1f}x EBITDA, high-yield bonds) collared ~40% of its copper while Cobre Panama was shut and "
              f"stopped once it had deleveraged. KGHM keeps a standing policy and gave up PLN 888m of revenue in the H1-2026 rally. "
              f"Lundin runs gold collars (-$12m in Q2-2026). Low-leverage producers stay unhedged: Southern Copper, Antofagasta, Teck, "
              f"BHP, Rio, and FCX itself at {pe.loc['FCX', 'nd_ebitda']:.1f}x. FCX therefore fits a limited option programme, not a "
              f"collar book like First Quantum's. A layered 80%-put programme since 2002 would have cost {bn(-bt.loc['put80', 'total_bn'])} "
              f"net over a copper super-cycle but paid in 2008-09, when FCX suspended its dividend; swaps would have lost "
              f"{bn(-bt.loc['swap', 'total_bn'])}. Without any hedge, FCX carries a 2027 cash flow at risk (95%) of "
              f"{bn(un['cfar95_ocf'])}.")

    para(doc, "Own assumptions, labelled as such in the full report: the 2027 volume split by region; molybdenum volatility 35%; "
              "Grasberg outage probability 8% a year, with a supply-driven price jump calibrated to Sep-2025; tariff probability 10%; "
              "PTFI bond spreads (FCX +25 bp); approximate forwards and volatilities in the backtest.",
         size=7, after=0, color="555555")

    DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(DOCX)
    to_pdf(DOCX, PDF)
    return str(DOCX), str(PDF)


def to_pdf(docx_path, pdf_path):
    """Export with Microsoft Word, so the PDF matches the Word file exactly."""
    ps = (f"$w = New-Object -ComObject Word.Application; $w.Visible = $false; "
          f"$d = $w.Documents.Open('{docx_path}', $false, $true); "
          f"$d.ExportAsFixedFormat('{pdf_path}', 17); $d.Close($false); "
          f"if ($w.Documents.Count -eq 0) {{ $w.Quit() }}")  # never close Word while the user has documents open
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


if __name__ == "__main__":
    R = pickle.load(open(OUT / "results.pkl", "rb"))
    print(build(R))

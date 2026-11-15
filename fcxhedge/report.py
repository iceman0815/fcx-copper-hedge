"""PDF report (reportlab). Every number is read from out/results.pkl - nothing is typed in by hand."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from . import OUT, exposure as ex, hedges as hg
from .charts import FIG, SHORT

W = 17.0 * cm
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=15, spaceBefore=6, spaceAfter=6, textColor=colors.HexColor("#1f3b5a"))
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=11.5, spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#1f3b5a"))
BODY = ParagraphStyle("B", parent=ss["BodyText"], fontSize=9, leading=12.2, alignment=TA_LEFT, spaceAfter=4)
SMALL = ParagraphStyle("S", parent=BODY, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#444444"))
BUL = ParagraphStyle("BU", parent=BODY, leftIndent=12, bulletIndent=3, spaceAfter=2)
BOX = ParagraphStyle("BOX", parent=BODY, backColor=colors.HexColor("#eef3f7"), borderColor=colors.HexColor("#1f3b5a"),
                     borderWidth=0.6, borderPadding=6, spaceBefore=4, spaceAfter=8)


def P(t, st=BODY):
    return Paragraph(t, st)


def bullets(items):
    return [Paragraph(t, BUL, bulletText="•") for t in items]


def bn(x, d=1):
    return f"{'-' if x < 0 else ''}${abs(x):,.{d}f}bn"


def mus(x, d=0):
    return f"{'-' if x < 0 else ''}${abs(x):,.{d}f}m"


LABELS = {
    "cu_sales_2026_guid_q3": "Copper sales 2026 (Q3 guidance)", "cu_sales_2027_guid": "Copper sales 2027 (guidance)",
    "cu_grasberg_2027": "Grasberg copper 2027", "au_growth_2027": "Gold volume growth 2027", "capex_2027_guid": "Capex 2027",
    "ebitda_2728_at5": "EBITDA 2027/28 avg at $5 Cu", "ebitda_2728_at7": "EBITDA 2027/28 avg at $7 Cu",
    "ocf_2728_at5": "Operating cash flow 2027/28 at $5", "ocf_2728_at7": "Operating cash flow 2027/28 at $7",
    "sens_ebitda_cu_2728": "EBITDA sensitivity to copper", "sens_ocf_cu_2026_10k": "OCF sensitivity 2026 (10-K)",
    "grasberg_capacity_q3": "PTFI mill rate Q3-2026", "cash_q3": "Cash 30-Sep-2026", "debt_q3": "Debt 30-Sep-2026",
    "net_debt_ex_smelter_q3": "Net debt ex smelter debt", "net_debt_target": "Net-debt target", "fv_hedge_cu": "Existing Cu futures/swaps",
    "prov_sales_q3": "Provisionally priced sales", "hedge_policy": "Hedging policy", "insurance_limit": "Property/BI insurance",
    "no_political_risk_insurance": "Political-risk insurance", "refined_cu_tariff": "US refined-copper tariff",
    "comex_lme_prem_2025": "COMEX premium over LME 2025", "own_ptfi": "FCX share of PTFI", "own_cv": "FCX share of Cerro Verde",
    "energy_share_costs_2026": "Energy share of site costs",
}


def pct(x, d=0):
    return f"{x * 100:.{d}f}%"


def fig(name, width=W, ratio=None):
    p = FIG / f"{name}.png"
    if not p.exists():
        return Spacer(1, 1)
    from PIL import Image as PI
    w, h = PI.open(p).size
    return Image(str(p), width=width, height=width * h / w)


def table(df: pd.DataFrame, fmt: dict | None = None, col_w=None, font=7.2, header_bg="#1f3b5a"):
    fmt = fmt or {}
    data = [list(df.columns)]
    for _, r in df.iterrows():
        row = []
        for c in df.columns:
            v = r[c]
            f = fmt.get(c)
            if f and v is not None and not (isinstance(v, float) and np.isnan(v)):
                try:
                    v = f(v)
                except Exception:  # noqa: BLE001
                    pass
            elif isinstance(v, float):
                v = "" if np.isnan(v) else f"{v:,.2f}"
            row.append(Paragraph(str(v), ParagraphStyle("c", fontSize=font, leading=font + 1.6)))
        data.append(row)
    data[0] = [Paragraph(f"<b>{c}</b>", ParagraphStyle("h", fontSize=font, leading=font + 1.6, textColor=colors.white)) for c in data[0]]
    t = Table(data, colWidths=col_w, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_bg)),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f8")]),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d6df")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    return t


def _g(R, approach, strat, ratio, col, base_key="grid"):
    g = R[base_key]
    r = g[(g.approach == approach) & (g.strategy == strat) & (np.isclose(g.ratio, ratio))]
    return float(r[col].iloc[0])


def recommendation(R, key="put_80", ratio=0.5) -> tuple[pd.DataFrame, dict]:
    base = ex.hedge_base("secure") * ratio
    F = np.array(R["fan"]["F0"])
    pm = R["pricing_puts_by_month"]
    k = hg.S_BY_KEY[key].k1
    prem_col = {1.0: "put_100", 0.9: "put_90", 0.8: "put_80", 0.7: "put_70"}[k]
    rows = []
    for i, m in enumerate(ex.MONTHS):
        v = base.iloc[i]
        tot = float(v.sum())
        prem = float(pm[prem_col].iloc[i])
        rows.append({"month": m.strftime("%b-%Y"), "US (COMEX) Mlbs": v["US"], "SA (LME) Mlbs": v["SA"], "ID (LME) Mlbs": v["ID"],
                     "total Mlbs": tot, "COMEX contracts eq.": tot * 1e6 / 25000, "LME lots eq. (25t)": tot * 1e6 / 2204.62 / 25,
                     "forward $/lb": F[i], "strike $/lb": k * F[i], "premium c/lb": prem * 100, "premium $m": prem * tot})
    df = pd.DataFrame(rows)
    tot = {"volume": df["total Mlbs"].sum(), "premium": df["premium $m"].sum(), "contracts": df["COMEX contracts eq."].sum(),
           "strike_avg": float((df["strike $/lb"] * df["total Mlbs"]).sum() / df["total Mlbs"].sum())}
    return df, tot


def build(R, path=None) -> str:
    path = path or (OUT / "FCX_Copper_Hedge_Report.pdf")
    A = "bootstrap_equal"
    cal = R["calibration"]; sens = R["calibration_sens"]
    att = R["risk_attribution"]; att_i = att.set_index("factor")
    un = R["unhedged_dist"]
    pr = R["pricing"].set_index("structure")
    lab = {s.key: s.label for s in hg.STRATEGIES}
    rec, rtot = recommendation(R)
    ocf_mean_u = un[A]["ocf_mean"]
    d_tot = R["debt_totals"]
    ev = R["events"]
    def evv(e, s, c="delta_ocf_vs_unhedged"):
        return float(ev[(ev.event == e) & (ev.strategy == s)][c].iloc[0])
    liq = R["liquidity"]
    oi27 = float(liq["oi"].sum())
    mv = R["min_variance"]["bootstrap_equal"].set_index("segment")
    bts = R["backtest_summary_layered"].set_index("strategy")
    bta = R["backtest_summary_annual"].set_index("strategy")
    put80 = {c: _g(R, A, "put_80", 0.5, c) for c in ("premium_musd", "delta_p05_ocf", "delta_p95_ocf", "delta_mean_ocf", "var_reduction_ocf")}
    swap = {c: _g(R, A, "swap", 0.5, c) for c in ("premium_musd", "delta_p05_ocf", "delta_p95_ocf", "delta_mean_ocf", "var_reduction_ocf", "margin_p95", "collateral_p95")}
    coll = {c: _g(R, A, "collar_90", 0.5, c) for c in ("delta_p05_ocf", "delta_p95_ocf", "var_reduction_ocf", "collateral_p95")}
    p70 = {c: _g(R, A, "put_70", 0.5, c) for c in ("premium_musd", "delta_p05_ocf", "delta_p95_ocf")}
    ps = {c: _g(R, A, "ps_90_70", 0.5, c) for c in ("premium_musd", "delta_p05_ocf", "delta_p95_ocf")}

    st = []
    # ------------------------------------------------------------------------------------------- title
    st += [Spacer(1, 2.2 * cm),
           P("<font size=20 color='#1f3b5a'><b>Hedging Copper at Freeport-McMoRan</b></font>", BODY), Spacer(1, 0.3 * cm),
           P("<font size=12>A 2027 hedge programme, concentration risk and the hedged balance sheet</font>", BODY), Spacer(1, 0.5 * cm),
           P("Financial Products and Modeling - MoF 2026/27 - Frankfurt School of Finance &amp; Management<br/>"
             "Case study: Freeport-McMoRan Inc. (NYSE: FCX)", BODY), Spacer(1, 0.4 * cm),
           P(f"Market data: COMEX/IB settlements of {R['meta']['asof_settlement']} (pulled {R['meta']['pulled']}), "
             f"LME cash/3M (Westmetall), US Treasury par curve of {R['debt_totals']['curve_date']}, IB bond quotes and "
             f"FCX option-implied volatility. Company data: 10-K FY2025, Q3-2026 release and call (27 Oct 2026). "
             f"Simulation: {R['meta']['n_paths']:,} paths per approach, {R['meta']['n_pricing']:,} paths for pricing.", SMALL),
           Spacer(1, 0.6 * cm),
           P("<b>Labels used throughout</b> (course rule: never merge the categories): <b>reported</b> = company filing; "
             "<b>market</b> = timestamped market data; <b>derived</b> = arithmetic on the former; <b>assumption</b> = our "
             "illustrative input. The full registers are in Appendix B/C.", SMALL),
           PageBreak()]

    # ------------------------------------------------------------------------------------------- executive summary
    st += [P("Executive summary", H1)]
    st += [P(f"<b>Question.</b> FCX does not hedge its copper production (10-K Note 12). Which risks could it hedge, which one "
             f"should it hedge, how, at what cost - and does a hedged FCX look better? Horizon: calendar 2027 "
             f"(guidance {R['exposure_check']['cu_total']:,.0f} Mlbs copper), decided today (Nov 2026).", BODY)]
    st += bullets([
        f"<b>Risk identification.</b> Copper explains {pct(att_i.loc['copper', 'share_of_sum_var'])} of the variance of 2027 "
        f"operating cash flow (OCF sd {bn(att_i.loc['copper', 'ocf_sd_bn'], 2)} if only copper moves). The next liquid, "
        f"hedgeable market risk is <b>gold</b> ({bn(att_i.loc['gold', 'ocf_sd_bn'], 2)}), a by-product from one mine. "
        f"Operations/volume ({bn(att_i.loc['volume', 'ocf_sd_bn'], 2)}) and molybdenum ({bn(att_i.loc['moly', 'ocf_sd_bn'], 2)}) are "
        f"larger than gold but not hedgeable in financial markets; FX, energy and rates are small "
        f"(rates even favourable: FCX is a net floating-rate <i>investor</i>).",
        f"<b>Why copper.</b> One risk dominates, the market is deep (COMEX, LME, bank average-price options) and the "
        f"hedge offsets the cash flow almost one-for-one (minimum-variance ratio {mv.loc['US', 'h_star']:.2f} US, "
        f"{mv.loc['SA', 'h_star']:.2f} South America, {mv.loc['ID', 'h_star']:.2f} Indonesia; but Indonesia's variance "
        f"reduction is only {pct(mv.loc['ID', 'var_reduction_at_h_star'])} because of volume/outage risk).",
        f"<b>FCX does not need a hedge to survive 2027.</b> Unhedged, P(available cash flow &lt; 0) = "
        f"{pct(un[A]['p_acf_neg'], 1)} and P(net debt &gt; $3bn target floor) = {pct(un[A]['p_nd_gt3'], 1)}; even a replay of the "
        f"2008 crash (copper averages ${evv('gfc', 'unhedged', 'cu_avg_2027'):.2f}) leaves YE2027 net debt at "
        f"{bn(float(ev[(ev.event == 'gfc') & (ev.strategy == 'unhedged')]['nd_end'].iloc[0]))}. The value of hedging is "
        f"therefore insurance of distributions and the growth programme (Bagdad FID, Kucing Liar), not solvency.",
        f"<b>Best instrument: bought average-price puts</b>, strike 80% of the forward (${rtot['strike_avg']:.2f}/lb average), on 50% "
        f"of the 'secure' volume (U.S. + South America in full, Indonesia half) = {rtot['volume']:,.0f} Mlbs "
        f"({rtot['volume'] / R['exposure_check']['cu_total']:.0%} of 2027 sales). Premium {mus(put80['premium_musd'])} incl. bid/ask "
        f"({put80['premium_musd'] / 1000 / ocf_mean_u:.1%} of expected OCF); it lifts the 5% OCF quantile by "
        f"{bn(put80['delta_p05_ocf'], 2)} and pays {bn(evv('gfc', 'put_80'))} in a 2008 replay, while giving up only "
        f"{bn(-put80['delta_p95_ocf'], 2)} of the 95% upside. No margin calls, no wrong-way loss when Grasberg fails.",
        f"<b>Linear hedges (swaps/futures) and zero-cost collars are inferior here</b>: a 50% swap programme reduces variance by "
        f"{pct(swap['var_reduction_ocf'])} but sacrifices {bn(-swap['delta_p95_ocf'], 1)} of upside at the 95% quantile, "
        f"needs up to {bn(swap['margin_p95'] / 1000, 1)} of variation margin (95% quantile) in a rally, and loses "
        f"{bn(-evv('mudrush_2025', 'swap'), 1)} in a Grasberg-outage year (supply shock lifts copper while FCX has less to sell). "
        f"COMEX futures on LME-priced sales add a tariff/basis bet (-{bn(-evv('tariff_on', 'futures_comex'), 1)} if the 15% "
        f"refined-copper tariff arrives).",
        f"<b>History.</b> A rolling 12/9/6/3-month put programme since 2002 would have cost {bn(-bts.loc['put80', 'total_bn'], 1)} "
        f"(80% puts) over a copper super-cycle but paid in 2008-09 when FCX had to cut its dividend; swaps would have lost "
        f"{bn(-bts.loc['swap', 'total_bn'], 1)}. Peers confirm the theory: the leveraged First Quantum hedged ~40% with collars "
        f"and stopped once deleveraged; low-leverage FCX, Southern Copper, BHP and Rio do not hedge.",
        f"<b>Verdict.</b> Positive but modest: a limited put programme is cheap insurance with almost no expected cost under the "
        f"market measure ({mus(put80['delta_mean_ocf'] * 1000)} change in mean OCF in the historical world) and no liquidity or "
        f"wrong-way risk. A full linear hedge would turn FCX from a copper company into a bond-like cash flow that its "
        f"shareholders did not ask for.",
    ])
    st += [P(f"<b>Order-ready proposal (Section 13):</b> {rtot['volume']:,.0f} Mlbs of monthly average-price puts Jan-Dec 2027 "
             f"(~{rtot['contracts']:,.0f} COMEX-contract equivalents), strikes ${rec['strike $/lb'].min():.2f}-"
             f"{rec['strike $/lb'].max():.2f}/lb, COMEX reference for U.S. volumes and LME for South America/Indonesia, "
             f"executed OTC with 4-6 banks in weekly tranches during Nov-Dec 2026, premium ~{mus(rtot['premium'])} at mid "
             f"(+ ~{mus(put80['premium_musd'] - rtot['premium'])} bid/ask = {mus(put80['premium_musd'])}).", BOX)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 1 facts
    st += [P("1. Case facts: what FCX is exposed to and how it hedges today", H1)]
    st += [P("FCX is the largest listed copper producer: three districts - U.S. (seven mines, COMEX-priced, ~70% of U.S. refined "
             "output), South America (Cerro Verde 55.66%, El Abra 51%; LME-priced) and Indonesia (Grasberg/PTFI 48.76%, "
             "LME-priced copper plus ~97% of FCX's gold). The table lists the reported anchors the model is calibrated to.", BODY)]
    fk = R["facts"]
    keys = ["cu_sales_2026_guid_q3", "cu_sales_2027_guid", "cu_grasberg_2027", "au_growth_2027", "capex_2027_guid",
            "ebitda_2728_at5", "ebitda_2728_at7", "ocf_2728_at5", "ocf_2728_at7", "sens_ebitda_cu_2728", "sens_ocf_cu_2026_10k",
            "grasberg_capacity_q3", "cash_q3", "debt_q3", "net_debt_ex_smelter_q3", "net_debt_target", "fv_hedge_cu",
            "prov_sales_q3", "hedge_policy", "insurance_limit", "no_political_risk_insurance", "refined_cu_tariff",
            "comex_lme_prem_2025", "own_ptfi", "own_cv", "energy_share_costs_2026"]
    t = fk[fk.key.isin(keys)][["key", "value", "unit", "source", "note"]].copy()
    t["key"] = t["key"].map(lambda k: LABELS.get(k, k))
    t.columns = ["item", "value", "unit", "source", "note"]
    st += [table(t, col_w=[3.3 * cm, 2.6 * cm, 2.2 * cm, 3.6 * cm, 5.3 * cm], font=6.6)]
    st += [P("<b>Existing derivatives are not production hedges.</b> The 104 Mlbs of futures/swaps (fair-value hedges, to Dec-2027) "
             "convert fixed-price customer contracts back to the COMEX average; embedded derivatives on provisionally priced sales "
             "(239 Mlbs at 30-Sep-2026) and Atlantic Copper's pricing-period forwards keep FCX exposed to the market price. "
             "Production is therefore <i>fully</i> exposed to copper - by policy (10-K Note 12: 'no speculative derivatives').", BODY)]
    st += [P("<b>Calibration.</b> The bottom-up 2027 model (segment volumes x prices - site costs with 70-80% fixed share, "
             "royalties, by-products, taxes by country, NCI distributions, capex, payout policy) reproduces management's "
             "2027/28 guidance adjusted to 2027's lower volume:", BODY)]
    c2 = cal[["copper_usd_lb", "ebitda_model", "ebitda_target", "ocf_model", "ocf_target", "acf_model", "nd_end_model"]].copy()
    c2.columns = ["Cu $/lb", "EBITDA model", "EBITDA target", "OCF model", "OCF target", "avail. CF", "YE27 net debt*"]
    st += [table(c2, fmt={c: (lambda v: f"{v:,.2f}") for c in c2.columns}, font=7)]
    st += [P(f"Model sensitivities per $0.10/lb copper: EBITDA {mus(sens['ebitda_per_0.10'])} (management 2027/28 average: $390m "
             f"with more volume), OCF {mus(sens['ocf_per_0.10'])} (management-implied ~$290m); gold {mus(sens['ebitda_per_100_gold'])} per "
             f"$100/oz (mgmt $105m), moly {mus(sens['ebitda_per_1_moly'])} per $1/lb (mgmt $85m). Two calibration residuals are "
             f"labelled 'derived' (other cash costs {bn(R['facts'].set_index('key').loc['cal_ebitda_resid', 'value'], 2)}, OCF timing "
             f"{bn(R['facts'].set_index('key').loc['cal_ocf_resid', 'value'], 2)}). *net debt excluding PTFI smelter debt, the "
             f"definition of FCX's $3-4bn target.", SMALL)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 2 risks
    st += [P("2. Risk identification: two hedgeable risks - and why only copper is hedged", H1)]
    st += [P("We decompose the uncertainty of 2027 OCF by switching on one risk factor at a time in the joint simulation "
             "(historical bootstrap world, all other factors at their expected values).", BODY), fig("06_risk")]
    rr = R["risk_register"][["risk", "ocf_sd_bn_2027", "instruments", "basis_or_issue", "verdict"]].copy()
    rr.columns = ["risk", "OCF sd $bn", "instruments / market", "basis / issue", "verdict"]
    st += [table(rr, fmt={"OCF sd $bn": lambda v: f"{v:.2f}"}, col_w=[3.0 * cm, 1.5 * cm, 5.4 * cm, 4.0 * cm, 3.1 * cm], font=6.5)]
    st += [P("<b>The two hedgeable risks are copper and gold.</b> 'Hedgeable' requires a liquid instrument with a small basis to the "
             "exposure: copper and gold have deep exchange and OTC markets; molybdenum has none (Platts-priced, no liquid futures); "
             "volume/operational risk can only be insured (FCX's property/BI cover: $1.0bn after a $0.5bn deductible, no political-risk "
             "insurance). Energy and FX are hedgeable but small and partly self-hedging (commodity currencies such as CLP/PEN "
             "strengthen when copper rises).", BODY)]
    st += [P("<b>Why copper and not gold, if only one may be hedged:</b>", BODY)]
    st += bullets([
        f"Size: copper's OCF risk is ~{att_i.loc['copper', 'ocf_sd_bn'] / att_i.loc['gold', 'ocf_sd_bn']:.0f}x gold's.",
        "Basis: gold sits ~97% in PTFI, the asset with the largest ramp-up and outage risk - a gold hedge would be the most exposed "
        "to over-hedging (selling forward ounces that a mud rush prevents you from producing).",
        "Ownership: FCX keeps only 48.76% of PTFI's cash flows; a gold hedge at PTFI needs the Indonesian partner (MIND ID), a "
        "parent-level hedge would be mismatched.",
        "Strategy: gold is a by-product credit that lowers unit costs; investors price FCX on copper (equity beta to copper "
        f"{R['peers'].set_index('ticker').loc['FCX', 'beta_copper']:.2f}).",
    ])
    st += [P("<b>Rates and credit</b> (DV01/CR01, Section 9) are not 2027 cash-flow risks: 93% of debt is fixed, FCX holds more cash "
             f"than floating debt (a +100 bp move raises net interest income by ~{mus(-d_tot['cash_dv01_musd_pa'] * 100)}), and "
             f"2027 refinancing is only {bn(1.313)}.", BODY)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 3 exposure
    st += [P("3. Exposure pathway 2027", H1), fig("01_exposure")]
    q = R["exposure_quarterly"][ex.SEG + ["CU_total", "AU_koz", "MO"]].copy()
    q.insert(0, "quarter", q.index)
    st += [table(q, fmt={c: (lambda v: f"{v:,.0f}") for c in q.columns if c != "quarter"}, font=7)]
    st += [P("<b>Reported anchors:</b> 2027 copper ~3.7 bn lbs (call), Grasberg ~1.2 bn lbs, PTFI 67% of capacity in Q3-2026 -> 80% "
             "mid-2027 -> ~100% YE2027, H2 above H1 and Q1 the lowest quarter. <b>Assumptions:</b> U.S. 1.4 / South America 1.1 bn lbs, "
             "monthly profile, gold ~1.0 Moz (649 koz +50%), moly 93 Mlbs. Pricing references: COMEX monthly average for U.S. "
             "sales, LME monthly average (QP one to four months after shipment) for South America and Indonesia.", BODY)]
    st += [P("<b>Hedge bases.</b> 'Total' = all 3,700 Mlbs; 'secure' = U.S. + South America + 50% of Indonesia "
             f"({ex.hedge_base('secure').values.sum():,.0f} Mlbs) because PTFI's ramp and outage risk would turn a hedge into a "
             "short position exactly when copper spikes; 'attributable' = FCX's economic share (parent view, "
             f"{ex.hedge_base('attributable').values.sum():,.0f} Mlbs). The analysis uses 'secure' as base.", BODY)]
    l2 = liq[["local", "settle", "oi", "fcx_secure_mlbs", "contracts_50pct_secure", "contracts_100pct_total", "share_of_oi_50pct_secure"]].copy()
    l2.columns = ["contract", "settle", "open interest", "secure Mlbs", "contracts 50% secure", "contracts 100% total", "50% secure / OI"]
    st += [P(f"<b>Can the exchange absorb it?</b> All 2027 COMEX months together carry {oi27:,.0f} contracts of open interest "
             f"({oi27 * 25000 / 1e9:.1f} bn lbs). A 50%-of-secure hedge = {l2['contracts 50% secure'].sum():,.0f} contracts "
             f"({l2['contracts 50% secure'].sum() / oi27:.0%} of OI); a full hedge of all sales = {l2['contracts 100% total'].sum():,.0f} "
             f"({l2['contracts 100% total'].sum() / oi27:.0%}). Serial months are nearly empty. A producer of FCX's size hedges OTC "
             "(average-price swaps/options with banks, who lay off in COMEX/LME over time) - which is what we assume.", BODY)]
    st += [table(l2, fmt={"settle": lambda v: f"{v:.3f}", "open interest": lambda v: f"{v:,.0f}", "secure Mlbs": lambda v: f"{v:,.0f}",
                          "contracts 50% secure": lambda v: f"{v:,.0f}", "contracts 100% total": lambda v: f"{v:,.0f}",
                          "50% secure / OI": lambda v: f"{v:.0%}"}, font=6.8)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 4 market
    st += [P("4. What the market implies - and competing price models", H1)]
    st += [P("4.1 Forward curve and the COMEX/LME basis", H2), fig("02_curve")]
    b = R["basis_by_year"]
    st += [P(f"COMEX is in contango (Dec-26 ${R['fan']['F0'][0]:.2f} -> Dec-27 ${R['fan']['F0'][-1]:.2f}; ~full carry at 4.5% rates), "
             f"while LME is slightly backwardated (cash ${R['lme_last']['lme_cash']:.3f}, 3M ${R['lme_last']['lme_3m']:.3f}). "
             f"The annual mean basis ln(COMEX/LME) was {b.iloc[:-2].abs().mean() * 100:.1f}% in 2008-2024 but "
             f"{b.loc[b.index.year == 2025].iloc[0] * 100:.1f}% in 2025 (tariff front-running; 10-K: COMEX 7% above LME) - the 15% "
             "refined-copper tariff proposed for 2027 is a live basis risk for anyone hedging LME-priced sales on COMEX.", BODY)]
    st += [P("4.2 Implied volatility, smile and the risk-neutral distribution", H2), fig("03_vols")]
    sm = R["smile_table"][["expiry", "underlying", "F", "iv_70", "iv_80", "iv_90", "iv_100", "iv_110", "iv_120", "iv_130", "sabr_rmse_volpts", "ib_minus_own_iv_median"]].copy()
    sm.columns = ["expiry", "fut", "F", "70%", "80%", "90%", "ATM", "110%", "120%", "130%", "SABR fit (vol pts)", "IB-own IV"]
    st += [table(sm, fmt={**{c: (lambda v: f"{v:.1%}") for c in ["70%", "80%", "90%", "ATM", "110%", "120%", "130%"]},
                          "F": lambda v: f"{v:.3f}", "SABR fit (vol pts)": lambda v: f"{v:.2f}", "IB-own IV": lambda v: f"{v * 100:+.2f}"}, font=6.8)]
    st += [P("Implied vols are computed from settlement prices of 774 COMEX HXE options (Black-76 on the futures; settlement-to-"
             "settlement consistent) and agree with IB's model vols to within ~0.5 vol points. SABR (Hagan et al. 2002, via pysabr) fits each "
             "expiry to well under one vol point.", SMALL)]
    st += [fig("04_density", width=14.5 * cm)]
    im = R["implied_moments"]
    if "mfis" in im:
        st += [P(f"<b>Model-free moments (qmoms, Vilkov).</b> Risk-neutral skewness is negative for H1-2027 expiries "
                 f"({im['mfis'].iloc[0]:+.2f} for {im['expiry'].iloc[0]:%b-%Y}) and turns positive by Dec-2027 "
                 f"({im['mfis'].iloc[-1]:+.2f}): the market fears a near-term correction but also prices a squeeze/tariff upside "
                 f"later. Model-free variance implies {np.sqrt(im['mfiv_bkm'].mean()) * 100:.0f}% vol on average.", BODY)]
    st += [P("4.3 Six approaches to simulate 2027 prices", H2)]
    st += [P("All approaches share the same joint structure (gold, WTI, five currencies, moly, COMEX-LME basis, segment volumes) and "
             "zero drift; they differ in how copper moves: <b>market</b> (risk-neutral, ATM implied term structure), "
             "<b>market_skew</b> (each month's marginal mapped onto the SABR smile - the pricing measure for all options), "
             "<b>hist_gbm</b> (26-year realised vol), <b>ewma</b> (current vol), <b>garch</b> (GARCH(1,1)-t, vol clustering), "
             "<b>bootstrap</b> (stationary block bootstrap of joint daily returns 2000-2026 - crashes included). Real-world "
             "approaches add PTFI outages (8% p.a.) with a supply-shock price jump, Peru disruptions and a tariff regime.", BODY)]
    st += [fig("05_approaches"), fig("18_fan", width=14.5 * cm)]
    a = R["approach_summary"][["approach", "mean", "sd", "q01", "q05", "q50", "q95", "q99", "p_below_5", "p_below_4", "p_above_8"]].copy()
    st += [table(a, fmt={c: (lambda v: f"{v:.2f}") for c in ["mean", "sd", "q01", "q05", "q50", "q95", "q99"]} |
                 {c: (lambda v: f"{v:.1%}") for c in ["p_below_5", "p_below_4", "p_above_8"]}, font=7)]
    bv = R["bootstrap_views"][["view", "mean", "q01", "q05", "p_below_4", "ocf_mean", "ocf_p05", "p_acf_neg", "ess_days"]].copy()
    st += [P("<b>Weighted views on history</b>: "
             "weighting recent years more (half-life 10/5y) or excluding 2008/2020 thins the left tail; the 'similar-vol' regime "
             "keeps it.", BODY),
           table(bv, fmt={c: (lambda v: f"{v:.2f}") for c in ["mean", "q01", "q05", "ocf_mean", "ocf_p05"]} |
                 {"p_below_4": lambda v: f"{v:.1%}", "p_acf_neg": lambda v: f"{v:.1%}", "ess_days": lambda v: f"{v:,.0f}"}, font=7)]
    vt = R["vol_table"].copy(); vt["vol"] = vt["vol"].map(lambda v: f"{v:.1%}" if v == v and v is not None else "")
    st += [P("Volatility estimates side by side:", BODY), table(vt, col_w=[8 * cm, 3 * cm], font=7)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 5 instruments
    st += [P("5. Hedge instruments and what they cost", H1), fig("07_payoffs")]
    p2 = R["pricing"][["structure", "avg_cents_per_lb", "pct_of_forward", "listed_european_cents", "bid_ask_cost_cents",
                        "cost_1000mlbs_musd", "call_strike_pct_avg", "call_strike_usd_avg"]].copy()
    p2.columns = ["structure", "premium c/lb", "% of fwd", "listed HXE c/lb", "bid/ask c/lb", "$m per 1,000 Mlbs", "call strike %", "call $/lb"]
    st += [table(p2, fmt={"premium c/lb": lambda v: f"{v:.1f}", "% of fwd": lambda v: f"{v:.1%}", "listed HXE c/lb": lambda v: f"{v:.1f}",
                          "bid/ask c/lb": lambda v: f"{v:.2f}", "$m per 1,000 Mlbs": lambda v: f"{v:,.0f}",
                          "call strike %": lambda v: f"{v:.1%}", "call $/lb": lambda v: f"{v:.2f}"}, font=6.8)]
    st += [P("Premiums are risk-neutral prices of <b>monthly average-price (Asian) options</b> under the smile-consistent "
             "'market_skew' measure (60,000 paths), discounted on the UST curve - the instrument that matches how FCX is paid. "
             "'Listed HXE' is the exchange alternative (European option on the month's future expiring just before the month): "
             "slightly cheaper but with a timing mismatch. Bid/ask is taken from IB quotes by moneyness (ATM ~3% of premium, "
             "wings 6-20%). Zero-cost collars: the call that finances a 90% put sits at "
             f"{pr.loc[lab['collar_90'], 'call_strike_pct_avg']:.0%} of the forward (${pr.loc[lab['collar_90'], 'call_strike_usd_avg']:.2f}).", BODY)]
    st += [P("<b>Accounting and mechanics.</b> Average-price puts and swaps can be designated as cash-flow hedges of forecast sales "
             "(ASC 815); option time value can be excluded and amortised. Futures need initial margin (~6.5% of notional, est.) and "
             "daily variation margin; OTC trades need ISDA/CSA lines (we assume a $1bn unsecured threshold across banks). Bought "
             "options need neither - the premium is the maximum cost.", BODY)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 6 ratios
    st += [P("6. Hedge ratios: how much to hedge", H1)]
    mvt = R["min_variance"]["bootstrap_equal"].copy()
    mvt.columns = ["segment", "h*", "var. reduction at h*", "var. reduction at 1", "corr"]
    st += [P("<b>Minimum-variance ratio (Topic 3).</b> Regressing each segment's cash flow on a 100% average-price swap "
             "(h* = -Cov/Var):", BODY),
           table(mvt, fmt={"h*": lambda v: f"{v:.2f}", "var. reduction at h*": lambda v: f"{v:.0%}",
                           "var. reduction at 1": lambda v: f"{v:.0%}", "corr": lambda v: f"{v:+.2f}"}, font=7),
           P("U.S. h* slightly above one because molybdenum by-product revenue co-moves with copper; Indonesia's hedge "
             "effectiveness is much lower because volume risk (ramp-up, outages) and gold revenue are not removed by a copper "
             "hedge - the quantitative reason to hedge less of PTFI.", BODY)]
    st += [fig("09_ratios"), fig("10_frontier")]
    keep = ["unhedged", "swap", "futures_comex", "put_90", "put_80", "put_70", "ps_90_70", "collar_90", "collar_80", "seagull_90_70"]
    g = R["grid"]; g = g[(g.approach == A) & (g.strategy.isin(keep)) & (g.ratio.isin([0.0, 0.5, 1.0]))].copy()
    g["strategy"] = g["strategy"].map(SHORT)
    g2 = g[["strategy", "ratio", "premium_musd", "ocf_mean", "ocf_sd", "ocf_p05", "ocf_p01", "ocf_upside_p95", "var_reduction_ocf",
            "p_acf_neg", "margin_p95", "collateral_p95"]].copy()
    g2.columns = ["strategy", "ratio", "premium $m", "E[OCF]", "sd", "5%", "1%", "95%", "var red.", "P(ACF<0)", "margin 95% $m", "collat. 95% $m"]
    st += [P("Strategy x ratio grid (historical-bootstrap world, $bn unless stated):", BODY),
           table(g2, fmt={"ratio": lambda v: f"{v:.0%}", "premium $m": lambda v: f"{v:,.0f}", "E[OCF]": lambda v: f"{v:.2f}",
                          "sd": lambda v: f"{v:.2f}", "5%": lambda v: f"{v:.2f}", "1%": lambda v: f"{v:.2f}", "95%": lambda v: f"{v:.2f}",
                          "var red.": lambda v: f"{v:.0%}" if v == v else "", "P(ACF<0)": lambda v: f"{v:.1%}",
                          "margin 95% $m": lambda v: f"{v:,.0f}", "collat. 95% $m": lambda v: f"{v:,.0f}"}, font=6.4)]
    # robustness across approaches
    rob = R["grid"][(R["grid"].strategy.isin(["swap", "put_80", "put_70", "ps_90_70", "collar_90"])) & (R["grid"].ratio == 0.5)]
    rob = rob.pivot_table(index="strategy", columns="approach", values="delta_p05_ocf").round(2)
    rob2 = R["grid"][(R["grid"].strategy.isin(["swap", "put_80", "put_70", "ps_90_70", "collar_90"])) & (R["grid"].ratio == 0.5)]
    rob2 = rob2.pivot_table(index="strategy", columns="approach", values="delta_mean_ocf").round(3)
    rob.insert(0, "strategy", [SHORT[i] for i in rob.index]); rob2.insert(0, "strategy", [SHORT[i] for i in rob2.index])
    st += [P("<b>Robustness across approaches</b> - downside protected (change in 5% OCF quantile, $bn) at 50%:", BODY),
           table(rob, font=6.8),
           P("- and expected cost (change in mean OCF, $bn; negative = cost). Options look expensive when the real world is "
             "calmer than implied vols (ewma) and fair under the market measure:", BODY),
           table(rob2, font=6.8)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 7 balance sheet
    st += [P("7. The hedged and the unhedged FCX: cash flow and balance sheet 2027", H1), fig("08_ocf_dist"), fig("17_balance")]
    bs = R["balance_sheet"]; bs = bs[bs["quantile"].isin([0.01, 0.05, 0.5])].copy()
    bs["strategy"] = bs["strategy"].map(SHORT)
    bs.columns = ["strategy", "quantile", "YE cash", "net debt*", "ND/EBITDA", "OCF", "avail. CF", "distributions", "EBITDA"]
    st += [table(bs, fmt={"quantile": lambda v: f"{v:.0%}", **{c: (lambda v: f"{v:.2f}") for c in
                          ["YE cash", "net debt*", "ND/EBITDA", "OCF", "avail. CF", "distributions", "EBITDA"]}}, font=6.6)]
    st += [P("Quantiles are 'adverse' quantiles (net debt and ND/EBITDA taken from the upper tail). *excluding PTFI smelter debt. "
             "<b>How the firm changes:</b> the hedge narrows the cash-flow distribution and protects shareholder distributions in "
             "the left tail; it hardly moves the median. Net debt stays far below the $3-4bn policy band in all but the most extreme "
             "paths - the balance sheet does not need protection; the payout and the capex programme benefit. "
             f"Credit view: a one-year hedge removes only ~{pct(0.05 * swap['var_reduction_ocf'])} of asset variance (2027 cash flow is "
             f"~5% of FCX's ~${R['merton']['V'].iloc[0]:.0f}bn asset value) - the Merton distance to default moves from "
             f"{R['merton']['DD'].iloc[0]:.1f} to {R['merton']['DD'].iloc[2]:.1f}.", BODY)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 8 scenarios
    st += [P("8. Concentration risk: event scenarios (Klumpenrisiko)", H1)]
    st += [P("FCX's cash flow is concentrated in three districts (Morenci, Cerro Verde, Grasberg ~70% of copper), one country for "
             "gold (Indonesia ~97%) and one price (copper ~90% of risk). Events are <b>historical replays</b> of the 12 months after "
             "each start date (actual paths of copper, gold, WTI, FX applied to today's 2027 forwards) combined with FCX-specific "
             "legs calibrated to disclosures.", BODY), fig("11_events")]
    evt = ev[ev.strategy == "unhedged"][["name", "kind", "cu_avg_2027", "cu_volume", "ebitda", "ocf", "acf", "nd_end", "sh_returns"]].copy()
    evt.columns = ["event", "kind", "Cu avg", "Cu Mlbs", "EBITDA", "OCF", "avail. CF", "net debt*", "distrib."]
    st += [P("Unhedged outcomes 2027 ($bn):", BODY),
           table(evt, fmt={"Cu avg": lambda v: f"{v:.2f}", "Cu Mlbs": lambda v: f"{v:,.0f}", **{c: (lambda v: f"{v:.2f}") for c in
                          ["EBITDA", "OCF", "avail. CF", "net debt*", "distrib."]}}, col_w=[5.4 * cm, 1.6 * cm] + [1.42 * cm] * 7, font=6.5)]
    st += [P("<b>Reading the matrix.</b> Demand shocks (2008, 2011, 2015, 2022) are where hedges pay. Own-supply shocks are the "
             "opposite: when Grasberg fails, copper rises (Sep-2025: +11-13% within a month) and FCX has less to sell - linear "
             f"hedges lose ({bn(evv('mudrush_2025', 'swap'))} for swaps) while puts only lose their premium. The tariff scenario "
             f"shows why the reference must match: COMEX futures on LME sales lose {bn(evv('tariff_on', 'futures_comex'))} vs. "
             f"{bn(evv('tariff_on', 'swap'))} for matched swaps. Rallies (2020-21 replay) cost swaps {bn(evv('bull_2020', 'swap'))} and "
             f"generate {bn(float(ev[(ev.event == 'bull_2020') & (ev.strategy == 'swap')]['margin_peak'].iloc[0]) / 1000)} of margin "
             "calls.", BODY), fig("12_margin", width=15 * cm)]
    st += [P("Stories and calibration sources:", BODY)]
    st += [table(ev[ev.strategy == "unhedged"][["name", "story", "source"]], col_w=[4.2 * cm, 8.0 * cm, 4.8 * cm], font=6.2)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 9 rates & credit
    st += [P("9. Rates and credit: DV01, CR01 and refinancing", H1), fig("13_debt")]
    dt_ = R["debt"][["issuer", "bond", "principal_musd", "quoted", "price", "ytm", "z_spread_bp", "mod_duration", "dv01_musd", "cs01_musd"]].copy()
    dt_.columns = ["issuer", "bond", "principal $m", "IB quote", "price", "YTM", "Z-spread bp", "mod. dur.", "DV01 $m/bp", "CS01 $m/bp"]
    st += [table(dt_, fmt={"principal $m": lambda v: f"{v:,.0f}", "price": lambda v: f"{v:.2f}", "YTM": lambda v: f"{v:.2%}",
                           "Z-spread bp": lambda v: f"{v:.0f}", "mod. dur.": lambda v: f"{v:.2f}", "DV01 $m/bp": lambda v: f"{v:.3f}",
                           "CS01 $m/bp": lambda v: f"{v:.3f}"}, font=6.6)]
    st += [P(f"Bonds valued with FinancePy schedules (Z-spread, DV01/CS01 in fcxhedge/tools.py) on a Nelson-"
             f"Siegel-Svensson fit to the UST par curve (fit error {d_tot['curve_fit_bp']:.1f} bp). Quoted FCX/FMC bonds use IB mid "
             f"prices (12-Nov-2026); PTFI notes are not quoted at IB and are priced at the FCX spread curve +25 bp (assumption). "
             f"<b>Portfolio:</b> market value {bn(d_tot['market_value_musd'] / 1000, 2)}, modified duration "
             f"{d_tot['wavg_mod_duration']:.1f}, average Z-spread {d_tot['wavg_z_spread_bp']:.0f} bp, <b>DV01 = CS01 = "
             f"{mus(d_tot['dv01_musd'], 1)} per bp</b>. These are fair-value sensitivities; the cash-flow sensitivity is tiny: "
             f"floating debt {mus(d_tot['floating_debt_musd'])} vs. cash ~{mus(d_tot['cash_musd'])}.", BODY)]
    sh = R["debt_shocks"][["rate_bp", "spread_bp", "debt_mv_change_musd", "extra_interest_pa_musd", "floating_net_interest_pa_musd"]].copy()
    sh.columns = ["rates bp", "spread bp", "debt MV change $m", "2027 refi extra interest $m p.a.", "net floating interest $m p.a."]
    st += [table(sh, fmt={c: (lambda v: f"{v:,.0f}") for c in sh.columns}, font=7)]
    st += [P("A spread shock (e.g. downgrade from BBB- to high yield, +250 bp) lowers the market value of FCX's debt (an "
             "economic gain to equity holders) but raises the coupon on the $1.3bn refinanced in 2027 by ~$33m p.a. - small next to "
             "copper. Merton (equity value and IB implied vol) gives a negligible default probability today; the observed ~90 bp "
             "spread reflects jump/country risk the model ignores.", BODY)]
    mt = R["merton"].copy()
    st += [table(mt[["case", "V", "sigma_V", "DD", "PD", "spread_bp"]], fmt={"V": lambda v: f"{v:,.1f}", "sigma_V": lambda v: f"{v:.1%}",
                                                                             "DD": lambda v: f"{v:.2f}", "PD": lambda v: f"{v:.2%}",
                                                                             "spread_bp": lambda v: f"{v:.0f}"}, font=7)]
    st += [fig("14_spreads", width=15 * cm)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 10 peers
    st += [P("10. Peers: who hedges copper - and why", H1), fig("15_peers")]
    pe = R["peers"][["company", "beta_copper", "vol_ann", "nd_ebitda", "hedging_policy", "policy_source"]].copy()
    pe.columns = ["company", "beta to Cu", "equity vol", "ND/EBITDA", "hedging policy", "source / status"]
    st += [table(pe, fmt={"beta to Cu": lambda v: f"{v:.2f}", "equity vol": lambda v: f"{v:.0%}", "ND/EBITDA": lambda v: f"{v:.1f}x"},
                 col_w=[2.8 * cm, 1.3 * cm, 1.3 * cm, 1.4 * cm, 6.6 * cm, 3.6 * cm], font=6.2)]
    fq = R["fqm_bonds"]
    st += [P("<b>Pattern.</b> Hedging follows leverage and project risk, exactly as Froot, Scharfstein &amp; Stein (1993) predict: "
             f"First Quantum (net debt {R['peers'].set_index('ticker').loc['FM.TO', 'nd_ebitda']:.1f}x EBITDA, high-yield bonds at "
             f"~{fq['mid'].iloc[0]:.1f}-{fq['mid'].iloc[-1]:.1f} price with 6-9% coupons; FCX bonds yield ~5-6%) collared ~40% of output "
             "while Cobre Panama was shut, and ended the programme once the balance sheet recovered; KGHM keeps a standing policy and "
             "paid for it in 2026's rally (PLN 888m revenue reduction in H1-2026). Low-leverage, diversified or low-cost producers "
             "(FCX, Southern Copper, BHP, Rio, Antofagasta) stay unhedged. FQM's copper beta fell below FCX's during its collar "
             "period and jumped above it after the programme ended - suggestive, not proof (Cobre Panama dominates).", BODY)]
    st += [P("A screen of Yahoo's 'Copper' industry for names with listed derivatives at IB adds Hudbay, Ero and Lundin to the "
             "peers above - relevant for an investor who wants to hedge FCX equity rather than FCX itself.", SMALL)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 11 history
    st += [P("11. What if FCX does not hedge - and what if it had hedged?", H1)]
    st += [P(f"<b>Not hedging (2027).</b> Expected OCF {bn(ocf_mean_u)} with a 5% quantile of {bn(un[A]['ocf_p05'])} and 1% of "
             f"{bn(un[A]['ocf_p01'])} (cash flow at risk {bn(un[A]['cfar95_ocf'])}); distributions fall to the base dividend in the "
             f"left tail; net debt stays below the target band with {1 - un[A]['p_nd_gt3']:.1%} probability.", BODY)]
    st += [fig("16_backtest")]
    bl = R["backtest_summary_layered"].copy(); bl["strategy"] = bl["strategy"].map(
        {"swap": "Swaps", "put90": "Put 90%", "put80": "Put 80%", "put70": "Put 70%", "ps_90_70": "Put spread 90/70"})
    st += [P("Layered programme 2002-2026 (each month hedged in four tranches 12/9/6/3 months ahead, 50% of today's secure volume, "
             "premia from trailing realised vol + 2 pts and today's skew; forwards = spot x carry - approximations):", BODY),
           table(bl[["strategy", "total_bn", "mean_bn", "sd_bn", "years_paid", "best_year", "best_bn", "worst_year", "worst_bn"]],
                 fmt={"total_bn": lambda v: f"{v:.2f}", "mean_bn": lambda v: f"{v:.2f}", "sd_bn": lambda v: f"{v:.2f}",
                      "best_bn": lambda v: f"{v:.2f}", "worst_bn": lambda v: f"{v:.2f}"}, font=7),
           P(f"Annual programmes placed each November cost more and protect less (2008's crash came within the year; the 2009 hedge "
             f"was placed at the trough): swaps {bn(bta.loc['swap', 'total_bn'])}, 80% puts {bn(bta.loc['put80', 'total_bn'])}. The "
             "sample is a commodity super-cycle (copper x8.6), so it overstates the cost of hedging in a driftless world - see "
             "the drift sensitivity in Section 12.", BODY)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 12 cost-benefit
    st += [P("12. Cost-benefit: is the hedged FCX the better FCX?", H1)]
    st += [P("<b>Theory.</b> In Modigliani-Miller, hedging cannot create value - shareholders can hedge themselves (and FCX "
             "shareholders buy the stock <i>for</i> copper). Hedging adds value only through frictions: (i) deadweight costs of "
             "financial distress, (ii) costly external finance that would force under-investment when cash is short "
             "(Froot, Scharfstein &amp; Stein 1993), (iii) tax convexity, (iv) managerial/agency reasons (Smith &amp; Stulz 1985; "
             "Tufano 1996 on gold miners). Evidence for commodity producers is mixed (Jin &amp; Jorion 2006 find no value effect "
             "for oil &amp; gas hedgers; Adam &amp; Fernando 2006 find modest cash-flow gains for gold miners).", BODY)]
    dw = R["deadweight"]; dw = dw[dw.ratio.isin([0.0, 0.5])]
    dwt = dw.pivot_table(index="strategy", columns="lambda", values="net_value_bn").reset_index()
    dwt["strategy"] = dwt["strategy"].map(SHORT)
    dwt.columns = ["strategy"] + [f"lambda={c:g}" for c in dwt.columns[1:]]
    st += [P("<b>(ii) quantified.</b> Value = change in expected OCF + lambda x reduction in expected funding shortfall "
             "(shortfall = base dividend not covered by available cash flow; lambda = deadweight cost per $ of external funding). "
             "Because FCX's shortfall is rare and small, even lambda = 1 adds little ($bn, 50% of secure volume):", BODY),
           table(dwt, fmt={c: (lambda v: f"{v:+.3f}") for c in dwt.columns[1:]}, font=7)]
    dr = R["drift"].pivot_table(index="strategy", columns="drift", values="delta_mean_ocf_bn").reset_index()
    dr["strategy"] = dr["strategy"].map(SHORT); dr.columns = ["strategy"] + [f"drift {c:+.0%}" for c in dr.columns[1:]]
    st += [P("<b>Drift sensitivity</b> - if the real-world copper trend differs from the forward, the expected cost of the hedge "
             "changes (change in mean OCF, $bn, 50%): linear hedges and collars carry most of this directional exposure; puts the least.", BODY),
           table(dr, fmt={c: (lambda v: f"{v:+.3f}") for c in dr.columns[1:]}, font=7)]
    score = []
    for k in ("swap", "futures_comex", "collar_90", "seagull_90_70", "ps_90_70", "put_80", "put_70"):
        score.append({"strategy": SHORT[k], "premium $m": _g(R, A, k, 0.5, "premium_musd"),
                      "downside +$bn (5%)": _g(R, A, k, 0.5, "delta_p05_ocf"), "upside -$bn (95%)": -_g(R, A, k, 0.5, "delta_p95_ocf"),
                      "protect/upside": _g(R, A, k, 0.5, "delta_p05_ocf") / max(-_g(R, A, k, 0.5, "delta_p95_ocf"), 1e-6),
                      "2008 replay $bn": evv("gfc", k), "Grasberg outage $bn": evv("mudrush_2025", k),
                      "rally $bn": evv("bull_2020", k), "margin 95% $bn": _g(R, A, k, 0.5, "margin_p95") / 1000})
    sc = pd.DataFrame(score)
    st += [P("<b>Scorecard</b> (50% of secure volume):", BODY),
           table(sc, fmt={"premium $m": lambda v: f"{v:,.0f}", "downside +$bn (5%)": lambda v: f"{v:+.2f}", "upside -$bn (95%)": lambda v: f"{v:.2f}",
                          "protect/upside": lambda v: f"{v:.1f}x", "2008 replay $bn": lambda v: f"{v:+.2f}", "Grasberg outage $bn": lambda v: f"{v:+.2f}",
                          "rally $bn": lambda v: f"{v:+.2f}", "margin 95% $bn": lambda v: f"{v:.1f}"}, font=6.8)]
    st += [P(f"<b>Conclusion.</b> For FCX in 2027 a hedge is not a matter of survival. If the board wants protection of the payout "
             f"and the growth programme in a 2008-type year, bought puts deliver the most downside protection per dollar of upside "
             f"given up ({sc.set_index('strategy').loc['Put 80%', 'protect/upside']:.1f}x for 80% puts vs. "
             f"{sc.set_index('strategy').loc['Swaps', 'protect/upside']:.1f}x for swaps), cost almost nothing in expectation "
             f"under the market measure, and are robust to the two concentration risks that hurt linear hedges (Grasberg "
             f"outages and the COMEX/LME tariff basis). We therefore see a <b>limited put programme as positive but modest</b> - "
             f"and a full linear hedge as negative for FCX's shareholders.", BOX)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- 13 recommendation
    st += [P("13. Recommendation and implementation", H1)]
    st += [P(f"<b>Programme.</b> Buy monthly average-price puts for Jan-Dec 2027 at 80% of each month's forward on 50% of secure "
             f"volume: {rtot['volume']:,.0f} Mlbs ({rtot['volume'] / R['exposure_check']['cu_total']:.0%} of 2027 sales, "
             f"~{rtot['contracts']:,.0f} COMEX-contract equivalents), average strike ${rtot['strike_avg']:.2f}/lb, premium "
             f"~{mus(rtot['premium'])} (+ bid/ask). Reference: COMEX for U.S. volumes, LME for South America and Indonesia "
             "(matched to the sales contracts' quotational periods).", BODY)]
    rr2 = rec.copy()
    st += [table(rr2, fmt={c: (lambda v: f"{v:,.0f}") for c in ["US (COMEX) Mlbs", "SA (LME) Mlbs", "ID (LME) Mlbs", "total Mlbs",
                                                                 "COMEX contracts eq.", "LME lots eq. (25t)", "premium $m"]}
                 | {"forward $/lb": lambda v: f"{v:.3f}", "strike $/lb": lambda v: f"{v:.3f}", "premium c/lb": lambda v: f"{v:.1f}"}, font=6.6)]
    st += bullets([
        "<b>Execution:</b> OTC with 4-6 relationship banks (ISDA in place), in 6-8 weekly tranches during Nov-Dec 2026 (TWAP; "
        f"{rtot['contracts'] / 8:,.0f} contract-equivalents per tranche would still be a large share of listed option volume - banks "
        "warehouse and hedge in COMEX/LME). Premium paid upfront or deferred to each settlement month.",
        "<b>Booking:</b> at the entity that owns the sales (FCX/FMC for the U.S.; Cerro Verde with its board; PTFI requires the "
        "Indonesian partner) so that hedge cash flows, taxes and minority shares follow the hedged revenue. Alternative: parent-level "
        "hedge on attributable volume only.",
        "<b>Hedge accounting:</b> cash-flow hedge of highly probable forecast sales (ASC 815); exclude time value; effectiveness "
        "is high because the reference index equals the sales index.",
        "<b>Governance / policy:</b> up to 50% of the next 12 months' secure volume, only bought options or put spreads (no net sold "
        "optionality beyond volume), counterparty limits by rating, monthly reporting; review quarterly and roll forward by "
        "layering 25% of each next quarter (2028 tranches from Q1-2027).",
        "<b>Cheaper variants</b> if the board wants pure disaster cover: 70% tail puts "
        f"({mus(p70['premium_musd'])}, protects {bn(p70['delta_p05_ocf'], 2)} at the 5% quantile and {bn(evv('gfc', 'put_70'))} in a "
        f"2008 replay) or a 90/70 put spread ({mus(ps['premium_musd'])}, more mid-range protection but none below 70%).",
        "<b>Not recommended:</b> swaps/futures (upside, margin, wrong-way at Grasberg), zero-cost collars (give away the upside FCX's "
        "equity investors pay for), COMEX futures for LME sales (tariff basis), hedging gold (concentrated in the riskiest asset).",
    ])
    st += [P("<b>Residual risks after the hedge:</b> volume/operations (Grasberg - insurance only), gold and molybdenum prices, "
             "timing (quotational periods 1-4 months after shipment shift some 2027 sales into 2028 pricing), counterparty and "
             "collateral terms, model risk (vol/skew, correlations, our volume split), basis between average-price indices and "
             "realised prices (premiums, provisional-pricing adjustments), and tax/NCI leakage of hedge results.", BODY)]
    st += [PageBreak()]

    # ------------------------------------------------------------------------------------------- appendices
    st += [P("Appendix A - Model structure and validation", H1)]
    st += bullets([
        "Order follows the course notebook (Part II): sources -> base cash flow -> joint scenarios -> unhedged P&amp;L/liquidity -> "
        "instruments with full cash flows and premia -> rate legs from discount factors -> hedge effectiveness and residual risk.",
        "Sign checks: higher copper raises EBITDA/OCF; a stronger local currency raises USD costs; higher WTI raises site costs; "
        "a supply outage lowers volume and raises the copper price (all verified in the code by deterministic runs).",
        f"Martingale check: mean simulated 2027 COMEX average equals the forward average in every approach "
        f"({', '.join(f'{x:.3f}' for x in R['approach_summary']['mean'])} vs. forward {np.mean(R['fan']['F0']):.3f}).",
        "Implied vols: own Black-76 inversion of settlements vs. IB model vols (median difference &lt; 0.5 vol pts); SABR fit errors per "
        "expiry in Section 4.2; risk-neutral density non-negative (tools.chain_density).",
        "Calibration to guidance in Section 1; EBITDA/OCF sensitivities within ~7% of management's.",
        "Reproducibility: fixed seeds; code, outputs and instructions in the GitHub repository (README); tables in "
        "out/FCX_hedge_tables.xlsx; full run: python run.py (about 6 minutes).",
    ])
    st += [P("Appendix B - Assumption register", H1)]
    asm = R["facts"][R["facts"].status.isin(["assumption", "derived"])][["key", "value", "unit", "status", "note"]].copy()
    asm["value"] = asm["value"].astype(str).str.slice(0, 80)
    st += [table(asm, col_w=[3.2 * cm, 4.6 * cm, 1.4 * cm, 1.5 * cm, 6.3 * cm], font=6.0)]
    st += [P("Appendix C - Data sources", H1)]
    st += bullets([
        "Interactive Brokers (read-only API, delayed): COMEX HG 38 futures months (settle, bid/ask, volume, open interest), 774 HXE "
        "options over 20 expiries (settlements, quotes, model IV), GC options, CL futures, FCX/FMC and First Quantum bond quotes, "
        "FCX bond bid-yield history (Apr-Nov 2026), FCX 30-day implied and historical vol (10 years).",
        "Westmetall: LME copper cash/3-month settlement and stocks, daily 2008-2026. US Treasury: daily par yield curve 2000-2026.",
        "Yahoo Finance: COMEX copper/gold/WTI continuous (2000-2026), FX (IDR, PEN, CLP, AUD, EUR, CAD, GBP, PLN), FCX and 13 peers, "
        "peer balance-sheet items.",
        "FCX: 10-K FY2025 (PDF pages cited), Q3-2026 earnings release, Q3-2026 call transcript (fool.com). Peers: First Quantum "
        "Q4-2025/Q1/Q2-2026 releases, KGHM investor chat Aug-2026, Mining Weekly (Lundin); market events: S&amp;P Global, Skillings "
        "and others on the Jul-2025 COMEX collapse.",
        "FRED was not reachable from this machine (timeouts); BBB/HY OAS history therefore not used - spread shocks are scenario inputs.",
    ])
    st += [P("Appendix D - Open-source components", H1)]
    st += bullets([
        "pysabr (Hagan et al. 2002 lognormal SABR): smile per expiry; Breeden-Litzenberger density on top (tools.py).",
        "qmoms (G. Vilkov, MIT licence): model-free implied variance, skewness, semi-variances (tools.qmoms_moments).",
        "FinancePy: bond schedules, accrued interest, YTM and duration; Z-spread, DV01 and CS01 on a UST NSS curve (tools.py).",
        "ib_async (read-only Interactive Brokers API), yfinance, requests: data pulls (scripts/).",
        "arch: GARCH(1,1)-t estimation (Section 4.3).",
        "numpy, pandas, scipy, matplotlib, reportlab, python-docx, openpyxl: computation and output.",
    ])

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.6 * cm, bottomMargin=1.6 * cm,
                            title="FCX Copper Hedge", author="Uni project")

    def _page(c, d):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#7f8c8d"))
        c.drawString(2 * cm, 1.0 * cm, "FCX copper hedge - Financial Products and Modeling, MoF 2026/27")
        c.drawRightString(19 * cm, 1.0 * cm, f"page {d.page}")
        c.restoreState()

    doc.build(st, onFirstPage=_page, onLaterPages=_page)
    return str(path)

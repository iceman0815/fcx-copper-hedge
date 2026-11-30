"""One workbook with everything: all report figures as native Excel charts, the sensitivity chart options (data +
charts), the market capacity of the hedge (own calculation, 28 Nov 2026), other large hedgers (desk research with
sources) and every result table of the model run.

Values come from out/results.pkl. Only the market-capacity sheet regenerates the risk-neutral pricing set (same
approach, path count and seed as analysis.run; the premium is reproduced exactly). Run from the repository root:
    python -m fcxhedge.workbook_all            -> out/FCX_All_in_one.xlsx
"""
from __future__ import annotations

import pickle

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference, ScatterChart
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font

from . import OUT
from . import excel_charts as xc
from . import sens_gallery as sg

XLSX = OUT / "FCX_All_in_one.xlsx"
LME_LOT_LBS = 25 * 2204.62262          # LME copper lot = 25 tonnes
LME_OI_LOTS = 430_856                  # LME copper futures open interest, Dec 2025 (LME data highlights 2025)
F_BOLD = Font(name="Arial", size=9, bold=True)
F_TXT = Font(name="Arial", size=9)
F_LINK = Font(name="Arial", size=9, color="0563C1", underline="single")

FIGS = (xc.f01_exposure, xc.f02_curve, xc.f03_vols, xc.f04_density, xc.f05_approaches, xc.f06_risk, xc.f07_payoffs,
        xc.f08_ocf, xc.f09_ratios, xc.f10_frontier, xc.f11_events, xc.f12_margin, xc.f13_debt, xc.f14_spreads,
        xc.f15_peers, xc.f16_backtest, xc.f17_balance, xc.f18_fan, xc.f19_sensitivity)

TABLE_NOTES = {
    "calibration": "Firm model vs management guidance (EBITDA/OCF at $5 and $7 copper)",
    "exposure_monthly": "2027 sales plan by month and segment (Mlbs; gold koz)",
    "exposure_quarterly": "2027 sales plan by quarter",
    "futures_HG": "COMEX copper futures, all listed months (IB, settlement 11 Nov 2026)",
    "futures_GC": "COMEX gold futures (IB)",
    "smile_table": "SABR smile per expiry (implied vol by moneyness)",
    "option_spreads": "Bid/ask half-spread of COMEX copper options by moneyness (IB quotes)",
    "implied_moments": "Model-free implied moments (qmoms): variance, skewness, kurtosis per expiry",
    "liquidity": "Hedge size per month vs COMEX open interest",
    "pricing": "Premium per structure (c/lb, % of forward, $m per 1,000 Mlbs)",
    "pricing_puts_by_month": "Put premia per month and strike ($/lb)",
    "approach_summary": "2027 average copper price under the six price models",
    "bootstrap_views": "Bootstrap with four weightings of history",
    "vol_table": "Volatilities used (implied, realised, EWMA, GARCH)",
    "corr": "Weekly correlations of the risk factors (since 2016)",
    "risk_attribution": "OCF risk by factor (one factor at a time)",
    "risk_register": "Risk register: size, hedgeable?, instrument, decision",
    "grid": "All strategies x hedge ratios x price models (secure base)",
    "grid_total": "Strategies on the total base (bootstrap)",
    "grid_attrib": "Strategies on the attributable base (bootstrap)",
    "drift": "Hedge result if forwards are biased (drift -10% to +10% p.a.)",
    "balance_sheet": "Hedged vs unhedged balance sheet YE2027",
    "deadweight": "Froot-Scharfstein-Stein value (deadweight cost lambda 0-1)",
    "events": "13 event replays and stress tests, all strategies",
    "debt": "FCX bonds one by one: YTM, Z-spread, DV01, CS01",
    "debt_shocks": "Rate and spread shocks on the bonds",
    "spread_hist": "FCX credit spread history",
    "merton": "Merton model: distance to default",
    "peers": "Peers: copper beta, leverage, hedging policy",
    "fqm_beta": "First Quantum rolling copper beta",
    "fqm_bonds": "First Quantum bonds",
    "backtest_annual": "Back-test 2002-2026, annual hedge (each year)",
    "backtest_layered": "Back-test 2002-2026, layered 12/9/6/3 months",
    "backtest_summary_annual": "Back-test summary, annual",
    "backtest_summary_layered": "Back-test summary, layered",
    "facts": "Register of every input: value, status (reported/market/derived/assumption), source",
}

HEDGERS = [
    ("Mexico (Ministry of Finance, 'Hacienda hedge')", "every year since the 2000s",
     "Average-price (Asian) puts on Brent/Maya oil, OTC; quotes from a small group of banks (JPMorgan, Goldman Sachs, "
     "Morgan Stanley, Citi, BNP Paribas) and oil majors; up to ~50 separate transactions; 5-7 counterparties",
     "~200-300m barrels a year (not disclosed since 2017); own estimate: notional ~$12-21bn at $60-70/bbl",
     "Premium ~$1.0-1.3bn a year (2019: $1.23bn). Paid out $5.1bn (2009), $6.4bn (2015), ~$2.7bn (2016), "
     "~$2.5bn (2020, reported)",
     "Same structure as our hedge, at a similar notional - it works. Dealers' delta hedging moves oil options and "
     "prices while it is executed; Mexico made the hedge a state secret to limit front-running.",
     "Reuters/AOL 'Mexico goes ghost as its oil hedge bill spirals'; Bloomberg 24 Nov 2015; World Oil 10 Apr 2020; "
     "JFI 'Hacienda Hedge' (2023)"),
    ("Phelps Dodge (today FCX's Americas mines)", "2006-2007",
     "Zero-premium copper collars plus copper put options",
     "~28% of 2006 copper sales, ~20% of expected 2007 sales; FCX inherited collars on 486 Mlbs capped at $2.00/lb "
     "(settled Q1-2008 on the 2007 LME average; figure from a call transcript, check the 10-Q)",
     "Paid ~$801m to counterparties in Jan 2007 for the 2006 programme; 2006 mark-to-market -$766.8m after tax",
     "FCX's own history: collars in a rally give away the upside (our collar: -$1.41bn at the 95% quantile) - "
     "hence bought puts, not collars.",
     "Phelps Dodge 8-K Ex. 99.1 (SEC, 2007); Northern Miner 'Downside protection trims upside for Phelps Dodge'"),
    ("Ashanti Goldfields", "1999",
     "Gold forwards and sold options with margin agreements",
     "Hedge book ~10 Moz",
     "Gold +$70 in four days after the Washington Agreement (Sep 1999); margin calls ~$270m; standstill with 17 "
     "counterparties; banks received warrants for ~15% of the company",
     "Margin on linear or sold positions can break a company exactly when the price moves against the hedge - "
     "our puts need no margin.",
     "Northern Miner (1999): 'Banks force Ashanti's hand', 'Ashanti gets refinancing, clears calls'; GhanaWeb 1999"),
    ("Barrick Gold", "2009",
     "Fixed-price gold forward contracts (largest gold hedge book)",
     "Eliminated all fixed-price gold hedges",
     "Raised $3.9bn net equity (Sep 2009) and $1.25bn of debt to buy the hedges back",
     "Shareholders hold miners for the metal price; a large linear hedge book is unwound at high cost.",
     "Barrick press release 2009 'Barrick completes elimination of all gold hedges'; E&MJ"),
    ("AngloGold Ashanti", "2010",
     "Gold hedge book (forwards and options)",
     "Whole book closed on 7 Oct 2010",
     "Cost ~$2.6-2.8bn; raised ~$1.6bn equity plus a mandatory convertible",
     "Same lesson as Barrick.",
     "AngloGold Ashanti Form 6-K (SEC, 2010); Miningmx 'AngloGold draws line under hedge book'"),
    ("First Quantum Minerals", "2024-2025",
     "Unmargined zero-cost copper collars",
     "~40% of copper output while Cobre Panama was shut (net debt 3.3x EBITDA)",
     "Programme ended in 2026 after deleveraging",
     "Hedging follows leverage; FCX at 0.6x fits a limited option programme.",
     "FQM Q4-2025 to Q2-2026 releases (peer table of this case)"),
    ("KGHM Polska Miedz", "ongoing",
     "Standing hedging policy, option structures (copper, silver, USD/PLN)",
     "Policy share of output",
     "Hedging cut H1-2026 revenue by PLN 888m in the rally",
     "A standing programme costs money in rallies.",
     "KGHM investor chat Aug 2026 (peer table of this case)"),
    ("Metallgesellschaft (MGRM, not a producer)", "1993",
     "Sold ~160m barrels forward to customers, hedged with near-month futures (stack-and-roll)",
     "~55m barrels in NYMEX futures (per NYMEX)",
     "Oil fell from $20 to $15/bbl; margin calls; loss ~$1.3bn",
     "Size + rolling + margin calls forced an exit - the reason we do not hedge this size with futures or swaps.",
     "Hull, Options Futures and Other Derivatives, case 'Metallgesellschaft'; Oil & Gas Journal"),
]

SOURCES = [
    ("Mexico: Reuters via AOL", "https://www.aol.com/news/insight-mexico-goes-ghost-oil-113310788.html"),
    ("Mexico: Bloomberg 2015", "https://www.bloomberg.com/news/articles/2015-11-24/mexico-reaps-record-6-4-billion-in-oil-hedge-win-minister-says"),
    ("Mexico: World Oil 2020", "https://worldoil.com/news/2020/4/10/mexico-s-secret-weapon-in-the-oil-price-war"),
    ("Mexico: JFI 2023", "https://jainfamilyinstitute.org/wp-content/uploads/2023/09/JFI-Hacienda-Hedge-2023.09.06.pdf"),
    ("Phelps Dodge 8-K", "https://www.sec.gov/Archives/edgar/data/78066/000095015307000144/p73382exv99w1.htm"),
    ("Phelps Dodge: Northern Miner", "https://www.northernminer.com/news/downside-protection-trims-upside-for-phelps-dodge/1000203042/"),
    ("Ashanti: Northern Miner", "https://www.northernminer.com/news/banks-force-ashanti-s-hand/1000103462/"),
    ("Barrick 2009", "https://www.barrick.com/English/news/news-details/2009/Barrick-Completes-Elimination-of-All-Gold-Hedges/default.aspx"),
    ("AngloGold 6-K 2010", "https://www.sec.gov/Archives/edgar/data/0001067428/000120561310000151/aga_hedge.htm"),
    ("Metallgesellschaft (Hull case)", "https://highered.mheducation.com/sites/dl/free/0077151569/977786/c26j_Metallgesellschaft.pdf"),
    ("CFTC position limits", "https://www.cftc.gov/industryoversight/marketsurveillance/speculativelimits/index.htm"),
    ("LME position surveillance", "https://www.lme.com/about/regulation/market-surveillance/position-surveillance"),
    ("LME data highlights 2025", "https://mondovisione.com/news/lme-data-highlights-2025-202618"),
]


# ------------------------------------------------------------------------------------------------ market capacity
def capacity(R: dict) -> dict:
    """Dealer delta and vega of the recommended hedge (80% puts, 50% of secure volume) from the run's pricing set."""
    from . import hedges as hg
    from . import prices as pr
    from .exposure import PRICE_BASIS, SEG, hedge_base

    q = pr.generate("market_skew", n=int(R["meta"]["n_pricing"]), seed=7)
    pricer = hg.Pricer(q)
    F, df = q.F0, pricer.df
    V = {s: hedge_base("secure")[s].values * 0.5 for s in SEG}
    k = 0.80
    res = hg.build(q, hg.S_BY_KEY["put_80"], 0.5, pricer, "secure")

    def greeks(lam=1.0, vscale=1.0):
        d_tot, v_tot, per_m = 0.0, 0.0, np.zeros(12)
        for s in SEG:
            X = hg._ref_avg(q, PRICE_BASIS[s]) / F[None, :]
            if vscale != 1.0:                                   # wider distribution, same mean (martingale kept)
                lx = np.log(X); mu = lx.mean(0)
                X = np.exp(mu + (lx - mu) * vscale); X = X / X.mean(0)
            d = -(X * ((lam * X) < k)).mean(0) * df             # d value / d forward, per lb (strike fixed in $)
            val = np.maximum(k - lam * X, 0).mean(0) * F * df
            d_tot += float((d * V[s]).sum()); v_tot += float((val * V[s]).sum()); per_m += d * V[s]
        return d_tot, v_tot, per_m

    d0, v0, pm0 = greeks()
    moves = []
    for mv in (0.0, -0.10, -0.20, -0.25, -0.30, -0.40):
        d, v, _ = greeks(1 + mv)
        moves.append((mv, d, d * 1e6 / xc.hg.CONTRACT_LBS, v))
    atm = 0.265                                                  # average ATM implied vol 2027 (25.8-27.5%)
    vega = [(dv, greeks(1.0, (atm + dv) / atm)[1]) for dv in (0.0, 0.01, 0.02, 0.03)]
    return {"V": V, "F": F, "premium_mid": v0, "premium_spread": res.total_premium, "delta_month": pm0,
            "moves": moves, "vega": vega}


def f21_capacity(wb, R):
    C = capacity(R)
    V, F = C["V"], C["F"]
    lbs = xc.hg.CONTRACT_LBS
    us, la = float(V["US"].sum()), float(V["SA"].sum() + V["ID"].sum())
    tot = us + la
    w = sum(V[s] for s in V)
    notional = float((w * F).sum()) / 1000
    liq = R["liquidity"]
    fut = R["futures_HG"]
    oi27 = float(liq["oi"].sum())
    oi_all = float(fut["oi"].sum())
    world = 50_700.0
    ws = xc.sheet(wb, "21 Market capacity", "Market capacity: how big is the hedge, and what really hits the market?",
                  "OWN CALCULATION 28 Nov 2026, not in the report. Recommended hedge: 80% average-price puts on 50% of "
                  "secure volume. Delta and premium from the run's risk-neutral pricing set (market_skew, 60,000 paths, "
                  f"seed 7; premium reproduced: ${C['premium_mid']:.1f}m mid, ${C['premium_spread']:.1f}m with "
                  "bid/ask). Copper moves are parallel shifts of the curve with the smile fixed in moneyness.",
                  "", "tables + column chart")
    d0 = C["moves"][0][2]
    rows = [
        ["Whole hedge (3 regions) vs open interest of the 2027 COMEX months (figure in the report)", tot * 1e6 / lbs,
         oi27, tot * 1e6 / lbs / oi27, "IB, COMEX settlement 11 Nov 2026"],
        ["Whole hedge vs all COMEX copper open interest (all months)", tot * 1e6 / lbs, oi_all,
         tot * 1e6 / lbs / oi_all, "IB, 11 Nov 2026"],
        ["COMEX-priced part only (U.S.) vs 2027 COMEX open interest", us * 1e6 / lbs, oi27, us * 1e6 / lbs / oi27,
         "IB, 11 Nov 2026"],
        ["LME-priced part (S. America + Indonesia) in LME lots of 25 t vs LME copper open interest", la * 1e6 / LME_LOT_LBS,
         LME_OI_LOTS, la * 1e6 / LME_LOT_LBS / LME_OI_LOTS, "LME data highlights 2025 (Dec 2025, all dates)"],
        ["Whole hedge (Mlbs) vs world mine supply (Mlbs, model input ~23 Mt)", tot, world, tot / world,
         "prices.py (assumption)"],
        ["What the banks sell on day 1: delta of the puts (COMEX contracts) vs 2027 COMEX open interest", -d0, oi27,
         -d0 / oi27, "own calculation"],
        ["Listed COMEX copper options 2027: volume traded on 12 Nov until 14:12 CET (contracts) vs hedge", 170,
         tot * 1e6 / lbs, 170 / (tot * 1e6 / lbs), "IB snapshot 12 Nov 2026"],
    ]
    ws.cell(row=4, column=1, value="A. Size of the hedge vs the market").font = F_BOLD
    last = xc.table(ws, 5, 1, ["Comparison", "Hedge", "Market", "Share", "Source"], rows,
                    [None, "#,##0", "#,##0", "0.0%", None], [70, 11, 11, 9, 36])
    r = last + 1
    ws.cell(row=r, column=1, value=f"Hedge: {tot:,.0f} Mlbs ({us:,.0f} U.S. on COMEX, {la:,.0f} LME), "
                                    f"{tot * 1e6 / lbs:,.0f} COMEX-contract equivalents, notional ${notional:.1f}bn at the "
                                    "2027 forwards.").font = xc.F_NOTE

    r0 = r + 3
    ws.cell(row=r0 - 1, column=1, value="B. The banks' hedge (delta) if copper falls - they must sell into the fall").font = F_BOLD
    rows = [[mv, -d, -c, -c / oi27, -c + d0, v] for mv, d, c, v in C["moves"]]
    lb = xc.table(ws, r0, 1, ["Copper vs today", "Delta Mlbs (banks short)", "COMEX contracts", "% of 2027 COMEX OI",
                              "Extra to sell vs today", "Value of FCX's puts $m"], rows,
                  ["0%", "#,##0", "#,##0", "0.0%", "#,##0", "#,##0"], [70, 11, 11, 9, 12, 12])
    bar = BarChart(); bar.type = "col"; bar.gapWidth = 60
    bar.add_data(Reference(ws, min_col=3, min_row=r0, max_row=lb), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=r0 + 1, max_row=lb))
    xc.bar_sty(bar.series[0], xc.C["navy"]); xc.labels(bar.series[0], fmt="#,##0", pos="outEnd")
    xc.finish(bar, "Futures the banks must hold short against FCX's puts", "copper price vs today", "COMEX contracts",
              legend=None, yfmt="#,##0", w=15, h=8)
    bar.x_axis.number_format = "0%"
    xc.place(ws, bar, 8, 4)

    r1 = lb + 4
    ws.cell(row=r1 - 1, column=1, value="C. By month: hedge vs COMEX open interest of that month").font = F_BOLD
    rows = []
    for m in range(12):
        mo = liq.iloc[m]
        allc = float(w[m]) * 1e6 / lbs
        usc = float(V["US"][m]) * 1e6 / lbs
        rows.append([str(mo["month"]), float(w[m]), allc, usc, float(mo["oi"]), allc / max(mo["oi"], 1),
                     usc / max(mo["oi"], 1), -float(C["delta_month"][m]) * 1e6 / lbs])
    lm = xc.table(ws, r1, 1, ["Month", "Hedge Mlbs", "Contracts (all regions)", "of which U.S./COMEX", "COMEX OI",
                              "All / OI", "U.S. / OI", "Banks' delta today"], rows,
                  [None, "#,##0", "#,##0", "#,##0", "#,##0", "0%", "0%", "#,##0"], [70, 11, 11, 11, 10, 9, 9, 11])
    ws.cell(row=lm + 1, column=1, value="Open interest sits in Mar/May/Jul/Sep/Dec; Aug, Oct and Nov 2027 have only "
                                         "163-401 contracts. Banks hedge in the liquid months and on the LME and roll - "
                                         "they charge for that calendar-spread risk.").font = xc.F_NOTE

    r2 = lm + 4
    ws.cell(row=r2 - 1, column=1, value="D. Price of size: if banks charge more volatility for the volume").font = F_BOLD
    base = C["vega"][0][1]
    rows = [[f"+{int(dv * 100)} vol point(s)" if dv else "Model (mid)", v, v - base, v / base - 1] for dv, v in C["vega"]]
    ld = xc.table(ws, r2, 1, ["Implied vol", "Premium mid $m", "Extra $m", "Extra %"], rows,
                  [None, "#,##0.0", "#,##0.0", "0.0%"], [70, 11, 11, 9])
    ws.cell(row=ld + 1, column=1, value="Approximation: dispersion of the smile-consistent paths scaled by (26.5% + x) / "
                                         "26.5%, mean kept at the forward. Bid/ask from screen quotes (+$11m) is in the "
                                         "base case; a block of this size typically costs more.").font = xc.F_NOTE

    r3 = ld + 4
    ws.cell(row=r3 - 1, column=1, value="E. Rules and limits (desk research, check current values before quoting)").font = F_BOLD
    rules = [
        ["CFTC federal limit, COMEX copper (HG), spot month", "1,000 contracts (2020 rule); futures and economically "
         "equivalent swaps are aggregated; bona fide hedges are exempt", "CFTC position limits page"],
        ["COMEX, other months", "exchange accountability levels: above them the exchange can ask for the purpose and "
         "order a reduction", "COMEX rulebook ch. 5 / market regulation notices"],
        ["LME copper", "position limit 18,000 lots spot month / 25,000 lots other months; accountability 9,000 / "
         "12,500 lots; set by the LME since 6 Jul 2026 (before: FCA)", "LME position surveillance page"],
        ["FCX itself", "buys OTC options from banks: no exchange position, no margin; the banks carry the futures "
         "hedge and need hedge exemptions", "-"],
    ]
    for i, (rule, content, src) in enumerate(rules):
        c = ws.cell(row=r3 + i, column=1, value=f"{rule}: {content}  [{src}]")
        c.font = F_TXT; c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=r3 + i, start_column=1, end_row=r3 + i, end_column=6)
        ws.row_dimensions[r3 + i].height = 26


def f22_hedgers(wb, R):
    ws = xc.sheet(wb, "22 Other hedgers", "Who hedges in this style and size - and what happened",
                  "DESK RESEARCH 28 Nov 2026 (web sources below), not part of the model. Figures as reported; ranges "
                  "where sources differ.", "", "table")
    last = xc.table(ws, 4, 1, ["Who", "When", "Instrument", "Size", "Cost / outcome", "Lesson for FCX", "Source"],
                    [list(h) for h in HEDGERS], None, [30, 14, 44, 40, 44, 50, 40])
    for row in ws.iter_rows(min_row=5, max_row=last):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    r = last + 3
    ws.cell(row=r, column=1, value="Links").font = F_BOLD
    for i, (name, url) in enumerate(SOURCES, start=1):
        ws.cell(row=r + i, column=1, value=name).font = F_TXT
        c = ws.cell(row=r + i, column=2, value=url)
        c.hyperlink = url; c.font = F_LINK


# ------------------------------------------------------------------------------------------------ sensitivity options
def f20_sens_options(wb, R):
    D = sg.compute(R)
    ws = xc.sheet(wb, "20 Sensitivity options", "Copper and gold sensitivity: data of the eight chart options",
                  f"Calibrated 2027 firm model, constant prices, one input moved at a time; base copper ${D['cu0']:.2f}/lb, "
                  f"gold ${D['au0']:,.0f}/oz. $bn unless stated. PNGs in out/figs/sens/, gallery "
                  "out/FCX_Sensitivity_Options.pdf. Option H (contour) is the heat matrix on a finer grid (PNG only).",
                  "figs/sens/A_heat.png ... G_elasticity.png", "heat tables, line, bar")
    r = 4
    for m, lab in (("revenue", "A. Heat matrix: 2027 revenue ($bn), copper (rows, $/lb) x gold (columns, $/oz)"),
                   ("ocf", "A. Heat matrix: 2027 operating cash flow ($bn)")):
        ws.cell(row=r, column=1, value=lab).font = F_BOLD
        H = D["heat"][m]
        rows = [[float(c)] + [float(x) for x in H[i]] for i, c in enumerate(D["cu_rows"])]
        last = xc.table(ws, r + 1, 1, ["Cu $/lb \\ Au $/oz"] + [f"{a:,.0f}" for a in D["au_cols"]], rows,
                        ["0.00"] + ["0.0"] * len(D["au_cols"]), [16] + [9] * len(D["au_cols"]))
        rng = f"B{r + 2}:{chr(ord('A') + len(D['au_cols']))}{last}"
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color="E6B8B0", mid_type="percentile",
                                                          mid_value=50, mid_color="FFFFFF", end_type="max",
                                                          end_color="9FB6CD"))
        r = last + 3

    ws.cell(row=r, column=1, value="Unit steps ($m): one price moved, everything else at base").font = F_BOLD
    steps = [("Copper +$1/lb", D["d_cu1"]), ("Copper +1%", D["d_cu1pct"]), ("Gold +$100/oz", D["d_au100"]),
             ("Gold +$1/oz", D["d_au1"]), ("Gold +1%", D["d_au1pct"])]
    keys = [k for k in ("revenue", "ebitda", "ocf", "acf") if k in D["d_cu1"]]
    last = xc.table(ws, r + 1, 1, ["Step"] + keys, [[n] + [float(d[k]) for k in keys] for n, d in steps],
                    [None] + ["#,##0.0"] * len(keys), [16] + [11] * len(keys))
    r = last + 3

    ws.cell(row=r, column=1, value="B. Change vs base when one price moves ($bn)").font = F_BOLD
    lc, la_ = D["line_cu"], D["line_au"]
    r_cu = r + 1
    l_cu = xc.table(ws, r_cu, 1, ["Copper $/lb", "Revenue", "OCF"],
                    lc[["price", "revenue", "ocf"]].values.tolist(), ["0.00", "0.00", "0.00"], [16, 11, 11])
    l_au = xc.table(ws, r_cu, 5, ["Gold $/oz", "Revenue", "OCF"],
                    la_[["price", "revenue", "ocf"]].values.tolist(), ["#,##0", "0.00", "0.00"], [11, 11, 11])
    sc = ScatterChart(); sc.style = 13
    sc.series.append(xc.sty(xc.xy(ws, 1, 2, r_cu + 1, l_cu, "Revenue"), xc.C["navy"], 2.0))
    sc.series.append(xc.sty(xc.xy(ws, 1, 3, r_cu + 1, l_cu, "Operating cash flow"), xc.C["navy"], 1.5, dash="dash"))
    xc.finish(sc, "Copper: change in 2027 vs base", "copper $/lb", "$bn", w=13, h=7.5, xfmt="0.00", yfmt="0")
    sc.x_axis.scaling.min, sc.x_axis.scaling.max = 4.0, 9.0
    sc.x_axis.tickLblPos = "low"; sc.y_axis.tickLblPos = "low"
    xc.place(ws, sc, 10, r)
    sa = ScatterChart(); sa.style = 13
    sa.series.append(xc.sty(xc.xy(ws, 5, 6, r_cu + 1, l_au, "Revenue"), xc.C["amber"], 2.0))
    sa.series.append(xc.sty(xc.xy(ws, 5, 7, r_cu + 1, l_au, "Operating cash flow"), xc.C["amber"], 1.5, dash="dash"))
    xc.finish(sa, "Gold: change in 2027 vs base", "gold $/oz", "$bn", w=13, h=7.5, xfmt="#,##0", yfmt="0.0")
    sa.x_axis.scaling.min = float(la_["price"].min()); sa.x_axis.scaling.max = float(la_["price"].max())
    sa.x_axis.tickLblPos = "low"; sa.y_axis.tickLblPos = "low"
    xc.place(ws, sa, 18, r)
    r = max(l_cu, l_au) + 3

    ws.cell(row=r, column=1, value="C. Hedged vs unhedged: 2027 OCF by copper price ($bn)").font = F_BOLD
    h = D["hedge"]
    lh = xc.table(ws, r + 1, 1, ["Copper $/lb", "Unhedged", "Puts 80%", "Swaps"],
                  h[["price", "unhedged", "puts", "swaps"]].values.tolist(), ["0.00", "0.00", "0.00", "0.00"],
                  [16, 11, 11, 11])
    sh = ScatterChart(); sh.style = 13
    for col, name, color in ((2, "Unhedged", xc.C["grey"]), (3, "Puts 80% (recommended)", xc.C["teal"]),
                             (4, "Swaps", xc.C["navy"])):
        sh.series.append(xc.sty(xc.xy(ws, 1, col, r + 2, lh, name), color, 2.0))
    xc.finish(sh, "Puts keep the upside, cut the downside", "copper $/lb (2027 average)", "2027 OCF $bn", w=15, h=8,
              xfmt="0.00", yfmt="0")
    sh.x_axis.scaling.min, sh.x_axis.scaling.max = 3.5, 9.0
    sh.x_axis.tickLblPos = "low"; sh.y_axis.tickLblPos = "low"
    xc.place(ws, sh, 10, r)
    r = lh + 3

    ws.cell(row=r, column=1, value="E. Tornado: OCF change if each driver moves +/-10% ($bn)").font = F_BOLD
    t = D["tornado"]
    lt = xc.table(ws, r + 1, 1, ["Driver", "+10%", "-10%", "Hedgeable"],
                  [[a, float(b), float(c), "yes" if d else "no"] for a, b, c, d in
                   t[["driver", "up10", "down10", "hedgeable"]].values.tolist()], [None, "0.00", "0.00", None],
                  [34, 11, 11, 10])
    bt = BarChart(); bt.type = "bar"; bt.grouping = "clustered"; bt.overlap = 100; bt.gapWidth = 40
    bt.add_data(Reference(ws, min_col=2, max_col=3, min_row=r + 1, max_row=lt), titles_from_data=True)
    bt.set_categories(Reference(ws, min_col=1, min_row=r + 2, max_row=lt))
    xc.bar_sty(bt.series[0], xc.C["navy"]); xc.bar_sty(bt.series[1], xc.C["amber"])
    xc.finish(bt, "What moves 2027 OCF most (+/-10%)", yt="$bn", w=15, h=7.5, yfmt="0.0")
    bt.x_axis.tickLblPos = "low"
    xc.place(ws, bt, 10, r)
    r = lt + 3

    ws.cell(row=r, column=1, value="F. By region: effect of copper +$1/lb ($m)").font = F_BOLD
    g = D["region"]
    names = {"US": "U.S. (COMEX)", "SA": "South America (LME)", "ID": "Indonesia (LME)"}
    xc.table(ws, r + 1, 1, ["Region"] + list(g.columns), [[names.get(i, i)] + [float(x) for x in g.loc[i]] for i in g.index],
             [None] + ["#,##0"] * len(g.columns), [34] + [11] * len(g.columns))


# ------------------------------------------------------------------------------------------------ result tables
def _tables(wb, R) -> list[tuple[str, str]]:
    out = []
    for k, v in R.items():
        if not (isinstance(v, pd.DataFrame) and len(v)):
            continue
        name = ("T " + k)[:31]
        ws = wb.create_sheet(name)
        ws["A1"] = TABLE_NOTES.get(k, k); ws["A1"].font = xc.F_TITLE
        ws["A2"] = f"Result table '{k}' from out/results.pkl (model run 12 Nov 2026), unchanged."; ws["A2"].font = xc.F_NOTE
        ws.sheet_view.showGridLines = False
        df = v.reset_index() if not isinstance(v.index, pd.RangeIndex) else v
        rows = []
        for rec in df.itertuples(index=False):
            row = []
            for x in rec:
                if isinstance(x, (pd.Timestamp, pd.Period, pd.Timedelta)):
                    x = str(x)
                elif isinstance(x, (list, dict, tuple, np.ndarray, set)):
                    x = str(x)
                elif isinstance(x, np.bool_):
                    x = bool(x)
                elif x is pd.NaT or (not isinstance(x, str) and pd.api.types.is_scalar(x) and pd.isna(x)):
                    x = None
                row.append(x)
            rows.append(row)
        fmts = ["0.000" if pd.api.types.is_float_dtype(df[c]) else None for c in df.columns]
        xc.table(ws, 4, 1, [str(c) for c in df.columns], rows, fmts, [max(10, min(40, len(str(c)) + 2)) for c in df.columns])
        ws.freeze_panes = "A5"
        out.append((name, TABLE_NOTES.get(k, k)))
    return out


# ------------------------------------------------------------------------------------------------ build
def build(R=None) -> str:
    if R is None:
        with open(OUT / "results.pkl", "rb") as fh:
            R = pickle.load(fh)
    xc.INDEX.clear()
    wb = Workbook()
    idx = wb.active; idx.title = "Index"
    for fn in FIGS:
        fn(wb, R)
    xc.f06_risk(wb, R, "S-a Risk", "figs_short/a_risk.png", short=True)
    xc._dist_sheet(wb, R, "S-b OCF", "2027 OCF distribution (summary figure b)", "figs_short/b_ocf.png",
                   ("unhedged", "put_80", "swap"), np.arange(0, 26.5, 0.5), short=True)
    xc.fs_events(wb, R)
    f20_sens_options(wb, R)
    f21_capacity(wb, R)
    f22_hedgers(wb, R)
    figs = list(xc.INDEX)
    tabs = _tables(wb, R)

    idx["A1"] = "FCX copper hedge - everything in one workbook"; idx["A1"].font = xc.F_TITLE
    idx["A2"] = ("1) Figures: one sheet per figure, data on the left, native Excel chart on the right (edit cells or "
                 "formatting freely; sheet 07 has formula inputs in blue). 2) Sheets 20-22: sensitivity options, market "
                 "capacity (own calculation 28 Nov 2026) and other hedgers (desk research). 3) 'T ...': every result "
                 "table of the model run. Values from out/results.pkl (COMEX settlement 11 Nov 2026); nothing "
                 "re-simulated except the pricing set for sheet 21 (same seed, premium reproduced exactly).")
    idx["A2"].font = xc.F_NOTE
    idx.merge_cells("A2:E2"); idx["A2"].alignment = Alignment(wrap_text=True, vertical="top"); idx.row_dimensions[2].height = 56
    idx.cell(row=4, column=1, value="Figures and analyses").font = F_BOLD
    last = xc.table(idx, 5, 1, ["Sheet", "Figure (PNG in out/)", "Title", "Chart type"], [list(r) for r in figs], None,
                    [24, 30, 78, 30])
    for i in range(6, last + 1):
        c = idx.cell(row=i, column=1); c.hyperlink = f"#'{c.value}'!A1"; c.font = F_LINK
    r = last + 3
    idx.cell(row=r, column=1, value="Result tables").font = F_BOLD
    lt = xc.table(idx, r + 1, 1, ["Sheet", "Content"], [list(t) for t in tabs], None, [24, 30])
    for i in range(r + 2, lt + 1):
        c = idx.cell(row=i, column=1); c.hyperlink = f"#'{c.value}'!A1"; c.font = F_LINK
    idx.sheet_view.showGridLines = False
    wb.calculation.fullCalcOnLoad = True
    wb.save(XLSX)
    return str(XLSX)


if __name__ == "__main__":
    print(build())

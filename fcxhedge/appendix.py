"""Appendix 'Code and data' (Word + PDF, ~4-5 pages): availability, code map, key computations, data sources.

Code excerpts are read from the source files at build time (inspect), so the appendix always matches the repository.
Run from the repository root:  python -m fcxhedge.appendix
"""
from __future__ import annotations

import inspect
import textwrap

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from . import OUT, ROOT
from . import analysis, firm, hedges, prices, scenarios
from .short import FONT, NAVY, para, table, to_pdf

DOCX = OUT / "FCX_Appendix_Code_and_Data.docx"
PDF = OUT / "FCX_Appendix_Code_and_Data.pdf"
REPO_URL = "https://github.com/iceman0815/fcx-copper-hedge"


# ------------------------------------------------------------------------------------------------ code excerpts
def excerpt(obj, ranges: list[tuple[int, int]] | None = None, anchors: tuple[str, ...] = ()) -> list[str]:
    """Source lines of a function/method; `ranges` = 1-based inclusive line ranges relative to the 'def' line,
    gaps shown as '...'. `anchors` must appear in the excerpt (fails loudly if the code changed)."""
    lines = textwrap.dedent(inspect.getsource(obj)).splitlines()
    if ranges:
        out = []
        for i, (a, b) in enumerate(ranges):
            if i:
                indent = len(lines[a - 1]) - len(lines[a - 1].lstrip())
                out.append(" " * indent + "...")
            out += lines[a - 1:b]
        lines = out
    text = "\n".join(lines)
    for a in anchors:
        if a not in text:
            raise ValueError(f"anchor {a!r} not found in excerpt of {obj.__qualname__}")
    return lines


def where(obj) -> str:
    f = inspect.getsourcefile(obj)
    rel = f.replace(str(ROOT), "").lstrip("\\/").replace("\\", "/")
    return f"{rel}, {obj.__qualname__}"


def code_block(doc, lines: list[str], size: float = 6.6):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(1), Pt(5), 1.0
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), "F3F5F7")
    pPr.append(shd)
    for i, line in enumerate(lines):
        r = p.add_run(line)
        r.font.name, r.font.size = "Consolas", Pt(size)
        r._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Consolas")
        if i < len(lines) - 1:
            r.add_break()
    return p


EXCERPTS = [
    ("Pricing measure consistent with the COMEX smile", prices._smile_map, None, ("cdf = 1 + np.gradient(C, K)",),
     "Option premia have to match the traded smile, not a flat volatility. For each 2027 month the simulated monthly "
     "average of the risk-neutral market model is mapped quantile by quantile onto the distribution the smile implies "
     "at mid-month (the slope of call prices in the strike gives the distribution function). The averaging effect and "
     "the martingale property E[average] = forward are kept. These 60,000 paths price every option in the report."),
    ("Average-price options and the zero-cost collar", hedges.Pricer, [(1, 15), (24, 35)], ("def solve_call",),
     "A monthly average-price put pays max(k x F_m - A_m, 0) on the month's average COMEX or LME price, which is how "
     "FCX's sales are priced. Its value is the mean payoff under the pricing measure, discounted with the US Treasury "
     "curve to each settlement date. For a zero-cost collar the call strike is solved month by month by bisection, so "
     "that the call premium equals the put premium."),
    ("Building the hedge position", hedges.build, [(1, 11), (26, 30), (51, 52)], ("option_half_spread",),
     "Volumes per segment and month come from the hedge base (recommended: 50% of secure volume). The settlement "
     "reference matches the sales contract: COMEX for the U.S., LME for South America and Indonesia. Payoffs are "
     "evaluated on every real-world path. The premium includes half the bid/ask spread measured on IB quotes for "
     "that moneyness."),
    ("Firm model: from prices to net debt", firm.run, [(1, 2), (8, 16), (46, 58), (65, 71)], ("nd_end = nd_start",),
     "Every path runs through the same cash-flow waterfall. Segment revenue is volume x reference price, site costs "
     "have a fixed share and an energy link, and by-products, royalties, FX on local costs and hedge payoffs net of "
     "premia are added. From EBITDA the model deducts taxes by country to get OCF, then capex and minority "
     "distributions to get available cash flow. The payout policy (50% of available cash flow while net debt is at "
     "most $3bn) then gives year-end net debt. The model is calibrated to management's EBITDA/OCF guidance at "
     "$5 and $7 copper."),
    ("Minimum-variance hedge ratio (Topic 3)", analysis.min_variance, None, ("hstar = -np.cov",),
     "h∗ = -Cov(CF, X) / Var(X), where X is the cash-flow effect of a 100% average-price swap. It is computed per "
     "segment on the segment's own pre-tax cash flow and for the group on after-tax OCF. The variance reduction at "
     "h∗ measures hedge effectiveness; it is much lower for Indonesia because of volume and outage risk."),
    ("Historical event replay (concentration risk)", scenarios._replay, None, ("resample(\"MS\")",),
     "For each event the actual monthly averages of copper, gold, WTI, LME and FX in the 12 months after the start "
     "date, relative to the start level, are applied to today's 2027 forwards. FCX-specific shocks (lost volume, "
     "extra costs, spread widening) are added per event and are labelled as assumptions where FCX has not "
     "disclosed them."),
]

CODE_MAP = [
    ("fcxhedge/facts.py", "Register of every input with status (reported / market / derived / assumption) and source "
                          "page", "1, 2, 4"),
    ("fcxhedge/market.py", "IB futures and options, Black-76 implied vols from settlements, SABR smile per expiry, "
                           "UST curve (NSS fit), LME basis, price history", "1, 3"),
    ("fcxhedge/exposure.py", "2027 volumes by segment and month, price reference (COMEX/LME), ownership; hedge bases "
                             "total (gross), attributable (net of minorities), secure", "2, 3"),
    ("fcxhedge/prices.py", "Six joint price models (market, market + smile, GBM, EWMA, GARCH-t, block bootstrap) with "
                           "gold, WTI, FX, moly, basis, volumes, Grasberg outages", "2, 3"),
    ("fcxhedge/firm.py", "2027 cash-flow and balance-sheet model calibrated to guidance (EBITDA, OCF, available cash "
                         "flow, payout, net debt)", "2, 3, 4"),
    ("fcxhedge/hedges.py", "Swaps, futures, puts, put spread, collars, seagull: risk-neutral pricing, payoffs, bid/ask, "
                           "variation margin, collateral", "3"),
    ("fcxhedge/scenarios.py", "13 event replays and stress tests (2008, 2015, COVID, 2022, Grasberg outage, tariffs, "
                              "perfect storm)", "3, 4"),
    ("fcxhedge/credit.py", "Bond-by-bond YTM, Z-spread, DV01/CS01, rate and spread shocks, refinancing, Merton model",
     "1, 2"),
    ("fcxhedge/peers.py", "Peer betas to copper, leverage, disclosed hedging policies", "4"),
    ("fcxhedge/backtest.py", "Annual and layered hedge programmes 2002-2026 (what if FCX had hedged)", "4"),
    ("fcxhedge/analysis.py", "Runs everything: risk attribution, strategy x ratio grid, min-variance ratio, balance "
                             "sheet, deadweight value; writes the result tables", "2, 3, 4"),
    ("fcxhedge/tools.py", "SABR fit, Breeden-Litzenberger density, qmoms moments, NSS curve, bond analytics", "3"),
    ("fcxhedge/charts.py, report.py, short.py, appendix.py", "Figures, full technical report, short summary, this "
                                                              "appendix", "-"),
    ("scripts/", "Data pulls: Interactive Brokers (read-only), US Treasury, Yahoo; PDF check", "-"),
    ("tests/", "12 automated checks (see A.1)", "-"),
]

SOURCES = [
    ("Interactive Brokers API (read-only, delayed)", "COMEX copper futures (38 months) and 774 options (HXE), gold "
     "futures/options, WTI futures, FCX implied vol, FCX/FMC bond quotes and yields", "settlement 11 Nov 2026; "
     "bond yields Apr-Nov 2026"),
    ("U.S. Department of the Treasury", "Daily par yield curve", "2000-2026"),
    ("Westmetall (westmetall.com)", "LME copper cash, 3-month, stocks", "2008-2026"),
    ("Yahoo Finance (yfinance)", "COMEX copper/gold/WTI continuous, FX (IDR, PEN, CLP, AUD, EUR), FCX and 13 peers, "
     "peer balance-sheet items", "2000-2026"),
    ("Freeport-McMoRan", "10-K FY2025 (page cites in facts.py), Annual Report 2025, Q3-2026 earnings release "
     "(27 Oct 2026)", "-"),
    ("Q3-2026 earnings call", "fool.com and investing.com transcripts (2027 guidance, sensitivities)", "27 Oct 2026"),
    ("Peers", "First Quantum Q1/Q2-2026 releases, KGHM investor chat (Aug 2026), Mining Weekly (Lundin)", "2026"),
    ("Event calibration", "S&P Global and Skillings on the July 2025 COMEX tariff collapse", "2025"),
]


def build() -> tuple[str, str]:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(1.6), Cm(1.6)
    st = doc.styles["Normal"]; st.font.name = FONT; st.font.size = Pt(9)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    L = WD_ALIGN_PARAGRAPH.LEFT

    para(doc, "**Appendix: Code and data**", size=11.5, after=4, color=NAVY, align=L)

    para(doc, "**A.1 Availability and reproduction**", size=9.5, after=2, color=NAVY, align=L, keep_next=True)
    para(doc, f"All code, result tables and figures are in the repository **{REPO_URL}**. The README explains the "
              "layout; data/README.md lists every data file with its source. One run produces all numbers in the report "
              "with fixed random seeds: 20,000 joint paths per price model, 60,000 risk-neutral paths for option "
              "pricing, market data as of the COMEX settlement of 11 Nov 2026. The run takes about 6 minutes on a laptop. "
              "Market data from Interactive Brokers, Westmetall and Yahoo are not redistributed (licence terms); the "
              "scripts pull them again.")
    code_block(doc, ["pip install -r requirements.txt            # Python 3.11, pinned versions",
                     "python scripts/pull_public.py              # US Treasury curve, Yahoo history",
                     "python scripts/pull_ib.py                  # IB futures, options, bonds (read-only; needs IB Gateway)",
                     "python run.py                              # full run -> out/results.pkl, out/FCX_hedge_tables.xlsx,",
                     "                                           #   figures, technical report (PDF)",
                     "python run.py --render                     # redraw figures and report from stored results",
                     "pytest                                     # 12 checks, about 5 seconds"], size=6.8)
    para(doc, "**Checks.** The tests verify the building blocks against closed-form results: Black-76 put-call parity "
              "and implied-vol inversion; curve shifts and discount factors; Z-spread, DV01 and CS01 of a bond on a "
              "flat curve, with DV01 equal to the Macaulay duration; the Breeden-Litzenberger density of a flat smile "
              "being lognormal; and the model-free variance of a flat smile. They also verify the claims the report rests "
              "on, from the stored result tables:"
              " the model hits management's EBITDA/OCF guidance within 3%; all price models are driftless; put premia "
              "fall with the strike and collars cost zero; copper is the dominant risk; at 50% of secure volume, swaps "
              "cut more variance but give up more upside and need margin; and swaps lose in a Grasberg outage while "
              "puts lose at most their premium. Every number in the report is labelled as reported, market, derived "
              "or assumption in fcxhedge/facts.py.")

    para(doc, "**A.2 Code map**", size=9.5, after=2, before=3, color=NAVY, align=L, keep_next=True)
    rows = []
    for path, what, part in CODE_MAP:
        n = ""
        if path.endswith(".py") and "," not in path:
            n = f"{len((ROOT / path).read_text(encoding='utf-8').splitlines()):,}"
        rows.append([path, n, what, part])
    table(doc, ["File", "Lines", "What it computes", "Report part"], rows, [3.9, 1.0, 10.6, 1.5], size=7, left_cols=(2,))
    para(doc, "Report part refers to the five parts of the assignment: 1 risk identification, 2 quantification and "
              "ranking, 3 hedge construction and evaluation, 4 comparison with management's strategy, 5 hard-to-hedge "
              "risks.", size=7, after=4, before=2, color="555555", align=L)

    para(doc, "**A.3 Key computations**", size=9.5, after=2, before=3, color=NAVY, align=L, keep_next=True)
    for i, (title, obj, ranges, anchors, text) in enumerate(EXCERPTS, start=1):
        para(doc, f"**({i}) {title}** - {where(obj)}. {text}", size=8.5, after=1.5, keep_next=True)
        code_block(doc, excerpt(obj, ranges, anchors))

    para(doc, "**A.4 Data sources**", size=9.5, after=2, before=3, color=NAVY, align=L, keep_next=True)
    table(doc, ["Source", "Data", "Date / period"], [list(s) for s in SOURCES], [4.2, 9.6, 3.2], size=7, left_cols=(1,))
    para(doc, "Full links to the company, peer and event sources are in data/README.md of the repository.",
         size=7, after=0, before=2, color="555555", align=L)

    DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(DOCX)
    to_pdf(DOCX, PDF)
    return str(DOCX), str(PDF)


if __name__ == "__main__":
    print(build())

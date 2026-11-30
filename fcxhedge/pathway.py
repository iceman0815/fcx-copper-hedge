"""Analysis pathway (2-page PDF diagram): what is computed, how, and which simulations run.

Page 1: the pipeline from data to recommendation in seven stages.  Page 2: one simulation run in detail, the loops
around it and the run inventory.  Run from the repository root:  python -m fcxhedge.pathway
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from . import OUT

PDF = OUT / "FCX_Analysis_Pathway.pdf"
REPO = "github.com/iceman0815/fcx-copper-hedge"

NAVY, TEAL, AMBER, GREY = "#1f3b5a", "#2a7f7f", "#d08c1a", "#7f8c8d"
FILL = {"data": "#eef3f7", "market": "#eef3f7", "firm": "#edf5f5", "sim": "#edf5f5", "hedge": "#f7f1e6",
        "stress": "#f3f3f3", "decide": "#fbf3e4"}
EDGE = {"data": NAVY, "market": NAVY, "firm": TEAL, "sim": TEAL, "hedge": AMBER, "stress": GREY, "decide": AMBER}


def _fonts() -> tuple[str, str, str]:
    """Arial (Windows) or DejaVu (ships with matplotlib) - TrueType so that arrows, x, approx etc. render."""
    win = Path("C:/Windows/Fonts")
    if (win / "arial.ttf").exists():
        reg, bold, mono = win / "arial.ttf", win / "arialbd.ttf", win / "consola.ttf"
    else:
        import matplotlib
        d = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        reg, bold, mono = d / "DejaVuSans.ttf", d / "DejaVuSans-Bold.ttf", d / "DejaVuSansMono.ttf"
    pdfmetrics.registerFont(TTFont("PW", str(reg)))
    pdfmetrics.registerFont(TTFont("PW-B", str(bold)))
    pdfmetrics.registerFont(TTFont("PW-M", str(mono if mono.exists() else reg)))
    from reportlab.lib.fonts import addMapping
    addMapping("PW", 0, 0, "PW"); addMapping("PW", 1, 0, "PW-B"); addMapping("PW", 0, 1, "PW"); addMapping("PW", 1, 1, "PW-B")
    return "PW", "PW-B", "PW-M"


def _para(text, size, color="#222222", lead=1.22):
    return Paragraph(text, ParagraphStyle("p", fontName="PW", fontSize=size, leading=size * lead, textColor=color))


def _box_para(title, body, size, tc):
    return _para(f"<font name='PW-B' color='{tc}' size='{size + 0.6}'>{title}</font><br/>{body}", size)


def measure(w, title, body, size, module=True) -> float:
    """Box height (mm) that fits the text at `size`."""
    _, ph = _box_para(title, body, size, NAVY).wrap((w - 3.2) * mm, 1000 * mm)
    return ph / mm + 2.2 + (3.2 if module else 1.2) + 0.4


def box(c, x, y, w, h, title, body, module="", kind="data", title_color=None,
        sizes=(6.9, 6.6, 6.3, 6.0, 5.7, 5.4, 5.1)):
    """Rounded box (x, y = lower-left, mm). Text shrinks until it fits."""
    c.setFillColor(colors.HexColor(FILL[kind])); c.setStrokeColor(colors.HexColor(EDGE[kind])); c.setLineWidth(0.6)
    c.roundRect(x * mm, y * mm, w * mm, h * mm, 1.6 * mm, stroke=1, fill=1)
    room_h = (h - 2.2 - (3.2 if module else 1.2)) * mm
    tc = title_color or EDGE[kind]
    for size in sizes:
        p = _box_para(title, body, size, tc)
        _, ph = p.wrap((w - 3.2) * mm, 1000 * mm)
        if ph <= room_h:
            break
    else:
        raise ValueError(f"text does not fit: {title}")
    p.drawOn(c, (x + 1.6) * mm, (y + h - 1.4) * mm - ph)
    if module:
        c.setFont("PW-M", 5.3); c.setFillColor(colors.HexColor(GREY))
        c.drawRightString((x + w - 1.6) * mm, (y + 1.2) * mm, module)


def stage_label(c, x, y, w, h, num, name, kind):
    c.setFillColor(colors.HexColor(EDGE[kind])); c.roundRect(x * mm, y * mm, w * mm, h * mm, 1.6 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("PW-B", 15); c.drawCentredString((x + w / 2) * mm, (y + h / 2 + 1.0) * mm, str(num))
    p = Paragraph(f"<para align='center'>{name}</para>",
                  ParagraphStyle("s", fontName="PW-B", fontSize=6.6, leading=7.6, textColor=colors.white))
    _, ph = p.wrap((w - 1.5) * mm, 30 * mm)
    p.drawOn(c, (x + 0.75) * mm, (y + h / 2 - 1.8) * mm - ph)


def down_arrow(c, x, y_top, y_bot, color=GREY):
    c.setStrokeColor(colors.HexColor(color)); c.setFillColor(colors.HexColor(color)); c.setLineWidth(1.1)
    c.line(x * mm, y_top * mm, x * mm, (y_bot + 1.4) * mm)
    pth = c.beginPath(); pth.moveTo((x - 1.4) * mm, (y_bot + 1.6) * mm); pth.lineTo((x + 1.4) * mm, (y_bot + 1.6) * mm)
    pth.lineTo(x * mm, y_bot * mm); pth.close(); c.drawPath(pth, stroke=0, fill=1)


def header(c, title, sub, page):
    W, H = A4
    c.setFillColor(colors.HexColor(NAVY)); c.setFont("PW-B", 13.5); c.drawString(12 * mm, H - 16 * mm, title)
    c.setFillColor(colors.HexColor("#555555")); c.setFont("PW", 7.4); c.drawString(12 * mm, H - 20.5 * mm, sub)
    c.setFont("PW", 6.2); c.setFillColor(colors.HexColor(GREY))
    c.drawString(12 * mm, 7 * mm, f"FCX copper hedge - Financial Products and Modeling, MoF 2026/27 - code: {REPO}")
    c.drawRightString(W - 12 * mm, 7 * mm, f"{page} / 2")


# ------------------------------------------------------------------------------------------------ page 1
STAGES = [
    ("data", "Collect", 27, [
        ("Company filings", "10-K FY2025, Annual Report 2025, Q3-2026 release and call (27 Oct 2026). Every input is "
         "registered with its status and page: <b>67 reported, 48 assumptions, 4 derived</b>.", "facts.py"),
        ("Market data, 11 Nov 2026", "Interactive Brokers (read-only): <b>38</b> COMEX copper futures, <b>774</b> copper "
         "options (HXE), gold and WTI, FCX/FMC bond quotes, FCX implied vol.", "scripts/pull_ib.py"),
        ("History", "US Treasury par curve 2000-26; LME copper 2008-26 (Westmetall); Yahoo: copper, gold, WTI, five "
         "currencies, FCX and 13 peers 2000-26.", "scripts/pull_public.py"),
        ("Peers and events", "First Quantum, KGHM, Lundin disclosures; 2025 COMEX tariff episode (S&amp;P Global, "
         "Skillings).", "peers.py, scenarios.py"),
    ]),
    ("market", "Model the market", 30, [
        ("Forward curve and basis", "COMEX futures → monthly 2027 forwards (<b>$6.33 → $6.65/lb</b>). COMEX-LME basis "
         "as an Ornstein-Uhlenbeck process fitted 2008-24.", "market.py"),
        ("Volatility surface", "Black-76 implied vols inverted from option settlements (out-of-the-money side), checked "
         "against IB's model vols (median gap &lt; 0.5 vol pts). <b>SABR</b> smile per expiry, total-variance "
         "interpolation in time.", "market.py, tools.py"),
        ("Risk-neutral distribution", "Breeden-Litzenberger density for Dec-2027 from the SABR smile; model-free "
         "variance and skew (<b>qmoms</b>, Vilkov).", "analysis.py, tools.py"),
        ("Discount curve", "Nelson-Siegel-Svensson zero curve fitted to US Treasury par yields (fit error "
         "<b>4.1 bp</b>). Discounts hedge payoffs and bonds.", "market.py"),
    ]),
    ("firm", "Model the firm", 31, [
        ("Exposure 2027", "<b>3,700 Mlbs</b> copper by segment and month: U.S. 1,400 (COMEX), South America 1,100 and "
         "Indonesia 1,200 (LME, ramp 74% → 100%); gold 1.0 Moz, moly 93 Mlbs. Hedge bases: total 3,700 (gross), "
         "attributable 2,593 (net of minorities), <b>secure 3,100</b>.", "exposure.py"),
        ("Cash-flow model", "Volume x price → site costs (fixed share, energy link), treatment charges, by-products, "
         "royalties, FX on local costs, hedge payoffs → <b>EBITDA</b> → taxes by country → <b>OCF</b> → capex $5.2bn and "
         "minority distributions → available cash flow → payout rule → <b>year-end net debt</b>.", "firm.py"),
        ("Calibration", "At $5 and $7 copper the model reproduces management's EBITDA and OCF guidance within 3%. "
         "Sensitivity: <b>$363m EBITDA per 10c/lb</b> (management: $390m at 2027/28 volume).", "firm.py"),
    ]),
    ("sim", "Simulate 2027", 33, [
        ("Six price models, 20,000 paths each", "297 trading days (12 Nov 2026 - 31 Dec 2027). <b>Risk-neutral:</b> "
         "market (implied term structure), market + smile. <b>Real-world:</b> GBM (26-year vol), EWMA (current vol), "
         "GARCH(1,1)-t, block bootstrap of 2000-26 returns (+ five weighting views of history).", "prices.py"),
        ("Joint factors", "Gold, WTI, IDR, PEN, CLP, AUD, EUR, molybdenum (vol 35%), COMEX-LME basis and segment volumes, "
         "correlated with weekly data. Copper shifts the whole COMEX curve; LME = COMEX x e<super>-basis</super>.",
         "prices.py"),
        ("Events inside the paths", "Real-world models only: Grasberg outage <b>8% a year</b> (20-60% of the remaining Indonesian volume lost) with a supply-shock "
         "price jump (+6% copper per 1% of world supply). US tariff regime <b>10%</b> (+10% COMEX premium).", "prices.py"),
        ("Pricing measure", "Market + smile, <b>60,000</b> risk-neutral paths; each month's average mapped onto the "
         "smile; E[average] = forward. Prices every option.", "prices.py, hedges.py"),
    ]),
    ("hedge", "Hedge and evaluate", 34, [
        ("Instruments", "Monthly average-price <b>swaps</b>, COMEX <b>futures</b>, <b>puts</b> ATM/90/80/70%, put spread "
         "90/70, zero-cost <b>collars</b> 90/80 (call strike solved), seagull. Reference matched to sales (COMEX/LME); "
         "bid/ask from IB quotes; margin and collateral.", "hedges.py"),
        ("Strategy grid", "10 strategies x 4 hedge ratios (25-100%) x 6 price models on the secure base = <b>246</b> "
         "distributions (with unhedged), + 82 on the total and attributable bases.", "analysis.py"),
        ("Risk measures", "OCF mean, sd, 1/5/95% quantiles, cash flow at risk, P(available CF &lt; 0), P(net debt &gt; "
         "$3bn), margin peak, variance reduction. Risk attribution (one factor at a time), minimum-variance ratio h* per "
         "segment, drift sensitivity, deadweight value.", "analysis.py, firm.py"),
        ("Balance sheet", "Year-end cash, net debt, net debt/EBITDA and shareholder distributions by quantile, "
         "hedged vs unhedged; day-1 effect of the premium.", "analysis.py"),
    ]),
    ("stress", "Stress and cross-check", 31, [
        ("Concentration events", "<b>13</b> replays and stresses x 8 strategies: 2008, 2011, 2015, COVID, 2022, Grasberg "
         "outage, Indonesia export halt, Peru, tariff spike, tariff on, perfect storm, supply storm, 2020-21 rally.",
         "scenarios.py"),
        ("Rates and credit", "<b>14</b> bonds: YTM, Z-spread, <b>DV01 = CS01 = $4.4m/bp</b>; 9 rate/spread shocks; 2027 "
         "refinancing; Merton distance to default.", "credit.py, tools.py"),
        ("Peers", "<b>14</b> copper producers: beta to copper, net debt/EBITDA, disclosed hedging policy (hedging "
         "follows leverage).", "peers.py"),
        ("History", "What if FCX had hedged: 2002-2026, annual and layered (12/9/6/3 months) programmes, swaps and "
         "four option structures.", "backtest.py"),
    ]),
    ("decide", "Decide", 28, [
        ("Recommendation", "Buy monthly average-price <b>puts at 80% of the forward</b> ($5.06-5.32/lb) on <b>50% of "
         "secure volume = 1,550 Mlbs</b> (U.S. 700 on COMEX, South America 550 and Indonesia 300 on LME), "
         "~62,000 COMEX-contract equivalents, OTC with 4-6 banks in Nov-Dec 2026. Premium <b>$189m</b> at mid, $200m "
         "with bid/ask. Effect: 5% OCF quantile <b>+$0.56bn</b>, upside -$0.15bn, no margin calls, no wrong-way loss in "
         "a Grasberg outage. Verdict: positive but modest.", ""),
        ("Outputs", "Technical report (24 pages), 1.5-page summary, appendix, 36 result tables (Excel), 18 figures, "
         "12 automated checks.", "run.py"),
    ]),
]


def page1(c):
    W, H = A4
    header(c, "Analysis pathway: from data to a hedge recommendation",
           "What is computed, how, and in which module. Every step runs from one command (python run.py, fixed seeds).", 1)
    x0, lab_w, gap, right = 12, 19, 2.6, W / mm - 12
    top = H / mm - 25
    arrow_gap = 4.6
    for i, (kind, name, h, boxes) in enumerate(STAGES):
        y = top - h
        stage_label(c, x0, y, lab_w, h, i + 1, name, kind)
        bx = x0 + lab_w + gap
        avail = right - bx
        weights = [1.55, 1.0] if kind == "decide" else [1.0] * len(boxes)
        unit = (avail - gap * (len(boxes) - 1)) / sum(weights)
        for (t, body, mod), wgt in zip(boxes, weights):
            bw = unit * wgt
            box(c, bx, y, bw, h, t, body, mod, kind)
            bx += bw + gap
        if i < len(STAGES) - 1:
            down_arrow(c, x0 + lab_w / 2, y - 0.3, y - arrow_gap + 0.3, EDGE[STAGES[i + 1][0]])
        top = y - arrow_gap


# ------------------------------------------------------------------------------------------------ page 2
STEPS = [
    ("sim", "1  Generate joint paths", "prices.generate(model, n = 20,000, seed). Daily log-returns for copper and nine "
     "factors over 297 trading days; copper moves the whole COMEX curve; LME = COMEX x e<super>-basis</super>; volume "
     "shocks, outages and the tariff regime are drawn per path. <b>Output:</b> monthly averages of COMEX and LME "
     "(20,000 x 12), gold, WTI, FX, moly; volume multipliers per segment.", "prices.py"),
    ("hedge", "2  Price the hedge", "hedges.Pricer on the 60,000 risk-neutral paths: premium per month = discounted mean "
     "payoff; zero-cost collar call strike by bisection; plus half the bid/ask measured on IB quotes for that "
     "moneyness.", "hedges.py"),
    ("hedge", "3  Settle the hedge on every path", "hedges.build(strategy, ratio, base). Puts pay volume x max(k·F - "
     "average, 0), swaps pay volume x (F - average), per segment and month on the matched reference (COMEX or LME). "
     "Swaps and futures also get the path of variation margin.", "hedges.py"),
    ("firm", "4  Run the firm", "firm.run(paths, hedge): the cash-flow waterfall on each path → EBITDA, taxes, OCF, "
     "capex, minority distributions, available cash flow, payout, year-end net debt (20,000 values each).", "firm.py"),
    ("market", "5  Summarise", "firm.metrics: mean, sd, 1/5/50/95% quantiles, cash flow at risk, P(available CF &lt; 0), "
     "P(net debt &gt; $3bn), margin peak and variance reduction vs unhedged → one row of the strategy grid "
     "(out/FCX_hedge_tables.xlsx).", "firm.py, analysis.py"),
]

LOOPS = [
    ("x 6 price models", "market, market + smile, GBM, EWMA, GARCH-t, bootstrap"),
    ("x 11 strategies", "unhedged, swaps, futures, puts ATM/90/80/70, put spread, collars 90/80, seagull"),
    ("x 4 hedge ratios", "25, 50, 75, 100% of the hedge base"),
    ("x 3 hedge bases", "secure (all models); total and attributable (bootstrap model)"),
    ("x 5 views of history", "equal, half-life 10y and 5y, ex-crises, similar-vol regime (10,000 paths each)"),
    ("+ single-factor runs", "7 risk factors switched on one at a time (risk attribution)"),
    ("+ regressions", "minimum-variance ratio h* for 3 segments and the group in 3 models"),
    ("+ drift test", "copper drift -10%, 0, +5%, +10% a year"),
    ("+ deterministic paths", "13 event replays x 8 strategies; 25 backtest years x 5 programmes x 2 schedules"),
]

INVENTORY = [
    ("Joint price paths", "6 x 20,000 + 60,000 (pricing) + 5 x 10,000 (views) = <b>230,000 paths x 297 trading days</b>"),
    ("Hedge evaluations", "246 (secure base) + 41 (total) + 41 (attributable) = <b>328 cash-flow distributions</b>"),
    ("Event scenarios", "13 events x 8 strategies = <b>104</b>"),
    ("Debt", "14 bonds x 9 rate/spread shocks; Merton model in 5 cases"),
    ("Backtest", "25 years (2002-2026) x 5 strategies, annual and layered"),
    ("Reproducibility", "fixed seeds (202627 / 7 / 5), runtime about 6 minutes, 12 automated checks"),
]


def page2(c):
    W, H = A4
    header(c, "One simulation run in detail - and how often it runs",
           "Each of the 20,000 paths of a price model goes through the same five steps; loops around them build the "
           "strategy grid.", 2)
    S = 8.0                                                     # body font size on this page
    top = H / mm - 26
    xl, wl = 12, 112
    h_steps = [measure(wl, t, body, S) for _, t, body, _ in STEPS]
    y = top
    for (kind, t, body, mod), h in zip(STEPS, h_steps):
        box(c, xl, y - h, wl, h, t, body, mod, kind, sizes=(S,))
        if t[0] != "5":
            down_arrow(c, xl + wl / 2, y - h - 0.3, y - h - 4.3, GREY)
        y = y - h - 4.6
    y_end = y + 4.6
    # loops box on the right, same height as the five steps; items spread evenly
    xr = xl + wl + 6
    wr = W / mm - 12 - xr
    hl = top - y_end
    c.setFillColor(colors.HexColor("#fafafa")); c.setStrokeColor(colors.HexColor(NAVY)); c.setLineWidth(0.6)
    c.roundRect(xr * mm, y_end * mm, wr * mm, hl * mm, 1.6 * mm, stroke=1, fill=1)
    c.setFillColor(colors.HexColor(NAVY)); c.setFont("PW-B", 8.8)
    c.drawString((xr + 2) * mm, (top - 5.2) * mm, "Loops around steps 1-5")
    paras = []
    for k, v in LOOPS:
        p = _para(f"<font name='PW-B' color='{NAVY}'>{k}</font><br/>{v}", 7.4)
        _, ph = p.wrap((wr - 4) * mm, 50 * mm)
        paras.append((p, ph / mm))
    free = hl - 9 - 2 - sum(h for _, h in paras)
    gap = max(free / (len(paras) - 1), 1.5)
    yy = top - 9
    for p, h in paras:
        p.drawOn(c, (xr + 2) * mm, (yy - h) * mm)
        yy -= h + gap
    c.setStrokeColor(colors.HexColor(NAVY)); c.setLineWidth(0.8); c.setDash(2, 1.5)
    c.line((xl + wl + 0.8) * mm, (top - 2) * mm, (xr - 0.8) * mm, (top - 2) * mm)
    c.line((xl + wl + 0.8) * mm, (y_end + 2) * mm, (xr - 0.8) * mm, (y_end + 2) * mm)
    c.setDash()
    # inventory table
    ty = y_end - 8
    c.setFillColor(colors.HexColor(NAVY)); c.setFont("PW-B", 8.8); c.drawString(12 * mm, ty * mm, "Run inventory")
    ty -= 2
    row_h = 6.6
    for i, (k, v) in enumerate(INVENTORY):
        yb = ty - (i + 1) * row_h
        if i % 2 == 0:
            c.setFillColor(colors.HexColor("#f2f5f8"))
            c.rect(12 * mm, yb * mm, (W / mm - 24) * mm, row_h * mm, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#222222")); c.setFont("PW-B", 7.8); c.drawString(14 * mm, (yb + 2.2) * mm, k)
        p = _para(v, 7.8)
        p.wrap((W / mm - 24 - 44) * mm, 10 * mm)
        p.drawOn(c, 56 * mm, (yb + 1.8) * mm)
    # two explanation boxes
    bw = (W / mm - 24) / 2 - 1.5
    t1, b1 = ("Why several price models?",
              "Risk-neutral models price the options and keep comparisons fair (no free lunch from a forecast). Real-world "
              "models judge what can actually happen to FCX: crash frequency, fat tails, vol clustering. Results are shown "
              "in the historical bootstrap world; the technical report repeats the key numbers in all six models "
              "(robustness).")
    t2, b2 = ("What is reported vs assumed",
              "<b>Reported</b> = company filing (with page), <b>market</b> = data with timestamp, <b>derived</b> = "
              "arithmetic on both, <b>assumption</b> = our input (e.g. 2027 volume split, moly vol 35%, outage 8% a year, "
              "tariff 10%). Never merged: fcxhedge/facts.py and Appendix B of the technical report.")
    hb = max(measure(bw, t1, b1, 7.6, False), measure(bw, t2, b2, 7.6, False))
    yb = ty - len(INVENTORY) * row_h - 5 - hb
    box(c, 12, yb, bw, hb, t1, b1, "", "market", sizes=(7.6,))
    box(c, 12 + bw + 3, yb, bw, hb, t2, b2, "", "firm", sizes=(7.6,))


def build() -> str:
    _fonts()
    PDF.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(PDF), pagesize=A4)
    c.setTitle("FCX copper hedge - analysis pathway"); c.setAuthor("FCX case team")
    page1(c); c.showPage()
    page2(c); c.showPage()
    c.save()
    return str(PDF)


if __name__ == "__main__":
    print(build())

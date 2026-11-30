# Hedging copper at Freeport-McMoRan

Case study for *Financial Products and Modeling* (MoF 2026/27): corporate risk mapping and hedge design for
Freeport-McMoRan (NYSE: FCX), which does not hedge its copper production today.

**Question.** Which market risks could FCX hedge, which one should it hedge, how, at what cost, and is a hedged FCX
better off? Horizon: calendar 2027, decided in November 2026.

**Answer in short.**
- **Copper dominates.** It explains 89% of the variance of 2027 operating cash flow (OCF sd $3.3bn if only copper
  moves). Gold is the second hedgeable risk ($0.3bn); volume/outages and molybdenum are larger but not hedgeable
  in financial markets.
- **Hedge.** Monthly average-price puts for Jan-Dec 2027 struck at 80% of each month's forward ($5.06-5.32/lb) on
  50% of the secure volume:
  - 1,550 Mlbs in total: U.S. 700 Mlbs on COMEX, South America 550 and Indonesia 300 Mlbs on LME;
  - about 62,000 COMEX-contract equivalents, executed OTC;
  - premium $189m at mid, $200m with bid/ask.
- **Effect.** The 5% OCF quantile rises by $0.56bn, the 95% upside falls by only $0.15bn, and there are no margin calls.
- **Alternatives.** Swaps cut more variance but give up $2.3bn of upside, need up to $4bn of margin and lose $2.2bn
  in a Grasberg outage (wrong-way risk).
- **Verdict.** Hedging is positive but modest: FCX does not need it to survive 2027, but it protects the payout and
  the growth capex in a demand crash.

## Where to look

| Output | File |
|---|---|
| **Walkthrough notebook: every computation step by step, Parts 1–5, outputs saved (readable on GitHub)** | `notebooks/FCX_copper_hedge_walkthrough.ipynb` |
| Technical report, 24 pages: all analyses, tables and figures | `out/FCX_Copper_Hedge_Report.pdf` |
| 1.5-page summary | `out/FCX_Copper_Hedge_Summary.pdf` / `.docx` |
| Appendix: code and data | `out/FCX_Appendix_Code_and_Data.pdf` / `.docx` |
| Analysis pathway (2-page diagram: what runs, how, how often) | `out/FCX_Analysis_Pathway.pdf` |
| Every result table (one sheet per table) | `out/FCX_hedge_tables.xlsx` |
| All figures as editable Excel charts (data + native chart per sheet) | `out/FCX_charts.xlsx` |
| Copper and gold sensitivity of 2027 revenue, EBITDA, OCF (1 page; chart; Excel) | `out/FCX_Sensitivity_Copper_Gold.pdf` / `.xlsx`, `out/figs/19_sensitivity.png` |
| Sensitivity chart options (heat matrix, price lines, hedged vs unhedged, waterfall, tornado, regions, elasticity, iso-OCF) | `out/FCX_Sensitivity_Options.pdf`, `out/figs/sens/` |
| Figures | `out/figs/`, `out/figs_short/` |
| Inputs with status (reported / market / derived / assumption) and source page | `fcxhedge/facts.py` |
| Data files and sources | `data/README.md` |

## Code map

| File | What it computes |
|---|---|
| `fcxhedge/facts.py` | register of every input: reported (10-K, Q3-2026 release and call, with page), market, derived, assumption |
| `fcxhedge/market.py` | IB futures and options, Black-76 implied vols from settlements, SABR smile per expiry, US Treasury curve (Nelson-Siegel-Svensson fit), COMEX-LME basis, price history |
| `fcxhedge/exposure.py` | 2027 volumes by segment and month, price reference (COMEX/LME), ownership, hedge bases (total = gross, attributable = net of minorities, secure) |
| `fcxhedge/prices.py` | six joint price models: market, market + smile, GBM, EWMA, GARCH(1,1)-t, block bootstrap; with gold, WTI, FX, molybdenum, basis, volumes and Grasberg outages |
| `fcxhedge/firm.py` | 2027 cash-flow and balance-sheet model calibrated to management guidance: EBITDA, OCF, available cash flow, payout, net debt |
| `fcxhedge/hedges.py` | swaps, futures, puts, put spread, collars, seagull: risk-neutral prices of average-price options, payoffs, bid/ask, variation margin, collateral |
| `fcxhedge/scenarios.py` | 13 event replays and stress tests: 2008, 2011, 2015, COVID, 2022, Grasberg outage, Indonesia, Peru, tariffs, perfect storm, rally |
| `fcxhedge/credit.py` | FCX bonds one by one: YTM, Z-spread, DV01/CS01, rate and spread shocks, refinancing, Merton model |
| `fcxhedge/peers.py` | peer betas to copper, leverage, disclosed hedging policies |
| `fcxhedge/backtest.py` | annual and layered hedge programmes 2002-2026 (what if FCX had hedged) |
| `fcxhedge/analysis.py` | runs everything: risk attribution, strategy x ratio grid, minimum-variance ratio, balance sheet, deadweight value; writes the result tables |
| `fcxhedge/tools.py` | SABR fit (pysabr), Breeden-Litzenberger density, model-free moments (qmoms), curve and bond analytics (FinancePy) |
| `fcxhedge/charts.py`, `report.py`, `short.py`, `appendix.py`, `pathway.py` | figures, technical report, summary, appendix, pathway diagram |
| `scripts/` | data pulls: Interactive Brokers (read-only), US Treasury, Yahoo; PDF artefact check |
| `tests/` | 12 automated checks |

## Reproduce

```bash
pip install -r requirements.txt          # Python 3.11, pinned versions
python scripts/pull_public.py            # US Treasury curve, Yahoo history
python scripts/pull_ib.py                # IB futures, options, bonds (read-only, needs a running IB Gateway)
python scripts/pull_ib_bondhist.py       # FCX bond yield history
python run.py                            # full run, about 6 minutes, fixed seeds
python run.py --render                   # only redraw figures and the report from out/results.pkl
jupyter lab notebooks/FCX_copper_hedge_walkthrough.ipynb   # walkthrough of all steps (pip install jupyterlab)
python run.py --short                    # also build the summary (PDF export needs Microsoft Word on Windows)
python -m fcxhedge.appendix              # appendix (Word + PDF)
python -m fcxhedge.pathway               # analysis pathway (PDF)
python -m fcxhedge.excel_charts          # all figures as native Excel charts
python -m fcxhedge.sensitivity           # copper/gold sensitivity page and chart
python -m fcxhedge.sens_gallery          # eight sensitivity chart options (PDF + PNGs)
pytest                                   # 12 checks
```

The full run uses 20,000 joint paths per price model and 60,000 risk-neutral paths for option pricing. Market data are
as of the COMEX settlement of 11 Nov 2026. The LME series was copied from the Westmetall tables (see
`data/README.md`). Market data from Interactive Brokers, Westmetall and Yahoo are not in the repository because their
terms do not allow redistribution; all derived tables are in `out/FCX_hedge_tables.xlsx`.

## Checks

`pytest` runs two groups of tests:

- **Building blocks against closed-form results:**
  - Black-76 put-call parity and implied-vol inversion;
  - curve shifts and discount factors;
  - Z-spread, DV01 and CS01 of a bond on a flat curve;
  - the Breeden-Litzenberger density of a flat smile is lognormal;
  - the model-free variance of a flat smile.
- **The report's claims, read from the stored result tables:**
  - the model matches management's EBITDA/OCF guidance within 3%;
  - all price models are driftless;
  - put premia fall with the strike, and collars cost zero;
  - copper is the dominant risk;
  - swaps cut more variance but give up more upside and need margin;
  - swaps lose in a Grasberg outage, while puts lose at most their premium.

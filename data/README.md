# Data

Market data as of the COMEX settlement of **11 Nov 2026** (pulled 12 Nov 2026). Files from Interactive Brokers,
Westmetall and Yahoo are **not in this repository** because their terms do not allow redistribution. The scripts in
`scripts/` pull them again, so the repository contains everything needed to rebuild them. All derived tables are in
`out/FCX_hedge_tables.xlsx`.

## Market data

| File | Content | Source | Pulled with | Used in |
|---|---|---|---|---|
| `ib/futures_HG.csv` | COMEX copper futures, all listed months: settlement, bid/ask, volume, open interest | Interactive Brokers API (read-only, delayed) | `scripts/pull_ib.py fut` | `market.futures`, forward curve, liquidity |
| `ib/futures_GC.csv`, `ib/futures_CL.csv` | COMEX gold and NYMEX WTI futures | IB | `pull_ib.py fut` | gold/WTI forwards |
| `ib/options_HG.csv` | 774 COMEX copper options (HXE), 20 expiries: settlements, quotes, IB model IV | IB | `pull_ib.py opt` | implied vols, SABR smile, option pricing |
| `ib/options_GC.csv` | COMEX gold options (OG) | IB | `pull_ib.py opt` | gold implied vol |
| `ib/hist_*.csv` | daily continuous-futures history | IB | `pull_ib.py hist` | cross-check of Yahoo history |
| `ib/stock_iv_FCX.csv`, `stock_hv_FCX.csv`, `stock_px_FCX.csv` | FCX 30-day implied/historical vol and price, 10 years | IB | `pull_ib.py stock` | Merton model |
| `ib/bonds_FCX.csv` | FCX/FMC and First Quantum bonds with delayed quotes | IB | `pull_ib.py bonds` | Z-spreads, DV01/CS01 |
| `ib/bond_hist_FCX.csv` | FCX bond bid yields, Apr-Nov 2026 | IB | `scripts/pull_ib_bondhist.py` | spread history |
| `public/ust_par_curve.csv` | US Treasury daily par yield curve 2000-2026 | U.S. Department of the Treasury, home.treasury.gov (public domain) | `scripts/pull_public.py` | discounting, NSS curve, backtest |
| `public/lme_copper_daily.csv` | LME copper cash, 3-month and stocks, daily 2008-2026 | Westmetall market data tables (westmetall.com/en/markdaten.php) | copied from the yearly tables | COMEX-LME basis |
| `public/yahoo_close.csv` | COMEX copper/gold/WTI continuous, FX (IDR, PEN, CLP, AUD, EUR), FCX and 13 peers, 2000-2026 | Yahoo Finance via yfinance | `pull_public.py` | price models, bootstrap, peers, backtest |
| `public/yahoo_fx_peers.csv`, `public/peer_info.csv` | FX for peer currencies; peer balance-sheet items | Yahoo Finance | `pull_public.py` | peer statistics |

FRED (BBB/HY option-adjusted spreads) was not reachable from our machine, so credit-spread shocks are scenario inputs
(`pull_public.py --fred` would fetch them).

## Company and peer sources

| Item | Source |
|---|---|
| FCX 10-K FY2025 (PDF page numbers are cited in `fcxhedge/facts.py`) | SEC EDGAR / fcx.com |
| FCX Annual Report 2025 | fcx.com |
| FCX Q3-2026 earnings release, 27 Oct 2026 | fcx.com |
| FCX Q3-2026 earnings call | https://www.fool.com/earnings/call-transcripts/2026/10/27/freeport-mcmoran-fcx-q3-2026-earnings-call-transcript/ ; https://in.investing.com/news/stock-market-news/earnings-call-transcript-freeportmcmoran-tops-q3-2026-estimates-as-copper-outlook-brightens-93CH-5657720 |
| First Quantum: hedging programme | https://www.first-quantum.com/news/first-quantum-minerals-reports-second-quarter-2026-results/ ; https://www.first-quantum.com/wp-content/uploads/2026/04/NR-26-12-Q1-2026-FQM-News-Release-1.pdf |
| KGHM: hedging result H1-2026 | https://kghm.com/sites/default/files/KGHM%20Investor%20chat_21_August%202026_0.pdf |
| Lundin Mining: gold collars | https://www.miningweekly.com/article/lundin-mining-expects-gold-collar-contract-losses-of-12m-in-q2-2026-07-17 |
| July 2025 COMEX tariff collapse (event scenario) | https://www.spglobal.com/energy/en/news-research/latest-news/metals/073125-trump-tariff-bursts-copper-bubble-nixing-big-incentive-for-us-smelters-mines ; https://www.skillings.net/copper-price-collapse-trump-tariff/ |

The hedging policies of the other peers are marked "not verified" in `fcxhedge/peers.py` and in the report.

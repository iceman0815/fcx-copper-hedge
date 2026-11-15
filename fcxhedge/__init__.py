"""FCX copper-hedge case (Financial Products and Modeling, MoF 2026/27).

Modules
  facts      reported facts + assumption register (every number with source and status)
  market     market data (IB futures/options, LME, UST curve, history) and vol surface
  exposure   2027 volume pathway by segment / month, price basis, ownership
  prices     joint price scenario generators (several competing approaches)
  firm       FCX 2027 cash-flow and balance-sheet model (calibrated to guidance)
  hedges     hedge instruments, pricing, payoffs, margin/liquidity
  scenarios  concentration-risk event library and deterministic stress tests
  credit     UST curve, bond analytics (DV01/CS01), spread history, Merton cross-check
  peers      peer statistics and hedging policies
  backtest   'what if FCX had hedged' 2001-2026 (illustrative)
  tools      SABR smile, risk-neutral density, qmoms moments, NSS curve, bond analytics
  analysis   runs everything and stores out/results.pkl + out/FCX_hedge_tables.xlsx
  charts, report, short   figures, full PDF report, short summary (Word/PDF)
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # repository root
DATA = ROOT / "data"
OUT = ROOT / "out"

"""Peers: who hedges copper, why, and does it show? (equity copper beta, leverage, credit).

Hedging policies are taken from company disclosures found on 12 Nov 2026 (sources listed) - where only a
secondary/unverified source exists the row says so. Market statistics are computed from Yahoo data in USD.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import market as mk

PEERS = {  # ticker: (name, currency of quote, hedging policy, status/source)
    "FCX": ("Freeport-McMoRan", "USD", "No production price hedging; only fixed-price-customer swaps and QP hedges",
            "10-K FY2025 Note 12 (reported)"),
    "FM.TO": ("First Quantum Minerals", "CAD",
              "Hedged ~40% of copper output with unmargined zero-cost collars (2024-2025, while Cobre Panama was shut and "
              "leverage high); programme concluded in 2026 -> 'once again fully exposed'",
              "FQM Q4-2025 / Q1-2026 / Q2-2026 releases (first-quantum.com)"),
    "KGH.WA": ("KGHM Polska Miedz", "PLN",
               "'Stable hedging policy' (copper, silver, USD/PLN; options structures); hedging cut H1-2026 revenue by "
               "PLN 888m in the rising market", "KGHM investor chat Aug-2026 (kghm.com)"),
    "LUN.TO": ("Lundin Mining", "CAD", "Gold collars; expected collar losses of $12m in Q2-2026",
               "Mining Weekly 17-Jul-2026 (secondary)"),
    "ANTO.L": ("Antofagasta", "GBP", "Essentially unhedged on copper (spot exposure)", "secondary source, unverified"),
    "SCCO": ("Southern Copper", "USD", "No copper price hedging (low cost, low leverage)", "general knowledge, not verified"),
    "TECK": ("Teck Resources", "USD", "Not hedged on production; QP/derivative positions only", "general knowledge, not verified"),
    "BHP": ("BHP", "USD", "Diversified; does not hedge commodity prices", "general knowledge, not verified"),
    "RIO": ("Rio Tinto", "USD", "Diversified; does not hedge commodity prices", "general knowledge, not verified"),
    "GLEN.L": ("Glencore", "GBP", "Marketing arm hedges physical flows; industrial output unhedged", "general knowledge, not verified"),
    "HBM": ("Hudbay Minerals", "USD", "Has used copper/gold collars and forwards around project financing", "general knowledge, not verified"),
    "CS.TO": ("Capstone Copper", "CAD", "Partial hedging of higher-cost production (collars) reported", "secondary source, unverified"),
    "IVN.TO": ("Ivanhoe Mines", "CAD", "Development-stage cash flows; no disclosed price hedge found", "not verified"),
    "ERO.TO": ("Ero Copper", "CAD", "Has used zero-cost collars on copper", "general knowledge, not verified"),
}


def _usd_prices() -> pd.DataFrame:
    y = pd.read_csv(mk.PUB / "yahoo_close.csv", index_col=0, parse_dates=True)
    fx = pd.read_csv(mk.PUB / "yahoo_fx_peers.csv", index_col=0, parse_dates=True)
    fx.index = pd.to_datetime(fx.index).normalize()
    y.index = pd.to_datetime(y.index).normalize()
    y = y[~y.index.duplicated(keep="last")]
    fx = fx[~fx.index.duplicated(keep="last")].reindex(y.index).ffill()
    out = {}
    for tk, (_, ccy, *_r) in PEERS.items():
        if tk not in y:
            continue
        p = y[tk]
        if ccy == "CAD":
            p = p / fx["usd_cad"]
        elif ccy == "GBP":
            p = p / 100 * fx["gbp_usd"]            # GBp -> GBP -> USD
        elif ccy == "PLN":
            p = p / fx["usd_pln"]
        out[tk] = p
    out["COMEX"] = y["copper_comex"]
    out["SPY"] = y["spy"]
    return pd.DataFrame(out)


def stats(start: str = "2021-11-12") -> pd.DataFrame:
    px = _usd_prices().loc[start:]
    w = np.log(px.resample("W-FRI").last()).diff().dropna(how="all")
    info = pd.read_csv(mk.PUB / "peer_info.csv").set_index("ticker")
    rows = []
    for tk in PEERS:
        if tk not in w:
            continue
        d = w[[tk, "COMEX", "SPY"]].dropna()
        X = np.column_stack([np.ones(len(d)), d["COMEX"].values, d["SPY"].values])
        b = np.linalg.lstsq(X, d[tk].values, rcond=None)[0]
        beta_cu_only = np.cov(d[tk], d["COMEX"])[0, 1] / d["COMEX"].var()
        r2 = np.corrcoef(d[tk], d["COMEX"])[0, 1] ** 2
        down = d[d["COMEX"] < -0.02]
        beta_down = np.cov(down[tk], down["COMEX"])[0, 1] / down["COMEX"].var() if len(down) > 10 else np.nan
        i = info.loc[tk] if tk in info.index else None
        nd = (i["totalDebt"] - i["totalCash"]) if i is not None else np.nan
        nd_e = nd / i["ebitda"] if i is not None and i["ebitda"] else np.nan
        name, ccy, policy, src = PEERS[tk]
        rows.append({"ticker": tk, "company": name, "beta_copper": beta_cu_only, "beta_copper_ctrl_spy": b[1],
                     "beta_spy": b[2], "r2_copper": r2, "beta_down": beta_down,
                     "vol_ann": float(d[tk].std() * math.sqrt(52)), "corr_fcx": float(w[[tk, "FCX"]].dropna().corr().iloc[0, 1]),
                     "nd_ebitda": nd_e, "market_cap_bn": (i["marketCap"] / 1e9 if i is not None else np.nan),
                     "hedging_policy": policy, "policy_source": src})
    return pd.DataFrame(rows)


def rolling_beta(tk: str = "FM.TO", window: int = 52) -> pd.DataFrame:
    px = _usd_prices()
    w = np.log(px.resample("W-FRI").last()).diff()
    d = w[[tk, "COMEX"]].dropna().loc["2019-01-01":]
    cov = d[tk].rolling(window).cov(d["COMEX"])
    var = d["COMEX"].rolling(window).var()
    out = pd.DataFrame({"beta": cov / var})
    out["fcx_beta"] = (w[["FCX", "COMEX"]].dropna()["FCX"].rolling(window).cov(w["COMEX"]) / var).reindex(out.index)
    return out.dropna()


def fqm_bonds() -> pd.DataFrame:
    b = pd.read_csv(mk.IB / "bonds_FCX.csv")
    b = b[b["desc"].str.startswith("FMCN") & b["bid"].notna()].copy()
    b["mid"] = (b["bid"] + b["ask"]) / 2
    return b[["desc", "bid", "ask", "mid"]].drop_duplicates("desc")

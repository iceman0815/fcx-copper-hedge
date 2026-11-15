"""Public data for the FCX case (no keys, no personal data in requests).

FRED (St. Louis Fed, CSV endpoint): US Treasury constant-maturity curve, SOFR, ICE BofA BBB / HY OAS,
IMF/World Bank monthly copper price (since 1990), WTI.
Yahoo Finance: continuous COMEX copper/gold/WTI (2000+), FX (IDR, PEN, CLP, AUD, EUR), FCX and peers.
Writes data/public/*.csv
"""
from __future__ import annotations

import datetime as dt
import io
import time
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

OUT = Path(__file__).resolve().parents[1] / "data" / "public"
OUT.mkdir(parents=True, exist_ok=True)

FRED = {
    # Treasury constant maturity (percent)
    "DGS1MO": "ust_1m", "DGS3MO": "ust_3m", "DGS6MO": "ust_6m", "DGS1": "ust_1y", "DGS2": "ust_2y",
    "DGS3": "ust_3y", "DGS5": "ust_5y", "DGS7": "ust_7y", "DGS10": "ust_10y", "DGS20": "ust_20y", "DGS30": "ust_30y",
    "SOFR": "sofr",
    "BAMLC0A4CBBB": "oas_bbb", "BAMLH0A0HYM2": "oas_hy", "BAMLC0A0CM": "oas_ig",
    "PCOPPUSDM": "copper_monthly_usd_t",   # IMF global copper price, USD per metric ton, monthly
    "PGOLDUSDM": "gold_monthly",             # may not exist -> skipped
    "DCOILWTICO": "wti",
}

YAHOO = {
    "HG=F": "copper_comex", "GC=F": "gold_comex", "CL=F": "wti_front", "SI=F": "silver",
    "IDR=X": "usd_idr", "PEN=X": "usd_pen", "CLP=X": "usd_clp", "AUDUSD=X": "aud_usd", "EURUSD=X": "eur_usd",
    "DX-Y.NYB": "dxy", "^VIX": "vix", "SPY": "spy", "COPX": "copx",
    # FCX and copper peers (equity)
    "FCX": "FCX", "SCCO": "SCCO", "TECK": "TECK", "BHP": "BHP", "RIO": "RIO", "FM.TO": "FM.TO",
    "ANTO.L": "ANTO.L", "GLEN.L": "GLEN.L", "KGH.WA": "KGH.WA", "LUN.TO": "LUN.TO", "HBM": "HBM",
    "CS.TO": "CS.TO", "IVN.TO": "IVN.TO", "ERO.TO": "ERO.TO", "NEM": "NEM",
}


def fred(series: str) -> pd.Series | None:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=40, headers={"User-Agent": "research-script"})
            if r.status_code != 200 or "DATE" not in r.text[:200].upper():
                return None
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = ["date", series]
            df["date"] = pd.to_datetime(df["date"])
            s = pd.to_numeric(df[series], errors="coerce").dropna()
            s.index = df.loc[s.index, "date"]
            return s
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return None


def treasury_curve(years=range(2000, dt.date.today().year + 1)) -> pd.DataFrame:
    """US Treasury daily par yield curve (home.treasury.gov CSV, one file per year)."""
    frames = []
    for y in years:
        url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
               f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0 research"})
            if r.status_code == 200 and r.text.startswith("Date"):
                frames.append(pd.read_csv(io.StringIO(r.text)))
        except Exception:  # noqa: BLE001
            pass
    df = pd.concat(frames, ignore_index=True)
    df["Date"] = pd.to_datetime(df["Date"])
    return df.set_index("Date").sort_index()


def main() -> None:
    log = []
    try:
        ust = treasury_curve()
        ust.to_csv(OUT / "ust_par_curve.csv")
        log.append(f"Treasury par curve: {len(ust)} days {ust.index.min():%Y-%m-%d}..{ust.index.max():%Y-%m-%d}")
    except Exception as e:  # noqa: BLE001
        log.append(f"Treasury par curve: {type(e).__name__}")
    fr = {}
    if "--fred" in __import__("sys").argv:        # FRED timed out from this machine (12.11.2026) -> optional
        for sid, name in FRED.items():
            s = fred(sid)
            log.append(f"FRED {sid}: {'n/a' if s is None else f'{len(s)} obs'}")
            if s is not None:
                fr[name] = s
    if fr:
        pd.DataFrame(fr).to_csv(OUT / "fred.csv")
    closes = {}
    for tk, name in YAHOO.items():
        try:
            h = yf.Ticker(tk).history(start="1995-01-01", auto_adjust=True)
            if len(h):
                h.index = h.index.tz_localize(None) if h.index.tz is not None else h.index
                closes[name] = h["Close"]
                if name in ("copper_comex", "gold_comex", "FCX"):
                    h.to_csv(OUT / f"yahoo_{name}_ohlc.csv")
            log.append(f"Yahoo {tk}: {len(h)} rows {h.index.min():%Y-%m-%d}..{h.index.max():%Y-%m-%d}" if len(h) else f"Yahoo {tk}: empty")
        except Exception as e:  # noqa: BLE001
            log.append(f"Yahoo {tk}: {type(e).__name__}")
    pd.DataFrame(closes).sort_index().to_csv(OUT / "yahoo_close.csv")
    # company info for peers (market cap, debt) - best effort
    info_rows = []
    for tk in ["FCX", "SCCO", "TECK", "BHP", "RIO", "FM.TO", "ANTO.L", "GLEN.L", "KGH.WA", "LUN.TO", "HBM", "CS.TO",
               "IVN.TO", "ERO.TO"]:
        try:
            i = yf.Ticker(tk).info
            info_rows.append({"ticker": tk, "name": i.get("longName"), "currency": i.get("currency"),
                              "financialCurrency": i.get("financialCurrency"), "marketCap": i.get("marketCap"),
                              "enterpriseValue": i.get("enterpriseValue"), "totalDebt": i.get("totalDebt"),
                              "totalCash": i.get("totalCash"), "ebitda": i.get("ebitda"),
                              "operatingCashflow": i.get("operatingCashflow"), "beta": i.get("beta"),
                              "industry": i.get("industry"), "country": i.get("country")})
        except Exception as e:  # noqa: BLE001
            info_rows.append({"ticker": tk, "error": type(e).__name__})
    pd.DataFrame(info_rows).to_csv(OUT / "peer_info.csv", index=False)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    (OUT / "pull_log.txt").write_text(f"pulled {stamp}\n" + "\n".join(log), encoding="utf-8")
    print("\n".join(log))


if __name__ == "__main__":
    main()

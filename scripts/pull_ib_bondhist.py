"""Daily price history of FCX (and First Quantum) bonds at IB - for credit-spread history. Read-only."""
import datetime as dt
from pathlib import Path

import pandas as pd
from ib_async import IB, Contract, util

OUT = Path(__file__).resolve().parents[1] / "data" / "ib"
bonds = pd.read_csv(OUT / "bonds_FCX.csv")
quoted = bonds[bonds["bid"].notna()].copy()

ib = IB()
ib.connect("127.0.0.1", 4002, clientId=73, readonly=True, timeout=15)
ib.reqMarketDataType(3)
frames = []
for _, b in quoted.iterrows():
    c = Contract(conId=int(b["conId"]), exchange="SMART")
    ib.qualifyContracts(c)
    for what in ("YIELD_BID",):
        try:
            bars = ib.reqHistoricalData(c, endDateTime="", durationStr="10 Y", barSizeSetting="1 day",
                                        whatToShow=what, useRTH=True, formatDate=1, timeout=40)
        except Exception as e:  # noqa: BLE001
            print(b["desc"], what, type(e).__name__)
            continue
        df = util.df(bars)
        if df is None or not len(df):
            print(b["desc"], what, "no data", flush=True)
            continue
        df["desc"], df["conId"], df["what"] = b["desc"], int(b["conId"]), what
        frames.append(df[["date", "open", "high", "low", "close", "desc", "conId", "what"]])
        pd.concat(frames).to_csv(OUT / "bond_hist_FCX.csv", index=False)
        print(b["desc"], what, len(df), df["date"].min(), df["date"].max(), flush=True)
if frames:
    pd.concat(frames).to_csv(OUT / "bond_hist_FCX.csv", index=False)
ib.disconnect()

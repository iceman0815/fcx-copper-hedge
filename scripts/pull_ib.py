"""Pull market data for the FCX copper-hedge case from Interactive Brokers (read-only, delayed data, no orders).

Writes CSVs to data/ib/ with a timestamp column:
  futures_<SYM>.csv   all listed months: close/bid/ask/last/volume/open interest
  options_<SYM>.csv   options on futures (standard monthly class) around the money: quotes + IB model IV
  hist_<SYM>.csv      daily history of the continuous future (as far back as IB serves)
  stock_iv_FCX.csv    FCX 30-day implied vol history (equity), and price history
  bonds_FCX.csv       FCX/PTFI/FMC bonds found at IB with delayed quotes

Usage: python scripts/pull_ib.py [what ...]   (what: fut opt hist stock bonds; default all)
"""
from __future__ import annotations

import datetime as dt
import math
import sys
from pathlib import Path

import pandas as pd
from ib_async import IB, Bond, Contract, ContFuture, Future, FuturesOption, Stock, util

OUT = Path(__file__).resolve().parents[1] / "data" / "ib"
OUT.mkdir(parents=True, exist_ok=True)
NOW = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

FUTS = {  # symbol: (exchange, option trading class, strike step to sample, moneyness band)
    "HG": ("COMEX", "HXE", 0.20, (0.60, 1.50)),
    "GC": ("COMEX", "OG", 100.0, (0.80, 1.25)),
    "CL": ("NYMEX", "LO", 2.5, (0.55, 1.60)),
}


def num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(x) or abs(x) > 1e300 or x == -1) else x


def connect() -> IB:
    ib = IB()
    ib.connect("127.0.0.1", 4002, clientId=73, readonly=True, timeout=15)
    ib.reqMarketDataType(3)
    return ib


def snapshot(ib: IB, contracts: list, ticks: str = "", wait: float = 6.0, batch: int = 45) -> list[dict]:
    rows = []
    for i in range(0, len(contracts), batch):
        part = contracts[i:i + batch]
        tk = [ib.reqMktData(c, ticks, False, False) for c in part]
        ib.sleep(wait)
        for c, t in zip(part, tk):
            g = t.modelGreeks
            rows.append({"local": c.localSymbol, "conId": c.conId, "expiry": c.lastTradeDateOrContractMonth,
                         "strike": getattr(c, "strike", None) or None, "right": getattr(c, "right", "") or "",
                         "bid": num(t.bid), "ask": num(t.ask), "last": num(t.last), "close": num(t.close),
                         "volume": num(t.volume), "oi": num(getattr(t, "futuresOpenInterest", None)),
                         "model_iv": None if g is None else num(g.impliedVol),
                         "model_delta": None if g is None else num(g.delta),
                         "und_price": None if g is None else num(g.undPrice),
                         "mdt": t.marketDataType, "asof": NOW})
            ib.cancelMktData(c)
        print(f"  snapshot {i + len(part)}/{len(contracts)}", flush=True)
    return rows


def futures(ib: IB, sym: str) -> pd.DataFrame:
    exch = FUTS[sym][0]
    det = ib.reqContractDetails(Future(sym, exchange=exch, currency="USD"))
    det = sorted(det, key=lambda d: d.contract.lastTradeDateOrContractMonth)
    cons = [d.contract for d in det if d.contract.lastTradeDateOrContractMonth <= "20291231"]
    rows = snapshot(ib, cons, "588")
    df = pd.DataFrame(rows)
    df["multiplier"] = [float(c.multiplier) for c in cons]
    df["trading_class"] = [c.tradingClass for c in cons]
    df.to_csv(OUT / f"futures_{sym}.csv", index=False)
    print(sym, "futures", len(df), flush=True)
    return df


def options(ib: IB, sym: str, curve: pd.DataFrame, max_underlyings: int = 9) -> pd.DataFrame:
    exch, tclass, step, (lo, hi) = FUTS[sym]
    rows, done = [], set()
    path = OUT / f"options_{sym}.csv"
    if path.exists() and "--resume" in sys.argv:          # keep expiries already pulled, fetch only the rest
        old = pd.read_csv(path)
        rows = old.to_dict("records")
        done = {str(int(e)) for e in old["expiry"].unique()}
        print(f" resume {sym}: {len(rows)} rows, expiries done {sorted(done)}", flush=True)
    # underlyings with options of the standard class (quarterly/listed cycle)
    for _, u in curve.iterrows():
        if len({r["und_local"] for r in rows}) >= max_underlyings:
            break
        if str(u["expiry"]) < dt.date.today().strftime("%Y%m%d"):
            continue
        params = [p for p in ib.reqSecDefOptParams(sym, exch, "FUT", int(u["conId"])) if p.tradingClass == tclass]
        if not params:
            continue
        p = params[0]
        F = u["close"] or u["last"] or ((u["bid"] or 0) + (u["ask"] or 0)) / 2
        if not F:
            continue
        strikes = sorted(k for k in p.strikes if lo * F <= k <= hi * F and abs(k / step - round(k / step)) < 1e-6)
        for e in sorted(p.expirations):
            if e in done:
                continue
            cons = [FuturesOption(sym, e, k, r, exchange=exch, currency="USD", tradingClass=tclass,
                                  multiplier=p.multiplier) for k in strikes for r in ("P", "C")]
            q = []
            for i in range(0, len(cons), 50):
                q += [c for c in ib.qualifyContracts(*cons[i:i + 50]) if c is not None and getattr(c, "conId", 0)]
            print(f" {sym} {u['local']} exp {e}: {len(q)} options", flush=True)
            for r in snapshot(ib, q, "106", wait=7.0):
                r.update({"und_local": u["local"], "und_conId": int(u["conId"]), "und_close": F,
                          "multiplier": float(p.multiplier), "trading_class": tclass})
                rows.append(r)
            pd.DataFrame(rows).to_csv(OUT / f"options_{sym}.csv", index=False)
    df = pd.DataFrame(rows)
    print(sym, "options", len(df), flush=True)
    return df


def hist(ib: IB, sym: str) -> None:
    exch = FUTS[sym][0]
    cf = ContFuture(sym, exchange=exch, currency="USD")
    ib.qualifyContracts(cf)
    frames = []
    for what in ("TRADES",):
        bars = ib.reqHistoricalData(cf, endDateTime="", durationStr="20 Y", barSizeSetting="1 day",
                                    whatToShow=what, useRTH=False, formatDate=1, timeout=120)
        df = util.df(bars)
        if df is not None and len(df):
            df["what"] = what
            frames.append(df)
    if frames:
        out = pd.concat(frames)
        out["asof"] = NOW
        out.to_csv(OUT / f"hist_{sym}.csv", index=False)
        print(sym, "hist", len(out), out["date"].min(), out["date"].max(), flush=True)


def stock(ib: IB, sym: str = "FCX") -> None:
    s = Stock(sym, "SMART", "USD", primaryExchange="NYSE")
    ib.qualifyContracts(s)
    for what, name in (("OPTION_IMPLIED_VOLATILITY", "iv"), ("HISTORICAL_VOLATILITY", "hv"), ("TRADES", "px")):
        bars = ib.reqHistoricalData(s, endDateTime="", durationStr="10 Y", barSizeSetting="1 day",
                                    whatToShow=what, useRTH=True, formatDate=1, timeout=120)
        df = util.df(bars)
        if df is not None and len(df):
            df["asof"] = NOW
            df.to_csv(OUT / f"stock_{name}_{sym}.csv", index=False)
            print(sym, name, len(df), df["date"].min(), df["date"].max(), flush=True)


def bonds(ib: IB) -> None:
    found = []
    for issuer in ("FCX", "FRPTIJ", "PTFRI", "FMCN", "FREEPORT"):
        try:
            det = ib.reqContractDetails(Contract(secType="BOND", symbol=issuer, currency="USD", exchange="SMART"))
        except Exception as e:  # noqa: BLE001
            print("bond search", issuer, type(e).__name__, e)
            continue
        print("bond search", issuer, len(det), flush=True)
        for d in det:
            found.append((d.contract, d))
    if not found:
        return
    rows = snapshot(ib, [c for c, _ in found], "", wait=8.0)
    for r, (c, d) in zip(rows, found):
        r.update({"desc": d.descAppend or d.longName, "coupon": d.coupon, "maturity": d.maturity,
                  "cusip": d.cusip, "issue_date": d.issueDate, "ratings": d.ratings, "callable": d.callable,
                  "bond_type": d.bondType})
    pd.DataFrame(rows).to_csv(OUT / "bonds_FCX.csv", index=False)
    print("bonds", len(rows))


if __name__ == "__main__":
    what = {a for a in sys.argv[1:] if not a.startswith("--")} or {"fut", "opt", "hist", "stock", "bonds"}
    ib = connect()
    try:
        curves = {}
        if "fut" in what or "opt" in what:
            for s in FUTS:
                curves[s] = futures(ib, s)
        if "opt" in what:
            options(ib, "HG", curves["HG"], max_underlyings=9)
            options(ib, "GC", curves["GC"], max_underlyings=2)
        if "hist" in what:
            for s in FUTS:
                try:
                    hist(ib, s)
                except Exception as e:  # noqa: BLE001
                    print("hist", s, type(e).__name__, e, flush=True)
        if "stock" in what:
            stock(ib, "FCX")
        if "bonds" in what:
            bonds(ib)
    finally:
        ib.disconnect()

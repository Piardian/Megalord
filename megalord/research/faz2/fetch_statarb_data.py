"""Faz 2 - Stat-Arb Binance Futures 1H/4H klines & 8h funding cekimi -> MegalordProject/data_cache/statarb."""
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\statarb")
OUT.mkdir(parents=True, exist_ok=True)
SYMS = ["AAVEUSDT", "UNIUSDT", "ARBUSDT", "OPUSDT", "NEARUSDT", "SOLUSDT"]


def fetch_klines(symbol: str, interval: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    url = "https://fapi.binance.com/fapi/v1/klines"
    rows = []
    cur = start_ms
    while cur < end_ms:
        r = requests.get(url, params={"symbol": symbol, "interval": interval, "startTime": cur, "endTime": end_ms, "limit": 1500}, timeout=15)
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        rows.extend(data)
        last_t = int(data[-1][0])
        if last_t <= cur:
            break
        cur = last_t + 1
        time.sleep(0.03)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "quote_vol", "trades", "taker_buy_base", "taker_buy_quote", "ignore"
    ])
    df["open_time"] = df["open_time"].astype("int64")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df = df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    return df[["open_time", "open", "high", "low", "close", "volume"]]


def fetch_funding(symbol: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    url = "https://fapi.binance.com/fapi/v1/fundingRate"
    rows = []
    cur = start_ms
    while cur < end_ms:
        r = requests.get(url, params={"symbol": symbol, "startTime": cur, "endTime": end_ms, "limit": 1000}, timeout=15)
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        rows.extend(data)
        last_t = int(data[-1]["fundingTime"])
        if last_t <= cur:
            break
        cur = last_t + 1
        time.sleep(0.03)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["fundingTime"] = df["fundingTime"].astype("int64")
    df["fundingRate"] = df["fundingRate"].astype(float)
    df = df.drop_duplicates("fundingTime").sort_values("fundingTime").reset_index(drop=True)
    return df[["fundingTime", "fundingRate"]]


def main():
    s_ms = int(datetime(2021, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    e_ms = int(datetime(2024, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    for sym in SYMS:
        for tf in ["1h", "4h"]:
            out_p = OUT / f"{sym}_{tf}.parquet"
            if out_p.exists():
                continue
            df = fetch_klines(sym, tf, s_ms, e_ms)
            df.to_parquet(out_p, index=False)
            t0 = pd.to_datetime(df["open_time"].iloc[0], unit="ms", utc=True)
            t1 = pd.to_datetime(df["open_time"].iloc[-1], unit="ms", utc=True)
            print(f"{sym:10s} {tf}: {len(df):6d} bars | {t0} -> {t1}")
            time.sleep(0.3)
        fund_p = OUT / f"{sym}_funding_8h.parquet"
        if not fund_p.exists():
            fdf = fetch_funding(sym, s_ms, e_ms)
            fdf.to_parquet(fund_p, index=False)
            print(f"{sym:10s} 8h_fund: {len(fdf):5d} rows")
            time.sleep(0.3)


if __name__ == "__main__":
    main()

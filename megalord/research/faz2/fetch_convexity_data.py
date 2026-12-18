"""Faz 2 - Convexity_v2 D1 & 8h funding cekimi (2020-06-01 warmup -> 2024-07-01)."""
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\convexity")
OUT.mkdir(parents=True, exist_ok=True)
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]


def fetch_klines(sym: str, s_ms: int, e_ms: int) -> pd.DataFrame:
    url = "https://fapi.binance.com/fapi/v1/klines"
    rows, cur = [], s_ms
    while cur < e_ms:
        r = requests.get(url, params={"symbol": sym, "interval": "1d", "startTime": cur, "endTime": e_ms, "limit": 1500}, timeout=15)
        if r.status_code == 429:
            time.sleep(2.0)
            continue
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        rows.extend(data)
        last_t = int(data[-1][0])
        if last_t <= cur:
            break
        cur = last_t + 1
        time.sleep(0.05)
    df = pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "volume", "ct", "qv", "tr", "tb", "tq", "ig"])
    df["open_time"] = df["open_time"].astype("int64")
    for c in ["open", "high", "low", "close"]:
        df[c] = df[c].astype(float)
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)[["open_time", "open", "high", "low", "close"]]


def fetch_funding(sym: str, s_ms: int, e_ms: int) -> pd.DataFrame:
    url = "https://fapi.binance.com/fapi/v1/fundingRate"
    rows, cur = [], s_ms
    while cur < e_ms:
        r = requests.get(url, params={"symbol": sym, "startTime": cur, "endTime": e_ms, "limit": 1000}, timeout=15)
        if r.status_code == 429:
            time.sleep(2.0)
            continue
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        rows.extend(data)
        last_t = int(data[-1]["fundingTime"])
        if last_t <= cur:
            break
        cur = last_t + 1
        time.sleep(0.05)
    df = pd.DataFrame(rows)
    df["fundingTime"] = df["fundingTime"].astype("int64")
    df["fundingRate"] = df["fundingRate"].astype(float)
    return df.drop_duplicates("fundingTime").sort_values("fundingTime").reset_index(drop=True)[["fundingTime", "fundingRate"]]


def main():
    s_ms = int(datetime(2020, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
    e_ms = int(datetime(2024, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    for sym in SYMS:
        kp, fp = OUT / f"{sym}_1d.parquet", OUT / f"{sym}_funding_8h.parquet"
        if not kp.exists():
            df = fetch_klines(sym, s_ms, e_ms)
            df.to_parquet(kp, index=False)
            t0 = pd.to_datetime(df["open_time"].iloc[0], unit="ms", utc=True).date()
            print(f"{sym:10s} 1d: {len(df):4d} bars (first={t0})")
        if not fp.exists():
            fdf = fetch_funding(sym, s_ms, e_ms)
            fdf.to_parquet(fp, index=False)
            print(f"{sym:10s} 8h_fund: {len(fdf):4d} rows")


if __name__ == "__main__":
    main()

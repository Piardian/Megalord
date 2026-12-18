"""Faz 2 - Begonya Frozen Validation & Blind Holdout veri cekimi (Hard Cap: 2025-06-30 23:59 UTC)."""
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\begonya_oos")
OUT.mkdir(parents=True, exist_ok=True)


def fetch_klines(symbol: str, interval: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    url = "https://fapi.binance.com/fapi/v1/klines"
    rows = []
    cur = start_ms
    while cur < end_ms:
        r = requests.get(url, params={"symbol": symbol, "interval": interval, "startTime": cur, "endTime": end_ms, "limit": 1500}, timeout=15)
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
        time.sleep(0.08)
    df = pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "volume", "ct", "qv", "tr", "tb", "tq", "ig"])
    df["open_time"] = df["open_time"].astype("int64")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    return df.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)[["open_time", "open", "high", "low", "close", "volume"]]


def fetch_funding(symbol: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    url = "https://fapi.binance.com/fapi/v1/fundingRate"
    rows = []
    cur = start_ms
    while cur < end_ms:
        r = requests.get(url, params={"symbol": symbol, "startTime": cur, "endTime": end_ms, "limit": 1000}, timeout=15)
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
        time.sleep(0.08)
    df = pd.DataFrame(rows)
    df["fundingTime"] = df["fundingTime"].astype("int64")
    df["fundingRate"] = df["fundingRate"].astype(float)
    return df.drop_duplicates("fundingTime").sort_values("fundingTime").reset_index(drop=True)[["fundingTime", "fundingRate"]]


def main():
    end_ms = int(datetime(2025, 6, 30, 23, 59, 59, tzinfo=timezone.utc).timestamp() * 1000)
    s_val = int(datetime(2024, 5, 1, tzinfo=timezone.utc).timestamp() * 1000)  # warmup for Blok A
    s_blind = int(datetime(2021, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)

    jobs = [(s, s_val) for s in ["BTCUSDT", "SOLUSDT", "NEARUSDT"]] + [(s, s_blind) for s in ["ETHUSDT", "BNBUSDT", "AVAXUSDT", "LINKUSDT", "AAVEUSDT", "UNIUSDT"]]
    for sym, s_ms in jobs:
        kp = OUT / f"{sym}_1h.parquet"
        fp = OUT / f"{sym}_funding_8h.parquet"
        if not kp.exists():
            df = fetch_klines(sym, "1h", s_ms, end_ms)
            df.to_parquet(kp, index=False)
            print(f"{sym:10s} 1h: {len(df):6d} bars")
        if not fp.exists():
            fdf = fetch_funding(sym, s_ms, end_ms)
            fdf.to_parquet(fp, index=False)
            print(f"{sym:10s} 8h_fund: {len(fdf):5d} rows")


if __name__ == "__main__":
    main()

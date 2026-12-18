"""Faz 3 - Kripto Carry OOS & Blind Holdout veri cekimi (Hard Cap: 2025-06-30 23:59 UTC)."""
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\carry_oos")
OUT.mkdir(parents=True, exist_ok=True)
IS_COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]
BLIND_COINS = ["AVAXUSDT", "NEARUSDT", "AAVEUSDT", "UNIUSDT", "ATOMUSDT", "FILUSDT", "BCHUSDT", "XRPUSDT"]


def fetch_k(url: str, sym: str, s_ms: int, e_ms: int) -> pd.DataFrame:
    rows, cur = [], s_ms
    while cur < e_ms:
        r = requests.get(url, params={"symbol": sym, "interval": "1d", "startTime": cur, "endTime": e_ms, "limit": 1000}, timeout=15)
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


def fetch_f(sym: str, s_ms: int, e_ms: int) -> pd.DataFrame:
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
    s_ms = int(datetime(2020, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
    e_ms = int(datetime(2025, 6, 30, 23, 59, 59, tzinfo=timezone.utc).timestamp() * 1000)
    for sym in IS_COINS + BLIND_COINS:
        sp, pp, fp = OUT / f"{sym}_spot_1d.parquet", OUT / f"{sym}_perp_1d.parquet", OUT / f"{sym}_funding_8h.parquet"
        if not sp.exists():
            fetch_k("https://api.binance.com/api/v3/klines", sym, s_ms, e_ms).to_parquet(sp, index=False)
        if not pp.exists():
            fetch_k("https://fapi.binance.com/fapi/v1/klines", sym, s_ms, e_ms).to_parquet(pp, index=False)
        if not fp.exists():
            fetch_f(sym, s_ms, e_ms).to_parquet(fp, index=False)
        print(f"{sym:10s} ready")


if __name__ == "__main__":
    main()

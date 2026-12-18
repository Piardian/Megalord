"""Faz 3 - Kripto Carry icin Binance Spot D1 cekimi -> MegalordProject/data_cache/carry."""
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\carry")
OUT.mkdir(parents=True, exist_ok=True)
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]


def fetch_spot_d1(sym: str, s_ms: int, e_ms: int) -> pd.DataFrame:
    url = "https://api.binance.com/api/v3/klines"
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


def main():
    s_ms = int(datetime(2020, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
    e_ms = int(datetime(2024, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    for sym in SYMS:
        out_p = OUT / f"{sym}_spot_1d.parquet"
        if not out_p.exists():
            df = fetch_spot_d1(sym, s_ms, e_ms)
            df.to_parquet(out_p, index=False)
            print(f"{sym:10s} spot 1d: {len(df):4d} bars")


if __name__ == "__main__":
    main()

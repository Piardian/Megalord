"""Faz 2 - Convexity_v2 OOS & Blind Holdout veri cekimi (Hard Cap: 2025-06-30 23:59 UTC)."""
import time
from datetime import datetime, timezone
from pathlib import Path
import MetaTrader5 as mt5
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\convexity_oos")
OUT.mkdir(parents=True, exist_ok=True)

IS_CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]
BLIND_CRYPTO = ["AVAXUSDT", "NEARUSDT", "AAVEUSDT", "UNIUSDT", "ATOMUSDT", "FILUSDT", "BCHUSDT", "XRPUSDT"]
MT5_ALL = ["EURUSD", "USDJPY", "NAS100", "SP500", "GBPUSD", "AUDJPY", "US30", "XAUUSD"]


def fetch_k(sym: str, s_ms: int, e_ms: int) -> pd.DataFrame:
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


def main():
    s_ms = int(datetime(2020, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
    e_ms = int(datetime(2025, 6, 30, 23, 59, 59, tzinfo=timezone.utc).timestamp() * 1000)

    for sym in IS_CRYPTO + BLIND_CRYPTO:
        kp = OUT / f"{sym}_1d.parquet"
        if not kp.exists():
            df = fetch_k(sym, s_ms, e_ms)
            df.to_parquet(kp, index=False)
            print(f"{sym:10s} 1d: {len(df):4d} bars")

    if mt5.initialize():
        t0 = datetime(2020, 6, 1, tzinfo=timezone.utc)
        t1 = datetime(2025, 6, 30, 23, 59, 59, tzinfo=timezone.utc)
        for sym in MT5_ALL:
            mp = OUT / f"{sym}_D1.parquet"
            if not mp.exists():
                mt5.symbol_select(sym, True)
                rates = mt5.copy_rates_range(sym, mt5.TIMEFRAME_D1, t0, t1)
                df = pd.DataFrame(rates)
                df.to_parquet(mp, index=False)
                print(f"{sym:10s} MT5 D1: {len(df):4d} bars")
        mt5.shutdown()


if __name__ == "__main__":
    main()

"""Faz 2 - Trawma 8h Funding Rate cekimi (Binance Futures API -> MegalordProject/data_cache/trawma)."""
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\trawma")
OUT.mkdir(parents=True, exist_ok=True)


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
        time.sleep(0.05)
    df = pd.DataFrame(rows)
    if not df.empty:
        df["fundingTime"] = df["fundingTime"].astype("int64")
        df["fundingRate"] = df["fundingRate"].astype(float)
        df = df.drop_duplicates("fundingTime").sort_values("fundingTime").reset_index(drop=True)
    return df


def main():
    s_ms = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    e_ms = int(datetime(2024, 7, 1, tzinfo=timezone.utc).timestamp() * 1000)
    for sym in ["BTCUSDT", "XRPUSDT"]:
        df = fetch_funding(sym, s_ms, e_ms)
        df.to_parquet(OUT / f"{sym}_funding_8h.parquet", index=False)
        t0 = pd.to_datetime(df["fundingTime"].iloc[0], unit="ms", utc=True) if not df.empty else None
        t1 = pd.to_datetime(df["fundingTime"].iloc[-1], unit="ms", utc=True) if not df.empty else None
        print(f"{sym} funding: {len(df)} rows | {t0} -> {t1}")


if __name__ == "__main__":
    main()

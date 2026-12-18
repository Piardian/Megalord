"""Faz 2 - Stigma M15 parcali cekim (6 aylik paketler). Salt-okunur MT5 erisimi; cikti yalnizca MegalordProject/data_cache/stigma."""
from datetime import datetime, timezone
from pathlib import Path
import MetaTrader5 as mt5
import pandas as pd

OUT = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\stigma")
OUT.mkdir(parents=True, exist_ok=True)
SYMS = ["EURUSD", "USDJPY", "NAS100", "SP500"]


def chunks():
    for y in range(2020, 2025):
        yield datetime(y, 1, 1, tzinfo=timezone.utc), datetime(y, 7, 1, tzinfo=timezone.utc)
        yield datetime(y, 7, 1, tzinfo=timezone.utc), datetime(y + 1, 1, 1, tzinfo=timezone.utc)


def main():
    if not mt5.initialize():
        print("MT5_INIT_FAILED", mt5.last_error())
        return
    ok = True
    for s in SYMS:
        mt5.symbol_select(s, True)
        parts = []
        for a, b in chunks():
            r = mt5.copy_rates_range(s, mt5.TIMEFRAME_M15, a, b)
            n = 0 if r is None else len(r)
            if n:
                parts.append(pd.DataFrame(r))
        if not parts:
            print(f"{s} M15: EMPTY")
            ok = False
            continue
        df = pd.concat(parts).drop_duplicates("time").sort_values("time").reset_index(drop=True)
        df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True)
        months = (df["dt"].iloc[-1] - df["dt"].iloc[0]).days / 30.44
        gaps = df["dt"].diff().dt.total_seconds().div(3600)
        big = int((gaps > 72).sum())
        df.to_parquet(OUT / f"{s}_M15.parquet", index=False)
        print(f"{s} M15: {len(df)} bars | {df['dt'].iloc[0]} -> {df['dt'].iloc[-1]} | {months:.1f} mo | gaps>72h: {big}")
        if months < 36:
            ok = False
    mt5.shutdown()
    print("M15_DURUM_A_PASS:", ok)


if __name__ == "__main__":
    main()

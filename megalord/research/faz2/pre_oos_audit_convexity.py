"""Faz 2 - Convexity_v2 Pre-OOS Adli Denetim (IS-Only, 2021-01-01 -> 2024-06-30)."""
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import MetaTrader5 as mt5
import requests

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
import run_convexity_layer_a as m
import verify_convexity_spot_vt as v


def load_universe_fixed(idx_days: pd.DatetimeIndex):
    data = m.load_universe(idx_days)
    # Fix MT5 weekend gap: compute open-to-open return on actual open trading days!
    for s in m.MT5_SYMS:
        df = pd.read_parquet(m.STIGMA_DIR / f"{s}_D1.parquet")
        df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.floor("D")
        df = df.drop_duplicates("dt").sort_values("dt").set_index("dt")
        ret_open_days = (df["open"].shift(-1) / df["open"] - 1.0).fillna(0.0)
        data[s]["ret"] = ret_open_days.reindex(idx_days, fill_value=0.0)
        data[s]["open_px"] = df["open"].reindex(idx_days).ffill()
        data[s]["rs"] = data[s]["rs"].ffill()
        data[s]["above_ema"] = data[s]["above_ema"].ffill()
        data[s]["ready"] = data[s]["ready"].cummax()
    return data


def sim_fixed_frac(data, syms, idx_days, eval_start, rebal_freq: str, frac: float, rebal_weekday: int = 0, cost_mult: float = 1.0):
    one_way_cost = 0.0010 * cost_mult
    w_prev = {s: 0.0 for s in syms}
    daily_ret, daily_cost, daily_cash, daily_to = [], [], [], []
    asset_pnl = {s: 0.0 for s in syms}
    mt5_trades = []

    for idx_i, dt in enumerate(idx_days):
        if dt < eval_start or idx_i == 0:
            continue
        dt_prev = idx_days[idx_i - 1]
        is_weekday = dt.weekday() < 5
        do_rebal = False
        if is_weekday:
            if rebal_freq == "Weekly" and dt.weekday() == rebal_weekday:
                do_rebal = True
            elif rebal_freq == "Monthly" and (dt.is_month_start or (dt.day <= 3 and dt.weekday() == 0 and idx_days[idx_i - 1].month != dt.month)):
                do_rebal = True

        w_target = dict(w_prev)
        if do_rebal:
            avail = [s for s in syms if data[s]["ready"].loc[dt_prev]]
            if avail:
                ranked = sorted(avail, key=lambda s: float(data[s]["rs"].loc[dt_prev]), reverse=True)
                top3 = ranked[:3]
                w_target = {s: 0.0 for s in syms}
                for s in top3:
                    if bool(data[s]["above_ema"].loc[dt_prev]):
                        w_target[s] = frac / 3.0
                for s in syms:
                    if (not data[s]["is_crypto"]) and w_target[s] != w_prev[s] and len(mt5_trades) < 10:
                        mt5_trades.append({
                            "sym": s, "date": str(dt.date()), "w_old": round(w_prev[s], 3),
                            "w_new": round(w_target[s], 3), "open_px": round(float(data[s]["open_px"].loc[dt]), 4),
                            "cost_bps": round(abs(w_target[s] - w_prev[s]) * one_way_cost * 10000, 2)
                        })

        to = sum(abs(w_target[s] - w_prev[s]) for s in syms)
        cost_t = to * one_way_cost
        gross_t = 0.0
        for s in syms:
            wt = w_target[s]
            if wt != 0.0:
                r_s = float(data[s]["ret"].loc[dt])
                gross_t += wt * r_s
                asset_pnl[s] += wt * r_s
        daily_ret.append(gross_t - cost_t)
        daily_cost.append(cost_t)
        daily_cash.append(max(0.0, 1.0 - sum(w_target.values())))
        daily_to.append(to)
        w_prev = w_target

    return pd.Series(daily_ret, index=idx_days[idx_days >= eval_start]), sum(daily_cost), np.mean(daily_cash) * 100.0, sum(daily_to), asset_pnl, mt5_trades


def main():
    idx_days = pd.date_range("2020-06-01", "2024-06-30", freq="D", tz="UTC")
    eval_start = pd.Timestamp("2021-01-01", tz="UTC")
    data = load_universe_fixed(idx_days)

    print("\n=== 1. MULTI_12|WEEKLY|SPOT (FIXED WEEKEND GAP) & 5-DAY ROBUSTNESS ===")
    for wd, wn in [(0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri")]:
        s1, c1, cash1, to1, apnl, mt5_tr = sim_fixed_frac(data, m.CRYPTO_SYMS + m.MT5_SYMS, idx_days, eval_start, "Weekly", 1.0, wd, 1.0)
        s15, c15, _, _, _, _ = sim_fixed_frac(data, m.CRYPTO_SYMS + m.MT5_SYMS, idx_days, eval_start, "Weekly", 1.0, wd, 1.5)
        m1, m15 = v.metrics(s1, c1, cash1, to1), v.metrics(s15, c15, cash1, to1)
        print(f"  {wn}: CAGR={m1['cagr']:5.1f}% | Vol={m1['vol']:4.1f}% | Sh1.5={m15['sharpe']:4.2f} | DD={m1['dd']:4.1f}% | Cal1.5={m15['calmar']:4.2f} | 2022={m1['r2022']:5.1f}%")
        if wd == 0:
            print("  12-ASSET CONTRIBUTION (Mon):")
            for sn, pv in sorted(apnl.items(), key=lambda x: x[1], reverse=True):
                print(f"    {sn:8s}: {pv*100:6.1f}%")
            print("  3 CONCRETE MT5 TRADES:")
            for tr in mt5_tr[:3]:
                print("   ", tr)

    print("\n=== 2. DYNAMIC VT20 vs FIXED 25% FRACTIONAL SPOT (IS-ONLY) ===")
    for u_name, u_syms in [("Crypto_8", m.CRYPTO_SYMS), ("Multi_12", m.CRYPTO_SYMS + m.MT5_SYMS)]:
        s1_vt, c1_vt, cash_vt, to_vt, _ = v.sim_spot_vt(data, u_syms, idx_days, eval_start, "Weekly", 0.20, 0, 1.0)
        s15_vt, c15_vt, _, _, _ = v.sim_spot_vt(data, u_syms, idx_days, eval_start, "Weekly", 0.20, 0, 1.5)
        m_vt, m15_vt = v.metrics(s1_vt, c1_vt, cash_vt, to_vt), v.metrics(s15_vt, c15_vt, cash_vt, to_vt)

        s1_f, c1_f, cash_f, to_f, _, _ = sim_fixed_frac(data, u_syms, idx_days, eval_start, "Weekly", 0.25, 0, 1.0)
        s15_f, c15_f, _, _, _, _ = sim_fixed_frac(data, u_syms, idx_days, eval_start, "Weekly", 0.25, 0, 1.5)
        m_f, m15_f = v.metrics(s1_f, c1_f, cash_f, to_f), v.metrics(s15_f, c15_f, cash_f, to_f)

        print(f"  {u_name}|VT20     : CAGR={m_vt['cagr']:5.1f}% | Vol={m_vt['vol']:4.1f}% | Sh1.5={m15_vt['sharpe']:4.2f} | DD={m_vt['dd']:4.1f}% | Cal1.5={m15_vt['calmar']:4.2f} | 2022={m_vt['r2022']:5.1f}% | TO={m_vt['ann_to']:5.1f}%")
        print(f"  {u_name}|Fixed25% : CAGR={m_f['cagr']:5.1f}% | Vol={m_f['vol']:4.1f}% | Sh1.5={m15_f['sharpe']:4.2f} | DD={m_f['dd']:4.1f}% | Cal1.5={m15_f['calmar']:4.2f} | 2022={m_f['r2022']:5.1f}% | TO={m_f['ann_to']:5.1f}%")

    # 3. OOS Data Readiness Check
    mt5_ok = False
    if mt5.initialize():
        mt5_syms = ["EURUSD", "USDJPY", "NAS100", "SP500", "GBPUSD", "AUDJPY", "US30", "XAUUSD"]
        mt5_ok = all(mt5.symbol_info(s) is not None for s in mt5_syms)
        mt5.shutdown()
    r = requests.get("https://fapi.binance.com/fapi/v1/exchangeInfo", timeout=10).json()
    avail = {x["symbol"] for x in r["symbols"]}
    c_blind = ["AVAXUSDT", "NEARUSDT", "AAVEUSDT", "UNIUSDT", "ATOMUSDT", "FILUSDT", "BCHUSDT", "XRPUSDT"]
    print(f"\nOOS_READINESS: MT5_8={mt5_ok} | CRYPTO_BLIND_8={all(s in avail for s in c_blind)}")


if __name__ == "__main__":
    main()

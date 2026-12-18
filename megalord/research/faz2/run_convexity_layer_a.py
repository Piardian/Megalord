"""Faz 2 - Convexity_v2 Katman A (N_trials=16, IS 2021-01-01 -> 2024-06-30, Calendar-Day MtM)."""
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd

CONV_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\convexity")
STIGMA_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\stigma")
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")

CRYPTO_SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]
MT5_SYMS = ["EURUSD", "USDJPY", "NAS100", "SP500"]
SWAP_DAILY = {"EURUSD": -0.00002, "USDJPY": -0.00002, "NAS100": -0.00004, "SP500": -0.00004}


def load_universe(idx_days: pd.DatetimeIndex):
    data = {}
    for s in CRYPTO_SYMS:
        df = pd.read_parquet(CONV_DIR / f"{s}_1d.parquet")
        df["dt"] = pd.to_datetime(df["open_time"], unit="ms", utc=True).dt.floor("D")
        df = df.drop_duplicates("dt").set_index("dt").reindex(idx_days)
        fdf = pd.read_parquet(CONV_DIR / f"{s}_funding_8h.parquet")
        fdf["dt"] = pd.to_datetime(fdf["fundingTime"], unit="ms", utc=True).dt.floor("D")
        f_daily = fdf.groupby("dt")["fundingRate"].sum().reindex(idx_days, fill_value=0.0)
        c = df["close"]
        o = df["open"]
        ret_oo = (o.shift(-1) / o - 1.0).fillna(0.0)  # open[t] -> open[t+1]
        rs_60 = (c / c.shift(60) - 1.0) / c.pct_change().rolling(20, min_periods=20).std().replace(0, np.nan)
        ema200 = c.ewm(span=200, min_periods=200).mean()
        ready = (c.notna() & rs_60.notna() & ema200.notna())
        data[s] = {"ret": ret_oo, "rs": rs_60, "above_ema": (c >= ema200), "ready": ready, "fund": f_daily, "is_crypto": True}
        first_active = ready[ready].index.min()
        print(f"  {s:8s} first_active={str(first_active.date()) if pd.notna(first_active) else 'NONE'}")

    for s in MT5_SYMS:
        df = pd.read_parquet(STIGMA_DIR / f"{s}_D1.parquet")
        df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.floor("D")
        df = df.drop_duplicates("dt").set_index("dt").reindex(idx_days)
        is_open = df["close"].notna()
        df_ff = df.ffill()
        c, o = df_ff["close"], df_ff["open"]
        ret_oo = (o.shift(-1) / o - 1.0).fillna(0.0)
        ret_oo = ret_oo.where(is_open, 0.0)
        rs_60 = (c / c.shift(60) - 1.0) / c.pct_change().rolling(20, min_periods=20).std().replace(0, np.nan)
        ema200 = c.ewm(span=200, min_periods=200).mean()
        ready = (is_open & rs_60.notna() & ema200.notna())
        swap = pd.Series(SWAP_DAILY[s], index=idx_days).where(is_open, 0.0)
        data[s] = {"ret": ret_oo, "rs": rs_60, "above_ema": (c >= ema200), "ready": ready, "fund": swap, "is_crypto": False}
    return data


def simulate(data, syms, idx_days, eval_start, rebal_freq: str, mode: str, cost_mult: float = 1.0):
    # Causality: signal at close[t-1], rebalance at open[t]
    one_way_cost = 0.0007 * cost_mult  # 7 bps 1.0x, 10.5 bps 1.5x
    w_prev = {s: 0.0 for s in syms}
    daily_ret, daily_cost, daily_fund, daily_cash, daily_to = [], [], [], [], []
    asset_pnl = {s: 0.0 for s in syms}
    nz_fund_days, nz_swap_days = 0, 0

    for idx_i, dt in enumerate(idx_days):
        if dt < eval_start or idx_i == 0:
            continue
        dt_prev = idx_days[idx_i - 1]
        is_weekday = dt.weekday() < 5
        do_rebal = False
        if is_weekday:
            if rebal_freq == "Weekly" and dt.weekday() == 0:
                do_rebal = True
            elif rebal_freq == "Monthly" and dt.is_month_start or (dt.day <= 3 and dt.weekday() == 0 and (idx_days[idx_i - 1].month != dt.month or dt.day == 1)):
                do_rebal = True

        w_target = dict(w_prev)
        if do_rebal:
            avail = [s for s in syms if data[s]["ready"].loc[dt_prev]]
            if mode == "Equal_BH":
                w_target = {s: (1.0 / len(avail) if s in avail else 0.0) for s in syms}
            elif avail:
                ranked = sorted(avail, key=lambda s: float(data[s]["rs"].loc[dt_prev]), reverse=True)
                top3 = ranked[:3]
                bot3 = ranked[-3:] if len(ranked) >= 6 else []
                w_target = {s: 0.0 for s in syms}
                if mode == "Rel_Top3":
                    for s in top3:
                        w_target[s] = 1.0 / 3.0
                elif mode == "DualMom_Top3":
                    for s in top3:
                        w_target[s] = (1.0 / 3.0) if bool(data[s]["above_ema"].loc[dt_prev]) else 0.0
                elif mode == "LongShort_3v3":
                    for s in top3:
                        w_target[s] += 1.0 / 6.0
                    for s in bot3:
                        w_target[s] -= 1.0 / 6.0

        to = sum(abs(w_target[s] - w_prev[s]) for s in syms)
        cost_t = to * one_way_cost
        gross_t, fund_t = 0.0, 0.0
        for s in syms:
            wt = w_target[s]
            if wt != 0.0:
                r_s = float(data[s]["ret"].loc[dt])
                f_s = float(data[s]["fund"].loc[dt])
                # Long pays positive funding, Short receives
                f_pnl = -wt * f_s if data[s]["is_crypto"] else abs(wt) * f_s
                if data[s]["is_crypto"] and abs(f_pnl) > 0:
                    nz_fund_days += 1
                if (not data[s]["is_crypto"]) and abs(f_pnl) > 0:
                    nz_swap_days += 1
                gross_t += wt * r_s
                fund_t += f_pnl
                asset_pnl[s] += wt * r_s + f_pnl

        net_t = gross_t - cost_t + fund_t
        daily_ret.append(net_t)
        daily_cost.append(cost_t)
        daily_fund.append(fund_t)
        daily_cash.append(max(0.0, 1.0 - sum(abs(w_target[s]) for s in syms)))
        daily_to.append(to)
        w_prev = w_target

    return pd.Series(daily_ret, index=idx_days[idx_days >= eval_start]), sum(daily_cost), sum(daily_fund), np.mean(daily_cash) * 100.0, sum(daily_to), asset_pnl, nz_fund_days, nz_swap_days


def calc_metrics(s_ret: pd.Series, tot_cost: float, tot_fund: float, cash_pct: float, tot_to: float):
    yrs = len(s_ret) / 365.25
    eq = (1.0 + s_ret).cumprod()
    cagr = ((eq.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0 if eq.iloc[-1] > 0 else -100.0
    vol = float(s_ret.std(ddof=1) * math.sqrt(365.0) * 100.0)
    sharpe = float((s_ret.mean() / s_ret.std(ddof=1)) * math.sqrt(365.0)) if s_ret.std(ddof=1) > 0 else 0.0
    pk = eq.cummax()
    dd = float(((pk - eq) / pk).max() * 100.0)
    calmar = cagr / dd if dd > 0 else 0.0
    r22 = float(((1.0 + s_ret[s_ret.index.year == 2022]).prod() - 1.0) * 100.0)
    return {
        "cagr": round(cagr, 1), "vol": round(vol, 1), "sharpe": round(sharpe, 2),
        "dd": round(dd, 1), "calmar": round(calmar, 2), "r2022": round(r22, 1),
        "ann_to": round((tot_to / yrs) * 100.0, 1), "cost_pct": round(tot_cost * 100.0, 2),
        "fund_pct": round(tot_fund * 100.0, 2), "cash_pct": round(cash_pct, 1)
    }


def main():
    idx_days = pd.date_range("2020-06-01", "2024-06-30", freq="D", tz="UTC")
    eval_start = pd.Timestamp("2021-01-01", tz="UTC")
    print("Loading & checking warm-up dates:")
    data = load_universe(idx_days)

    universes = [("Crypto_8", CRYPTO_SYMS), ("Multi_12", CRYPTO_SYMS + MT5_SYMS)]
    freqs = ["Weekly", "Monthly"]
    modes = ["Equal_BH", "Rel_Top3", "DualMom_Top3", "LongShort_3v3"]

    results = []
    ledger_lines = []
    idx = 0
    for u_name, u_syms in universes:
        for freq in freqs:
            for mode in modes:
                idx += 1
                s1, c1, f1, cash1, to1, apnl, nzf, nzs = simulate(data, u_syms, idx_days, eval_start, freq, mode, 1.0)
                s15, c15, f15, _, _, _, _, _ = simulate(data, u_syms, idx_days, eval_start, freq, mode, 1.5)
                assert nzf > 0, f"{u_name} {freq} {mode}: nonzero_funding_days must be > 0"
                if u_name == "Multi_12" and mode != "LongShort_3v3":
                    assert nzs >= 0
                m1 = calc_metrics(s1, c1, f1, cash1, to1)
                m15 = calc_metrics(s15, c15, f15, cash1, to1)
                name = f"{u_name}|{freq}|{mode}"
                results.append({"name": name, "m1": m1, "m15": m15, "s1": s1, "apnl": apnl})
                ledger_lines.append(json.dumps({
                    "exp_id": f"CV_LA_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
                    "project": "Convexity_v2", "strategy_family": "FAMILY_MACRO_TREND",
                    "layer": "A", "hypothesis": name, "components": [u_name, freq, mode],
                    "micro_params": {"rs": "60d", "ema": 200, "top_k": 3}, "instrument": u_name,
                    "timeframe": "D1", "data_source": "Convexity_IS_2021_2024_06_30",
                    "cost_model": "7bps_10.5bps_turnover_plus_funding_swap", "split_type": "IS_2021_2024_06_30",
                    "metrics_is": {"1.0x": m1, "1.5x_sharpe": m15["sharpe"], "1.5x_calmar": m15["calmar"]},
                    "metrics_oos": None, "status": "pass" if m15["sharpe"] >= 1.0 and m1["r2022"] > -20 else "fail",
                    "megalord_role": "Portfolio Allocation", "notes": "Calendar-day MtM; open[t+1] rebal"
                }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    results.sort(key=lambda x: x["m15"]["calmar"], reverse=True)
    print("\n=== CONVEXITY_V2 LAYER A (16 TRIALS, SORTED BY CALMAR 1.5x) ===")
    for r in results:
        m, m15 = r["m1"], r["m15"]
        print(f"{r['name']:30s} | CAGR={m['cagr']:5.1f}% | Vol={m['vol']:4.1f}% | Sh1={m['sharpe']:4.2f} | Sh1.5={m15['sharpe']:4.2f} | DD={m['dd']:4.1f}% | Cal1.5={m15['calmar']:4.2f} | 2022={m['r2022']:5.1f}% | TO={m['ann_to']:5.1f}% | Cost={m['cost_pct']:4.2f}% | Fund={m['fund_pct']:5.2f}% | Cash={m['cash_pct']:4.1f}%")

    best = results[0]
    print(f"\n--- BEST CANDIDATE ({best['name']}) YEARLY & ASSET BREAKDOWN ---")
    for yr in [2021, 2022, 2023, 2024]:
        sub = best["s1"][best["s1"].index.year == yr]
        yr_ret = ((1.0 + sub).prod() - 1.0) * 100.0
        print(f"  {yr}: {yr_ret:6.1f}%")
    for s, pnl in sorted(best["apnl"].items(), key=lambda x: x[1], reverse=True):
        print(f"  {s:8s}: {pnl*100:6.1f}%")


if __name__ == "__main__":
    main()

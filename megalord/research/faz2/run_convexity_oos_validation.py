"""Faz 2 - Convexity_v2 3-Block OOS & Blind Holdout (Weekly Mon Fixed25% Spot)."""
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd

OOS_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\convexity_oos")
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")

IS_CRYPTO = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]
BLIND_CRYPTO = ["AVAXUSDT", "NEARUSDT", "AAVEUSDT", "UNIUSDT", "ATOMUSDT", "FILUSDT", "BCHUSDT", "XRPUSDT"]
IS_MT5 = ["EURUSD", "USDJPY", "NAS100", "SP500"]
BLIND_MT5 = ["GBPUSD", "AUDJPY", "US30", "XAUUSD"]
SWAP_DAILY = {s: -0.00003 for s in IS_MT5 + BLIND_MT5}


def test_return_alignment():
    # w[t] determined at close[t-1] only gets open[t] -> open[t+1]
    o = pd.Series([100.0, 110.0, 121.0])
    ret_oo = (o.shift(-1) / o - 1.0).fillna(0.0)
    assert abs(ret_oo.iloc[0] - 0.10) < 1e-12 and abs(ret_oo.iloc[1] - 0.10) < 1e-12
    return True


def load_all(idx_days: pd.DatetimeIndex):
    data = {}
    for s in IS_CRYPTO + BLIND_CRYPTO:
        df = pd.read_parquet(OOS_DIR / f"{s}_1d.parquet")
        df["dt"] = pd.to_datetime(df["open_time"], unit="ms", utc=True).dt.floor("D")
        df = df.drop_duplicates("dt").set_index("dt").reindex(idx_days)
        c, o = df["close"], df["open"]
        ret_oo = (o.shift(-1) / o - 1.0).fillna(0.0)
        rs_60 = (c / c.shift(60) - 1.0) / c.pct_change().rolling(20, min_periods=20).std().replace(0, np.nan)
        ema200 = c.ewm(span=200, min_periods=200).mean()
        ready = (c.notna() & rs_60.notna() & ema200.notna())
        data[s] = {"ret": ret_oo, "rs": rs_60, "above_ema": (c >= ema200), "ready": ready, "swap": pd.Series(0.0, index=idx_days), "is_crypto": True}

    for s in IS_MT5 + BLIND_MT5:
        df = pd.read_parquet(OOS_DIR / f"{s}_D1.parquet")
        df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.floor("D")
        df = df.drop_duplicates("dt").sort_values("dt").set_index("dt")
        ret_open_days = (df["open"].shift(-1) / df["open"] - 1.0).fillna(0.0)
        df_r = df.reindex(idx_days)
        is_open = df_r["close"].notna()
        c_ff = df_r["close"].ffill()
        rs_60 = (c_ff / c_ff.shift(60) - 1.0) / c_ff.pct_change().rolling(20, min_periods=20).std().replace(0, np.nan)
        ema200 = c_ff.ewm(span=200, min_periods=200).mean()
        ready = (is_open & rs_60.notna() & ema200.notna()).cummax()
        swap = pd.Series(SWAP_DAILY[s], index=idx_days).where(is_open, 0.0)
        data[s] = {"ret": ret_open_days.reindex(idx_days, fill_value=0.0), "rs": rs_60.ffill(), "above_ema": (c_ff >= ema200).ffill(), "ready": ready, "swap": swap, "is_crypto": False}
    return data


def sim(data, syms, idx_days, s_dt, e_dt, is_bh=False, cost_mult=1.0):
    one_way_cost = 0.0010 * cost_mult
    w_prev = {s: 0.0 for s in syms}
    daily_ret, daily_cost, daily_swap, daily_cash, daily_to = [], [], [], [], []
    asset_pnl = {s: 0.0 for s in syms}
    nz_swap = 0

    for idx_i, dt in enumerate(idx_days):
        if dt < s_dt or dt > e_dt or idx_i == 0:
            continue
        dt_prev = idx_days[idx_i - 1]
        do_rebal = (dt.weekday() == 0)  # Monday open[t] from Friday/Sunday close[t-1]
        w_target = dict(w_prev)
        if do_rebal:
            avail = [s for s in syms if data[s]["ready"].loc[dt_prev]]
            if avail:
                w_target = {s: 0.0 for s in syms}
                if is_bh:
                    for s in avail:
                        w_target[s] = 0.25 / len(avail)
                else:
                    ranked = sorted(avail, key=lambda s: float(data[s]["rs"].loc[dt_prev]), reverse=True)
                    for s in ranked[:3]:
                        if bool(data[s]["above_ema"].loc[dt_prev]):
                            w_target[s] = 0.25 / 3.0

        to = sum(abs(w_target[s] - w_prev[s]) for s in syms)
        cost_t = to * one_way_cost
        gross_t, swap_t = 0.0, 0.0
        for s in syms:
            wt = w_target[s]
            if wt != 0.0:
                r_s = float(data[s]["ret"].loc[dt])
                sw_s = wt * float(data[s]["swap"].loc[dt])
                if not data[s]["is_crypto"] and abs(sw_s) > 0:
                    nz_swap += 1
                gross_t += wt * r_s
                swap_t += sw_s
                asset_pnl[s] += wt * r_s + sw_s
        daily_ret.append(gross_t - cost_t + swap_t)
        daily_cost.append(cost_t)
        daily_swap.append(swap_t)
        daily_cash.append(max(0.0, 1.0 - sum(w_target.values())))
        daily_to.append(to)
        w_prev = w_target

    sub_idx = idx_days[(idx_days >= s_dt) & (idx_days <= e_dt)]
    return pd.Series(daily_ret, index=sub_idx), sum(daily_cost), sum(daily_swap), np.mean(daily_cash) * 100.0, sum(daily_to), asset_pnl, nz_swap


def calc_m(s_ret, tot_cost, tot_swap, cash_pct, tot_to):
    yrs = len(s_ret) / 365.25
    eq = (1.0 + s_ret).cumprod()
    cagr = ((eq.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0 if eq.iloc[-1] > 0 else -100.0
    vol = float(s_ret.std(ddof=1) * math.sqrt(365.0) * 100.0)
    sh = float((s_ret.mean() / s_ret.std(ddof=1)) * math.sqrt(365.0)) if s_ret.std(ddof=1) > 0 else 0.0
    pk = eq.cummax()
    dd = float(((pk - eq) / pk).max() * 100.0)
    cal = cagr / dd if dd > 0 else 0.0
    r22 = float(((1.0 + s_ret[s_ret.index.year == 2022]).prod() - 1.0) * 100.0) if (s_ret.index.year == 2022).any() else 0.0
    return {"cagr": round(cagr, 1), "vol": round(vol, 1), "sh": round(sh, 2), "dd": round(dd, 1), "cal": round(cal, 2), "r22": round(r22, 1), "to": round((tot_to / yrs) * 100.0, 1), "cost": round(tot_cost * 100.0, 2), "swap": round(tot_swap * 100.0, 2), "cash": round(cash_pct, 1)}


def main():
    assert test_return_alignment()
    print("UNIT_TEST (RETURN_ALIGNMENT): PASS")
    idx_days = pd.date_range("2020-06-01", "2025-06-30", freq="D", tz="UTC")
    data = load_all(idx_days)

    blocks = [
        ("Blok_A_Val", [("Crypto_8", IS_CRYPTO), ("Multi_12", IS_CRYPTO + IS_MT5)], pd.Timestamp("2024-07-01", tz="UTC"), pd.Timestamp("2025-06-30", tz="UTC")),
        ("Blok_B1_Blind_IS", [("Blind_Crypto_8", BLIND_CRYPTO), ("Blind_Multi_12", BLIND_CRYPTO + BLIND_MT5)], pd.Timestamp("2021-01-01", tz="UTC"), pd.Timestamp("2024-06-30", tz="UTC")),
        ("Blok_B2_DoubleBlind", [("Blind_Crypto_8", BLIND_CRYPTO), ("Blind_Multi_12", BLIND_CRYPTO + BLIND_MT5)], pd.Timestamp("2024-07-01", tz="UTC"), pd.Timestamp("2025-06-30", tz="UTC")),
    ]

    ledger_lines = []
    for bn, univs, sdt, edt in blocks:
        print(f"\n================ {bn} ================")
        for un, syms in univs:
            s_bh, c_bh, sw_bh, ca_bh, to_bh, _, _ = sim(data, syms, idx_days, sdt, edt, True, 1.5)
            mbh = calc_m(s_bh, c_bh, sw_bh, ca_bh, to_bh)
            s1, c1, sw1, ca1, to1, apnl, nzs = sim(data, syms, idx_days, sdt, edt, False, 1.0)
            s15, c15, sw15, _, _, _, _ = sim(data, syms, idx_days, sdt, edt, False, 1.5)
            s2, c2, sw2, _, _, _, _ = sim(data, syms, idx_days, sdt, edt, False, 2.0)
            if "Multi_12" in un:
                assert nzs > 0, f"{bn} {un}: nonzero_swap_days must be > 0!"
            m1, m15, m2 = calc_m(s1, c1, sw1, ca1, to1), calc_m(s15, c15, sw15, ca1, to1), calc_m(s2, c2, sw2, ca1, to1)
            print(f"  {un:15s} | CAGR={m15['cagr']:5.1f}% | Vol={m15['vol']:4.1f}% | Sh1/1.5/2={m1['sh']:.2f}/{m15['sh']:.2f}/{m2['sh']:.2f} | DD={m15['dd']:4.1f}% | Cal1.5={m15['cal']:4.2f} | 2022={m15['r22']:5.1f}% | TO={m15['to']:5.1f}% | Cost={m15['cost']:4.2f}% | Swap={m15['swap']:5.2f}% | Cash={m15['cash']:4.1f}%")
            print(f"    vs B&H_25%    | CAGR={mbh['cagr']:5.1f}% | Vol={mbh['vol']:4.1f}% | Sh1.5={mbh['sh']:.2f} | DD={mbh['dd']:4.1f}% | Cal1.5={mbh['cal']:4.2f} | 2022={mbh['r22']:5.1f}%")
            top3_c = sorted(apnl.items(), key=lambda x: x[1], reverse=True)[:4]
            print("    Top4 Assets:", [(k, round(v * 100, 1)) for k, v in top3_c])
            ledger_lines.append(json.dumps({
                "exp_id": f"CV_OOS_{bn}_{un}", "date": "2026-12-13", "git_commit": "head",
                "project": "Convexity_v2", "strategy_family": "FAMILY_MACRO_TREND",
                "layer": "oos_validation", "hypothesis": f"{bn}|{un}|Weekly|Fixed25%",
                "components": [bn, un, "Weekly_Mon", "Fixed25%"], "micro_params": {"frac": 0.25},
                "instrument": un, "timeframe": "D1", "data_source": "Convexity_OOS_2025_06_30",
                "cost_model": "Spot_10_15_20bps_plus_MT5_Swap", "split_type": bn,
                "metrics_is": None, "metrics_oos": {"1.5x": m15, "bh_25": mbh, "sh_1x": m1["sh"], "sh_2x": m2["sh"]},
                "status": "pass" if m15["sh"] >= 0.60 and m15["dd"] <= 25.0 and m15["cal"] > mbh["cal"] else "fail",
                "megalord_role": "Portfolio Allocation", "notes": "Frozen Mon Fixed25% Spot"
            }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")


if __name__ == "__main__":
    main()

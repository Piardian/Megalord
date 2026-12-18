"""Faz 2 - Convexity_v2 DualMom_Top3 Spot + %20 Vol-Target + Multi_12 Fix + Day-of-Week (IS-Only)."""
import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
import run_convexity_layer_a as m

LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")


def sim_spot_vt(data, syms, idx_days, eval_start, rebal_freq: str, target_vol: float | None, rebal_weekday: int = 0, cost_mult: float = 1.0):
    one_way_cost = 0.0010 * cost_mult  # 10 bps 1.0x, 15 bps 1.5x (Spot)
    w_prev = {s: 0.0 for s in syms}
    daily_ret, daily_cost, daily_cash, daily_to = [], [], [], []
    mt5_active_days = 0

    # Precompute 20d realized vol (annualized, shift(1) causal)
    vol20 = {}
    for s in syms:
        v = data[s]["ret"].rolling(20, min_periods=20).std() * math.sqrt(365.0 if data[s]["is_crypto"] else 252.0)
        vol20[s] = v.shift(1).fillna(0.50).clip(lower=0.05)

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
                        w_s = 1.0 / 3.0
                        if target_vol is not None:
                            sv = float(vol20[s].loc[dt_prev])
                            w_s = min(w_s, (target_vol / 3.0) / sv)
                        w_target[s] = w_s
                tot_w = sum(w_target.values())
                if tot_w > 1.0:
                    for s in syms:
                        w_target[s] /= tot_w

        to = sum(abs(w_target[s] - w_prev[s]) for s in syms)
        cost_t = to * one_way_cost
        gross_t = 0.0
        for s in syms:
            wt = w_target[s]
            if wt != 0.0:
                if not data[s]["is_crypto"]:
                    mt5_active_days += 1
                gross_t += wt * float(data[s]["ret"].loc[dt])

        daily_ret.append(gross_t - cost_t)
        daily_cost.append(cost_t)
        daily_cash.append(max(0.0, 1.0 - sum(w_target.values())))
        daily_to.append(to)
        w_prev = w_target

    return pd.Series(daily_ret, index=idx_days[idx_days >= eval_start]), sum(daily_cost), np.mean(daily_cash) * 100.0, sum(daily_to), mt5_active_days


def metrics(s_ret: pd.Series, tot_cost: float, cash_pct: float, tot_to: float):
    yrs = len(s_ret) / 365.25
    eq = (1.0 + s_ret).cumprod()
    cagr = ((eq.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0 if eq.iloc[-1] > 0 else -100.0
    vol = float(s_ret.std(ddof=1) * math.sqrt(365.0) * 100.0)
    sh = float((s_ret.mean() / s_ret.std(ddof=1)) * math.sqrt(365.0)) if s_ret.std(ddof=1) > 0 else 0.0
    pk = eq.cummax()
    dd = float(((pk - eq) / pk).max() * 100.0)
    cal = cagr / dd if dd > 0 else 0.0
    r22 = float(((1.0 + s_ret[s_ret.index.year == 2022]).prod() - 1.0) * 100.0)
    r24 = float(((1.0 + s_ret[s_ret.index.year == 2024]).prod() - 1.0) * 100.0)
    return {
        "cagr": round(cagr, 1), "vol": round(vol, 1), "sharpe": round(sh, 2),
        "dd": round(dd, 1), "calmar": round(cal, 2), "r2022": round(r22, 1),
        "r2024": round(r24, 1), "cash": round(cash_pct, 1), "ann_to": round((tot_to / yrs) * 100.0, 1),
        "cost": round(tot_cost * 100.0, 2)
    }


def main():
    idx_days = pd.date_range("2020-06-01", "2024-06-30", freq="D", tz="UTC")
    eval_start = pd.Timestamp("2021-01-01", tz="UTC")
    data = m.load_universe(idx_days)
    # Fix MT5 weekend readiness: use last closed Friday bar (ffill)
    for s in m.MT5_SYMS:
        data[s]["rs"] = data[s]["rs"].ffill()
        data[s]["above_ema"] = data[s]["above_ema"].ffill()
        data[s]["ready"] = data[s]["ready"].cummax()

    ledger_lines = []
    print("\n=== DUALMOM_TOP3: SPOT (NO VT) vs SPOT + 20% VOL-TARGET ===")
    for u_name, u_syms in [("Crypto_8", m.CRYPTO_SYMS), ("Multi_12", m.CRYPTO_SYMS + m.MT5_SYMS)]:
        for freq in ["Weekly", "Monthly"]:
            for tv in [None, 0.20]:
                s1, c1, cash1, to1, mt5_d = sim_spot_vt(data, u_syms, idx_days, eval_start, freq, tv, 0, 1.0)
                s15, c15, _, _, _ = sim_spot_vt(data, u_syms, idx_days, eval_start, freq, tv, 0, 1.5)
                if u_name == "Multi_12":
                    assert mt5_d > 0, f"{u_name} {freq}: mt5_active_days must be > 0!"
                m1 = metrics(s1, c1, cash1, to1)
                m15 = metrics(s15, c15, cash1, to1)
                tag = "VT20" if tv else "Spot"
                name = f"{u_name}|{freq}|{tag}"
                print(f"{name:24s} | CAGR={m1['cagr']:5.1f}% | Vol={m1['vol']:4.1f}% | Sh1={m1['sharpe']:4.2f} | Sh1.5={m15['sharpe']:4.2f} | DD={m1['dd']:4.1f}% | Cal1.5={m15['calmar']:4.2f} | 2022={m1['r2022']:5.1f}% | 2024H1={m1['r2024']:5.1f}% | Cash={m1['cash']:4.1f}% | TO={m1['ann_to']:5.1f}% | mt5_d={mt5_d}")
                ledger_lines.append(json.dumps({
                    "exp_id": f"CV_VT_{name}", "date": "2026-12-13", "git_commit": "head",
                    "project": "Convexity_v2", "strategy_family": "FAMILY_MACRO_TREND",
                    "layer": "A", "hypothesis": name, "components": [u_name, freq, tag],
                    "micro_params": {"target_vol": tv, "spot_bps": "10/15"}, "instrument": u_name,
                    "timeframe": "D1", "data_source": "Convexity_IS_2021_2024_06_30",
                    "cost_model": "Spot_10bps_15bps_0funding", "split_type": "IS_2021_2024_06_30",
                    "metrics_is": {"1.0x": m1, "1.5x_sharpe": m15["sharpe"], "1.5x_calmar": m15["calmar"]},
                    "metrics_oos": None, "status": "pass" if m15["sharpe"] >= 1.0 and m1["dd"] <= 25.0 else "fail",
                    "megalord_role": "Portfolio Allocation", "notes": "Spot + VolTarget verification"
                }))

    print("\n=== DAY-OF-WEEK ROBUSTNESS: Crypto_8|Weekly|DualMom_Top3 (Spot + VT20) ===")
    days_map = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri"}
    for wd, wname in days_map.items():
        s1, c1, cash1, to1, _ = sim_spot_vt(data, m.CRYPTO_SYMS, idx_days, eval_start, "Weekly", 0.20, wd, 1.0)
        s15, c15, _, _, _ = sim_spot_vt(data, m.CRYPTO_SYMS, idx_days, eval_start, "Weekly", 0.20, wd, 1.5)
        m1 = metrics(s1, c1, cash1, to1)
        m15 = metrics(s15, c15, cash1, to1)
        print(f"  {wname}: CAGR={m1['cagr']:5.1f}% | Sh1.5={m15['sharpe']:4.2f} | DD={m1['dd']:4.1f}% | Cal1.5={m15['calmar']:4.2f} | 2022={m1['r2022']:5.1f}%")

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")


if __name__ == "__main__":
    main()

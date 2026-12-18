"""Faz 3 #3 - Birlesik Trend/Rotasyon + Carry Portfoy Sentezi (N_trials=8, IS 2021-01-01 -> 2024-06-30)."""
import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz3")
import run_convexity_layer_a as m_conv
import pre_oos_audit_convexity as p_conv
import run_carry_layer_a as m_carry

LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")


def sim_portfolio(s_rot: pd.Series, s_car: pd.Series, w_rot: float, w_car: float, rebal_freq: str, cost_mult: float = 1.0):
    one_way_rebal = 0.0011 * cost_mult  # 11 bps 1.0x, 16.5 bps 1.5x on drift only
    cur_r, cur_c = w_rot, w_car
    d_ret, d_to = [], []
    for dt in s_rot.index:
        do_reb = False
        if rebal_freq == "Weekly" and dt.weekday() == 0:
            do_reb = True
        elif rebal_freq == "Monthly" and dt.is_month_start:
            do_reb = True
        to = 0.0
        if do_reb:
            to = abs(w_rot - cur_r) + abs(w_car - cur_c)
            cur_r, cur_c = w_rot, w_car
        rr = float(s_rot.loc[dt])
        rc = float(s_car.loc[dt])
        port_r = cur_r * rr + cur_c * rc - to * one_way_rebal
        d_ret.append(port_r)
        d_to.append(to)
        # Drift weights
        denom = 1.0 + cur_r * rr + cur_c * rc
        if denom > 0:
            cur_r = (cur_r * (1.0 + rr)) / denom
            cur_c = (cur_c * (1.0 + rc)) / denom

    s_p = pd.Series(d_ret, index=s_rot.index)
    yrs = len(s_p) / 365.25
    eq = (1.0 + s_p).cumprod()
    cagr = ((eq.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0
    vol = float(s_p.std(ddof=1) * math.sqrt(365.0) * 100.0)
    sh = float((s_p.mean() / s_p.std(ddof=1)) * math.sqrt(365.0)) if s_p.std(ddof=1) > 0 else 0.0
    pk = eq.cummax()
    dd = float(((pk - eq) / pk).max() * 100.0)
    cal = cagr / dd if dd > 0 else 0.0
    r22 = float(((1.0 + s_p[s_p.index.year == 2022]).prod() - 1.0) * 100.0)
    r24 = float(((1.0 + s_p[s_p.index.year == 2024]).prod() - 1.0) * 100.0)
    return {
        "cagr": round(cagr, 2), "vol": round(vol, 2), "sh": round(sh, 2),
        "dd": round(dd, 2), "cal": round(cal, 2), "r22": round(r22, 2),
        "r24": round(r24, 2), "to": round((sum(d_to) / yrs) * 100.0, 2),
        "gross_exp": round((w_rot * 25.0 + w_car * 35.7), 1)  # approx avg gross exposure %
    }


def main():
    idx_conv = pd.date_range("2020-06-01", "2024-06-30", freq="D", tz="UTC")
    eval_start = pd.Timestamp("2021-01-01", tz="UTC")
    d_conv = p_conv.load_universe_fixed(idx_conv)
    s_rot_1, _, _, _, _, _ = p_conv.sim_fixed_frac(d_conv, m_conv.CRYPTO_SYMS + m_conv.MT5_SYMS, idx_conv, eval_start, "Weekly", 0.25, 0, 1.0)
    s_rot_15, _, _, _, _, _ = p_conv.sim_fixed_frac(d_conv, m_conv.CRYPTO_SYMS + m_conv.MT5_SYMS, idx_conv, eval_start, "Weekly", 0.25, 0, 1.5)

    idx_car = pd.date_range("2020-12-01", "2024-06-30", freq="D", tz="UTC")
    d_car = m_carry.load_carry_data(idx_car)
    _, s_car_1, _ = m_carry.sim_carry(d_car, idx_car, eval_start, 0.5, 7, 0.05, 1.0)
    _, s_car_15, _ = m_carry.sim_carry(d_car, idx_car, eval_start, 0.5, 7, 0.05, 1.5)

    corr = float(s_rot_1.corr(s_car_1))
    print(f"ROTATION_vs_CARRY_DAILY_CORR: {corr:.3f}")

    configs = [
        (1.0, 0.0, "Weekly", "100/0|Pure_Rotation"),
        (0.0, 1.0, "Weekly", "0/100|Pure_Carry"),
        (0.7, 0.3, "Weekly", "70/30|Weekly"),
        (0.7, 0.3, "Monthly", "70/30|Monthly"),
        (0.5, 0.5, "Weekly", "50/50|Weekly"),
        (0.5, 0.5, "Monthly", "50/50|Monthly"),
        (0.3, 0.7, "Weekly", "30/70|Weekly"),
        (0.3, 0.7, "Monthly", "30/70|Monthly"),
    ]

    results = []
    ledger_lines = []
    for idx, (wr, wc, freq, name) in enumerate(configs, 1):
        m1 = sim_portfolio(s_rot_1, s_car_1, wr, wc, freq, 1.0)
        m15 = sim_portfolio(s_rot_15, s_car_15, wr, wc, freq, 1.5)
        results.append({"name": name, "m1": m1, "m15": m15})
        ledger_lines.append(json.dumps({
            "exp_id": f"SYN_LA_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
            "project": "Portfolio_Synthesis", "strategy_family": "FAMILY_PORTFOLIO",
            "layer": "cross", "hypothesis": name, "components": ["Convexity_Fixed25", "Carry_0.5x_7d"],
            "micro_params": {"w_rot": wr, "w_car": wc, "rebal": freq}, "instrument": "Multi12+Carry8",
            "timeframe": "D1", "data_source": "IS_2021_2024_06_30",
            "cost_model": "11bps_16.5bps_on_drift_only", "split_type": "IS_2021_2024_06_30",
            "metrics_is": {"1.0x": m1, "1.5x": m15, "corr": round(corr, 3)}, "metrics_oos": None,
            "status": "pass" if m15["sh"] >= 1.25 and m15["dd"] <= 10.0 else "fail",
            "megalord_role": "Portfolio Allocation", "notes": "No double-counting of sub-strategy turnover"
        }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    results.sort(key=lambda x: x["m15"]["cal"], reverse=True)
    for r in results:
        m, m15 = r["m1"], r["m15"]
        print(f"{r['name']:20s} | Gross={m['gross_exp']:4.1f}% | CAGR1.5={m15['cagr']:5.2f}% | Vol={m15['vol']:5.2f}% | Sh(1/1.5)={m['sh']:4.2f}/{m15['sh']:4.2f} | DD1.5={m15['dd']:5.2f}% | Cal1.5={m15['cal']:4.2f} | 2022={m15['r22']:5.2f}% | 2024H1={m15['r24']:5.2f}% | PortTO={m15['to']:4.2f}%")


if __name__ == "__main__":
    main()

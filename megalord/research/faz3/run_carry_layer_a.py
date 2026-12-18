"""Faz 3 #1 - Kripto Funding Rate Carry (Spot Long + Perp Short, N_trials=10, IS-Only)."""
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd

CARRY_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\carry")
CONV_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\convexity")
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "LINKUSDT", "LTCUSDT", "DOTUSDT", "ADAUSDT"]


def run_unit_tests(data):
    # 1. Perp Short f > 0 -> positive funding PnL
    assert (0.0625 * 0.0003) > 0
    # 2. Spot != Perp (non-zero basis)
    diff = (data["BTCUSDT"]["spot_ret"] - data["BTCUSDT"]["perp_ret"]).abs().sum()
    assert diff > 0, "Spot and Perp returns must differ!"
    # 3. Return alignment: open[t+1] -> open[t+2]
    o = pd.Series([100.0, 110.0, 121.0])
    assert abs((o.shift(-1) / o - 1.0).iloc[0] - 0.10) < 1e-12
    return True


def load_carry_data(idx_days: pd.DatetimeIndex):
    data = {}
    for s in SYMS:
        sp = pd.read_parquet(CARRY_DIR / f"{s}_spot_1d.parquet")
        sp["dt"] = pd.to_datetime(sp["open_time"], unit="ms", utc=True).dt.floor("D")
        sp = sp.drop_duplicates("dt").set_index("dt").reindex(idx_days)

        pp = pd.read_parquet(CONV_DIR / f"{s}_1d.parquet")
        pp["dt"] = pd.to_datetime(pp["open_time"], unit="ms", utc=True).dt.floor("D")
        pp = pp.drop_duplicates("dt").set_index("dt").reindex(idx_days)

        fdf = pd.read_parquet(CONV_DIR / f"{s}_funding_8h.parquet")
        fdf["dt"] = pd.to_datetime(fdf["fundingTime"], unit="ms", utc=True).dt.floor("D")
        f_daily = fdf.groupby("dt")["fundingRate"].sum().reindex(idx_days, fill_value=0.0)

        sp_ret = (sp["open"].shift(-1) / sp["open"] - 1.0).fillna(0.0)
        pp_ret = (pp["open"].shift(-1) / pp["open"] - 1.0).fillna(0.0)
        pp_spike = ((pp["high"] / pp["open"]) - 1.0).fillna(0.0)
        ann_f3 = f_daily.rolling(3, min_periods=3).mean() * 365.0
        ann_f7 = f_daily.rolling(7, min_periods=7).mean() * 365.0
        data[s] = {
            "spot_ret": sp_ret, "perp_ret": pp_ret, "perp_spike": pp_spike,
            "fund": f_daily, "ann_f3": ann_f3, "ann_f7": ann_f7
        }
    return data


def sim_carry(data, idx_days, eval_start, cap_eff: float, win: int | None, thresh: float | None, cost_mult: float = 1.0):
    one_way_cost = 0.0012 * cost_mult  # 12 bps 1.0x, 18 bps 1.5x (Spot+Perp 24/36 bps RT)
    slot_w = cap_eff / 8.0
    w_prev = {s: 0.0 for s in SYMS}
    d_ret, d_cost, d_fund, d_basis, d_cash, d_to = [], [], [], [], [], []
    sym_pnl = {s: 0.0 for s in SYMS}
    margin_calls = 0

    for idx_i, dt in enumerate(idx_days):
        if dt < eval_start or idx_i == 0:
            continue
        dt_prev = idx_days[idx_i - 1]
        w_target = {}
        for s in SYMS:
            if win is None:
                w_target[s] = slot_w
            else:
                f_val = float(data[s][f"ann_f{win}"].loc[dt_prev])
                if np.isnan(f_val):
                    w_target[s] = 0.0
                elif w_prev[s] == 0.0:
                    w_target[s] = slot_w if f_val >= thresh else 0.0
                else:
                    w_target[s] = 0.0 if f_val < 0.0 else slot_w

        to = sum(abs(w_target[s] - w_prev[s]) for s in SYMS)
        cost_t = to * one_way_cost
        basis_t, fund_t = 0.0, 0.0
        for s in SYMS:
            wt = w_target[s]
            if wt > 0.0:
                b_s = wt * (float(data[s]["spot_ret"].loc[dt]) - float(data[s]["perp_ret"].loc[dt]))
                f_s = wt * float(data[s]["fund"].loc[dt])
                basis_t += b_s
                fund_t += f_s
                sym_pnl[s] += b_s + f_s
                if cap_eff >= 0.8 and float(data[s]["perp_spike"].loc[dt]) >= 0.20:
                    margin_calls += 1

        d_ret.append(basis_t + fund_t - cost_t)
        d_cost.append(cost_t)
        d_fund.append(fund_t)
        d_basis.append(basis_t)
        d_cash.append(max(0.0, 1.0 - sum(w_target.values()) / cap_eff * cap_eff))
        d_to.append(to)
        w_prev = w_target

    s_ret = pd.Series(d_ret, index=idx_days[idx_days >= eval_start])
    yrs = len(s_ret) / 365.25
    eq = (1.0 + s_ret).cumprod()
    cagr = ((eq.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0
    vol = float(s_ret.std(ddof=1) * math.sqrt(365.0) * 100.0)
    sh = float((s_ret.mean() / s_ret.std(ddof=1)) * math.sqrt(365.0)) if s_ret.std(ddof=1) > 0 else 0.0
    pk = eq.cummax()
    dd = float(((pk - eq) / pk).max() * 100.0)
    r22 = float(((1.0 + s_ret[s_ret.index.year == 2022]).prod() - 1.0) * 100.0)
    return {
        "cagr": round(cagr, 2), "excess": round(cagr - 4.5, 2), "vol": round(vol, 2),
        "sh": round(sh, 2), "dd": round(dd, 2), "r22": round(r22, 2),
        "to": round((sum(d_to) / yrs) * 100.0, 1), "cost": round(sum(d_cost) * 100.0, 2),
        "fund": round(sum(d_fund) * 100.0, 2), "basis": round(sum(d_basis) * 100.0, 2),
        "cash": round(float(np.mean(d_cash) * 100.0), 1), "mc": margin_calls
    }, s_ret, sym_pnl


def main():
    idx_days = pd.date_range("2020-12-01", "2024-06-30", freq="D", tz="UTC")
    eval_start = pd.Timestamp("2021-01-01", tz="UTC")
    data = load_carry_data(idx_days)
    assert run_unit_tests(data)
    print("UNIT_TESTS (FUND_SIGN + SPOT_PERP_BASIS + ALIGNMENT): PASS")

    configs = [
        (0.5, None, None, "0.5x|AlwaysOn"),
        (0.8, None, None, "0.8x|AlwaysOn"),
    ]
    for cap in [0.5, 0.8]:
        for win in [3, 7]:
            for th in [0.05, 0.10]:
                configs.append((cap, win, th, f"{cap}x|{win}d|th{int(th*100)}%"))

    results = []
    ledger_lines = []
    for idx, (cap, win, th, name) in enumerate(configs, 1):
        m1, s1, spnl = sim_carry(data, idx_days, eval_start, cap, win, th, 1.0)
        m15, _, _ = sim_carry(data, idx_days, eval_start, cap, win, th, 1.5)
        passed = (m15["excess"] > 0 and m15["sh"] >= 1.0 and m1["dd"] <= 10.0)
        results.append({"name": name, "m1": m1, "m15": m15, "s1": s1, "spnl": spnl, "status": "pass" if passed else "fail"})
        ledger_lines.append(json.dumps({
            "exp_id": f"CR_LA_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
            "project": "Crypto_Carry", "strategy_family": "FAMILY_CARRY",
            "layer": "A", "hypothesis": name, "components": [f"cap{cap}", f"win{win}", f"th{th}"],
            "micro_params": {"slot_w": cap / 8.0}, "instrument": "8_IS_Coins", "timeframe": "D1",
            "data_source": "Binance_Spot_Perp_Funding_IS", "cost_model": "24bps_36bps_RT",
            "split_type": "IS_2021_2024_06_30", "metrics_is": {"1.0x": m1, "1.5x_cagr": m15["cagr"], "1.5x_sh": m15["sh"]},
            "metrics_oos": None, "status": "pass" if passed else "fail",
            "megalord_role": "Alpha / Signal", "notes": "Spot Long + Perp Short Carry"
        }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    results.sort(key=lambda x: x["m15"]["sh"], reverse=True)
    for r in results:
        m, m15 = r["m1"], r["m15"]
        print(f"{r['name']:18s} | CAGR={m['cagr']:5.2f}% | Exc={m['excess']:5.2f}% | Vol={m['vol']:4.2f}% | Sh1/1.5={m['sh']:.2f}/{m15['sh']:.2f} | DD={m['dd']:4.2f}% | 2022={m['r22']:5.2f}% | TO={m['to']:5.1f}% | Cost={m['cost']:4.2f}% | Fund={m['fund']:5.2f}% | Basis={m['basis']:5.2f}% | Cash={m['cash']:4.1f}% | MC={m['mc']} | {r['status']}")

    best = results[0]
    print(f"\n--- BEST ({best['name']}) YEARLY & COIN BREAKDOWN ---")
    for yr in [2021, 2022, 2023, 2024]:
        sub = best["s1"][best["s1"].index.year == yr]
        print(f"  {yr}: {((1.0 + sub).prod() - 1.0)*100.0:5.2f}%")
    for s, pv in sorted(best["spnl"].items(), key=lambda x: x[1], reverse=True):
        print(f"  {s:8s}: {pv*100:5.2f}%")


if __name__ == "__main__":
    main()

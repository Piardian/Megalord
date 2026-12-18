"""Faz 3 #2 - ETF NAV Mean-Reversion Katman A (N_trials=8, IS 2018-01-02 -> 2023-12-31)."""
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd

NAV_CSV = next(Path(r"C:\Users\piard\Documents\Codex\2026-11-07\i-statistiksel-arbitraj-statarb-pairs\outputs\etf_research\nav_economics").rglob("matched_nav_prices.csv"))
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")


def test_return_alignment():
    # Signal at t -> position entered at close[t+1] -> earns return close[t+1] -> close[t+2]
    c = pd.Series([100.0, 110.0, 121.0])
    sig_t = pd.Series([1, 0, 0])
    pos_t1 = sig_t.shift(1).fillna(0)  # active at t+1
    ret_t1_t2 = (c.shift(-1) / c - 1.0).fillna(0.0)
    pnl = pos_t1 * ret_t1_t2
    assert pnl.iloc[0] == 0.0 and abs(pnl.iloc[1] - 0.10) < 1e-12
    return True


def sim_etf(df: pd.DataFrame, sym: str, mode: str, thresh_type: str, cost_mult: float = 1.0):
    c = df[f"{sym}_close"].values
    nav = df[f"{sym}_nav"].values
    dev = (c - nav) / nav  # >0 premium, <0 discount
    s_dev = pd.Series(dev)
    z20 = ((s_dev - s_dev.rolling(20, min_periods=20).mean()) / s_dev.rolling(20, min_periods=20).std(ddof=1).replace(0, np.nan)).values

    one_way = 0.0002 * cost_mult  # 2 bps 1.0x, 3 bps 1.5x
    daily_borrow = 0.005 / 252.0

    n = len(df)
    pos = np.zeros(n)  # pos[t] is held from close[t] to close[t+1]
    for t in range(20, n - 2):
        # Signal at close[t] -> entered at close[t+1]
        d = dev[t]
        z = z20[t]
        if np.isnan(z):
            continue
        sig = 0
        if thresh_type == "5bps":
            if d < -0.0005:
                sig = 1
            elif d > 0.0005 and mode == "LongShort":
                sig = -1
        else:  # Z1.5
            if z < -1.5:
                sig = 1
            elif z > 1.5 and mode == "LongShort":
                sig = -1
        pos[t + 1] = sig

    ret_next = np.zeros(n)
    ret_next[:-1] = (c[1:] / c[:-1]) - 1.0
    to = np.abs(np.diff(pos, prepend=0.0))
    borrow = np.where(pos < 0, daily_borrow, 0.0)
    daily_net = pos * ret_next - to * one_way - borrow
    daily_gross = pos * ret_next

    # Trade-level stats
    trades_g, trades_n = [], []
    cur_g, cur_n, in_tr = 0.0, 0.0, False
    for t in range(1, n - 1):
        if to[t] > 0 and pos[t] != 0 and not in_tr:
            in_tr = True
            cur_g, cur_n = daily_gross[t], daily_net[t]
        elif in_tr:
            cur_g += daily_gross[t]
            cur_n += daily_net[t]
            if pos[t + 1] != pos[t]:
                trades_g.append(cur_g * 10000.0)
                trades_n.append(cur_n * 10000.0)
                in_tr = False

    s_ret = pd.Series(daily_net, index=pd.to_datetime(df["date"]))
    yrs = len(s_ret) / 252.0
    eq = (1.0 + s_ret).cumprod()
    cagr = ((eq.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0
    vol = float(s_ret.std(ddof=1) * math.sqrt(252.0) * 100.0)
    sh = float((s_ret.mean() / s_ret.std(ddof=1)) * math.sqrt(252.0)) if s_ret.std(ddof=1) > 0 else 0.0
    pk = eq.cummax()
    dd = float(((pk - eq) / pk).max() * 100.0)
    cal = cagr / dd if dd > 0 else 0.0
    nt = len(trades_n)
    wr = float(np.mean(np.array(trades_n) > 0) * 100.0) if nt else 0.0
    gbps = float(np.mean(trades_g)) if nt else 0.0
    nbps = float(np.mean(trades_n)) if nt else 0.0
    t_st = float(np.mean(trades_n) / (np.std(trades_n, ddof=1) / math.sqrt(nt))) if nt > 1 and np.std(trades_n, ddof=1) > 0 else 0.0
    return {
        "cagr": round(cagr, 2), "vol": round(vol, 2), "sh": round(sh, 2),
        "dd": round(dd, 2), "cal": round(cal, 2), "n": nt,
        "exp": round(float(np.mean(pos != 0) * 100.0), 1), "wr": round(wr, 1),
        "gbps": round(gbps, 1), "nbps": round(nbps, 1), "t": round(t_st, 2),
        "to": round((np.sum(to) / yrs) * 100.0, 1)
    }, s_ret


def main():
    assert test_return_alignment()
    print("UNIT_TEST (RETURN_ALIGNMENT): PASS")
    df = pd.read_csv(NAV_CSV)
    df = df[(df["date"] >= "2018-01-02") & (df["date"] <= "2023-12-31")].reset_index(drop=True)

    results = []
    ledger_lines = []
    idx = 0
    for sym in ["spy", "ivv"]:
        for mode in ["DiscountOnly", "LongShort"]:
            for th in ["5bps", "Z1.5"]:
                idx += 1
                m1, s1 = sim_etf(df, sym, mode, th, 1.0)
                m15, s15 = sim_etf(df, sym, mode, th, 1.5)
                name = f"{sym.upper()}|{mode}|{th}"
                results.append({"name": name, "m1": m1, "m15": m15, "s15": s15})
                ledger_lines.append(json.dumps({
                    "exp_id": f"ETF_LA_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
                    "project": "ETF_NAV_MR", "strategy_family": "FAMILY_STAT_QUANT",
                    "layer": "A", "hypothesis": name, "components": [sym.upper(), mode, th],
                    "micro_params": {"z_win": 20, "borrow": "0.5%"}, "instrument": sym.upper(),
                    "timeframe": "D1", "data_source": "matched_nav_prices_IS_2018_2023",
                    "cost_model": "2bps_3bps_1way_plus_borrow", "split_type": "IS_2018_2023",
                    "metrics_is": {"1.0x": m1, "1.5x": m15}, "metrics_oos": None,
                    "status": "pass" if m15["sh"] >= 0.80 and m15["cagr"] > 0 else "fail",
                    "megalord_role": "Alpha / Signal", "notes": "Close[t] -> Pos[t+1] -> Ret[t+1..t+2]"
                }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    results.sort(key=lambda x: x["m15"]["sh"], reverse=True)
    for r in results:
        m, m15 = r["m1"], r["m15"]
        print(f"{r['name']:24s} | CAGR(1/1.5)={m['cagr']:5.2f}%/{m15['cagr']:5.2f}% | Vol={m['vol']:4.2f}% | Sh(1/1.5)={m['sh']:4.2f}/{m15['sh']:4.2f} | DD={m15['dd']:4.2f}% | Cal1.5={m15['cal']:4.2f} | N={m['n']:3d} | Exp={m['exp']:4.1f}% | WR={m['wr']:4.1f}% | Gr={m['gbps']:5.1f} | Net(1/1.5)={m['nbps']:5.1f}/{m15['nbps']:5.1f} | t={m['t']:4.2f} | TO={m['to']:6.1f}%")

    best = results[0]
    print(f"\n--- BEST ({best['name']}) YEARLY (1.5x) ---")
    for yr in range(2018, 2024):
        sub = best["s15"][best["s15"].index.year == yr]
        print(f"  {yr}: {((1.0 + sub).prod() - 1.0)*100.0:5.2f}%")


if __name__ == "__main__":
    main()

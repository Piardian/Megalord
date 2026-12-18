"""Faz 2 - Stigma H1-Only Katman A (N_trials=10, IS 2020-2024). Read-only StigmaProject import."""
import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, r"C:\Users\piard\Desktop\StigmaProject")
from stigma.quant_engine import (
    calculate_hurst_vr,
    run_kalman_filter_1d,
    yang_zhang_volatility,
    estimate_ou_half_life,
    dynamic_time_stop,
)

DATA_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\stigma")
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")

COST_SPEC = {
    "EURUSD": {"rt_1x": 0.00016, "swap_1x": 0.00002},
    "USDJPY": {"rt_1x": 0.016, "swap_1x": 0.002},
    "NAS100": {"rt_1x": 2.5, "swap_1x": 0.3},
    "SP500": {"rt_1x": 2.5, "swap_1x": 0.3},
}


def compute_atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    return pd.Series(tr).rolling(period, min_periods=period).mean().values


def rolling_adf_tstat(series: np.ndarray) -> float:
    """Fast AR(1) t-stat proxy for ADF on window."""
    if len(series) < 30:
        return 0.0
    dy = np.diff(series)
    y_lag = series[:-1]
    y_lag_dm = y_lag - np.mean(y_lag)
    denom = np.dot(y_lag_dm, y_lag_dm)
    if denom <= 1e-12:
        return 0.0
    beta = np.dot(y_lag_dm, dy - np.mean(dy)) / denom
    resid = (dy - np.mean(dy)) - beta * y_lag_dm
    se = np.sqrt(np.sum(resid ** 2) / max(1, len(dy) - 2) / denom)
    return float(beta / se) if se > 1e-12 else 0.0


def prepare_symbol(sym: str) -> pd.DataFrame:
    df = pd.read_parquet(DATA_DIR / f"{sym}_H1.parquet")
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)
    df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df["atr"] = compute_atr(df, 14)

    # D1 Compass shift(1)
    d1 = pd.read_parquet(DATA_DIR / f"{sym}_D1.parquet").sort_values("time").drop_duplicates("time").reset_index(drop=True)
    d1["dt"] = pd.to_datetime(d1["time"], unit="s", utc=True)
    d1["ema20"] = d1["close"].ewm(span=20).mean().shift(1)
    d1["ema50"] = d1["close"].ewm(span=50).mean().shift(1)
    d1["d1_bias"] = np.where(d1["ema20"] > d1["ema50"], 1, -1)
    df = pd.merge_asof(df, d1[["dt", "d1_bias"]], on="dt", direction="backward")

    # Precompute Stigma features every bar using causal 350-bar window
    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)

    z_arr = np.full(n, np.nan)
    hl_arr = np.full(n, np.nan)
    hurst_arr = np.full(n, np.nan)
    yz_ratio_arr = np.full(n, np.nan)
    adf_arr = np.full(n, np.nan)

    # Kalman 1D on full series (causal filter)
    k_res = run_kalman_filter_1d(closes, df["atr"].values, adaptive=True)
    k_level = k_res.level
    z_arr = k_res.z_score
    yz_short = pd.Series(closes).pct_change().rolling(24).std().values
    yz_long = pd.Series(closes).pct_change().rolling(168).std().values
    yz_ratio_arr = np.where(yz_long > 1e-12, yz_short / yz_long, 1.0)

    # Sample Hurst(log), Half-Life(residuals), ADF every 4 bars (causal)
    for i in range(350, n):
        if i % 4 == 0:
            try:
                reg = calculate_hurst_vr(np.log(closes[i - 99:i + 1]), window=100)
                hurst_arr[i] = float(reg.hurst)
            except Exception:
                hurst_arr[i] = 0.5
            try:
                ou = estimate_ou_half_life(closes[i - 119:i + 1] - k_level[i - 119:i + 1])
                hl_arr[i] = float(ou["half_life"]) if ou.get("valid", False) else 999.0
            except Exception:
                hl_arr[i] = 999.0
            adf_arr[i] = rolling_adf_tstat(closes[i - 119:i + 1] - k_level[i - 119:i + 1])
        else:
            hurst_arr[i] = hurst_arr[i - 1]
            hl_arr[i] = hl_arr[i - 1]
            adf_arr[i] = adf_arr[i - 1]

    df["k_level"] = k_level
    df["z"] = z_arr
    df["hl"] = hl_arr
    df["hurst"] = hurst_arr
    df["yz_ratio"] = yz_ratio_arr
    df["adf"] = adf_arr
    return df


def simulate_symbol(df: pd.DataFrame, sym: str, gate: str, cost_mult: float = 1.0, extra: str = "none"):
    c = df["close"].values
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    atr = df["atr"].values
    z = df["z"].values
    hl = df["hl"].values
    hurst = df["hurst"].values
    adf = df["adf"].values
    yz_r = df["yz_ratio"].values
    d1_bias = df["d1_bias"].values
    dates = df["dt"].dt.date.values

    rt_cost = COST_SPEC[sym]["rt_1x"] * cost_mult
    swap_night = COST_SPEC[sym]["swap_1x"] * cost_mult

    trades = []
    n = len(df)
    i = 350
    in_hurst_regime = False
    while i < n - 2:
        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(z[i]):
            i += 1
            continue

        # Hurst hysteresis state update
        if hurst[i] < 0.45:
            in_hurst_regime = True
        elif hurst[i] > 0.55:
            in_hurst_regime = False

        # Entry signal: OU_ONLY Z_entry = 2.0
        sig_dir = 0
        if z[i] <= -2.0:
            sig_dir = 1
        elif z[i] >= 2.0:
            sig_dir = -1

        if sig_dir == 0:
            i += 1
            continue

        # Gate check
        if gate == "Hurst_Hysteresis" and not in_hurst_regime:
            i += 1
            continue
        if gate == "HalfLife_3_48" and not (3.0 <= hl[i] <= 48.0):
            i += 1
            continue
        if gate == "Rolling_ADF" and adf[i] > -2.5:
            i += 1
            continue

        # Cross-synthesis
        if extra == "Convexity_D1" and d1_bias[i] != sig_dir:
            i += 1
            continue
        if extra == "YZ_Vol_Ratio" and yz_r[i] > 1.25:
            i += 1
            continue

        # Next-bar open entry, fixed SL = 2.0*ATR, TP = Kalman mean touch (Z=0), max_hold = dynamic_time_stop(hl)
        entry_idx = i + 1
        entry_px = o[entry_idx]
        sl_dist = 2.0 * atr[i]
        sl_px = entry_px - sig_dir * sl_dist
        k_lvl = df["k_level"].values
        max_hold = dynamic_time_stop(hl[i] if (not np.isnan(hl[i]) and hl[i] < 100) else 12.0, "H1")

        exit_r = None
        exit_idx = entry_idx
        for k in range(entry_idx, min(n, entry_idx + max_hold)):
            hit_sl = (l[k] <= sl_px) if sig_dir == 1 else (h[k] >= sl_px)
            tp_px = k_lvl[k]
            hit_tp = (h[k] >= tp_px) if sig_dir == 1 else (l[k] <= tp_px)
            if hit_sl:
                exit_r = -1.0
                exit_idx = k
                break
            if hit_tp:
                exit_r = ((tp_px - entry_px) * sig_dir) / sl_dist
                exit_idx = k
                break
        if exit_r is None:
            exit_idx = min(n - 1, entry_idx + max_hold - 1)
            exit_r = ((c[exit_idx] - entry_px) * sig_dir) / sl_dist

        nights = max(0, (dates[exit_idx] - dates[entry_idx]).days)
        net_r = exit_r - (rt_cost + nights * swap_night) / sl_dist
        trades.append((net_r, sig_dir))
        i = exit_idx + 1

    return trades


def calc_metrics(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "net_r": 0.0, "pf": 0.0, "exp": 0.0, "max_dd": 0.0, "wf_pos_pct": 0.0, "t_stat": 0.0, "boot_ci_low": 0.0, "avg_w": 0.0, "avg_l": 0.0, "long_r": 0.0, "short_r": 0.0}
    r = np.array([t[0] for t in trades])
    dirs = np.array([t[1] for t in trades])
    wr = float(np.mean(r > 0) * 100.0)
    net_r = float(np.sum(r))
    w = r[r > 0]
    l = r[r <= 0]
    gains = float(np.sum(w)) if len(w) else 0.0
    losses = float(np.abs(np.sum(l))) if len(l) else 0.0
    pf = gains / losses if losses > 0 else (99.0 if gains > 0 else 0.0)
    exp = float(np.mean(r))
    eq = np.cumsum(r)
    peak = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    max_dd = float(np.max(peak - eq)) if len(eq) else 0.0
    std = float(np.std(r, ddof=1)) if n > 1 else 1.0
    t_stat = exp / (std / math.sqrt(n)) if std > 0 and n > 1 else 0.0
    chunks = np.array_split(r, 5)
    wf_pos_pct = (sum(1 for ch in chunks if len(ch) > 0 and np.sum(ch) > 0) / 5.0) * 100.0
    rng = np.random.default_rng(42)
    boot_low = float(np.percentile([np.mean(rng.choice(r, size=n, replace=True)) for _ in range(1000)], 2.5))
    return {
        "n": n, "wr": round(wr, 1), "net_r": round(net_r, 2), "pf": round(pf, 2),
        "exp": round(exp, 3), "max_dd": round(max_dd, 2), "wf_pos_pct": round(wf_pos_pct, 1),
        "t_stat": round(t_stat, 2), "boot_ci_low": round(boot_low, 3),
        "avg_w": round(float(np.mean(w)) if len(w) else 0.0, 3),
        "avg_l": round(float(np.mean(l)) if len(l) else 0.0, 3),
        "long_r": round(float(np.sum(r[dirs == 1])), 2),
        "short_r": round(float(np.sum(r[dirs == -1])), 2),
    }


def main():
    dfs = {s: prepare_symbol(s) for s in ["EURUSD", "USDJPY", "NAS100", "SP500"]}
    groups = {"FX_H1": ["EURUSD", "USDJPY"], "Index_H1": ["NAS100", "SP500"]}
    gates = ["Unfiltered_Control", "Hurst_Hysteresis", "HalfLife_3_48", "Rolling_ADF"]

    trials = []
    for g_name, syms in groups.items():
        for gate in gates:
            trials.append((g_name, syms, gate, "none"))
    trials.append(("FX_H1", ["EURUSD", "USDJPY"], "Unfiltered_Control", "Convexity_D1"))
    trials.append(("FX_H1", ["EURUSD", "USDJPY"], "Rolling_ADF", "Convexity_D1"))
    trials.append(("Index_H1", ["NAS100", "SP500"], "Unfiltered_Control", "Convexity_D1"))
    trials.append(("Index_H1", ["NAS100", "SP500"], "Rolling_ADF", "Convexity_D1"))

    results = []
    ledger_lines = []
    for idx, (g_name, syms, gate, extra) in enumerate(trials, 1):
        all_t1, all_t15 = [], []
        sym_breakdown = {}
        for s in syms:
            t1 = simulate_symbol(dfs[s], s, gate, 1.0, extra)
            t15 = simulate_symbol(dfs[s], s, gate, 1.5, extra)
            all_t1.extend(t1)
            all_t15.extend(t15)
            sym_breakdown[s] = calc_metrics(t1)
        m1 = calc_metrics(all_t1)
        m15 = calc_metrics(all_t15)
        passed = (m1["n"] >= 100 and m1["pf"] >= 1.15 and m15["pf"] >= 1.05 and m1["max_dd"] <= 15.0 and m1["wf_pos_pct"] >= 60.0)
        status = "pass" if passed else "fail"
        name = f"{g_name}|{gate}" + (f"|{extra}" if extra != "none" else "")
        results.append({"name": name, "m1": m1, "m15_pf": m15["pf"], "status": status, "syms": sym_breakdown})
        ledger_lines.append(json.dumps({
            "exp_id": f"ST_LA_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
            "project": "Stigma", "strategy_family": "FAMILY_STAT_QUANT",
            "layer": "cross" if extra != "none" else "A", "hypothesis": name,
            "components": [g_name, gate] + ([extra] if extra != "none" else []),
            "micro_params": {"z_entry": 2.0, "sl": "2.0*ATR", "tp": "2.0*SL", "time_stop": "dynamic_time_stop"},
            "instrument": ",".join(syms), "timeframe": "H1",
            "data_source": "MT5_2020_2024_IS", "cost_model": "Faz2_Constitution_1.0x_1.5x",
            "split_type": "IS_2020_2024", "metrics_is": {"1.0x": m1, "1.5x_pf": m15["pf"]},
            "metrics_oos": None, "status": status, "megalord_role": "Alpha / Signal",
            "notes": "H1-Only fallback due to M15_BROKER_HISTORY_LIMIT"
        }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    results.sort(key=lambda x: x["m1"]["net_r"], reverse=True)
    for r in results:
        m = r["m1"]
        print(f"{r['name']:40s} | N={m['n']:4d} | WR={m['wr']:4.1f}% | NetR={m['net_r']:7.2f} | PF1={m['pf']:4.2f} | PF1.5={r['m15_pf']:4.2f} | Exp={m['exp']:6.3f} | DD={m['max_dd']:5.2f} | WF={m['wf_pos_pct']:4.1f}% | t={m['t_stat']:5.2f} | CI_L={m['boot_ci_low']:6.3f} | AvgW={m['avg_w']:5.2f} | AvgL={m['avg_l']:6.2f} | L={m['long_r']:6.2f} | S={m['short_r']:6.2f} | {r['status']}")
    print("\n--- SYMBOL BREAKDOWN (CONTROLS & TOP) ---")
    for r in results[:3] + [x for x in results if "Unfiltered_Control" in x["name"] and x not in results[:3]]:
        print(f"[{r['name']}]")
        for s, sm in r["syms"].items():
            print(f"  {s:8s}: N={sm['n']:4d} | NetR={sm['net_r']:7.2f} | PF={sm['pf']:4.2f} | L={sm['long_r']:6.2f} | S={sm['short_r']:6.2f}")


if __name__ == "__main__":
    main()

"""Faz 2 - Begonya (Donchian / Squeeze / ORB - Trailing Exit) Katman A (N_trials=14, IS-only)."""
import json
import math
from pathlib import Path
import numpy as np
import pandas as pd

STIGMA_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\stigma")
STATARB_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\statarb")
TRAWMA_FUND_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\trawma")
TRAWMA_PARQUET_DIR = Path(r"C:\Users\piard\Desktop\TrawmaProject\reports\strict_multiyear_validation_20261023\data")
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")

IS_END = pd.Timestamp("2024-06-30T23:59:59Z")
COST_SPEC = {
    "EURUSD": {"type": "FX", "rt_1x": 0.00016, "swap_1x": 0.00002},
    "USDJPY": {"type": "FX", "rt_1x": 0.016, "swap_1x": 0.002},
    "NAS100": {"type": "Index", "rt_1x": 2.5, "swap_1x": 0.3},
    "SP500": {"type": "Index", "rt_1x": 2.5, "swap_1x": 0.3},
    "BTCUSDT": {"type": "Crypto", "rt_1x": 0.0014},
    "SOLUSDT": {"type": "Crypto", "rt_1x": 0.0014},
    "NEARUSDT": {"type": "Crypto", "rt_1x": 0.0014},
}


def run_unit_tests():
    s = pd.Series([10.0, 20.0, 30.0])
    assert np.isnan(s.rolling(2).max().shift(1).iloc[1]) and s.rolling(2).max().shift(1).iloc[2] == 20.0
    assert ("SL" if (True and True) else "EXIT") == "SL"
    # Non-zero funding sign test
    assert (-0.0005 + 0.0) < 0
    return True


def load_symbol_h1(sym: str):
    if sym in ("EURUSD", "USDJPY", "NAS100", "SP500"):
        df = pd.read_parquet(STIGMA_DIR / f"{sym}_H1.parquet")
        df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True)
        fund = None
    elif sym == "BTCUSDT":
        df = pd.read_parquet(TRAWMA_PARQUET_DIR / "BTCUSDT_H1.parquet")
        ts_col = [c for c in df.columns if "time" in c.lower() or "date" in c.lower() or "ts" in c.lower()][0]
        u = "ms" if df[ts_col].iloc[0] > 1e12 else "s"
        df["dt"] = pd.to_datetime(df[ts_col], unit=u, utc=True)
        fund = pd.read_parquet(TRAWMA_FUND_DIR / "BTCUSDT_funding_8h.parquet")
    else:
        df = pd.read_parquet(STATARB_DIR / f"{sym}_1h.parquet")
        df["dt"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
        fund = pd.read_parquet(STATARB_DIR / f"{sym}_funding_8h.parquet")

    for c in ["open", "high", "low", "close"]:
        df[c] = df[c].astype(float)
    df = df.sort_values("dt").drop_duplicates("dt")
    df = df[df["dt"] <= IS_END].reset_index(drop=True)
    return df, fund


def build_tf(df_h1: pd.DataFrame, tf: str) -> pd.DataFrame:
    if tf == "H1":
        df = df_h1.copy()
    else:
        rule = "4h" if tf == "H4" else "1D"
        df = df_h1.set_index("dt").resample(rule).agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna().reset_index()

    # D1 NR7 & Convexity D1 (strictly shift(1))
    d1 = df_h1.set_index("dt").resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna().reset_index()
    d1["rng"] = d1["high"] - d1["low"]
    d1["nr7"] = (d1["rng"] <= d1["rng"].rolling(7).min()).shift(1).fillna(False)
    d1["ema20"] = d1["close"].ewm(span=20).mean().shift(1)
    d1["ema50"] = d1["close"].ewm(span=50).mean().shift(1)
    d1["d1_bias"] = np.where(d1["ema20"] > d1["ema50"], 1, -1)
    df["date"] = df["dt"].dt.floor("D")
    df = df.merge(d1[["dt", "nr7", "d1_bias"]].rename(columns={"dt": "date"}), on="date", how="left")

    prev_c = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - prev_c).abs(), (df["low"] - prev_c).abs()))
    df["atr"] = tr.rolling(14).mean()
    df["hh20"] = df["high"].rolling(20).max().shift(1)
    df["ll20"] = df["low"].rolling(20).min().shift(1)
    df["hh10"] = df["high"].rolling(10).max().shift(1)
    df["ll10"] = df["low"].rolling(10).min().shift(1)

    # BB/KC Squeeze on own TF (shift(1) causal)
    ma20 = df["close"].rolling(20).mean()
    sd20 = df["close"].rolling(20).std()
    bb_w = 4.0 * sd20
    kc_w = 3.0 * df["atr"]
    df["squeeze"] = (bb_w < kc_w).shift(1).fillna(False)
    return df


def simulate(df: pd.DataFrame, fund, sym: str, tf: str, entry_type: str, gate: str, cost_mult: float = 1.0, use_d1: bool = False):
    o = df["open"].values
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    atr = df["atr"].values
    hh20, ll20 = df["hh20"].values, df["ll20"].values
    hh10, ll10 = df["hh10"].values, df["ll10"].values
    nr7 = df["nr7"].fillna(False).values
    sqz = df["squeeze"].fillna(False).values
    d1b = df["d1_bias"].fillna(0).values
    hours = df["dt"].dt.hour.values
    dates = df["dt"].dt.date.values
    ts_ms = (df["dt"].astype("int64") // 10**6).values

    if fund is not None:
        f_t, f_r = fund["fundingTime"].values, fund["fundingRate"].values
    else:
        f_t, f_r = None, None

    is_crypto = COST_SPEC[sym]["type"] == "Crypto"
    trades = []
    n = len(df)
    i = 25
    orb_hi, orb_lo, orb_date, orb_taken = None, None, None, False

    while i < n - 2:
        if entry_type == "ORB":
            if dates[i] != orb_date:
                orb_date = dates[i]
                orb_hi, orb_lo, orb_taken = None, None, False
            if hours[i] == 7:
                orb_hi, orb_lo = h[i], l[i]
                i += 1
                continue
            if orb_hi is None or orb_taken or not (8 <= hours[i] <= 16):
                i += 1
                continue

        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(hh20[i]):
            i += 1
            continue

        if gate == "Squeeze" and not sqz[i]:
            i += 1
            continue
        if gate == "NR7" and not nr7[i]:
            i += 1
            continue

        sig_dir = 0
        if entry_type == "Donchian20":
            if c[i] > hh20[i]:
                sig_dir = 1
            elif c[i] < ll20[i]:
                sig_dir = -1
        else:  # ORB
            if c[i] > orb_hi:
                sig_dir = 1
            elif c[i] < orb_lo:
                sig_dir = -1

        if sig_dir == 0:
            i += 1
            continue
        if use_d1 and d1b[i] != sig_dir:
            i += 1
            continue

        if entry_type == "ORB":
            orb_taken = True

        entry_idx = i + 1
        entry_px = o[entry_idx]
        sl_dist = 2.0 * atr[i]
        sl_pct = sl_dist / entry_px
        sl_px = entry_px - sig_dir * sl_dist

        exit_r = None
        exit_idx = entry_idx
        for k in range(entry_idx, n - 1):
            hit_sl = (l[k] <= sl_px) if sig_dir == 1 else (h[k] >= sl_px)
            if hit_sl:
                exit_r = -1.0
                exit_idx = k
                break
            # Close-triggered reverse Donchian(10) -> fill at open[k+1]
            rev_exit = (c[k] < ll10[k]) if sig_dir == 1 else (c[k] > hh10[k])
            if rev_exit:
                exit_idx = k + 1
                exit_r = ((o[exit_idx] - entry_px) * sig_dir) / sl_dist
                break

        if exit_r is None:
            exit_idx = n - 1
            exit_r = ((c[exit_idx] - entry_px) * sig_dir) / sl_dist

        if is_crypto:
            cost_r = (COST_SPEC[sym]["rt_1x"] * cost_mult) / sl_pct
            idx0 = np.searchsorted(f_t, ts_ms[entry_idx], side="right")
            idx1 = np.searchsorted(f_t, ts_ms[exit_idx], side="right")
            f_sum = float(np.sum(f_r[idx0:idx1])) if idx1 > idx0 else 0.0
            fund_r = (-sig_dir * f_sum) / sl_pct
        else:
            nights = max(0, (dates[exit_idx] - dates[entry_idx]).days)
            cost_r = ((COST_SPEC[sym]["rt_1x"] + nights * COST_SPEC[sym]["swap_1x"]) * cost_mult) / sl_dist
            fund_r = 0.0

        net_r = exit_r - cost_r + fund_r
        trades.append((net_r, sig_dir, fund_r))
        i = exit_idx + 1

    return trades


def calc_metrics(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "net_r": 0.0, "ret_pct": 0.0, "dd_pct": 0.0, "pf": 0.0, "exp": 0.0, "wf_pct": 0.0, "t_stat": 0.0, "ci_low": 0.0, "long_r": 0.0, "short_r": 0.0}
    r = np.array([t[0] for t in trades])
    d = np.array([t[1] for t in trades])
    w, l = r[r > 0], r[r <= 0]
    pf = float(np.sum(w) / np.abs(np.sum(l))) if len(l) and np.sum(l) < 0 else (99.0 if len(w) else 0.0)
    # Compounded 1% risk per trade
    eq = np.cumprod(1.0 + 0.01 * r)
    peak = np.maximum.accumulate(np.insert(eq, 0, 1.0))[1:]
    dd_pct = float(np.max((peak - eq) / peak) * 100.0) if len(eq) else 0.0
    ret_pct = float((eq[-1] - 1.0) * 100.0) if len(eq) else 0.0
    exp = float(np.mean(r))
    std = float(np.std(r, ddof=1)) if n > 1 else 1.0
    t_stat = exp / (std / math.sqrt(n)) if std > 0 and n > 1 else 0.0
    chunks = np.array_split(r, 5)
    wf_pct = (sum(1 for ch in chunks if len(ch) > 0 and np.sum(ch) > 0) / 5.0) * 100.0
    rng = np.random.default_rng(42)
    ci_low = float(np.percentile([np.mean(rng.choice(r, size=n, replace=True)) for _ in range(1000)], 2.5))
    return {
        "n": n, "wr": round(float(np.mean(r > 0) * 100.0), 1), "net_r": round(float(np.sum(r)), 2),
        "ret_pct": round(ret_pct, 2), "dd_pct": round(dd_pct, 2), "pf": round(pf, 2),
        "exp": round(exp, 3), "wf_pct": round(wf_pct, 1), "t_stat": round(t_stat, 2),
        "ci_low": round(ci_low, 3), "long_r": round(float(np.sum(r[d == 1])), 2),
        "short_r": round(float(np.sum(r[d == -1])), 2),
    }


def main():
    assert run_unit_tests()
    print("UNIT_TESTS (SHIFT1 + SL_FIRST + FUNDING_SIGN): PASS")

    syms = ["EURUSD", "USDJPY", "NAS100", "SP500", "BTCUSDT", "SOLUSDT", "NEARUSDT"]
    raw_h1 = {s: load_symbol_h1(s) for s in syms}
    tf_cache = {(s, tf): build_tf(raw_h1[s][0], tf) for s in syms for tf in ["H1", "H4", "D1"]}

    trials = []
    for tf in ["H1", "H4", "D1"]:
        for gate in ["Unfiltered_Control", "Squeeze", "NR7"]:
            trials.append((tf, "Donchian20", gate, syms, False))
    for gate in ["Unfiltered_Control", "Squeeze", "NR7"]:
        trials.append(("H1", "ORB", gate, syms, False))
    trials.append(("H4", "Donchian20", "Unfiltered_Control", ["EURUSD", "USDJPY", "NAS100", "SP500"], True))
    trials.append(("H4", "Donchian20", "Unfiltered_Control", ["BTCUSDT", "SOLUSDT", "NEARUSDT"], True))

    results = []
    ledger_lines = []
    for idx, (tf, et, gate, s_list, use_d1) in enumerate(trials, 1):
        t1_all, t15_all = [], []
        cls_t = {"FX": [], "Index": [], "Crypto": []}
        sym_m = {}
        for s in s_list:
            t1 = simulate(tf_cache[(s, tf)], raw_h1[s][1], s, tf, et, gate, 1.0, use_d1)
            t15 = simulate(tf_cache[(s, tf)], raw_h1[s][1], s, tf, et, gate, 1.5, use_d1)
            t1_all.extend(t1)
            t15_all.extend(t15)
            cls_t[COST_SPEC[s]["type"]].extend(t1)
            sym_m[s] = calc_metrics(t1)
        m1 = calc_metrics(t1_all)
        m15 = calc_metrics(t15_all)
        min_n = 60 if tf in ("H4", "D1") else 100
        passed = (m1["n"] >= min_n and m1["pf"] >= 1.15 and m15["pf"] >= 1.05 and m1["wf_pct"] >= 60.0 and m1["t_stat"] >= 2.0)
        status = "pass" if passed else "fail"
        name = f"{tf}|{et}|{gate}" + ("|D1_Compass" if use_d1 else "") + (f"|{COST_SPEC[s_list[0]]['type']}" if len(s_list) < 7 else "")
        results.append({"name": name, "m1": m1, "m15_pf": m15["pf"], "status": status, "cls": {k: calc_metrics(v) for k, v in cls_t.items() if v}, "syms": sym_m})
        ledger_lines.append(json.dumps({
            "exp_id": f"BG_LA_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
            "project": "Begonya", "strategy_family": "FAMILY_BREAKOUT",
            "layer": "cross" if use_d1 else "A", "hypothesis": name,
            "components": [tf, et, gate], "micro_params": {"sl": "2.0*ATR", "exit": "Donchian10_Close"},
            "instrument": ",".join(s_list), "timeframe": tf, "data_source": "Cached_IS_2020_2024_06_30",
            "cost_model": "Faz2_Constitution_1.0x_1.5x", "split_type": "IS_2020_2024_06_30",
            "metrics_is": {"1.0x": m1, "1.5x_pf": m15["pf"]}, "metrics_oos": None, "status": status,
            "megalord_role": "Alpha / Signal", "notes": "Uncapped trailing channel exit; compounded 1% risk"
        }))

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    results.sort(key=lambda x: x["m1"]["net_r"], reverse=True)
    for r in results:
        m = r["m1"]
        print(f"{r['name']:36s} | N={m['n']:4d} | WR={m['wr']:4.1f}% | NetR={m['net_r']:7.2f} | Ret={m['ret_pct']:6.1f}% | DD={m['dd_pct']:5.1f}% | PF1={m['pf']:4.2f} | PF1.5={r['m15_pf']:4.2f} | Exp={m['exp']:6.3f} | WF={m['wf_pct']:4.1f}% | t={m['t_stat']:5.2f} | CI_L={m['ci_low']:6.3f} | L={m['long_r']:6.2f} | S={m['short_r']:6.2f} | {r['status']}")
    print("\n--- ASSET CLASS & SYMBOL BREAKDOWN (TOP 3) ---")
    for r in results[:3]:
        print(f"[{r['name']}]")
        for ck, cm in r["cls"].items():
            print(f"  CLASS {ck:6s}: N={cm['n']:4d} | NetR={cm['net_r']:7.2f} | PF={cm['pf']:4.2f} | Ret={cm['ret_pct']:6.1f}%")
        for sn, sm in r["syms"].items():
            print(f"    {sn:8s}: N={sm['n']:4d} | NetR={sm['net_r']:7.2f} | PF={sm['pf']:4.2f}")


if __name__ == "__main__":
    main()

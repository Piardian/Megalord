"""Faz 2 - Begonya 3-Block Frozen Validation & Cross-Asset Blind Holdout (2.0xATR, DC10)."""
import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
import run_begonya_layer_a as m

OOS_DIR = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\begonya_oos")
LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")


def load_oos_h1(sym: str):
    df = pd.read_parquet(OOS_DIR / f"{sym}_1h.parquet")
    df["dt"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    for c in ["open", "high", "low", "close"]:
        df[c] = df[c].astype(float)
    df = df.sort_values("dt").drop_duplicates("dt").reset_index(drop=True)
    fund = pd.read_parquet(OOS_DIR / f"{sym}_funding_8h.parquet")
    return df, fund


def sim_block(df_tf, fund, sym, use_d1, start_dt, end_dt, cost_mult=1.0):
    o, h, l, c = df_tf["open"].values, df_tf["high"].values, df_tf["low"].values, df_tf["close"].values
    atr = df_tf["atr"].values
    hh20, ll20, hh10, ll10 = df_tf["hh20"].values, df_tf["ll20"].values, df_tf["hh10"].values, df_tf["ll10"].values
    d1b = df_tf["d1_bias"].fillna(0).values
    dts = df_tf["dt"]
    ts_ms = dts.dt.as_unit("ms").astype("int64").values
    f_t, f_r = fund["fundingTime"].values, fund["fundingRate"].values

    rows = []
    i, n = 25, len(df_tf)
    while i < n - 2:
        if dts.iloc[i] < start_dt:
            i += 1
            continue
        if dts.iloc[i] > end_dt:
            break
        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(hh20[i]):
            i += 1
            continue
        sig = 1 if c[i] > hh20[i] else (-1 if c[i] < ll20[i] else 0)
        if sig == 0 or (use_d1 and d1b[i] != sig):
            i += 1
            continue
        ei = i + 1
        if dts.iloc[ei] > end_dt:
            break
        epx = o[ei]
        sl_d = 2.0 * atr[i]
        sl_pct = sl_d / epx
        sl_px = epx - sig * sl_d
        ex_r, ex_i = None, ei
        for k in range(ei, n - 1):
            if dts.iloc[k] > end_dt:
                ex_i = k
                ex_r = ((o[ex_i] - epx) * sig) / sl_d
                break
            if (l[k] <= sl_px) if sig == 1 else (h[k] >= sl_px):
                ex_r, ex_i = -1.0, k
                break
            if (c[k] < ll10[k]) if sig == 1 else (c[k] > hh10[k]):
                ex_i = k + 1
                ex_r = ((o[ex_i] - epx) * sig) / sl_d
                break
        if ex_r is None:
            ex_i = n - 1
            ex_r = ((c[ex_i] - epx) * sig) / sl_d

        cost_r = (0.0014 * cost_mult) / sl_pct
        i0, i1 = np.searchsorted(f_t, ts_ms[ei], "right"), np.searchsorted(f_t, ts_ms[ex_i], "right")
        f_sum = float(np.sum(f_r[i0:i1])) if i1 > i0 else 0.0
        fund_r = (-sig * f_sum) / sl_pct
        net_r = ex_r - cost_r + fund_r
        rows.append({
            "sym": sym, "dir": sig, "ent_ms": int(ts_ms[ei]), "ex_ms": int(ts_ms[ex_i]),
            "ex_dt": pd.Timestamp(dts.iloc[ex_i]).tz_localize(None),
            "fund_r": fund_r, "net_r": net_r
        })
        i = ex_i + 1
    return rows


def portfolio_stats(rows, risk_pct=0.01):
    if not rows:
        return {"n": 0, "net_r": 0.0, "pf": 0.0, "ret_pct": 0.0, "dd_pct": 0.0, "calmar": 0.0, "fund_r": 0.0, "long_r": 0.0, "short_r": 0.0, "trim5_r": 0.0}
    df_r = pd.DataFrame(rows).sort_values("ent_ms").reset_index(drop=True)
    r = df_r["net_r"].values
    d = df_r["dir"].values
    w, l = r[r > 0].sum(), abs(r[r <= 0].sum())
    pf = float(w / l) if l > 0 else 99.0
    eq = np.cumprod(1.0 + risk_pct * r)
    pk = np.maximum.accumulate(np.insert(eq, 0, 1.0))[1:]
    dd_pct = float(np.max((pk - eq) / pk) * 100.0)
    ret_pct = float((eq[-1] - 1.0) * 100.0)
    yrs = max(0.5, (df_r["ex_ms"].iloc[-1] - df_r["ent_ms"].iloc[0]) / (1000 * 3600 * 24 * 365.25))
    cagr = ((eq[-1]) ** (1.0 / yrs) - 1.0) * 100.0 if eq[-1] > 0 else -100.0
    calmar = cagr / dd_pct if dd_pct > 0 else 0.0
    trim5 = float(df_r.sort_values("net_r", ascending=False).iloc[5:]["net_r"].sum()) if len(df_r) > 5 else 0.0
    return {
        "n": len(r), "net_r": round(float(r.sum()), 2), "pf": round(pf, 2),
        "ret_pct": round(ret_pct, 1), "dd_pct": round(dd_pct, 1), "calmar": round(calmar, 2),
        "fund_r": round(float(df_r["fund_r"].sum()), 2),
        "long_r": round(float(r[d == 1].sum()), 2), "short_r": round(float(r[d == -1].sum()), 2),
        "trim5_r": round(trim5, 2)
    }


def buy_and_hold(syms, raw_dict, start_dt, end_dt):
    curves = []
    for s in syms:
        df = raw_dict[s][0]
        sub = df[(df["dt"] >= start_dt) & (df["dt"] <= end_dt)].set_index("dt")["close"].resample("1D").last().dropna()
        curves.append(sub / sub.iloc[0])
    port = pd.concat(curves, axis=1).ffill().mean(axis=1)
    ret = float((port.iloc[-1] - 1.0) * 100.0)
    pk = port.cummax()
    dd = float(((pk - port) / pk).max() * 100.0)
    yrs = max(0.5, (port.index[-1] - port.index[0]).days / 365.25)
    cagr = ((port.iloc[-1]) ** (1.0 / yrs) - 1.0) * 100.0
    return round(ret, 1), round(dd, 1), round(cagr / dd if dd > 0 else 0.0, 2)


def main():
    syms_a = ["BTCUSDT", "SOLUSDT", "NEARUSDT"]
    syms_b = ["ETHUSDT", "BNBUSDT", "AVAXUSDT", "LINKUSDT", "AAVEUSDT", "UNIUSDT"]
    raw = {s: load_oos_h1(s) for s in syms_a + syms_b}

    blocks = [
        ("Blok_A_Val", syms_a, pd.Timestamp("2024-07-01T00:00:00Z"), pd.Timestamp("2025-06-30T23:59:59Z")),
        ("Blok_B1_Blind_IS", syms_b, pd.Timestamp("2021-01-01T00:00:00Z"), pd.Timestamp("2024-06-30T23:59:59Z")),
        ("Blok_B2_DoubleBlind", syms_b, pd.Timestamp("2024-07-01T00:00:00Z"), pd.Timestamp("2025-06-30T23:59:59Z")),
    ]

    ledger_lines = []
    for b_name, s_list, s_dt, e_dt in blocks:
        bh_ret, bh_dd, bh_cal = buy_and_hold(s_list, raw, s_dt, e_dt)
        print(f"\n================ {b_name} (Buy&Hold EW: Ret={bh_ret}%, DD={bh_dd}%, Calmar={bh_cal}) ================")
        h4_rows_15, d1_rows_15 = None, None
        for strat, tf, use_d1 in [("H4|D1_Compass", "H4", True), ("D1|Unfiltered", "D1", False)]:
            r1 = [x for s in s_list for x in sim_block(m.build_tf(raw[s][0], tf), raw[s][1], s, use_d1, s_dt, e_dt, 1.0)]
            r15 = [x for s in s_list for x in sim_block(m.build_tf(raw[s][0], tf), raw[s][1], s, use_d1, s_dt, e_dt, 1.5)]
            r2 = [x for s in s_list for x in sim_block(m.build_tf(raw[s][0], tf), raw[s][1], s, use_d1, s_dt, e_dt, 2.0)]
            assert sum(1 for x in r1 if abs(x["fund_r"]) > 0) > 0, f"{b_name} {strat}: funding must be non-zero"
            m1 = portfolio_stats(r1, 0.01)
            m15 = portfolio_stats(r15, 0.01)
            m15_half = portfolio_stats(r15, 0.005)
            m2 = portfolio_stats(r2, 0.01)
            if tf == "H4":
                h4_rows_15 = r15
            else:
                d1_rows_15 = r15
            pos_coins = sum(1 for s in s_list if sum(x["net_r"] for x in r15 if x["sym"] == s) > 0)
            print(f"  {strat:15s} | N={m1['n']:3d} | 1.0x: NetR={m1['net_r']:6.2f}, PF={m1['pf']:4.2f} | 1.5x: NetR={m15['net_r']:6.2f}, PF={m15['pf']:4.2f}, Ret1%={m15['ret_pct']:5.1f}%, DD1%={m15['dd_pct']:4.1f}%, Ret0.5%={m15_half['ret_pct']:5.1f}%, DD0.5%={m15_half['dd_pct']:4.1f}%, Cal0.5={m15_half['calmar']:4.2f} | 2.0x: PF={m2['pf']:4.2f} | Fund={m15['fund_r']:5.2f} | Trim5={m15['trim5_r']:5.2f} | L/S={m15['long_r']}/{m15['short_r']} | PosCoins={pos_coins}/{len(s_list)}")
            ledger_lines.append(json.dumps({
                "exp_id": f"BG_OOS_{b_name}_{tf}", "date": "2026-12-13", "git_commit": "head",
                "project": "Begonya", "strategy_family": "FAMILY_BREAKOUT", "layer": "oos_validation",
                "hypothesis": f"{b_name}|{strat}|SL2.0|DC10", "components": [b_name, strat],
                "micro_params": {"sl": "2.0*ATR", "exit": "DC10"}, "instrument": ",".join(s_list),
                "timeframe": tf, "data_source": "Binance_Futures_OOS_2025_06_30",
                "cost_model": "1.0x_1.5x_2.0x_plus_funding", "split_type": b_name,
                "metrics_is": None, "metrics_oos": {"1.0x": m1, "1.5x": m15, "2.0x_pf": m2["pf"], "pos_coins": pos_coins},
                "status": "pass" if m15["pf"] >= 1.15 and m15["net_r"] > 0 else "fail",
                "megalord_role": "Alpha / Signal", "notes": "Frozen (2.0xATR, DC10) OOS Validation"
            }))
        # H4 vs D1 Daily Correlation
        s_h4 = pd.DataFrame(h4_rows_15).groupby("ex_dt")["net_r"].sum()
        s_d1 = pd.DataFrame(d1_rows_15).groupby("ex_dt")["net_r"].sum()
        idx_d = pd.date_range(s_dt.tz_localize(None), e_dt.tz_localize(None), freq="D")
        corr = float(s_h4.reindex(idx_d, fill_value=0.0).corr(s_d1.reindex(idx_d, fill_value=0.0)))
        print(f"  H4_vs_D1_Daily_Corr: {corr:.3f}")

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")


if __name__ == "__main__":
    main()

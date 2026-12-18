"""Faz 2 - Begonya Crypto Katman B Plato Testi (18 deneme, IS-only) + H4/D1 Korelasyon."""
import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import requests

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
import run_begonya_layer_a as m

LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")


def build_tf_custom(df_h1: pd.DataFrame, tf: str, exit_n: int) -> pd.DataFrame:
    df = m.build_tf(df_h1, tf)
    df["hh_ex"] = df["high"].rolling(exit_n).max().shift(1)
    df["ll_ex"] = df["low"].rolling(exit_n).min().shift(1)
    return df


def sim_plateau(df, fund, sym, use_d1, sl_mult: float, cost_mult: float = 1.0):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    atr = df["atr"].values
    hh20, ll20 = df["hh20"].values, df["ll20"].values
    hhex, llex = df["hh_ex"].values, df["ll_ex"].values
    d1b = df["d1_bias"].fillna(0).values
    dts = df["dt"].values
    ts_ms = df["dt"].dt.as_unit("ms").astype("int64").values
    f_t, f_r = fund["fundingTime"].values, fund["fundingRate"].values

    rows = []
    i, n = 25, len(df)
    while i < n - 2:
        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(hh20[i]) or np.isnan(hhex[i]):
            i += 1
            continue
        sig = 1 if c[i] > hh20[i] else (-1 if c[i] < ll20[i] else 0)
        if sig == 0 or (use_d1 and d1b[i] != sig):
            i += 1
            continue
        ei = i + 1
        epx = o[ei]
        sl_d = sl_mult * atr[i]
        sl_pct = sl_d / epx
        sl_px = epx - sig * sl_d
        ex_r, ex_i = None, ei
        for k in range(ei, n - 1):
            if (l[k] <= sl_px) if sig == 1 else (h[k] >= sl_px):
                ex_r, ex_i = -1.0, k
                break
            if (c[k] < llex[k]) if sig == 1 else (c[k] > hhex[k]):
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
            "sym": sym, "ent_ms": int(ts_ms[ei]), "ex_ms": int(ts_ms[ex_i]),
            "ex_dt": pd.Timestamp(dts[ex_i]), "yr": pd.Timestamp(dts[ei]).year,
            "fund_r": fund_r, "net_r": net_r
        })
        i = ex_i + 1
    return rows


def calc_cell(rows):
    df_r = pd.DataFrame(rows).sort_values("ent_ms").reset_index(drop=True)
    r = df_r["net_r"].values
    eq = np.cumsum(r)
    pk = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd_r = float(np.max(pk - eq)) if len(eq) else 0.0
    w, l = r[r > 0].sum(), abs(r[r <= 0].sum())
    pf = float(w / l) if l > 0 else 99.0
    t_st = float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if len(r) > 1 else 0.0
    r22 = float(df_r[df_r["yr"] == 2022]["net_r"].sum())
    return {
        "n": len(r), "net_r": round(float(r.sum()), 2), "fund_r": round(float(df_r["fund_r"].sum()), 2),
        "pf": round(pf, 2), "dd_r": round(dd_r, 2), "t": round(t_st, 2), "r2022": round(r22, 2)
    }


def main():
    syms = ["BTCUSDT", "SOLUSDT", "NEARUSDT"]
    raw = {s: m.load_symbol_h1(s) for s in syms}

    ledger_lines = []
    idx = 0
    default_rows = {}

    for cand_name, tf, use_d1 in [
        ("H4|D1_Compass|Crypto", "H4", True),
        ("D1|Unfiltered|Crypto", "D1", False),
    ]:
        print(f"\n=== PLATEAU 3x3: {cand_name} ===")
        pass_cnt = 0
        for ex_n in [5, 10, 15]:
            tf_c = {s: build_tf_custom(raw[s][0], tf, ex_n) for s in syms}
            for sl_m in [1.5, 2.0, 2.5]:
                idx += 1
                r1 = [x for s in syms for x in sim_plateau(tf_c[s], raw[s][1], s, use_d1, sl_m, 1.0)]
                r15 = [x for s in syms for x in sim_plateau(tf_c[s], raw[s][1], s, use_d1, sl_m, 1.5)]
                m1 = calc_cell(r1)
                m15 = calc_cell(r15)
                ok = (m15["pf"] >= 1.25 and m1["r2022"] > 0)
                if ok:
                    pass_cnt += 1
                if sl_m == 2.0 and ex_n == 10:
                    default_rows[cand_name] = r1
                print(f"  SL={sl_m}x | Ex=DC({ex_n:2d}) | N={m1['n']:3d} | NetR={m1['net_r']:6.2f} | Fund={m1['fund_r']:6.2f} | PF1={m1['pf']:4.2f} | PF1.5={m15['pf']:4.2f} | DD={m1['dd_r']:5.2f}R | t={m1['t']:4.2f} | 2022={m1['r2022']:5.2f} | {'OK' if ok else 'NO'}")
                ledger_lines.append(json.dumps({
                    "exp_id": f"BG_LB_{idx:02d}", "date": "2026-12-13", "git_commit": "head",
                    "project": "Begonya", "strategy_family": "FAMILY_BREAKOUT", "layer": "B",
                    "hypothesis": f"{cand_name}|SL{sl_m}|DC{ex_n}", "components": [cand_name, f"SL{sl_m}", f"DC{ex_n}"],
                    "micro_params": {"sl_atr": sl_m, "exit_dc": ex_n}, "instrument": "BTCUSDT,SOLUSDT,NEARUSDT",
                    "timeframe": tf, "data_source": "Cached_IS_2020_2024_06_30", "cost_model": "Faz2_Constitution_1.0x_1.5x",
                    "split_type": "IS_2020_2024_06_30", "metrics_is": {"1.0x": m1, "1.5x_pf": m15["pf"]},
                    "metrics_oos": None, "status": "pass" if ok else "fail", "megalord_role": "Alpha / Signal",
                    "notes": "Layer B Plateau Test"
                }))
        print(f"  PLATEAU_PASS_RATE: {pass_cnt}/9")

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for line in ledger_lines:
            f.write(line + "\n")

    # H4 vs D1 Correlation & 0.5R + 0.5R Portfolio
    df_h4 = pd.DataFrame(default_rows["H4|D1_Compass|Crypto"])
    df_d1 = pd.DataFrame(default_rows["D1|Unfiltered|Crypto"])
    s_h4 = df_h4.groupby(df_h4["ex_dt"].dt.floor("D"))["net_r"].sum()
    s_d1 = df_d1.groupby(df_d1["ex_dt"].dt.floor("D"))["net_r"].sum()
    idx_all = pd.date_range("2020-01-01", "2024-06-30", freq="D", tz="UTC")
    s_h4 = s_h4.reindex(idx_all, fill_value=0.0)
    s_d1 = s_d1.reindex(idx_all, fill_value=0.0)
    corr_d = float(s_h4.corr(s_d1))
    corr_w = float(s_h4.resample("W").sum().corr(s_d1.resample("W").sum()))
    comb = 0.5 * s_h4 + 0.5 * s_d1
    eq = np.cumsum(comb.values)
    pk = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd_c = float(np.max(pk - eq))
    ann_ret = float(comb.mean() * 365.0)
    sharpe_c = float((comb.mean() / comb.std(ddof=1)) * math.sqrt(365.0)) if comb.std(ddof=1) > 0 else 0.0
    calmar_c = ann_ret / dd_c if dd_c > 0 else 0.0
    print(f"\n=== H4 vs D1 CORRELATION & 0.5R+0.5R PORTFOLIO ===")
    print(f"Daily_Corr={corr_d:.3f} | Weekly_Corr={corr_w:.3f} | Combined_NetR={comb.sum():.2f}R | MaxDD={dd_c:.2f}R | Sharpe={sharpe_c:.2f} | Calmar={calmar_c:.2f}")

    # API Check for Blind Holdout symbols
    r = requests.get("https://fapi.binance.com/fapi/v1/exchangeInfo", timeout=10).json()
    avail = {x["symbol"] for x in r["symbols"]}
    blind = ["ETHUSDT", "BNBUSDT", "AVAXUSDT", "LINKUSDT", "AAVEUSDT", "UNIUSDT"]
    print("BLIND_HOLDOUT_API_READY:", all(s in avail for s in blind), blind)


if __name__ == "__main__":
    main()

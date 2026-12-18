"""Forensic Audit on Begonya 2 PASS variants (zero new trials)."""
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
import run_begonya_layer_a as m


def audit_sim(df, fund, sym, tf, use_d1, cost_mult=1.0):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    atr = df["atr"].values
    hh20, ll20, hh10, ll10 = df["hh20"].values, df["ll20"].values, df["hh10"].values, df["ll10"].values
    d1b = df["d1_bias"].fillna(0).values
    dts = df["dt"].values
    dates = df["dt"].dt.date.values
    ts_ms = (df["dt"].astype("int64") // 10**6).values
    is_crypto = m.COST_SPEC[sym]["type"] == "Crypto"
    f_t, f_r = (fund["fundingTime"].values, fund["fundingRate"].values) if fund is not None else (None, None)
    rows = []
    i, n = 25, len(df)
    while i < n - 2:
        if np.isnan(atr[i]) or atr[i] <= 0 or np.isnan(hh20[i]):
            i += 1
            continue
        sig = 1 if c[i] > hh20[i] else (-1 if c[i] < ll20[i] else 0)
        if sig == 0 or (use_d1 and d1b[i] != sig):
            i += 1
            continue
        ei = i + 1
        epx = o[ei]
        sl_d = 2.0 * atr[i]
        sl_pct = sl_d / epx
        sl_px = epx - sig * sl_d
        ex_r, ex_i, reason = None, ei, "EOD"
        for k in range(ei, n - 1):
            if (l[k] <= sl_px) if sig == 1 else (h[k] >= sl_px):
                ex_r, ex_i, reason = -1.0, k, "SL"
                break
            if (c[k] < ll10[k]) if sig == 1 else (c[k] > hh10[k]):
                ex_i = k + 1
                ex_r = ((o[ex_i] - epx) * sig) / sl_d
                reason = "CHAN10"
                break
        if ex_r is None:
            ex_i = n - 1
            ex_r = ((c[ex_i] - epx) * sig) / sl_d
        if is_crypto:
            cost_r = (m.COST_SPEC[sym]["rt_1x"] * cost_mult) / sl_pct
            i0, i1 = np.searchsorted(f_t, ts_ms[ei], "right"), np.searchsorted(f_t, ts_ms[ex_i], "right")
            f_sum = float(np.sum(f_r[i0:i1])) if i1 > i0 else 0.0
            fund_r = (-sig * f_sum) / sl_pct
        else:
            nights = max(0, (dates[ex_i] - dates[ei]).days)
            cost_r = ((m.COST_SPEC[sym]["rt_1x"] + nights * m.COST_SPEC[sym]["swap_1x"]) * cost_mult) / sl_d
            fund_r = 0.0
        net_r = ex_r - cost_r + fund_r
        rows.append({
            "sym": sym, "dir": "L" if sig == 1 else "S", "sig_t": str(dts[i])[:16],
            "d1_bias": int(d1b[i]), "ent_t": str(dts[ei])[:16], "ent_px": round(epx, 4),
            "atr": round(atr[i], 4), "sl_px": round(sl_px, 4), "ex_t": str(dts[ex_i])[:16],
            "ex_px": round(o[ex_i] if reason == "CHAN10" else sl_px, 4), "reason": reason,
            "gross_r": round(ex_r, 3), "cost_r": round(cost_r, 3), "fund_r": round(fund_r, 3),
            "net_r": round(net_r, 3), "yr": pd.Timestamp(dts[ei]).year,
            "hold_h": round((ts_ms[ex_i] - ts_ms[ei]) / 3600000, 1)
        })
        i = ex_i + 1
    return rows


def summarize(rows, label):
    r = np.array([x["net_r"] for x in rows])
    eq = np.cumsum(r)
    pk = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd_r = float(np.max(pk - eq)) if len(eq) else 0.0
    fund_sum = sum(x["fund_r"] for x in rows)
    nz_fund = sum(1 for x in rows if abs(x["fund_r"]) > 0)
    print(f"\n=== {label} ===")
    print(f"N={len(r)} | NetR={r.sum():.2f} | MaxDD_R={dd_r:.2f}R | Fund_R={fund_sum:.2f}R (nonzero={nz_fund}/{len(r)})")
    df_r = pd.DataFrame(rows)
    for yr, g in df_r.groupby("yr"):
        w, l = g[g["net_r"] > 0]["net_r"].sum(), abs(g[g["net_r"] <= 0]["net_r"].sum())
        print(f"  {yr}: N={len(g):3d} | NetR={g['net_r'].sum():7.2f} | PF={w/l if l>0 else 99:.2f}")
    top10 = df_r.sort_values("net_r", ascending=False).head(10)
    print("  TOP 10 TRADES:")
    for _, tr in top10.iterrows():
        print(f"    {tr['sym']:8s} {tr['dir']} {tr['ent_t']} -> {tr['ex_t']} ({tr['hold_h']:5.1f}h) | NetR={tr['net_r']:6.2f}")
    trim = df_r.sort_values("net_r", ascending=False).iloc[5:]["net_r"].values
    tw, tl = trim[trim > 0].sum(), abs(trim[trim <= 0].sum())
    t_st = trim.mean() / (trim.std(ddof=1) / math.sqrt(len(trim)))
    print(f"  TRIMMED TOP-5: N={len(trim)} | NetR={trim.sum():.2f} | PF={tw/tl:.2f} | t={t_st:.2f}")
    print("  AUDIT TRAIL (3 trades):")
    for x in rows[:3]:
        print("   ", x)


def main():
    syms_all = ["EURUSD", "USDJPY", "NAS100", "SP500", "BTCUSDT", "SOLUSDT", "NEARUSDT"]
    raw = {s: m.load_symbol_h1(s) for s in syms_all}
    h4_c = [x for s in ["BTCUSDT", "SOLUSDT", "NEARUSDT"] for x in audit_sim(m.build_tf(raw[s][0], "H4"), raw[s][1], s, "H4", True)]
    summarize(h4_c, "H4|Donchian20|D1_Compass|Crypto")
    d1_all = [x for s in syms_all for x in audit_sim(m.build_tf(raw[s][0], "D1"), raw[s][1], s, "D1", False)]
    summarize(d1_all, "D1|Donchian20|Unfiltered_Control")
    h4_ctrl_c = [x for s in ["BTCUSDT", "SOLUSDT", "NEARUSDT"] for x in audit_sim(m.build_tf(raw[s][0], "H4"), raw[s][1], s, "H4", False)]
    summarize(h4_ctrl_c, "H4|Donchian20|Unfiltered_Control (Crypto-Only)")


if __name__ == "__main__":
    main()

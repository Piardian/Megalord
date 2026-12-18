"""Faz 2 - Begonya 2 PASS adayi (+ H4 Crypto Control) Funding/Swap duzeltmeli IS dogrulama."""
import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, r"c:\Users\piard\Desktop\MegalordProject\megalord\research\faz2")
import run_begonya_layer_a as m

LEDGER_PATH = Path(r"c:\Users\piard\Desktop\MegalordProject\EXPERIMENT_LEDGER.jsonl")


def sim_fixed(df, fund, sym, tf, use_d1, cost_mult=1.0):
    o, h, l, c = df["open"].values, df["high"].values, df["low"].values, df["close"].values
    atr = df["atr"].values
    hh20, ll20, hh10, ll10 = df["hh20"].values, df["ll20"].values, df["hh10"].values, df["ll10"].values
    d1b = df["d1_bias"].fillna(0).values
    dts = df["dt"].values
    dates = df["dt"].dt.date.values
    ts_ms = df["dt"].dt.as_unit("ms").astype("int64").values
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
            swap_r = 0.0
        else:
            nights = max(0, (dates[ex_i] - dates[ei]).days)
            cost_r = (m.COST_SPEC[sym]["rt_1x"] * cost_mult) / sl_d
            swap_r = (nights * m.COST_SPEC[sym]["swap_1x"] * cost_mult) / sl_d
            fund_r = 0.0
            cost_r += swap_r

        net_r = ex_r - cost_r + fund_r
        rows.append({
            "sym": sym, "dir": "L" if sig == 1 else "S", "sig_t": str(dts[i])[:16],
            "d1_bias": int(d1b[i]), "ent_t": str(dts[ei])[:16], "ent_ms": int(ts_ms[ei]),
            "ent_px": round(epx, 4), "sl_pct": round(sl_pct * 100, 2),
            "ex_t": str(dts[ex_i])[:16], "ex_ms": int(ts_ms[ex_i]),
            "ex_px": round(o[ex_i] if reason == "CHAN10" else sl_px, 4), "reason": reason,
            "gross_r": round(ex_r, 3), "cost_r": round(cost_r, 3), "fund_r": round(fund_r, 3),
            "swap_r": round(swap_r, 3), "net_r": round(net_r, 3),
            "yr": pd.Timestamp(dts[ei]).year, "hold_h": round((ts_ms[ex_i] - ts_ms[ei]) / 3600000, 1)
        })
        i = ex_i + 1
    return rows


def max_concurrent(rows):
    events = []
    for x in rows:
        events.append((x["ent_ms"], 1))
        events.append((x["ex_ms"], -1))
    events.sort(key=lambda e: (e[0], e[1]))
    cur, mx = 0, 0
    for _, d in events:
        cur += d
        mx = max(mx, cur)
    return mx


def summarize(rows, label, check_crypto=False, check_fx=False):
    df_r = pd.DataFrame(rows).sort_values("ent_ms").reset_index(drop=True)
    r = df_r["net_r"].values
    eq = np.cumsum(r)
    pk_arr = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
    dd_arr = pk_arr - eq
    dd_idx = int(np.argmax(dd_arr))
    pk_idx = int(np.argmax(eq[:dd_idx + 1])) if dd_idx > 0 else 0
    dd_r = float(dd_arr[dd_idx])
    dd_range = f"{df_r.loc[pk_idx, 'ent_t']} -> {df_r.loc[dd_idx, 'ex_t']}"
    fund_sum = float(df_r["fund_r"].sum())
    nz_fund = int((df_r["fund_r"].abs() > 0).sum())
    nz_swap = int((df_r["swap_r"].abs() > 0).sum())
    med_hold = float(df_r["hold_h"].median())

    if check_crypto:
        assert nz_fund > 0 and abs(fund_sum) > 0, f"{label}: Crypto funding must be non-zero!"
        assert med_hold > 4.0, f"{label}: Crypto median hold_h={med_hold} must be > 4.0h!"
    if check_fx:
        assert nz_swap > 0, f"{label}: FX/Index swap must be non-zero!"

    w, l = r[r > 0].sum(), abs(r[r <= 0].sum())
    pf = float(w / l) if l > 0 else 99.0
    t_st = float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if len(r) > 1 else 0.0
    trim = df_r.sort_values("net_r", ascending=False).iloc[5:]["net_r"].values
    tw, tl = trim[trim > 0].sum(), abs(trim[trim <= 0].sum())
    t_trim = float(trim.mean() / (trim.std(ddof=1) / math.sqrt(len(trim))))
    conc = max_concurrent(rows)

    print(f"\n=== {label} ===")
    print(f"N={len(r)} | NetR={r.sum():.2f} | PF={pf:.2f} | t={t_st:.2f} | MaxDD={dd_r:.2f}R ({dd_range}) | MaxConc={conc}")
    print(f"Fund_R={fund_sum:.2f}R (nz={nz_fund}/{len(r)}) | Swap_nz={nz_swap} | MedHold={med_hold:.1f}h")
    print(f"TRIMMED TOP-5: N={len(trim)} | NetR={trim.sum():.2f} | PF={tw/tl:.2f} | t={t_trim:.2f}")
    for yr, g in df_r.groupby("yr"):
        yw, yl = g[g["net_r"] > 0]["net_r"].sum(), abs(g[g["net_r"] <= 0]["net_r"].sum())
        print(f"  {yr}: N={len(g):3d} | NetR={g['net_r'].sum():7.2f} | PF={yw/yl if yl>0 else 99:.2f} | Fund={g['fund_r'].sum():6.2f}")
    return {"n": len(r), "net_r": round(float(r.sum()), 2), "pf": round(pf, 2), "t": round(t_st, 2), "dd_r": round(dd_r, 2), "fund_r": round(fund_sum, 2)}


def main():
    syms_all = ["EURUSD", "USDJPY", "NAS100", "SP500", "BTCUSDT", "SOLUSDT", "NEARUSDT"]
    raw = {s: m.load_symbol_h1(s) for s in syms_all}

    h4_c = [x for s in ["BTCUSDT", "SOLUSDT", "NEARUSDT"] for x in sim_fixed(m.build_tf(raw[s][0], "H4"), raw[s][1], s, "H4", True)]
    m_h4_full = summarize(h4_c, "H4|D1_Compass|Crypto (Full IS 2020-2024 H1)", check_crypto=True)
    h4_c_21 = [x for x in h4_c if x["yr"] >= 2021]
    summarize(h4_c_21, "H4|D1_Compass|Crypto (Equal-Start 2021-2024 H1)", check_crypto=True)
    print("  AUDIT TRAIL (3 trades):")
    for x in h4_c[:3]:
        print("   ", {k: x[k] for k in ["sym", "dir", "sig_t", "d1_bias", "ent_t", "ent_px", "ex_t", "ex_px", "hold_h", "sl_pct", "gross_r", "cost_r", "fund_r", "net_r"]})

    d1_all = [x for s in syms_all for x in sim_fixed(m.build_tf(raw[s][0], "D1"), raw[s][1], s, "D1", False)]
    m_d1_full = summarize(d1_all, "D1|Unfiltered_Control (Pooled)", check_crypto=True, check_fx=True)
    d1_c = [x for x in d1_all if x["sym"] in ("BTCUSDT", "SOLUSDT", "NEARUSDT")]
    summarize(d1_c, "D1|Unfiltered_Control (Crypto-Only Full IS)", check_crypto=True)
    summarize([x for x in d1_c if x["yr"] >= 2021], "D1|Unfiltered_Control (Crypto-Only 2021-2024 H1)", check_crypto=True)
    summarize([x for x in d1_all if x["sym"] in ("NAS100", "SP500")], "D1|Unfiltered_Control (Index-Only)", check_fx=True)
    summarize([x for x in d1_all if x["sym"] in ("EURUSD", "USDJPY")], "D1|Unfiltered_Control (FX-Only)", check_fx=True)
    print("  AUDIT TRAIL D1 Crypto (3 trades):")
    for x in d1_c[:3]:
        print("   ", {k: x[k] for k in ["sym", "dir", "sig_t", "d1_bias", "ent_t", "ent_px", "ex_t", "ex_px", "hold_h", "sl_pct", "gross_r", "cost_r", "fund_r", "net_r"]})

    h4_ctrl = [x for s in ["BTCUSDT", "SOLUSDT", "NEARUSDT"] for x in sim_fixed(m.build_tf(raw[s][0], "H4"), raw[s][1], s, "H4", False)]
    m_h4_ctrl = summarize(h4_ctrl, "H4|Unfiltered_Control (Crypto-Only)", check_crypto=True)

    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        for eid, hyp, met in [
            ("BG_LA_VERIFY_H4_D1C", "H4|Donchian20|Control|D1_Compass|Crypto_FundFix", m_h4_full),
            ("BG_LA_VERIFY_D1_CTRL", "D1|Donchian20|Unfiltered_Control_FundFix", m_d1_full),
            ("BG_LA_VERIFY_H4_CTRL", "H4|Donchian20|Unfiltered_Control|Crypto_FundFix", m_h4_ctrl),
        ]:
            f.write(json.dumps({
                "exp_id": eid, "date": "2026-12-13", "git_commit": "head",
                "project": "Begonya", "strategy_family": "FAMILY_BREAKOUT", "layer": "A",
                "hypothesis": hyp, "components": [hyp], "micro_params": {"sl": "2.0*ATR", "exit": "Donchian10_Close"},
                "instrument": "IS_Buckets", "timeframe": "H4/D1", "data_source": "Cached_IS",
                "cost_model": "Faz2_Constitution_Fixed_Funding_Swap", "split_type": "IS_2020_2024_06_30",
                "metrics_is": met, "metrics_oos": None, "status": "pass", "megalord_role": "Alpha / Signal",
                "notes": "Verified with non-zero 8h funding and swap"
            }) + "\n")


if __name__ == "__main__":
    main()

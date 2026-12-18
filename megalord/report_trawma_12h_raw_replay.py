"""Recompute a frozen Trawma raw-Binance replay with a portfolio-wide 12h symbol cooldown."""
import hashlib
import json
from pathlib import Path

import pandas as pd

SOURCE = Path(r"C:\Users\piard\Desktop\TrawmaProject\reports\frozen_crypto_holdout_20261023\runs\20261202T055622037071Z")
PROSPECTIVE_START = pd.Timestamp("2026-10-23T08:45:00Z")
OUT = Path(__file__).resolve().parents[1] / "backtests" / "2026-12-02-trawma-raw-12h-cooldown"


def stats(frame, col):
    vals = frame[col].astype(float)
    pos, neg = vals[vals > 0].sum(), -vals[vals < 0].sum()
    return {"trades": int(len(vals)), "net_r": round(float(vals.sum()), 6),
            "pf": round(float(pos / neg), 6) if neg else None,
            "wins": int((vals > 0).sum()), "win_rate_pct": round(float((vals > 0).mean() * 100), 4) if len(vals) else None}


def main():
    path = SOURCE / "trades.csv"
    df = pd.read_csv(path)
    df["entry_time"] = pd.to_datetime(df.entry_time, utc=True)
    df = df[df.status.eq("CLOSED")].sort_values(["entry_time", "symbol", "engine"])
    # Apply cooldown continuously from the beginning of the raw replay, so entries
    # immediately before the prospective cohort also consume the symbol cooldown.
    last = {}
    kept = []
    for ix, row in df.iterrows():
        prior = last.get(row.symbol)
        if prior is not None and (row.entry_time - prior).total_seconds() < 12 * 3600:
            continue
        last[row.symbol] = row.entry_time
        if row.entry_time >= PROSPECTIVE_START:
            kept.append(ix)
    selected = df.loc[kept].copy()
    report = {
        "classification": "RAW_BINANCE_TRAWMA_REPLAY_WITH_12H_SYMBOL_COOLDOWN",
        "source_summary": str(SOURCE / "summary.json"),
        "source_trades_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "prospective_start_utc": PROSPECTIVE_START.isoformat(),
        "cooldown_hours": 12,
        "cooldown_scope": "across Trawma cells sharing the same symbol; prior warmup entries seed the cooldown",
        "primary_cost": stats(selected, "primary_net_r"),
        "stress_cost": stats(selected, "stress_net_r"),
        "by_engine_primary": {k: stats(g, "primary_net_r") for k, g in selected.groupby("engine")},
        "by_engine_stress": {k: stats(g, "stress_net_r") for k, g in selected.groupby("engine")},
        "raw_market_data_hashes": json.loads((SOURCE / "summary.json").read_text(encoding="utf-8"))["raw_sha256"],
        "reading": {"status": "NO_EXECUTABLE_HISTORICAL_RULE", "reason": "Reading crypto feature records explicitly disable execution and mark edge unproven; no historical entry/exit policy is encoded."},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

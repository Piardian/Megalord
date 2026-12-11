from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

AUDIT_ROOT = Path(os.environ.get("MEGALORD_AUDIT_ROOT", r"C:\Users\piard\Desktop\MegalordProject\audit"))
OUT_DIR = Path(os.environ.get("GITHUB_WORKSPACE", ".")) / "audit_reports"
OUT_DIR.mkdir(parents=True, exist_ok=True)
BATCH_SIZE = 250_000


def as_numeric(batch, name):
    col = batch.column(batch.schema.get_field_index(name))
    arr = col.to_numpy(zero_copy_only=False)
    return np.asarray(arr, dtype=np.float64)


def inspect_quote_file(path: Path) -> dict:
    pf = pq.ParquetFile(path)
    names = pf.schema_arrow.names
    cols = [c for c in ("bid", "ask", "time_msc", "utc_time_msc", "time", "timestamp") if c in names]
    ts_col = next((c for c in ("utc_time_msc", "time_msc", "time", "timestamp") if c in names), None)
    if not ts_col:
        return {"path": str(path.relative_to(AUDIT_ROOT)), "rows": pf.metadata.num_rows,
                "status": "NO_TIMESTAMP_COLUMN", "columns": names}

    rows = null_bid = null_ask = nonfinite = nonpositive = crossed = locked = 0
    out_of_order = duplicate_adjacent = 0
    min_ts = max_ts = None
    prev_ts = None
    spread_parts = []
    for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=cols):
        bidx = batch.schema.get_field_index("bid")
        aidx = batch.schema.get_field_index("ask")
        b_arr, a_arr = batch.column(bidx), batch.column(aidx)
        null_bid += b_arr.null_count
        null_ask += a_arr.null_count
        b = as_numeric(batch, "bid")
        a = as_numeric(batch, "ask")
        valid = np.isfinite(b) & np.isfinite(a)
        nonfinite += int((~valid).sum())
        nonpositive += int(((b <= 0) | (a <= 0)).sum())
        crossed += int((valid & (a < b)).sum())
        locked += int((valid & (a == b)).sum())
        spread_parts.append((a[valid] - b[valid]).astype(np.float64, copy=False))

        t = as_numeric(batch, ts_col)
        t_valid = t[np.isfinite(t)]
        if t_valid.size:
            if min_ts is None or t_valid.min() < min_ts:
                min_ts = float(t_valid.min())
            if max_ts is None or t_valid.max() > max_ts:
                max_ts = float(t_valid.max())
            if prev_ts is not None:
                out_of_order += int(t_valid[0] < prev_ts)
                duplicate_adjacent += int(t_valid[0] == prev_ts)
            if t_valid.size > 1:
                diffs = np.diff(t_valid)
                out_of_order += int((diffs < 0).sum())
                duplicate_adjacent += int((diffs == 0).sum())
            prev_ts = float(t_valid[-1])
        rows += batch.num_rows

    spreads = np.concatenate(spread_parts) if spread_parts else np.array([], dtype=float)
    finite_spreads = spreads[np.isfinite(spreads)]
    quantiles = {}
    if finite_spreads.size:
        q = np.percentile(finite_spreads, [0, 50, 95, 99, 100])
        quantiles = {"min": float(q[0]), "median": float(q[1]), "p95": float(q[2]),
                     "p99": float(q[3]), "max": float(q[4])}
    return {
        "path": str(path.relative_to(AUDIT_ROOT)), "rows": rows, "status": "OK",
        "columns": names, "timestamp_column": ts_col, "timestamp_min_raw": min_ts,
        "timestamp_max_raw": max_ts, "null_bid": null_bid, "null_ask": null_ask,
        "nonfinite_bid_or_ask": nonfinite, "nonpositive_bid_or_ask": nonpositive,
        "crossed_quotes": crossed, "locked_quotes": locked,
        "adjacent_duplicate_timestamps": duplicate_adjacent,
        "out_of_order_timestamps": out_of_order, "spread": quantiles
    }


def main():
    if not AUDIT_ROOT.is_dir():
        raise SystemExit(f"Audit directory not found: {AUDIT_ROOT}")
    candidates = []
    for path in AUDIT_ROOT.rglob("*.parquet"):
        try:
            schema = pq.read_schema(path)
            if {"bid", "ask"}.issubset(set(schema.names)):
                candidates.append(path)
        except Exception:
            continue
    results = []
    for i, path in enumerate(sorted(candidates), 1):
        try:
            results.append(inspect_quote_file(path))
        except Exception as exc:
            results.append({"path": str(path.relative_to(AUDIT_ROOT)), "status": "ERROR",
                            "error": f"{type(exc).__name__}: {exc}"})
        if i % 250 == 0:
            print(f"Processed {i}/{len(candidates)} quote files", flush=True)

    ok = [x for x in results if x.get("status") == "OK"]
    summary = {
        "quote_files_found": len(candidates), "files_ok": len(ok),
        "file_errors": len(results) - len(ok),
        "rows_scanned": sum(x.get("rows", 0) for x in ok),
        "null_bid": sum(x.get("null_bid", 0) for x in ok),
        "null_ask": sum(x.get("null_ask", 0) for x in ok),
        "nonfinite_bid_or_ask": sum(x.get("nonfinite_bid_or_ask", 0) for x in ok),
        "nonpositive_bid_or_ask": sum(x.get("nonpositive_bid_or_ask", 0) for x in ok),
        "crossed_quotes": sum(x.get("crossed_quotes", 0) for x in ok),
        "locked_quotes": sum(x.get("locked_quotes", 0) for x in ok),
        "adjacent_duplicate_timestamps": sum(x.get("adjacent_duplicate_timestamps", 0) for x in ok),
        "out_of_order_timestamps": sum(x.get("out_of_order_timestamps", 0) for x in ok),
    }
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "audit_root": str(AUDIT_ROOT),
        "mode": "READ_ONLY_ROW_LEVEL_BID_ASK_QUALITY",
        "summary": summary,
        "files": results,
        "limitations": [
            "This checks numeric and chronological consistency, not broker authenticity.",
            "Timestamp values are reported raw; timezone/epoch semantics require source metadata reconciliation.",
            "Equal timestamps may be legitimate for multiple ticks within one millisecond.",
            "Spread distribution is raw ask-minus-bid; instrument point scaling is not applied.",
            "No trading, replay, or source-file modification occurs."
        ]
    }
    (OUT_DIR / "parquet_quote_row_quality.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Parquet Bid/Ask Row-Level Quality Audit", "",
             f"Generated UTC: {report['generated_utc']}", "",
             "## Summary"]
    lines += [f"- {k}: {v:,}" for k, v in summary.items()]
    lines += ["", "## File results"]
    for x in results:
        if x.get("status") != "OK":
            lines.append(f"- ERROR {x['path']}: {x.get('error', x.get('status'))}")
        else:
            lines.append(f"- {x['path']} | rows={x['rows']} | crossed={x['crossed_quotes']} | "
                         f"nonpositive={x['nonpositive_bid_or_ask']} | out_of_order={x['out_of_order_timestamps']} | "
                         f"timestamp={x['timestamp_column']} [{x['timestamp_min_raw']}, {x['timestamp_max_raw']}]")
    lines += ["", "## Limitations"] + [f"- {x}" for x in report["limitations"]]
    (OUT_DIR / "parquet_quote_row_quality.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()

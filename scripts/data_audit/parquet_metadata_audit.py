from __future__ import annotations
import json, os, hashlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import pyarrow.parquet as pq

AUDIT_ROOT = Path(os.environ.get("MEGALORD_AUDIT_ROOT", r"C:\Users\piard\Desktop\MegalordProject\audit"))
OUT_DIR = Path(os.environ.get("GITHUB_WORKSPACE", ".")) / "audit_reports"
OUT_DIR.mkdir(parents=True, exist_ok=True)

def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def inspect(path):
    try:
        pf = pq.ParquetFile(path)
        md, schema = pf.metadata, pf.schema_arrow
        return {"path": str(path.relative_to(AUDIT_ROOT)), "size_bytes": path.stat().st_size,
                "rows": md.num_rows, "row_groups": md.num_row_groups, "columns": schema.names,
                "schema": str(schema), "sha256": sha256_file(path), "status": "OK"}
    except Exception as exc:
        return {"path": str(path.relative_to(AUDIT_ROOT)), "size_bytes": path.stat().st_size,
                "status": "ERROR", "error": f"{type(exc).__name__}: {exc}"}

def main():
    if not AUDIT_ROOT.is_dir():
        raise SystemExit(f"Audit directory not found: {AUDIT_ROOT}")
    paths = sorted(AUDIT_ROOT.rglob("*.parquet"))
    results = [inspect(p) for p in paths]
    ok = [x for x in results if x["status"] == "OK"]
    errors = [x for x in results if x["status"] != "OK"]
    keys = ("tick", "quote", "lifecycle", "eurusd", "xauusd", "btcusdt", "solusdt")
    focused = [x for x in ok if any(k in x["path"].lower() for k in keys)]
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "audit_root": str(AUDIT_ROOT),
        "mode": "READ_ONLY_PARQUET_METADATA_ONLY",
        "summary": {"parquet_files_found": len(paths), "metadata_read_ok": len(ok),
                    "metadata_read_errors": len(errors),
                    "total_rows_metadata": sum(x.get("rows", 0) for x in ok),
                    "total_bytes": sum(x.get("size_bytes", 0) or 0 for x in results),
                    "column_frequency": dict(Counter(c for x in ok for c in x.get("columns", [])).most_common())},
        "focused_schema_inventory": focused, "all_files": results,
        "limitations": ["Metadata/schema only; no row-level validation.",
                        "Column names do not prove Bid/Ask semantics or timezone.",
                        "No replay, backtest, broker connection, or trading action.",
                        "Source data is not modified."]}
    (OUT_DIR / "parquet_metadata_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Megalord Parquet Metadata Audit", "", f"Generated UTC: {report['generated_utc']}",
             f"Source: {AUDIT_ROOT}", "Mode: READ_ONLY_PARQUET_METADATA_ONLY", "",
             "## Summary", f"- Parquet files: {len(paths)}", f"- Metadata OK: {len(ok)}",
             f"- Errors: {len(errors)}", f"- Metadata rows: {report['summary']['total_rows_metadata']:,}",
             f"- Total bytes: {report['summary']['total_bytes']:,}", "", "## Focused schemas"]
    for x in focused:
        lines += ["", f"### {x['path']}", f"- Rows: {x['rows']}; row groups: {x['row_groups']}; bytes: {x['size_bytes']}",
                  f"- Columns: {', '.join(x['columns'])}"]
    if errors:
        lines += ["", "## Errors"] + [f"- {x['path']}: {x['error']}" for x in errors]
    lines += ["", "## Limitations", "- Metadata only; no row-level value validation.",
              "- Column names do not establish Bid/Ask semantics or timezone.",
              "- No replay, backtest, broker connection, or live trading.", "- Source files are not modified."]
    (OUT_DIR / "parquet_metadata_audit.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

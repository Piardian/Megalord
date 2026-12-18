"""Deterministic coverage manifest for the Megalord historical test.

This deliberately distinguishes regenerated OHLC replays from recorded-trade
reports.  It is a small audit helper, not a performance backtest.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def _iso_ms(value: str) -> str:
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).isoformat()


def checklist_coverage(data_dir: Path) -> dict:
    files = sorted(data_dir.glob("*_15m.json"))
    rows = []
    for path in files:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            ts = [str(x["timestamp"]) for x in payload if isinstance(x, dict) and "timestamp" in x]
            if ts:
                rows.append({"symbol": path.stem.removesuffix("_15m"), "bars": len(ts), "start": _iso_ms(min(ts)), "end": _iso_ms(max(ts))})
        except Exception as exc:
            rows.append({"symbol": path.stem, "error": str(exc)})
    return {"status": "historical_ohlc_available", "files": len(rows), "samples": rows[:5], "note": "Current files are short slices, not 1m/3m/1y coverage."}


def build_manifest() -> dict:
    root = Path(__file__).resolve().parent.parent
    checklist = Path(r"C:\Users\piard\.gemini\antigravity\scratch\swing-bos-core\data")
    reading = Path(r"C:\Users\piard\Documents\Codex\2026-11-07\https-youtu-be-j-6bhln-d70\outputs\READİNG")
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "method": "signals regenerated from historical OHLC; recorded trade ledgers are not inputs",
        "engines": {
            "begonya00": {"status": "included", "source": "HistoricalEngineSignalGenerator / MT5 M15"},
            "pragma": {"status": "included_when_data_valid", "source": "Pragma M1 parquet", "known_issue": "duplicate/non-increasing timestamps in November parquet"},
            "trawma": {"status": "included", "source": "Trawma historical simulator"},
            "stigma": {"status": "included", "source": "Stigma historical backtest"},
            "checklist_trigger": {"status": "not_in_common_2025_run", "source": "historical replay exists, but available data is short Nov-2026 slices", "coverage": checklist_coverage(checklist)},
            "reading": {"status": "not_in_common_2025_run", "source": "separate research replay scripts; no verified adapter to Megalord trade contract"},
            "convexity_v2": {"status": "macro_gate_only", "source": "macro compass; not a standalone trade engine"},
        },
        "artifacts": {
            "three_window_backtest": str(root / "megalord_2025_verified_3months.json"),
            "warning": "The three-window result is partial engine coverage and pre-cost R; it must not be presented as full Megalord performance.",
            "checklist_replay_report": r"C:\Users\piard\.gemini\antigravity\scratch\swing-bos-core\evidence\replay\historical-market-replay-batch-report.json",
            "checklist_replay_dataset": r"C:\Users\piard\.gemini\antigravity\scratch\swing-bos-core\evidence\replay\research-dataset.json",
        },
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "megalord_historical_scope_manifest.json"
    out.write_text(json.dumps(build_manifest(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(out)

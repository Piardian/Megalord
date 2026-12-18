"""Repair only chronology-impossible MT5_SYNC entries with an explicit clock offset.

Dry-run by default. Use --apply only after calibrating the same terminal's
server offset independently from multiple fresh quotes.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


def plan(state: dict, offset_seconds: int) -> list[dict]:
    if offset_seconds <= 0:
        raise ValueError("repair offset must be positive")
    repairs = []
    for trade in state.get("closed_trades_history") or []:
        if trade.get("venue") != "MT5" or not str(trade.get("signal_id", "")).startswith("MT5_SYNC_"):
            continue
        entry_value, close_value = trade.get("entry_time"), trade.get("closed_at")
        if not isinstance(entry_value, str) or not isinstance(close_value, str):
            continue
        entry, closed = _parse_utc(entry_value), _parse_utc(close_value)
        if closed >= entry:
            continue
        corrected = entry - timedelta(seconds=offset_seconds)
        if corrected > closed:
            raise ValueError(f"offset does not restore chronology for {trade.get('signal_id')}")
        repairs.append({
            "signal_id": trade.get("signal_id"),
            "ticket": trade.get("ticket"),
            "symbol": trade.get("symbol"),
            "previous_entry_time": entry.isoformat(),
            "corrected_entry_time": corrected.isoformat(),
            "closed_at": closed.isoformat(),
            "offset_seconds": offset_seconds,
        })
    return repairs


def apply(state_path: Path, offset_seconds: int) -> list[dict]:
    raw = state_path.read_bytes()
    state = json.loads(raw.decode("utf-8"))
    repairs = plan(state, offset_seconds)
    if not repairs:
        return []
    by_id = {row["signal_id"]: row for row in repairs}
    for trade in state.get("closed_trades_history") or []:
        repair = by_id.get(trade.get("signal_id"))
        if repair is None:
            continue
        trade["entry_time_before_clock_repair"] = trade["entry_time"]
        trade["entry_time"] = repair["corrected_entry_time"]
        trade["entry_time_clock_repair_offset_seconds"] = offset_seconds
        trade["entry_time_clock_repair_basis"] = "SAME_TERMINAL_FRESH_MULTI_SYMBOL_TICK_CALIBRATION"
        trade["entry_time_clock_repair_independently_broker_deal_verified"] = False
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = state_path.with_name(f"{state_path.stem}.before_mt5_clock_repair_{stamp}{state_path.suffix}")
    shutil.copy2(state_path, backup)
    temp = state_path.with_suffix(state_path.suffix + ".tmp")
    temp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, state_path)
    return [{**row, "backup": str(backup)} for row in repairs]


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=root / "megalord_live_state.json")
    parser.add_argument("--offset-seconds", type=int, required=True)
    parser.add_argument("--apply", action="store_true", help="Write repairs after creating a backup")
    args = parser.parse_args()
    state = json.loads(args.state.read_text(encoding="utf-8"))
    repairs = plan(state, args.offset_seconds)
    if args.apply:
        repairs = apply(args.state, args.offset_seconds)
    print(json.dumps({"mode": "apply" if args.apply else "dry_run", "repairs": repairs}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

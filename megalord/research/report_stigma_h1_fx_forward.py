"""Report the frozen, prospective Stigma H1 Forex shadow cohort.

This is an accounting/reporting utility. It does not send orders or alter the
Stigma watcher. Rows without a timezone-aware entry_time are never admitted.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = ROOT / "backtests" / "2026-12-04-stigma-h1-forex-forward-protocol-v5.json"
OUTPUT = ROOT / "backtests" / "2026-12-04-stigma-h1-forex-forward-current.json"
CCY = {"AUD", "CAD", "CHF", "EUR", "GBP", "HKD", "JPY", "NOK", "NZD", "SEK", "SGD", "USD"}
SEED = 20261204
BOOTSTRAP_REPS = 10_000


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_utc(value: Any) -> datetime:
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timestamp is not timezone-aware")
    return dt.astimezone(timezone.utc)


def is_fx(symbol: Any) -> bool:
    symbol = str(symbol or "")
    return bool(re.fullmatch(r"[A-Z]{6}", symbol)) and symbol[:3] in CCY and symbol[3:] in CCY


def pf(values: list[float]) -> float | None:
    wins = sum(v for v in values if v > 0)
    losses = -sum(v for v in values if v < 0)
    return wins / losses if losses else None


def max_drawdown(values: list[float]) -> float:
    equity = peak = drawdown = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    return drawdown


def day_block_ci(rows: list[dict[str, Any]], *, cost_multiple: float) -> dict[str, float] | None:
    by_day: dict[str, list[float]] = {}
    for row in rows:
        day = row["entry_dt"].date().isoformat()
        value = row["gross_r"] - cost_multiple * row["cost_r"]
        by_day.setdefault(day, []).append(value)
    days = sorted(by_day)
    if len(days) < 2:
        return None

    rng = random.Random(SEED)
    means: list[float] = []
    for _ in range(BOOTSTRAP_REPS):
        sample = [rng.choice(days) for _ in days]
        values = [v for day in sample for v in by_day[day]]
        if values:
            means.append(sum(values) / len(values))
    means.sort()
    lo = means[int(0.025 * (len(means) - 1))]
    hi = means[int(0.975 * (len(means) - 1))]
    return {"lower_95_mean_net_r_per_trade": lo, "upper_95_mean_net_r_per_trade": hi,
            "utc_entry_days": len(days), "reps": BOOTSTRAP_REPS, "seed": SEED}


def main() -> None:
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if protocol.get("status") != "ACTIVE":
        raise SystemExit(f"Protocol is not active: {protocol.get('status')}")

    source = protocol["source"]
    integrity = {}
    for path_key, hash_key in (
        ("whitelist_path", "whitelist_sha256_at_freeze"),
        ("position_engine_path", "position_engine_sha256_at_freeze"),
        ("pipeline_path", "pipeline_sha256_at_freeze"),
        ("performance_writer_path", "performance_writer_sha256_at_freeze"),
    ):
        path = Path(source[path_key])
        integrity[path_key] = {
            "path": str(path),
            "unchanged_since_freeze": sha256(path) == source[hash_key],
        }
    reporter = Path(protocol["report_generator"]["path"])
    integrity["report_generator"] = {
        "path": str(reporter),
        "unchanged_since_freeze": sha256(reporter) == protocol["report_generator"]["sha256_at_protocol_freeze"],
    }

    tracker = Path(source["tracker_path"])
    live_path = Path(source["live_positions_path"])
    pending_path = Path(source["pending_positions_path"])
    cutoff = parse_utc(protocol["include_entries_at_or_after_utc"])
    live_now = json.loads(live_path.read_text(encoding="utf-8")) if live_path.exists() else {}
    pending_now = json.loads(pending_path.read_text(encoding="utf-8")) if pending_path.exists() else {}
    new_entries_while_open: list[str] = []
    for key, pos in {**live_now, **pending_now}.items():
        try:
            entry = parse_utc(pos.get("entry_time") or pos.get("signal_time"))
        except (TypeError, ValueError):
            new_entries_while_open.append(f"UNRESOLVED:{key}")
            continue
        if entry >= cutoff:
            new_entries_while_open.append(str(key))
    state_matches_start = not any(key.startswith("UNRESOLVED:") for key in new_entries_while_open)
    integrity["live_positions_state"] = {
        "path": str(live_path),
        "current_position_count": len(live_now),
    }
    integrity["pending_positions_state"] = {
        "path": str(pending_path),
        "current_position_count": len(pending_now),
    }
    if not state_matches_start:
        integrity["positions_at_cutoff"] = {
            "status": "UNRESOLVED_POSITION_WITHOUT_ENTRY_TIME",
            "message": "At least one active or pending position has no timezone-aware entry timestamp; do not include its close until provenance is available.",
        }
    raw = json.loads(tracker.read_text(encoding="utf-8"))
    counts = {"history_rows": len(raw.get("history", [])), "wrong_timeframe": 0,
              "not_fx": 0, "missing_entry_time": 0, "invalid_entry_time": 0,
              "before_cutoff": 0, "invalid_exit_time": 0}
    selected: list[dict[str, Any]] = []

    for row in raw.get("history", []):
        if row.get("tf", row.get("timeframe")) != "H1":
            counts["wrong_timeframe"] += 1
            continue
        if not is_fx(row.get("symbol")):
            counts["not_fx"] += 1
            continue
        if row.get("schema_version") != protocol["history_schema"]["eligible_closed_rows_must_have_schema_version"]:
            counts["legacy_schema_rows"] = counts.get("legacy_schema_rows", 0) + 1
            continue
        if not row.get("entry_time"):
            counts["missing_entry_time"] += 1
            continue
        try:
            entry_dt = parse_utc(row["entry_time"])
        except (TypeError, ValueError):
            counts["invalid_entry_time"] += 1
            continue
        if entry_dt < cutoff:
            counts["before_cutoff"] += 1
            continue
        try:
            exit_dt = parse_utc(row.get("exit_time") or row.get("time"))
        except (TypeError, ValueError):
            counts["invalid_exit_time"] += 1
            continue
        try:
            gross_r = float(row["gross_r"])
            net_r = float(row["net_r"])
        except (KeyError, TypeError, ValueError):
            counts["invalid_exit_time"] += 1
            continue
        selected.append({**row, "entry_dt": entry_dt, "exit_dt": exit_dt,
                         "gross_r": gross_r, "net_r": net_r,
                         "cost_r": gross_r - net_r})

    selected.sort(key=lambda row: (row["entry_dt"], row.get("symbol", ""), row["exit_dt"]))
    gross = [row["gross_r"] for row in selected]
    base = [row["net_r"] for row in selected]
    costs = [row["cost_r"] for row in selected]
    stress15 = [row["gross_r"] - 1.5 * row["cost_r"] for row in selected]
    stress20 = [row["gross_r"] - 2.0 * row["cost_r"] for row in selected]
    now = datetime.now(timezone.utc)
    elapsed_days = max(0.0, (now - cutoff).total_seconds() / 86400.0)

    ci = day_block_ci(selected, cost_multiple=1.5) if selected else None
    sample_ready = len(selected) >= 50 and elapsed_days >= 56
    source_ok = all(
        item["unchanged_since_freeze"]
        for item in integrity.values()
        if "unchanged_since_freeze" in item
    ) and state_matches_start
    passes = bool(
        sample_ready and source_ok and sum(base) > 0 and sum(stress15) > 0
        and (pf(stress15) or 0.0) > 1.10 and ci
        and ci["lower_95_mean_net_r_per_trade"] > 0
    )
    if not source_ok:
        status = "INVALIDATED_SOURCE_CHANGED"
    elif not sample_ready:
        status = "COLLECTING"
    else:
        status = "RESEARCH_CANDIDATE_PASS" if passes else "RESEARCH_CANDIDATE_FAIL"

    actual_fill_rows = [row for row in selected if row.get("actual_broker_fill") is True]
    symbols = {}
    for symbol in sorted({row.get("symbol", "") for row in selected}):
        group = [row for row in selected if row.get("symbol") == symbol]
        vals = [row["gross_r"] - 1.5 * row["cost_r"] for row in group]
        symbols[symbol] = {"trades": len(group), "net_r_at_1_5x_cost": sum(vals), "pf_at_1_5x_cost": pf(vals)}

    result = {
        "classification": "PROSPECTIVE_STIGMA_H1_FOREX_SHADOW_REPORT",
        "protocol_path": str(PROTOCOL),
        "protocol_version": protocol["protocol_version"],
        "status": status,
        "generated_utc": now.isoformat(timespec="seconds"),
        "cohort_entry_cutoff_utc": cutoff.isoformat(timespec="seconds"),
        "source_integrity": integrity,
        "positions_at_cutoff_state_matches_start": state_matches_start,
        "new_positions_since_cutoff": new_entries_while_open,
        "positions_at_cutoff_state_matches_start": state_matches_start,
        "tracker_sha256_current": sha256(tracker),
        "elapsed_calendar_days": round(elapsed_days, 4),
        "counts": {**counts, "eligible_new_closed_trades": len(selected)},
        "metrics": {
            "gross_r": sum(gross), "modeled_net_r": sum(base), "modeled_cost_r": sum(costs),
            "net_pf": pf(base), "net_r_at_1_5x_cost": sum(stress15), "pf_at_1_5x_cost": pf(stress15),
            "net_r_at_2x_cost": sum(stress20), "pf_at_2x_cost": pf(stress20),
            "max_drawdown_r_base": max_drawdown(base),
            "bootstrap_1_5x_cost_mean_r_per_trade": ci,
        },
        "by_symbol_at_1_5x_cost": symbols,
        "broker_cash": {"linked_fills": len(actual_fill_rows), "eligible_trades": len(selected),
                        "actual_commission_swap_coverage": "UNAVAILABLE unless linked rows include both cash fields"},
        "interpretation": "A pass is research-candidate status only. Fixed cost proxies are not broker net cash and do not authorize real trading.",
    }
    OUTPUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

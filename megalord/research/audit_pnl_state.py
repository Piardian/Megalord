"""Read-only consistency audit for Megalord's persisted PnL state."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path


def parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def audit(state: dict) -> dict:
    history = state.get("closed_trades_history") or []
    perf = state.get("performance_summary") or {}
    as_of = state.get("current_date_utc")
    by_day: dict[str, dict] = defaultdict(lambda: {"count": 0, "net_r": 0.0, "loss_r": 0.0, "loss_by_venue": defaultdict(float)})
    total_r = 0.0
    invalid_close_times = 0
    close_before_entry = []
    missing_mt5_usd = 0
    by_engine: dict[str, dict] = defaultdict(lambda: {
        "trade_count": 0, "wins": 0, "losses": 0, "net_r": 0.0,
        "recorded_realized_usd": 0.0, "rows_with_realized_usd": 0,
        "classification": "SIGNAL_ATTRIBUTED_UNVERIFIED",
    })
    attribution = {
        "imported_positions": {"trade_count": 0, "net_r": 0.0},
        "non_imported_signal_rows": {"trade_count": 0, "net_r": 0.0},
    }

    for trade in history:
        r_value = trade.get("net_pnl_r")
        if not isinstance(r_value, (int, float)):
            continue
        r_value = float(r_value)
        total_r += r_value
        engine = str(trade.get("engine_name") or trade.get("engine") or "UNKNOWN")
        engine_row = by_engine[engine]
        engine_row["trade_count"] += 1
        engine_row["net_r"] += r_value
        engine_row["wins"] += int(r_value > 0)
        engine_row["losses"] += int(r_value < 0)
        signal_id = str(trade.get("signal_id") or "").upper()
        imported = engine.lower().endswith("_synced") or signal_id.startswith(("MT5_SYNC_", "BINANCE_SYNC_"))
        engine_row["classification"] = "IMPORTED_POSITION" if imported else "SIGNAL_ATTRIBUTED_UNVERIFIED"
        group = attribution["imported_positions" if imported else "non_imported_signal_rows"]
        group["trade_count"] += 1
        group["net_r"] += r_value
        cash = trade.get("realized_usd")
        if isinstance(cash, (int, float)):
            engine_row["recorded_realized_usd"] += float(cash)
            engine_row["rows_with_realized_usd"] += 1
        else:
            engine_row["classification"] = "SIGNAL_ATTRIBUTED_WITH_MISSING_CASH"
        closed = parse_time(trade.get("closed_at"))
        if closed is None:
            invalid_close_times += 1
            continue
        day = closed.date().isoformat()
        row = by_day[day]
        row["count"] += 1
        row["net_r"] += r_value
        venue = str(trade.get("venue") or "UNKNOWN").upper()
        if r_value < 0:
            row["loss_r"] += abs(r_value)
            row["loss_by_venue"][venue] += abs(r_value)
        entered = parse_time(trade.get("entry_time"))
        if entered is not None and closed < entered:
            close_before_entry.append({
                "signal_id": trade.get("signal_id"),
                "symbol": trade.get("symbol"),
                "entry_time": trade.get("entry_time"),
                "closed_at": trade.get("closed_at"),
            })
        if venue == "MT5" and trade.get("realized_usd") is None:
            missing_mt5_usd += 1

    day_row = by_day.get(as_of, {"count": 0, "net_r": 0.0, "loss_r": 0.0, "loss_by_venue": {}})
    stored_venue = state.get("daily_realized_loss_r_by_venue") or {}
    calculated_venue = dict(day_row["loss_by_venue"])
    venues = sorted(set(stored_venue) | set(calculated_venue))
    venue_differences = {
        venue: round(float(stored_venue.get(venue, 0.0)) - float(calculated_venue.get(venue, 0.0)), 4)
        for venue in venues
        if abs(float(stored_venue.get(venue, 0.0)) - float(calculated_venue.get(venue, 0.0))) > 0.01
    }
    mismatches = {}
    comparisons = {
        "lifetime_trade_count": (len(history), perf.get("total_trades")),
        "lifetime_net_r": (round(total_r, 4), perf.get("net_r")),
        "daily_net_r": (round(float(day_row["net_r"]), 4), state.get("daily_realized_pnl_r")),
        "daily_loss_r": (round(float(day_row["loss_r"]), 4), state.get("daily_realized_loss_r")),
    }
    for label, (calculated, stored) in comparisons.items():
        if stored is None or abs(float(calculated) - float(stored)) > 0.01:
            mismatches[label] = {"from_closed_history": calculated, "stored_state": stored}
    if venue_differences:
        mismatches["daily_loss_by_venue"] = {
            "from_closed_history": {k: round(v, 4) for k, v in calculated_venue.items()},
            "stored_state": {k: round(float(v), 4) for k, v in stored_venue.items()},
            "stored_minus_history": venue_differences,
        }
    if invalid_close_times:
        mismatches["invalid_close_times"] = invalid_close_times

    attribution["imported_positions"]["net_r"] = round(attribution["imported_positions"]["net_r"], 4)
    attribution["non_imported_signal_rows"]["net_r"] = round(attribution["non_imported_signal_rows"]["net_r"], 4)
    for row in by_engine.values():
        row["net_r"] = round(row["net_r"], 4)
        row["recorded_realized_usd"] = round(row["recorded_realized_usd"], 4)

    return {
        "classification": "READ_ONLY_PERSISTED_PNL_CONSISTENCY_AUDIT",
        "as_of_utc_date": as_of,
        "closed_trade_rows": len(history),
        "from_closed_history": {
            "lifetime_net_r": round(total_r, 4),
            "daily_trade_count": day_row["count"],
            "daily_net_r": round(float(day_row["net_r"]), 4),
            "daily_loss_r": round(float(day_row["loss_r"]), 4),
            "daily_loss_by_venue": {k: round(v, 4) for k, v in calculated_venue.items()},
        },
        "strategy_attribution": {
            "definition": "MT5_Synced/Binance_Synced rows and MT5_SYNC_/BINANCE_SYNC_ ids are imported positions; all other rows are signal-attributed records, not automatically broker-verified.",
            "imported_positions": attribution["imported_positions"],
            "non_imported_signal_rows": attribution["non_imported_signal_rows"],
            "by_engine": dict(sorted(by_engine.items())),
            "cash_warning": "Recorded USD values are shown per engine only; paper and broker venues are not a single comparable cash PnL.",
        },
        "stored_state": {
            "lifetime_net_r": perf.get("net_r"),
            "daily_net_r": state.get("daily_realized_pnl_r"),
            "daily_loss_r": state.get("daily_realized_loss_r"),
            "daily_loss_by_venue": stored_venue,
        },
        "close_before_entry": close_before_entry,
        "invalid_close_times": invalid_close_times,
        "mt5_rows_missing_realized_usd": missing_mt5_usd,
        "mismatches": mismatches,
        "status": "INCONSISTENT" if mismatches or close_before_entry else "CONSISTENT",
    }


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=root / "megalord_live_state.json")
    args = parser.parse_args()
    result = audit(json.loads(args.state.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result["status"] == "INCONSISTENT" else 0


if __name__ == "__main__":
    raise SystemExit(main())

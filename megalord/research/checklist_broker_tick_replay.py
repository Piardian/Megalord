"""Read-only, The5ers bid/ask replay for ChecklistTrigger's historical signals.

The OHLC replay identifies the setup levels and signal time. This script asks
the broker's archived ticks whether a midpoint limit could actually fill and
whether executable bid/ask later touched its stop or target. It never sends or
modifies orders. Commission per unit is estimated from this demo account's
closed broker positions by symbol; rollover crossings remain explicitly
unpriced because historical swap schedules are not in deal data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from megalord.live.deal_accounting import summarize_closed_position
from megalord.research.broker_clock import observed_server_offset_seconds


EXPECTED_SERVER = "FivePercentOnline-Real"
DEFAULT_TERMINAL = Path(r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe")
DEFAULT_DATASET = Path(r"C:\Users\piard\.gemini\antigravity\scratch\swing-bos-core\evidence\replay\research-dataset.json")
TIMEFRAME_SECONDS = 15 * 60


def _dt_ms(value: int) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000.0, timezone.utc)


def commission_profile(mt5, start: datetime) -> dict:
    deals = mt5.history_deals_get(start, datetime.now(timezone.utc)) or ()
    by_position: dict[int, list] = defaultdict(list)
    for deal in deals:
        position_id = int(getattr(deal, "position_id", 0) or 0)
        if position_id:
            by_position[position_id].append(deal)
    by_symbol: dict[str, dict] = defaultdict(lambda: {"commission": 0.0, "volume": 0.0, "closed_positions": 0})
    for position_id, group in by_position.items():
        summary = summarize_closed_position(group, position_id)
        if summary is None:
            continue
        symbol = next((str(getattr(deal, "symbol", "")) for deal in group if getattr(deal, "symbol", "")), "")
        if not symbol:
            continue
        row = by_symbol[symbol]
        row["commission"] += float(summary["commission"])
        row["volume"] += float(summary["entered_volume"])
        row["closed_positions"] += 1
    return {
        symbol: {
            "commission_usd_per_volume": abs(row["commission"]) / row["volume"] if row["volume"] else None,
            "reference_closed_positions": row["closed_positions"],
            "reference_entered_volume": row["volume"],
            "reference_commission_usd": row["commission"],
        }
        for symbol, row in by_symbol.items()
    }


def _volume_for_risk(mt5, info, side: int, symbol: str, entry: float, stop: float, risk_usd: float) -> tuple[float | None, float | None, str]:
    one_lot_loss = mt5.order_calc_profit(side, symbol, 1.0, entry, stop)
    if one_lot_loss is None or not math.isfinite(float(one_lot_loss)) or float(one_lot_loss) >= 0:
        return None, None, "ORDER_CALC_PROFIT_UNAVAILABLE"
    per_lot_risk = abs(float(one_lot_loss))
    raw_volume = risk_usd / per_lot_risk
    step = float(info.volume_step)
    if step <= 0:
        return None, None, "INVALID_VOLUME_STEP"
    volume = math.floor(raw_volume / step + 1e-10) * step
    if volume + 1e-10 < float(info.volume_min):
        return None, None, "RISK_BUDGET_BELOW_MIN_VOLUME"
    actual_risk = abs(float(mt5.order_calc_profit(side, symbol, volume, entry, stop) or 0.0))
    return volume, actual_risk, "OK"


def _rollover_count(entry: datetime, exit_time: datetime, server_offset_seconds: int) -> int:
    utc_hour = (24 - (server_offset_seconds // 3600)) % 24
    boundary = entry.replace(hour=utc_hour, minute=0, second=0, microsecond=0)
    if boundary <= entry:
        boundary += timedelta(days=1)
    count = 0
    while boundary <= exit_time:
        count += 1
        boundary += timedelta(days=1)
    return count


def replay_one(row: dict, mt5, commission: dict, offset_seconds: int, *, risk_usd: float, pending_ttl_seconds: int) -> dict:
    symbol = str(row["symbol"])
    info = mt5.symbol_info(symbol)
    base = {
        "signal_id": row.get("signalId"), "symbol": symbol,
        "direction": str(row.get("direction", "")).upper(),
        "signal_time_utc": row.get("signalTimeUtc"),
        "source_ohlc_outcome": row.get("outcomeType"),
        "source_ohlc_r": row.get("realizedR"),
        "entry_mode": row.get("entryMode"),
    }
    if info is None:
        return {**base, "status": "BROKER_SYMBOL_UNAVAILABLE"}
    direction = base["direction"]
    if direction not in ("LONG", "SHORT"):
        return {**base, "status": "INVALID_DIRECTION"}
    entry_level = float(row.get("plannedEntryPrice") or row.get("entryPrice") or 0.0)
    stop = float(row.get("stopPrice") or 0.0)
    target = float(row.get("targetPrice") or 0.0)
    if min(entry_level, stop, target) <= 0:
        return {**base, "status": "INVALID_PRICE_LEVELS"}

    signal_ms = int(row.get("signalTimestamp") or row.get("entryTimestamp"))
    signal_time = _dt_ms(signal_ms)
    expiry = signal_time + timedelta(seconds=pending_ttl_seconds)
    source_exit = _dt_ms(int(row.get("exitTimestamp") or row["entryTimestamp"]))
    data_end = max(source_exit, _dt_ms(int(row["entryTimestamp"]))) + timedelta(seconds=TIMEFRAME_SECONDS)
    data_start = signal_time - timedelta(seconds=1)
    ticks = mt5.copy_ticks_range(symbol, data_start, data_end, mt5.COPY_TICKS_ALL)
    if ticks is None or len(ticks) == 0:
        return {**base, "status": "BROKER_TICKS_UNAVAILABLE", "broker_error": str(mt5.last_error())}

    side = mt5.ORDER_TYPE_BUY if direction == "LONG" else mt5.ORDER_TYPE_SELL
    fill = None
    fill_index = None
    fill_time = None
    fill_price = None
    valid_ticks = 0
    for index, tick in enumerate(ticks):
        tick_time = datetime.fromtimestamp(int(tick["time_msc"]) / 1000.0, timezone.utc)
        bid, ask = float(tick["bid"]), float(tick["ask"])
        if tick_time < signal_time or tick_time > expiry or bid <= 0 or ask < bid or ask <= 0:
            continue
        valid_ticks += 1
        if direction == "LONG" and ask <= entry_level:
            fill_price = min(entry_level, ask)
        elif direction == "SHORT" and bid >= entry_level:
            fill_price = max(entry_level, bid)
        else:
            continue
        fill_index, fill_time = index, tick_time
        fill = tick
        break
    if fill is None:
        return {**base, "status": "NO_EXECUTABLE_LIMIT_FILL", "ticks_received": len(ticks),
                "valid_quotes": valid_ticks, "order_expiry_utc": expiry.isoformat()}

    # Price-side accounting: a long opens on ask and exits on bid; short is inverse.
    # Size at the signal's planned entry and stop, as the engine does before a
    # pending order is placed. A later, gapped quote must not resize history.
    if direction == "LONG" and fill_price <= stop or direction == "SHORT" and fill_price >= stop:
        return {**base, "status": "INVALID_FILL_STOP_SIDE",
                "detail": "Broker limit condition first became true only after market had crossed the signal stop; valid stop geometry no longer exists.",
                "fill_time_utc": fill_time.isoformat(), "fill_price": fill_price,
                "planned_entry_price": entry_level, "stop_price": stop,
                "source_exit_time_utc": row.get("exitTimeUtc")}
    volume, actual_risk_usd, sizing_status = _volume_for_risk(mt5, info, side, symbol, entry_level, stop, risk_usd)
    if sizing_status != "OK":
        return {**base, "status": sizing_status, "fill_time_utc": fill_time.isoformat(), "fill_price": fill_price}

    exit_reason = None
    exit_price = None
    exit_time = None
    exit_tick_index = None
    for index in range(fill_index + 1, len(ticks)):
        tick = ticks[index]
        tick_time = datetime.fromtimestamp(int(tick["time_msc"]) / 1000.0, timezone.utc)
        if tick_time > data_end:
            break
        bid, ask = float(tick["bid"]), float(tick["ask"])
        if bid <= 0 or ask < bid or ask <= 0:
            continue
        if direction == "LONG":
            if bid <= stop:
                exit_reason, exit_price = "STOP", bid
            elif bid >= target:
                exit_reason, exit_price = "TARGET", max(target, bid)
        else:
            if ask >= stop:
                exit_reason, exit_price = "STOP", ask
            elif ask <= target:
                exit_reason, exit_price = "TARGET", min(target, ask)
        if exit_reason:
            exit_time, exit_tick_index = tick_time, index
            break
    if exit_reason is None:
        return {**base, "status": "NOT_CLOSED_ON_BROKER_TICKS", "fill_time_utc": fill_time.isoformat(),
                "fill_price": fill_price, "ticks_received": len(ticks), "valid_quotes": valid_ticks,
                "broker_horizon_end_utc": data_end.isoformat()}

    cash_gross = mt5.order_calc_profit(side, symbol, volume, fill_price, exit_price)
    if cash_gross is None or not math.isfinite(float(cash_gross)):
        return {**base, "status": "CASH_CONVERSION_UNAVAILABLE", "fill_time_utc": fill_time.isoformat(),
                "exit_time_utc": exit_time.isoformat(), "exit_reason": exit_reason}
    fee_row = commission.get(symbol)
    commission_rate = fee_row.get("commission_usd_per_volume") if fee_row else None
    if commission_rate is None:
        return {**base, "status": "COMMISSION_REFERENCE_UNAVAILABLE", "fill_time_utc": fill_time.isoformat(),
                "exit_time_utc": exit_time.isoformat(), "exit_reason": exit_reason,
                "gross_cash_usd": float(cash_gross), "volume": volume}
    commission_usd = float(volume) * float(commission_rate)
    rollover_count = _rollover_count(fill_time, exit_time, offset_seconds)
    net_without_swap = float(cash_gross) - commission_usd
    return {
        **base,
        "status": "CLOSED_WITH_EMPIRICAL_COMMISSION_SWAP_UNKNOWN" if rollover_count else "CLOSED_WITH_EMPIRICAL_COMMISSION",
        "fill_time_utc": fill_time.isoformat(), "fill_price": fill_price,
        "exit_time_utc": exit_time.isoformat(), "exit_reason": exit_reason, "exit_price": exit_price,
        "source_entry_time_utc": row.get("entryTimeUtc"), "source_exit_time_utc": row.get("exitTimeUtc"),
        "source_exit_reason": row.get("exitReason"), "broker_ticks_received": len(ticks),
        "valid_quotes_in_pending_window": valid_ticks, "volume": volume,
        "planned_risk_usd": risk_usd, "actual_risk_usd_after_volume_step": actual_risk_usd,
        "gross_cash_usd": round(float(cash_gross), 2),
        "empirical_commission_usd": round(commission_usd, 2),
        "empirical_commission_usd_per_volume": commission_rate,
        "commission_reference_closed_positions": fee_row["reference_closed_positions"],
        "net_before_swap_usd": round(net_without_swap, 2),
        "net_before_swap_r": round(net_without_swap / actual_risk_usd, 4) if actual_risk_usd else None,
        "rollover_crossings": rollover_count,
        "swap_usd": None if rollover_count else 0.0,
        "net_complete": rollover_count == 0,
    }


def main() -> int:
    project = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--config", type=Path, default=project / "config" / "megalord_config.json")
    parser.add_argument("--terminal", type=Path, default=DEFAULT_TERMINAL)
    parser.add_argument("--initial-equity", type=float, default=10000.0)
    parser.add_argument("--output", type=Path, default=project / "backtests" / "2026-12-04-checklist-broker-tick-replay" / "results.json")
    args = parser.parse_args()
    current_config = json.loads(args.config.read_text(encoding="utf-8"))
    risk_pct = float((current_config.get("risk_sizing") or {}).get("base_risk_pct", 1.0))
    risk_usd = args.initial_equity * risk_pct / 100.0
    pending_ttl_seconds = int((current_config.get("signal_quality_filter") or {}).get("max_pending_limit_age_seconds", 14400))
    rows = json.loads(args.dataset.read_text(encoding="utf-8"))
    signals = [row for row in rows if row.get("outcomeIsResolved") and row.get("entryTriggered")]
    if not signals:
        raise SystemExit("No resolved historical entries in dataset")
    import MetaTrader5 as mt5
    if not mt5.initialize(path=str(args.terminal), timeout=10000):
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    try:
        account = mt5.account_info()
        if account is None or str(getattr(account, "server", "")) != EXPECTED_SERVER:
            raise SystemExit("Refusing: expected The5ers FivePercentOnline-Real account is not selected")
        if int(getattr(account, "trade_mode", -1)) != int(getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)):
            raise SystemExit("Refusing: historical replay requires a demo account")
        symbols = [str(row["symbol"]) for row in signals]
        offset = observed_server_offset_seconds(mt5, symbols=symbols)
        first_signal = min(_dt_ms(int(row.get("signalTimestamp") or row["entryTimestamp"])) for row in signals)
        commission = commission_profile(mt5, first_signal - timedelta(days=90))
        results = [replay_one(row, mt5, commission, offset, risk_usd=risk_usd, pending_ttl_seconds=pending_ttl_seconds) for row in signals]
    finally:
        mt5.shutdown()

    completed = [row for row in results if row.get("status", "").startswith("CLOSED_WITH_EMPIRICAL_COMMISSION")]
    complete_net = [row for row in completed if row.get("net_complete")]
    summary = {
        "classification": "READ_ONLY_THE5ERS_DEMO_HISTORICAL_BID_ASK_LIMIT_ORDER_REPLAY",
        "broker_server": EXPECTED_SERVER, "trade_mode": "DEMO", "account_currency": "USD",
        "reported_epoch_offset_seconds": offset,
        "source_dataset": str(args.dataset), "source_dataset_rows": len(rows),
        "source_dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "project_config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
        "initial_equity_usd": args.initial_equity, "configured_base_risk_pct": risk_pct,
        "planned_risk_usd_per_trade": risk_usd, "pending_limit_ttl_seconds": pending_ttl_seconds,
        "checklist_allowed_categories": ((current_config.get("allocator") or {}).get("engine_allowed_categories") or {}).get("ChecklistTrigger"),
        "signals": len(signals), "completed_with_historical_bid_ask": len(completed),
        "complete_net_after_empirical_commission_no_swap_crossing": len(complete_net),
        "no_executable_fill": sum(row.get("status") == "NO_EXECUTABLE_LIMIT_FILL" for row in results),
        "invalid_fill_stop_geometry": sum(row.get("status") == "INVALID_FILL_STOP_SIDE" for row in results),
        "symbol_or_quote_data_missing": sum(row.get("status") in {"BROKER_SYMBOL_UNAVAILABLE", "BROKER_TICKS_UNAVAILABLE"} for row in results),
        "gross_cash_usd": round(sum(float(row.get("gross_cash_usd", 0.0)) for row in completed), 2),
        "empirical_commission_usd": round(sum(float(row.get("empirical_commission_usd", 0.0)) for row in completed), 2),
        "net_before_swap_usd_all_completed": round(sum(float(row.get("net_before_swap_usd", 0.0)) for row in completed), 2),
        "net_before_swap_usd_complete_subset": round(sum(float(row.get("net_before_swap_usd", 0.0)) for row in complete_net), 2),
        "net_before_swap_r_complete_subset": round(sum(float(row.get("net_before_swap_r", 0.0)) for row in complete_net), 4),
        "known_limits": [
            "Signals and levels come from a short, separate OHLC replay, not a full Megalord historical reconstruction.",
            "Entry is a limit order activated at source signal time and expires after four hours.",
            "Bid/ask comes from The5ers historical ticks; stop exits use the first executable quote, with no extra latency model.",
            "Commission is estimated from closed positions on this demo account, by symbol and traded volume.",
            "Any broker-server midnight crossing is excluded from complete net because historical swap schedules are unavailable.",
            "No orders were submitted; result is a historical broker-quote replay, not a live fill statement.",
        ],
        "commission_profile": commission,
        "records": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key not in {"records", "commission_profile", "known_limits"}}, indent=2, ensure_ascii=False))
    print("STATUS_COUNTS", json.dumps({status: sum(row.get("status") == status for row in results) for status in sorted({row.get("status") for row in results})}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

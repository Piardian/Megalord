"""Read-only MT5 deal reconciliation for Megalord's persisted closed trades.

The optional --apply mode updates only the local Megalord JSON after creating a
backup. It never sends or modifies broker orders. It refuses an unexpected
server or non-demo account.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from megalord.live.deal_accounting import summarize_closed_position
from megalord.research.broker_clock import observed_server_offset_seconds


EXPECTED_SERVER = "FivePercentOnline-Real"
DEFAULT_TERMINAL = Path(r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe")


def _utc_from_deal(deal, offset_seconds: int) -> str:
    time_msc = int(getattr(deal, "time_msc", 0) or 0)
    stamp = time_msc / 1000.0 if time_msc else float(deal.time)
    return datetime.fromtimestamp(stamp - offset_seconds, tz=timezone.utc).isoformat()


def _ticket_ids(trade: dict) -> list[int]:
    values = []
    for key in ("leg1_ticket", "leg2_ticket"):
        value = trade.get(key)
        if value and int(value) not in values:
            values.append(int(value))
    if not values:
        value = trade.get("ticket")
        if value:
            values.append(int(value))
    return values


def collect(state: dict, mt5, *, expected_server: str = EXPECTED_SERVER, current_config: dict | None = None) -> dict:
    account = mt5.account_info()
    if account is None:
        raise RuntimeError("MT5 account_info unavailable")
    server = str(getattr(account, "server", "") or "")
    if server != expected_server:
        raise RuntimeError(f"Unexpected MT5 server: {server!r}")
    demo_mode = int(getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0))
    if int(getattr(account, "trade_mode", -1)) != demo_mode:
        raise RuntimeError("Refusing reconciliation unless MT5 account is demo mode")

    requested_symbols = [
        str(trade.get("broker_symbol") or trade.get("symbol") or "")
        for trade in state.get("closed_trades_history") or []
        if trade.get("venue") == "MT5"
    ]
    offset = observed_server_offset_seconds(mt5, symbols=requested_symbols)
    rows = []
    matched_groups = 0
    cash_matches = 0
    for trade in state.get("closed_trades_history") or []:
        if trade.get("venue") != "MT5":
            continue
        legs = []
        for ticket in _ticket_ids(trade):
            deals = mt5.history_deals_get(position=ticket) or ()
            summary = summarize_closed_position(deals, ticket)
            if summary is None:
                legs.append({"position_id": ticket, "status": "NO_COMPLETE_BROKER_DEAL_GROUP"})
                continue
            entries = [d for d in deals if int(getattr(d, "entry", -1)) == 0]
            exits = [d for d in deals if int(getattr(d, "entry", -1)) in (1, 3)]
            if not entries or not exits:
                legs.append({"position_id": ticket, "status": "ENTRY_OR_EXIT_MISSING"})
                continue
            entry = min(entries, key=lambda d: (getattr(d, "time_msc", 0) or d.time * 1000, d.ticket))
            exit_deal = max(exits, key=lambda d: (getattr(d, "time_msc", 0) or d.time * 1000, d.ticket))
            legs.append({
                "position_id": ticket,
                "status": "MATCHED",
                "symbol": str(getattr(entry, "symbol", "") or ""),
                "broker_net_usd": round(float(summary["profit"]), 2),
                "gross_profit_usd": round(float(summary["gross_profit"]), 2),
                "commission_usd": round(float(summary["commission"]), 2),
                "swap_usd": round(float(summary["swap"]), 2),
                "fee_usd": round(float(summary["fee"]), 2),
                "entry_time_utc": _utc_from_deal(entry, offset),
                "exit_time_utc": _utc_from_deal(exit_deal, offset),
                "deal_tickets": summary["deal_tickets"],
                "entered_volume": summary["entered_volume"],
                "exited_volume": summary["exited_volume"],
            })

        complete = bool(legs) and all(leg.get("status") == "MATCHED" for leg in legs)
        broker_net = round(sum(float(leg["broker_net_usd"]) for leg in legs if leg.get("status") == "MATCHED"), 2)
        stored_cash = round(sum(float(trade.get(k) or 0.0) for k in ("leg1_profit", "leg2_profit")), 2)
        cash_match = complete and abs(broker_net - stored_cash) <= 0.01
        matched_groups += int(complete)
        cash_matches += int(cash_match)
        entries = [leg["entry_time_utc"] for leg in legs if leg.get("status") == "MATCHED"]
        exits = [leg["exit_time_utc"] for leg in legs if leg.get("status") == "MATCHED"]
        rows.append({
            "signal_id": trade.get("signal_id"),
            "engine_name": trade.get("engine_name"),
            "symbol": trade.get("symbol"),
            "ticket_ids": _ticket_ids(trade),
            "status": "MATCHED_CASH" if cash_match else "MATCHED_DEALS_CASH_DIFF" if complete else "UNMATCHED_OR_INCOMPLETE",
            "broker_net_usd": broker_net if complete else None,
            "stored_cash_usd": stored_cash,
            "cash_match": cash_match,
            "broker_entry_times_utc": entries,
            "broker_exit_times_utc": exits,
            "legs": legs,
        })

    matched = [r for r in rows if r["status"] == "MATCHED_CASH"]
    current_config = current_config or {}
    execution_config = current_config.get("mt5_execution") or {}
    configured_login = current_config.get("target_account")
    summary = {
        "classified_as": "READ_ONLY_MT5_DEMO_BROKER_DEAL_RECONCILIATION",
        "broker_server": server,
        "trade_mode": "DEMO",
        "currency": str(getattr(account, "currency", "") or ""),
        "account_login_matches_runtime_state": int(getattr(account, "login", -1)) == int(state.get("account_id", -2)),
        "configured_server": execution_config.get("server"),
        "account_login_matches_current_config": configured_login is not None and int(getattr(account, "login", -1)) == int(configured_login),
        "reported_epoch_offset_seconds": offset,
        "closed_mt5_records": len(rows),
        "complete_broker_position_groups": matched_groups,
        "cash_matched_records": cash_matches,
        "matched_broker_net_usd": round(sum(float(r["broker_net_usd"]) for r in matched), 2),
        "matched_stored_cash_usd": round(sum(float(r["stored_cash_usd"]) for r in matched), 2),
        "records": rows,
    }
    return summary


def apply_reconciliation(state: dict, result: dict) -> int:
    by_id = {row["signal_id"]: row for row in result["records"]}
    applied = 0
    for trade in state.get("closed_trades_history") or []:
        row = by_id.get(trade.get("signal_id"))
        if row is None or row["status"] != "MATCHED_CASH":
            continue
        if trade.get("engine_name") == "MT5_Synced" and row["broker_entry_times_utc"]:
            broker_entry = row["broker_entry_times_utc"][0]
            if trade.get("entry_time") != broker_entry:
                trade.setdefault("entry_time_before_broker_reconcile", trade.get("entry_time"))
                trade["entry_time"] = broker_entry
                trade["entry_time_clock_repair_offset_seconds"] = result["reported_epoch_offset_seconds"]
                trade["entry_time_clock_repair_basis"] = "MATCHED_MT5_HISTORY_DEAL_POSITION_ID"
        trade["realized_usd"] = row["broker_net_usd"]
        trade["broker_net_usd"] = row["broker_net_usd"]
        trade["broker_commission_usd"] = round(sum(float(leg["commission_usd"]) for leg in row["legs"]), 2)
        trade["broker_swap_usd"] = round(sum(float(leg["swap_usd"]) for leg in row["legs"]), 2)
        trade["broker_fee_usd"] = round(sum(float(leg["fee_usd"]) for leg in row["legs"]), 2)
        trade["broker_deal_tickets"] = [ticket for leg in row["legs"] for ticket in leg["deal_tickets"]]
        trade["broker_position_ids"] = row["ticket_ids"]
        trade["broker_entry_times_utc"] = row["broker_entry_times_utc"]
        trade["broker_exit_times_utc"] = row["broker_exit_times_utc"]
        trade["broker_server"] = result["broker_server"]
        trade["broker_trade_mode"] = result["trade_mode"]
        trade["broker_cash_reconciliation_status"] = "MATCHED_MT5_POSITION_DEAL_CASH"
        trade["broker_account_login_matches_runtime_state"] = result["account_login_matches_runtime_state"]
        applied += 1
    return applied


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=root / "megalord_live_state.json")
    parser.add_argument("--config", type=Path, default=root / "config" / "megalord_config.json")
    parser.add_argument("--terminal", type=Path, default=DEFAULT_TERMINAL)
    parser.add_argument("--output", type=Path, default=root / "backtests" / "2026-12-04-the5ers-mt5-reconciliation" / "results.json")
    parser.add_argument("--apply", action="store_true", help="Back up and update the local state JSON")
    args = parser.parse_args()
    import MetaTrader5 as mt5
    if not mt5.initialize(path=str(args.terminal), timeout=10000):
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    try:
        state = json.loads(args.state.read_text(encoding="utf-8"))
        current_config = json.loads(args.config.read_text(encoding="utf-8"))
        result = collect(state, mt5, current_config=current_config)
    finally:
        mt5.shutdown()

    if args.apply:
        applied = apply_reconciliation(state, result)
        backup = args.state.with_name(args.state.stem + ".before_the5ers_deal_reconcile" + args.state.suffix)
        if backup.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup = args.state.with_name(args.state.stem + f".before_the5ers_deal_reconcile_{stamp}" + args.state.suffix)
        shutil.copy2(args.state, backup)
        temp = args.state.with_suffix(args.state.suffix + ".tmp")
        temp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, args.state)
        result["local_state_rows_updated"] = applied
        result["local_state_backup"] = str(backup)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "records"}, indent=2, ensure_ascii=False))
    return 0 if result["complete_broker_position_groups"] == result["closed_mt5_records"] and result["cash_matched_records"] == result["closed_mt5_records"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

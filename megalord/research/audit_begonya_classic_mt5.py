"""Read-only The5ers history audit for Begonya Classic journal attribution.

This script never submits, modifies, or closes orders. It records broker cash
by MT5 magic/comment, and checks whether the Classic journal can be linked to
broker entries by symbol, side, and a wide timestamp window. A match is not
claimed without an explicit broker ticket.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import re
import statistics
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
JOURNAL_PATH = Path(r"C:\Users\piard\.gemini\antigravity\scratch\Begonya\benchmark\benchmark_records.json")
JOURNAL_MARKDOWN_PATH = Path(r"C:\Users\piard\.gemini\antigravity\scratch\Begonya\benchmark\BEGONYA_BENCHMARK_JOURNAL.md")
CONFIG_PATH = ROOT / "config" / "megalord_config.json"
OUTPUT_PATH = ROOT / "backtests" / "2026-12-04-the5ers-demo-attribution-readonly.json"
TERMINAL_PATH = Path(r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe")
EXPECTED_SERVER = "FivePercentOnline-Real"
START_UTC = datetime(2026, 9, 4, tzinfo=timezone.utc)
END_UTC = datetime(2026, 12, 5, tzinfo=timezone.utc)
CLOSED_OUTCOMES = {"BREAK_EVEN", "LOSS", "STOP_LOSS", "WIN", "WIN_PARTIAL_TP_AND_BE"}
CRYPTO_PREFIXES = ("BTC", "ETH", "SOL", "LTC", "ADA", "XRP", "SEI", "IO")


def asset_class(symbol: str) -> str:
    symbol = str(symbol or "").upper()
    if symbol.startswith(CRYPTO_PREFIXES):
        return "CRYPTO"
    if symbol.startswith(("XAU", "XTI", "XPD")):
        return "COMMODITY"
    return "FX"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_journal() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows = json.loads(JOURNAL_PATH.read_text(encoding="utf-8"))
    closed = [row for row in rows if row.get("post_trade_audit", {}).get("actual_outcome") in CLOSED_OUTCOMES]
    markdown = JOURNAL_MARKDOWN_PATH.read_text(encoding="utf-8")
    markdown_blocks = [
        block for block in re.split(r"(?=^###\s+\d+\.)", markdown, flags=re.MULTILINE)
        if re.match(r"^###\s+\d+\.", block)
    ]
    appendix_rows: list[dict[str, Any]] = []
    markdown_no_entry_ids: set[str] = set()
    for block in markdown_blocks:
        heading = block.splitlines()[0]
        number = int(re.match(r"^###\s+(\d+)\.", heading).group(1))
        record_match = re.search(r"Kayıt Kodu:\s*\**\s*([A-Z0-9-]+)", block)
        time_match = re.search(r"\[(\d{4}-\d{2}-\d{2})\s+\d{2}:\d{2}[^/]+/\s*(\d{2}:\d{2})\s+UTC\]", heading)
        symbol_match = re.search(r"—\s*([A-Z0-9]+)\s*\(", heading)
        side_match = re.search(r"\b(AL|SAT)\b", heading)
        outcome_line = next((line for line in block.splitlines() if "Gerçekleşen Sonuç" in line), "")
        if not record_match or not outcome_line:
            continue
        no_entry = any(token in outcome_line.upper() for token in ("PAS GEÇİLDİ", "RETEST VERMEDİ", "INVALID_NO_ENTRY"))
        if no_entry:
            markdown_no_entry_ids.add(record_match.group(1))
        if number <= len(rows) or no_entry or not (time_match and symbol_match and side_match):
            continue
        r_match = re.search(r"([+-]\d+(?:\.\d+)?)\s*R\b", outcome_line)
        if not r_match:
            continue
        usd_match = re.search(r"([+-]\d[\d.,]*)\s*\$", outcome_line)
        usd_value = float(usd_match.group(1).replace(",", "")) if usd_match else None
        date, utc_time = time_match.groups()
        appendix_rows.append({
            "record_id": record_match.group(1),
            "symbol": symbol_match.group(1),
            "trade_direction": "LONG" if side_match.group(1) == "AL" else "SHORT",
            "timestamp_utc": f"{date}T{utc_time}:00Z",
            "post_trade_audit": {
                "actual_outcome": "WIN" if float(r_match.group(1)) > 0 else "LOSS",
                "realized_r": float(r_match.group(1)),
                "realized_pnl_usd": usd_value,
            },
        })
    closed.extend(appendix_rows)
    appendix_not_entered = max(0, len(markdown_blocks) - len(rows) - len(appendix_rows))
    closed.sort(key=lambda row: (str(row.get("timestamp_utc") or ""), str(row.get("record_id") or "")))
    r_values = [float(row["post_trade_audit"].get("realized_r") or 0) for row in closed]
    positive_values = sorted((value for value in r_values if value > 0), reverse=True)
    gross_profit_r = sum(positive_values)
    gross_loss_r = -sum(value for value in r_values if value < 0)
    month_stats: dict[str, dict[str, Any]] = {}
    asset_stats: dict[str, dict[str, Any]] = {}
    asset_values: dict[str, list[float]] = {}
    for row, r_value in zip(closed, r_values):
        month = str(row.get("timestamp_utc") or "")[:7]
        item = month_stats.setdefault(month, {"trades": 0, "positive": 0, "negative": 0, "net_r": 0.0})
        item["trades"] += 1
        item["positive"] += int(r_value > 0)
        item["negative"] += int(r_value < 0)
        item["net_r"] += r_value
        group = asset_class(str(row.get("symbol") or ""))
        asset_values.setdefault(group, []).append(r_value)
        asset = asset_stats.setdefault(group, {"trades": 0, "positive": 0, "negative": 0, "gross_profit_r": 0.0, "gross_loss_r": 0.0, "net_r": 0.0, "by_signal_month": {}})
        asset["trades"] += 1
        asset["positive"] += int(r_value > 0)
        asset["negative"] += int(r_value < 0)
        asset["gross_profit_r"] += max(0.0, r_value)
        asset["gross_loss_r"] += max(0.0, -r_value)
        asset["net_r"] += r_value
        by_month = asset["by_signal_month"].setdefault(month, {"trades": 0, "net_r": 0.0})
        by_month["trades"] += 1
        by_month["net_r"] += r_value
    for item in month_stats.values():
        item["net_r"] = round(item["net_r"], 4)
    for item in asset_stats.values():
        item["net_r"] = round(item["net_r"], 4)
        item["gross_profit_r"] = round(item["gross_profit_r"], 4)
        item["gross_loss_r"] = round(item["gross_loss_r"], 4)
        item["profit_factor"] = round(item["gross_profit_r"] / item["gross_loss_r"], 4) if item["gross_loss_r"] else None
        item["win_rate"] = round(item["positive"] / item["trades"], 4) if item["trades"] else None
        for month_item in item["by_signal_month"].values():
            month_item["net_r"] = round(month_item["net_r"], 4)
    for name, item in asset_stats.items():
        positives = sorted((value for value in asset_values[name] if value > 0), reverse=True)
        item["net_r_without_top_three_winners"] = round(item["net_r"] - sum(positives[:3]), 4)
    pending_ids = {
        str(row.get("record_id")) for row in rows
        if row.get("post_trade_audit", {}).get("actual_outcome") == "PENDING_EXECUTION"
    }
    resolved_pending_ids = pending_ids & markdown_no_entry_ids
    no_entry_ids = {
        str(row.get("record_id")) for row in rows
        if row.get("post_trade_audit", {}).get("actual_outcome") == "INVALID_NO_ENTRY"
    } | markdown_no_entry_ids
    totals = {
        "total_records": len(rows) + max(0, len(markdown_blocks) - len(rows)),
        "structured_json_records": len(rows),
        "markdown_records_after_structured_snapshot": len(markdown_blocks) - len(rows),
        "closed_outcome_records": len(closed),
        "positive_r_records": sum(float(row["post_trade_audit"].get("realized_r") or 0) > 0 for row in closed),
        "negative_r_records": sum(float(row["post_trade_audit"].get("realized_r") or 0) < 0 for row in closed),
        "project_journal_r": round(sum(float(row["post_trade_audit"].get("realized_r") or 0) for row in closed), 4),
        "project_journal_usd": round(sum(float(row["post_trade_audit"].get("realized_pnl_usd") or 0) for row in closed), 2),
        "gross_profit_r": round(gross_profit_r, 4),
        "gross_loss_r": round(gross_loss_r, 4),
        "profit_factor": round(gross_profit_r / gross_loss_r, 4) if gross_loss_r else None,
        "win_rate": round(sum(value > 0 for value in r_values) / len(r_values), 4) if r_values else None,
        "mean_r_per_entered_close": round(statistics.mean(r_values), 4) if r_values else None,
        "median_r_per_entered_close": round(statistics.median(r_values), 4) if r_values else None,
        "net_r_without_top_three_winners": round(sum(r_values) - sum(positive_values[:3]), 4),
        "top_three_share_of_gross_profit": round(sum(positive_values[:3]) / gross_profit_r, 4) if gross_profit_r else None,
        "by_signal_month": month_stats,
        "by_asset_class": asset_stats,
        "no_entry_signal_records": len(no_entry_ids),
        "previously_pending_resolved_as_no_entry_by_markdown": len(resolved_pending_ids),
        "unresolved_signal_records": max(0, len(rows) + len(markdown_blocks) - len(rows) - len(closed) - len(no_entry_ids)),
        "markdown_entries_without_execution": appendix_not_entered,
        "first_closed_signal_utc": min((row.get("timestamp_utc") for row in closed), default=None),
        "last_closed_signal_utc": max((row.get("timestamp_utc") for row in closed), default=None),
        "closed_rows_with_explicit_broker_ticket": sum(
            bool(row.get("broker_deal_tickets") or row.get("broker_ticket") or row.get("ticket_id") or row.get("mt5_ticket") or row.get("position_id"))
            for row in closed
        ),
    }
    return closed, totals


def main() -> int:
    import MetaTrader5 as mt5

    if not JOURNAL_PATH.is_file() or not CONFIG_PATH.is_file():
        raise SystemExit("Required journal/config file missing; no result written.")
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        expected_config_server = str(config.get("mt5_execution", {}).get("server") or "")
        expected_login = config.get("target_account")
    except Exception:
        expected_config_server, expected_login = "", None

    if not mt5.initialize(path=str(TERMINAL_PATH), timeout=10_000):
        raise SystemExit(f"MT5 initialization failed: {mt5.last_error()}")
    try:
        account = mt5.account_info()
        terminal = mt5.terminal_info()
        demo_mode = int(getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0))
        if account is None or terminal is None:
            raise SystemExit("MT5 account/terminal info unavailable; no result written.")
        server = str(getattr(account, "server", "") or "")
        is_demo = int(getattr(account, "trade_mode", -1)) == demo_mode
        if server != EXPECTED_SERVER or not is_demo:
            raise SystemExit("Expected The5ers demo account not active; no history read or result written.")

        deals = list(mt5.history_deals_get(START_UTC, END_UTC) or ())
        closed, journal_summary = read_journal()
        position_groups: dict[int, list[Any]] = defaultdict(list)
        entry_rows: list[dict[str, Any]] = []
        for deal in deals:
            kind = int(getattr(deal, "type", -1))
            if kind not in (int(mt5.DEAL_TYPE_BUY), int(mt5.DEAL_TYPE_SELL)):
                continue
            position_id = int(getattr(deal, "position_id", 0) or 0)
            if not position_id:
                continue
            position_groups[position_id].append(deal)
            entry_code = int(getattr(deal, "entry", -1))
            if entry_code in (int(mt5.DEAL_ENTRY_IN), int(mt5.DEAL_ENTRY_INOUT)):
                entry_rows.append({
                    "symbol": str(getattr(deal, "symbol", "")).upper(),
                    "side": "LONG" if kind == int(mt5.DEAL_TYPE_BUY) else "SHORT",
                    "time": int(getattr(deal, "time", 0) or 0),
                    "ticket": int(getattr(deal, "ticket", 0) or 0),
                    "position_id": position_id,
                    "magic": int(getattr(deal, "magic", 0) or 0),
                    "comment": str(getattr(deal, "comment", "") or "")[:80],
                    "volume": float(getattr(deal, "volume", 0) or 0),
                    "price": float(getattr(deal, "price", 0) or 0),
                })

        cash_groups: dict[tuple[int, str], dict[str, Any]] = defaultdict(
            lambda: {"positions": 0, "closed_positions": 0, "gross_usd": 0.0, "commission_usd": 0.0, "swap_usd": 0.0, "fee_usd": 0.0, "net_usd": 0.0}
        )
        cash_by_symbol: dict[tuple[int, str, str], dict[str, Any]] = defaultdict(
            lambda: {"positions": 0, "closed_positions": 0, "gross_usd": 0.0, "commission_usd": 0.0, "swap_usd": 0.0, "fee_usd": 0.0, "net_usd": 0.0}
        )
        total_cash = {"gross_usd": 0.0, "commission_usd": 0.0, "swap_usd": 0.0, "fee_usd": 0.0, "net_usd": 0.0}
        closed_position_count = 0
        for rows in position_groups.values():
            entries = [d for d in rows if int(getattr(d, "entry", -1)) in (int(mt5.DEAL_ENTRY_IN), int(mt5.DEAL_ENTRY_INOUT))]
            first = min(entries or rows, key=lambda d: (int(getattr(d, "time", 0)), int(getattr(d, "ticket", 0))))
            key = (int(getattr(first, "magic", 0) or 0), str(getattr(first, "comment", "") or "")[:80])
            group = cash_groups[key]
            symbol_key = (*key, str(getattr(first, "symbol", "")).upper())
            symbol_group = cash_by_symbol[symbol_key]
            group["positions"] += 1
            symbol_group["positions"] += 1
            position_is_closed = any(
                int(getattr(d, "entry", -1))
                in (int(mt5.DEAL_ENTRY_OUT), int(mt5.DEAL_ENTRY_OUT_BY), int(mt5.DEAL_ENTRY_INOUT))
                for d in rows
            )
            if position_is_closed:
                group["closed_positions"] += 1
                symbol_group["closed_positions"] += 1
                closed_position_count += 1
            for d in rows:
                cash = {
                    "gross_usd": float(getattr(d, "profit", 0) or 0),
                    "commission_usd": float(getattr(d, "commission", 0) or 0),
                    "swap_usd": float(getattr(d, "swap", 0) or 0),
                    "fee_usd": float(getattr(d, "fee", 0) or 0),
                }
                cash["net_usd"] = sum(cash.values())
                for name, value in cash.items():
                    group[name] += value
                    symbol_group[name] += value
                    total_cash[name] += value

        # Broad candidate scan only: exact symbol/side and +/-90 minutes after
        # applying the plausible MT5 server epochs observed for this account.
        candidate_matches = []
        position_net_cash: dict[int, float] = {}
        for position_id, rows in position_groups.items():
            position_net_cash[position_id] = sum(
                float(getattr(d, "profit", 0) or 0)
                + float(getattr(d, "commission", 0) or 0)
                + float(getattr(d, "swap", 0) or 0)
                + float(getattr(d, "fee", 0) or 0)
                for d in rows
            )
        position_details: dict[int, dict[str, Any]] = {}
        for position_id, rows in position_groups.items():
            ordered = sorted(rows, key=lambda d: (int(getattr(d, "time", 0) or 0), int(getattr(d, "ticket", 0) or 0)))
            first = ordered[0]
            last = ordered[-1]
            position_details[position_id] = {
                "entry_time_epoch": int(getattr(first, "time", 0) or 0),
                "exit_time_epoch": int(getattr(last, "time", 0) or 0),
                "entry_price": float(getattr(first, "price", 0) or 0),
                "last_deal_price": float(getattr(last, "price", 0) or 0),
                "entry_volume": float(getattr(first, "volume", 0) or 0),
                "deal_count": len(ordered),
                "deals": [
                    {
                        "ticket": int(getattr(d, "ticket", 0) or 0),
                        "entry_code": int(getattr(d, "entry", -1)),
                        "type_code": int(getattr(d, "type", -1)),
                        "time_utc": datetime.fromtimestamp(int(getattr(d, "time", 0) or 0), timezone.utc).isoformat(),
                        "volume": float(getattr(d, "volume", 0) or 0),
                        "price": float(getattr(d, "price", 0) or 0),
                        "profit_usd": float(getattr(d, "profit", 0) or 0),
                        "commission_usd": float(getattr(d, "commission", 0) or 0),
                        "swap_usd": float(getattr(d, "swap", 0) or 0),
                        "fee_usd": float(getattr(d, "fee", 0) or 0),
                        "comment": str(getattr(d, "comment", "") or "")[:80],
                    }
                    for d in ordered
                ],
            }
        for trade in closed:
            symbol = str(trade.get("symbol", "")).upper()
            side = str(trade.get("trade_direction", "")).upper()
            try:
                signal_epoch = datetime.fromisoformat(str(trade["timestamp_utc"]).replace("Z", "+00:00")).timestamp()
            except Exception:
                continue
            for entry in entry_rows:
                if entry["symbol"] != symbol or entry["side"] != side:
                    continue
                for offset_seconds in (0, 7_200, 10_800):
                    delta = abs((entry["time"] - offset_seconds) - signal_epoch)
                    if delta <= 90 * 60:
                        candidate_matches.append({
                            "record_id": trade.get("record_id"),
                            "journal_symbol": symbol,
                            "journal_side": side,
                            "journal_time_utc": trade.get("timestamp_utc"),
                            "delta_minutes": round(delta / 60, 1),
                            "tested_offset_seconds": offset_seconds,
                            "broker_entry_ticket": entry["ticket"],
                            "broker_position_id": entry["position_id"],
                            "broker_magic": entry["magic"],
                            "broker_comment": entry["comment"],
                            "broker_entry_volume": entry["volume"],
                            "broker_entry_price": entry["price"],
                            "broker_position_details": position_details.get(entry["position_id"], {}),
                            "broker_net_cash_usd_for_position": round(position_net_cash.get(entry["position_id"], 0.0), 2),
                        })

        result = {
            "classification": "READ_ONLY_THE5ERS_DEMO_DEAL_ATTRIBUTION",
            "as_of_utc": datetime.now(timezone.utc).isoformat(),
            "broker_server": server,
            "trade_mode": "DEMO",
            "account_login_matches_project_config": bool(expected_login is not None and int(expected_login) == int(getattr(account, "login", -1))),
            "broker_server_matches_project_config": bool(expected_config_server and expected_config_server == server),
            "date_window_utc": {"from": START_UTC.isoformat(), "through_exclusive": END_UTC.isoformat()},
            "broker_deal_count": len(deals),
            "broker_position_groups": len(position_groups),
            "broker_closed_position_groups": closed_position_count,
            "broker_all_trade_cash_usd": {k: round(v, 2) for k, v in total_cash.items()},
            "megalord_magic_202699_net_usd": round(sum(values["net_usd"] for (magic, _), values in cash_groups.items() if magic == 202699), 2),
            "broker_by_magic_comment": [
                {"magic": magic, "comment_prefix": comment, "positions": values["positions"], "closed_positions": values["closed_positions"], **{k: round(values[k], 2) for k in ("gross_usd", "commission_usd", "swap_usd", "fee_usd", "net_usd")}}
                for (magic, comment), values in sorted(cash_groups.items(), key=lambda item: item[1]["net_usd"])
            ],
            "broker_by_magic_comment_symbol": [
                {"magic": magic, "comment_prefix": comment, "symbol": symbol, "positions": values["positions"], "closed_positions": values["closed_positions"], **{k: round(values[k], 2) for k in ("gross_usd", "commission_usd", "swap_usd", "fee_usd", "net_usd")}}
                for (magic, comment, symbol), values in sorted(cash_by_symbol.items(), key=lambda item: item[1]["net_usd"])
            ],
            "begonya_classic_journal": journal_summary,
            "classic_symbol_side_time_scan": {
                "method": "exact_symbol_and_direction; +/-90 minutes; MT5 epochs tested with 0, +2h, +3h offsets",
                "candidate_count": len(candidate_matches),
                "matches": candidate_matches,
                "interpretation": "A candidate is only a screening hit, not attribution. There are no explicit broker tickets in these journal rows.",
            },
            "source_sha256": {"classic_benchmark_records": sha256_file(JOURNAL_PATH), "classic_markdown_journal": sha256_file(JOURNAL_MARKDOWN_PATH), "megalord_config": sha256_file(CONFIG_PATH)},
            "orders_sent": 0,
        }
    finally:
        mt5.shutdown()

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "broker_by_magic_comment"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

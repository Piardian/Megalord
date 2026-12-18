"""Read-only Stigma tracker attribution by timeframe and asset class.

This is an accounting summary of the native paper tracker, not broker PnL,
not a backtest, and not a parameter-selection tool.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re


DEFAULT_TRACKER = Path(r"C:\Users\piard\Desktop\StigmaProject\reports\performance_tracker.json")
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "megalord_config.json"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "backtests" / "stigma-performance-attribution.json"

FX_CURRENCIES = {
    "AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "NZD", "USD", "NOK", "SEK", "SGD", "HKD", "MXN", "ZAR", "TRY", "PLN", "CZK", "HUF",
}
INDEX_SYMBOLS = {"US30", "UK100", "NAS100", "SP500", "DAX40", "GER40", "JP225", "AUS200", "FRA40", "EU50"}


def asset_class(symbol: str) -> str:
    symbol = str(symbol).upper().replace("/", "").replace("_", "").replace("-", "")
    if symbol.endswith("USDT") or symbol.endswith("USDC"):
        return "CRYPTO"
    if symbol in INDEX_SYMBOLS:
        return "INDEX"
    if symbol.startswith(("XAU", "XAG", "XPT", "XPD")):
        return "METAL"
    if re.fullmatch(r"[A-Z]{6}", symbol) and symbol[:3] in FX_CURRENCIES and symbol[3:] in FX_CURRENCIES:
        return "FOREX"
    return "OTHER"


def number(row: dict, key: str) -> float:
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Missing or non-numeric {key} in tracker row")
    return float(value)


def summarize(rows: list[dict]) -> dict:
    ordered = sorted(rows, key=lambda row: str(row.get("time", "")))
    gross = sum(number(row, "gross_r") for row in ordered)
    net = sum(number(row, "net_r") for row in ordered)
    modeled_cost = gross - net
    n = len(ordered)
    half = n // 2

    def period(part: list[dict]) -> dict | None:
        if not part:
            return None
        return {
            "trades": len(part),
            "gross_r": round(sum(number(row, "gross_r") for row in part), 6),
            "net_r": round(sum(number(row, "net_r") for row in part), 6),
            "from": str(part[0].get("time")),
            "to": str(part[-1].get("time")),
        }

    return {
        "trades": n,
        "wins_net_r_positive": sum(number(row, "net_r") > 0 for row in ordered),
        "losses_net_r_negative": sum(number(row, "net_r") < 0 for row in ordered),
        "gross_r": round(gross, 6),
        "modeled_cost_r": round(modeled_cost, 6),
        "net_r": round(net, 6),
        "net_r_at_1_5x_same_modeled_cost": round(gross - 1.5 * modeled_cost, 6),
        "net_r_at_2x_same_modeled_cost": round(gross - 2.0 * modeled_cost, 6),
        "first_time": str(ordered[0].get("time")) if ordered else None,
        "last_time": str(ordered[-1].get("time")) if ordered else None,
        "chronological_halves": {
            "first": period(ordered[:half]),
            "second": period(ordered[half:]),
        },
    }


def build_report(tracker_path: Path, config_path: Path) -> dict:
    tracker_bytes = tracker_path.read_bytes()
    tracker = json.loads(tracker_bytes.decode("utf-8"))
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes.decode("utf-8"))
    rows = tracker.get("history")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Stigma tracker history is missing or empty")

    categories = config.get("allocator", {}).get("engine_allowed_categories", {}).get("Stigma", [])
    by_tf_asset: dict[tuple[str, str], list[dict]] = defaultdict(list)
    by_tf: dict[str, list[dict]] = defaultdict(list)
    by_asset: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Malformed Stigma history row")
        tf = str(row.get("tf", "UNKNOWN")).upper()
        asset = asset_class(str(row.get("symbol", "")))
        by_tf_asset[(tf, asset)].append(row)
        by_tf[tf].append(row)
        by_asset[asset].append(row)

    tf_asset = {
        f"{tf}:{asset}": summarize(group)
        for (tf, asset), group in sorted(by_tf_asset.items())
    }
    allowed = {str(value).upper() for value in categories}
    mega_compatible = [row for row in rows if asset_class(str(row.get("symbol", ""))) in allowed]
    latest = max((str(row.get("time", "")) for row in rows), default="")
    latest_dt = datetime.fromisoformat(latest.replace("Z", "+00:00")) if latest else None

    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "STIGMA_NATIVE_PAPER_TRACKER_ATTRIBUTION_NOT_BROKER_PNL",
        "source": {
            "tracker_path": str(tracker_path.resolve()),
            "tracker_sha256": hashlib.sha256(tracker_bytes).hexdigest(),
            "tracker_file_mtime_utc": datetime.fromtimestamp(tracker_path.stat().st_mtime, timezone.utc).isoformat(),
            "config_path": str(config_path.resolve()),
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
        },
        "coverage": {
            "tracker_closed_rows": len(rows),
            "latest_trade_time": latest,
            "tracker_summary_net_r": tracker.get("cumulative_net_r"),
            "sum_rounded_rows_net_r": round(sum(number(row, "net_r") for row in rows), 6),
            "megalord_stigma_allowed_categories": sorted(allowed),
            "megalord_compatible_scope": ";".join(sorted(allowed)),
            "megalord_compatible_trade_count": len(mega_compatible),
            "megalord_compatible": summarize(mega_compatible),
            "stale_relative_to_tracker_latest": bool(
                latest_dt and (datetime.now(timezone.utc) - latest_dt).total_seconds() > 7 * 86400
            ),
        },
        "all_timeframes": {tf: summarize(group) for tf, group in sorted(by_tf.items())},
        "all_assets": {asset: summarize(group) for asset, group in sorted(by_asset.items())},
        "timeframe_asset": tf_asset,
        "data_limitations": [
            "R values use Stigma's native fixed spread/commission/slippage price model.",
            "OHLC fills are not broker acknowledgements or actual executable bid/ask fills.",
            "Carry, swaps, exchange funding, and cash-conversion effects are not independently reconciled.",
            "Asset/timeframe groups are descriptive and were not selected on an untouched holdout.",
        ],
        "orders_sent": 0,
        "strategy_parameters_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracker", type=Path, default=DEFAULT_TRACKER)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    report = build_report(args.tracker, args.config)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output.resolve()),
        "tracker_closed_rows": report["coverage"]["tracker_closed_rows"],
        "tracker_summary_net_r": report["coverage"]["tracker_summary_net_r"],
        "megalord_compatible": report["coverage"]["megalord_compatible"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

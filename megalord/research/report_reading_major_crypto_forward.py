from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


BASE = Path(r"C:\Users\piard\Desktop\MegalordProject")
PROTOCOL = BASE / "backtests" / "2026-12-04-reading-major-crypto-forward-protocol-v1.json"
OUTPUT = BASE / "backtests" / "2026-12-04-reading-major-crypto-forward-current.json"
RUNTIME = Path(r"C:\Users\piard\Documents\Codex\2026-11-07\https-youtu-be-j-6bhln-d70\outputs\READİNG\reading\runtime")
LEDGER = RUNTIME / "reading_shadow.sqlite3"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def profit_factor(values):
    gains = sum(x for x in values if x > 0)
    losses = -sum(x for x in values if x < 0)
    return gains / losses if losses else None


def drawdown(trades, value_key):
    equity = peak = max_dd = 0.0
    for trade in sorted(trades, key=lambda x: x.get("closed_ms") or 0):
        value = trade.get(value_key)
        if value is None:
            continue
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return max_dd


def cost_r(trade, total_bps_per_side):
    entry = trade.get("entry")
    risk = trade.get("risk")
    if not isinstance(entry, (int, float)) or not isinstance(risk, (int, float)) or risk <= 0:
        return None
    management = trade.get("management") or {}
    if trade.get("tp1_done") and trade.get("tp1_quote") is not None:
        partial_fraction = float(management.get("partial_fraction", 0.5))
        remaining_fraction = float(trade.get("remaining_fraction", 1.0 - partial_fraction))
        exit_notional = partial_fraction * float(trade["tp1_quote"]) + remaining_fraction * float(trade["exit_quote"])
    elif trade.get("exit_quote") is not None:
        exit_notional = float(trade["exit_quote"])
    else:
        return None
    # Cost is expressed in R using the initial per-unit price risk.
    return (total_bps_per_side / 10000.0) * (float(entry) + exit_notional) / float(risk)


def main():
    protocol = read_json(PROTOCOL)
    baseline = read_json(Path(protocol["baseline_snapshot_path"]))
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    symbols = set(protocol["market_identity"]["symbols"])
    baseline_ids = set(baseline["baseline_trade_ids"])
    conn = sqlite3.connect(f"file:{LEDGER.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id,symbol,state,data FROM trades").fetchall()
    conn.close()
    all_rows = []
    for row in rows:
        if row["id"] in baseline_ids or row["symbol"] not in symbols:
            continue
        trade = json.loads(row["data"])
        if int(trade.get("opened_ms", 0)) < int(protocol["cutoff_utc_ms"]):
            continue
        all_rows.append(trade)

    closed = [t for t in all_rows if t.get("state") == "CLOSED" and isinstance(t.get("gross_r"), (int, float))]
    base_bps = protocol["cost_scenarios"]["base"]["commission_bps_per_side"] + protocol["cost_scenarios"]["base"]["extra_slippage_bps_per_side"]
    stress_bps = protocol["cost_scenarios"]["stress"]["commission_bps_per_side"] + protocol["cost_scenarios"]["stress"]["extra_slippage_bps_per_side"]
    for trade in closed:
        trade["base_cost_r"] = cost_r(trade, base_bps)
        trade["stress_cost_r"] = cost_r(trade, stress_bps)
        trade["base_net_proxy_r"] = trade["gross_r"] - trade["base_cost_r"] if trade["base_cost_r"] is not None else None
        trade["stress_net_proxy_r"] = trade["gross_r"] - trade["stress_cost_r"] if trade["stress_cost_r"] is not None else None

    integrity = {}
    for path_text, expected in protocol["frozen_source_sha256"].items():
        p = Path(path_text)
        integrity[path_text] = {"matches": p.exists() and sha256(p) == expected, "exists": p.exists()}
    baseline_path = Path(protocol["baseline_snapshot_path"])
    baseline_matches = baseline_path.exists() and sha256(baseline_path) == protocol["baseline_snapshot_sha256"]
    source_ok = all(v["matches"] for v in integrity.values()) and baseline_matches
    gross = [float(t["gross_r"]) for t in closed]
    base_net = [float(t["base_net_proxy_r"]) for t in closed if t["base_net_proxy_r"] is not None]
    stress_net = [float(t["stress_net_proxy_r"]) for t in closed if t["stress_net_proxy_r"] is not None]
    elapsed_days = max(0.0, (now_ms - int(protocol["cutoff_utc_ms"])) / 86_400_000)

    report = {
        "classification": "PROSPECTIVE_READING_MAJOR_CRYPTO_SHADOW_REPORT",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_path": str(PROTOCOL),
        "protocol_version": protocol["protocol_version"],
        "status": "COLLECTING" if source_ok else "STOP_SOURCE_HASH_CHANGED",
        "source_integrity": integrity,
        "baseline_integrity": {"matches": baseline_matches, "path": str(baseline_path)},
        "elapsed_calendar_days": round(elapsed_days, 6),
        "universe": protocol["market_identity"],
        "runtime": {
            "state": read_json(RUNTIME / "status.json").get("state"),
            "mode": read_json(RUNTIME / "status.json").get("mode"),
            "order_routing": read_json(RUNTIME / "status.json").get("order_routing"),
            "collector": {
                key: read_json(RUNTIME / "crypto_collector_status.json").get(key)
                for key in ["connection", "analysis_symbols", "ipc_queue_batches", "source_pending_events", "source_events_polled", "analysis_events_forwarded", "non_analysis_events_filtered", "raw_storage", "updated_utc_ms"]
            },
        },
        "counts": {
            "baseline_trades_excluded": len(baseline_ids),
            "new_trades": len(all_rows),
            "new_closed_with_gross_result": len(closed),
            "new_open": sum(t.get("state") == "OPEN" for t in all_rows),
            "new_unresolved": sum(t.get("state") == "UNRESOLVED" for t in all_rows),
        },
        "metrics": {
            "gross_r": sum(gross),
            "gross_pf": profit_factor(gross),
            "base_net_proxy_r": sum(base_net),
            "base_net_proxy_pf": profit_factor(base_net),
            "base_max_drawdown_r": drawdown(closed, "base_net_proxy_r"),
            "stress_net_proxy_r": sum(stress_net),
            "stress_net_proxy_pf": profit_factor(stress_net),
            "stress_max_drawdown_r": drawdown(closed, "stress_net_proxy_r"),
            "broker_cash_net": None,
            "broker_cash_status": "UNAVAILABLE; public spot quote shadow, no broker fills or account cash ledger",
        },
        "by_symbol": {},
        "decision_gate": protocol["decision_gate"],
        "interpretation": "Quote-based research proxy only. A favorable result does not prove realized broker net or authorize live orders.",
    }
    for symbol in sorted(symbols):
        sample = [t for t in closed if t.get("symbol") == symbol]
        report["by_symbol"][symbol] = {
            "closed": len(sample),
            "gross_r": sum(float(t["gross_r"]) for t in sample),
            "base_net_proxy_r": sum(float(t["base_net_proxy_r"]) for t in sample if t["base_net_proxy_r"] is not None),
            "stress_net_proxy_r": sum(float(t["stress_net_proxy_r"]) for t in sample if t["stress_net_proxy_r"] is not None),
        }
    if source_ok and len(closed) >= protocol["decision_gate"]["minimum_completed_new_trades"] and elapsed_days >= protocol["decision_gate"]["minimum_calendar_days"]:
        report["status"] = "CANDIDATE_REVIEW" if base_net and stress_net and sum(base_net) > 0 and sum(stress_net) > 0 else "NOT_PROMOTED"
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(OUTPUT), "status": report["status"], "counts": report["counts"], "metrics": report["metrics"], "all_source_hashes_match": source_ok}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()

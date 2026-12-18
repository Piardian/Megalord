"""Cost-adjusted Megalord historical outcome simulation.

This is a modeled-cost simulation, not a broker statement reconciliation.
Native source outcomes are replayed through the current Megalord allocator and
explicit conservative per-trade costs are deducted in R.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from megalord.adapters.stream_loader import ProjectStreamLoader
from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.simulator.master_engine import MegalordSimulator


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backtests" / "2026-12-02-cost-adjusted"
ASSET_COSTS = {
    "FOREX": {"spread_slippage_r": 0.08, "commission_r": 0.04, "carry_per_day_r": 0.01},
    "COMMODITY": {"spread_slippage_r": 0.12, "commission_r": 0.05, "carry_per_day_r": 0.015},
    "INDEX": {"spread_slippage_r": 0.12, "commission_r": 0.05, "carry_per_day_r": 0.015},
    "CRYPTO": {"spread_slippage_r": 0.18, "commission_r": 0.08, "carry_per_day_r": 0.02},
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    signals = ProjectStreamLoader().load_all_signals()
    cutoff = max(s.entry_time for s in signals)
    closed = [s for s in signals if s.exit_time is not None and s.exit_time <= cutoff]
    windows = [("1_month", 30), ("3_months", 90), ("1_year", 365)]
    config = ROOT / "config" / "megalord_config.json"
    try:
        git_head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        git_head = "unknown"
    report = {
        "classification": "MODELED_COST_NET_SIMULATION",
        "as_of_utc": cutoff.isoformat(),
        "source_records": len(signals),
        "closed_source_records": len(closed),
        "unresolved_source_records_excluded": len(signals) - len(closed),
        "cost_model": ASSET_COSTS,
        "cost_basis": "Per-trade R deductions: spread+slippage proxy plus commission proxy plus carry proxy by elapsed holding day. Conservative assumptions; not broker-confirmed.",
        "code": {"git_head": git_head, "config_sha256": hashlib.sha256(config.read_bytes()).hexdigest()},
        "windows": {},
    }
    for name, days in windows:
        start = cutoff - pd.Timedelta(days=days)
        warm = start - pd.Timedelta(days=7)
        source = [s for s in closed if warm <= s.entry_time <= cutoff]
        replay = MegalordSimulator().run_orchestration(source)
        def inside(ts):
            return start <= pd.Timestamp(ts).tz_convert("UTC") <= cutoff
        trades = [t for t in replay["executed_trades"] if inside(t["entry_time"]) and t["exit_time"] is not None and pd.Timestamp(t["exit_time"]).tz_convert("UTC") <= cutoff]
        trades.sort(key=lambda t: (t["exit_time"], t["signal_id"]))
        rows = []
        for t in trades:
            category = MegalordRiskFirewall.resolve_asset_category(t["symbol"])
            c = ASSET_COSTS[category]
            hold_days = max(0.0, (pd.Timestamp(t["exit_time"]) - pd.Timestamp(t["entry_time"])).total_seconds() / 86400.0)
            carry = c["carry_per_day_r"] * hold_days
            cost_r = c["spread_slippage_r"] + c["commission_r"] + carry
            rows.append({"signal_id": t["signal_id"], "engine": t["engine_name"], "symbol": t["symbol"], "category": category, "gross_effective_r": float(t["effective_r"]), "holding_days": round(hold_days, 4), "modeled_cost_r": round(cost_r, 5), "net_modeled_r": round(float(t["effective_r"]) - cost_r, 5)})
        vals = [r["net_modeled_r"] for r in rows]
        wins = [v for v in vals if v > 0]
        losses = [v for v in vals if v < 0]
        eq = peak = max_dd = 0.0
        for v in vals:
            eq += v
            peak = max(peak, eq)
            max_dd = max(max_dd, peak - eq)
        report["windows"][name] = {
            "start_utc": start.isoformat(), "end_utc": cutoff.isoformat(), "days": days,
            "trades": len(rows), "gross_net_r_before_modeled_cost": round(sum(r["gross_effective_r"] for r in rows), 4),
            "modeled_cost_r": round(sum(r["modeled_cost_r"] for r in rows), 4), "net_r_after_modeled_cost": round(sum(vals), 4),
            "win_rate_pct": round(100 * len(wins) / len(vals), 2) if vals else None,
            "profit_factor": round(sum(wins) / abs(sum(losses)), 4) if losses else (None if not wins else "infinite"),
            "expectancy_r": round(float(np.mean(vals)), 5) if vals else None,
            "max_drawdown_r": round(max_dd, 4), "by_engine": dict(Counter(r["engine"] for r in rows)),
            "by_category": dict(Counter(r["category"] for r in rows)), "trade_rows": rows,
        }
    (OUT / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# Megalord maliyet ayarlı simülasyon", "", f"As of UTC: {report['as_of_utc']}", "", "Bu rapor broker ekstresi değildir. Kapanmış kaynak sonuçları güncel Megalord tahsisiyle replay edilip açık maliyet varsayımları R cinsinden düşülmüştür.", "", "| Dönem | İşlem | Brüt R | Model maliyeti | Maliyet sonrası net R | Win rate | PF | Max DD R |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, _ in windows:
        w = report["windows"][name]
        lines.append(f"| {name.replace('_', ' ')} | {w['trades']} | {w['gross_net_r_before_modeled_cost']:+.2f} | -{w['modeled_cost_r']:.2f} | {w['net_r_after_modeled_cost']:+.2f} | {w['win_rate_pct']}% | {w['profit_factor']} | {w['max_drawdown_r']:.2f} |")
    lines += ["", "## Cost assumptions", ""]
    for category, values in ASSET_COSTS.items():
        lines.append(f"- {category}: spread+slippage {values['spread_slippage_r']:.2f}R, commission {values['commission_r']:.2f}R, carry {values['carry_per_day_r']:.3f}R/day")
    lines += ["", "Unknown broker-specific costs remain unknown. The result is a conservative modeled net simulation, not measured broker profitability or live readiness.", ""]
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({k: {x: v[x] for x in ('trades', 'gross_net_r_before_modeled_cost', 'modeled_cost_r', 'net_r_after_modeled_cost', 'win_rate_pct', 'profit_factor', 'max_drawdown_r')} for k, v in report['windows'].items()}, indent=2))


if __name__ == "__main__":
    main()

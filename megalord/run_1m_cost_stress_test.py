"""1-Month Cost Stress Test & Backtest Runner for Megalord.

Replays the most recent 30-day window of closed signals through MegalordSimulator
and evaluates portfolio, engine, and asset-category resilience across multiple
cost-stress multipliers (0.0x gross up to 3.0x extreme stress).
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from megalord.adapters.stream_loader import ProjectStreamLoader
from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.simulator.master_engine import MegalordSimulator

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backtests" / "2026-12-02-cost-stress-test-1m"

BASE_ASSET_COSTS: Dict[str, Dict[str, float]] = {
    "FOREX": {"spread_slippage_r": 0.08, "commission_r": 0.04, "carry_per_day_r": 0.010},
    "COMMODITY": {"spread_slippage_r": 0.12, "commission_r": 0.05, "carry_per_day_r": 0.015},
    "INDEX": {"spread_slippage_r": 0.12, "commission_r": 0.05, "carry_per_day_r": 0.015},
    "CRYPTO": {"spread_slippage_r": 0.18, "commission_r": 0.08, "carry_per_day_r": 0.020},
}

STRESS_SCENARIOS = [
    ("0.0x_gross", "0.0x (Brüt / Sıfır Maliyet)", 0.0),
    ("0.5x_optimistic", "0.5x (İyimser / Düşük Maliyet)", 0.5),
    ("1.0x_baseline", "1.0x (Baz / Standart Model)", 1.0),
    ("1.5x_stress", "1.5x (Stres / Yüksek Slippage)", 1.5),
    ("2.0x_severe", "2.0x (Aşırı Stres / Kötü Senaryo)", 2.0),
    ("3.0x_extreme", "3.0x (Ekstrem Stres / Likidite Krizi)", 3.0),
]

RISK_PER_R_PCT = 0.75  # The5ers 0.75% per 1R ($750 on $100k)


def _compute_metrics(rows: List[Dict[str, Any]], multiplier: float) -> Dict[str, Any]:
    net_vals = [r["gross_r"] - r["base_cost_r"] * multiplier for r in rows]
    costs = [r["base_cost_r"] * multiplier for r in rows]
    gross_vals = [r["gross_r"] for r in rows]

    wins = [v for v in net_vals if v > 0]
    losses = [v for v in net_vals if v < 0]

    eq = peak = max_dd = 0.0
    daily_pnl: Dict[str, float] = defaultdict(float)
    for r, nv in zip(rows, net_vals):
        eq += nv
        peak = max(peak, eq)
        max_dd = max(max_dd, peak - eq)
        day_key = str(pd.Timestamp(r["exit_time"]).tz_convert("UTC").date())
        daily_pnl[day_key] += nv

    worst_day_r = min(daily_pnl.values()) if daily_pnl else 0.0
    best_day_r = max(daily_pnl.values()) if daily_pnl else 0.0

    gross_sum = float(sum(gross_vals))
    cost_sum = float(sum(costs))
    net_sum = float(sum(net_vals))

    return {
        "multiplier": multiplier,
        "trades": len(rows),
        "gross_r": round(gross_sum, 4),
        "total_cost_r": round(cost_sum, 4),
        "net_r": round(net_sum, 4),
        "net_account_pct": round(net_sum * RISK_PER_R_PCT, 2),
        "max_drawdown_r": round(max_dd, 4),
        "max_drawdown_pct": round(max_dd * RISK_PER_R_PCT, 2),
        "worst_day_r": round(worst_day_r, 4),
        "best_day_r": round(best_day_r, 4),
        "win_rate_pct": round(100.0 * len(wins) / len(net_vals), 2) if net_vals else 0.0,
        "profit_factor": round(sum(wins) / abs(sum(losses)), 4) if losses else (None if not wins else 99.0),
        "expectancy_r": round(float(np.mean(net_vals)), 5) if net_vals else 0.0,
        "avg_cost_per_trade_r": round(cost_sum / len(rows), 5) if rows else 0.0,
    }


def _group_breakdown(rows: List[Dict[str, Any]], key: str) -> Dict[str, Any]:
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r)

    out: Dict[str, Any] = {}
    for g_name, g_rows in sorted(groups.items()):
        gross_r = sum(x["gross_r"] for x in g_rows)
        base_cost_r = sum(x["base_cost_r"] for x in g_rows)
        m0 = _compute_metrics(g_rows, 0.0)
        m1 = _compute_metrics(g_rows, 1.0)
        m2 = _compute_metrics(g_rows, 2.0)
        be_mult = round(gross_r / base_cost_r, 3) if base_cost_r > 0 else None
        out[g_name] = {
            "trades": len(g_rows),
            "gross_r": m0["gross_r"],
            "base_cost_1x_r": m1["total_cost_r"],
            "net_0x_r": m0["net_r"],
            "net_1x_r": m1["net_r"],
            "net_2x_r": m2["net_r"],
            "win_rate_1x_pct": m1["win_rate_pct"],
            "pf_0x": m0["profit_factor"],
            "pf_1x": m1["profit_factor"],
            "break_even_cost_multiplier": be_mult,
        }
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    signals = ProjectStreamLoader().load_all_signals()
    cutoff = max(s.entry_time for s in signals)
    closed = [s for s in signals if s.exit_time is not None and s.exit_time <= cutoff]

    start = cutoff - pd.Timedelta(days=30)
    warm = start - pd.Timedelta(days=7)
    source = [s for s in closed if warm <= s.entry_time <= cutoff]

    replay = MegalordSimulator().run_orchestration(source)

    def inside(ts: Any) -> bool:
        return start <= pd.Timestamp(ts).tz_convert("UTC") <= cutoff

    executed = [
        t for t in replay["executed_trades"]
        if inside(t["entry_time"]) and t["exit_time"] is not None and pd.Timestamp(t["exit_time"]).tz_convert("UTC") <= cutoff
    ]
    executed.sort(key=lambda t: (t["exit_time"], t["signal_id"]))

    rejected = [r for r in replay.get("rejected_trades", []) if inside(r.get("entry_time", cutoff))]
    rej_counts = dict(Counter(r.get("action", "UNKNOWN") for r in rejected))

    rows: List[Dict[str, Any]] = []
    for t in executed:
        cat = MegalordRiskFirewall.resolve_asset_category(t["symbol"])
        c = BASE_ASSET_COSTS[cat]
        hold_days = max(0.0, (pd.Timestamp(t["exit_time"]) - pd.Timestamp(t["entry_time"])).total_seconds() / 86400.0)
        carry_r = c["carry_per_day_r"] * hold_days
        base_cost_r = c["spread_slippage_r"] + c["commission_r"] + carry_r
        rows.append({
            "signal_id": t["signal_id"],
            "engine": t["engine_name"],
            "symbol": t["symbol"],
            "category": cat,
            "direction": t["direction"],
            "entry_time": str(t["entry_time"]),
            "exit_time": str(t["exit_time"]),
            "hold_days": round(hold_days, 4),
            "gross_r": float(t["effective_r"]),
            "base_cost_r": round(base_cost_r, 5),
        })

    total_gross = sum(r["gross_r"] for r in rows)
    total_base_cost = sum(r["base_cost_r"] for r in rows)
    break_even_mult = round(total_gross / total_base_cost, 4) if total_base_cost > 0 else None

    scenarios_out = {}
    for key, label, mult in STRESS_SCENARIOS:
        m = _compute_metrics(rows, mult)
        m["label"] = label
        scenarios_out[key] = m

    by_engine = _group_breakdown(rows, "engine")
    by_category = _group_breakdown(rows, "category")

    report = {
        "classification": "1M_COST_STRESS_TEST_MODELED",
        "window": {
            "start_utc": start.isoformat(),
            "end_utc": cutoff.isoformat(),
            "days": 30,
        },
        "risk_per_r_pct": RISK_PER_R_PCT,
        "signals_in_warmup_and_window": len(source),
        "executed_trades_1m": len(rows),
        "rejected_signals_1m": len(rejected),
        "rejection_breakdown": rej_counts,
        "break_even_cost_multiplier": break_even_mult,
        "base_asset_costs": BASE_ASSET_COSTS,
        "scenarios": scenarios_out,
        "by_engine": by_engine,
        "by_category": by_category,
    }

    (OUT / "results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# Megalord 1 Aylık Backtest ve Maliyet Stres Testi",
        "",
        f"- **Pencere (UTC):** `{start.isoformat()}` -> `{cutoff.isoformat()}` (30 gün)",
        f"- **Gerçekleşen İşlem:** {len(rows)} | **Reddedilen Sinyal:** {len(rejected)}",
        f"- **Başabaş Maliyet Çarpanı (Break-Even):** `{break_even_mult}x` (Baz maliyetin %{round(break_even_mult * 100, 1) if break_even_mult else 0}'i üzerinde portföy negatife dönüyor)",
        "",
        "## Stres Testi Senaryoları (1R = %0.75 Hesap Riski)",
        "",
        "| Senaryo | İşlem | Brüt R | Maliyet R | Net R | Hesap % | Win Rate | PF | Max DD R (%) | En Kötü Gün R |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, _, _ in STRESS_SCENARIOS:
        s = scenarios_out[key]
        lines.append(
            f"| {s['label']} | {s['trades']} | {s['gross_r']:+.2f} | -{s['total_cost_r']:.2f} | "
            f"{s['net_r']:+.2f} | {s['net_account_pct']:+.2f}% | {s['win_rate_pct']}% | "
            f"{s['profit_factor']} | {s['max_drawdown_r']:.2f} ({s['max_drawdown_pct']:.2f}%) | {s['worst_day_r']:+.2f} |"
        )

    lines += [
        "",
        "## Motor Bazlı Maliyet Dayanıklılığı",
        "",
        "| Motor | İşlem | Brüt R | Baz Maliyet (1x) | Net 1x R | Net 2x R | Başabaş Çarpan | Win Rate (1x) | PF (0x -> 1x) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for eng, d in by_engine.items():
        lines.append(
            f"| {eng} | {d['trades']} | {d['gross_r']:+.2f} | -{d['base_cost_1x_r']:.2f} | "
            f"{d['net_1x_r']:+.2f} | {d['net_2x_r']:+.2f} | {d['break_even_cost_multiplier']}x | "
            f"{d['win_rate_1x_pct']}% | {d['pf_0x']} -> {d['pf_1x']} |"
        )

    lines += [
        "",
        "## Varlık Sınıfı Bazlı Maliyet Dayanıklılığı",
        "",
        "| Kategori | İşlem | Brüt R | Baz Maliyet (1x) | Net 1x R | Net 2x R | Başabaş Çarpan | Win Rate (1x) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cat, d in by_category.items():
        lines.append(
            f"| {cat} | {d['trades']} | {d['gross_r']:+.2f} | -{d['base_cost_1x_r']:.2f} | "
            f"{d['net_1x_r']:+.2f} | {d['net_2x_r']:+.2f} | {d['break_even_cost_multiplier']}x | "
            f"{d['win_rate_1x_pct']}% |"
        )

    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "window": report["window"],
        "executed_trades_1m": report["executed_trades_1m"],
        "rejected_signals_1m": report["rejected_signals_1m"],
        "break_even_cost_multiplier": break_even_mult,
        "scenarios": {k: {x: v[x] for x in ("net_r", "net_account_pct", "total_cost_r", "win_rate_pct", "profit_factor", "max_drawdown_r", "worst_day_r")} for k, v in scenarios_out.items()},
        "by_engine": by_engine,
        "by_category": by_category,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

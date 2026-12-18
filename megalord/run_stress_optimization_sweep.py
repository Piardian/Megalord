"""Systematic Stress-Test Optimization & Ablation Sweep for Megalord.

Tests combinations of engine toggles, category restrictions, quality/metadata
filters, cooldowns, and risk caps across 1-month, 3-month, and 1-year windows
under 1.0x, 1.5x, 2.0x, and 3.0x modeled cost stress.
"""
from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from megalord.adapters.stream_loader import ProjectStreamLoader
from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.simulator.master_engine import MegalordSimulator
from megalord.types import TradeSignal

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backtests" / "2026-12-02-stress-optimization"

BASE_ASSET_COSTS: Dict[str, Dict[str, float]] = {
    "FOREX": {"spread_slippage_r": 0.08, "commission_r": 0.04, "carry_per_day_r": 0.010},
    "COMMODITY": {"spread_slippage_r": 0.12, "commission_r": 0.05, "carry_per_day_r": 0.015},
    "INDEX": {"spread_slippage_r": 0.12, "commission_r": 0.05, "carry_per_day_r": 0.015},
    "CRYPTO": {"spread_slippage_r": 0.18, "commission_r": 0.08, "carry_per_day_r": 0.020},
}

HIGH_COST_SYMBOLS = {"GBPJPY", "NZDJPY", "EURJPY", "AUDJPY", "XAGUSD", "XTIUSD", "XBRUSD"}


def _eval_trades(trades: List[Dict[str, Any]], mults: Tuple[float, ...] = (0.0, 1.0, 1.5, 2.0, 3.0)) -> Dict[str, Any]:
    rows = []
    for t in trades:
        cat = MegalordRiskFirewall.resolve_asset_category(t["symbol"])
        c = BASE_ASSET_COSTS[cat]
        hold_days = max(0.0, (pd.Timestamp(t["exit_time"]) - pd.Timestamp(t["entry_time"])).total_seconds() / 86400.0)
        base_cost = c["spread_slippage_r"] + c["commission_r"] + c["carry_per_day_r"] * hold_days
        rows.append((t, float(t["effective_r"]), base_cost))

    gross_sum = sum(g for _, g, _ in rows)
    base_cost_sum = sum(bc for _, _, bc in rows)
    be_mult = round(gross_sum / base_cost_sum, 3) if base_cost_sum > 0 else (99.0 if gross_sum > 0 else 0.0)

    out: Dict[str, Any] = {
        "trades": len(rows),
        "gross_r": round(gross_sum, 4),
        "base_cost_1x_r": round(base_cost_sum, 4),
        "break_even_mult": be_mult,
    }
    for m in mults:
        vals = [g - bc * m for _, g, bc in rows]
        wins = [v for v in vals if v > 0]
        losses = [v for v in vals if v < 0]
        eq = peak = dd = 0.0
        daily: Dict[str, float] = defaultdict(float)
        for (t, _, _), nv in zip(rows, vals):
            eq += nv
            peak = max(peak, eq)
            dd = max(dd, peak - eq)
            daily[str(pd.Timestamp(t["exit_time"]).tz_convert("UTC").date())] += nv
        worst_day = min(daily.values()) if daily else 0.0
        pf = round(sum(wins) / abs(sum(losses)), 3) if losses else (99.0 if wins else 0.0)
        wr = round(100.0 * len(wins) / len(vals), 1) if vals else 0.0
        out[f"net_{m}x"] = round(sum(vals), 3)
        out[f"dd_{m}x"] = round(dd, 3)
        out[f"pf_{m}x"] = pf
        out[f"wr_{m}x"] = wr
        out[f"worst_day_{m}x"] = round(worst_day, 3)
    return out


def _run_window(
    base_cfg: Dict[str, Any],
    closed_signals: List[TradeSignal],
    cutoff: pd.Timestamp,
    days: int,
    engine_overrides: Optional[Dict[str, bool]] = None,
    weight_overrides: Optional[Dict[str, float]] = None,
    allowed_categories: Optional[Set[str]] = None,
    exclude_symbols: Optional[Set[str]] = None,
    sig_predicate: Optional[Callable[[TradeSignal], bool]] = None,
    symbol_cooldown_hours: float = 0.0,
) -> Dict[str, Any]:
    start = cutoff - pd.Timedelta(days=days)
    warm = start - pd.Timedelta(days=7)

    cfg = copy.deepcopy(base_cfg)
    if engine_overrides:
        cfg["allocator"]["engine_execution_enabled"].update(engine_overrides)
    if weight_overrides:
        cfg["allocator"]["base_engine_weights"].update(weight_overrides)

    # Filter source signals
    source = []
    last_sym_time: Dict[str, pd.Timestamp] = {}
    for s in sorted(closed_signals, key=lambda x: x.entry_time):
        if not (warm <= s.entry_time <= cutoff):
            continue
        cat = MegalordRiskFirewall.resolve_asset_category(s.symbol)
        if allowed_categories is not None and cat not in allowed_categories:
            continue
        if exclude_symbols and s.symbol.upper() in exclude_symbols:
            continue
        if sig_predicate is not None and not sig_predicate(s):
            continue
        if symbol_cooldown_hours > 0 and s.entry_time >= start:
            prev = last_sym_time.get(s.symbol)
            if prev is not None and (s.entry_time - prev).total_seconds() < symbol_cooldown_hours * 3600.0:
                continue
            last_sym_time[s.symbol] = s.entry_time
        source.append(s)

    sim = MegalordSimulator()
    sim.config = cfg
    from megalord.arbiter.signal_arbiter import MegalordSignalArbiter
    from megalord.firewall.risk_firewall import MegalordRiskFirewall as RF
    sim.arbiter = MegalordSignalArbiter(cfg)
    sim.firewall = RF(cfg)

    replay = sim.run_orchestration(source)
    trades = [
        t for t in replay["executed_trades"]
        if start <= pd.Timestamp(t["entry_time"]).tz_convert("UTC") <= cutoff
        and t["exit_time"] is not None
        and pd.Timestamp(t["exit_time"]).tz_convert("UTC") <= cutoff
    ]
    trades.sort(key=lambda t: (t["exit_time"], t["signal_id"]))
    return _eval_trades(trades)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    base_cfg = json.loads((ROOT / "config" / "megalord_config.json").read_text(encoding="utf-8"))
    signals = ProjectStreamLoader().load_all_signals()
    cutoff = max(s.entry_time for s in signals)
    closed = [s for s in signals if s.exit_time is not None and s.exit_time <= cutoff]

    # Inspect metadata keys in 1m window
    start_1m = cutoff - pd.Timedelta(days=30)
    m1_sigs = [s for s in closed if start_1m <= s.entry_time <= cutoff]
    meta_keys = Counter()
    grades = Counter()
    for s in m1_sigs:
        for k in (s.metadata or {}).keys():
            meta_keys[k] += 1
        if s.metadata and "grade" in s.metadata:
            grades[str(s.metadata["grade"])] += 1

    # Define candidate configurations to test
    candidates: List[Tuple[str, Dict[str, Any]]] = [
        ("00_BASELINE_CURRENT", {}),
        ("01_NO_BEGONYA00", {
            "engine_overrides": {"Begonya00": False},
        }),
        ("02_NO_BEGONYA00_NO_INDEX_COMM", {
            "engine_overrides": {"Begonya00": False},
            "allowed_categories": {"CRYPTO", "FOREX"},
        }),
        ("03_TRAWMA_READING_ONLY", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False},
        }),
        ("04_TRAWMA_READING_CRYPTO_ONLY", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False},
            "allowed_categories": {"CRYPTO"},
        }),
        ("05_CRYPTO_ONLY_ALL_ENGINES", {
            "allowed_categories": {"CRYPTO"},
        }),
        ("06_NO_BEGONYA00_CRYPTO_ONLY", {
            "engine_overrides": {"Begonya00": False},
            "allowed_categories": {"CRYPTO"},
        }),
        ("07_READING_ONLY", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False, "Trawma": False},
        }),
        ("08_NO_BEGONYA00_NO_HIGH_COST_NO_INDEX", {
            "engine_overrides": {"Begonya00": False},
            "allowed_categories": {"CRYPTO", "FOREX", "COMMODITY"},
            "exclude_symbols": HIGH_COST_SYMBOLS | {"NAS100", "SP500", "US30", "DAX40"},
        }),
        ("09_TRAWMA_READING_COOLDOWN_12H", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False},
            "symbol_cooldown_hours": 12.0,
        }),
        ("10_TRAWMA_READING_COOLDOWN_24H", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False},
            "symbol_cooldown_hours": 24.0,
        }),
        ("11_NO_BEGONYA00_CRYPTO_COOLDOWN_12H", {
            "engine_overrides": {"Begonya00": False},
            "allowed_categories": {"CRYPTO"},
            "symbol_cooldown_hours": 12.0,
        }),
        ("12_NO_BEGONYA00_CRYPTO_COOLDOWN_24H", {
            "engine_overrides": {"Begonya00": False},
            "allowed_categories": {"CRYPTO"},
            "symbol_cooldown_hours": 24.0,
        }),
        ("13_TRAWMA_BTC_ETH_SOL_ONLY", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False},
            "sig_predicate": lambda s: any(k in s.symbol.upper() for k in ("BTC", "ETH", "SOL")) or s.engine_name == "Reading",
        }),
        ("14_TRAWMA_ONLY_NO_WEEKEND", {
            "engine_overrides": {"Begonya00": False, "Pragma": False, "Stigma": False, "ChecklistTrigger": False, "Reading": False},
            "sig_predicate": lambda s: s.entry_time.weekday() < 5,
        }),
        ("15_BEGONYA00_APLUS_ONLY_NO_INDEX", {
            "allowed_categories": {"CRYPTO", "FOREX"},
            "sig_predicate": lambda s: (s.engine_name != "Begonya00") or (str((s.metadata or {}).get("grade", "")).upper() in ("A+", "A")),
        }),
        ("16_HIGH_RR_FILTER_TP1_GE_1_5", {
            "engine_overrides": {"Begonya00": False},
            "sig_predicate": lambda s: (
                abs(s.tp1_price - s.entry_price) / max(abs(s.entry_price - s.sl_price), 1e-12) >= 1.5
                if (s.tp1_price > 0 and s.sl_price > 0 and s.entry_price > 0 and abs(s.entry_price - s.sl_price) > 0)
                else True
            ),
        }),
        ("17_TIGHT_HOLD_LE_48H_NO_BEGONYA00", {
            "engine_overrides": {"Begonya00": False},
            "sig_predicate": lambda s: s.exit_time is not None and (s.exit_time - s.entry_time).total_seconds() <= 48 * 3600,
        }),
        ("18_SWING_HOLD_GT_12H_NO_BEGONYA00", {
            "engine_overrides": {"Begonya00": False},
            "sig_predicate": lambda s: s.exit_time is not None and (s.exit_time - s.entry_time).total_seconds() >= 12 * 3600,
        }),
        ("19_CRYPTO_MAJORS_READING_NO_BEGONYA00", {
            "engine_overrides": {"Begonya00": False, "Pragma": False},
            "sig_predicate": lambda s: (
                MegalordRiskFirewall.resolve_asset_category(s.symbol) == "CRYPTO"
                and any(k in s.symbol.upper() for k in ("BTC", "ETH", "SOL", "XRP", "LTC", "DOGE"))
            ) or s.engine_name == "Reading",
        }),
    ]

    results = []
    for name, params in candidates:
        m1 = _run_window(base_cfg, closed, cutoff, 30, **params)
        m3 = _run_window(base_cfg, closed, cutoff, 90, **params)
        m12 = _run_window(base_cfg, closed, cutoff, 365, **params)
        results.append({
            "name": name,
            "1m": m1,
            "3m": m3,
            "1y": m12,
        })

    # Sort by 1m net_2.0x descending, then 1m net_1.0x descending
    results.sort(key=lambda r: (r["1m"]["net_2.0x"], r["1m"]["net_1.0x"]), reverse=True)

    summary = {
        "1m_metadata_keys": dict(meta_keys),
        "1m_grades": dict(grades),
        "candidates": results,
    }
    (OUT / "sweep_results.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== TOP CANDIDATES (SORTED BY 1M NET @ 2.0x STRESS) ===")
    for r in results[:12]:
        m1, m3, m12 = r["1m"], r["3m"], r["1y"]
        print(
            f"{r['name']:<40} | 1M: n={m1['trades']:>2} gross={m1['gross_r']:>+6.2f} "
            f"1x={m1['net_1.0x']:>+6.2f} 1.5x={m1['net_1.5x']:>+6.2f} 2x={m1['net_2.0x']:>+6.2f} 3x={m1['net_3.0x']:>+6.2f} "
            f"BE={m1['break_even_mult']:>5}x DD2x={m1['dd_2.0x']:>5.2f} | "
            f"3M(1x={m3['net_1.0x']:>+6.2f}, 2x={m3['net_2.0x']:>+6.2f}) | "
            f"1Y(1x={m12['net_1.0x']:>+6.2f}, 2x={m12['net_2.0x']:>+6.2f})"
        )


if __name__ == "__main__":
    main()

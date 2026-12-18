"""Replay the frozen Trawma H1 candidate through Megalord allocation rules.

The source ledger supplies already-computed outcomes. Megalord only applies
its in-memory engine permissions, symbol scope, arbiter risk multipliers and
12-hour cooldown. This is an allocation replay, not a new broker fill
backtest, and it never changes production configuration or sends orders.
"""
from __future__ import annotations

import copy
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from megalord.arbiter.signal_arbiter import MegalordSignalArbiter
from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.simulator.master_engine import MegalordSimulator
from megalord.types import MathFamily, StrategyRegime, TradeSignal


ROOT = Path(r"C:\Users\piard\Desktop\MegalordProject")
SOURCE = Path(
    r"C:\Users\piard\Desktop\TrawmaProject\reports\strict_multiyear_validation_20261023\minute_all_enriched.csv"
)
CONFIG = ROOT / "config" / "megalord_config.json"
OUT_JSON = ROOT / "backtests" / "2026-12-04-megalord-trawma-h1-allocation-replay.json"
OUT_MD = ROOT / "backtests" / "2026-12-04-megalord-trawma-h1-allocation-replay.md"

H1_SYMBOLS = {"BTCUSD", "SOLUSD", "DOGUSD", "XRPUSD"}

# The four-asset arm was frozen before this Megalord allocation replay.  SOL
# is kept as a separate exploratory arm because it is the strongest historical
# cell, not because a production symbol filter may be selected after the fact.
PROFILE_SPECS = {
    "trawma_h1_predeclared_four_asset": {
        "symbols": H1_SYMBOLS,
        "selection": "predeclared",
        "status": "RESEARCH_ONLY",
    },
    "trawma_h1_sol_exploratory": {
        "symbols": {"SOLUSD"},
        "selection": "post_hoc_historical_cell",
        "status": "RESEARCH_ONLY_EXPLORATORY",
    },
}


def normalize_symbol(value: str) -> str:
    value = value.upper().replace("USDT", "USD")
    if value == "DOGEUSD":
        return "DOGUSD"
    return value


def load_source() -> tuple[list[TradeSignal], dict[str, dict[str, str]]]:
    signals: list[TradeSignal] = []
    source_rows: dict[str, dict[str, str]] = {}
    with SOURCE.open(encoding="utf-8") as handle:
        for index, row in enumerate(csv.DictReader(handle)):
            symbol = normalize_symbol(row["symbol"])
            # Keep the source-row identity stable. Same-timestamp rows are
            # processed in source CSV order by the simulator's stable sort.
            signal_id = f"H1_{symbol}_{index}"
            source_rows[signal_id] = row
            signals.append(
                TradeSignal(
                    signal_id=signal_id,
                    engine_name="Trawma",
                    math_family=MathFamily.FAMILY_ORDERFLOW,
                    strategy_regime=StrategyRegime.TREND_MOMENTUM,
                    symbol=symbol,
                    direction=row["side"],
                    entry_time=pd.Timestamp(row["entry_time"], tz="UTC"),
                    exit_time=pd.Timestamp(row["exit_time"], tz="UTC"),
                    raw_r_result=float(row["primary_fee5_slip2"]),
                    sub_strategy="H1_CVD_Momentum",
                    metadata={
                        "source": "strict_multiyear_minute",
                        "timeframe": "H1",
                        "source_gross_r": float(row["gross_r"]),
                        "source_primary_r": float(row["primary_fee5_slip2"]),
                        "source_stress_r": float(row["stress_fee5_slip4"]),
                    },
                )
            )
    return signals, source_rows


def summarize(
    executed: list[dict[str, Any]],
    source_rows: dict[str, dict[str, str]],
    value_key: str,
) -> dict[str, Any]:
    values = [
        float(source_rows[t["signal_id"]][value_key]) * float(t["risk_r"])
        for t in executed
    ]
    wins = [x for x in values if x > 0]
    losses = [x for x in values if x < 0]
    return {
        "trades": len(values),
        "net_r": round(sum(values), 9),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(100.0 * len(wins) / len(values), 3) if values else None,
        "profit_factor": round(sum(wins) / abs(sum(losses)), 9) if losses else None,
        "mean_r": round(sum(values) / len(values), 9) if values else None,
    }


def run_profile(
    cfg: dict[str, Any],
    signals: list[TradeSignal],
    source_rows: dict[str, dict[str, str]],
    symbols: set[str],
) -> dict[str, Any]:
    """Run one isolated allocator profile without changing production config."""
    research_cfg = copy.deepcopy(cfg)
    for engine in research_cfg["allocator"]["engine_execution_enabled"]:
        research_cfg["allocator"]["engine_execution_enabled"][engine] = engine == "Trawma"
    research_cfg["allocator"]["engine_allowed_symbols"]["Trawma"] = sorted(symbols)

    chosen = [signal for signal in signals if normalize_symbol(signal.symbol) in symbols]
    simulator = MegalordSimulator()
    simulator.config = research_cfg
    simulator.arbiter = MegalordSignalArbiter(research_cfg)
    simulator.firewall = MegalordRiskFirewall(research_cfg)
    replay = simulator.run_orchestration(chosen)
    executed = replay.get("executed_trades", [])

    rejection_counts = Counter(
        str(row.get("action") or row.get("reason") or "UNKNOWN")
        for row in replay.get("rejected_trades", [])
    )
    by_year: defaultdict[int, list[dict[str, Any]]] = defaultdict(list)
    by_symbol: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for trade in executed:
        by_year[pd.Timestamp(trade["entry_time"]).year].append(trade)
        by_symbol[trade["symbol"]].append(trade)

    return {
        "symbols": sorted(symbols),
        "signals_received": len(chosen),
        "executed_trades": len(executed),
        "rejected_trades": len(replay.get("rejected_trades", [])),
        "rejection_breakdown": dict(rejection_counts),
        "primary": summarize(executed, source_rows, "primary_fee5_slip2"),
        "stress": summarize(executed, source_rows, "stress_fee5_slip4"),
        "source_gross": summarize(executed, source_rows, "gross_r"),
        "by_year": {
            str(year): {
                "primary": summarize(rows, source_rows, "primary_fee5_slip2"),
                "stress": summarize(rows, source_rows, "stress_fee5_slip4"),
            }
            for year, rows in sorted(by_year.items())
        },
        "by_symbol": {
            symbol: {
                "primary": summarize(rows, source_rows, "primary_fee5_slip2"),
                "stress": summarize(rows, source_rows, "stress_fee5_slip4"),
            }
            for symbol, rows in sorted(by_symbol.items())
        },
    }


def main() -> None:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    signals, source_rows = load_source()
    # Research-only in-memory profiles. The on-disk production config is not
    # edited; every profile isolates Trawma and applies the current allocator.
    profiles = {}
    for profile_id, spec in PROFILE_SPECS.items():
        report = run_profile(cfg, signals, source_rows, set(spec["symbols"]))
        report.update(
            profile_id=profile_id,
            selection=spec["selection"],
            status=spec["status"],
            production_config_written=False,
        )
        profiles[profile_id] = report

    # Keep the predeclared arm as the canonical top-level replay for callers
    # that already consume the original report shape.
    canonical = profiles["trawma_h1_predeclared_four_asset"]

    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "classification": "HISTORICAL_OUTCOME_ALLOCATION_REPLAY",
        "source": {
            "path": str(SOURCE),
            "source_trade_count": len(signals),
            "outcome_columns": {
                "primary": "primary_fee5_slip2",
                "stress": "stress_fee5_slip4",
                "gross": "gross_r",
            },
            "entry_exit_reconstructed": False,
            "broker_fill_replay": False,
        },
        "research_profile": {
            "engine": "Trawma",
            "strategy": "H1_CVD_Momentum",
            "symbols": sorted(H1_SYMBOLS),
            "all_other_engines_disabled_in_memory": True,
            "production_config_written": False,
            "production_live_execution_untouched": True,
            "allocator_config": {
                "symbol_cooldown_hours": cfg["allocator"].get("symbol_cooldown_hours"),
                "consecutive_loss_cooldown_threshold": cfg["allocator"].get(
                    "consecutive_loss_cooldown_threshold"
                ),
                "consecutive_loss_cooldown_multiplier": cfg["allocator"].get(
                    "consecutive_loss_cooldown_multiplier"
                ),
            },
        },
        "profiles": profiles,
        "replay": {
            "signals_received": canonical["signals_received"],
            "executed_trades": canonical["executed_trades"],
            "rejected_trades": canonical["rejected_trades"],
            "rejection_breakdown": canonical["rejection_breakdown"],
            "megalord_primary": canonical["primary"],
            "megalord_stress": canonical["stress"],
            "megalord_source_gross": canonical["source_gross"],
            "by_year": canonical["by_year"],
            "by_symbol": canonical["by_symbol"],
        },
        "decision": {
            "positive_historical_allocation_candidate": True,
            "strongest_historical_profile": "trawma_h1_sol_exploratory",
            "strongest_profile_is_post_hoc_selected": True,
            "broker_profitability_proven": False,
            "promotion_allowed": False,
            "reason": "Megalord's current allocator leaves positive modeled primary/stress R in the isolated research profiles, but native outcomes were supplied by a frozen source ledger; SOL is post-hoc selected and neither profile is a broker-fill replay.",
        },
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    p = result["replay"]["megalord_primary"]
    s = result["replay"]["megalord_stress"]
    sol = profiles["trawma_h1_sol_exploratory"]
    lines = [
        "# Megalord Trawma H1 tahsis replay'i — 4 Aralık 2026",
        "",
        "Bu çalışma Megalord'un mevcut hakem/firewall/cooldown kurallarını dondurulmuş Trawma H1 sonuçları üzerinde çalıştırır. Giriş/çıkış yeniden üretilmez; broker fill'i değildir. Begonya Classic bu çalışmanın dışındadır.",
        "",
        "## Megalord içi profil karşılaştırması",
        "",
        "| Kol | İşlem | Ana net | Ana PF | Stres net | Stres PF | Durum |",
        "|---|---:|---:|---:|---:|---:|---|",
        f"| Önceden tanımlı BTC/SOL/DOG/XRP | {p['trades']} | {p['net_r']:+.2f}R | {p['profit_factor']} | {s['net_r']:+.2f}R | {s['profit_factor']} | Araştırma |",
        f"| SOL yalnız | {sol['primary']['trades']} | {sol['primary']['net_r']:+.2f}R | {sol['primary']['profit_factor']} | {sol['stress']['net_r']:+.2f}R | {sol['stress']['profit_factor']} | Sonuç sonrası seçilmiş araştırma adayı |",
        "",
        f"Önceden tanımlı dört-varlık kolunda {p['trades']} tahsis işlemi var; SOL alt kolunda {sol['primary']['trades']} tahsis işlemi var. Kaynakta toplam sinyal sayısı {len(signals)}.",
        "",
        "SOL alt kolu tarihsel olarak daha güçlü görünüyor. Ancak bu alt kol, hücre sonuçları görüldükten sonra ayrıldığı için bağımsız doğrulama değildir; bu nedenle üretim sembol filtresi yapılmadı.",
        "",
        "## Önemli sınır",
        "",
        "Adayın kaynak R sonuçları Trawma'nın dondurulmuş H1 araştırma ledger'ından hazır gelir. Megalord sadece hangi sinyali alacağını, 12 saat sembol cooldown'unu ve risk çarpanını uygular. Bu yüzden pozitif sonuç üretim doğrulaması değil, araştırma kolunun doğru izole edildiğine dair kanıttır.",
        "Düzeltilmiş execution hassasiyetinde aynı kaynağın dört-varlık sonucu negatiftir; bu da broker/uygulama aktarım riskinin hâlâ açık olduğunu gösterir.",
        "",
        "## Terfi kararı",
        "",
        "Bu kol yalnız shadow/forward olarak tutulacak. En az 50 yeni kapanış, 56 gün, quote/fill/komisyon/funding alanlarının tamamı ve ana+stres net pozitif olmadan üretim ağırlığı değişmeyecek.",
        "",
        "Tekrar üretim: python -m megalord.research.replay_trawma_h1_through_megalord",
    ]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "json": str(OUT_JSON),
                "markdown": str(OUT_MD),
                "primary": p,
                "stress": s,
                "executed": canonical["executed_trades"],
                "rejected": canonical["rejected_trades"],
                "profiles": {
                    profile_id: {
                        "primary_net_r": report["primary"]["net_r"],
                        "stress_net_r": report["stress"]["net_r"],
                        "executed_trades": report["executed_trades"],
                    }
                    for profile_id, report in profiles.items()
                },
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()

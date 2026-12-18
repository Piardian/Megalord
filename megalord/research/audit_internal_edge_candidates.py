"""Megalord-only edge candidate audit.

This audit deliberately excludes the external Begonya Classic journal and
does not pretend that adapter outcome rows are reconstructed broker fills.
It applies the current Megalord execution/category scope and a transparent
R-cost proxy so candidate arms can be compared consistently. The output is
research evidence, not a live allocation or profitability certificate.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from megalord.adapters.stream_loader import ProjectStreamLoader, norm_symbol
from megalord.firewall.risk_firewall import MegalordRiskFirewall


BASE = Path(r"C:\Users\piard\Desktop\MegalordProject")
CONFIG = BASE / "config" / "megalord_config.json"
OUT_JSON = BASE / "backtests" / "2026-12-04-megalord-internal-edge-audit.json"
OUT_MD = BASE / "backtests" / "2026-12-04-megalord-internal-edge-audit.md"

# Existing Megalord screen proxy. These are not The5ers historical fills.
COST_R = {"FOREX": 0.12, "COMMODITY": 0.17, "INDEX": 0.17, "CRYPTO": 0.26}


def _category(symbol: str) -> str:
    return MegalordRiskFirewall.resolve_asset_category(symbol)


def _metrics(signals: list[Any], multiplier: float = 1.0) -> dict[str, Any]:
    values = [float(s.raw_r_result) for s in signals]
    net_values = [
        float(s.raw_r_result) - COST_R[_category(s.symbol)] * multiplier
        for s in signals
    ]
    positive = sum(v for v in net_values if v > 0)
    negative = -sum(v for v in net_values if v < 0)
    gross = sum(values)
    net = sum(net_values)
    return {
        "trades": len(signals),
        "wins": sum(v > 0 for v in net_values),
        "losses": sum(v < 0 for v in net_values),
        "gross_r": round(gross, 9),
        "cost_r": round(gross - net, 9),
        "net_r": round(net, 9),
        "mean_net_r": round(net / len(signals), 9) if signals else None,
        "profit_factor": round(positive / negative, 9) if negative else None,
        "first_entry": min((s.entry_time.isoformat() for s in signals), default=None),
        "last_entry": max((s.entry_time.isoformat() for s in signals), default=None),
    }


def _active_scope(signal: Any, cfg: dict[str, Any]) -> tuple[bool, str]:
    engine = signal.engine_name
    if engine == "Begonya":
        return False, "EXCLUDED_EXTERNAL_BEGONYA_CLASSIC"
    enabled = cfg.get("allocator", {}).get("engine_execution_enabled", {}).get(engine, False)
    if not enabled:
        return False, "ENGINE_DISABLED_OR_COMPASS_ONLY"
    category = _category(signal.symbol)
    allowed_categories = cfg.get("allocator", {}).get("engine_allowed_categories", {}).get(engine)
    if allowed_categories is not None and category not in allowed_categories:
        return False, "CATEGORY_NOT_ALLOWED"
    allowed_symbols = cfg.get("allocator", {}).get("engine_allowed_symbols", {}).get(engine)
    if allowed_symbols:
        allowed = {norm_symbol(x) for x in allowed_symbols}
        if norm_symbol(signal.symbol) not in allowed:
            return False, "SYMBOL_NOT_ALLOWED"
    return True, "ACTIVE_SCOPE"


def _external_evidence() -> dict[str, Any]:
    evidence: dict[str, Any] = {}
    whitelist_path = Path(
        r"C:\Users\piard\Desktop\TrawmaProject\reports\whitelist.json"
    )
    if whitelist_path.exists():
        data = json.loads(whitelist_path.read_text(encoding="utf-8"))
        evidence["trawma_whitelist"] = {
            "path": str(whitelist_path),
            "generated_at": data.get("generated_at"),
            "criteria": data.get("whitelist_criteria"),
            "cells": [
                {
                    "cell_id": x.get("cell_id"),
                    "train_net_r": x.get("train", {}).get("net_r"),
                    "val_net_r": x.get("val", {}).get("net_r"),
                    "oos_net_r": x.get("oos", {}).get("net_r"),
                    "full_net_r": x.get("full", {}).get("net_r"),
                    "oos_trades": x.get("oos", {}).get("total_trades"),
                    "full_trades": x.get("full", {}).get("total_trades"),
                }
                for x in data.get("whitelisted_strategies", [])
            ],
            "interpretation": "post-selection OOS report; not an independent Megalord holdout",
        }
    b00 = BASE / "backtests" / "2026-12-04-b00-the5ers-shortonly-tick-replay.json"
    if b00.exists():
        data = json.loads(b00.read_text(encoding="utf-8"))
        usdchf: dict[str, Any] = {}
        for scenario, block in data.get("spread_scenarios", {}).items():
            rows = []
            window_net = {}
            for window_data in block.values():
                if not isinstance(window_data, dict):
                    continue
                window_name = next(
                    (
                        name
                        for name in (
                            "development_march",
                            "development_july",
                            "holdout_november",
                        )
                        if name in block and block[name] is window_data
                    ),
                    None,
                )
                if window_name:
                    window_net[window_name] = window_data.get("net_r")
                rows.extend(
                    trade
                    for trade in window_data.get("trades", [])
                    if trade.get("symbol") == "USDCHF"
                )
            usdchf[scenario] = {
                "trades": len(rows),
                "net_r": round(
                    sum(float(x.get("net_r_before_risk_allocation", 0.0)) for x in rows),
                    9,
                ),
                "whole_short_only_net_r": round(
                    sum(float(block[name].get("net_r", 0.0)) for name in block),
                    9,
                ),
                "whole_short_only_windows": window_net,
            }
        evidence["begonya00_usdchf_short_candidate"] = {
            "path": str(b00),
            "scenarios": usdchf,
            "whole_portfolio_note": "whole SHORT_ONLY basket remained negative in low/base/stress scenarios",
        }
    return evidence


def main() -> None:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    loaded = ProjectStreamLoader().load_all_signals()
    unique: dict[str, Any] = {}
    for signal in loaded:
        if signal.exit_time is not None:
            unique.setdefault(signal.signal_id, signal)

    scope: list[Any] = []
    exclusions: defaultdict[str, int] = defaultdict(int)
    for signal in unique.values():
        ok, reason = _active_scope(signal, cfg)
        if ok:
            scope.append(signal)
        else:
            exclusions[reason] += 1

    groups: defaultdict[tuple[str, str, str], list[Any]] = defaultdict(list)
    for signal in scope:
        groups[(signal.engine_name, signal.sub_strategy, signal.symbol)].append(signal)

    group_rows = []
    for key, rows in sorted(groups.items()):
        group_rows.append(
            {
                "engine": key[0],
                "sub_strategy": key[1],
                "symbol": key[2],
                "base": _metrics(rows, 1.0),
                "stress_1_5x": _metrics(rows, 1.5),
                "development_2025_or_earlier": _metrics(
                    [s for s in rows if s.entry_time.year <= 2025], 1.0
                ),
                "validation_2025": _metrics(
                    [s for s in rows if s.entry_time.year == 2025], 1.0
                ),
                "current_2026": _metrics(
                    [s for s in rows if s.entry_time.year >= 2026], 1.0
                ),
            }
        )

    engine_rows = []
    for engine in sorted({s.engine_name for s in scope}):
        rows = [s for s in scope if s.engine_name == engine]
        engine_rows.append(
            {
                "engine": engine,
                "base": _metrics(rows, 1.0),
                "stress_1_5x": _metrics(rows, 1.5),
            }
        )
    inactive_convexity = [s for s in unique.values() if s.engine_name == "Convexity_v2"]

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "project": "MegalordProject",
            "excluded_engine": "Begonya (external Begonya Classic)",
            "adapter_outcomes": True,
            "broker_fill_replay": False,
            "cost_model_r": COST_R,
            "current_config_scope": True,
            "closed_unique_signals": len(unique),
            "active_scope_signals": len(scope),
            "excluded_counts": dict(exclusions),
        },
        "active_scope_base": _metrics(scope, 1.0),
        "active_scope_stress_1_5x": _metrics(scope, 1.5),
        "by_engine": engine_rows,
        "inactive_engine_context": {
            "Convexity_v2": {
                "reason": "compass_only_and_execution_disabled_in_current_config",
                "base": _metrics(inactive_convexity, 1.0),
                "stress_1_5x": _metrics(inactive_convexity, 1.5),
            }
        },
        "by_engine_sub_strategy_symbol": group_rows,
        "external_protocol_evidence": _external_evidence(),
        "decision": {
            "positive_megalord_edge_proven": False,
            "reason": "Active-scope composite is cost-negative; positive cells are small, recent, or post-selected and lack independent Megalord holdout.",
            "next_research_arms": [
                "Trawma H1_OrderFlow XRPUSD and SOLUSD as predeclared shadow arms only",
                "Reading with macro-passing signals only and a fresh net-cost ledger",
                "Begonya00 USDCHF SHORT_ONLY as a predeclared new forward arm, not a historical promotion",
            ],
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Megalord iç edge aday denetimi — 4 Aralık 2026",
        "",
        "Bu rapor Begonya Classic günlüğünü kapsam dışı bırakır. Adaptörlerdeki kapanmış sonuçları karşılaştırır; broker ticket/fill replay'i değildir.",
        "",
        "## Kısa karar",
        "",
        f"Aktif Megalord kapsamındaki {len(scope)} benzersiz kapanışta maliyet vekili sonrası toplam **{payload['active_scope_base']['net_r']}R**, 1,5x stresinde **{payload['active_scope_stress_1_5x']['net_r']}R** çıktı.",
        "Bu nedenle bugün kanıtlanmış pozitif Megalord edge'i yok. Pozitif görünen hücreler yeni 2026 verisinde küçük/sonradan seçilmiş; bağımsız holdout değiller.",
        "",
        "## Aktif motor özeti",
        "",
        "| Motor | İşlem | Brüt R | 1x maliyet vekili | 1,5x stres |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in engine_rows:
        lines.append(
            f"| {row['engine']} | {row['base']['trades']} | {row['base']['gross_r']:.3f} | {row['base']['net_r']:.3f} | {row['stress_1_5x']['net_r']:.3f} |"
        )
    lines += [
        "",
        "## Önceki adayların kontrolü",
        "",
        "- **Begonya Classic:** Megalord motoru değil; bu rapora alınmadı.",
        "- **Begonya00 USDCHF short:** 16 seçilmiş USDCHF işleminde yaklaşık +7,70R görünür; aynı tick replay'in bütün SHORT_ONLY sepeti düşük/base/stres senaryolarında sırasıyla yaklaşık −7,13R/−6,82R/−6,85R'dir. USDCHF seçimi post-hoc olduğu için yalnız yeni forward araştırma koludur.",
        "- **Trawma CVD/Hybrid:** Megalord cache'inde LINK CVD ve NAS100 Hybrid artı görünür; fakat mevcut config Trawma'yı yalnız majör kriptoya açıyor. Trawma whitelist raporunda LINK CVD full +4,79R/45 ama seçilmiş OOS +5,09R/12; NAS100 Hybrid full −19,55R/100, OOS +5,06R/18. Bu seçim etkisidir, edge kanıtı değildir.",
        "- **Reading:** Adaptörün 6 kapanışı +6,17R brüt görünür; Megalord makro kapısından geçen 2 kapanışın toplamı −0,424R brüttür. Ücret/kayma ve broker dolumu yok.",
        "- **Stigma H1:** Eski 8 işlem +1,53R modellenmiş netti; yeni dondurulmuş forward kohortta uygun kapanış 0. Sıfır işlem sonuç değildir.",
        "- **Convexity XAU/SOL:** Megalord config'inde compass-only/kapalıdır; pozitif 2026 cepleri küçük ve sonradan seçilmiş olduğu için aktif Megalord edge'i sayılmadı.",
        "- **Convexity tamamı (yalnız bağlam):** 532 kapanmış adapter kaydında brüt +109,46R ve 1x maliyet vekiliyle +9,77R görünür; 1,5x stresinde −40,08R'a döner. Bu, aktif Megalord işlem kanıtı değildir.",
        "",
        "## Karar",
        "",
        "Üretim config'ini pozitif görünsün diye budamadım. Araştırma için üç ayrı, emir göndermeyen forward kolu açılabilir: Trawma H1 XRP/SOL, Reading yalnız makrodan geçen sinyaller, Begonya00 USDCHF SHORT_ONLY. Her biri kural hash'i ve maliyet kaydıyla önceden dondurulmalı; aynı geçmişte tekrar seçim yapılmamalı.",
        "",
        "Tekrar üretim: python -m megalord.research.audit_internal_edge_candidates",
    ]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "json": str(OUT_JSON),
                "markdown": str(OUT_MD),
                "active_scope": payload["active_scope_base"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()

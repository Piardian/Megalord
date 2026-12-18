"""Import and audit the frozen Trawma H1 research evidence for Megalord.

This is intentionally a research bridge. It does not add the external
historical ledger to the live loader, does not change allocator permissions,
and does not send orders. The source protocol already says the history was
viewed and that broker transfer is unproven.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(r"C:\Users\piard\Desktop\MegalordProject")
TRAWMA_REPORT = Path(
    r"C:\Users\piard\Desktop\TrawmaProject\reports\strict_multiyear_validation_20261023"
)
PROTOCOL = TRAWMA_REPORT / "protocol.json"
SUMMARY = TRAWMA_REPORT / "summary.json"
DECISION = TRAWMA_REPORT / "decision.json"
MEGALORD_CONFIG = ROOT / "config" / "megalord_config.json"
OUT_JSON = ROOT / "backtests" / "2026-12-04-megalord-trawma-h1-candidate.json"
OUT_MD = ROOT / "backtests" / "2026-12-04-megalord-trawma-h1-candidate.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metrics(population: dict[str, Any], scenario: str) -> dict[str, Any]:
    value = population["scenarios"][scenario]
    return {
        "trades": value["n"],
        "net_r": value["net_r"],
        "pf": value["pf"],
        "mean_r": value["mean"],
        "p": value.get("p"),
        "closed_trade_dd_r": value["closed_trade_dd"],
    }


def fold_metrics(population: dict[str, Any], scenario: str) -> dict[str, Any]:
    out = {}
    for name, fold in population["folds"].items():
        primary = fold[scenario]
        out[name] = {
            "trades": primary["n"],
            "net_r": primary["net_r"],
            "pf": primary["pf"],
            "mean_r": primary["mean"],
            "block_ci95": fold.get(f"{scenario}_block_ci95"),
        }
    return out


def main() -> None:
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    decision = json.loads(DECISION.read_text(encoding="utf-8"))
    config = json.loads(MEGALORD_CONFIG.read_text(encoding="utf-8"))

    protocol_hash = sha256(PROTOCOL)
    expected_hash = summary.get("protocol_sha256")
    source_cells = {
        key: summary["populations"][key]
        for key in (
            "minute:all_H1",
            "minute:SOLUSDT_H1",
            "corrected:all_H1",
            "corrected:SOLUSDT_H1",
        )
    }
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "classification": "MEGALORD_RESEARCH_ONLY_EXTERNAL_TRAWMA_H1_EVIDENCE",
        "source": {
            "protocol": str(PROTOCOL),
            "summary": str(SUMMARY),
            "decision": str(DECISION),
            "protocol_sha256_actual": protocol_hash,
            "protocol_sha256_in_summary": expected_hash,
            "protocol_hash_matches_summary": protocol_hash == expected_hash,
            "protocol_asof_utc": protocol.get("asof_utc"),
            "strategy": protocol.get("strategy"),
            "fold_policy": protocol.get("fold_policy"),
            "execution": protocol.get("execution"),
        },
        "candidate": {
            "predeclared_four_asset_arm": {
                "symbols": ["BTCUSD", "SOLUSD", "DOGUSD", "XRPUSD"],
                "timeframe": "H1",
                "population": "minute:all_H1",
                "primary": metrics(source_cells["minute:all_H1"], "primary_fee5_slip2"),
                "stress": metrics(source_cells["minute:all_H1"], "stress_fee5_slip4"),
                "folds_primary": fold_metrics(source_cells["minute:all_H1"], "primary"),
                "folds_stress": fold_metrics(source_cells["minute:all_H1"], "stress"),
            },
            "sol_h1_research_candidate": {
                "symbol": "SOLUSD",
                "timeframe": "H1",
                "population": "minute:SOLUSDT_H1",
                "primary": metrics(source_cells["minute:SOLUSDT_H1"], "primary_fee5_slip2"),
                "stress": metrics(source_cells["minute:SOLUSDT_H1"], "stress_fee5_slip4"),
                "folds_primary": fold_metrics(source_cells["minute:SOLUSDT_H1"], "primary"),
                "folds_stress": fold_metrics(source_cells["minute:SOLUSDT_H1"], "stress"),
                "selection_warning": "SOL-only is an exploratory subset selected after seeing historical cells; do not call it independent OOS.",
            },
            "corrected_execution_sensitivity": {
                "all_h1_primary": metrics(source_cells["corrected:all_H1"], "primary_fee5_slip2"),
                "all_h1_stress": metrics(source_cells["corrected:all_H1"], "stress_fee5_slip4"),
                "sol_h1_primary": metrics(source_cells["corrected:SOLUSDT_H1"], "primary_fee5_slip2"),
                "sol_h1_stress": metrics(source_cells["corrected:SOLUSDT_H1"], "stress_fee5_slip4"),
            },
        },
        "decision": {
            "source_decision": decision,
            "historical_edge_candidate": True,
            "historical_robustness_pass": bool(decision.get("historical_robustness_pass")),
            "real_money_readiness_proven": bool(decision.get("real_money_readiness_proven")),
            "megalord_production_enabled": bool(
                config["allocator"]["engine_execution_enabled"].get("Trawma")
            ),
            "megalord_crypto_execution_enabled": bool(
                config["binance_execution"].get("enabled")
            ),
            "mt5_crypto_allowed": "CRYPTO" in config["mt5_execution"].get(
                "allowed_categories", []
            ),
            "promotion_allowed": False,
        },
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    all_primary = result["candidate"]["predeclared_four_asset_arm"]["primary"]
    all_stress = result["candidate"]["predeclared_four_asset_arm"]["stress"]
    sol_primary = result["candidate"]["sol_h1_research_candidate"]["primary"]
    sol_stress = result["candidate"]["sol_h1_research_candidate"]["stress"]
    corrected_all = result["candidate"]["corrected_execution_sensitivity"]["all_h1_primary"]
    corrected_sol = result["candidate"]["corrected_execution_sensitivity"]["sol_h1_primary"]
    lines = [
        "# Megalord iç Trawma H1 aday denetimi — 4 Aralık 2026",
        "",
        "Bu dosya Megalord'a bağlanmış broker işlemi değildir. Dondurulmuş Trawma H1 araştırma kanıtını Megalord'un araştırma alanında kaynak hash'i ve üretim izinleriyle birlikte saklar.",
        "",
        "## Sonuç",
        "",
        f"- Önceden tanımlı dört varlıklı H1 kolu: **{all_primary['net_r']:+.2f}R ana**, **{all_stress['net_r']:+.2f}R stres**, {all_primary['trades']} işlem, PF {all_primary['pf']:.3f}.",
        f"- SOL H1 araştırma adayı: **{sol_primary['net_r']:+.2f}R ana**, **{sol_stress['net_r']:+.2f}R stres**, {sol_primary['trades']} işlem, PF {sol_primary['pf']:.3f}.",
        f"- Düzeltilmiş saatlik yürütme hassasiyetinde dört varlık ana sonuç **{corrected_all['net_r']:+.2f}R**; SOL H1 **{corrected_sol['net_r']:+.2f}R**.",
        "",
        "Bu, Megalord içinde araştırmaya değer en güçlü pozitif emaredir; ancak kaynak çalışma daha önce görülmüş tarihsel veridir, güven aralıkları/son test kapıları tam geçilmemiştir ve broker transferi kanıtlanmamıştır.",
        "",
        "## Megalord bağlantı durumu",
        "",
        "- Trawma motoru config'te açık olsa da mevcut H1 tarihsel ledger Megalord canlı loader'ına eklenmedi.",
        "- Binance kripto yürütmesi kapalı; MT5 yürütme kategorileri CRYPTO içermiyor.",
        "- Bu nedenle bu kol yalnız SHADOW/RESEARCH statüsünde tutuldu; üretim ağırlığı ve emir yolu değişmedi.",
        "",
        "## Terfi kapısı",
        "",
        "Yeni Megalord forward kohortu; en az 50 yeni kapanış, 56 gün, tamamlanmış quote/fill/komisyon/funding alanları, ana ve stres netinin pozitif olması ve kural hash'inin sabit kalması olmadan terfi etmeyecek.",
        "",
        f"Kaynak protokol hash eşleşmesi: {result['source']['protocol_hash_matches_summary']}.",
        "",
        "Tekrar üretim: python -m megalord.research.audit_trawma_h1_candidate",
    ]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "json": str(OUT_JSON),
                "markdown": str(OUT_MD),
                "protocol_hash_matches": result["source"]["protocol_hash_matches_summary"],
                "four_asset_primary": all_primary,
                "four_asset_stress": all_stress,
                "sol_primary": sol_primary,
                "sol_stress": sol_stress,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()

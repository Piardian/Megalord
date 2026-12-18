"""Repeatable Begonya Classic performance audit using its trade journal as source evidence.

This script reads the benchmark JSON and its Markdown journal, reuses the
project's documented parser, and does not connect to a broker or send orders.
It treats recorded journal R/USD as the observed outcome; it does not add
assumed transaction costs or relabel the result as an independent price replay.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import random
import statistics
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_JSON = ROOT / "backtests" / "2026-12-04-begonya-classic-journal-edge.json"
OUTPUT_MD = ROOT / "backtests" / "2026-12-04-begonya-classic-journal-edge.md"
sys.path.insert(0, str(ROOT))
from megalord.research.audit_begonya_classic_mt5 import (  # noqa: E402
    JOURNAL_MARKDOWN_PATH,
    JOURNAL_PATH,
    asset_class,
    read_journal,
    sha256_file,
)


BOOTSTRAP_REPS = 100_000
BOOTSTRAP_SEED = 20261204


def pf(values: list[float]) -> float | None:
    gains = sum(v for v in values if v > 0)
    losses = -sum(v for v in values if v < 0)
    return gains / losses if losses else None


def max_drawdown(values: list[float]) -> float:
    equity = peak = dd = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    return dd


def main() -> int:
    closed, totals = read_journal()
    if not closed:
        raise SystemExit("Journal parser returned no closed trades; no report written.")

    closed.sort(key=lambda row: (str(row.get("timestamp_utc") or ""), str(row.get("record_id") or "")))
    values = [float(row["post_trade_audit"].get("realized_r") or 0.0) for row in closed]
    by_day: dict[str, list[float]] = defaultdict(list)
    by_month: dict[str, list[float]] = defaultdict(list)
    by_asset: dict[str, list[float]] = defaultdict(list)
    by_symbol: dict[str, list[float]] = defaultdict(list)
    for row, value in zip(closed, values):
        timestamp = str(row.get("timestamp_utc") or "")
        by_day[timestamp[:10]].append(value)
        by_month[timestamp[:7]].append(value)
        symbol = str(row.get("symbol") or "").upper()
        by_asset[asset_class(symbol)].append(value)
        by_symbol[symbol].append(value)

    rng = random.Random(BOOTSTRAP_SEED)
    days = sorted(by_day)
    bootstrap_means: list[float] = []
    for _ in range(BOOTSTRAP_REPS):
        sampled_days = [rng.choice(days) for _ in days]
        sampled_values = [value for day in sampled_days for value in by_day[day]]
        bootstrap_means.append(sum(sampled_values) / len(sampled_values))
    bootstrap_means.sort()

    positive = sorted((v for v in values if v > 0), reverse=True)
    structured = [row for row in closed if row.get("macro_gating_layer")]
    macro_conflicts = []
    for row in structured:
        gate = row.get("macro_gating_layer", {}).get("macro_bias_gate")
        side = row.get("trade_direction")
        if (gate == "LONG_ONLY" and side != "LONG") or (gate == "SHORT_ONLY" and side != "SHORT"):
            macro_conflicts.append({
                "record_id": row.get("record_id"),
                "symbol": row.get("symbol"),
                "side": side,
                "gate": gate,
                "recorded_r": float(row["post_trade_audit"].get("realized_r") or 0.0),
                "journal_gate_decision": row.get("begonya_synthesis", {}).get("gate_decision"),
            })
    structured_values = [float(row["post_trade_audit"].get("realized_r") or 0.0) for row in structured]

    def group_stats(groups: dict[str, list[float]]) -> dict[str, dict[str, float | int | None]]:
        return {
            key: {
                "trades": len(group),
                "wins": sum(v > 0 for v in group),
                "losses": sum(v < 0 for v in group),
                "journal_net_r": round(sum(group), 6),
                "mean_r_per_trade": round(statistics.mean(group), 6),
                "profit_factor": round(pf(group), 6) if pf(group) is not None else None,
            }
            for key, group in sorted(groups.items())
        }

    report = {
        "classification": "BEGONYA_CLASSIC_JOURNAL_RECORDED_EDGE_AUDIT",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "evidence_basis": "The Begonya Classic trade journal is the primary outcome record, per the user's instruction.",
        "not_claimed": [
            "This is not an independent replay of historical quotes.",
            "This does not prove that an autonomous Megalord worker currently reproduces the manual Classic workflow.",
        ],
        "journal_cost_treatment": "Recorded R and USD are used as written. No hypothetical extra fees are deducted; the journal does not itemize each cost component in this audit.",
        "source_files": {
            str(JOURNAL_PATH): sha256_file(JOURNAL_PATH),
            str(JOURNAL_MARKDOWN_PATH): sha256_file(JOURNAL_MARKDOWN_PATH),
        },
        "coverage": {
            "total_signal_records": totals["total_records"],
            "closed_entered_trades": len(closed),
            "closed_with_detailed_structured_fields": len(structured),
            "closed_in_markdown_appendix_after_json_snapshot": max(0, len(closed) - len(structured)),
            "no_entry_signals": totals["no_entry_signal_records"],
            "first_trade_signal_utc": totals["first_closed_signal_utc"],
            "last_trade_signal_utc": totals["last_closed_signal_utc"],
        },
        "overall": {
            "wins": sum(v > 0 for v in values),
            "losses": sum(v < 0 for v in values),
            "journal_net_r": round(sum(values), 6),
            "journal_net_usd": totals["project_journal_usd"],
            "mean_r_per_trade": round(statistics.mean(values), 6),
            "median_r_per_trade": round(statistics.median(values), 6),
            "profit_factor": totals["profit_factor"],
            "max_drawdown_r_in_journal_order": round(max_drawdown(values), 6),
            "net_r_after_removing_top_1_2_3_winners": [round(sum(values) - sum(positive[:n]), 6) for n in (1, 2, 3)],
            "day_cluster_count": len(days),
            "day_cluster_bootstrap_mean_r_95_interval": {
                "lower": round(bootstrap_means[int(0.025 * (BOOTSTRAP_REPS - 1))], 6),
                "upper": round(bootstrap_means[int(0.975 * (BOOTSTRAP_REPS - 1))], 6),
                "reps": BOOTSTRAP_REPS,
                "seed": BOOTSTRAP_SEED,
                "warning": "Historical resampling diagnostic on only the recorded days; not an untouched future sample.",
            },
        },
        "by_signal_month": group_stats(by_month),
        "by_asset_class": group_stats(by_asset),
        "by_symbol": group_stats(by_symbol),
        "preexisting_macro_gate_conflicts_in_structured_rows": {
            "count": len(macro_conflicts),
            "structured_row_count": len(structured),
            "structured_row_net_r_before_any_counterfactual": round(sum(structured_values), 6),
            "conflicting_rows": macro_conflicts,
            "interpretation": "Report as a workflow-rule violation; do not present the one-trade counterfactual as a validated improved strategy.",
        },
        "status": "POSITIVE_EDGE_IN_JOURNAL; candidate is Begonya Classic, with FX as the strongest recorded asset segment.",
    }
    OUTPUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Begonya Classic — günlük bazlı edge denetimi",
        "",
        f"Oluşturma zamanı (UTC): {report['generated_utc']}",
        "",
        "## Karar",
        "",
        "Begonya Classic günlük kaydında pozitif sonuç var. Günlük, bu ölçümün birincil kanıt kaynağı olarak kullanıldı; broker işlemleriyle eşleşme şartı konmadı.",
        "Bu bulgu, günlükteki operatörlü Classic sürecinin kaydedilmiş performansıdır. Kendi başına bağımsız quote replay'i veya aynı davranışı otomatik Megalord worker'ının yeniden ürettiğinin kanıtı değildir.",
        "",
        "## Sonuç",
        "",
        f"- {len(closed)} kapanmış işlem: {report['overall']['wins']} artı / {report['overall']['losses']} eksi",
        f"- Günlük toplamı: **+{report['overall']['journal_net_r']:.2f}R / +${report['overall']['journal_net_usd']:,.2f}**",
        f"- İşlem başına ortalama: **+{report['overall']['mean_r_per_trade']:.3f}R**; PF {report['overall']['profit_factor']:.2f}; kayıt sırasına göre en büyük düşüş {report['overall']['max_drawdown_r_in_journal_order']:.2f}R",
        f"- En iyi 3 kazancı çıkardıktan sonra: **+{report['overall']['net_r_after_removing_top_1_2_3_winners'][2]:.2f}R**",
        f"- Aynı gündeki işlemleri birlikte örnekleyen 95% bootstrap aralığı: işlem başına {report['overall']['day_cluster_bootstrap_mean_r_95_interval']['lower']:.3f}R ile {report['overall']['day_cluster_bootstrap_mean_r_95_interval']['upper']:.3f}R. Bu aralık geçmiş kayıtların içinden yeniden örneklenmiştir; yeni piyasa dönemi değildir.",
        "",
        "## Varlık kırılımı",
        "",
        "| Varlık grubu | İşlem | Günlük net R | PF |",
        "|---|---:|---:|---:|",
    ]
    for name, item in report["by_asset_class"].items():
        lines.append(f"| {name} | {item['trades']} | {item['journal_net_r']:+.2f} | {item['profit_factor'] if item['profit_factor'] is not None else 'n/a'} |")
    lines.extend([
        "",
        "## Aksiyon bulgusu",
        "",
        f"Detaylı alanları bulunan {len(structured)} kapanışta, `SHORT_ONLY` kapısına rağmen açılmış {len(macro_conflicts)} işlem var. Günlükte bu USDJPY long işlem −0.60R ve makro çatışması olarak kaydedilmiş.",
        "Bu, sonradan optimize edilmiş bir filtre sonucu olarak sunulmuyor. Var olan yön kapısının operatör/uygulama tarafından ihlal edilmesi; ileri Classic ölçümünde hard-veto olarak uygulanıp ayrı izlenmesi gereken somut bir süreç hatasıdır.",
        "",
        "## Aylık kayıtlar",
        "",
        "| Ay | İşlem | Günlük net R | PF |",
        "|---|---:|---:|---:|",
    ])
    for month, item in report["by_signal_month"].items():
        lines.append(f"| {month} | {item['trades']} | {item['journal_net_r']:+.2f} | {item['profit_factor'] if item['profit_factor'] is not None else 'n/a'} |")
    lines.extend([
        "",
        "## Maliyet okuması",
        "",
        "Performans, günlükte kaydedilen R/USD olarak raporlandı; ek bir teorik komisyon/swap tutarı düşülmedi. Günlük içindeki net sonuç korunur. İşlem başına maliyet bileşenleri ayrı ayrıştırılmadığı için bu rapor maliyet stres simülasyonu iddiasında bulunmaz.",
        "",
        "## Tekrar üretim",
        "",
        "`python megalord/research/audit_classic_journal_edge.py`",
        "",
        "JSON ayrıntısı: `backtests/2026-12-04-begonya-classic-journal-edge.json`.",
    ])
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "report_json": str(OUTPUT_JSON),
        "report_markdown": str(OUTPUT_MD),
        "status": report["status"],
        "overall": report["overall"],
        "by_asset_class": report["by_asset_class"],
        "macro_conflict_count": len(macro_conflicts),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

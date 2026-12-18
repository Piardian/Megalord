"""Adapter for ChecklistTrigger's regenerated OHLC replay dataset.

Only resolved entries from the historical replay are converted.  Live queues,
audit ledgers and recorded trades are intentionally excluded.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import pandas as pd

from megalord.types import MathFamily, StrategyRegime, TradeSignal


DEFAULT_DATASET = Path(r"C:\Users\piard\.gemini\antigravity\scratch\swing-bos-core\evidence\replay\research-dataset.json")


def load_checklist_historical(dataset: Path = DEFAULT_DATASET) -> list[TradeSignal]:
    rows = json.loads(dataset.read_text(encoding="utf-8"))
    signals: list[TradeSignal] = []
    for row in rows:
        if not row.get("outcomeIsResolved") or not row.get("entryTriggered"):
            continue
        direction = str(row.get("direction", "")).upper()
        if direction not in {"LONG", "SHORT"}:
            continue
        entry = pd.Timestamp(row["entryTimestamp"], unit="ms", tz="UTC")
        exit_ts = row.get("exitTimestamp")
        exit_time = pd.Timestamp(exit_ts, unit="ms", tz="UTC") if exit_ts else None
        is_mr = "REVERSAL" in str(row.get("setupType", "")).upper()
        signals.append(TradeSignal(
            signal_id=str(row["signalId"]),
            engine_name="ChecklistTrigger",
            math_family=MathFamily.FAMILY_SMC,
            strategy_regime=StrategyRegime.MEAN_REVERSION if is_mr else StrategyRegime.TREND_MOMENTUM,
            symbol=str(row["symbol"]), direction=direction,
            entry_time=entry, exit_time=exit_time,
            entry_price=float(row.get("entryPrice") or row.get("plannedEntryPrice") or 0),
            sl_price=float(row.get("stopPrice") or 0),
            tp1_price=float(row.get("targetPrice") or 0),
            tp2_price=float(row.get("targetPrice") or 0),
            risk_r=1.0, raw_r_result=float(row.get("realizedR") or 0),
            sub_strategy=str(row.get("setupType") or row.get("poiType") or "SWING_BOS_CORE"),
            metadata={"source": "historical_ohlc_replay", "outcome": row.get("outcomeType"), "exit_reason": row.get("exitReason")},
        ))
    return signals


if __name__ == "__main__":
    signals = load_checklist_historical()
    net = sum(s.raw_r_result for s in signals)
    wins = sum(s.raw_r_result > 0 for s in signals)
    print(json.dumps({"engine": "ChecklistTrigger", "resolved_entries": len(signals), "wins": wins, "net_r": net, "source": str(DEFAULT_DATASET)}, ensure_ascii=False, indent=2))

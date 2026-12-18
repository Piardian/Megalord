"""Faz 3 - 12 Haftalik Golge / Paper Takip Cercevesi (30/70|Monthly & 50/50|Monthly)."""
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

SHADOW_LOG = Path(r"c:\Users\piard\Desktop\MegalordProject\data_cache\shadow_tracker_log.jsonl")


@dataclass
class ShadowRebalanceRecord:
    date_utc: str
    portfolio_id: str  # "30_70_Monthly" | "50_50_Monthly"
    w_rot_target: float
    w_car_target: float
    w_rot_drift: float
    w_car_drift: float
    rebalance_turnover: float
    expected_slippage_bps: float
    realized_slippage_bps: float
    cum_funding_pct: float
    cum_swap_pct: float
    idle_cash_pct: float
    daily_mtm_dd_pct: float
    alert_flags: list[str]


def evaluate_alerts(rec: ShadowRebalanceRecord) -> list[str]:
    flags = []
    if rec.realized_slippage_bps > 1.5 * rec.expected_slippage_bps:
        flags.append("SLIPPAGE_EXCEEDS_1.5X_MODEL")
    if rec.daily_mtm_dd_pct > 10.0:
        flags.append("MTM_DD_EXCEEDS_10PCT")
    if abs(rec.w_rot_drift - rec.w_rot_target) > 0.05:
        flags.append("BUDGET_DRIFT_EXCEEDS_5PCT")
    return flags


def log_shadow_snapshot(rec: ShadowRebalanceRecord) -> None:
    rec.alert_flags = evaluate_alerts(rec)
    SHADOW_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(SHADOW_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(rec)) + "\n")


if __name__ == "__main__":
    print("SHADOW_TRACKER_READY:", SHADOW_LOG)

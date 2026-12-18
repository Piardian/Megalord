"""Pure Megalord fixed trade-management rules, shared by live and replay.

Fixed Megalord Policy:
- Entry requires nearest liquidity pool (TP2) >= 2.0R.
- TP1 = exact 1.0R -> close 50% and move SL to Break-Even.
- TP2 = liquidity pool -> close 25%.
- Remaining 25% runner -> trailing stop via confirmed Swing Low (LONG) / Swing High (SHORT).
"""
from dataclasses import dataclass
import math
from typing import Any, Optional, Sequence

from megalord.live.structure_levels import find_swing_trailing_stop


@dataclass(frozen=True)
class ExecutionPlan:
    entry: float
    stop: float
    tp1: float
    tp2: float
    risk_distance: float


def execution_plan(engine, symbol, direction, entry, stop, tp1, tp2):
    stop = stop or 0.0
    fallback = 0.20 if "JPY" in symbol else 0.0020
    if stop <= 0:
        stop = entry - fallback if direction == "LONG" else entry + fallback
    risk = abs(entry - stop)
    if risk <= 0:
        risk = fallback
    # TP1 is always exact 1.0R (%50 partial TP + Break-Even)
    tp1 = stop_at_r(entry, risk, direction, 1.0)
    # TP2 is the liquidity pool target (must be >= 2.0R)
    second_distance = abs(tp2 - entry) if tp2 > 0 else 0.0
    if tp2 <= 0 or (second_distance < risk * 2.0 and not math.isclose(second_distance, risk * 2.0, rel_tol=1e-9, abs_tol=1e-9)):
        tp2 = stop_at_r(entry, risk, direction, 2.0)
    return ExecutionPlan(entry, stop, tp1, tp2, risk)


def stop_at_r(entry, risk_distance, direction, level):
    return round(entry + risk_distance * level * (1 if direction == "LONG" else -1), 5)


def protection_steps(
    entry,
    risk_distance,
    direction,
    mark,
    *,
    be_moved,
    trailing_level,
    candles: Optional[Sequence[Any]] = None,
    current_sl: float = 0.0,
    tp2_hit: bool = False,
    pivot_left: int = 2,
    pivot_right: int = 2,
):
    if risk_distance <= 0 or entry <= 0:
        return {}
    favorable = (mark - entry) * (1 if direction == "LONG" else -1)
    steps = {}
    # 1R'de %50 Kâr Al + Break-Even
    if favorable >= risk_distance * 1.00 and not be_moved:
        steps["EARLY_BE"] = stop_at_r(entry, risk_distance, direction, 0.05)
    # TP2 (Likidite Havuzu) sonrası kalan %25 için Swing Low / Swing High Trailing Stop
    if tp2_hit and candles:
        swing_sl = find_swing_trailing_stop(
            candles,
            direction,
            current_sl,
            mark,
            pivot_left=pivot_left,
            pivot_right=pivot_right,
        )
        if swing_sl is not None:
            steps["SWING_TRAIL"] = swing_sl
    return steps

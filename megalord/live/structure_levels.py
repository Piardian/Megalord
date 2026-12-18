"""Market-structure helpers for Liquidity Pool targeting and Swing High/Low trailing stops.

Pure, deterministic functions operating on OHLCV candle lists (oldest -> newest).
Used by both MT5 (Forex/Commodity/Index) and Binance Futures (Crypto) executors.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence


def _candle_hl(candle: Any) -> Optional[tuple[float, float]]:
    """Extract finite positive (high, low) from a dict, tuple, or numpy record."""
    try:
        if isinstance(candle, dict):
            h = float(candle["high"])
            l = float(candle["low"])
        elif hasattr(candle, "dtype") and getattr(candle.dtype, "names", None):
            h = float(candle["high"])
            l = float(candle["low"])
        elif hasattr(candle, "high") and hasattr(candle, "low"):
            h = float(candle.high)
            l = float(candle.low)
        else:
            return None
        if math.isfinite(h) and math.isfinite(l) and h > 0 and l > 0 and h >= l:
            return h, l
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return None


def extract_confirmed_swings(
    candles: Sequence[Any],
    *,
    pivot_left: int = 2,
    pivot_right: int = 2,
    drop_last_incomplete: bool = True,
) -> Dict[str, List[float]]:
    """Return confirmed swing highs and swing lows in chronological order (oldest -> newest).

    A bar at index `i` is:
    - a confirmed swing high if `high[i] >= high[j]` for all `j` in `[i - pivot_left, i + pivot_right]`
      and strictly greater than at least one neighbor on each side.
    - a confirmed swing low if `low[i] <= low[j]` for all `j` in `[i - pivot_left, i + pivot_right]`
      and strictly lower than at least one neighbor on each side.
    """
    pl = max(1, int(pivot_left))
    pr = max(1, int(pivot_right))
    raw = list(candles or [])
    if drop_last_incomplete and len(raw) > 1:
        raw = raw[:-1]

    hl_list: List[tuple[float, float]] = []
    for c in raw:
        parsed = _candle_hl(c)
        if parsed is not None:
            hl_list.append(parsed)

    n = len(hl_list)
    if n < pl + pr + 1:
        return {"swing_highs": [], "swing_lows": []}

    swing_highs: List[float] = []
    swing_lows: List[float] = []

    for i in range(pl, n - pr):
        hi, lo = hl_list[i]
        left_highs = [hl_list[j][0] for j in range(i - pl, i)]
        right_highs = [hl_list[j][0] for j in range(i + 1, i + pr + 1)]
        if hi >= max(left_highs) and hi >= max(right_highs) and (hi > min(left_highs) or hi > min(right_highs)):
            swing_highs.append(hi)

        left_lows = [hl_list[j][1] for j in range(i - pl, i)]
        right_lows = [hl_list[j][1] for j in range(i + 1, i + pr + 1)]
        if lo <= min(left_lows) and lo <= min(right_lows) and (lo < max(left_lows) or lo < max(right_lows)):
            swing_lows.append(lo)

    return {"swing_highs": swing_highs, "swing_lows": swing_lows}


def find_nearest_liquidity_pool(
    candles: Sequence[Any],
    direction: str,
    entry_price: float,
    risk_distance: float,
    *,
    pivot_left: int = 2,
    pivot_right: int = 2,
    min_noise_r: float = 0.25,
    drop_last_incomplete: bool = True,
) -> Optional[Dict[str, float]]:
    """Find the nearest opposing liquidity pool (confirmed swing high for LONG, swing low for SHORT).

    Pools within `min_noise_r * risk_distance` of entry are ignored as micro-noise.
    Returns `{"price": float, "rr": float}` or `None` if no structural pool exists ahead of price.
    """
    side = str(direction or "").upper()
    if side not in ("LONG", "BUY", "SHORT", "SELL"):
        return None
    is_long = side in ("LONG", "BUY")
    try:
        entry = float(entry_price)
        risk = float(risk_distance)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(entry) and entry > 0 and math.isfinite(risk) and risk > 0):
        return None

    swings = extract_confirmed_swings(
        candles,
        pivot_left=pivot_left,
        pivot_right=pivot_right,
        drop_last_incomplete=drop_last_incomplete,
    )
    min_dist = risk * max(0.0, float(min_noise_r))

    if is_long:
        candidates = [h for h in swings["swing_highs"] if (h - entry) > min_dist]
        if not candidates:
            return None
        nearest = min(candidates)
        rr = (nearest - entry) / risk
    else:
        candidates = [l for l in swings["swing_lows"] if (entry - l) > min_dist]
        if not candidates:
            return None
        nearest = max(candidates)
        rr = (entry - nearest) / risk

    return {"price": round(float(nearest), 8), "rr": round(float(rr), 4)}


def find_swing_trailing_stop(
    candles: Sequence[Any],
    direction: str,
    current_sl: float,
    current_price: float,
    *,
    pivot_left: int = 2,
    pivot_right: int = 2,
    buffer_price: float = 0.0,
    drop_last_incomplete: bool = True,
) -> Optional[float]:
    """Return a tighter trailing stop based on the latest confirmed Swing Low (LONG) or Swing High (SHORT).

    Never widens the stop and never places the stop across `current_price`.
    Returns `None` if no valid tightening swing level is available.
    """
    side = str(direction or "").upper()
    if side not in ("LONG", "BUY", "SHORT", "SELL"):
        return None
    is_long = side in ("LONG", "BUY")
    try:
        cur_sl = float(current_sl or 0.0)
        cur_px = float(current_price or 0.0)
        buf = max(0.0, float(buffer_price or 0.0))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(cur_px) and cur_px > 0):
        return None

    swings = extract_confirmed_swings(
        candles,
        pivot_left=pivot_left,
        pivot_right=pivot_right,
        drop_last_incomplete=drop_last_incomplete,
    )

    if is_long:
        for swing_low in reversed(swings["swing_lows"]):
            cand_sl = swing_low - buf
            if cand_sl <= 0 or cand_sl >= cur_px:
                continue
            if cur_sl <= 0 or cand_sl > cur_sl:
                return round(float(cand_sl), 8)
            break
    else:
        for swing_high in reversed(swings["swing_highs"]):
            cand_sl = swing_high + buf
            if cand_sl <= cur_px:
                continue
            if cur_sl <= 0 or cand_sl < cur_sl:
                return round(float(cand_sl), 8)
            break

    return None

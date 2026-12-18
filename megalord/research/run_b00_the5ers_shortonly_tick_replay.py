"""Isolated Begonya00 SHORT_ONLY replay on The5ers historical MT5 quotes.

Research only: this script reads market history/deal charges, never sends orders.
It re-generates signal bars, shifts execution to the bar close, applies the
causal D1 macro filter, then models exits against historical bid/ask ticks.
"""
from __future__ import annotations

import copy
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from megalord.run_2025_quarterly_backtest import HistoricalEngineSignalGenerator
from megalord.simulator.master_engine import MegalordSimulator
from megalord.types import MathFamily, StrategyRegime, TradeSignal

TERMINAL = r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe"
WINDOWS = (
    ("development_march", datetime(2025, 3, 1, tzinfo=timezone.utc), datetime(2025, 4, 1, tzinfo=timezone.utc)),
    ("development_july", datetime(2025, 7, 1, tzinfo=timezone.utc), datetime(2025, 8, 1, tzinfo=timezone.utc)),
    ("holdout_november", datetime(2025, 11, 1, tzinfo=timezone.utc), datetime(2025, 12, 1, tzinfo=timezone.utc)),
)
RISK_USD = 100.0  # Fixed 1R on a $10,000 reference account.
CRYPTO_RATE_PER_SIDE = 0.0003  # Observed in this The5ers demo account's 2026 deal ledger.
METAL_RATE_PER_SIDE = 0.00001  # Observed in this The5ers demo account's 2026 deal ledger.
MAJOR_FX = {"EURUSD", "GBPUSD", "USDJPY"}
FX_CURRENCIES = {"USD", "JPY", "CHF", "CAD", "GBP", "EUR", "NZD", "AUD"}
MAJOR_SPREAD_FLOORS_PIPS = {"low": 0.2, "base": 0.55, "stress": 0.9}


def _utc_index(rates: np.ndarray) -> pd.DataFrame:
    frame = pd.DataFrame(rates)
    frame["time"] = pd.to_datetime(frame["time"], unit="s", utc=True)
    return frame.set_index("time").sort_index()


def _load_bias_frames(symbols: set[str]) -> dict[str, pd.DataFrame]:
    frames = {}
    for symbol in sorted(symbols):
        rates = mt5.copy_rates_range(symbol, mt5.TIMEFRAME_D1, datetime(2024, 1, 1), datetime(2026, 1, 1))
        if rates is None or len(rates) == 0:
            continue
        frame = _utc_index(rates)
        frame["ema20"] = frame["close"].ewm(span=20, adjust=False).mean()
        frame["ema50"] = frame["close"].ewm(span=50, adjust=False).mean()
        frames[symbol] = frame
    return frames


def _bias(frames: dict[str, pd.DataFrame], symbol: str, decision_time: pd.Timestamp) -> str:
    frame = frames.get(symbol.upper())
    if frame is None:
        return "NATURAL_BAND"
    prior = frame.loc[: decision_time - pd.Timedelta(days=1)]
    if len(prior) < 50:
        return "NATURAL_BAND"
    row = prior.iloc[-1]
    if row["close"] > row["ema20"] > row["ema50"]:
        return "LONG_ONLY"
    if row["close"] < row["ema20"] < row["ema50"]:
        return "SHORT_ONLY"
    return "NATURAL_BAND"


def _generate_window(start: datetime, end: datetime) -> list:
    gen = HistoricalEngineSignalGenerator(start, end)
    return [s for s in gen.generate_signals() if s.engine_name == "Begonya00" and start <= s.entry_time < end]


def _tick_windows(signals: list) -> dict[tuple[str, str], np.ndarray]:
    ranges: dict[tuple[str, str], list[datetime]] = defaultdict(list)
    for signal in signals:
        fill_time = signal.entry_time.to_pydatetime()
        day = fill_time.date().isoformat()
        ranges[(signal.symbol, day)].extend((fill_time - timedelta(seconds=2), fill_time + timedelta(hours=4, minutes=1)))
    arrays = {}
    for (symbol, day), bounds in sorted(ranges.items()):
        start, end = min(bounds), max(bounds)
        ticks = mt5.copy_ticks_range(symbol, start, end, mt5.COPY_TICKS_ALL)
        if ticks is None:
            arrays[(symbol, day)] = np.empty(0, dtype=[])
            continue
        arrays[(symbol, day)] = ticks
    return arrays


def _m15_windows(signals: list) -> dict[str, np.ndarray]:
    spans: dict[str, list[datetime]] = defaultdict(list)
    for signal in signals:
        fill_time = signal.entry_time.to_pydatetime()
        spans[signal.symbol].extend((fill_time - timedelta(minutes=15), fill_time + timedelta(hours=4, minutes=16)))
    arrays = {}
    for symbol, bounds in sorted(spans.items()):
        rates = mt5.copy_rates_range(symbol, mt5.TIMEFRAME_M15, min(bounds), max(bounds))
        arrays[symbol] = np.empty(0, dtype=[]) if rates is None else rates
    return arrays


def _quote_arrays(ticks: np.ndarray, symbol: str, spread_floor_price: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if ticks is None or len(ticks) == 0:
        return np.empty(0, dtype=np.int64), np.empty(0), np.empty(0)
    valid = (ticks["bid"] > 0) & (ticks["ask"] > 0)
    ticks = ticks[valid]
    if len(ticks) == 0:
        return np.empty(0, dtype=np.int64), np.empty(0), np.empty(0)
    bid = ticks["bid"].astype(float)
    spread = np.maximum(ticks["ask"].astype(float) - bid, spread_floor_price)
    ask = bid + spread
    return ticks["time_msc"].astype(np.int64), bid, ask


def _spread_floor(symbol: str, spread_case: str, info) -> float:
    point = float(info.point or 0.0)
    digits = int(info.digits)
    if symbol in MAJOR_FX:
        pip = point * (10.0 if digits in (3, 5) else 1.0)
        return MAJOR_SPREAD_FLOORS_PIPS[spread_case] * pip
    # Preserve measured non-major bid/ask where present. For a missing quote side,
    # use current MT5 spread only as a floor; it is not mislabeled as 2025 history.
    return max(0.0, float(info.spread or 0) * point)


def _quote_to_usd(frames: dict[str, pd.DataFrame], quote_ccy: str, when: pd.Timestamp) -> float:
    if quote_ccy == "USD":
        return 1.0
    pair = {"JPY": "USDJPY", "CHF": "USDCHF", "CAD": "USDCAD"}.get(quote_ccy)
    if pair:
        frame = frames.get(pair)
        if frame is None:
            raise ValueError(f"Missing conversion history: {pair}")
        prior = frame.loc[: when - pd.Timedelta(days=1)]
        if prior.empty:
            raise ValueError(f"Missing causal conversion rate: {pair} {when}")
        return 1.0 / float(prior.iloc[-1]["close"])
    pair = {"EUR": "EURUSD", "GBP": "GBPUSD"}.get(quote_ccy)
    if pair:
        frame = frames.get(pair)
        if frame is None:
            raise ValueError(f"Missing conversion history: {pair}")
        prior = frame.loc[: when - pd.Timedelta(days=1)]
        if prior.empty:
            raise ValueError(f"Missing causal conversion rate: {pair} {when}")
        return float(prior.iloc[-1]["close"])
    raise ValueError(f"Unpriced quote currency: {quote_ccy}")


def _commission_per_lot(symbol: str, entry: float, contract: float) -> float:
    # Forex actual/demo ledger and current official The5ers fee: $4 round trip/lot.
    if len(symbol) == 6 and symbol[:3] in FX_CURRENCIES and symbol[3:] in FX_CURRENCIES:
        return 4.0
    if symbol in {"BTCUSD", "ETHUSD", "SOLUSD"}:
        return CRYPTO_RATE_PER_SIDE * entry * contract * 2.0
    if symbol == "NAS100":
        return 0.0
    if symbol in {"XAUUSD", "XAGUSD", "XPDUSD", "XPTUSD"}:
        return METAL_RATE_PER_SIDE * entry * contract * 2.0
    raise ValueError(f"No verified fee model for {symbol}")


def _the5ers_utc_offset(when: pd.Timestamp) -> int:
    year = when.year
    march_last = max(d for d in range(25, 32) if datetime(year, 3, d).weekday() == 6)
    october_last = max(d for d in range(25, 32) if datetime(year, 10, d).weekday() == 6)
    dst_start = pd.Timestamp(datetime(year, 3, march_last, 1), tz="UTC")
    dst_end = pd.Timestamp(datetime(year, 10, october_last, 1), tz="UTC")
    return 3 if dst_start <= when < dst_end else 2


def _simulate_signal(signal, ticks: np.ndarray, m15_rates: np.ndarray, frames: dict[str, pd.DataFrame], spread_case: str) -> dict:
    info = mt5.symbol_info(signal.symbol)
    if info is None:
        raise ValueError(f"Missing MT5 contract spec: {signal.symbol}")
    spread_floor = _spread_floor(signal.symbol, spread_case, info)
    fill_time = pd.Timestamp(signal.entry_time).tz_convert("UTC")
    fill_ms = int(fill_time.timestamp() * 1000)
    end_ms = int((fill_time + pd.Timedelta(hours=4)).timestamp() * 1000)
    planned_entry = float(signal.entry_price)
    risk = abs(float(signal.tp1_price) - planned_entry)
    if risk <= 0:
        raise ValueError(f"Invalid 1R distance: {signal.signal_id}")
    stop = planned_entry + risk
    tp1 = planned_entry - risk
    tp2 = planned_entry - 2.0 * risk
    tick_fallback = False
    source = "historical bid/ask ticks"
    if ticks is not None and len(ticks):
        ms, bids, asks = _quote_arrays(ticks, signal.symbol, spread_floor)
        left = int(np.searchsorted(ms, fill_ms, side="left"))
        right = int(np.searchsorted(ms, end_ms, side="right"))
        if left < right:
            entry = float(bids[left])  # SHORT enters at broker bid.
            points = [(int(ms[i]), float(bids[i]), float(asks[i]), float(asks[i]), float(asks[i]), float(asks[i])) for i in range(left, right)]
        else:
            tick_fallback = True
    else:
        tick_fallback = True

    if tick_fallback:
        source = "The5ers historical M15 bid OHLC + recorded M15 spread; conservative intrabar ordering"
        if m15_rates is None or len(m15_rates) == 0:
            raise ValueError(f"No historical ticks or M15 quotes: {signal.signal_id}")
        bars = m15_rates[(m15_rates["time"] * 1000 >= fill_ms) & (m15_rates["time"] * 1000 <= end_ms)]
        if len(bars) == 0 or int(bars[0]["time"] * 1000) > fill_ms:
            raise ValueError(f"No M15 broker bar at entry: {signal.signal_id}")
        point = float(info.point)
        spread_pts = bars[0]["spread"]
        if spread_pts <= 0:
            spread_pts = spread_floor / point if point else 0
        spread0 = max(spread_floor, float(spread_pts) * point)
        entry = float(bars[0]["open"])
        points = []
        for bar in bars:
            spread_pts = bar["spread"]
            if spread_pts <= 0:
                spread_pts = spread_floor / point if point else 0
            bar_spread = max(spread_floor, float(spread_pts) * point)
            points.append((
                int(bar["time"] * 1000),
                float(bar["open"]),
                float(bar["close"]),
                float(bar["high"] + bar_spread),  # adverse ask high for a short
                float(bar["low"] + bar_spread),   # favorable ask low for a short
                float(bar["close"] + bar_spread),
            ))
        if not points:
            raise ValueError(f"No M15 broker bars during trade: {signal.signal_id}")

    hit_tp1 = False
    gross_r = 0.0
    exit_time = None
    reason = "TIME_EXIT_4H"
    for i, (point_ms, _bid_open, bid_close, ask_high, ask_low, ask_close) in enumerate(points):
        if not hit_tp1:
            if ask_high >= stop and ask_low <= tp1:
                gross_r = (entry - stop) / risk
                exit_time = pd.Timestamp(point_ms, unit="ms", tz="UTC")
                reason = "STOP_TP1_SAME_BAR_CONSERVATIVE_STOP_FIRST"
                break
            if ask_high >= stop:
                gross_r = (entry - max(stop, ask_high)) / risk if source.startswith("historical bid/ask ticks") else (entry - stop) / risk
                exit_time = pd.Timestamp(point_ms, unit="ms", tz="UTC")
                reason = "STOP"
                break
            if ask_low <= tp1:
                gross_r = 0.5 * (entry - tp1) / risk
                hit_tp1 = True
                continue
        else:
            if ask_high >= planned_entry and ask_low <= tp2:
                gross_r += 0.5 * (entry - planned_entry) / risk
                exit_time = pd.Timestamp(point_ms, unit="ms", tz="UTC")
                reason = "BE_TP2_SAME_BAR_CONSERVATIVE_BE_FIRST"
                break
            if ask_high >= planned_entry:
                gross_r += 0.5 * (entry - max(planned_entry, ask_high)) / risk if source.startswith("historical bid/ask ticks") else 0.5 * (entry - planned_entry) / risk
                exit_time = pd.Timestamp(point_ms, unit="ms", tz="UTC")
                reason = "BREAK_EVEN_STOP"
                break
            if ask_low <= tp2:
                gross_r += 0.5 * (entry - tp2) / risk
                exit_time = pd.Timestamp(point_ms, unit="ms", tz="UTC")
                reason = "TP2"
                break
    if exit_time is None:
        point_ms, _bid_open, bid_close, ask_high, ask_low, ask_close = points[-1]
        if end_ms - point_ms > 16 * 60_000:
            raise ValueError(f"No quote near 4h time exit: {signal.signal_id}")
        ask = float(ask_close)
        if hit_tp1:
            gross_r += 0.5 * (entry - ask) / risk
        else:
            gross_r = (entry - ask) / risk
        exit_time = pd.Timestamp(point_ms, unit="ms", tz="UTC")

    quote_ccy = "USD" if signal.symbol == "NAS100" else (signal.symbol[-3:] if len(signal.symbol) == 6 else "USD")
    conv = _quote_to_usd(frames, quote_ccy, fill_time)
    contract = float(info.trade_contract_size)
    risk_usd_per_lot = risk * contract * conv
    lot_per_r = RISK_USD / risk_usd_per_lot
    commission_r = (_commission_per_lot(signal.symbol, planned_entry, contract) * lot_per_r) / RISK_USD
    net_r = gross_r - commission_r
    entry_server_time = fill_time + pd.Timedelta(hours=_the5ers_utc_offset(fill_time))
    exit_server_time = exit_time + pd.Timedelta(hours=_the5ers_utc_offset(exit_time))
    rollover_crossed = entry_server_time.date() != exit_server_time.date()
    return {
        "signal_id": signal.signal_id,
        "symbol": signal.symbol,
        "entry_time_utc": fill_time.isoformat(),
        "exit_time_utc": exit_time.isoformat(),
        "entry_bid": entry,
        "planned_entry": planned_entry,
        "initial_risk_distance": risk,
        "exit_reason": reason,
        "quote_source": source,
        "gross_r_after_bid_ask": gross_r,
        "commission_r": commission_r,
        "net_r_before_risk_allocation": net_r,
        "server_day_rollover_crossed": rollover_crossed,
        "risk_1pct_lots_unrounded": lot_per_r,
        "spread_floor_price": spread_floor,
    }, exit_time, net_r


def main() -> int:
    if not mt5.initialize(path=TERMINAL, timeout=10_000):
        raise RuntimeError(f"The5ers terminal init failed: {mt5.last_error()}")
    account = mt5.account_info()
    if account is None or account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        mt5.shutdown()
        raise RuntimeError("Read-only replay requires the verified The5ers demo terminal")
    if account.server != "FivePercentOnline-Real":
        mt5.shutdown()
        raise RuntimeError(f"Unexpected MT5 server: {account.server}")

    raw_by_window = {name: _generate_window(start, end) for name, start, end in WINDOWS}
    all_signals = [s for group in raw_by_window.values() for s in group]
    bias_frames = _load_bias_frames({s.symbol for s in all_signals})
    chosen: dict[str, list] = {}
    for name, group in raw_by_window.items():
        kept = []
        for signal in group:
            # MT5 M15 timestamps identify bar open. Close signal becomes actionable 15m later.
            signal.entry_time += pd.Timedelta(minutes=15)
            if signal.direction == "SHORT" and _bias(bias_frames, signal.symbol, signal.entry_time) == "SHORT_ONLY":
                kept.append(signal)
        chosen[name] = kept
    flat = [s for group in chosen.values() for s in group]
    tick_cache = _tick_windows(flat)
    m15_cache = _m15_windows(flat)

    report = {
        "scope": "Begonya00 isolated engine; causal D1 SHORT_ONLY; current Megalord arbiter/firewall; The5ers historical MT5 bid/ask ticks",
        "account_mode": "DEMO",
        "server": account.server,
        "orders_sent": False,
        "capital_usd": 10_000,
        "base_risk_usd": RISK_USD,
        "source_windows": [x[0] for x in WINDOWS],
        "cost_method": {
            "fill": "first historical tick after completed M15 bar",
            "exit": "bid/ask tick replay, 50% at TP1, remaining to BE/TP2; explicit 4h time close",
            "forex_commission": "$4/lot round trip (current public rate and demo-deal ledger)",
            "crypto_commission": "0.03% per side, inferred from same demo account's 2026 deal history; 2025 historical rate unverified",
            "index_commission": "$0 per current public The5ers schedule",
            "major_spread_scenarios_pips": MAJOR_SPREAD_FLOORS_PIPS,
            "slippage": "tick path uses observed quotes; M15 fallback fills stop at its level with no gap slippage",
            "swap": "not included; any trade crossing The5ers server midnight remains pre-carry only",
            "lot_rounding": "not applied; continuous position size at $100 base risk",
        },
        "spread_scenarios": {},
    }

    for case in MAJOR_SPREAD_FLOORS_PIPS:
        case_report = {}
        for name, signals in chosen.items():
            priced = []
            errors = []
            sim_signals = []
            for signal in signals:
                day = signal.entry_time.date().isoformat()
                ticks = tick_cache.get((signal.symbol, day))
                try:
                    row, exit_time, net_r = _simulate_signal(signal, ticks, m15_cache.get(signal.symbol), bias_frames, case)
                    priced.append(row)
                    clone = copy.deepcopy(signal)
                    clone.exit_time = exit_time
                    clone.raw_r_result = net_r
                    sim_signals.append(clone)
                except Exception as exc:
                    errors.append({"signal_id": signal.signal_id, "error": str(exc)})
            result = MegalordSimulator().run_orchestration(
                sim_signals,
                macro_gate_provider=lambda t, s: _bias(bias_frames, s, t),
            )
            case_report[name] = {
                "candidate_signals": len(signals),
                "priced_signals": len(priced),
                "unpriced_signals": errors,
                "accepted_after_current_gates": result["realized_trades_count"],
                "accepted_signal_ids": [t["signal_id"] for t in result["executed_trades"] if t["exit_time"] is not None],
                "accepted_allocations": {t["signal_id"]: t["risk_r"] for t in result["executed_trades"] if t["exit_time"] is not None},
                "net_r": result["net_r"] if not errors else None,
                "net_usd_at_10k_1pct_risk": round(result["net_r"] * RISK_USD, 2) if not errors else None,
                "profit_factor": result["profit_factor"] if not errors else None,
                "max_drawdown_r": result["max_drawdown_r"] if not errors else None,
                "accepted_commission_usd": round(sum(
                    row["commission_r"] * RISK_USD * next((t["risk_r"] for t in result["executed_trades"] if t["signal_id"] == row["signal_id"]), 0.0)
                    for row in priced
                ), 2) if not errors else None,
                "accepted_carry_unpriced_signal_ids": [sid for sid in result["realized_signal_ids"]
                                                        if next((row["server_day_rollover_crossed"] for row in priced if row["signal_id"] == sid), False)],
                "trades": priced,
            }
        report["spread_scenarios"][case] = case_report

    # Research-only follow-up selected from the two development months: USDCHF
    # was the only symbol with at least three accepted trades and positive net R
    # in both. November is included as already-inspected exploratory evidence,
    # not as an untouched holdout.
    report["usdchf_only_research_arm"] = {"selection_basis": "USDCHF had >=3 accepted trades and positive base-scenario net R in both development months.",
                                          "november_is_untouched_holdout": False,
                                          "spread_scenarios": {}}
    for case, windows in report["spread_scenarios"].items():
        arm_windows = {}
        for name, window in windows.items():
            by_id = {row["signal_id"]: row for row in window["trades"]}
            usd_rows = [row for row in window["trades"] if row["symbol"] == "USDCHF"]
            signals = []
            for row in usd_rows:
                entry = float(row["planned_entry"])
                risk = float(row["initial_risk_distance"])
                signals.append(TradeSignal(
                    signal_id=row["signal_id"], engine_name="Begonya00",
                    math_family=MathFamily.FAMILY_SMC,
                    strategy_regime=StrategyRegime.TREND_MOMENTUM,
                    symbol="USDCHF", direction="SHORT",
                    entry_time=pd.Timestamp(row["entry_time_utc"]),
                    exit_time=pd.Timestamp(row["exit_time_utc"]),
                    entry_price=entry, sl_price=entry + risk,
                    tp1_price=entry - risk, tp2_price=entry - 2.0 * risk,
                    risk_r=1.0, raw_r_result=float(row["net_r_before_risk_allocation"]),
                    sub_strategy="SFP_PDH_Sweep",
                ))
            result = MegalordSimulator().run_orchestration(
                signals, macro_gate_provider=lambda t, s: "SHORT_ONLY"
            )
            arm_windows[name] = {
                "priced_candidate_signals": len(usd_rows),
                "accepted_after_current_gates": result["realized_trades_count"],
                "accepted_signal_ids": result["realized_signal_ids"],
                "net_r_before_carry": result["net_r"],
                "pnl_usd_at_10k_1pct_base_risk_before_carry": round(result["net_r"] * RISK_USD, 2),
                "profit_factor": result["profit_factor"],
                "max_drawdown_r": result["max_drawdown_r"],
            }
        report["usdchf_only_research_arm"]["spread_scenarios"][case] = arm_windows

    report["result_pnl_scope"] = "Historical The5ers DEMO quote replay, after spread+commission, before swap and any M15-fallback stop-gap slippage; no compounding; 1R = $100. Not realized broker cash."

    out = ROOT / "backtests" / "2026-12-04-b00-the5ers-shortonly-tick-replay.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({case: {name: {k: v for k, v in row.items() if k not in {"trades", "unpriced_signals", "accepted_signal_ids", "accepted_allocations"}}
                              for name, row in windows.items()}
                      for case, windows in report["spread_scenarios"].items()}, indent=2))
    print("usdchf_only_research_arm", json.dumps(report["usdchf_only_research_arm"], ensure_ascii=False))
    print("report", out)
    mt5.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

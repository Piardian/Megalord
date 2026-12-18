"""Verification suite for Megalord's fixed trade & risk management policy:
1. Non-Binance trades: fixed 1.0% equity risk per trade.
2. Binance trades: fixed $5.0 risk per trade.
3. Nearest liquidity pool determines TP2; reject if nearest liquidity pool < 2.0R.
4. TP1 at 1.0R: close 50% and move SL to Break-Even.
5. TP2 at liquidity pool: close 25%.
6. Remaining 25% runner: trailing stop based on confirmed Swing Low (LONG) / Swing High (SHORT).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from megalord.filters.signal_quality_filter import SignalQualityFilter
from megalord.live.binance_executor import MegalordBinanceExecutor
from megalord.live.mt5_executor import MegalordMT5Executor
from megalord.live.position_policy import execution_plan
from megalord.live.structure_levels import (
    extract_confirmed_swings,
    find_nearest_liquidity_pool,
    find_swing_trailing_stop,
)
from megalord.types import MathFamily, StrategyRegime, TradeSignal


def _load_real_config() -> dict:
    cfg_path = Path(r"C:\Users\piard\Desktop\MegalordProject\config\megalord_config.json")
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def test_config_enforces_fixed_trade_management_policy():
    cfg = _load_real_config()
    assert cfg["risk_sizing"]["base_risk_pct"] == 1.0
    assert cfg["risk_sizing"]["fixed_risk_per_trade"] is True
    assert cfg["binance_execution"]["fixed_risk_usd"] == 5.0
    assert cfg["binance_execution"]["min_risk_usd"] == 5.0
    assert cfg["binance_execution"]["max_risk_usd"] == 5.0
    assert cfg["signal_quality_filter"]["min_tp2_rr"] == 2.0
    assert cfg["signal_quality_filter"]["require_tp2"] is True

    tm = cfg["trade_management"]
    assert tm["fixed_risk_mt5_pct"] == 1.0
    assert tm["fixed_risk_binance_usd"] == 5.0
    assert tm["min_liquidity_pool_rr"] == 2.0
    assert tm["tp1_rr"] == 1.0
    assert tm["tp1_close_pct"] == 0.50
    assert tm["tp2_close_pct"] == 0.25
    assert tm["runner_pct"] == 0.25
    assert tm["move_to_be_after_tp1"] is True
    assert tm["trailing_mode"] == "swing_hl"

    alloc = cfg["allocator"]
    for eng in ("Begonya00", "ChecklistTrigger", "Reading", "Pragma", "Trawma", "Stigma"):
        assert alloc["base_engine_weights"][eng] == 1.0
    assert alloc["orthogonal_confluence_multiplier"] == 1.0
    assert alloc["begonya00_aplus_multiplier"] == 1.0
    assert alloc["consecutive_loss_cooldown_multiplier"] == 1.0


def test_nearest_liquidity_pool_detection_and_2r_gate():
    # Entry = 100, SL = 95 -> 1R = 5.0, 2R = 110.0
    # Construct candles with a confirmed swing high at 108.0 (1.6R < 2.0R) and another at 115.0 (3.0R)
    candles_too_close = [
        {"high": 102, "low": 98},
        {"high": 105, "low": 99},
        {"high": 108, "low": 101},  # confirmed swing high at 108 (1.6R)
        {"high": 104, "low": 100},
        {"high": 103, "low": 99},
        {"high": 115, "low": 102},  # confirmed swing high at 115 (3.0R)
        {"high": 106, "low": 100},
        {"high": 101, "low": 99},
        {"high": 100.5, "low": 99.5},  # incomplete last bar (dropped)
    ]
    pool_close = find_nearest_liquidity_pool(candles_too_close, "LONG", entry_price=100.0, risk_distance=5.0)
    assert pool_close is not None
    assert pool_close["price"] == pytest.approx(108.0)
    assert pool_close["rr"] == pytest.approx(1.6)

    sqf = SignalQualityFilter(_load_real_config()["signal_quality_filter"])
    now = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
    sig_close = TradeSignal(
        signal_id="LP_CLOSE",
        engine_name="Begonya00",
        math_family=MathFamily.FAMILY_SMC,
        strategy_regime=StrategyRegime.TREND_MOMENTUM,
        symbol="EURUSD",
        direction="LONG",
        entry_time=now,
        exit_time=None,
        entry_price=100.0,
        sl_price=95.0,
        tp1_price=105.0,
        tp2_price=115.0,
        metadata={
            "quality_context": "live",
            "current_price": 100.0,
            "spread_price": 0.05,
            "nearest_liquidity_pool": pool_close["price"],
            "liquidity_pool_rr": pool_close["rr"],
        },
    )
    res_close = sqf.evaluate(sig_close, now_utc=now)
    assert res_close.allowed is False
    assert res_close.action == "QUALITY_LIQUIDITY_POOL_BELOW_2R"

    # When nearest liquidity pool is >= 2.0R (e.g. 112.0 = 2.4R), entry is allowed
    candles_valid = [
        {"high": 102, "low": 98},
        {"high": 106, "low": 99},
        {"high": 112, "low": 101},  # confirmed swing high at 112 (2.4R)
        {"high": 105, "low": 100},
        {"high": 103, "low": 99},
        {"high": 100.5, "low": 99.5},  # incomplete last bar
    ]
    pool_ok = find_nearest_liquidity_pool(candles_valid, "LONG", entry_price=100.0, risk_distance=5.0)
    assert pool_ok is not None
    assert pool_ok["price"] == pytest.approx(112.0)
    assert pool_ok["rr"] == pytest.approx(2.4)

    sig_ok = TradeSignal(
        signal_id="LP_OK",
        engine_name="Begonya00",
        math_family=MathFamily.FAMILY_SMC,
        strategy_regime=StrategyRegime.TREND_MOMENTUM,
        symbol="EURUSD",
        direction="LONG",
        entry_time=now,
        exit_time=None,
        entry_price=100.0,
        sl_price=95.0,
        tp1_price=105.0,
        tp2_price=pool_ok["price"],
        metadata={
            "quality_context": "live",
            "current_price": 100.0,
            "spread_price": 0.05,
            "nearest_liquidity_pool": pool_ok["price"],
            "liquidity_pool_rr": pool_ok["rr"],
        },
    )
    res_ok = sqf.evaluate(sig_ok, now_utc=now)
    assert res_ok.allowed is True


def test_execution_plan_sets_exact_1r_tp1_and_preserves_liquidity_pool_tp2():
    p_long = execution_plan("Pragma", "EURUSD", "LONG", 1.1000, 1.0900, 1.1190, 1.1275)
    assert p_long.tp1 == pytest.approx(1.1100)  # Exact 1.0R
    assert p_long.tp2 == pytest.approx(1.1275)  # Preserved liquidity pool (>= 2.0R)

    p_short = execution_plan("Begonya00", "EURUSD", "SHORT", 1.1000, 1.1100, 1.0850, 1.0720)
    assert p_short.tp1 == pytest.approx(1.0900)  # Exact 1.0R
    assert p_short.tp2 == pytest.approx(1.0720)  # Preserved liquidity pool (>= 2.0R)


def test_swing_high_low_trailing_stop_long_and_short():
    # LONG: confirmed swing low at 108.0 should tighten SL from BE (100.1) to 108.0
    candles_long = [
        {"high": 110, "low": 106},
        {"high": 111, "low": 105},
        {"high": 112, "low": 104},  # older swing low = 104
        {"high": 113, "low": 109.5},
        {"high": 114, "low": 109.0},
        {"high": 113, "low": 108.0},  # latest confirmed swing low = 108
        {"high": 115, "low": 110.0},
        {"high": 116, "low": 111.0},
        {"high": 117, "low": 112.0},  # incomplete bar (dropped)
    ]
    sl_long = find_swing_trailing_stop(candles_long, "LONG", current_sl=100.1, current_price=116.5)
    assert sl_long == pytest.approx(108.0)

    # Never widens SL if already tighter than latest swing low
    sl_long_no_widen = find_swing_trailing_stop(candles_long, "LONG", current_sl=109.0, current_price=116.5)
    assert sl_long_no_widen is None

    # SHORT: confirmed swing high at 92.0 should tighten SL from BE (99.9) to 92.0
    candles_short = [
        {"high": 98, "low": 94},
        {"high": 97, "low": 93},
        {"high": 99, "low": 95},  # older swing high = 99
        {"high": 90.5, "low": 88},
        {"high": 91.0, "low": 88},
        {"high": 92.0, "low": 89},  # latest confirmed swing high = 92
        {"high": 90.0, "low": 86},
        {"high": 88.0, "low": 85},
        {"high": 87.0, "low": 84},  # incomplete bar (dropped)
    ]
    sl_short = find_swing_trailing_stop(candles_short, "SHORT", current_sl=99.9, current_price=85.5)
    assert sl_short == pytest.approx(92.0)

    # Never widens SL for SHORT
    sl_short_no_widen = find_swing_trailing_stop(candles_short, "SHORT", current_sl=91.0, current_price=85.5)
    assert sl_short_no_widen is None


def test_binance_fixed_5_usd_risk_and_swing_trailing_lifecycle(tmp_path):
    class _FakeBinanceClient:
        def __init__(self):
            self.live_trading = True
            self.notifier = None
            self.symbol_filters = {
                "LTCUSDT": {"tick_size": 0.01, "step_size": 0.001, "min_qty": 0.001, "min_notional": 5.0}
            }
            self.positions = {"LTCUSDT": {"amt": 4.0, "mark_price": 100.0, "entry_price": 100.0}}
            self.orders_posted = []
            self.sl_updates = []
            self.klines = []

        def is_configured(self):
            return True

        def map_symbol(self, _raw):
            return ("LTCUSDT", 1.0)

        def get_account_balance(self, require_fresh=True):
            return {"valid": True, "available_usdt": 100.0, "total_wallet_balance": 100.0}

        def get_max_leverage(self, _sym):
            return 20

        def get_positions_detailed(self):
            return self.positions

        def has_active_stop_loss(self, _sym):
            return True

        def format_price(self, _sym, px):
            return round(px, 2)

        def format_quantity(self, _sym, qty):
            return round(qty, 3)

        def _api_qty(self, _sym, qty):
            return f"{round(qty, 3):.3f}"

        def _api_price(self, _sym, px):
            return f"{round(px, 2):.2f}"

        def _place_stop_loss_algo(self, sym, side, trig, client_algo_id=None):
            self.sl_updates.append((sym, side, trig))
            return {"algoId": 100 + len(self.sl_updates)}

        def _is_algo_ok(self, resp):
            return isinstance(resp, dict) and "algoId" in resp

        def _cancel_algo_order(self, _sym, _aid):
            return True

        def _request(self, method, endpoint, params=None, signed=False):
            if endpoint == "/fapi/v1/klines":
                return self.klines
            self.orders_posted.append((method, endpoint, params))
            if endpoint == "/fapi/v1/order":
                return {"orderId": 500 + len(self.orders_posted)}
            return {}

    fake_client = _FakeBinanceClient()
    ex = MegalordBinanceExecutor(config=_load_real_config(), client=fake_client, state_path=tmp_path / "bpos.json")

    # Fixed $5 risk regardless of risk_mult (0.5 vs 1.5)
    s_low = ex.calculate_position_sizing(fake_client, "LTCUSDT", entry=100.0, stop_loss=95.0, risk_mult=0.5)
    s_high = ex.calculate_position_sizing(fake_client, "LTCUSDT", entry=100.0, stop_loss=95.0, risk_mult=1.5)
    assert s_low["valid"] and s_high["valid"]
    assert s_low["quantity"] == pytest.approx(s_high["quantity"])
    assert s_low["risk_usd"] <= 5.0
    assert s_low["risk_usd"] >= 4.8

    # Lifecycle: TP1 (1R=105) -> 50% + BE -> TP2 (LP=112) -> 25% -> remaining 25% trails confirmed Swing Low (109.0)
    ex.positions["T1"] = {
        "trade_id": "T1",
        "raw_symbol": "LTCUSD",
        "binance_symbol": "LTCUSDT",
        "price_scale": 1.0,
        "direction": "LONG",
        "entry_side": "BUY",
        "exit_side": "SELL",
        "entry_price": 100.0,
        "initial_sl": 95.0,
        "current_sl": 95.0,
        "tp1_price": 105.0,
        "tp2_price": 112.0,
        "initial_qty": 4.0,
        "risk_usd": 5.0,
        "tp1_order_id": 11,
        "tp1_hit": False,
        "tp2_hit": False,
        "trailing_level": 0.0,
        "peak_price": 100.0,
        "status": "OPEN",
    }
    daemon_pos = {"signal_id": "T1", "symbol": "LTCUSD", "direction": "LONG"}

    # 1R hit -> BE moved & TP2 staged for 25% (1.0 qty)
    fake_client.positions["LTCUSDT"] = {"amt": 2.0, "mark_price": 105.2, "entry_price": 100.0}
    res1 = ex.manage_open_position(daemon_pos)
    assert res1["tp1_hit"] is True and res1["be_moved"] is True
    assert fake_client.sl_updates[-1][2] == pytest.approx(100.1)

    # TP2 (112.0) hit + confirmed Swing Low at 109.0 -> remaining 25% trails to 109.0
    fake_client.klines = [
        [1000, 111, 112, 110.5, 111],
        [2000, 111, 112, 109.5, 111],
        [3000, 111, 111.5, 109.0, 110.5],  # confirmed swing low = 109.0
        [4000, 110.5, 113, 110.0, 112.5],
        [5000, 112.5, 114, 111.0, 113.5],
        [6000, 113.5, 115, 112.0, 114.0],  # incomplete bar
    ]
    fake_client.positions["LTCUSDT"] = {"amt": 1.0, "mark_price": 114.0, "entry_price": 100.0}
    res2 = ex.manage_open_position(daemon_pos)
    assert res2["tp2_hit"] is True
    assert fake_client.sl_updates[-1][2] == pytest.approx(109.0)


def test_mt5_executor_rejects_tp2_below_2r():
    ex = MegalordMT5Executor(target_account=5059625313, base_risk_pct=1.0)
    assert ex._valid_order_geometry("LONG", entry=1.1000, sl=1.0900, tp=1.1190, min_rr=2.00) is False
    assert ex._valid_order_geometry("LONG", entry=1.1000, sl=1.0900, tp=1.1200, min_rr=2.00) is True

"""Verification suite for Megalord dual-venue execution & 4-point engine upgrades."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from megalord.adapters.stream_loader import ProjectStreamLoader
from megalord.arbiter.signal_arbiter import MegalordSignalArbiter
from megalord.live.binance_executor import MegalordBinanceExecutor
from megalord.live.mt5_executor import MegalordMT5Executor
from megalord.megalord_daemon import MegalordDaemon
from megalord.types import MathFamily, StrategyRegime, TradeSignal


class _DummyNotifier:
    def send_alert(self, _text: str) -> bool:
        return True


def _load_real_config() -> dict:
    cfg_path = Path(r"C:\Users\piard\Desktop\MegalordProject\config\megalord_config.json")
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def _make_full_test_config() -> dict:
    cfg = _load_real_config()
    for eng in ("Begonya00", "ChecklistTrigger", "Reading", "Pragma", "Trawma", "Stigma"):
        cfg["allocator"]["base_engine_weights"][eng] = 1.0
        cfg["allocator"]["engine_execution_enabled"][eng] = True
    cfg["allocator"]["engine_allowed_categories"] = {
        "Trawma": ["CRYPTO"],
        "Stigma": ["FOREX", "COMMODITY", "INDEX"],
    }
    cfg["allocator"].pop("engine_allowed_symbols", None)
    return cfg


def _make_live_signal(
    signal_id: str,
    engine_name: str,
    symbol: str,
    direction: str = "LONG",
    entry: float = 1.1000,
    sl: float = 1.0950,
    tp1: float = 1.1100,
    tp2: float = 1.1150,
    entry_time: datetime | None = None,
) -> TradeSignal:
    now = entry_time or datetime.now(timezone.utc)
    fam = MathFamily.FAMILY_ORDERFLOW if engine_name == "Trawma" else MathFamily.FAMILY_SMC
    return TradeSignal(
        signal_id=signal_id,
        engine_name=engine_name,
        math_family=fam,
        strategy_regime=StrategyRegime.TREND_MOMENTUM,
        symbol=symbol,
        direction=direction,
        entry_time=now,
        exit_time=None,
        entry_price=entry,
        sl_price=sl,
        tp1_price=tp1,
        tp2_price=tp2,
        metadata={"quality_context": "live", "spread_price": 0.0},
    )


def test_config_weights_and_live_enabled():
    cfg = _load_real_config()
    assert cfg["target_account"] == 26735345
    assert cfg["live_execution_disabled"] is False
    assert cfg["risk_sizing"]["base_risk_pct"] == 0.75
    assert cfg["binance_execution"]["max_risk_usd"] == 5.0
    assert cfg["allocator"]["clone_cap_enabled"] is False
    assert cfg["allocator"]["engine_allowed_categories"]["Trawma"] == ["CRYPTO"]
    assert cfg["allocator"]["engine_allowed_categories"]["Stigma"] == ["FOREX", "COMMODITY", "INDEX"]
    assert "BTCUSD" in cfg["allocator"]["engine_allowed_crypto_exceptions"]["Stigma"]


def test_direct_executor_domain_guards():
    mt5_exec = MegalordMT5Executor(target_account=26735345)
    assert mt5_exec.place_twin_market_orders("BTCUSD", "LONG", 90000.0, 95000.0, 98000.0) is None
    assert mt5_exec.place_market_order("SOLUSDT", "LONG", 100.0, 120.0) is None

    bin_exec = MegalordBinanceExecutor(config=_load_real_config())
    assert bin_exec.place_crypto_order("EURUSD", "LONG", 1.10, 1.09, 1.12, 1.13) is None
    assert bin_exec.place_crypto_order("XAUUSD", "LONG", 2600.0, 2580.0, 2640.0, 2660.0) is None
    assert bin_exec.place_crypto_order("NAS100", "LONG", 20000.0, 19900.0, 20200.0, 20300.0) is None


def test_engine_domain_restrictions_in_arbiter():
    cfg = _make_full_test_config()
    arbiter = MegalordSignalArbiter(cfg)
    tuesday = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)

    # Trawma allowed on CRYPTO, blocked on FOREX / COMMODITY / INDEX
    trawma_crypto = _make_live_signal("TRW_BTC", "Trawma", "BTCUSD", entry=95000.0, sl=94000.0, tp1=97000.0, tp2=98000.0, entry_time=tuesday)
    trawma_crypto.metadata.update({"current_price": 95000.0, "spread_price": 1.0})
    assert arbiter.evaluate_signal(trawma_crypto, [], now_utc=tuesday).allowed is True

    for blocked_sym, px, sl, tp1, tp2 in (
        ("EURUSD", 1.1000, 1.0950, 1.1100, 1.1150),
        ("XAUUSD", 2650.0, 2640.0, 2670.0, 2680.0),
        ("NAS100", 20500.0, 20400.0, 20700.0, 20800.0),
    ):
        sig = _make_live_signal(f"TRW_{blocked_sym}", "Trawma", blocked_sym, entry=px, sl=sl, tp1=tp1, tp2=tp2, entry_time=tuesday)
        sig.metadata.update({"current_price": px, "spread_price": 0.0})
        dec = arbiter.evaluate_signal(sig, [], now_utc=tuesday)
        assert dec.allowed is False
        assert dec.action == "ENGINE_DOMAIN_RESTRICTED"

    # Stigma blocked on altcoins, allowed on BTCUSD & FX/Commodity/Index
    stigma_alt = _make_live_signal("STG_ETH", "Stigma", "ETHUSD", entry=3500.0, sl=3400.0, tp1=3700.0, tp2=3800.0, entry_time=tuesday)
    stigma_alt.metadata.update({"current_price": 3500.0, "spread_price": 0.5})
    dec_alt = arbiter.evaluate_signal(stigma_alt, [], now_utc=tuesday)
    assert dec_alt.allowed is False
    assert dec_alt.action == "ENGINE_DOMAIN_RESTRICTED"

    stigma_btc = _make_live_signal("STG_BTC", "Stigma", "BTCUSD", entry=95000.0, sl=94000.0, tp1=97000.0, tp2=98000.0, entry_time=tuesday)
    stigma_btc.metadata.update({"current_price": 95000.0, "spread_price": 1.0})
    assert arbiter.evaluate_signal(stigma_btc, [], now_utc=tuesday).allowed is True

    stigma_fx = _make_live_signal("STG_FX", "Stigma", "EURUSD", entry=1.1000, sl=1.0950, tp1=1.1100, tp2=1.1150, entry_time=tuesday)
    stigma_fx.metadata.update({"current_price": 1.1000, "spread_price": 0.0001})
    assert arbiter.evaluate_signal(stigma_fx, [], now_utc=tuesday).allowed is True


def test_daemon_routes_crypto_to_binance_and_non_crypto_to_mt5(tmp_path, monkeypatch):
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(_make_full_test_config()), encoding="utf-8")
    state_path = tmp_path / "state.json"
    daemon = MegalordDaemon(config_path=cfg_path, state_path=state_path, mode="live", notifier=_DummyNotifier())
    assert daemon.is_live_mode is True

    mt5_calls = []
    binance_calls = []

    monkeypatch.setattr(daemon, "reconcile_mt5_positions", lambda: None)
    monkeypatch.setattr(daemon.binance_executor, "reconcile_positions", lambda _ops: {"status": "ok"})
    monkeypatch.setattr(daemon, "fetch_htf_macro_gates", lambda: {})
    monkeypatch.setattr(daemon.mt5_executor, "get_one_r_cash", lambda: 50.0)
    monkeypatch.setattr(daemon.mt5_executor, "get_one_r_cash_verified", lambda: 50.0)
    monkeypatch.setattr(daemon.news_guard, "check_news_freeze", lambda *_a, **_kw: {"is_frozen": False, "reason": "OK"})

    def fake_mt5_ctx(symbol, _dir):
        px_map = {"EURUSD": 1.1000, "XAUUSD": 2650.0, "NAS100": 20500.0}
        return {"current_price": px_map[symbol], "spread_price": 0.0}

    def fake_bin_ctx(symbol, _dir):
        px_map = {"BTCUSD": 95000.0, "SOLUSD": 220.0}
        return {"current_price": px_map.get(symbol, 100.0), "spread_price": 0.0, "binance_symbol": symbol, "price_scale": 1.0}

    def fake_mt5_place(symbol, direction, sl_price, tp1_price, tp2_price, risk_mult=1.0, comment="MGL"):
        mt5_calls.append((symbol, direction, comment))
        return {
            "is_split": True,
            "symbol": symbol,
            "leg1_ticket": 1000 + len(mt5_calls),
            "leg1_vol": 0.05,
            "leg1_tp": tp1_price,
            "leg2_ticket": 2000 + len(mt5_calls),
            "leg2_vol": 0.05,
            "leg2_tp": tp2_price,
            "total_lot": 0.10,
            "entry_price": 1.1000 if symbol == "EURUSD" else 2650.0,
        }

    def fake_bin_place(symbol, direction, entry_price, stop_loss, tp1, tp2, risk_mult=1.0, trade_id="", engine=""):
        binance_calls.append((engine, symbol, direction))
        return {
            "venue": "BINANCE",
            "ticket": 9000 + len(binance_calls),
            "symbol": "BTCUSDT" if "BTC" in symbol else "SOLUSDT",
            "raw_symbol": symbol,
            "price": entry_price,
            "qty": 0.01,
            "leverage": 5,
            "risk_usd": 4.5,
            "opened_at_ms": 1700000000000,
        }

    monkeypatch.setattr(daemon.mt5_executor, "get_market_quality_context", fake_mt5_ctx)
    monkeypatch.setattr(daemon.binance_executor, "get_market_quality_context", fake_bin_ctx)
    monkeypatch.setattr(daemon.mt5_executor, "place_twin_market_orders", fake_mt5_place)
    monkeypatch.setattr(daemon.binance_executor, "place_crypto_order", fake_bin_place)

    now_live = datetime.now(timezone.utc)
    # Bypass weekend crypto-only gate explicitly when running tests on any day of week
    monkeypatch.setattr(daemon.arbiter.quality_filter, "is_weekend_session", lambda _dt=None: False)
    # Allow 4 simultaneous 1.0R positions in this routing test
    daemon.firewall.max_daily_loss_pct = 5.0
    daemon.firewall.max_worst_case_exposure_pct = 5.0
    daemon.firewall.cluster_caps["USD"] = 5.0

    signals = [
        _make_live_signal("S_RD_BTC", "Reading", "BTCUSD", entry=95000.0, sl=94000.0, tp1=97000.0, tp2=98000.0, entry_time=now_live),
        _make_live_signal("S_TRW_SOL", "Trawma", "SOLUSD", entry=220.0, sl=215.0, tp1=230.0, tp2=235.0, entry_time=now_live),
        _make_live_signal("S_B00_FX", "Begonya00", "EURUSD", entry=1.1000, sl=1.0950, tp1=1.1100, tp2=1.1150, entry_time=now_live),
        _make_live_signal("S_STG_XAU", "Stigma", "XAUUSD", entry=2650.0, sl=2640.0, tp1=2670.0, tp2=2680.0, entry_time=now_live),
    ]
    monkeypatch.setattr(daemon.stream_loader, "load_all_signals", lambda: signals)
    # Prevent calling live MT5/Binance during lifecycle check right after opening
    monkeypatch.setattr(daemon.mt5_executor, "get_open_position", lambda _t: SimpleNamespace(sl=1.095, price_open=1.1000, tp=1.115))
    monkeypatch.setattr(daemon.mt5_executor, "modify_position_sl", lambda *_a, **_kw: True)
    monkeypatch.setattr(daemon.binance_executor, "manage_open_position", lambda _p: {"closed": False})

    res = daemon.execute_cycle()
    assert res["approved"] == 4
    assert binance_calls == [("Reading", "BTCUSD", "LONG"), ("Trawma", "SOLUSD", "LONG")]
    assert [c[0] for c in mt5_calls] == ["EURUSD", "XAUUSD"]
    venues_by_sym = {p["symbol"]: p["venue"] for p in daemon.state["open_positions"]}
    assert venues_by_sym == {
        "BTCUSD": "BINANCE",
        "SOLUSD": "BINANCE",
        "EURUSD": "MT5",
        "XAUUSD": "MT5",
    }


def test_stream_loader_begonya00_pragma_and_clt_fixes(tmp_path):
    loader = ProjectStreamLoader()

    # 1. Begonya00: skips ORPHAN_*, NoneType safe, deduplicates signal_history against active/ledger
    b_active = tmp_path / "active_trades.json"
    b_ledger = tmp_path / "trade_ledger.json"
    b_hist = tmp_path / "signal_history.json"
    b_active.write_text(json.dumps([
        {"id": "ORPHAN_1", "symbol": "BTCUSD", "entry": 95000, "original_sl": 94000, "direction": "LONG"},
        {"id": "REAL_1", "symbol": "EURUSD", "entry": 1.10, "original_sl": 1.095, "tp1": None, "tp2": 1.11, "direction": "LONG", "opened_at": "2026-12-01T10:00:00+00:00"},
    ]), encoding="utf-8")
    b_ledger.write_text(json.dumps([
        {"id": "LED_1", "symbol": "XAUUSD", "entry": 2650.0, "original_sl": 2640.0, "tp1": 2670.0, "tp2": 2680.0, "direction": "LONG", "closed_at": "2026-12-01T11:00:00+00:00", "opened_at": "2026-12-01T09:00:00+00:00", "status": "TP2_HIT", "r_result": None},
        {"id": "LED_REJ", "symbol": "GBPUSD", "entry": 1.25, "original_sl": 1.255, "tp1": 1.24, "tp2": 1.23, "direction": "SHORT", "closed_at": "2026-12-01T11:30:00+00:00", "opened_at": "2026-12-01T11:00:00+00:00", "status": "STOP_LOSS", "close_reason": "BINANCE_REJECTED"},
    ]), encoding="utf-8")
    b_hist.write_text(json.dumps([
        {"time_str": "2026-12-01T10:01:00+00:00", "signal": {"symbol": "EURUSD", "direction": "LONG", "entry": 1.10, "stop_loss": 1.095, "tp1": 1.11, "tp2": 1.12}},
        {"time_str": "2026-12-01T12:15:00+00:00", "signal": {"symbol": "USDJPY", "direction": "LONG", "entry": 150.0, "stop_loss": 149.5, "tp1": 151.0, "tp2": 151.5}},
    ]), encoding="utf-8")
    loader.begonya00_active_path = b_active
    loader.begonya00_path = b_ledger
    loader.begonya00_signal_history_path = b_hist
    b_sigs = loader.load_begonya00()
    b_ids = [s.signal_id for s in b_sigs]
    assert "B00_ORPHAN_1" not in b_ids
    assert "B00_REAL_1" in b_ids
    assert "B00_LED_1" in b_ids
    assert "B00_LED_REJ" not in b_ids
    # Duplicate EURUSD inside +-120s skipped; USDJPY signal_history included
    assert [s.symbol for s in b_sigs] == ["EURUSD", "XAUUSD", "USDJPY"]
    assert b_sigs[0].tp2_price == 1.11

    # 2. Pragma: reads shadow_trading/state.json and drops 99.5 synthetic XAUUSD rows
    p_shadow = tmp_path / "pragma_state.json"
    p_live = tmp_path / "live_signals.json"
    p_cache = tmp_path / "pragma_cache.json"
    p_shadow.write_text(json.dumps({
        "open_positions": {
            "p1": {"trade_id": "PRG1", "symbol": "BTCUSD", "side": "LONG", "entry": 95000.0, "sl": 94000.0, "tp1": 97000.0, "tp2": 98000.0, "entry_time": "2026-12-01T12:00:00+00:00"}
        },
        "closed_trades": [],
    }), encoding="utf-8")
    p_live.write_text(json.dumps([
        {"symbol": "XAUUSD", "side": "LONG", "entry_price": 99.5, "sl_price": 98.5, "tp1_price": 101.0, "tp2_price": 102.0, "timestamp": "2026-12-01T12:00:00+00:00"},
    ]), encoding="utf-8")
    p_cache.write_text("[]", encoding="utf-8")
    loader.pragma_shadow_state_path = p_shadow
    loader.pragma_live_path = p_live
    loader.pragma_cache_path = p_cache
    p_sigs = loader.load_pragma()
    assert len(p_sigs) == 1
    assert p_sigs[0].signal_id == "PRG_SH_PRG1"

    # 3. ChecklistTrigger: ignores signal_delivery_queue.json completely
    q_file = tmp_path / "signal_delivery_queue.json"
    q_file.write_text(json.dumps([
        {"symbol": "EURUSD", "direction": "LONG", "status": "PENDING", "entryZone": {"low": 1.10, "high": 1.11}, "sl": 1.09, "tp": 1.13, "tp2": 1.14, "createdAt": 1796126400000}
    ]), encoding="utf-8")
    loader.checklist_queue_path = q_file
    loader.checklist_live_path = tmp_path / "missing_intents.jsonl"
    assert loader.load_checklist_live_entries() == []


def test_firewall_separates_binance_and_mt5_risk_budgets():
    from megalord.firewall.risk_firewall import MegalordRiskFirewall

    fw = MegalordRiskFirewall(_load_real_config())
    # Full 2.5R open on Binance (CRYPTO) must NOT block a fresh 1.0R trade on The 5%ers MT5 (EURUSD)
    binance_open = [
        {"symbol": "BTCUSD", "engine_name": "Trawma", "allocated_risk_r": 1.5, "direction": "LONG"},
        {"symbol": "ETHUSD", "engine_name": "Reading", "allocated_risk_r": 1.0, "direction": "LONG"},
    ]
    eurusd_sig = _make_live_signal("FW_FX", "Begonya00", "EURUSD")
    ok_mt5, _ = fw.evaluate_entry(eurusd_sig, allocated_risk_r=1.0, daily_realized_loss_r=0.0, open_positions=binance_open)
    assert ok_mt5 is True

    # But another CRYPTO trade on Binance IS blocked because Binance's own 2.5R budget is full
    sol_sig = _make_live_signal("FW_CRYPTO", "Begonya00", "SOLUSD", entry=200.0, sl=195.0, tp1=210.0, tp2=215.0)
    ok_bin, reason_bin = fw.evaluate_entry(sol_sig, allocated_risk_r=1.0, daily_realized_loss_r=0.0, open_positions=binance_open)
    assert ok_bin is False
    assert "BINANCE" in reason_bin


def test_same_family_stacking_allowed_and_opposite_direction_blocked():
    cfg = _make_full_test_config()
    arbiter = MegalordSignalArbiter(cfg)
    tuesday = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)

    open_eurusd_long = [{
        "symbol": "EURUSD",
        "direction": "LONG",
        "engine_name": "ChecklistTrigger",
        "math_family": MathFamily.FAMILY_SMC.value,
        "allocated_risk_r": 1.0,
    }]

    # Same-family same-direction stacking is ALLOWED (clone_cap_enabled=false)
    b00_long = _make_live_signal("STACK_L", "Begonya00", "EURUSD", direction="LONG", entry=1.1000, sl=1.0950, tp1=1.1100, tp2=1.1150, entry_time=tuesday)
    b00_long.metadata.update({"current_price": 1.1000, "spread_price": 0.0001})
    dec_same = arbiter.evaluate_signal(b00_long, open_eurusd_long, now_utc=tuesday)
    assert dec_same.allowed is True

    # Opposite-direction on same symbol is strictly BLOCKED
    b00_short = _make_live_signal("OPP_S", "Begonya00", "EURUSD", direction="SHORT", entry=1.1000, sl=1.1050, tp1=1.0900, tp2=1.0850, entry_time=tuesday)
    b00_short.metadata.update({"current_price": 1.1000, "spread_price": 0.0001})
    dec_opp = arbiter.evaluate_signal(b00_short, open_eurusd_long, now_utc=tuesday)
    assert dec_opp.allowed is False
    assert dec_opp.action == "OPPOSITE_DIRECTION_BLOCKED"


def test_binance_manage_open_position_never_cross_reads_and_uses_50_25_25_trailing(tmp_path):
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

        def is_configured(self):
            return True

        def map_symbol(self, raw):
            return ("LTCUSDT", 1.0) if "LTC" in raw else ("XRPUSDT", 1.0)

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
            self.orders_posted.append((method, endpoint, params))
            if endpoint == "/fapi/v1/order":
                return {"orderId": 500 + len(self.orders_posted)}
            return {}

    state_file = tmp_path / "binance_pos.json"
    # Pre-seed corrupt empty key for XRPUSDT that previously caused false TP_RUNNER closes
    state_file.write_text(json.dumps({
        "": {"trade_id": "", "binance_symbol": "XRPUSDT", "status": "CLOSED", "entry_price": 0.94, "initial_sl": 0.95, "tp1_price": 0.92, "tp2_price": 0.90},
        "TRW_LTC_1": {
            "trade_id": "TRW_LTC_1",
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
            "tp2_price": 110.0,
            "initial_qty": 4.0,
            "risk_usd": 5.0,
            "tp1_order_id": 11,
            "tp1_hit": False,
            "tp2_hit": False,
            "trailing_level": 0.0,
            "peak_price": 100.0,
            "status": "OPEN",
        },
    }), encoding="utf-8")

    fake_client = _FakeBinanceClient()
    ex = MegalordBinanceExecutor(config=_load_real_config(), client=fake_client, state_path=state_file)
    # Daemon passes signal_id without trade_id -> must NOT match "" (XRPUSDT)!
    daemon_pos = {"signal_id": "TRW_LTC_1", "symbol": "LTCUSD", "direction": "LONG"}

    # Step 1: Price reaches TP1 (105.0 = 1.0R) -> BE SL placed & TP2 staged for 25% of initial (1.0 qty)
    fake_client.positions["LTCUSDT"] = {"amt": 2.0, "mark_price": 105.2, "entry_price": 100.0}
    res1 = ex.manage_open_position(daemon_pos)
    assert res1["closed"] is False
    assert ex.positions["TRW_LTC_1"]["tp1_hit"] is True
    tp2_orders = [p for _, ep, p in fake_client.orders_posted if ep == "/fapi/v1/order"]
    assert len(tp2_orders) == 1
    assert float(tp2_orders[0]["quantity"]) == pytest.approx(1.0)  # 25% of 4.0

    # Step 2: Price reaches TP2 (110.0) -> 25% closed, 25% runner (1.0 qty) left, SL locked at TP1 (105.0)
    fake_client.positions["LTCUSDT"] = {"amt": 1.0, "mark_price": 110.2, "entry_price": 100.0}
    res2 = ex.manage_open_position(daemon_pos)
    assert res2["closed"] is False
    assert ex.positions["TRW_LTC_1"]["tp2_hit"] is True
    assert fake_client.sl_updates[-1][2] == pytest.approx(105.0)

    # Step 3: Runner surges to +3.0R (115.0) -> trailing SL steps up to +2.0R (110.0)
    fake_client.positions["LTCUSDT"] = {"amt": 1.0, "mark_price": 115.0, "entry_price": 100.0}
    res3 = ex.manage_open_position(daemon_pos)
    assert res3["closed"] is False
    assert fake_client.sl_updates[-1][2] == pytest.approx(110.0)




"""Integration tests for Reading (Arm D) + ChecklistTrigger co-existence in Megalord."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from megalord.adapters.stream_loader import ProjectStreamLoader
from megalord.arbiter.signal_arbiter import MegalordSignalArbiter
from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.research.decision_evidence import capture_entry_context, finish_entry_context
from megalord.types import MathFamily, StrategyRegime, TradeSignal

ROOT = Path(__file__).resolve().parents[1]
NOW = pd.Timestamp("2026-12-01T10:00:00Z")


def load_cfg():
    return json.loads((ROOT / "config" / "megalord_config.json").read_text(encoding="utf-8"))


def make_reading_sig(symbol="EURAUD", direction="LONG", entry=1.6294, sl=1.6286, tp1=1.6302, tp2=1.6326, ts=NOW):
    return TradeSignal(
        signal_id=f"RDG_TEST_{symbol}_{direction}",
        engine_name="Reading",
        math_family=MathFamily.FAMILY_SMC,
        strategy_regime=StrategyRegime.TREND_MOMENTUM,
        symbol=symbol,
        direction=direction,
        entry_time=ts,
        exit_time=None,
        entry_price=entry,
        sl_price=sl,
        tp1_price=tp1,
        tp2_price=tp2,
        sub_strategy="SMC_OrderFlow_3R_OptA",
        metadata={"status": "OPEN", "live_active": True, "rr_ratio": 3.0},
    )


def test_both_reading_and_checklist_enabled_in_config():
    cfg = load_cfg()
    alloc = cfg["allocator"]
    assert alloc["engine_execution_enabled"]["ChecklistTrigger"] is True
    assert alloc["engine_execution_enabled"]["Reading"] is True
    assert alloc["base_engine_weights"]["ChecklistTrigger"] == pytest.approx(1.0)
    assert alloc["base_engine_weights"]["Reading"] == pytest.approx(1.0)
    assert "Reading" in cfg["families"]["FAMILY_SMC"]
    assert "ChecklistTrigger" in cfg["families"]["FAMILY_SMC"]


def test_reading_coexists_with_checklist_clone_cap_and_orthogonal_boost():
    cfg = load_cfg()
    arbiter = MegalordSignalArbiter(cfg)

    # Neutral range allows Reading; opposite macro vetoes it
    ok_neutral = arbiter.evaluate_signal(make_reading_sig("EURUSD", "LONG", 1.1, 1.09, 1.11, 1.13), [], macro_htf_bias="NEUTRAL", now_utc=NOW)
    assert ok_neutral.allowed is True
    assert ok_neutral.action == "PROCEED"
    assert ok_neutral.final_risk_mult == pytest.approx(1.0)

    vetoed = arbiter.evaluate_signal(make_reading_sig("EURUSD", "LONG", 1.1, 1.09, 1.11, 1.13), [], macro_htf_bias="SHORT", now_utc=NOW)
    assert vetoed.allowed is False
    assert vetoed.action == "HTF_CONFLICT_VETO"

    # With ChecklistTrigger already open at 0.5R same symbol/dir, Reading gets CLONE_CAPPED to remaining 0.1R room (cap=0.6)
    clt_pos = {
        "symbol": "EURUSD",
        "direction": "LONG",
        "engine_name": "ChecklistTrigger",
        "math_family": MathFamily.FAMILY_SMC.value,
        "allocated_risk_r": 0.5,
    }
    capped = arbiter.evaluate_signal(make_reading_sig("EURUSD", "LONG", 1.1, 1.09, 1.11, 1.13), [clt_pos], macro_htf_bias="LONG", now_utc=NOW)
    assert capped.allowed is True
    assert capped.action == "CLONE_CAPPED"
    assert capped.final_risk_mult == pytest.approx(0.1)

    # With Trawma (FAMILY_ORDERFLOW) open same symbol/dir, Reading gets 1.30x CONFLUENCE_BOOST (0.5 * 1.3 = 0.65)
    trw_pos = {
        "symbol": "BTCUSD",
        "direction": "LONG",
        "engine_name": "Trawma",
        "math_family": MathFamily.FAMILY_ORDERFLOW.value,
        "allocated_risk_r": 0.45,
    }
    boosted = arbiter.evaluate_signal(make_reading_sig("BTCUSD", "LONG", 90000.0, 89500.0, 90500.0, 91500.0), [trw_pos], macro_htf_bias="LONG", now_utc=NOW)
    assert boosted.allowed is True
    assert boosted.action == "CONFLUENCE_BOOST"
    assert boosted.final_risk_mult == pytest.approx(1.3)


def test_reading_allows_g8_crosses_and_weekend_new_cryptos_while_others_keep_exotic_block():
    cfg = load_cfg()
    arbiter = MegalordSignalArbiter(cfg)
    sat_utc = pd.Timestamp("2026-11-28T12:00:00Z")

    # Reading passes on EURAUD weekday
    rdg_cross = arbiter.evaluate_signal(make_reading_sig("EURAUD", "LONG", 1.62, 1.61, 1.63, 1.65), [], now_utc=NOW)
    assert rdg_cross.allowed is True

    # ChecklistTrigger keeps existing EXOTIC_CROSS_EXCLUDED guard
    clt_cross = TradeSignal(
        signal_id="CLT_EURAUD", engine_name="ChecklistTrigger", math_family=MathFamily.FAMILY_SMC,
        strategy_regime=StrategyRegime.TREND_MOMENTUM, symbol="EURAUD", direction="LONG",
        entry_time=NOW, exit_time=None, entry_price=1.62, sl_price=1.61, tp1_price=1.63, tp2_price=1.65,
    )
    clt_res = arbiter.evaluate_signal(clt_cross, [], now_utc=NOW)
    assert clt_res.allowed is False
    assert clt_res.action == "EXOTIC_CROSS_EXCLUDED"

    # Weekend crypto allowance includes new Reading coins like ENAUSD / LDOUSD / HYPEUSD
    for coin in ("ENAUSD", "LDOUSD", "HYPEUSD"):
        dec = arbiter.evaluate_signal(make_reading_sig(coin, "LONG", 10.0, 9.5, 10.5, 11.5, ts=sat_utc), [], now_utc=sat_utc)
        assert dec.allowed is True, f"{coin} blocked: {dec.action} {dec.reason}"


def test_risk_firewall_crypto_classification_and_two_slot_cap_with_be_release():
    cfg = load_cfg()
    fw = MegalordRiskFirewall(cfg)
    for coin in ("ENAUSD", "LDOUSD", "HYPEUSD", "PUMPUSD", "ORDIUSD"):
        assert fw.resolve_asset_category(coin) == "CRYPTO"

    sig_new = make_reading_sig("HYPEUSD", "SHORT", 65.0, 66.0, 64.0, 62.0)
    pos1 = {"symbol": "ENAUSD", "direction": "SHORT", "engine_name": "Reading", "allocated_risk_r": 0.5, "be_moved": False}
    pos2 = {"symbol": "LDOUSD", "direction": "LONG", "engine_name": "Reading", "allocated_risk_r": 0.5, "be_moved": False}

    # 1 open -> allowed (limit 2 for Reading CRYPTO)
    ok1, _ = fw.evaluate_entry(sig_new, 0.5, 0.0, [pos1])
    assert ok1 is True

    # 2 non-BE open -> 3rd blocked
    ok2, reason2 = fw.evaluate_entry(sig_new, 0.5, 0.0, [pos1, pos2])
    assert ok2 is False
    assert "FIREWALL_ENGINE_CRYPTO_CAP_EXCEEDED" in reason2

    # Once pos1 moves to BE (TP1 hit), slot opens for 3rd trade
    ok_be, _ = fw.evaluate_entry(sig_new, 0.5, 0.0, [{**pos1, "be_moved": True}, pos2])
    assert ok_be is True

    # 2 same-direction non-BE cryptos block a 3rd same-direction check even if limit raised? Exact 2 cap holds:
    pos2_short = {**pos2, "direction": "SHORT"}
    ok_same, _ = fw.evaluate_entry(sig_new, 0.5, 0.0, [pos1, pos2_short])
    assert ok_same is False

    # Other engines keep 1-crypto cap
    trw_sig = TradeSignal(
        signal_id="TRW_NEW", engine_name="Trawma", math_family=MathFamily.FAMILY_ORDERFLOW,
        strategy_regime=StrategyRegime.TREND_MOMENTUM, symbol="ETHUSD", direction="LONG",
        entry_time=NOW, exit_time=None, entry_price=3000.0, sl_price=2950.0, tp1_price=3050.0, tp2_price=3150.0,
    )
    ok_trw, reason_trw = fw.evaluate_entry(trw_sig, 0.45, 0.0, [{"symbol": "BTCUSD", "direction": "LONG", "engine_name": "Trawma", "allocated_risk_r": 0.45, "be_moved": False}])
    assert ok_trw is False
    assert "FIREWALL_ENGINE_CRYPTO_CAP_EXCEEDED" in reason_trw


def test_load_reading_arm_d_preserves_initial_stop_and_skips_unresolved(tmp_path):
    db_path = tmp_path / "reading_shadow.sqlite3"
    cfg_path = tmp_path / "reading_config.json"
    cfg_path.write_text(json.dumps({"crypto_symbols": {"LDOUSD": "LDOUSDT", "ENAUSD": "ENAUSDT"}}), encoding="utf-8")

    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE trades(id TEXT PRIMARY KEY, symbol TEXT, state TEXT, data TEXT)")
        # OPEN trade after TP1 BE move: stop == entry, initial_stop < entry
        open_row = {
            "id": "t_open", "symbol": "LDOUSD", "direction": "long", "state": "OPEN",
            "entry": 0.24, "stop": 0.24, "initial_stop": 0.23, "tp1": 0.25, "target": 0.27,
            "opened_ms": 1795957254000, "tp1_done": True,
            "management": {"target_rr": 3.0},
        }
        closed_row = {
            "id": "t_closed", "symbol": "AUDCAD", "direction": "short", "state": "CLOSED",
            "entry": 0.955, "stop": 0.955, "initial_stop": 0.956, "tp1": 0.954, "target": 0.952,
            "opened_ms": 1795444171000, "closed_ms": 1795446535000, "gross_r": 2.1,
            "management": {"target_rr": 3.0},
        }
        gap_row = {
            "id": "t_gap", "symbol": "ENAUSD", "direction": "long", "state": "UNRESOLVED",
            "entry": 0.105, "stop": 0.104, "initial_stop": 0.104, "tp1": 0.106, "target": 0.108,
            "opened_ms": 1796107959000,
        }
        for row in (open_row, closed_row, gap_row):
            conn.execute("INSERT INTO trades VALUES (?,?,?,?)", (row["id"], row["symbol"], row["state"], json.dumps(row)))

    loader = ProjectStreamLoader()
    loader.reading_arm_d_db_path = db_path
    loader.reading_config_path = cfg_path
    sigs = loader.load_reading()
    by_id = {s.signal_id: s for s in sigs}

    assert set(by_id) == {"RDG_t_open", "RDG_t_closed"}
    assert by_id["RDG_t_open"].sl_price == pytest.approx(0.23)
    assert by_id["RDG_t_open"].metadata["tp1_done"] is True
    assert by_id["RDG_t_open"].metadata["price_source"] == "binance_spot"
    assert by_id["RDG_t_closed"].raw_r_result == pytest.approx(2.1)
    assert by_id["RDG_t_closed"].metadata["price_source"] == "mt5"


def test_decision_evidence_replay_accepts_reading():
    cfg = load_cfg()
    sig = make_reading_sig("EURUSD", "LONG", 1.1, 1.09, 1.11, 1.13)
    ctx = capture_entry_context(cfg, sig, decided_at=NOW, active_positions=[], daily_realized_loss_r=0.0, loss_streaks={}, macro_bias="LONG_ONLY")
    dec = MegalordSignalArbiter(cfg).evaluate_signal(sig, [], macro_htf_bias="LONG_ONLY", now_utc=NOW)
    fw = MegalordRiskFirewall(cfg).evaluate_entry(sig, dec.final_risk_mult, 0.0, [])
    rec = finish_entry_context(ctx, decision=dec, news_check={"is_frozen": False}, news_available_at=NOW, firewall_result=fw)
    assert rec["gate_parity_equal"] is True
    assert rec["observed_allowed"] is True
    assert rec["replayed"]["allowed"] is True

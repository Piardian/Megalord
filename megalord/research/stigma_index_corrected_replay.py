from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STIGMA_ROOT = Path(r"C:\Users\piard\Desktop\StigmaProject")
OUTPUT = ROOT / "backtests" / "2026-12-04-stigma-m15-index-corrected-replay.json"
SYMBOLS = {"NAS100", "SP500", "US30", "DAX40", "UK100"}
FACTORS = (1.0, 1.5, 2.0)


def load_mt5_path() -> None:
    for line in (STIGMA_ROOT / ".env").read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip().startswith("MT5_PATH="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            if value:
                os.environ["MT5_PATH"] = value
            return


def summarize(result: dict) -> dict:
    trades = result["trades_frame"].sort_values("exit_time") if not result["trades_frame"].empty else result["trades_frame"]
    rs = [float(x) for x in trades.get("return_r", []) if x == x]
    wins = sum(x > 0 for x in rs)
    losses = sum(x < 0 for x in rs)
    gp = sum(x for x in rs if x > 0)
    gl = -sum(x for x in rs if x < 0)
    cum = peak = max_dd = 0.0
    for x in rs:
        cum += x
        peak = max(peak, cum)
        max_dd = max(max_dd, peak - cum)
    return {
        "trades": len(rs),
        "net_r": round(sum(rs), 6),
        "profit_factor_r": round(gp / gl, 6) if gl else (None if not gp else "infinity"),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / len(rs), 6) if rs else 0.0,
        "max_drawdown_r": round(max_dd, 6),
        "avg_r": round(sum(rs) / len(rs), 6) if rs else 0.0,
        "funnel": result.get("funnel_counts", {}),
        "first_trade": str(trades.iloc[0].entry_time) if len(trades) else None,
        "last_trade": str(trades.iloc[-1].exit_time) if len(trades) else None,
        "trades_detail": [
            {
                "entry_time": str(row.entry_time),
                "exit_time": str(row.exit_time),
                "side": str(row.side),
                "net_r": round(float(row.return_r), 6),
                "exit_reason": str(row.exit_reason),
            }
            for row in trades.itertuples(index=False)
        ],
    }


def build_decision_caches(df, strategy_mode: str, macro_bias, costs: dict) -> dict[str, list[dict]]:
    """Prepare each bounded feature window once, then reuse it at 1x/1.5x/2x costs."""
    from stigma.decision import MIN_BARS, prepare_decision_window, evaluate_feature_window

    factors = tuple(str(x) for x in FACTORS)
    caches = {factor: [None] * len(df) for factor in factors}
    total_cost = float(costs.get("spread", 0.0)) + float(costs.get("commission", 0.0)) + float(costs.get("slippage", 0.0))
    for i in range(MIN_BARS - 1, len(df) - 1):
        features = prepare_decision_window(df.iloc[: i + 1])
        for factor in FACTORS:
            key = str(factor)
            caches[key][i] = evaluate_feature_window(
                features,
                cost_price=total_cost * factor,
                strategy_mode=strategy_mode,
                macro_bias=macro_bias,
                session_type="mt5",
                timeframe_minutes=15,
            )
    return caches


def run_case(df, strategy_mode: str, macro_bias, costs: dict, factor: float, decision_cache: list[dict]) -> dict:
    result = __import__("stigma.backtest_engine", fromlist=["backtest"]).backtest(
        df,
        spread=float(costs.get("spread", 0.0)) * factor,
        commission=float(costs.get("commission", 0.0)) * factor,
        slippage=float(costs.get("slippage", 0.0)) * factor,
        macro_bias=macro_bias,
        timeframe_minutes=15,
        initial_capital=10000.0,
        risk_per_trade_pct=0.01,
        max_position_size=1.0,
        session_type="mt5",
        strategy_mode=strategy_mode,
        decision_provider=lambda i: decision_cache[i],
    )
    return summarize(result)


def main() -> None:
    load_mt5_path()
    sys.path.insert(0, str(STIGMA_ROOT))
    import pandas as pd
    from stigma.data.mt5_data import fetch_mt5
    from stigma.backtest_engine import backtest

    whitelist_path = STIGMA_ROOT / "reports" / "whitelist.json"
    whitelist = json.loads(whitelist_path.read_text(encoding="utf-8"))
    rows = [
        x for x in whitelist.get("whitelisted_strategies", [])
        if x.get("timeframe", "").upper() == "M15" and x.get("symbol") in SYMBOLS
    ]
    now = pd.Timestamp.now(tz="UTC")
    cases = []
    data_meta = {}
    data_cache = {}
    report = {
        "schema_version": 1,
        "run_status": "RUNNING",
        "active_case": None,
        "generated_utc": None,
        "scope": "STIGMA_M15_INDEX_CAUSAL_OHLC_REPLAY_AFTER_METAQUOTES_DST_CORRECTION",
        "strategy_engine": "Stigma backtest_engine.backtest / canonical bounded closed-bar decision path",
        "history_bars_requested_per_symbol": 10000,
        "timezone": "MetaQuotes-Demo hourly history converted with Europe/Athens server calendar; fresh UTC+2 heartbeat confirmed at retrieval",
        "cost_source": "reports/whitelist.json cost_parameters; tested at 1.0x, 1.5x, 2.0x",
        "risk_settings": {"initial_capital": 10000, "risk_per_trade_pct": 0.01, "max_position_size": 1.0},
        "orders_sent": 0,
        "source_hashes": {
            "whitelist_sha256": hashlib.sha256(whitelist_path.read_bytes()).hexdigest(),
            "mt5_data_sha256": hashlib.sha256((STIGMA_ROOT / "stigma" / "data" / "mt5_data.py").read_bytes()).hexdigest(),
            "clock_alignment_sha256": hashlib.sha256((STIGMA_ROOT / "stigma" / "data" / "clock_alignment.py").read_bytes()).hexdigest(),
            "backtest_engine_sha256": hashlib.sha256((STIGMA_ROOT / "stigma" / "backtest_engine.py").read_bytes()).hexdigest(),
            "decision_sha256": hashlib.sha256((STIGMA_ROOT / "stigma" / "decision.py").read_bytes()).hexdigest(),
        },
        "limitations": [
            "MetaQuotes-Demo provides historical OHLC but the index CFDs have trade_mode disabled; this is not an executable broker-fill test.",
            "Costs are the project's fixed whitelist inputs, not observed commission, swap, or slippage fills.",
            "The chronological splits are retrospective diagnostics on data already observed by the running project, not an untouched holdout.",
            "NAS100 Autonomous and Begonya_Macro rows are separate arms; do not sum both as independent trades because the live tracker keys by symbol and strategy_mode.",
            "UK100 history is stale if its newest bar is older than 36 hours and is excluded from current-feed conclusions.",
        ],
        "data_by_symbol": data_meta,
        "cases": cases,
    }
    def save_report() -> None:
        report["generated_utc"] = datetime.now(timezone.utc).isoformat()
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    save_report()
    for item in rows:
        symbol = item["symbol"]
        if symbol not in data_cache:
            frame = fetch_mt5(symbol, "M15", 10000)
            frame = frame.sort_index()
            data_cache[symbol] = frame
            age = (now - frame.index[-1]).total_seconds()
            digest = hashlib.sha256(frame.to_csv(index=True, float_format="%.10g").encode("utf-8")).hexdigest()
            data_meta[symbol] = {
                "bars": len(frame),
                "first_utc": frame.index[0].isoformat(),
                "last_utc": frame.index[-1].isoformat(),
                "age_minutes_at_fetch": round(age / 60, 2),
                "stale_over_36h": age > 36 * 3600,
                "reported_epoch_offset_seconds_now": frame.attrs.get("reported_epoch_offset_seconds"),
                "historical_offsets_seconds": frame.attrs.get("historical_offsets_seconds"),
                "server": frame.attrs.get("broker_server"),
                "ohlc_sha256": digest,
            }
            save_report()
        frame = data_cache[symbol]
        if data_meta[symbol]["stale_over_36h"]:
            cases.append({"identifier": item.get("identifier"), "symbol": symbol, "status": "STALE_FEED_NOT_TESTED", "data": data_meta[symbol]})
            save_report()
            continue
        strategy_mode = item.get("strategy_mode", "OU_ONLY")
        macro_bias = "dynamic" if item.get("mode") == "Begonya_Macro" else 0
        costs = item.get("cost_parameters", {})
        report["active_case"] = item.get("identifier")
        save_report()
        factor_runs = {}
        caches = build_decision_caches(frame, strategy_mode, macro_bias, costs)
        for factor in FACTORS:
            factor_runs[str(factor)] = run_case(frame, strategy_mode, macro_bias, costs, factor, caches[str(factor)])
        n = len(frame)
        splits = {}
        for name, start, end in (("train", 0, int(n * 0.60)), ("validation", int(n * 0.60), int(n * 0.80)), ("oos", int(n * 0.80), n)):
            segment = frame.iloc[start:end]
            splits[name] = {
                "bars": len(segment),
                "first_utc": segment.index[0].isoformat(),
                "last_utc": segment.index[-1].isoformat(),
                "cost_1x": None,
            }
            split_caches = build_decision_caches(segment, strategy_mode, macro_bias, costs)
            splits[name]["cost_1x"] = run_case(segment, strategy_mode, macro_bias, costs, 1.0, split_caches["1.0"])
        cases.append({
            "identifier": item.get("identifier"),
            "symbol": symbol,
            "source": item.get("source"),
            "strategy_mode": strategy_mode,
            "macro_mode": item.get("mode"),
            "macro_bias_input": macro_bias,
            "cost_parameters": costs,
            "cost_runs": factor_runs,
            "chronological_splits_at_base_cost": splits,
            "data": data_meta[symbol],
        })
        report["active_case"] = None
        save_report()
    report["run_status"] = "COMPLETE"
    save_report()
    print(OUTPUT)
    for case in cases:
        if case.get("status") == "STALE_FEED_NOT_TESTED":
            print(case["symbol"], case["status"], case["data"]["last_utc"])
            continue
        base = case["cost_runs"]["1.0"]
        stress = case["cost_runs"]["2.0"]
        oos = case["chronological_splits_at_base_cost"]["oos"]["cost_1x"]
        print(case["identifier"], 'base', base["trades"], base["net_r"], base["profit_factor_r"], '2x', stress["net_r"], 'oos', oos["trades"], oos["net_r"])


if __name__ == "__main__":
    main()

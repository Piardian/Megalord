"""Prospective-only Megalord accepted-signal replay against read-only The5ers ticks.

Only new FIREWALL-allowed Megalord decisions are consumed. No historical rows
are backfilled, no order API is used, and unknown costs never become net PnL.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

from megalord.research.broker_clock import observed_server_offset_seconds
from megalord.research.forward_sources import forbidden, write_json, append
from megalord.research.quote_replay import Quote, TwinPosition

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TERMINAL = Path(r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe")
DEFAULT_SERVER = "FivePercentOnline-Real"
DEFAULT_SOURCE = ROOT / "megalord_live_state.entry_evidence.jsonl"
DEFAULT_CONFIG = ROOT / "config" / "megalord_config.json"
DEFAULT_HOME = ROOT / "audit" / "megalord_broker_quote_observer"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def ms_utc(value: datetime) -> int:
    if value.tzinfo is None:
        raise ValueError("Timezone-aware UTC time required")
    return int(value.timestamp() * 1000)


def from_utc_ms(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1000, timezone.utc)


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "item"):
        return clean(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_new_complete_lines(path: Path, cursor: int) -> tuple[list[bytes], int, int]:
    size = path.stat().st_size
    if size < cursor:
        raise RuntimeError("SOURCE_EVIDENCE_FILE_TRUNCATED")
    with path.open("rb") as stream:
        stream.seek(cursor)
        chunk = stream.read()
    last_newline = chunk.rfind(b"\n")
    if last_newline < 0:
        return [], cursor, size - cursor
    complete = chunk[: last_newline + 1]
    lines = [line for line in complete.splitlines() if line.strip()]
    return lines, cursor + len(complete), size - cursor - len(complete)


def accepted_event(row: dict, *, started_at: datetime, config: dict) -> tuple[bool, str]:
    if row.get("observed_stage") != "FIREWALL" or row.get("observed_allowed") is not True:
        return False, "NOT_FIREWALL_ALLOWED"
    if row.get("live_approved") is not False:
        return False, "NOT_EXPLICIT_SHADOW_DECISION"
    if row.get("source_kind") != "entry_gate_snapshot":
        return False, "UNEXPECTED_SOURCE_KIND"
    signal = row.get("signal")
    if not isinstance(signal, dict):
        return False, "MISSING_SIGNAL_PAYLOAD"
    engine = signal.get("engine_name")
    allocator = config.get("allocator", {})
    if allocator.get("engine_execution_enabled", {}).get(engine) is not True:
        return False, "ENGINE_NOT_ENABLED_IN_FROZEN_CONFIG"
    if row.get("config") != config:
        return False, "EVENT_CONFIG_DIFFERS_FROM_FROZEN_CONFIG"
    try:
        available = datetime.fromisoformat(str(row["available_at"]).replace("Z", "+00:00"))
        if available.tzinfo is None:
            return False, "NAIVE_AVAILABLE_AT"
        if available.astimezone(timezone.utc) < started_at:
            return False, "BEFORE_PROSPECTIVE_START"
    except (KeyError, TypeError, ValueError):
        return False, "INVALID_AVAILABLE_AT"
    return True, "ACCEPTED_FOR_BROKER_QUOTE_OBSERVATION"


def row_quote(tick, *, offset_seconds: int) -> Quote | None:
    try:
        raw_ms = int(tick["time_msc"])
        bid, ask = float(tick["bid"]), float(tick["ask"])
        if raw_ms <= 0 or not (math.isfinite(bid) and math.isfinite(ask)) or bid <= 0 or ask <= bid:
            return None
        return Quote(from_utc_ms(raw_ms - offset_seconds * 1000), bid, ask)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def fetch_ticks(mt5, symbol: str, *, start_utc_ms: int, end_utc: datetime, offset_seconds: int):
    start_server = from_utc_ms(start_utc_ms + offset_seconds * 1000)
    end_server = end_utc.astimezone(timezone.utc) + timedelta(seconds=offset_seconds)
    ticks = mt5.copy_ticks_range(symbol, start_server, end_server, mt5.COPY_TICKS_ALL)
    if ticks is None:
        return None, str(mt5.last_error())
    return ticks, None


def summarize(run: dict) -> dict:
    closed = run["closed"]
    return {
        "closed_model_trades": len(closed),
        "open_model_trades": len(run["positions"]),
        "unfilled_or_unresolved": len(run["pending"]),
        "accepted_signals_seen": run["counts"]["accepted_signals_seen"],
        "quote_models_opened": run["counts"]["quote_models_opened"],
        "quote_observation_rejections": dict(run["rejects"]),
        "closed_quote_r_by_engine": {
            engine: round(sum(row["allocated_quote_r"] for row in closed if row["engine"] == engine), 6)
            for engine in sorted({row["engine"] for row in closed})
        },
        "closed_quote_r_total": round(sum(row["allocated_quote_r"] for row in closed), 6),
        "unweighted_closed_quote_r_total": round(sum(row["quote_r"] for row in closed), 6),
        "complete_venue_net_r": None,
        "complete_venue_net_cash": None,
        "broker_fills_verified": False,
        "orders_sent": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal", type=Path, default=DEFAULT_TERMINAL)
    parser.add_argument("--expected-server", default=DEFAULT_SERVER)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--root", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--poll-sec", type=float, default=2.0)
    parser.add_argument("--max-entry-drift-r", type=float, default=0.25)
    parser.add_argument("--entry-observation-window-sec", type=float, default=60.0)
    parser.add_argument("--once", action="store_true", help="Perform one read-only capture cycle and exit")
    args = parser.parse_args()
    if args.poll_sec < 0.25 or args.max_entry_drift_r <= 0 or args.entry_observation_window_sec <= 0:
        raise ValueError("Invalid observer bounds")

    import MetaTrader5 as mt5
    import msvcrt

    args.root.mkdir(parents=True, exist_ok=True)
    lock_path = args.root / "instance.lock"
    lock = lock_path.open("a+b")
    if lock.tell() == 0:
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        raise RuntimeError("ANOTHER_BROKER_QUOTE_OBSERVER_IS_RUNNING") from exc

    if not args.terminal.exists() or not args.source.exists() or not args.config.exists():
        raise FileNotFoundError("Terminal, Megalord evidence, and config must exist")
    config_bytes = args.config.read_bytes()
    config = json.loads(config_bytes.decode("utf-8"))
    if config.get("live_execution_disabled") is not True:
        raise RuntimeError("MEGALORD_LIVE_EXECUTION_KILL_SWITCH_NOT_SET")
    source_offset = args.source.stat().st_size  # strict prospective start: never backfill old signals
    started = utc_now()
    home = args.root / started.strftime("%Y%m%dT%H%M%S_%fZ")
    home.mkdir(parents=True, exist_ok=False)

    if not mt5.initialize(path=str(args.terminal), timeout=5000):
        write_json(home / "health.json", {"state": "MT5_INITIALIZE_FAILED", "error": str(mt5.last_error()), "orders_sent": 0})
        raise RuntimeError("READ_ONLY_MT5_INITIALIZE_FAILED")
    account = mt5.account_info()
    terminal_info = mt5.terminal_info()
    if account is None or terminal_info is None:
        mt5.shutdown()
        raise RuntimeError("MT5_ACCOUNT_OR_TERMINAL_UNAVAILABLE")
    if getattr(account, "server", None) != args.expected_server:
        mt5.shutdown()
        raise RuntimeError("UNEXPECTED_MT5_SERVER")
    if int(getattr(account, "trade_mode", -1)) != 0:
        mt5.shutdown()
        raise RuntimeError("DEMO_ACCOUNT_REQUIRED")
    terminal_dir = str(Path(getattr(terminal_info, "path", "")).resolve())
    if os.path.normcase(terminal_dir) != os.path.normcase(str(args.terminal.parent.resolve())):
        mt5.shutdown()
        raise RuntimeError("UNEXPECTED_MT5_TERMINAL_PATH")
    pinned = (int(account.login), str(account.server))

    # Read-only fence: initialization is complete and account identity is pinned.
    for method in ("order_send", "order_check", "login", "symbol_select"):
        setattr(mt5, method, forbidden)

    protocol = {
        "schema_version": 1,
        "started_at_utc": started.isoformat(),
        "prospective_only": True,
        "initial_source_byte_cursor": source_offset,
        "source_path": str(args.source.resolve()),
        "config_path": str(args.config.resolve()),
        "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
        "terminal_path": terminal_dir,
        "expected_server": args.expected_server,
        "account_trade_mode": "DEMO",
        "account_currency": str(account.currency),
        "order_api_fenced": ["order_send", "order_check", "login", "symbol_select"],
        "entry_policy": "FIREWALL_ALLOWED_EVENT_ONLY; broker quote after available_at; source stop geometry must remain valid; max entry drift 0.25R",
        "entry_observation_window_seconds": args.entry_observation_window_sec,
        "exit_policy": "Existing Megalord TwinPosition quote execution/protection policy; executable bid/ask ticks",
        "unknown_costs": ["commission", "swap_or_carry", "slippage_beyond_observed_ticks", "volume_rounding", "cash_conversion"],
        "complete_venue_net_pnl": None,
        "broker_fills_verified": False,
        "orders_sent": 0,
        "live_approved": False,
    }
    write_json(home / "protocol.json", protocol)
    write_json(args.root / "current.json", {"home": str(home), "started_at_utc": started.isoformat(), "pid": os.getpid()})
    (home / "STOP").unlink(missing_ok=True)
    counters = Counter()
    rejects = Counter()
    seen_ids: set[str] = set()
    pending: dict[str, dict] = {}
    positions: dict[str, dict] = {}
    closed: list[dict] = []
    cursor = source_offset
    last_offset = None
    config_hash = hashlib.sha256(config_bytes).hexdigest()
    write_json(home / "health.json", {"state": "STARTING_READ_ONLY", "observed_at_utc": started.isoformat(), "orders_sent": 0})

    def emit(kind: str, **payload):
        append(home / "events.jsonl", {"observed_at_utc": utc_now().isoformat(), "kind": kind, **payload})

    def close_position(signal_id: str):
        row = positions.pop(signal_id)
        model = row["model"]
        result = model.summary()
        quote_r = float(result["realized_quote_r"])
        risk_mult = row["risk_multiplier"]
        closed_row = {
            "signal_id": signal_id,
            "engine": row["engine"],
            "symbol": row["symbol"],
            "direction": row["direction"],
            "risk_multiplier": risk_mult,
            "quote_r": quote_r,
            "allocated_quote_r": quote_r * risk_mult,
            "model": result,
            "broker_fill_verified": False,
            "commission": None,
            "swap": None,
            "complete_venue_net_r": None,
        }
        closed.append(closed_row)
        emit("MODELED_TRADE_CLOSED", **closed_row)

    def advance_model(signal_id: str, ticks, offset: int):
        row = positions[signal_id]
        model: TwinPosition = row["model"]
        for tick in ticks:
            quote = row_quote(tick, offset_seconds=offset)
            if quote is None or quote.time <= model.last_time:
                continue
            before = len(model.events)
            model.advance(quote, poll=False)
            for exit_event in model.events[before:]:
                emit("MODELED_EXIT_LEG", signal_id=signal_id, engine=row["engine"], symbol=row["symbol"],
                     allocated_quote_r=float(exit_event["gross_r"]) * row["risk_multiplier"], **exit_event)
            if not any(model.open):
                close_position(signal_id)
                return
        if signal_id not in positions:
            return
        if len(ticks):
            quote = row_quote(ticks[-1], offset_seconds=offset)
            if quote is not None and quote.time >= model.last_time:
                before = len(model.events)
                model.advance(quote, poll=True)
                for exit_event in model.events[before:]:
                    emit("MODELED_EXIT_LEG", signal_id=signal_id, engine=row["engine"], symbol=row["symbol"],
                         allocated_quote_r=float(exit_event["gross_r"]) * row["risk_multiplier"], **exit_event)
                if not any(model.open):
                    close_position(signal_id)

    try:
        while True:
            now = utc_now()
            if not args.once and (home / "STOP").exists():
                break
            if hashlib.sha256(args.config.read_bytes()).hexdigest() != config_hash:
                raise RuntimeError("MEGALORD_CONFIG_CHANGED_DURING_OBSERVER_SEGMENT")
            current_account = mt5.account_info()
            if current_account is None or (int(current_account.login), str(current_account.server)) != pinned:
                raise RuntimeError("ATTACHED_ACCOUNT_CHANGED")
            offset = observed_server_offset_seconds(mt5, symbols=[row["symbol"] for row in positions.values()], now=now)
            last_offset = offset

            lines, cursor, partial_bytes = read_new_complete_lines(args.source, cursor)
            for raw in lines:
                try:
                    event = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    rejects["MALFORMED_SOURCE_ROW"] += 1
                    continue
                allowed, reason = accepted_event(event, started_at=started, config=config)
                if not allowed:
                    continue
                signal = event["signal"]
                signal_id = str(signal.get("signal_id") or "")
                if not signal_id:
                    rejects["MISSING_SIGNAL_ID"] += 1
                    continue
                if signal_id in seen_ids or signal_id in pending or signal_id in positions:
                    continue
                seen_ids.add(signal_id)
                counters["accepted_signals_seen"] += 1
                risk_mult = (event.get("observed_arbiter") or {}).get("final_risk_mult")
                if not isinstance(risk_mult, (int, float)) or not math.isfinite(float(risk_mult)) or risk_mult <= 0:
                    rejects["INVALID_ALLOCATED_RISK_MULTIPLIER"] += 1
                    emit("SIGNAL_REJECTED", signal_id=signal_id, engine=signal.get("engine_name"), reason="INVALID_ALLOCATED_RISK_MULTIPLIER")
                    continue
                try:
                    available = datetime.fromisoformat(str(event["available_at"]).replace("Z", "+00:00")).astimezone(timezone.utc)
                    signal_time = datetime.fromisoformat(str(signal["entry_time"]).replace("Z", "+00:00")).astimezone(timezone.utc)
                    source_entry = float(signal["entry_price"])
                    stop, tp1, tp2 = (float(signal[k]) for k in ("sl_price", "tp1_price", "tp2_price"))
                    symbol = str(signal["symbol"])
                    direction = str(signal["direction"])
                    engine = str(signal["engine_name"])
                except (KeyError, TypeError, ValueError):
                    rejects["INVALID_SIGNAL_GEOMETRY_OR_TIME"] += 1
                    emit("SIGNAL_REJECTED", signal_id=signal_id, reason="INVALID_SIGNAL_GEOMETRY_OR_TIME")
                    continue
                if direction not in ("LONG", "SHORT") or not all(math.isfinite(x) and x > 0 for x in (source_entry, stop, tp1, tp2)):
                    rejects["INVALID_SIGNAL_GEOMETRY_OR_TIME"] += 1
                    emit("SIGNAL_REJECTED", signal_id=signal_id, reason="INVALID_SIGNAL_GEOMETRY_OR_TIME")
                    continue
                info = mt5.symbol_info(symbol)
                if info is None:
                    rejects["BROKER_SYMBOL_UNAVAILABLE"] += 1
                    emit("SIGNAL_REJECTED", signal_id=signal_id, engine=engine, symbol=symbol,
                         reason="BROKER_SYMBOL_UNAVAILABLE_NO_SYMBOL_SELECT_USED")
                    continue
                pending[signal_id] = {
                    "row": event, "signal": signal, "signal_id": signal_id, "available_ms": ms_utc(available),
                    "signal_time": signal_time.isoformat(), "symbol": symbol, "direction": direction,
                    "engine": engine, "source_entry": source_entry, "stop": stop, "tp1": tp1, "tp2": tp2,
                    "risk_multiplier": float(risk_mult), "expires_ms": ms_utc(available) + int(args.entry_observation_window_sec * 1000),
                }
                emit("ACCEPTED_SIGNAL_OBSERVED", signal_id=signal_id, engine=engine, symbol=symbol,
                     direction=direction, available_at_utc=available.isoformat(), source_entry_time=signal_time.isoformat(),
                     source_entry=source_entry, stop=stop, tp1=tp1, tp2=tp2, risk_multiplier=float(risk_mult),
                     event_config_sha256=event.get("config_sha256"), gate_parity_equal=event.get("gate_parity_equal"),
                     source_causality_verified=event.get("upstream_causality_verified"), broker_fill_verified=False)

            wanted: dict[str, list[tuple[str, int]]] = defaultdict(list)
            for signal_id, row in pending.items():
                wanted[row["symbol"]].append((signal_id, row["available_ms"]))
            for signal_id, row in positions.items():
                wanted[row["symbol"]].append((signal_id, ms_utc(row["model"].last_time) + 1))

            for symbol, requests in wanted.items():
                start_ms = min(start for _, start in requests)
                ticks, error = fetch_ticks(mt5, symbol, start_utc_ms=start_ms, end_utc=now, offset_seconds=offset)
                if ticks is None:
                    rejects["BROKER_TICK_QUERY_ERROR"] += 1
                    emit("TICK_QUERY_ERROR", symbol=symbol, error=error)
                    continue
                if len(ticks) == 0:
                    continue
                valid_ticks = []
                for tick in ticks:
                    quote = row_quote(tick, offset_seconds=offset)
                    if quote is not None and quote.time <= now:
                        valid_ticks.append((int(tick["time_msc"]) - offset * 1000, tick, quote))
                valid_ticks.sort(key=lambda item: item[0])

                for signal_id, row in list(pending.items()):
                    if row["symbol"] != symbol:
                        continue
                    first = next((item for item in valid_ticks if item[0] >= row["available_ms"]), None)
                    if first is None:
                        if ms_utc(now) >= row["expires_ms"]:
                            rejects["NO_BROKER_QUOTE_WITHIN_OBSERVATION_WINDOW"] += 1
                            emit("SIGNAL_REJECTED", signal_id=signal_id, engine=row["engine"], symbol=symbol,
                                 reason="NO_BROKER_QUOTE_WITHIN_OBSERVATION_WINDOW")
                            del pending[signal_id]
                        continue
                    _, entry_tick, entry_quote = first
                    executable_entry = entry_quote.ask if row["direction"] == "LONG" else entry_quote.bid
                    initial_risk = abs(row["source_entry"] - row["stop"])
                    if initial_risk <= 0:
                        rejects["INVALID_SIGNAL_RISK_DISTANCE"] += 1
                        del pending[signal_id]
                        continue
                    drift_r = abs(executable_entry - row["source_entry"]) / initial_risk
                    sign = 1 if row["direction"] == "LONG" else -1
                    valid_geometry = sign * (executable_entry - row["stop"]) > 0 and sign * (row["tp1"] - executable_entry) > 0 and sign * (row["tp2"] - executable_entry) > 0
                    if drift_r > args.max_entry_drift_r or not valid_geometry:
                        reason = "BROKER_PRICE_DRIFT_EXCEEDS_FROZEN_0_25R_BOUND" if drift_r > args.max_entry_drift_r else "BROKER_QUOTE_INVALIDATES_SOURCE_GEOMETRY"
                        rejects[reason] += 1
                        emit("SIGNAL_REJECTED", signal_id=signal_id, engine=row["engine"], symbol=symbol,
                             reason=reason, entry_drift_r=drift_r, broker_bid=entry_quote.bid,
                             broker_ask=entry_quote.ask, source_entry=row["source_entry"], source_stop=row["stop"])
                        del pending[signal_id]
                        continue
                    try:
                        model = TwinPosition(engine=row["engine"], symbol=symbol, direction=row["direction"],
                            quote=entry_quote, stop=row["stop"], tp1=row["tp1"], tp2=row["tp2"])
                    except (TypeError, ValueError) as exc:
                        rejects["TWIN_POSITION_PLAN_REJECTED"] += 1
                        emit("SIGNAL_REJECTED", signal_id=signal_id, engine=row["engine"], symbol=symbol,
                             reason="TWIN_POSITION_PLAN_REJECTED", detail=str(exc), entry_drift_r=drift_r)
                        del pending[signal_id]
                        continue
                    positions[signal_id] = {**row, "model": model, "last_tick_utc_ms": first[0]}
                    counters["quote_models_opened"] += 1
                    del pending[signal_id]
                    emit("MODELED_ENTRY", signal_id=signal_id, engine=row["engine"], symbol=symbol,
                         direction=row["direction"], entry_time_utc=entry_quote.time.isoformat(),
                         broker_bid=entry_quote.bid, broker_ask=entry_quote.ask, spread_price=entry_quote.ask-entry_quote.bid,
                         modeled_entry=executable_entry, source_entry=row["source_entry"], entry_drift_r=drift_r,
                         stop=row["stop"], tp1=row["tp1"], tp2=row["tp2"], risk_multiplier=row["risk_multiplier"],
                         fill_model="FIRST_EXECUTABLE_BROKER_TICK_AFTER_MEGALORD_FIREWALL_ALLOW",
                         broker_fill_verified=False, commission=None, swap=None, complete_venue_net_r=None)
                    remaining = [item[1] for item in valid_ticks if item[0] > first[0]]
                    if remaining:
                        advance_model(signal_id, remaining, offset)

                for signal_id, row in list(positions.items()):
                    if row["symbol"] != symbol or signal_id not in positions:
                        continue
                    later = [item[1] for item in valid_ticks if item[0] > row["last_tick_utc_ms"]]
                    if not later:
                        continue
                    advance_model(signal_id, later, offset)
                    if signal_id in positions:
                        last_quote = row_quote(later[-1], offset_seconds=offset)
                        if last_quote:
                            positions[signal_id]["last_tick_utc_ms"] = ms_utc(last_quote.time)

            snapshot = summarize({"closed": closed, "positions": positions, "pending": pending,
                                  "counts": counters, "rejects": rejects})
            write_json(home / "summary.json", {
                "updated_at_utc": now.isoformat(),
                "state": "RUNNING_READ_ONLY_SHADOW",
                "broker_server": args.expected_server,
                "broker_clock_offset_seconds": last_offset,
                "source_byte_cursor": cursor,
                "source_file_size": args.source.stat().st_size,
                "unread_partial_source_bytes": partial_bytes,
                **snapshot,
            })
            write_json(home / "health.json", {
                "updated_at_utc": now.isoformat(),
                "state": "RUNNING_READ_ONLY_SHADOW",
                "account_pinned": True,
                "demo_only": True,
                "order_apis_fenced": True,
                "orders_sent": 0,
                "source_file_age_seconds": max(0.0, (now.timestamp() - args.source.stat().st_mtime)),
                "broker_clock_offset_seconds": last_offset,
            })
            if args.once:
                break
            time.sleep(args.poll_sec)
    except KeyboardInterrupt:
        pass
    finally:
        final = summarize({"closed": closed, "positions": positions, "pending": pending,
                           "counts": counters, "rejects": rejects})
        write_json(home / "final.json", {"ended_at_utc": utc_now().isoformat(), "state": "STOPPED", **final})
        mt5.shutdown()
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

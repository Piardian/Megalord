"""Megalord USDT-M Binance Futures live execution bridge.

Centralizes all live CRYPTO execution inside Megalord while reusing the
low-level authenticated REST helpers from Begonya00's BinanceExecutor
without touching Begonya00's local order files or Telegram bot.
"""
from __future__ import annotations

import json
import logging
import math
import os
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from megalord.firewall.risk_firewall import MegalordRiskFirewall
from megalord.live.position_policy import stop_at_r
from megalord.live.structure_levels import find_swing_trailing_stop

logger = logging.getLogger("Megalord.BinanceExecutor")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_STATE_PATH = PROJECT_ROOT / "data" / "megalord_binance_positions.json"
DEFAULT_BEGONYA00_ROOT = Path(r"C:\Users\piard\Desktop\Begonya00")


def _load_env_defaults() -> None:
    """Populate Binance env vars from MegalordProject/.env if missing."""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


def _import_binance_client_cls():
    """Import low-level BinanceExecutor class from Begonya00 safely."""
    try:
        from sfp_orb_engine.binance_executor import BinanceExecutor  # type: ignore
        return BinanceExecutor
    except ImportError:
        begonya_path = str(DEFAULT_BEGONYA00_ROOT)
        if begonya_path not in sys.path:
            sys.path.insert(0, begonya_path)
        from sfp_orb_engine.binance_executor import BinanceExecutor  # type: ignore
        return BinanceExecutor


class MegalordBinanceExecutor:
    """Routes live CRYPTO signals exclusively through Megalord to Binance USDT-M Futures."""

    def __init__(
        self,
        config: Optional[Dict[str, Any]] = None,
        client: Optional[Any] = None,
        state_path: Optional[Path] = None,
    ) -> None:
        _load_env_defaults()
        self.config = config or {}
        exec_cfg = self.config.get("binance_execution", {})
        tm_cfg = self.config.get("trade_management", {})
        self.enabled: bool = bool(exec_cfg.get("enabled", True))
        self.testnet: bool = bool(exec_cfg.get("testnet", os.getenv("BINANCE_TESTNET", "false").lower() == "true"))
        fixed_usd = float(exec_cfg.get("fixed_risk_usd", tm_cfg.get("fixed_risk_binance_usd", exec_cfg.get("max_risk_usd", 5.0))))
        self.fixed_risk_usd: float = fixed_usd
        self.min_risk_usd: float = float(exec_cfg.get("min_risk_usd", fixed_usd))
        self.max_risk_usd: float = float(exec_cfg.get("max_risk_usd", fixed_usd))
        self.structure_timeframe: str = str(tm_cfg.get("structure_timeframe", "15m"))
        self.structure_lookback_bars: int = int(tm_cfg.get("structure_lookback_bars", 120))
        self.swing_pivot_left: int = int(tm_cfg.get("swing_pivot_left", 2))
        self.swing_pivot_right: int = int(tm_cfg.get("swing_pivot_right", 2))
        self.max_leverage: int = int(exec_cfg.get("max_leverage", 25))
        self.state_path: Path = Path(state_path) if state_path else DEFAULT_STATE_PATH
        self._injected_client = client
        self._client: Optional[Any] = client
        if self._client is not None and hasattr(self._client, "notifier"):
            self._client.notifier = None
        self.positions: Dict[str, Dict[str, Any]] = self._load_positions()

    def _load_positions(self) -> Dict[str, Dict[str, Any]]:
        if not self.state_path.exists():
            return {}
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as exc:
            logger.warning("Failed to read Binance state file %s: %s", self.state_path, exc)
            return {}

    def _save_positions(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.positions, indent=2, default=str), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except Exception as exc:
            logger.error("Failed to save Binance state file %s: %s", self.state_path, exc)

    def _ensure_client(self) -> Optional[Any]:
        if self._client is not None:
            return self._client
        if bool(self.config.get("live_execution_disabled", False)) or not self.enabled:
            return None
        api_key = os.getenv("BINANCE_API_KEY", "").strip()
        api_secret = os.getenv("BINANCE_API_SECRET", "").strip()
        if not api_key or not api_secret:
            logger.error("BINANCE_API_KEY / BINANCE_API_SECRET missing in Megalord environment.")
            return None
        try:
            cls = _import_binance_client_cls()
            client = cls(
                api_key=api_key,
                api_secret=api_secret,
                testnet=self.testnet,
                live_trading=True,
            )
            client.notifier = None
            self._client = client
            return self._client
        except Exception as exc:
            logger.error("Failed to initialize Binance Futures client: %s", exc)
            return None

    def is_ready(self) -> bool:
        if bool(self.config.get("live_execution_disabled", False)) or not self.enabled:
            return False
        client = self._ensure_client()
        if client is None:
            return False
        return bool(client.is_configured() and getattr(client, "live_trading", False))

    @staticmethod
    def _is_crypto_symbol(symbol: str) -> bool:
        return MegalordRiskFirewall.resolve_asset_category(symbol) == "CRYPTO"

    def resolve_binance_symbol(self, symbol: str) -> Tuple[str, float]:
        """Map canonical signal symbol (e.g. BTCUSD / PEPEUSDT) to Binance symbol and scale."""
        if not self._is_crypto_symbol(symbol):
            return ("", 1.0)
        raw = str(symbol or "").upper().replace("/", "").replace("-", "").replace("_", "").strip()
        if raw in ("DOGUSD", "DOGUSDT"):
            raw = "DOGEUSDT"
        client = self._ensure_client()
        if client is not None and hasattr(client, "map_symbol"):
            mapped = client.map_symbol(raw)
            if isinstance(mapped, tuple) and len(mapped) == 2:
                return (str(mapped[0]), float(mapped[1] or 1.0))
        if raw.endswith("USDT"):
            return (raw, 1.0)
        if raw.endswith("USD") and len(raw) > 3:
            return (f"{raw[:-3]}USDT", 1.0)
        return (f"{raw}USDT", 1.0)

    def get_account_snapshot(self) -> Optional[Dict[str, Any]]:
        client = self._ensure_client()
        if client is None:
            return None
        try:
            bal = client.get_account_balance(require_fresh=True)
        except TypeError:
            bal = client.get_account_balance()
        if not isinstance(bal, dict) or bal.get("valid") is False:
            return None
        return bal

    def get_market_quality_context(self, symbol: str, direction: str) -> Optional[Dict[str, Any]]:
        """Return fresh Binance Futures book quote for spread/basis sanity checks."""
        if not self._is_crypto_symbol(symbol):
            logger.warning("Refusing Binance quote lookup for non-CRYPTO symbol %s.", symbol)
            return None
        client = self._ensure_client()
        if client is None:
            return None
        bsym, scale = self.resolve_binance_symbol(symbol)
        if not bsym:
            return None
        side = str(direction).upper()
        if side not in ("LONG", "BUY", "SHORT", "SELL"):
            return None
        api_side = "BUY" if side in ("LONG", "BUY") else "SELL"

        bid = 0.0
        ask = 0.0
        book = client._request("GET", "/fapi/v1/ticker/bookTicker", params={"symbol": bsym}, signed=False)
        if isinstance(book, dict):
            try:
                bid = float(book.get("bidPrice") or 0.0)
                ask = float(book.get("askPrice") or 0.0)
            except (TypeError, ValueError):
                bid, ask = 0.0, 0.0

        if bid <= 0 or ask <= 0:
            px = client.get_futures_market_price(bsym, api_side)
            if not px or float(px) <= 0:
                return None
            bid = ask = float(px)

        raw_exec = ask if api_side == "BUY" else bid
        unscaled_exec = raw_exec / scale if scale > 0 else raw_exec
        filt = getattr(client, "symbol_filters", {}).get(bsym, {})
        tick_size = float(filt.get("tick_size", 0.0001) or 0.0001)
        unscaled_tick = tick_size / scale if scale > 0 else tick_size
        spread = max(0.0, (ask - bid) / scale if scale > 0 else (ask - bid))
        return {
            "current_price": float(unscaled_exec),
            "spread_price": float(spread),
            "spread_points": float(spread / unscaled_tick) if unscaled_tick > 0 else 0.0,
            "point": float(unscaled_tick),
            "binance_symbol": bsym,
            "price_scale": float(scale),
        }

    def get_recent_candles(
        self,
        symbol: str,
        interval: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Optional[List[Dict[str, float]]]:
        """Fetch recent Binance Futures OHLCV klines in unscaled canonical price space."""
        if not self._is_crypto_symbol(symbol):
            return None
        client = self._ensure_client()
        if client is None:
            return None
        bsym, scale = self.resolve_binance_symbol(symbol)
        if not bsym:
            return None
        iv = str(interval or self.structure_timeframe or "15m").strip()
        lim = max(10, int(limit or self.structure_lookback_bars or 120))
        try:
            klines = client._request(
                "GET",
                "/fapi/v1/klines",
                params={"symbol": bsym, "interval": iv, "limit": lim},
                signed=False,
            )
        except Exception as exc:
            logger.warning("Binance klines fetch failed for %s: %s", bsym, exc)
            return None
        if not isinstance(klines, list) or not klines:
            return None
        div = scale if scale > 0 else 1.0
        candles: List[Dict[str, float]] = []
        for row in klines:
            try:
                if not isinstance(row, (list, tuple)) or len(row) < 5:
                    continue
                candles.append({
                    "time": float(row[0]) / 1000.0,
                    "open": float(row[1]) / div,
                    "high": float(row[2]) / div,
                    "low": float(row[3]) / div,
                    "close": float(row[4]) / div,
                })
            except (TypeError, ValueError):
                continue
        return candles or None

    def calculate_position_sizing(
        self,
        client: Any,
        binance_symbol: str,
        entry: float,
        stop_loss: float,
        price_scale: float = 1.0,
        risk_mult: float = 1.0,
    ) -> Dict[str, Any]:
        """Compute risk-capped Binance Futures quantity and safe isolated leverage."""
        scaled_entry = float(entry) * float(price_scale)
        scaled_sl = float(stop_loss) * float(price_scale)
        sl_distance = abs(scaled_entry - scaled_sl)
        if sl_distance <= 0 or scaled_entry <= 0 or scaled_sl <= 0:
            return {"valid": False, "reason": "Invalid entry/stop geometry."}

        sl_pct = sl_distance / scaled_entry
        if sl_pct <= 0 or not math.isfinite(sl_pct):
            return {"valid": False, "reason": "Invalid stop percentage."}

        bal = self.get_account_snapshot()
        if not bal:
            return {"valid": False, "reason": "Binance Futures balance unavailable."}
        avail_balance = float(bal.get("available_usdt", 0.0) or 0.0)
        total_equity = float(bal.get("total_wallet_balance", 0.0) or 0.0)
        if total_equity < 10.0 or avail_balance < 2.0:
            return {
                "valid": False,
                "reason": f"Insufficient Futures wallet equity={total_equity:.2f}, avail={avail_balance:.2f}",
            }

        # Fixed USD risk per Binance trade (default $5.0)
        if math.isclose(self.min_risk_usd, self.max_risk_usd, rel_tol=1e-9, abs_tol=1e-9):
            max_loss_usd = round(self.fixed_risk_usd, 2)
        else:
            mult = max(0.25, min(1.5, float(risk_mult or 1.0)))
            target_risk = self.max_risk_usd * mult
            if target_risk < self.min_risk_usd:
                target_risk = self.min_risk_usd
            max_loss_usd = min(self.max_risk_usd, round(target_risk, 2))
        target_budget = max(0.5, max_loss_usd - 0.05)

        fee_slip_per_unit = scaled_entry * 0.0012
        effective_unit_risk = sl_distance + fee_slip_per_unit
        raw_qty = target_budget / effective_unit_risk

        filt = getattr(client, "symbol_filters", {}).get(binance_symbol, {})
        step_size = float(filt.get("step_size", 0.001) or 0.001)
        min_qty = float(filt.get("min_qty", 0.001) or 0.001)
        min_notional = float(filt.get("min_notional", 5.0) or 5.0)

        qty = float(client.format_quantity(binance_symbol, raw_qty))
        notional = qty * scaled_entry

        if notional < min_notional:
            min_needed_qty = (min_notional * 1.05) / scaled_entry
            qty = float(client.format_quantity(binance_symbol, max(min_needed_qty, min_qty)))
            notional = qty * scaled_entry
            est_loss = qty * effective_unit_risk
            if est_loss > (max_loss_usd * 1.35):
                return {
                    "valid": False,
                    "reason": f"Min notional ({min_notional}) forces risk ${est_loss:.2f} > cap ${max_loss_usd:.2f}.",
                }

        if qty < min_qty or qty <= 0:
            return {"valid": False, "reason": f"Quantity {qty} below min_qty {min_qty}."}

        # Keep liquidation well outside SL (~30%+ safety margin)
        max_safe_liq_leverage = max(1, math.floor(0.70 / sl_pct))
        sym_max_lev = int(client.get_max_leverage(binance_symbol)) if hasattr(client, "get_max_leverage") else 20
        leverage = max(1, min(self.max_leverage, sym_max_lev, max_safe_liq_leverage, 10 if notional < 25 else 20))
        required_margin = notional / max(1, leverage)

        if required_margin > avail_balance * 0.90:
            needed_lev = math.ceil((notional / max(0.1, avail_balance * 0.85)))
            allowed_max = min(self.max_leverage, sym_max_lev, max_safe_liq_leverage)
            if needed_lev <= allowed_max:
                leverage = max(leverage, needed_lev)
                required_margin = notional / leverage
            else:
                # Try stepping down qty within budget
                affordable_notional = avail_balance * 0.85 * leverage
                qty = float(client.format_quantity(binance_symbol, affordable_notional / scaled_entry))
                notional = qty * scaled_entry
                required_margin = notional / leverage
                if qty < min_qty or notional < min_notional:
                    return {
                        "valid": False,
                        "reason": f"Required margin ${required_margin:.2f} exceeds 90% of available ${avail_balance:.2f}.",
                    }

        actual_risk_usd = round(qty * effective_unit_risk, 4)
        return {
            "valid": True,
            "quantity": qty,
            "notional": round(notional, 2),
            "leverage": int(leverage),
            "required_margin": round(required_margin, 2),
            "risk_usd": actual_risk_usd,
            "step_size": step_size,
            "min_qty": min_qty,
            "min_notional": min_notional,
        }

    def place_crypto_order(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        tp1: float,
        tp2: float,
        risk_mult: float = 1.0,
        trade_id: str = "",
        engine: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Execute a live USDT-M Futures order exclusively on Binance."""
        if not self._is_crypto_symbol(symbol):
            logger.critical("DOMAIN GUARD: Refusing non-CRYPTO symbol %s on Binance executor.", symbol)
            return None
        if not self.is_ready():
            logger.warning("Binance executor is not ready or live execution disabled.")
            return None

        client = self._ensure_client()
        assert client is not None
        bsym, scale = self.resolve_binance_symbol(symbol)
        if not bsym:
            return None

        side = str(direction).upper()
        if side not in ("LONG", "BUY", "SHORT", "SELL"):
            logger.error("Invalid Binance direction %r for %s.", direction, symbol)
            return None
        is_long = side in ("LONG", "BUY")
        entry_side = "BUY" if is_long else "SELL"
        exit_side = "SELL" if is_long else "BUY"

        # Prevent stacking onto an already open Binance Futures position on same symbol
        existing_amt = client.get_open_position_amt(bsym)
        if existing_amt is None:
            logger.error("Failed to verify existing Binance position for %s; refusing order.", bsym)
            return None
        if existing_amt > 0:
            logger.warning("Binance already holds open position (%s=%s); refusing duplicate entry.", bsym, existing_amt)
            return None

        live_px = client.get_futures_market_price(bsym, entry_side)
        if not live_px or float(live_px) <= 0:
            logger.error("Live Binance price unavailable for %s.", bsym)
            return None
        unscaled_live = float(live_px) / scale if scale > 0 else float(live_px)

        risk_dist = abs(unscaled_live - float(stop_loss))
        tp2_dist = abs(float(tp2) - unscaled_live)
        tp1_dist = abs(float(tp1) - unscaled_live)
        if is_long and (float(stop_loss) >= unscaled_live or float(tp2) <= unscaled_live):
            logger.error("Invalid LONG Binance geometry for %s: px=%s sl=%s tp2=%s", bsym, unscaled_live, stop_loss, tp2)
            return None
        if (not is_long) and (float(stop_loss) <= unscaled_live or float(tp2) >= unscaled_live):
            logger.error("Invalid SHORT Binance geometry for %s: px=%s sl=%s tp2=%s", bsym, unscaled_live, stop_loss, tp2)
            return None
        tp2_rr = (tp2_dist / risk_dist) if risk_dist > 0 else 0.0
        tp1_rr = (tp1_dist / risk_dist) if risk_dist > 0 else 0.0
        if (
            risk_dist <= 0
            or (tp2_rr < 2.00 and not math.isclose(tp2_rr, 2.00, rel_tol=1e-9, abs_tol=1e-9))
            or tp1_rr < 0.45
        ):
            logger.error("Binance R:R geometry rejected for %s (tp1_rr=%.2f, tp2_rr=%.2f; min_tp2_rr=2.00).", bsym, tp1_rr, tp2_rr)
            return None

        sizing = self.calculate_position_sizing(
            client=client,
            binance_symbol=bsym,
            entry=unscaled_live,
            stop_loss=float(stop_loss),
            price_scale=scale,
            risk_mult=risk_mult,
        )
        if not sizing.get("valid"):
            logger.warning("Binance sizing rejected for %s: %s", bsym, sizing.get("reason"))
            return None

        qty = float(sizing["quantity"])
        leverage = int(sizing["leverage"])
        if not client.ensure_isolated_margin(bsym):
            logger.error("Could not enforce ISOLATED margin for %s; refusing entry.", bsym)
            return None
        client.set_leverage(bsym, leverage)

        client_order_id = f"MGL_{bsym[:10]}_{uuid.uuid4().hex[:8]}"
        b_cfg = (self.config or {}).get("binance_execution", {})
        use_maker_entry = bool(b_cfg.get("use_maker_entry", True))
        maker_timeout_sec = float(b_cfg.get("maker_timeout_sec", 12.0))
        maker_fallback_to_market = bool(b_cfg.get("maker_fallback_to_market", True))

        entry_resp = None
        fill_qty = 0.0
        fill_scaled = 0.0
        entry_mode = "MARKET"

        if use_maker_entry:
            # Passive Maker (GTX Post-Only) entry: 2 bps fee instead of 5 bps taker + avoids crossing spread
            tick_size = float(client.get_symbol_filters(bsym).get("tick_size", 0.0) or 0.0)
            passive_px = client.get_futures_market_price(bsym, exit_side) or float(live_px)
            passive_px = float(passive_px)
            if tick_size > 0:
                if is_long and passive_px >= float(live_px):
                    passive_px = float(live_px) - tick_size
                elif (not is_long) and passive_px <= float(live_px):
                    passive_px = float(live_px) + tick_size

            maker_params = {
                "symbol": bsym,
                "side": entry_side,
                "type": "LIMIT",
                "timeInForce": "GTX",
                "price": client._api_price(bsym, passive_px),
                "quantity": client._api_qty(bsym, qty),
                "newClientOrderId": f"{client_order_id}_M",
            }
            maker_resp = client._request("POST", "/fapi/v1/order", params=maker_params, signed=True)
            if isinstance(maker_resp, dict) and "orderId" not in maker_resp and "-5022" in str(maker_resp) and tick_size > 0:
                passive_px = (passive_px - tick_size) if is_long else (passive_px + tick_size)
                maker_params["price"] = client._api_price(bsym, passive_px)
                maker_params["newClientOrderId"] = f"{client_order_id}_M2"
                maker_resp = client._request("POST", "/fapi/v1/order", params=maker_params, signed=True)

            if isinstance(maker_resp, dict) and "orderId" in maker_resp and "error" not in maker_resp:
                m_oid = maker_resp["orderId"]
                deadline = time.time() + max(1.0, maker_timeout_sec)
                last_info = maker_resp
                while time.time() < deadline:
                    st = str(last_info.get("status", "")).upper()
                    if st == "FILLED":
                        break
                    if st in ("CANCELED", "EXPIRED", "REJECTED"):
                        break
                    time.sleep(1.0)
                    chk = client._request("GET", "/fapi/v1/order", params={"symbol": bsym, "orderId": m_oid}, signed=True)
                    if isinstance(chk, dict) and "orderId" in chk:
                        last_info = chk

                if str(last_info.get("status", "")).upper() != "FILLED":
                    client._request("DELETE", "/fapi/v1/order", params={"symbol": bsym, "orderId": m_oid}, signed=True)
                    chk_final = client._request("GET", "/fapi/v1/order", params={"symbol": bsym, "orderId": m_oid}, signed=True)
                    if isinstance(chk_final, dict) and "orderId" in chk_final:
                        last_info = chk_final

                fill_qty = float(last_info.get("executedQty") or 0.0)
                fill_scaled = float(last_info.get("avgPrice") or 0.0)
                if fill_qty > 0:
                    entry_resp = last_info
                    entry_mode = "MAKER_GTX"
                    logger.info("Binance MAKER GTX fill for %s: qty=%.6f / %.6f @ %.6f", bsym, fill_qty, qty, fill_scaled)

        rem_qty = max(0.0, qty - fill_qty)
        if rem_qty > 0 and (fill_qty == 0 or (maker_fallback_to_market and rem_qty >= qty * 0.25)):
            if use_maker_entry and not maker_fallback_to_market and fill_qty == 0:
                logger.info("Binance MAKER GTX unfilled within %.0fs and market fallback disabled for %s.", maker_timeout_sec, bsym)
                return None
            mkt_resp = client._request(
                "POST",
                "/fapi/v1/order",
                params={
                    "symbol": bsym,
                    "side": entry_side,
                    "type": "MARKET",
                    "quantity": client._api_qty(bsym, rem_qty),
                    "newClientOrderId": client_order_id,
                },
                signed=True,
            )
            if not isinstance(mkt_resp, dict) or "orderId" not in mkt_resp or "error" in mkt_resp:
                if fill_qty <= 0:
                    logger.error("Binance MARKET entry failed for %s: %s", bsym, mkt_resp)
                    return None
            else:
                mkt_qty = float(mkt_resp.get("executedQty") or 0.0)
                mkt_px = float(mkt_resp.get("avgPrice") or 0.0)
                if fill_qty > 0 and mkt_qty > 0 and mkt_px > 0 and fill_scaled > 0:
                    fill_scaled = ((fill_qty * fill_scaled) + (mkt_qty * mkt_px)) / (fill_qty + mkt_qty)
                    fill_qty += mkt_qty
                    entry_mode = "MAKER_PARTIAL_MARKET"
                elif fill_qty <= 0:
                    entry_resp = mkt_resp
                    fill_qty = mkt_qty
                    fill_scaled = mkt_px
                    entry_mode = "MARKET"

        if entry_resp is None:
            logger.error("Binance entry produced no order for %s.", bsym)
            return None

        if fill_qty <= 0 or fill_scaled <= 0:
            time.sleep(0.2)
            pos_details = client.get_positions_detailed() or {}
            sym_pos = pos_details.get(bsym, {})
            fill_qty = float(sym_pos.get("amt") or qty)
            fill_scaled = float(sym_pos.get("entry_price") or live_px)

        fill_unscaled = fill_scaled / scale if scale > 0 else fill_scaled
        # Enforce TP1 = exact 1.0R (%50 partial + BE) and TP2 = liquidity pool target (%25 partial + %25 trailing runner)
        dir_label = "LONG" if is_long else "SHORT"
        tp1_1r = stop_at_r(fill_unscaled, abs(fill_unscaled - float(stop_loss)), dir_label, 1.0)
        tp1 = float(tp1_1r)
        sl_scaled = float(client.format_price(bsym, float(stop_loss) * scale))
        tp1_scaled = float(client.format_price(bsym, float(tp1) * scale))
        tp2_scaled = float(client.format_price(bsym, float(tp2) * scale))

        # Mandatory native STOP_MARKET protection
        sl_resp = client._place_stop_loss_algo(
            bsym,
            exit_side,
            sl_scaled,
            client_algo_id=f"MGL_SL_{uuid.uuid4().hex[:10]}",
        )
        if not client._is_algo_ok(sl_resp):
            logger.critical("STOP_MARKET placement failed for %s (%s); flattening position immediately!", bsym, sl_resp)
            if hasattr(client, "_emergency_flatten"):
                client._emergency_flatten(bsym, exit_side, "MGL_SL_FAIL", str(sl_resp))
            else:
                client._request(
                    "POST",
                    "/fapi/v1/order",
                    params={
                        "symbol": bsym,
                        "side": exit_side,
                        "type": "MARKET",
                        "quantity": client._api_qty(bsym, fill_qty),
                        "reduceOnly": "true",
                    },
                    signed=True,
                )
            return None

        # Place native partial TP1 LIMIT reduceOnly (50%) when exchange min_notional allows
        tp1_order_id = None
        min_qty = float(sizing["min_qty"])
        min_notional = float(sizing["min_notional"])
        tp1_qty = float(client.format_quantity(bsym, fill_qty * 0.50))
        rem_after_tp1 = float(client.format_quantity(bsym, fill_qty - tp1_qty))
        if tp1_qty >= min_qty and rem_after_tp1 >= min_qty and (tp1_qty * tp1_scaled) >= min_notional:
            tp1_resp = client._request(
                "POST",
                "/fapi/v1/order",
                params={
                    "symbol": bsym,
                    "side": exit_side,
                    "type": "LIMIT",
                    "timeInForce": "GTC",
                    "quantity": client._api_qty(bsym, tp1_qty),
                    "price": client._api_price(bsym, tp1_scaled),
                    "reduceOnly": "true",
                    "newClientOrderId": f"MGL_TP1_{uuid.uuid4().hex[:8]}",
                },
                signed=True,
            )
            if isinstance(tp1_resp, dict) and "orderId" in tp1_resp:
                tp1_order_id = tp1_resp["orderId"]

        rec_key = trade_id or f"{engine}_{symbol}_{int(time.time())}"
        now_ms = int(time.time() * 1000)
        record = {
            "trade_id": rec_key,
            "engine": engine,
            "raw_symbol": symbol,
            "binance_symbol": bsym,
            "price_scale": scale,
            "direction": "LONG" if is_long else "SHORT",
            "entry_side": entry_side,
            "exit_side": exit_side,
            "order_id": entry_resp.get("orderId"),
            "sl_algo_id": sl_resp.get("algoId"),
            "tp1_order_id": tp1_order_id,
            "tp2_order_id": None,
            "entry_price_scaled": fill_scaled,
            "entry_price": fill_unscaled,
            "initial_sl": float(stop_loss),
            "current_sl": float(stop_loss),
            "tp1_price": float(tp1),
            "tp2_price": float(tp2),
            "initial_qty": fill_qty,
            "leverage": leverage,
            "risk_usd": float(sizing["risk_usd"]),
            "tp1_hit": False,
            "tp2_hit": False,
            "trailing_level": 0.0,
            "peak_price": fill_unscaled,
            "opened_at_ms": now_ms,
            "opened_at_iso": datetime.now(timezone.utc).isoformat(),
            "status": "OPEN",
        }
        self.positions[rec_key] = record
        self._save_positions()
        return {
            "venue": "BINANCE",
            "trade_id": rec_key,
            "ticket": entry_resp.get("orderId"),
            "symbol": bsym,
            "raw_symbol": symbol,
            "price": fill_unscaled,
            "price_scale": scale,
            "qty": fill_qty,
            "sl": float(stop_loss),
            "tp1": float(tp1),
            "tp2": float(tp2),
            "leverage": leverage,
            "risk_usd": float(sizing["risk_usd"]),
            "sl_algo_id": sl_resp.get("algoId"),
            "tp1_order_id": tp1_order_id,
            "opened_at_ms": now_ms,
        }

    def _replace_stop_loss_algo(
        self,
        client: Any,
        rec: Dict[str, Any],
        new_sl_unscaled: float,
        mark_price_scaled: Optional[float] = None,
    ) -> bool:
        bsym = rec["binance_symbol"]
        scale = float(rec.get("price_scale", 1.0) or 1.0)
        exit_side = rec["exit_side"]
        old_algo_id = rec.get("sl_algo_id")
        new_sl_scaled = float(client.format_price(bsym, float(new_sl_unscaled) * scale))

        # Verify trigger price won't immediately trigger (-2021) BEFORE canceling existing SL
        mp = float(mark_price_scaled or 0.0)
        if mp <= 0 and hasattr(client, "get_futures_market_price"):
            px = client.get_futures_market_price(bsym, exit_side)
            mp = float(px or 0.0)
        if mp > 0:
            if exit_side == "SELL" and new_sl_scaled >= mp * 0.9998:
                logger.warning(
                    "Deferring LONG SL move for %s: new_sl=%s >= mark=%s (would trigger immediately).",
                    bsym,
                    new_sl_scaled,
                    mp,
                )
                return False
            if exit_side == "BUY" and new_sl_scaled <= mp * 1.0002:
                logger.warning(
                    "Deferring SHORT SL move for %s: new_sl=%s <= mark=%s (would trigger immediately).",
                    bsym,
                    new_sl_scaled,
                    mp,
                )
                return False

        prev_sl_unscaled = float(rec.get("current_sl") or rec.get("initial_sl") or 0.0)
        prev_sl_scaled = float(client.format_price(bsym, prev_sl_unscaled * scale)) if prev_sl_unscaled > 0 else 0.0

        # Binance Futures forbids two simultaneous closePosition=true STOP_MARKET orders (-4130).
        # Collect and cancel existing STOP algo orders first, with automatic rollback if new placement fails.
        algo_ids_to_cancel = set()
        if old_algo_id:
            algo_ids_to_cancel.add(old_algo_id)
        if hasattr(client, "_get_open_algo_orders"):
            open_algos = client._get_open_algo_orders(bsym) or []
            for a in open_algos:
                otype = str(a.get("orderType") or a.get("type") or "").upper()
                aid = a.get("algoId")
                if aid and "STOP" in otype:
                    algo_ids_to_cancel.add(aid)

        if hasattr(client, "_cancel_algo_order"):
            for aid in algo_ids_to_cancel:
                client._cancel_algo_order(bsym, aid)

        new_resp = client._place_stop_loss_algo(
            bsym,
            exit_side,
            new_sl_scaled,
            client_algo_id=f"MGL_SLR_{uuid.uuid4().hex[:10]}",
        )
        if not client._is_algo_ok(new_resp):
            logger.error("Failed to place replacement SL (%s) for %s: %s; restoring previous SL %s", new_sl_scaled, bsym, new_resp, prev_sl_scaled)
            if prev_sl_scaled > 0:
                restore_resp = client._place_stop_loss_algo(
                    bsym,
                    exit_side,
                    prev_sl_scaled,
                    client_algo_id=f"MGL_SLB_{uuid.uuid4().hex[:10]}",
                )
                if client._is_algo_ok(restore_resp):
                    rec["sl_algo_id"] = restore_resp.get("algoId")
                elif hasattr(client, "_emergency_flatten"):
                    client._emergency_flatten(bsym, exit_side, "SL_REPLACE_AND_RESTORE_FAIL", str(new_resp))
            return False

        rec["sl_algo_id"] = new_resp.get("algoId")
        rec["current_sl"] = float(new_sl_unscaled)
        return True

    def _compute_realized_close(self, client: Any, rec: Dict[str, Any]) -> Dict[str, Any]:
        bsym = rec["binance_symbol"]
        scale = float(rec.get("price_scale", 1.0) or 1.0)
        exit_side = rec["exit_side"]
        opened_ms = max(0, int(rec.get("opened_at_ms", 0)) - 5000)

        exit_summary = client.get_recent_exit_summary(bsym, exit_side, opened_ms) if hasattr(client, "get_recent_exit_summary") else None
        avg_exit_scaled = float((exit_summary or {}).get("avg_exit_price") or 0.0)
        realized_usd = 0.0
        commission_usd = 0.0

        trades = client._request("GET", "/fapi/v1/userTrades", params={"symbol": bsym, "startTime": opened_ms, "limit": 50}, signed=True)
        if isinstance(trades, list):
            for t in trades:
                realized_usd += float(t.get("realizedPnl", 0.0) or 0.0)
                if str(t.get("commissionAsset", "")).upper() == "USDT":
                    commission_usd += float(t.get("commission", 0.0) or 0.0)

        net_usd = realized_usd - commission_usd
        exit_unscaled = (avg_exit_scaled / scale) if avg_exit_scaled > 0 else float(rec.get("current_sl") or rec["entry_price"])
        risk_usd = max(0.01, float(rec.get("risk_usd") or 0.0))
        entry = float(rec["entry_price"])
        init_sl = float(rec["initial_sl"])
        risk_dist = abs(entry - init_sl)
        direction = rec["direction"]

        if trades and isinstance(trades, list) and any(float(t.get("realizedPnl", 0.0) or 0.0) != 0.0 for t in trades):
            pnl_r = round(net_usd / risk_usd, 3)
        elif risk_dist > 0:
            sign = 1.0 if direction == "LONG" else -1.0
            pnl_r = round(((exit_unscaled - entry) * sign) / risk_dist, 3)
        else:
            pnl_r = 0.0

        outcome = "WIN" if pnl_r > 0.1 else ("LOSS" if pnl_r < -0.1 else "BREAKEVEN")
        return {
            "closed": True,
            "outcome": outcome,
            "exit_price": round(exit_unscaled, 8),
            "pnl_r": pnl_r,
            "realized_usd": round(net_usd, 4),
            "exit_reason": "TP_RUNNER" if pnl_r > 0.1 else ("BE" if outcome == "BREAKEVEN" else "STOP_LOSS"),
        }

    def manage_open_position(self, pos_record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Synchronize one Megalord CRYPTO position with live Binance Futures exchange state."""
        client = self._ensure_client()
        if client is None:
            return None

        raw_sym = str(pos_record.get("symbol") or "")
        expected_bsym, expected_scale = self.resolve_binance_symbol(raw_sym)
        trade_id = str(pos_record.get("trade_id") or pos_record.get("signal_id") or "").strip()
        rec = self.positions.get(trade_id) if trade_id else None
        if rec is not None and expected_bsym and rec.get("binance_symbol") != expected_bsym:
            rec = None

        if rec is None and expected_bsym:
            # Fallback match by active open position for the same Binance symbol
            for k, candidate_rec in self.positions.items():
                if k and candidate_rec.get("binance_symbol") == expected_bsym and candidate_rec.get("status") == "OPEN":
                    rec = candidate_rec
                    trade_id = k
                    break

        if rec is None:
            if not trade_id:
                trade_id = f"RECOVER_{expected_bsym or raw_sym}_{pos_record.get('ticket') or int(time.time())}"
            direction = str(pos_record.get("direction") or "LONG").upper()
            rec = {
                "trade_id": trade_id,
                "engine": pos_record.get("engine_name") or pos_record.get("engine", ""),
                "raw_symbol": raw_sym,
                "binance_symbol": expected_bsym,
                "price_scale": expected_scale,
                "direction": direction,
                "entry_side": "BUY" if direction == "LONG" else "SELL",
                "exit_side": "SELL" if direction == "LONG" else "BUY",
                "entry_price": float(pos_record.get("entry_price") or 0.0),
                "initial_sl": float(pos_record.get("stop_loss") or pos_record.get("sl_price") or 0.0),
                "current_sl": float(pos_record.get("stop_loss") or pos_record.get("sl_price") or 0.0),
                "tp1_price": float(pos_record.get("tp1_price") or 0.0),
                "tp2_price": float(pos_record.get("tp2_price") or 0.0),
                "risk_usd": float(pos_record.get("binance_risk_usd") or self.max_risk_usd),
                "opened_at_ms": int(pos_record.get("binance_opened_at_ms") or (time.time() * 1000) - 60000),
                "tp1_hit": False,
                "tp2_hit": False,
                "trailing_level": 0.0,
                "peak_price": float(pos_record.get("entry_price") or 0.0),
                "status": "OPEN",
            }
            self.positions[trade_id] = rec

        bsym = rec["binance_symbol"]
        scale = float(rec.get("price_scale", 1.0) or 1.0)
        positions_map = client.get_positions_detailed()
        if positions_map is None:
            return None  # Fail-closed on exchange API outage

        live_pos = positions_map.get(bsym)
        live_amt = float((live_pos or {}).get("amt") or 0.0)
        if live_amt <= 0.0:
            # Cancel any dangling limit/algo orders before accounting close
            if hasattr(client, "cancel_open_orders"):
                client.cancel_open_orders(bsym)
            result = self._compute_realized_close(client, rec)
            rec["status"] = "CLOSED"
            rec["closed_at_iso"] = datetime.now(timezone.utc).isoformat()
            self._save_positions()
            return result

        # Position still open: verify STOP_MARKET protection
        has_sl = client.has_active_stop_loss(bsym) if hasattr(client, "has_active_stop_loss") else True
        if has_sl is False:
            logger.warning("Active STOP_MARKET missing for %s; restoring SL at %s.", bsym, rec["current_sl"])
            if not self._replace_stop_loss_algo(client, rec, float(rec["current_sl"])):
                if hasattr(client, "_emergency_flatten"):
                    client._emergency_flatten(bsym, rec["exit_side"], "SL_RESTORE_FAIL", "Could not restore SL")
                return None

        mark_scaled = float((live_pos or {}).get("mark_price") or 0.0)
        if mark_scaled <= 0:
            px = client.get_futures_market_price(bsym, rec["exit_side"])
            mark_scaled = float(px or 0.0)
        mark_unscaled = mark_scaled / scale if (scale > 0 and mark_scaled > 0) else 0.0

        be_just_moved = False
        if mark_unscaled > 0:
            is_long = rec["direction"] == "LONG"
            tp1 = float(rec["tp1_price"])
            tp2 = float(rec["tp2_price"])
            entry = float(rec["entry_price"])
            init_sl = float(rec["initial_sl"])
            risk_dist = abs(entry - init_sl)
            initial_qty = float(rec.get("initial_qty") or live_amt)
            rec["initial_qty"] = initial_qty

            # Track extreme favorable price for trailing stop
            prev_peak = float(rec.get("peak_price") or entry)
            if prev_peak <= 0:
                prev_peak = mark_unscaled
            rec["peak_price"] = max(prev_peak, mark_unscaled) if is_long else min(prev_peak, mark_unscaled)

            # 1. Detect TP1 (1.0 R) reached -> %50 partial close + stage %25 TP2 limit
            tp1_reached = (tp1 > 0) and ((mark_unscaled >= tp1) if is_long else (mark_unscaled <= tp1))
            peak_reached_tp1 = (tp1 > 0) and ((float(rec["peak_price"]) >= tp1) if is_long else (0 < float(rec["peak_price"]) <= tp1))
            tp1_filled_on_exch = bool(rec.get("tp1_order_id") and live_amt <= initial_qty * 0.75)
            if not rec.get("tp1_hit") and (tp1_reached or peak_reached_tp1 or tp1_filled_on_exch):
                rec["tp1_hit"] = True
                # If no TP1 limit was staged (e.g. small notional), close 50% at market when TP1 hits
                if not rec.get("tp1_order_id") and live_amt > initial_qty * 0.65:
                    filt = getattr(client, "symbol_filters", {}).get(bsym, {})
                    min_qty = float(filt.get("min_qty", 0.001) or 0.001)
                    min_notional = float(filt.get("min_notional", 5.0) or 5.0)
                    close_50 = float(client.format_quantity(bsym, initial_qty * 0.50))
                    if close_50 >= min_qty and (live_amt - close_50) >= min_qty and (close_50 * mark_scaled) >= min_notional:
                        client._request(
                            "POST",
                            "/fapi/v1/order",
                            params={
                                "symbol": bsym,
                                "side": rec["exit_side"],
                                "type": "MARKET",
                                "quantity": client._api_qty(bsym, close_50),
                                "reduceOnly": "true",
                            },
                            signed=True,
                        )
                        live_amt = max(0.0, live_amt - close_50)

                if not rec.get("tp2_order_id") and tp2 > 0:
                    filt = getattr(client, "symbol_filters", {}).get(bsym, {})
                    min_qty = float(filt.get("min_qty", 0.001) or 0.001)
                    min_notional = float(filt.get("min_notional", 5.0) or 5.0)
                    # Close 25% of initial position at TP2 (liquidity pool), leaving 25% trailing runner
                    tp2_qty = float(client.format_quantity(bsym, min(live_amt * 0.50, initial_qty * 0.25)))
                    tp2_scaled = float(client.format_price(bsym, tp2 * scale))
                    if tp2_qty >= min_qty and (live_amt - tp2_qty) >= min_qty and (tp2_qty * tp2_scaled) >= min_notional:
                        tp2_resp = client._request(
                            "POST",
                            "/fapi/v1/order",
                            params={
                                "symbol": bsym,
                                "side": rec["exit_side"],
                                "type": "LIMIT",
                                "timeInForce": "GTC",
                                "quantity": client._api_qty(bsym, tp2_qty),
                                "price": client._api_price(bsym, tp2_scaled),
                                "reduceOnly": "true",
                                "newClientOrderId": f"MGL_TP2_{uuid.uuid4().hex[:8]}",
                            },
                            signed=True,
                        )
                        if isinstance(tp2_resp, dict) and "orderId" in tp2_resp:
                            rec["tp2_order_id"] = tp2_resp["orderId"]
                self._save_positions()

            # 1B. Persistent Break-Even SL Enforcement (retries every cycle until exchange SL is confirmed at/better than BE)
            cur_sl = float(rec.get("current_sl") or 0.0)
            sl_at_or_better_than_be = (cur_sl >= entry) if is_long else (0 < cur_sl <= entry)
            if rec.get("tp1_hit") and not rec.get("tp2_hit") and entry > 0 and (not rec.get("be_moved") or not sl_at_or_better_than_be):
                ideal_be = entry * (1.0010 if is_long else 0.9990)
                min_be = entry * (1.0002 if is_long else 0.9998)
                cand_be = ideal_be
                if is_long and mark_unscaled <= ideal_be * 1.0005:
                    cand_be = min_be
                elif (not is_long) and mark_unscaled >= ideal_be * 0.9995:
                    cand_be = min_be
                if self._replace_stop_loss_algo(client, rec, cand_be, mark_price_scaled=mark_scaled):
                    rec["be_moved"] = True
                    be_just_moved = True
                    logger.info("Break-Even SL locked for %s (%s) at %s", bsym, rec["direction"], rec["current_sl"])
                    self._save_positions()

            # 2. Detect TP2 (Liquidity Pool) reached -> %25 closed, remaining %25 transitions to Swing High/Low Trailing Stop
            tp2_reached = (tp2 > 0) and ((mark_unscaled >= tp2) if is_long else (mark_unscaled <= tp2))
            tp2_filled_on_exch = bool(rec.get("tp2_order_id") and live_amt <= initial_qty * 0.30)
            if rec.get("tp1_hit") and not rec.get("tp2_hit") and (tp2_reached or tp2_filled_on_exch):
                if not rec.get("tp2_order_id") and live_amt > initial_qty * 0.35:
                    filt = getattr(client, "symbol_filters", {}).get(bsym, {})
                    min_qty = float(filt.get("min_qty", 0.001) or 0.001)
                    min_notional = float(filt.get("min_notional", 5.0) or 5.0)
                    close_25 = float(client.format_quantity(bsym, min(live_amt * 0.50, initial_qty * 0.25)))
                    if close_25 >= min_qty and (live_amt - close_25) >= min_qty and (close_25 * mark_scaled) >= min_notional:
                        client._request(
                            "POST",
                            "/fapi/v1/order",
                            params={
                                "symbol": bsym,
                                "side": rec["exit_side"],
                                "type": "MARKET",
                                "quantity": client._api_qty(bsym, close_25),
                                "reduceOnly": "true",
                            },
                            signed=True,
                        )
                rec["tp2_hit"] = True
                rec["be_moved"] = True
                self._save_positions()

            # 3. Swing Low (LONG) / Swing High (SHORT) Trailing Stop for remaining 25% runner
            if rec.get("tp2_hit") and risk_dist > 0:
                candles = self.get_recent_candles(
                    raw_sym or bsym,
                    interval=self.structure_timeframe,
                    limit=self.structure_lookback_bars,
                )
                if candles:
                    cur_sl = float(rec.get("current_sl") or 0.0)
                    swing_sl = find_swing_trailing_stop(
                        candles,
                        rec["direction"],
                        cur_sl,
                        mark_unscaled,
                        pivot_left=self.swing_pivot_left,
                        pivot_right=self.swing_pivot_right,
                    )
                    if swing_sl is not None:
                        if self._replace_stop_loss_algo(client, rec, swing_sl, mark_price_scaled=mark_scaled):
                            trail_r = ((swing_sl - entry) * (1.0 if is_long else -1.0)) / risk_dist
                            rec["trailing_level"] = round(max(float(rec.get("trailing_level") or 0.0), trail_r), 2)
                            self._save_positions()

        return {
            "closed": False,
            "live_amt": live_amt,
            "tp1_hit": bool(rec.get("tp1_hit")),
            "tp2_hit": bool(rec.get("tp2_hit")),
            "be_moved": bool(rec.get("be_moved")),
            "be_just_moved": be_just_moved,
            "current_sl": float(rec.get("current_sl") or 0.0),
            "trailing_level": float(rec.get("trailing_level") or 0.0),
        }

    def reconcile_positions(self, open_positions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Compare Megalord open BINANCE positions against live Binance Futures."""
        client = self._ensure_client()
        if client is None or not self.is_ready():
            return {"status": "skipped", "open_count": 0}
        details = client.get_positions_detailed()
        if details is None:
            return {"status": "unavailable", "open_count": 0}
        live_syms = {sym: info for sym, info in details.items() if float(info.get("amt") or 0.0) > 0}
        tracked = {
            self.resolve_binance_symbol(str(p.get("symbol") or ""))[0]
            for p in open_positions
            if p.get("venue") == "BINANCE" and p.get("status") == "OPEN"
        }
        untracked = [sym for sym in live_syms if sym not in tracked]
        if untracked:
            logger.warning("Untracked live Binance Futures positions present: %s", untracked)
        return {"status": "ok", "live_symbols": sorted(live_syms.keys()), "untracked": untracked}

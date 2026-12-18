"""Fail-closed MT5 execution and risk-based volume sizing."""
from __future__ import annotations

import logging
import math
import os
import time
from decimal import Decimal
from typing import Dict, Any, Optional
from megalord.types import GLOBAL_EXECUTION_WHITELIST
from megalord.firewall.risk_firewall import MegalordRiskFirewall

try:
    import MetaTrader5 as mt5
except ImportError:  # Allows unit-testing pure sizing decisions off Windows/MT5.
    mt5 = None  # type: ignore[assignment]

logger = logging.getLogger("Megalord.MT5Executor")
MEGALORD_MAGIC_NUMBER = 202699

# Pre-submission execution whitelist (None = All symbols allowed)
GLOBAL_EXECUTION_WHITELIST = None

LIVE_EXECUTION_HARD_DISABLED = False
DEFAULT_FIVE_PERCENTERS_TERMINAL = r"C:\Program Files\Five Percent Online MetaTrader 5\terminal64.exe"


class MegalordMT5Executor:
    def __init__(
        self,
        target_account: int = 26735345,
        base_risk_pct: float = 0.50,
        terminal_path: Optional[str] = None,
        expected_server: Optional[str] = None,
        demo_only: bool = False,
        forbidden_accounts: Optional[list[int]] = None,
    ):
        self.target_account = int(target_account or 26735345)
        self.base_risk_pct = float(base_risk_pct)
        self.magic = MEGALORD_MAGIC_NUMBER
        self.expected_server = str(expected_server).strip() if expected_server else None
        self.demo_only = bool(demo_only)
        self.forbidden_accounts = {int(x) for x in (forbidden_accounts or [])}
        default_term = (
            r"C:\Program Files\MetaTrader 5\terminal64.exe"
            if self.demo_only
            else DEFAULT_FIVE_PERCENTERS_TERMINAL
        )
        self.terminal_path = str(
            terminal_path or os.getenv("MT5_TERMINAL_PATH") or default_term
        ).strip()

    @staticmethod
    def _is_crypto_symbol(symbol: str) -> bool:
        return MegalordRiskFirewall.resolve_asset_category(symbol) == "CRYPTO"

    def resolve_mt5_symbol(self, symbol: str) -> str:
        raw = str(symbol or "").upper().replace("/", "").replace("-", "").replace("_", "").strip()
        if not raw or mt5 is None:
            return str(symbol or "").strip()
        if mt5.symbol_info(raw) is not None:
            return raw
        alias_groups = {
            "NAS100": ("NAS100", "NDX100", "USTEC", "US100", "USTECH100"),
            "NDX100": ("NDX100", "NAS100", "USTEC", "US100", "USTECH100"),
            "USTEC": ("USTEC", "NAS100", "NDX100", "US100"),
            "US30": ("US30", "DJ30", "DJI30", "WALLST30"),
            "SPX500": ("SPX500", "US500", "SP500"),
            "US500": ("US500", "SPX500", "SP500"),
            "GER40": ("GER40", "DE40", "DAX40"),
            "UK100": ("UK100", "FTSE100"),
            "XAUUSD": ("XAUUSD", "GOLD"),
            "XAGUSD": ("XAGUSD", "SILVER"),
        }
        candidates = alias_groups.get(raw, (raw,))
        for cand in candidates:
            if mt5.symbol_info(cand) is not None:
                return cand
        try:
            all_syms = mt5.symbols_get() or []
        except Exception:
            all_syms = []
        for s in all_syms:
            name = str(getattr(s, "name", "") or "")
            up = name.upper()
            for cand in candidates:
                if up == cand or up.startswith(cand):
                    return name
        return str(symbol or "").strip()

    def ensure_connected(self) -> bool:
        if LIVE_EXECUTION_HARD_DISABLED or int(self.target_account) <= 0:
            logger.critical("LIVE EXECUTION HARD-DISABLED: Invalid or disabled MT5 target account (%s).", self.target_account)
            return False
        if int(self.target_account) in self.forbidden_accounts:
            logger.critical("SAFETY LOCK: Target MT5 account #%s is explicitly forbidden; refusing to connect.", self.target_account)
            return False
        if self.demo_only and "five percent" in self.terminal_path.lower():
            logger.critical("SAFETY LOCK: Five Percenters terminal path (%s) blocked in demo_only mode.", self.terminal_path)
            return False
        if mt5 is None:
            logger.error("MetaTrader5 package is unavailable; live execution is disabled.")
            return False
        initialized = False
        try:
            if self.terminal_path and os.path.exists(self.terminal_path):
                initialized = bool(mt5.initialize(path=self.terminal_path))
            else:
                initialized = bool(mt5.initialize())
        except TypeError:
            initialized = bool(mt5.initialize())
        if not initialized:
            logger.error("MT5 initialize failed: %s", mt5.last_error())
            return False
        acc = mt5.account_info()
        if not acc:
            logger.error("Could not fetch account info from MT5.")
            return False
        if int(acc.login) in self.forbidden_accounts:
            logger.critical("SAFETY LOCK: Connected MT5 account #%s is forbidden (The5ers guard); refusing to trade.", acc.login)
            return False
        if int(acc.login) != int(self.target_account):
            logger.error("Target account mismatch: expected #%s, found #%s; refusing to trade.", self.target_account, acc.login)
            return False
        acc_server = str(getattr(acc, "server", "") or "").strip()
        if self.expected_server and acc_server.lower() != self.expected_server.lower():
            logger.error("MT5 server mismatch: expected '%s', found '%s'; refusing to trade.", self.expected_server, acc_server)
            return False
        if self.demo_only:
            if "fivepercent" in acc_server.lower() or "five percent" in acc_server.lower():
                logger.critical("SAFETY LOCK: FivePercenters server '%s' blocked in demo_only mode.", acc_server)
                return False
            demo_mode_const = int(getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0))
            if hasattr(acc, "trade_mode") and int(getattr(acc, "trade_mode", -1)) != demo_mode_const:
                logger.critical("SAFETY LOCK: MT5 account #%s is NOT a DEMO account (trade_mode=%s); refusing to trade.", acc.login, getattr(acc, "trade_mode", None))
                return False
        if hasattr(acc, "trade_allowed") and not bool(getattr(acc, "trade_allowed")):
            logger.error("MT5 AutoTrading/trade_allowed is False for account #%s; refusing to trade.", acc.login)
            return False
        if not math.isfinite(float(getattr(acc, "equity", 0.0))) or float(acc.equity) <= 0:
            logger.error("Account equity is unavailable or invalid; refusing to trade.")
            return False
        return True

    @staticmethod
    def _valid_price(value: Any) -> bool:
        try:
            x = float(value)
            return math.isfinite(x) and x > 0
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _volume_digits(step: float) -> int:
        normalized = Decimal(str(step)).normalize()
        return max(0, -normalized.as_tuple().exponent)

    @staticmethod
    def _floor_to_step(volume: float, step: float) -> float:
        # A small epsilon handles binary floating-point noise without rounding up.
        units = math.floor((volume / step) + 1e-10)
        return round(units * step, MegalordMT5Executor._volume_digits(step))

    def calculate_lot_size(self, symbol: str, entry_price: float, sl_price: float, risk_mult: float = 1.0) -> Optional[float]:
        """Return a broker-valid volume that cannot exceed the configured risk budget.

        None means the trade is not safely sizeable. There is deliberately no
        default/minimum-lot fallback.
        """
        if mt5 is None:
            logger.error("MT5 package unavailable; cannot calculate verified risk.")
            return None

        try:
            entry = float(entry_price)
            stop = float(sl_price)
            multiplier = float(risk_mult)
            base_pct = float(self.base_risk_pct)
        except (TypeError, ValueError):
            logger.error("Invalid entry, stop, or risk multiplier for %s.", symbol)
            return None

        if not math.isfinite(entry) or entry <= 0 or not math.isfinite(stop) or stop <= 0 or entry == stop:
            logger.error("Invalid entry/SL geometry for %s: entry=%s SL=%s.", symbol, entry_price, sl_price)
            return None
        if not math.isfinite(multiplier) or multiplier <= 0 or not math.isfinite(base_pct) or base_pct <= 0:
            logger.error("Invalid risk percentage/multiplier for %s.", symbol)
            return None

        acc = mt5.account_info()
        if not acc:
            logger.error("Account info unavailable; refusing to size %s.", symbol)
            return None
        equity = getattr(acc, "equity", None)
        if not self._valid_price(equity):
            logger.error("Account equity missing or invalid; refusing to size %s.", symbol)
            return None

        sym_info = mt5.symbol_info(symbol)
        if not sym_info:
            logger.error("Symbol metadata unavailable for %s; refusing to size.", symbol)
            return None

        tick_size = getattr(sym_info, "trade_tick_size", None)
        volume_min = getattr(sym_info, "volume_min", None)
        volume_max = getattr(sym_info, "volume_max", None)
        volume_step = getattr(sym_info, "volume_step", None)
        for label, value in (("tick_size", tick_size), ("volume_min", volume_min), ("volume_max", volume_max), ("volume_step", volume_step)):
            try:
                valid = math.isfinite(float(value)) and float(value) > 0
            except (TypeError, ValueError):
                valid = False
            if not valid:
                logger.error("Missing/invalid %s for %s; refusing to size.", label, symbol)
                return None
        tick_size = float(tick_size)
        volume_min = float(volume_min)
        volume_max = float(volume_max)
        volume_step = float(volume_step)
        if volume_max < volume_min or volume_step > volume_max:
            logger.error("Inconsistent broker volume constraints for %s.", symbol)
            return None

        # Direction-specific MT5 profit calculation uses account-currency P/L and
        # the broker's contract specification, avoiding assumptions about tick value.
        if stop < entry:
            order_type = mt5.ORDER_TYPE_BUY
        else:
            order_type = mt5.ORDER_TYPE_SELL
        try:
            one_lot_pnl = mt5.order_calc_profit(order_type, symbol, 1.0, entry, stop)
        except Exception as exc:
            logger.error("order_calc_profit failed for %s: %s", symbol, exc)
            return None
        if one_lot_pnl is None:
            logger.error("Broker could not calculate stop-loss P/L for %s; refusing to size.", symbol)
            return None
        try:
            loss_per_lot = abs(float(one_lot_pnl))
        except (TypeError, ValueError):
            loss_per_lot = 0.0
        if not math.isfinite(loss_per_lot) or loss_per_lot <= 0:
            logger.error("Invalid loss-per-lot result for %s: %r.", symbol, one_lot_pnl)
            return None

        risk_cash = float(equity) * (base_pct * multiplier / 100.0)
        if not math.isfinite(risk_cash) or risk_cash <= 0:
            logger.error("Calculated risk budget is invalid for %s.", symbol)
            return None

        raw_volume = risk_cash / loss_per_lot
        if not math.isfinite(raw_volume) or raw_volume <= 0:
            logger.error("Calculated volume is invalid for %s.", symbol)
            return None
        # Always round down. Never round to nearest and never raise to broker minimum.
        volume = min(volume_max, self._floor_to_step(raw_volume, volume_step))
        if volume + 1e-12 < volume_min:
            logger.warning(
                "Trade rejected for %s: safe volume %.8f is below broker minimum %.8f (risk budget %.2f).",
                symbol, volume, volume_min, risk_cash,
            )
            return None

        # Verify the actual normalized volume against broker-calculated loss.
        # Step down if broker P/L rounding makes the risk slightly exceed budget.
        tolerance = max(1e-8, risk_cash * 1e-9)
        while volume + 1e-12 >= volume_min:
            try:
                planned_pnl = mt5.order_calc_profit(order_type, symbol, volume, entry, stop)
            except Exception:
                planned_pnl = None
            if planned_pnl is None:
                logger.error("Could not verify risk at final volume for %s; refusing to size.", symbol)
                return None
            planned_loss = abs(float(planned_pnl))
            if math.isfinite(planned_loss) and planned_loss <= risk_cash + tolerance:
                logger.info(
                    "Risk sizing %s: equity=%.2f budget=%.2f stop_loss=%.2f volume=%.8f",
                    symbol, float(equity), risk_cash, planned_loss, volume,
                )
                return volume
            volume = self._floor_to_step(volume - volume_step, volume_step)

        logger.warning("No broker-valid volume for %s satisfies the risk budget; trade rejected.", symbol)
        return None

    def _valid_order_geometry(self, direction: str, entry: float, sl: float, tp: float, min_rr: float = 0.50) -> bool:
        side = str(direction).upper()
        if side not in ("LONG", "BUY", "SHORT", "SELL"):
            logger.error("Unsupported order direction %r.", direction)
            return False
        if not self._valid_price(entry) or not self._valid_price(sl) or not self._valid_price(tp):
            logger.error("Entry, SL, and TP must all be finite positive prices.")
            return False
        is_buy = side in ("LONG", "BUY")
        if is_buy and not (sl < entry < tp):
            logger.error("Invalid LONG geometry: require SL < entry < TP (SL=%s entry=%s TP=%s).", sl, entry, tp)
            return False
        if not is_buy and not (tp < entry < sl):
            logger.error("Invalid SHORT geometry: require TP < entry < SL (TP=%s entry=%s SL=%s).", tp, entry, sl)
            return False
        sl_dist = abs(float(entry) - float(sl))
        tp_dist = abs(float(tp) - float(entry))
        rr = (tp_dist / sl_dist) if sl_dist > 0 else 0.0
        if sl_dist <= 0 or (rr < float(min_rr) and not math.isclose(rr, float(min_rr), rel_tol=1e-9, abs_tol=1e-9)):
            logger.error(
                "Order geometry rejected: R:R ratio %.3f is below required minimum %.2f (Risk=%.5f, Reward=%.5f).",
                rr, float(min_rr), sl_dist, tp_dist
            )
            return False
        return True

    def _prepare_symbol_and_tick(self, symbol: str):
        sym_info = mt5.symbol_info(symbol)
        if not sym_info:
            logger.error("Cannot trade symbol %s: broker metadata not found.", symbol)
            return None, None
        if not getattr(sym_info, "visible", True):
            if not mt5.symbol_select(symbol, True):
                logger.error("Could not select symbol %s in Market Watch.", symbol)
                return None, None
            sym_info = mt5.symbol_info(symbol)
            if not sym_info:
                return None, None
        tick = mt5.symbol_info_tick(symbol)
        if not tick or not self._valid_price(getattr(tick, "bid", None)) or not self._valid_price(getattr(tick, "ask", None)):
            logger.error("Live bid/ask unavailable for %s.", symbol)
            return None, None
        return sym_info, tick

    def get_market_quality_context(self, symbol: str, direction: str) -> Optional[Dict[str, float]]:
        """Return a fresh broker quote for pre-trade spread and entry-drift checks."""
        if self._is_crypto_symbol(symbol):
            logger.warning("Refusing MT5 quote lookup for CRYPTO symbol %s.", symbol)
            return None
        if not self.ensure_connected():
            return None
        broker_symbol = self.resolve_mt5_symbol(symbol)
        norm_sym = broker_symbol.upper().replace("/", "").replace("-", "").replace("_", "").strip()
        if GLOBAL_EXECUTION_WHITELIST is not None and norm_sym not in GLOBAL_EXECUTION_WHITELIST:
            logger.critical("FINAL FIREWALL VETO: Refusing to place market order for unwhitelisted symbol %s!", broker_symbol)
            return None
        sym_info, tick = self._prepare_symbol_and_tick(broker_symbol)
        if not sym_info or not tick:
            return None
        side = str(direction).upper()
        if side not in ("LONG", "BUY", "SHORT", "SELL"):
            return None
        bid, ask = float(tick.bid), float(tick.ask)
        spread = ask - bid
        point = getattr(sym_info, "point", None)
        if not math.isfinite(spread) or spread < 0 or not self._valid_price(point):
            logger.error("Invalid live spread/point for %s.", symbol)
            return None
        executable_price = ask if side in ("LONG", "BUY") else bid
        return {
            "current_price": executable_price,
            "spread_price": spread,
            "spread_points": spread / float(point),
            "point": float(point),
        }

    def _check_margin(self, symbol: str, order_type: int, volume: float, price: float) -> bool:
        acc = mt5.account_info()
        if not acc:
            logger.error("Account info unavailable during margin check.")
            return False
        try:
            required = mt5.order_calc_margin(order_type, symbol, volume, price)
        except Exception as exc:
            logger.error("Margin calculation failed for %s: %s", symbol, exc)
            return False
        if required is None or not math.isfinite(float(required)) or float(required) < 0:
            logger.error("Margin requirement unavailable for %s.", symbol)
            return False
        free_margin = getattr(acc, "margin_free", None)
        if free_margin is None or not math.isfinite(float(free_margin)) or float(free_margin) < float(required):
            logger.error("Insufficient or unknown free margin for %s: required=%s free=%s.", symbol, required, free_margin)
            return False
        return True

    def place_market_order(
        self,
        symbol: str,
        direction: str,
        sl_price: float,
        tp_price: float,
        risk_mult: float = 1.0,
        comment: str = "Megalord_Live",
    ) -> Optional[Dict[str, Any]]:
        if self._is_crypto_symbol(symbol):
            logger.critical("DOMAIN GUARD: Refusing CRYPTO symbol %s on MT5 executor.", symbol)
            return None
        if not self.ensure_connected():
            return None
        broker_symbol = self.resolve_mt5_symbol(symbol)
        norm_sym = broker_symbol.upper().replace("/", "").replace("-", "").replace("_", "").strip()
        if GLOBAL_EXECUTION_WHITELIST is not None and norm_sym not in GLOBAL_EXECUTION_WHITELIST:
            logger.critical("FINAL FIREWALL VETO: Refusing to place market order for unwhitelisted symbol %s!", broker_symbol)
            return None
        sym_info, tick = self._prepare_symbol_and_tick(broker_symbol)
        if not sym_info or not tick:
            return None
        side = str(direction).upper()
        if side not in ("LONG", "BUY", "SHORT", "SELL"):
            logger.error("Unsupported order direction %r.", direction)
            return None
        is_buy = side in ("LONG", "BUY")
        order_type = mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL
        entry_price = float(tick.ask if is_buy else tick.bid)
        if not self._valid_order_geometry(side, entry_price, sl_price, tp_price):
            return None
        lot = self.calculate_lot_size(broker_symbol, entry_price, sl_price, risk_mult)
        if lot is None:
            logger.warning("Order rejected before submission: safe lot sizing failed for %s.", broker_symbol)
            return None
        if not self._check_margin(broker_symbol, order_type, lot, entry_price):
            return None
        res = self._send_single_deal(broker_symbol, order_type, entry_price, lot, float(sl_price), float(tp_price), comment)
        if not res:
            return None
        logger.info("Live order placed: ticket=%s symbol=%s lot=%s price=%s", res["ticket"], broker_symbol, lot, res["price"])
        return {**res, "symbol": broker_symbol, "direction": direction, "comment": comment}

    def place_twin_market_orders(
        self,
        symbol: str,
        direction: str,
        sl_price: float,
        tp1_price: float,
        tp2_price: float,
        risk_mult: float = 1.0,
        comment: str = "MGL",
    ) -> Optional[Dict[str, Any]]:
        """Place two risk-budgeted legs when both can meet broker minimum volume."""
        if self._is_crypto_symbol(symbol):
            logger.critical("DOMAIN GUARD: Refusing CRYPTO symbol %s on MT5 twin order executor.", symbol)
            return None
        if not self.ensure_connected():
            return None
        symbol = self.resolve_mt5_symbol(symbol)
        norm_sym = symbol.upper().replace("/", "").replace("-", "").replace("_", "").strip()
        if GLOBAL_EXECUTION_WHITELIST is not None and norm_sym not in GLOBAL_EXECUTION_WHITELIST:
            logger.critical("FINAL FIREWALL VETO: Refusing to place market order for unwhitelisted symbol %s!", symbol)
            return None
        sym_info, tick = self._prepare_symbol_and_tick(symbol)
        if not sym_info or not tick:
            return None
        side = str(direction).upper()
        if side not in ("LONG", "BUY", "SHORT", "SELL"):
            logger.error("Unsupported order direction %r.", direction)
            return None
        is_buy = side in ("LONG", "BUY")
        order_type = mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL
        entry_price = float(tick.ask if is_buy else tick.bid)
        if not self._valid_order_geometry(side, entry_price, sl_price, tp2_price, min_rr=2.00):
            return None
        if not self._valid_order_geometry(side, entry_price, sl_price, tp1_price, min_rr=0.60):
            logger.error("Twin order rejected: TP1 geometry is invalid or collapsed R:R.")
            return None

        total_lot = self.calculate_lot_size(symbol, entry_price, sl_price, risk_mult)
        if total_lot is None:
            logger.warning("Twin order rejected before submission: safe lot sizing failed for %s.", symbol)
            return None
        step = float(getattr(sym_info, "volume_step", 0.0) or 0.0)
        min_lot = float(getattr(sym_info, "volume_min", 0.0) or 0.0)
        if step <= 0 or min_lot <= 0:
            logger.error("Invalid broker volume step/minimum for %s.", symbol)
            return None
        if not self._check_margin(symbol, order_type, total_lot, entry_price):
            return None

        # If both legs cannot independently meet minimum volume, place one order
        # with the total risk-approved volume. Never increase volume to force a split.
        if total_lot < (2.0 * min_lot - 1e-12):
            single = self._send_single_deal(symbol, order_type, entry_price, total_lot, float(sl_price), float(tp2_price), f"{comment}_SINGLE")
            if not single:
                return None
            return {
                "leg1_ticket": single["ticket"], "leg1_vol": total_lot, "leg1_tp": tp2_price,
                "leg2_ticket": None, "leg2_vol": 0.0, "leg2_tp": tp2_price,
                "entry_price": single["price"], "sl_price": sl_price, "total_lot": total_lot,
                "is_split": False,
            }

        leg1_lot = self._floor_to_step(total_lot / 2.0, step)
        leg2_lot = self._floor_to_step(total_lot - leg1_lot, step)
        if leg1_lot < min_lot or leg2_lot < min_lot or leg1_lot + leg2_lot > total_lot + 1e-10:
            logger.error("Safe twin split could not satisfy broker constraints for %s.", symbol)
            return None

        if not self._check_margin(symbol, order_type, leg1_lot, entry_price):
            return None
        res1 = self._send_single_deal(symbol, order_type, entry_price, leg1_lot, float(sl_price), float(tp1_price), f"{comment}_L1")
        if not res1:
            logger.error("TP1 leg failed for %s.", symbol)
            return None

        tick2 = mt5.symbol_info_tick(symbol)
        if not tick2:
            logger.error("Could not refresh tick for TP2 leg %s; first leg remains open.", symbol)
            return {
                "leg1_ticket": res1["ticket"], "leg1_vol": leg1_lot, "leg1_tp": tp1_price,
                "leg2_ticket": None, "leg2_vol": 0.0, "leg2_tp": tp2_price,
                "entry_price": res1["price"], "sl_price": sl_price,
                "total_lot": leg1_lot, "is_split": False, "partial_execution": True,
            }
        entry2 = float(tick2.ask if is_buy else tick2.bid)
        if not self._valid_order_geometry(side, entry2, sl_price, tp2_price, min_rr=2.00):
            logger.error("Price moved past valid TP2/SL geometry after TP1 leg; second leg not sent.")
            return {
                "leg1_ticket": res1["ticket"], "leg1_vol": leg1_lot, "leg1_tp": tp1_price,
                "leg2_ticket": None, "leg2_vol": 0.0, "leg2_tp": tp2_price,
                "entry_price": res1["price"], "sl_price": sl_price,
                "total_lot": leg1_lot, "is_split": False, "partial_execution": True,
            }
        if not self._check_margin(symbol, order_type, leg2_lot, entry2):
            logger.error("TP2 leg margin check failed after TP1 leg; first leg remains open.")
            return {
                "leg1_ticket": res1["ticket"], "leg1_vol": leg1_lot, "leg1_tp": tp1_price,
                "leg2_ticket": None, "leg2_vol": 0.0, "leg2_tp": tp2_price,
                "entry_price": res1["price"], "sl_price": sl_price,
                "total_lot": leg1_lot, "is_split": False, "partial_execution": True,
            }
        res2 = self._send_single_deal(symbol, order_type, entry2, leg2_lot, float(sl_price), 0.0, f"{comment}_L2")
        if not res2:
            logger.error("TP2 leg failed after TP1 leg opened for %s.", symbol)
            return {
                "leg1_ticket": res1["ticket"], "leg1_vol": leg1_lot, "leg1_tp": tp1_price,
                "leg2_ticket": None, "leg2_vol": 0.0, "leg2_tp": tp2_price,
                "entry_price": res1["price"], "sl_price": sl_price,
                "total_lot": leg1_lot, "is_split": False, "partial_execution": True,
            }

        return {
            "leg1_ticket": res1["ticket"], "leg1_vol": leg1_lot, "leg1_tp": tp1_price,
            "leg2_ticket": res2["ticket"], "leg2_vol": leg2_lot, "leg2_tp": tp2_price,
            "entry_price": res1["price"], "sl_price": sl_price,
            "total_lot": leg1_lot + leg2_lot, "is_split": True,
        }

    def _find_filled_position(self, ticket: int, symbol: str, volume: float, order_type: int):
        """Find the filled position without guessing across unrelated positions."""
        positions = mt5.positions_get(ticket=int(ticket))
        if positions:
            return positions[0]
        positions = mt5.positions_get(symbol=symbol)
        if not positions:
            return None
        expected_type = mt5.POSITION_TYPE_BUY if order_type == mt5.ORDER_TYPE_BUY else mt5.POSITION_TYPE_SELL
        sym_info = mt5.symbol_info(symbol)
        step = float(getattr(sym_info, "volume_step", 0.0) or 0.0) if sym_info else 0.0
        tolerance = max(1e-8, step / 2.0)
        candidates = []
        for pos in positions:
            try:
                if int(getattr(pos, "magic", -1)) != self.magic:
                    continue
                if int(getattr(pos, "type", -1)) != int(expected_type):
                    continue
                if float(getattr(pos, "volume", 0.0)) + tolerance < float(volume):
                    continue
                candidates.append(pos)
            except (TypeError, ValueError):
                continue
        return candidates[0] if len(candidates) == 1 else None

    def _verify_or_restore_stop_loss(self, ticket: int, symbol: str, volume: float, order_type: int, expected_sl: float) -> bool:
        """Verify broker-side SL after fill; repair it or attempt a position-specific emergency close."""
        expected_sl = float(expected_sl)
        sym_info = mt5.symbol_info(symbol)
        point = float(getattr(sym_info, "point", 0.0) or 0.0) if sym_info else 0.0
        tolerance = max(point * 0.5, 1e-8)
        position = None
        for _ in range(5):
            position = self._find_filled_position(ticket, symbol, volume, order_type)
            if position is not None:
                break
            time.sleep(0.2)

        if position is None:
            logger.critical(
                "STOP-LOSS SAFETY FAILURE: order %s for %s was filled but its position cannot be located. "
                "Attempting ticket-specific emergency close; check MT5 immediately.",
                ticket, symbol,
            )
            tick = mt5.symbol_info_tick(symbol)
            if tick:
                close_is_sell = order_type == mt5.ORDER_TYPE_BUY
                close_request = {
                    "action": mt5.TRADE_ACTION_DEAL, "position": int(ticket), "symbol": symbol,
                    "volume": float(volume),
                    "type": mt5.ORDER_TYPE_SELL if close_is_sell else mt5.ORDER_TYPE_BUY,
                    "price": float(tick.bid if close_is_sell else tick.ask), "deviation": 20,
                    "magic": self.magic, "comment": "MGL_NO_SL_EMERGENCY_CLOSE",
                    "type_time": mt5.ORDER_TIME_GTC, "type_filling": mt5.ORDER_FILLING_IOC,
                }
                try:
                    close_result = mt5.order_send(close_request)
                    if close_result is None or close_result.retcode != mt5.TRADE_RETCODE_DONE:
                        close_request["type_filling"] = mt5.ORDER_FILLING_FOK
                        close_result = mt5.order_send(close_request)
                    if close_result is None or close_result.retcode != mt5.TRADE_RETCODE_DONE:
                        logger.critical("EMERGENCY CLOSE FAILED for unverified order %s: %s. MANUAL ACTION REQUIRED NOW.", ticket, close_result.comment if close_result else mt5.last_error())
                    else:
                        logger.critical("Emergency close executed for unverified order %s; verify terminal.", ticket)
                except Exception:
                    logger.exception("EMERGENCY CLOSE ERROR for order %s. MANUAL ACTION REQUIRED NOW.", ticket)
            else:
                logger.critical("No quote for emergency close of order %s. MANUAL ACTION REQUIRED NOW.", ticket)
            return False

        current_sl = float(getattr(position, "sl", 0.0) or 0.0)
        if current_sl > 0 and abs(current_sl - expected_sl) <= tolerance:
            return True

        position_ticket = int(getattr(position, "ticket", ticket))
        current_tp = float(getattr(position, "tp", 0.0) or 0.0)
        logger.error("Filled position %s on %s has missing/wrong SL (actual=%s expected=%s); attempting repair.", position_ticket, symbol, current_sl, expected_sl)
        repair_request = {"action": mt5.TRADE_ACTION_SLTP, "position": position_ticket, "symbol": symbol, "sl": expected_sl, "tp": current_tp}
        try:
            repair_result = mt5.order_send(repair_request)
        except Exception as exc:
            repair_result = None
            logger.error("SL repair request raised for position %s: %s", position_ticket, exc)

        if repair_result is not None and repair_result.retcode == mt5.TRADE_RETCODE_DONE:
            time.sleep(0.1)
            refreshed = mt5.positions_get(ticket=position_ticket)
            if refreshed:
                repaired_sl = float(getattr(refreshed[0], "sl", 0.0) or 0.0)
                if repaired_sl > 0 and abs(repaired_sl - expected_sl) <= tolerance:
                    logger.warning("Stop-loss restored and verified for position %s on %s.", position_ticket, symbol)
                    return True

        logger.critical("SL REPAIR FAILED for position %s on %s. Attempting emergency close; verify terminal immediately.", position_ticket, symbol)
        tick = mt5.symbol_info_tick(symbol)
        if tick:
            pos_type = int(getattr(position, "type", -1))
            close_is_sell = pos_type == int(mt5.POSITION_TYPE_BUY)
            close_request = {
                "action": mt5.TRADE_ACTION_DEAL, "position": position_ticket, "symbol": symbol,
                "volume": float(getattr(position, "volume", volume)),
                "type": mt5.ORDER_TYPE_SELL if close_is_sell else mt5.ORDER_TYPE_BUY,
                "price": float(tick.bid if close_is_sell else tick.ask), "deviation": 20,
                "magic": self.magic, "comment": "MGL_NO_SL_EMERGENCY_CLOSE",
                "type_time": mt5.ORDER_TIME_GTC, "type_filling": mt5.ORDER_FILLING_IOC,
            }
            try:
                close_result = mt5.order_send(close_request)
                if close_result is None or close_result.retcode != mt5.TRADE_RETCODE_DONE:
                    close_request["type_filling"] = mt5.ORDER_FILLING_FOK
                    close_result = mt5.order_send(close_request)
                if close_result is not None and close_result.retcode == mt5.TRADE_RETCODE_DONE:
                    logger.critical("Unprotected position %s emergency-close request executed.", position_ticket)
                else:
                    logger.critical("EMERGENCY CLOSE FAILED for unprotected position %s: %s. MANUAL ACTION REQUIRED NOW.", position_ticket, close_result.comment if close_result else mt5.last_error())
            except Exception:
                logger.exception("EMERGENCY CLOSE ERROR for unprotected position %s. MANUAL ACTION REQUIRED NOW.", position_ticket)
        else:
            logger.critical("Cannot fetch quote to emergency-close unprotected position %s. MANUAL ACTION REQUIRED NOW.", position_ticket)
        return False

    def _send_single_deal(self, symbol: str, order_type: int, price: float, volume: float, sl: float, tp: float, comment: str) -> Optional[Dict[str, Any]]:
        if self._is_crypto_symbol(symbol):
            logger.critical("DOMAIN GUARD: Refusing CRYPTO symbol %s on The 5%%ers MT5 executor (route CRYPTO to Binance).", symbol)
            return None
        request = {
            "action": mt5.TRADE_ACTION_DEAL, "symbol": symbol, "volume": float(volume),
            "type": order_type, "price": float(price), "sl": float(sl), "tp": float(tp),
            "deviation": 20, "magic": self.magic, "comment": comment[:31],
            "type_time": mt5.ORDER_TIME_GTC, "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = None
        for filling in (mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_FOK):
            request["type_filling"] = filling
            try:
                check = mt5.order_check(request)
            except Exception as exc:
                logger.error("Order pre-check raised for %s: %s; refusing to send.", symbol, exc)
                return None
            if check is None or getattr(check, "retcode", None) != 0:
                logger.error("Order pre-check rejected %s (fill=%s): %s; refusing this attempt.", symbol, filling, getattr(check, "comment", mt5.last_error()) if check is not None else mt5.last_error())
                continue
            try:
                result = mt5.order_send(request)
            except Exception as exc:
                logger.error("MT5 order_send raised for %s: %s", symbol, exc)
                result = None
            if result is not None and result.retcode == mt5.TRADE_RETCODE_DONE:
                break
            logger.warning("MT5 order send failed for %s (fill=%s): %s", symbol, filling, result.comment if result is not None else mt5.last_error())
            result = None
        if result is None:
            return None
        if not self._verify_or_restore_stop_loss(int(result.order), symbol, float(volume), order_type, float(sl)):
            logger.critical("Order %s on %s is NOT confirmed protected. Inspect MT5 positions and logs immediately.", result.order, symbol)
            return None
        executed_price = float(result.price) if (result and hasattr(result, "price") and float(result.price) > 0) else float(price)
        logger.info("Live order placed with verified SL: ticket=%s symbol=%s lot=%s price=%s SL=%s", result.order, symbol, volume, executed_price, sl)
        return {"ticket": result.order, "deal": result.deal, "volume": float(volume), "price": executed_price, "sl_verified": True}

    def close_position(self, ticket: int, comment: str = "MGL_CLOSE") -> tuple[bool, str]:
        """Closes an open MT5 position by ticket using TRADE_ACTION_DEAL. Returns (success, detail)."""
        if not self.ensure_connected():
            return False, "MT5 terminal not connected"
        pos = self.get_open_position(ticket)
        if pos is None:
            return True, f"Position #{ticket} already closed"
        symbol = str(pos.symbol)
        tick = mt5.symbol_info_tick(symbol)
        if not tick:
            return False, f"No live price tick for {symbol}"
        pos_type = int(pos.type)
        is_buy = (pos_type == int(mt5.POSITION_TYPE_BUY))
        close_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY
        close_price = float(tick.bid if is_buy else tick.ask)
        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "position": int(ticket),
            "symbol": symbol,
            "volume": float(pos.volume),
            "type": close_type,
            "price": close_price,
            "deviation": 25,
            "magic": self.magic,
            "comment": comment[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        res = mt5.order_send(req)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            req["type_filling"] = mt5.ORDER_FILLING_FOK
            res = mt5.order_send(req)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            err = res.comment if res else str(mt5.last_error())
            logger.critical("CLOSE_POSITION FAILED ticket=%s symbol=%s err=%s", ticket, symbol, err)
            return False, f"Broker rejected order: {err}"
        logger.info("CLOSE_POSITION SUCCESS ticket=%s symbol=%s price=%s comment=%s", ticket, symbol, res.price, comment)
        return True, f"Closed at {res.price}"

    def close_partial_position(self, ticket: int, fraction: float = 0.50, comment: str = "MGL_PARTIAL") -> tuple[bool, str]:
        """Partially closes an open MT5 position (e.g. 50% of leg2 = 25% of total at TP2 liquidity pool)."""
        if not self.ensure_connected():
            return False, "MT5 terminal not connected"
        pos = self.get_open_position(ticket)
        if pos is None:
            return False, f"Position #{ticket} not found"
        symbol = str(pos.symbol)
        sinfo = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)
        if not sinfo or not tick:
            return False, f"No symbol/tick info for {symbol}"
        step = float(getattr(sinfo, "volume_step", 0.01) or 0.01)
        vmin = float(getattr(sinfo, "volume_min", 0.01) or 0.01)
        cur_vol = float(pos.volume)
        raw_close = cur_vol * max(0.1, min(0.9, float(fraction)))
        close_vol = math.floor(raw_close / step) * step
        close_vol = round(close_vol, 4)
        rem_vol = round(cur_vol - close_vol, 4)
        if close_vol < vmin or rem_vol < vmin:
            return False, f"Volume {cur_vol} too small for partial split (min={vmin})"
        is_buy = (int(pos.type) == int(mt5.POSITION_TYPE_BUY))
        close_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY
        close_price = float(tick.bid if is_buy else tick.ask)
        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "position": int(ticket),
            "symbol": symbol,
            "volume": close_vol,
            "type": close_type,
            "price": close_price,
            "deviation": 25,
            "magic": self.magic,
            "comment": comment[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        res = mt5.order_send(req)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            req["type_filling"] = mt5.ORDER_FILLING_FOK
            res = mt5.order_send(req)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            err = res.comment if res else str(mt5.last_error())
            return False, f"Partial close rejected: {err}"
        logger.info("PARTIAL_CLOSE SUCCESS ticket=%s symbol=%s closed_vol=%s rem=%s price=%s", ticket, symbol, close_vol, rem_vol, res.price)
        return True, f"Closed {close_vol} at {res.price}"

    def modify_position_sl(self, ticket: int, symbol: str, new_sl: float, current_tp: float = 0.0) -> bool:
        if not self.ensure_connected():
            return False
        if not math.isfinite(float(new_sl)) or float(new_sl) <= 0:
            logger.error("Refusing to modify SL for %s #%s to non-positive value: %s", symbol, ticket, new_sl)
            return False
        req = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": int(ticket),
            "symbol": symbol,
            "sl": float(new_sl),
            "tp": float(current_tp) if current_tp > 0 else 0.0,
        }
        res = mt5.order_send(req)
        if res is not None and res.retcode == mt5.TRADE_RETCODE_DONE:
            logger.info("Position SL updated: ticket=%s symbol=%s SL=%s", ticket, symbol, new_sl)
            return True
        logger.warning("Position SL update failed #%s: %s", ticket, res.comment if res else mt5.last_error())
        return False

    def get_recent_candles(self, symbol: str, timeframe: str = "15m", count: int = 120) -> Optional[list[Dict[str, float]]]:
        """Fetch recent OHLC candles from MT5 for liquidity pool and swing high/low detection."""
        if self._is_crypto_symbol(symbol) or mt5 is None:
            return None
        if not self.ensure_connected():
            return None
        broker_symbol = self.resolve_mt5_symbol(symbol)
        tf_key = str(timeframe or "15m").strip().lower()
        tf_map = {
            "1m": getattr(mt5, "TIMEFRAME_M1", 1),
            "5m": getattr(mt5, "TIMEFRAME_M5", 5),
            "15m": getattr(mt5, "TIMEFRAME_M15", 15),
            "m15": getattr(mt5, "TIMEFRAME_M15", 15),
            "30m": getattr(mt5, "TIMEFRAME_M30", 30),
            "m30": getattr(mt5, "TIMEFRAME_M30", 30),
            "1h": getattr(mt5, "TIMEFRAME_H1", 16385),
            "h1": getattr(mt5, "TIMEFRAME_H1", 16385),
            "4h": getattr(mt5, "TIMEFRAME_H4", 16388),
            "h4": getattr(mt5, "TIMEFRAME_H4", 16388),
        }
        tf_const = tf_map.get(tf_key, getattr(mt5, "TIMEFRAME_M15", 15))
        try:
            rates = mt5.copy_rates_from_pos(broker_symbol, tf_const, 0, max(10, int(count)))
        except Exception as exc:
            logger.warning("MT5 copy_rates_from_pos failed for %s: %s", broker_symbol, exc)
            return None
        if rates is None or len(rates) == 0:
            return None
        candles: list[Dict[str, float]] = []
        for r in rates:
            try:
                candles.append({
                    "time": float(r["time"]),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                })
            except Exception:
                continue
        return candles or None

    def get_open_position(self, ticket: int) -> Optional[Any]:
        if not self.ensure_connected():
            return None
        positions = mt5.positions_get(ticket=int(ticket))
        return positions[0] if positions else None

    def get_position_close_deal(self, position_id: int) -> Optional[Dict[str, Any]]:
        if not self.ensure_connected():
            return None
        deals = mt5.history_deals_get(position=int(position_id))
        from megalord.live.deal_accounting import summarize_closed_position
        return summarize_closed_position(deals or (), position_id)

    def get_one_r_cash_verified(self) -> Optional[float]:
        """Return a measured reference, never the legacy display fallback."""
        if self.ensure_connected():
            acc = mt5.account_info()
            if acc and math.isfinite(float(getattr(acc, "equity", 0.0))) and float(acc.equity) > 0:
                value = float(acc.equity) * (self.base_risk_pct / 100.0)
                if math.isfinite(value) and value > 0:
                    return value
        return None

    def get_one_r_cash(self) -> float:
        """Legacy display reference. Fallback must not certify entry risk."""
        verified = self.get_one_r_cash_verified()
        return verified if verified is not None else 50.0


MT5Executor = MegalordMT5Executor

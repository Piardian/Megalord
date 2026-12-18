"""Megalord Risk Firewall enforcing Prop-Firm Worst-Case Daily Budget and Currency Cluster Caps."""
from __future__ import annotations

from typing import Dict, List, Any, Optional
from megalord.types import TradeSignal


class MegalordRiskFirewall:
    """
    Worst-Case Open Risk + Realized PnL Protection Firewall.
    Rule 4 & Faz 3.1:
      Total Daily Risk Exposure = Daily Realized Loss + sum(Open Positions Worst-Case SL Risk)
      If Total Daily Risk Exposure + new_signal_risk > max_daily_loss_pct (2.5%), REJECT.
      Currency / Asset cluster cap: Max 1.5R open risk per currency leg or asset class.
      Anti-Starvation Kuralı (Faz 3.1):
        Convexity_v2 (D1 Trend Runner) pozisyonları günlerce açık kalır. Gün içi (Intraday)
        motorların önünü açmak için: Intraday bir motor sinyal verdiğinde, açık Convexity_v2
        pozisyonlarının döviz kümelenmesi Intraday motorunun 1.5R'lık Intraday bütçesini bloke etmez!
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        cfg = config or {}
        firewall_cfg = cfg.get("firewall", {})
        self.max_daily_loss_pct = float(firewall_cfg.get("max_daily_loss_pct", 2.5))
        self.max_worst_case_exposure_pct = float(firewall_cfg.get("max_worst_case_exposure_pct", 2.5))
        self.engine_category_cap_enabled = bool(firewall_cfg.get("engine_category_cap_enabled", True))
        self.cluster_caps = firewall_cfg.get("currency_cluster_caps", {
            "USD": 1.5, "JPY": 1.5, "EUR": 1.5, "GBP": 1.5, "XAU": 1.5, "INDEX": 1.5, "CRYPTO": 1.5
        })

    @staticmethod
    def resolve_asset_category(symbol: str) -> str:
        """Kategoriyi belirler: CRYPTO, FOREX, COMMODITY, INDEX."""
        s = symbol.upper().replace("/", "").replace("-", "").replace("_", "")
        if "XAU" in s or "GOLD" in s or "XAG" in s or "SILVER" in s or "XTI" in s or "XBR" in s or "OIL" in s:
            return "COMMODITY"
        if any(name in s for name in ("NAS", "NQ", "US100", "SPX", "SP500", "ES", "INDEX", "DAX", "GER40", "US30", "DJI", "UK100")):
            return "INDEX"
        
        # Kripto tespiti (Hem majörler hem de tüm altcoin'ler)
        crypto_tokens = (
            "BTC", "ETH", "SOL", "XRP", "LTC", "DOG", "LINK", "ADA", "AVAX", "DOT", "NEAR", "SUI",
            "APT", "ARB", "OP", "FET", "RENDER", "TAO", "INJ", "TIA", "SEI", "WIF", "PEPE", "BONK",
            "SHIB", "FLOKI", "WLD", "ARKM", "PENDLE", "UNI", "AAVE", "BCH", "DASH", "CHZ", "RVN",
            "SAND", "GALA", "PENGU", "VIRTUAL", "XMR", "WLFI", "CUC",
            "BNB", "ZEC", "ENA", "TRX", "HBAR", "ONDO", "FIL", "ZRO", "ICP", "POL", "CAKE",
            "STRK", "RAY", "BLUR", "CRV", "ALGO", "ATOM", "MANA", "AXS", "DYDX", "JTO",
            "PYTH", "JUP", "RUNE", "KAVA", "HYPE", "XLM", "PUMP", "TRUMP", "ASTER", "LDO", "ORDI",
        )
        if any(tok in s for tok in crypto_tokens):
            return "CRYPTO"
        if s.endswith("USDT") or s.endswith("BUSD"):
            return "CRYPTO"
            
        # Geriye kalanlar Forex majör ve çaprazlardır
        return "FOREX"

    @staticmethod
    def resolve_venue(symbol: str) -> str:
        """Broker/venue izolasyonu: CRYPTO -> BINANCE, FOREX/COMMODITY/INDEX -> MT5."""
        return "BINANCE" if MegalordRiskFirewall.resolve_asset_category(symbol) == "CRYPTO" else "MT5"

    @staticmethod
    def resolve_cluster_legs(symbol: str) -> List[str]:
        s = symbol.upper().replace("/", "").replace("-", "").replace("_", "")
        category = MegalordRiskFirewall.resolve_asset_category(symbol)
        legs = []
        if category == "COMMODITY":
            legs.append("XAU" if ("XAU" in s or "GOLD" in s) else "COMMODITY")
            legs.append("USD")
        elif category == "INDEX":
            legs.append("INDEX")
            legs.append("USD")
        elif category == "CRYPTO":
            legs.append("CRYPTO")
            legs.append("EUR" if "EUR" in s else "USD")
        else:
            # FX currencies
            for cur in ("USD", "JPY", "EUR", "GBP", "CHF", "AUD", "CAD", "NZD"):
                if cur in s:
                    legs.append(cur)
        return sorted(set(legs))

    def evaluate_entry(
        self,
        candidate_signal: TradeSignal,
        allocated_risk_r: float,
        daily_realized_loss_r: float,
        open_positions: List[Dict[str, Any]]
    ) -> tuple[bool, str]:
        """
        Denetim A: Worst-Case Daily Drawdown
        Denetim B: Asset / Currency Cluster Cap (Intraday Anti-Starvation Destekli)
        """
        is_candidate_intraday = (candidate_signal.engine_name != "Convexity_v2")
        cand_venue = self.resolve_venue(candidate_signal.symbol)
        venue_positions = [
            p for p in open_positions
            if self.resolve_venue(str(p.get("symbol", ""))) == cand_venue
        ]

        # 1. Calculate current open worst-case SL risk for THIS broker/venue only
        current_open_worst_case_r = 0.0
        cluster_exposure: Dict[str, float] = {}

        for pos in venue_positions:
            pos_risk = float(pos.get("allocated_risk_r", pos.get("risk_r", 0.50)))
            is_be = bool(
                pos.get("is_breakeven", False)
                or pos.get("be_moved", False)
                or float(pos.get("trailing_level", 0.0) or 0.0) > 0
            )
            pos_is_convexity = (pos.get("engine_name") == "Convexity_v2")

            # Worst-case risk for daily drawdown
            worst_case_pos = 0.0 if is_be else pos_risk
            current_open_worst_case_r += worst_case_pos

            # Faz 3.1: Eğer aday sinyal bir Intraday motoruysa, açık Convexity_v2 pozisyonunun
            # cluster yükü Intraday motorunun döviz tavanını bloke etmez (Starvation Engeli).
            if is_candidate_intraday and pos_is_convexity:
                continue

            # Risk-free positions (Break-Even / Trailing Stop) carry 0.0R downside risk and do not consume cluster cap
            if is_be:
                continue

            sym = pos.get("symbol", "")
            legs = self.resolve_cluster_legs(sym)
            for leg in legs:
                cluster_exposure[leg] = cluster_exposure.get(leg, 0.0) + pos_risk

        # Check total daily risk exposure
        potential_total_loss_r = daily_realized_loss_r + current_open_worst_case_r + allocated_risk_r
        if potential_total_loss_r > self.max_daily_loss_pct:
            return False, (
                f"FIREWALL_DAILY_BUDGET_FULL ({cand_venue}): Potential daily loss ({potential_total_loss_r:.2f}R) "
                f"exceeds max daily budget ({self.max_daily_loss_pct:.2f}R). "
                f"[Realized: {daily_realized_loss_r:.2f}R, Open SL: {current_open_worst_case_r:.2f}R, New: {allocated_risk_r:.2f}R]"
            )

        # Check cluster caps and engine-specific limits
        cand_legs = self.resolve_cluster_legs(candidate_signal.symbol)
        cand_category = self.resolve_asset_category(candidate_signal.symbol)

        # 0. Engine-Specific Asset Allocation Cap (Model Başına Kategori Bazında Maksimum 1 Pozisyon Kuralı)
        # Bütün piyasalar dahil: Kripto, Forex, Emtia (Altın/Petrol vb.) ve Endeksler (Nasdaq vb.).
        # Her motor herhangi bir piyasa sınıfında aynı anda en fazla 1 adet pozisyon açabilir.
        # Böylece hiçbir motor (Trawma, Begonya00, Pragma, Stigma, CLT) masayı tek başına rehin alamaz.
        if self.engine_category_cap_enabled and cand_category in ("CRYPTO", "FOREX", "COMMODITY", "INDEX"):
            engine_category_count = 0
            engine_crypto_same_dir_count = 0
            for pos in open_positions:
                is_be = bool(
                    pos.get("is_breakeven", False)
                    or pos.get("be_moved", False)
                    or float(pos.get("trailing_level", 0.0) or 0.0) > 0
                )
                if is_be:
                    continue
                if pos.get("engine_name") == candidate_signal.engine_name:
                    pos_cat = self.resolve_asset_category(pos.get("symbol", ""))
                    if pos_cat == cand_category:
                        engine_category_count += 1
                        if pos.get("direction") == candidate_signal.direction:
                            engine_crypto_same_dir_count += 1
            max_cat_limit = 2 if (candidate_signal.engine_name == "Reading" and cand_category == "CRYPTO") else 1
            if engine_category_count >= max_cat_limit:
                return False, (
                    f"FIREWALL_ENGINE_{cand_category}_CAP_EXCEEDED: {candidate_signal.engine_name} already has {engine_category_count} "
                    f"active {cand_category.lower()} position(s) (Limit: {max_cat_limit} per engine)."
                )
            if candidate_signal.engine_name == "Reading" and cand_category == "CRYPTO" and engine_crypto_same_dir_count >= 2:
                return False, (
                    f"FIREWALL_ENGINE_CRYPTO_DIR_CAP_EXCEEDED: {candidate_signal.engine_name} already has {engine_crypto_same_dir_count} "
                    f"active {candidate_signal.direction} crypto position(s) (Limit: 2 same-direction)."
                )
        for leg in cand_legs:
            curr_leg_exp = cluster_exposure.get(leg, 0.0)
            max_leg = self.cluster_caps.get(leg, 1.5)
            if curr_leg_exp + allocated_risk_r > max_leg:
                return False, (
                    f"FIREWALL_CLUSTER_CAP_EXCEEDED: {leg} cluster exposure ({curr_leg_exp + allocated_risk_r:.2f}R) "
                    f"exceeds limit ({max_leg:.2f}R) [Current: {curr_leg_exp:.2f}R, New: {allocated_risk_r:.2f}R]"
                )

        return True, "FIREWALL_PASS"

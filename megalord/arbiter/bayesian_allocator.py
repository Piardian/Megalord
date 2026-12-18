"""Empirical-Bayes Expectancy Allocator and Correlated Factor Exposure Cap."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from megalord.firewall.risk_firewall import MegalordRiskFirewall


class EmpiricalBayesAllocator:
    """Adaptive portfolio-level capital allocator with shrinkage, quarantine, and factor caps."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        cfg = config or {}
        self.decay = float(cfg.get("decay", 0.94))
        self.prior_mean_r = float(cfg.get("prior_mean_r", 0.0))
        self.prior_strength = float(cfg.get("prior_strength", 10.0))
        self.quarantine_threshold_r = float(cfg.get("quarantine_threshold_r", -0.05))
        self.min_quarantine_samples = float(cfg.get("min_quarantine_samples", 6.0))
        self.slope = float(cfg.get("slope", 1.5))
        self.min_mult = float(cfg.get("min_mult", 0.35))
        self.max_mult = float(cfg.get("max_mult", 1.35))
        self.max_factor_risk_r = float(cfg.get("max_factor_risk_r", 1.5))
        # Mapping from (engine_name, asset_category) -> [weighted_sum_r, effective_weight]
        self._stats: Dict[Tuple[str, str], List[float]] = {}

    @staticmethod
    def _norm_symbol(symbol: str) -> str:
        return str(symbol).upper().replace("/", "").replace("-", "").replace("_", "").strip()

    @classmethod
    def directional_factors(cls, symbol: str, direction: str) -> List[str]:
        """Resolve signed directional macro/currency factors for correlated exposure limits."""
        norm = cls._norm_symbol(symbol)
        d_sign = 1 if str(direction).upper() == "LONG" else -1
        cat = MegalordRiskFirewall.resolve_asset_category(norm)
        factors: List[str] = []

        if cat == "CRYPTO":
            factors.append(f"{'+' if d_sign > 0 else '-'}CRYPTO_BETA")
            if norm.endswith("EUR"):
                factors.append(f"{'-' if d_sign > 0 else '+'}EUR")
            else:
                factors.append(f"{'-' if d_sign > 0 else '+'}USD")
            return factors

        if cat == "COMMODITY":
            base = "XAU" if ("XAU" in norm or "GOLD" in norm) else "COMMODITY"
            factors.append(f"{'+' if d_sign > 0 else '-'}{base}")
            factors.append(f"{'-' if d_sign > 0 else '+'}USD")
            return factors

        if cat == "INDEX":
            factors.append(f"{'+' if d_sign > 0 else '-'}INDEX_BETA")
            factors.append(f"{'-' if d_sign > 0 else '+'}USD")
            return factors

        # FOREX: standard 6-letter base+quote pair
        if len(norm) >= 6:
            base = norm[:3]
            quote = norm[3:6]
            factors.append(f"{'+' if d_sign > 0 else '-'}{base}")
            factors.append(f"{'-' if d_sign > 0 else '+'}{quote}")
        else:
            for leg in MegalordRiskFirewall.resolve_cluster_legs(norm):
                factors.append(f"{'+' if d_sign > 0 else '-'}{leg}")
        return sorted(set(factors))

    def record_outcome(self, engine_name: str, symbol: str, net_r: float) -> None:
        if not math.isfinite(float(net_r)):
            return
        cat = MegalordRiskFirewall.resolve_asset_category(self._norm_symbol(symbol))
        key = (str(engine_name), cat)
        prev_sum, prev_w = self._stats.get(key, [0.0, 0.0])
        self._stats[key] = [
            prev_sum * self.decay + float(net_r),
            prev_w * self.decay + 1.0,
        ]

    def shrunk_expectancy(self, engine_name: str, symbol: str) -> Tuple[float, float]:
        """Return (shrunk_expectancy_r, effective_sample_weight) for (engine, asset_category)."""
        cat = MegalordRiskFirewall.resolve_asset_category(self._norm_symbol(symbol))
        sum_r, eff_w = self._stats.get((str(engine_name), cat), [0.0, 0.0])
        denom = eff_w + self.prior_strength
        if denom <= 0.0:
            return self.prior_mean_r, eff_w
        mu_hat = (sum_r + self.prior_strength * self.prior_mean_r) / denom
        return float(mu_hat), float(eff_w)

    def evaluate_allocation(
        self,
        engine_name: str,
        symbol: str,
        direction: str,
        base_weight: float,
        active_positions: List[Dict[str, Any]],
    ) -> Tuple[bool, float, str, str]:
        """Apply shrinkage quarantine, expectancy scaling, and directional factor cap."""
        mu_hat, eff_w = self.shrunk_expectancy(engine_name, symbol)

        # 1. Negative-Edge Quarantine
        if eff_w >= self.min_quarantine_samples and mu_hat < self.quarantine_threshold_r:
            cat = MegalordRiskFirewall.resolve_asset_category(self._norm_symbol(symbol))
            return (
                False,
                0.0,
                "BAYESIAN_NEGATIVE_EDGE_QUARANTINE",
                f"({engine_name}, {cat}) quarantined: shrunk E[R]={mu_hat:+.3f}R < {self.quarantine_threshold_r:+.3f}R (w_eff={eff_w:.1f}).",
            )

        # 2. Continuous Expectancy Tilt
        tilt = max(self.min_mult, min(self.max_mult, 1.0 + self.slope * mu_hat))
        scaled_weight = float(base_weight) * tilt

        # 3. Directional Correlated Factor Exposure Cap
        factor_load: Dict[str, float] = {}
        for pos in active_positions:
            p_sym = str(pos.get("symbol", ""))
            p_dir = str(pos.get("direction", ""))
            if not p_sym or not p_dir:
                continue
            p_risk = float(pos.get("allocated_risk_r", pos.get("risk_mult", pos.get("risk_r", 1.0))))
            if not math.isfinite(p_risk) or p_risk <= 0.0:
                continue
            for fac in self.directional_factors(p_sym, p_dir):
                factor_load[fac] = factor_load.get(fac, 0.0) + p_risk

        cand_factors = self.directional_factors(symbol, direction)
        min_remaining = self.max_factor_risk_r
        limiting_factor = None
        for fac in cand_factors:
            rem = max(0.0, self.max_factor_risk_r - factor_load.get(fac, 0.0))
            if rem < min_remaining:
                min_remaining = rem
                limiting_factor = fac

        if scaled_weight > min_remaining:
            if min_remaining < 0.10:
                return (
                    False,
                    0.0,
                    "BAYESIAN_FACTOR_CAP_BLOCKED",
                    f"Directional factor {limiting_factor} saturated (remaining={min_remaining:.2f}R < 0.10R, cap={self.max_factor_risk_r:.2f}R).",
                )
            return (
                True,
                round(min_remaining, 4),
                "BAYESIAN_FACTOR_CAPPED",
                f"Bayesian tilt {tilt:.2f}x (E[R]={mu_hat:+.3f}R), clamped to {min_remaining:.2f}R by factor {limiting_factor}.",
            )

        return (
            True,
            round(scaled_weight, 4),
            "BAYESIAN_SCALED",
            f"Bayesian tilt {tilt:.2f}x (E[R]={mu_hat:+.3f}R, w_eff={eff_w:.1f}) -> {scaled_weight:.4f}R.",
        )

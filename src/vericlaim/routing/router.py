"""Complexity-based model router (Phase 3).

Simple claims -> small/fast model. Complex, contradictory, or
injection-flagged claims -> reasoning model. A semantic-cache hit
skips the model entirely (the service checks the cache first; the
router records why).

Cost is estimated from the configured per-1k-token rates. These are
estimates for the benchmark, not a billing API — the rates live in
``config.Settings`` so a benchmark run can pin them.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from vericlaim.config import settings
from vericlaim.routing.complexity import ComplexityScore


class ModelTier(str, Enum):
    SMALL = "small"
    REASONING = "reasoning"


@dataclass(frozen=True)
class RouteDecision:
    tier: ModelTier
    model: str
    reason: str


def estimate_cost_usd(model: str, *, prompt_tokens: int, completion_tokens: int) -> Decimal:
    """Estimated USD cost for a call. Deterministic extraction / cache hits are $0."""
    if model in ("deterministic", "cache", "none"):
        return Decimal("0")
    rate = (
        settings.reasoning_model_cost_per_1k
        if model == settings.reasoning_model
        else settings.small_model_cost_per_1k
    )
    total_tokens = Decimal(prompt_tokens + completion_tokens)
    return (total_tokens / Decimal(1000) * Decimal(str(rate))).quantize(Decimal("0.000001"))


def route(score: ComplexityScore) -> RouteDecision:
    """Route on complexity. Injection markers always escalate."""
    if score.injection_markers > 0 or score.score >= 0.5:
        return RouteDecision(
            tier=ModelTier.REASONING,
            model=settings.reasoning_model,
            reason=f"complexity={score.score:.2f}, injection_markers={score.injection_markers}",
        )
    return RouteDecision(
        tier=ModelTier.SMALL,
        model=settings.small_model,
        reason=f"complexity={score.score:.2f} below threshold",
    )


def route_for_claim(score: ComplexityScore, *, cache_hit: bool) -> RouteDecision:
    """Cache-aware routing: a hit means no model call is needed at all."""
    if cache_hit:
        return RouteDecision(
            tier=ModelTier.SMALL,
            model="cache",
            reason="semantic cache hit: policy interpretation reused, no model call",
        )
    return route(score)

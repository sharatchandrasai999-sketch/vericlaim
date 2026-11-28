"""Cost & latency engineering: complexity scoring, model routing,
semantic cache.

Order of operations per request (Phase 3):
1. Semantic cache lookup (policy / precedent) — a hit costs ~$0.
2. Complexity score — deterministic, from the input's messiness.
3. Route: simple -> small/fast model, complex / adversarial ->
   reasoning model.
4. Record exact tokens, latency, and USD cost on the result.
"""

from vericlaim.routing.cache import (
    HashingEmbedder,
    InMemorySemanticCache,
    SemanticCache,
    SentenceTransformerEmbedder,
)
from vericlaim.routing.complexity import ComplexityScore, score_claim
from vericlaim.routing.router import (
    ModelTier,
    RouteDecision,
    estimate_cost_usd,
    route,
    route_for_claim,
)

__all__ = [
    "ComplexityScore",
    "HashingEmbedder",
    "InMemorySemanticCache",
    "ModelTier",
    "RouteDecision",
    "SemanticCache",
    "SentenceTransformerEmbedder",
    "estimate_cost_usd",
    "route",
    "route_for_claim",
    "score_claim",
]

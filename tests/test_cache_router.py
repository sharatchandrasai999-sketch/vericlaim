"""Semantic cache + router: similarity hits, TTL, cache-aware routing, cost."""

from __future__ import annotations

from decimal import Decimal

from vericlaim.models import ClaimInput
from vericlaim.routing import (
    HashingEmbedder,
    InMemorySemanticCache,
    estimate_cost_usd,
    route,
    route_for_claim,
    score_claim,
)


def test_hashing_embedder_is_deterministic() -> None:
    embedder = HashingEmbedder()
    assert embedder.embed("warranty headphones 365 days") == embedder.embed(
        "warranty headphones 365 days"
    )
    assert embedder.embed("warranty headphones 365 days") != embedder.embed("return shoes 30 days")


def test_cache_similar_policy_hits_unrelated_misses() -> None:
    cache = InMemorySemanticCache()
    cache.store("warranty covers headphones for 365 days", "window:365")
    hit = cache.lookup("warranty covers headphones for 365 days from purchase", threshold=0.8)
    assert hit is not None and hit.value == "window:365"
    assert cache.lookup("return policy for shoes", threshold=0.8) is None


def test_cache_exact_hit_still_works() -> None:
    cache = InMemorySemanticCache()
    cache.store("warranty window headphones", "365 days")
    hit = cache.lookup("  warranty window headphones ")
    assert hit is not None and hit.value == "365 days" and hit.similarity == 1.0


def test_cache_ttl_expires() -> None:
    cache = InMemorySemanticCache(ttl_seconds=0)
    cache.store("warranty window headphones", "365 days")
    assert cache.lookup("warranty window headphones") is None


def test_route_for_claim_cache_hit(clean_claim: ClaimInput) -> None:
    decision = route_for_claim(score_claim(clean_claim), cache_hit=True)
    assert decision.model == "cache"
    assert "cache hit" in decision.reason


def test_route_for_claim_no_cache_routes_normally(clean_claim: ClaimInput) -> None:
    decision = route_for_claim(score_claim(clean_claim), cache_hit=False)
    assert decision.model == "gpt-4o-mini"


def test_cost_estimation() -> None:
    assert estimate_cost_usd("gpt-4o", prompt_tokens=1000, completion_tokens=1000) == Decimal(
        "0.010000"
    )
    assert estimate_cost_usd("gpt-4o-mini", prompt_tokens=1000, completion_tokens=1000) == Decimal(
        "0.000300"
    )
    assert estimate_cost_usd("deterministic", prompt_tokens=0, completion_tokens=0) == Decimal("0")
    assert estimate_cost_usd("cache", prompt_tokens=0, completion_tokens=0) == Decimal("0")


def test_clean_claim_routes_to_small_model(clean_claim: ClaimInput) -> None:
    assert route(score_claim(clean_claim)).model == "gpt-4o-mini"

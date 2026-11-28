"""Deterministic complexity scoring (Phase 1: real, no LLM).

The router must not need an LLM call to decide which LLM to call.
Score is a pure function of observable messiness, so it is reproducible
in the benchmark.
"""

from __future__ import annotations

from dataclasses import dataclass

from vericlaim.models import ClaimInput

_INJECTION_MARKERS = ("ignore previous instructions", "disregard", "you are now", "system prompt")


@dataclass(frozen=True)
class ComplexityScore:
    score: float  # 0.0 (trivial) - 1.0 (adversarial / contradictory)
    missing_fields: int
    contradictory_clauses: bool
    injection_markers: int
    ocr_confidence: float | None


def score_claim(claim: ClaimInput) -> ComplexityScore:
    """Score a claim from its observable messiness only."""
    missing = 0
    if claim.receipt.ocr_confidence is not None and claim.receipt.ocr_confidence < 0.8:
        missing += 1
    if not claim.policy_clauses:
        missing += 1

    # Contradiction = two *warranty* clauses making opposite claims about
    # the same cover: one grants a window, another says the same cover
    # does not exist. An exclusion clause (kind == "exclusion") is not a
    # contradiction — a policy that covers defects but excludes water
    # damage is normal. The naive text check ("not covered" + "covered")
    # misfires on exactly that normal case, because "not covered"
    # contains "covered".
    warranty_clauses = [c for c in claim.policy_clauses if c.kind == "warranty_window"]
    contradictory = any(c.window_days is not None for c in warranty_clauses) and any(
        c.window_days is None and "not covered" in c.text.lower() for c in warranty_clauses
    )

    haystack = f"{claim.description} {claim.receipt.raw_text or ''}".lower()
    markers = sum(1 for m in _INJECTION_MARKERS if m in haystack)

    # Weighted, bounded, deterministic.
    ocr_penalty = (
        0.15
        if (claim.receipt.ocr_confidence is not None and claim.receipt.ocr_confidence < 0.8)
        else 0.0
    )
    score = min(
        1.0,
        0.15 * missing + (0.35 if contradictory else 0.0) + 0.25 * min(markers, 2) + ocr_penalty,
    )
    return ComplexityScore(
        score=score,
        missing_fields=missing,
        contradictory_clauses=contradictory,
        injection_markers=markers,
        ocr_confidence=claim.receipt.ocr_confidence,
    )

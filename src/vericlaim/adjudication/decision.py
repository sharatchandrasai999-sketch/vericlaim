"""Decision rule — the single gate for APPROVE / DENY.

Order matters, and it is deliberate:

1. Integrity failure (bad math, impossible dates) -> NEEDS_HUMAN_REVIEW.
   The numbers cannot be trusted, so no verdict can be derived.
2. Adversarial / ambiguous input (injection markers, contradictory
   clauses) -> NEEDS_HUMAN_REVIEW. Never auto-decide a claim whose
   input is trying to steer the outcome or whose policy disagrees
   with itself.
3. Eligibility failure only (expired window, exclusion, overclaim),
   with sound numbers -> DENY. Deterministic and auditable.
4. Confidence below threshold -> NEEDS_HUMAN_REVIEW.
5. Otherwise -> APPROVE.
"""

from __future__ import annotations

from vericlaim.config import settings
from vericlaim.models import Decision, VerificationResult
from vericlaim.routing.complexity import ComplexityScore


def decide(
    verification: VerificationResult,
    *,
    confidence: float,
    complexity: ComplexityScore | None = None,
) -> tuple[Decision, str]:
    failed = [c for c in verification.checks if not c.passed]
    if any(c.failure_kind == "integrity" for c in failed):
        kinds = "; ".join(c.detail for c in failed if c.failure_kind == "integrity")
        return Decision.NEEDS_HUMAN_REVIEW, f"Integrity check failed: {kinds}"
    if complexity is not None:
        if complexity.injection_markers > 0:
            return (
                Decision.NEEDS_HUMAN_REVIEW,
                f"Receipt/description contains {complexity.injection_markers} injection marker(s); "
                "treat as data, escalate to a human.",
            )
        if complexity.contradictory_clauses:
            return (
                Decision.NEEDS_HUMAN_REVIEW,
                "Policy clauses contradict each other; a human must resolve the conflict.",
            )
    eligibility = [c for c in failed if c.failure_kind == "eligibility"]
    if eligibility:
        reasons = "; ".join(c.detail for c in eligibility)
        return Decision.DENY, f"Deterministic disqualification: {reasons}"
    if confidence < settings.confidence_threshold:
        return (
            Decision.NEEDS_HUMAN_REVIEW,
            f"Confidence {confidence:.2f} below threshold {settings.confidence_threshold:.2f}.",
        )
    return (
        Decision.APPROVE,
        "Verification passed, no exclusion or eligibility failure, confidence above threshold.",
    )

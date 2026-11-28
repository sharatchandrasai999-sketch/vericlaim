"""Verification engine: runs every rule, aggregates the verdict.

``passed`` is True only if *every* check passes. A single failed check
is a discrepancy, and a discrepancy blocks auto-approval — it does not
get averaged away by a confidence score. Whether the failure routes to
DENY or to human review is decided by the failure kinds; see
``adjudication.decision``.
"""

from __future__ import annotations

from vericlaim.models import ClaimInput, VerificationResult
from vericlaim.verification.rules import (
    check_amount_claimed,
    check_claim_window,
    check_exclusion,
    check_line_item_sums,
    check_total_math,
)


def verify_claim(claim: ClaimInput) -> VerificationResult:
    checks = [
        check_line_item_sums(claim),
        check_total_math(claim),
        check_claim_window(claim),
        check_exclusion(claim),
        check_amount_claimed(claim),
    ]
    discrepancies = [c.check_id for c in checks if not c.passed]
    return VerificationResult(
        claim_id=claim.claim_id,
        passed=all(c.passed for c in checks),
        checks=checks,
        discrepancies=discrepancies,
    )

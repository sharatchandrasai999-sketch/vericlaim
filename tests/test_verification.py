"""Deterministic verifier: the 100%-catch-rate claim starts here."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from vericlaim.models import ClaimInput
from vericlaim.verification import verify_claim


def test_clean_claim_passes(clean_claim: ClaimInput) -> None:
    result = verify_claim(clean_claim)
    assert result.passed is True
    assert result.discrepancies == []


def test_line_item_sum_mismatch_is_caught(clean_claim: ClaimInput) -> None:
    clean_claim.receipt.line_items[0].total = Decimal("89.00")
    result = verify_claim(clean_claim)
    assert result.passed is False
    assert any(c.check_id == "line_item_sums" and not c.passed for c in result.checks)


def test_total_math_mismatch_is_caught(clean_claim: ClaimInput) -> None:
    clean_claim.receipt.total = Decimal("999.00")
    result = verify_claim(clean_claim)
    assert result.passed is False
    assert any(c.check_id == "total_math" and not c.passed for c in result.checks)


def test_expired_warranty_is_caught(clean_claim: ClaimInput) -> None:
    clean_claim.claim_date = date(2027, 6, 1)  # 507 days after purchase, window 365
    result = verify_claim(clean_claim)
    assert result.passed is False
    assert any(c.check_id == "claim_window" and not c.passed for c in result.checks)


def test_claim_before_purchase_is_caught(clean_claim: ClaimInput) -> None:
    clean_claim.claim_date = date(2025, 12, 1)
    result = verify_claim(clean_claim)
    assert result.passed is False

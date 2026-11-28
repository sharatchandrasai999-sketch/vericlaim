"""Schemas: money is Decimal, confidence is bounded, decisions are an enum."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vericlaim.models import AdjudicationResult, Decision, VerificationResult


def test_confidence_is_bounded() -> None:
    with pytest.raises(ValidationError):
        AdjudicationResult(
            claim_id="CLM-001",
            decision=Decision.NEEDS_HUMAN_REVIEW,
            state="NEEDS_HUMAN_REVIEW",
            confidence=1.5,
            verification=VerificationResult(claim_id="CLM-001", passed=False),
            rationale="test",
        )


def test_decision_must_be_a_known_value() -> None:
    with pytest.raises(ValidationError):
        AdjudicationResult(
            claim_id="CLM-001",
            decision="MAYBE",  # type: ignore[arg-type]
            state="NEEDS_HUMAN_REVIEW",
            confidence=0.5,
            verification=VerificationResult(claim_id="CLM-001", passed=False),
            rationale="test",
        )

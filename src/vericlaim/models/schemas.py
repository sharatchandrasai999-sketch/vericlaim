"""Pydantic v2 schemas — the typed contract layer.

Rules enforced here, before any LLM or rule engine sees the data:
- Money is ``Decimal``, never float. ``total`` must equal ``subtotal + tax``
  is checked by the *verifier* (a business rule), not by parsing.
- Dates are real ``date`` objects; date arithmetic lives in verification.
- Confidence is bounded to [0, 1].
- ``Decision`` can only be APPROVE / DENY / NEEDS_HUMAN_REVIEW.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class ClaimType(str, Enum):
    BILLING_DISPUTE = "billing_dispute"
    WARRANTY_CLAIM = "warranty_claim"
    RETURN_DENIAL = "return_denial"


class Decision(str, Enum):
    APPROVE = "APPROVE"
    DENY = "DENY"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"


class ClaimState(str, Enum):
    RECEIVED = "RECEIVED"
    EXTRACTING = "EXTRACTING"
    VERIFYING = "VERIFYING"
    DECIDED = "DECIDED"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"
    CLOSED = "CLOSED"


class LineItem(BaseModel):
    name: str = Field(min_length=1)
    quantity: int = Field(ge=1)
    unit_price: Decimal = Field(ge=Decimal("0"))
    total: Decimal = Field(ge=Decimal("0"))


class Receipt(BaseModel):
    receipt_id: str = Field(min_length=1)
    merchant: str = Field(min_length=1)
    purchase_date: date
    line_items: list[LineItem] = Field(min_length=1)
    subtotal: Decimal = Field(ge=Decimal("0"))
    tax: Decimal = Field(ge=Decimal("0"))
    total: Decimal = Field(ge=Decimal("0"))
    currency: str = "USD"
    raw_text: str | None = None
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class PolicyClause(BaseModel):
    clause_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    kind: str = Field(min_length=1)  # e.g. warranty_window, exclusion, return_window
    window_days: int | None = Field(default=None, ge=0)
    applies_to: str | None = None


class ClaimInput(BaseModel):
    claim_id: str = Field(min_length=1)
    claim_type: ClaimType
    claim_date: date
    receipt: Receipt
    policy_clauses: list[PolicyClause] = Field(default_factory=list)
    description: str = Field(min_length=1)
    amount_claimed: Decimal = Field(ge=Decimal("0"))


class VerificationCheck(BaseModel):
    check_id: str
    name: str
    passed: bool
    detail: str
    # What a failure *means* for the verdict. Integrity = the numbers
    # cannot be trusted (human review). Eligibility = the numbers are
    # sound and a clear rule disqualifies the claim (deterministic DENY).
    # None on a passing check.
    failure_kind: Literal["integrity", "eligibility"] | None = None


class VerificationResult(BaseModel):
    claim_id: str
    passed: bool
    checks: list[VerificationCheck] = Field(default_factory=list)
    discrepancies: list[str] = Field(default_factory=list)


class CostRecord(BaseModel):
    model: str = "none"
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost_usd: Decimal = Decimal("0")
    cache_hit: bool = False


class RawClaimRequest(BaseModel):
    """The raw, messy inputs a customer actually sends — before any
    parsing or extraction. This is the Phase 3 end-to-end entry point."""

    claim_id: str = Field(min_length=1)
    claim_type: ClaimType = ClaimType.WARRANTY_CLAIM
    claim_date: date
    receipt_text: str = Field(min_length=1)
    policy_text: str = Field(min_length=1)
    description: str = Field(min_length=1)
    amount_claimed: Decimal = Field(ge=Decimal("0"))


class AdjudicationResult(BaseModel):
    claim_id: str
    decision: Decision
    state: ClaimState
    confidence: float = Field(ge=0.0, le=1.0)
    verification: VerificationResult
    rationale: str
    cost: CostRecord = Field(default_factory=CostRecord)
    latency_ms: float = Field(default=0.0, ge=0.0)
    model_used: str | None = None
    audit_trail: list[str] = Field(default_factory=list)

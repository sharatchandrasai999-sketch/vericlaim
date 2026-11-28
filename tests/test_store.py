"""SQLite store: persistence, review queue, review transition, metrics."""

from __future__ import annotations

import pytest

from vericlaim.api.store import SQLiteClaimStore
from vericlaim.errors import InvalidTransitionError
from vericlaim.models import (
    AdjudicationResult,
    ClaimState,
    CostRecord,
    Decision,
    VerificationResult,
)


def _result(claim_id: str, decision: Decision) -> AdjudicationResult:
    state = (
        ClaimState.NEEDS_HUMAN_REVIEW
        if decision == Decision.NEEDS_HUMAN_REVIEW
        else ClaimState.DECIDED
    )
    return AdjudicationResult(
        claim_id=claim_id,
        decision=decision,
        state=state,
        confidence=0.9,
        verification=VerificationResult(claim_id=claim_id, passed=True, checks=[]),
        rationale="test",
        cost=CostRecord(model="deterministic"),
        latency_ms=1.5,
    )


def test_save_and_get_round_trip() -> None:
    store = SQLiteClaimStore(":memory:")
    store.save(_result("CLM-1", Decision.APPROVE), raw_input={"claim_id": "CLM-1"})
    record = store.get("CLM-1")
    assert record is not None
    assert record["decision"] == "APPROVE"
    assert record["state"] == "DECIDED"
    assert record["raw_input"] == {"claim_id": "CLM-1"}
    assert record["review_status"] == "pending"


def test_review_queue_only_lists_pending_reviews() -> None:
    store = SQLiteClaimStore(":memory:")
    store.save(_result("CLM-1", Decision.NEEDS_HUMAN_REVIEW))
    store.save(_result("CLM-2", Decision.APPROVE))
    store.save(_result("CLM-3", Decision.NEEDS_HUMAN_REVIEW))
    assert [r["claim_id"] for r in store.review_queue()] == ["CLM-1", "CLM-3"]


def test_review_closes_claim_and_records_reviewer() -> None:
    store = SQLiteClaimStore(":memory:")
    store.save(_result("CLM-1", Decision.NEEDS_HUMAN_REVIEW))
    record = store.review("CLM-1", final_decision=Decision.DENY, reviewer="alice", note="expired")
    assert record["state"] == "CLOSED"
    assert record["final_decision"] == "DENY"
    assert record["reviewer"] == "alice"
    assert record["review_status"] == "reviewed"
    assert any("alice" in entry for entry in record["audit_trail"])
    assert store.review_queue() == []


def test_review_rejects_non_reviewable_claim() -> None:
    store = SQLiteClaimStore(":memory:")
    store.save(_result("CLM-1", Decision.APPROVE))
    with pytest.raises(InvalidTransitionError):
        store.review("CLM-1", final_decision=Decision.DENY, reviewer="alice")
    with pytest.raises(KeyError):
        store.review("CLM-404", final_decision=Decision.DENY, reviewer="alice")


def test_metrics_aggregates() -> None:
    store = SQLiteClaimStore(":memory:")
    store.save(_result("CLM-1", Decision.APPROVE))
    store.save(_result("CLM-2", Decision.NEEDS_HUMAN_REVIEW))
    metrics = store.metrics()
    assert metrics["total_claims"] == 2
    assert metrics["by_decision"] == {"APPROVE": 1, "NEEDS_HUMAN_REVIEW": 1}
    assert metrics["human_review_pending"] == 1
    assert metrics["human_review_rate"] == 0.5
    assert metrics["p95_latency_ms"] == 1.5

"""Adjudication service: end-to-end on the real Phase 2 cases.

The headline test runs all 55 generated cases through the full
pipeline (ingest -> cache -> route -> deterministic extract -> verify
-> decide) in deterministic mode — no API key, $0 — and requires every
verdict to match ground truth. If this test ever goes red, the engine
and the dataset disagree, and the benchmark in Phase 4 would be
measuring a broken pipeline.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from vericlaim.adjudication import AdjudicationService
from vericlaim.api.main import app
from vericlaim.models import RawClaimRequest

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"


def _load_cases() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(CASES_DIR.glob("VC-*.json"))]


def _request(case: dict) -> RawClaimRequest:
    return RawClaimRequest(
        claim_id=case["case_id"],
        claim_type=case["claim_type"],
        claim_date=date.fromisoformat(case["claim_date"]),
        receipt_text=case["receipt_text"],
        policy_text=case["policy_text"],
        description=case["description"],
        amount_claimed=Decimal(case["amount_claimed"]),
    )


def test_all_55_cases_match_ground_truth() -> None:
    service = AdjudicationService()
    mismatches = []
    for case in _load_cases():
        result = service.adjudicate_raw(_request(case))
        if result.decision.value != case["ground_truth"]["decision"]:
            mismatches.append(
                (
                    case["case_id"],
                    case["archetype"],
                    case["ground_truth"]["decision"],
                    result.decision.value,
                    result.rationale,
                )
            )
        assert result.cost.cost_usd == Decimal("0"), case["case_id"]
        assert result.audit_trail, case["case_id"]
    assert mismatches == [], mismatches


def test_cache_hits_on_second_pass() -> None:
    service = AdjudicationService()
    cases = _load_cases()
    for case in cases:
        service.adjudicate_raw(_request(case))
    hits = sum(1 for case in cases if service.adjudicate_raw(_request(case)).cost.cache_hit)
    assert hits > 0


def test_api_raw_endpoint_matches_ground_truth() -> None:
    case = json.loads((CASES_DIR / "VC-001.json").read_text())
    client = TestClient(app)
    response = client.post(
        "/v1/claims/adjudicate-raw",
        json={
            "claim_id": case["case_id"],
            "claim_type": case["claim_type"],
            "claim_date": case["claim_date"],
            "receipt_text": case["receipt_text"],
            "policy_text": case["policy_text"],
            "description": case["description"],
            "amount_claimed": case["amount_claimed"],
        },
    )
    assert response.status_code == 200
    assert response.json()["decision"] == case["ground_truth"]["decision"]

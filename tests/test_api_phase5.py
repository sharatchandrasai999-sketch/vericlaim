"""Phase 5 API: persistence, review queue, metrics, dashboard."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vericlaim.adjudication import AdjudicationService
from vericlaim.api import routes
from vericlaim.api.main import app
from vericlaim.api.store import SQLiteClaimStore

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"


@pytest.fixture()
def client() -> TestClient:
    routes._store = SQLiteClaimStore(":memory:")
    routes._service = AdjudicationService()
    return TestClient(app)


def _case_payload(case_id: str) -> dict:
    case = json.loads((CASES_DIR / f"{case_id}.json").read_text())
    return {
        "claim_id": case["case_id"],
        "claim_type": case["claim_type"],
        "claim_date": case["claim_date"],
        "receipt_text": case["receipt_text"],
        "policy_text": case["policy_text"],
        "description": case["description"],
        "amount_claimed": case["amount_claimed"],
    }


def test_adjudicate_raw_persists_and_get_returns_it(client: TestClient) -> None:
    response = client.post("/v1/claims/adjudicate-raw", json=_case_payload("VC-001"))
    assert response.status_code == 200
    assert response.json()["decision"] == "APPROVE"
    stored = client.get("/v1/claims/VC-001")
    assert stored.status_code == 200
    assert stored.json()["decision"] == "APPROVE"
    assert stored.json()["raw_input"]["claim_id"] == "VC-001"
    assert client.get("/v1/claims/VC-404").status_code == 404


def test_review_flow_closes_a_review_case(client: TestClient) -> None:
    client.post("/v1/claims/adjudicate-raw", json=_case_payload("VC-027"))
    queue = client.get("/v1/review-queue").json()
    assert [r["claim_id"] for r in queue] == ["VC-027"]
    review = client.post(
        "/v1/claims/VC-027/review",
        json={"decision": "DENY", "reviewer": "alice", "note": "math does not reconcile"},
    )
    assert review.status_code == 200
    assert review.json()["state"] == "CLOSED"
    assert review.json()["final_decision"] == "DENY"
    assert client.get("/v1/review-queue").json() == []
    # Second review is a conflict.
    again = client.post("/v1/claims/VC-027/review", json={"decision": "APPROVE", "reviewer": "bob"})
    assert again.status_code == 409


def test_review_rejects_non_reviewable_and_unknown(client: TestClient) -> None:
    client.post("/v1/claims/adjudicate-raw", json=_case_payload("VC-001"))
    body = {"decision": "DENY", "reviewer": "alice"}
    assert client.post("/v1/claims/VC-001/review", json=body).status_code == 409
    assert client.post("/v1/claims/VC-404/review", json=body).status_code == 404


def test_metrics_and_prometheus(client: TestClient) -> None:
    client.post("/v1/claims/adjudicate-raw", json=_case_payload("VC-001"))
    client.post("/v1/claims/adjudicate-raw", json=_case_payload("VC-027"))
    metrics = client.get("/v1/metrics").json()
    assert metrics["total_claims"] == 2
    assert metrics["human_review_pending"] == 1
    assert metrics["by_decision"] == {"APPROVE": 1, "NEEDS_HUMAN_REVIEW": 1}
    prom = client.get("/metrics")
    assert prom.status_code == 200
    assert "vericlaim_claims_total 2" in prom.text
    assert 'vericlaim_claims_by_decision{decision="APPROVE"} 1' in prom.text


def test_dashboard_serves_html(client: TestClient) -> None:
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "VeriClaim" in response.text
    assert "review-queue" in response.text
    assert client.get("/").status_code == 200

"""API routes (Phase 5).

- ``POST /v1/claims/adjudicate`` — structured ``ClaimInput`` in, verdict out.
- ``POST /v1/claims/adjudicate-raw`` — messy raw texts in, verdict out.
- ``GET /v1/claims/{claim_id}`` / ``GET /v1/claims`` — stored results.
- ``GET /v1/review-queue`` — pending NEEDS_HUMAN_REVIEW claims, oldest first.
- ``POST /v1/claims/{claim_id}/review`` — a human closes a review with
  APPROVE or DENY, with reviewer + note recorded in the audit trail.
- ``GET /v1/metrics`` — aggregate counts, latency, cost, cache hit rate.
- ``GET /metrics`` — the same numbers in Prometheus text format.
- ``GET /dashboard`` (and ``/``) — the observability dashboard.
- ``GET /health``.

Every adjudication is persisted to SQLite (``VERICLAIM_DB_PATH``,
default ``data/vericlaim.db``) before the response returns.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from vericlaim.adjudication import AdjudicationService
from vericlaim.api.store import SQLiteClaimStore
from vericlaim.config import settings
from vericlaim.errors import InvalidTransitionError
from vericlaim.models import AdjudicationResult, ClaimInput, Decision, RawClaimRequest

router = APIRouter()
_service = AdjudicationService()
_store: SQLiteClaimStore | None = None


def get_store() -> SQLiteClaimStore:
    global _store
    if _store is None:
        db_path = Path(settings.db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        _store = SQLiteClaimStore(str(db_path))
    return _store


class ReviewRequest(BaseModel):
    decision: Literal["APPROVE", "DENY"]
    reviewer: str = Field(min_length=1)
    note: str = ""


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": "0.1.0"}


@router.post("/v1/claims/adjudicate", response_model=AdjudicationResult)
def adjudicate_claim(claim: ClaimInput) -> AdjudicationResult:
    result = _service.adjudicate_claim(claim)
    get_store().save(result, raw_input=claim.model_dump(mode="json"))
    return result


@router.post("/v1/claims/adjudicate-raw", response_model=AdjudicationResult)
def adjudicate_raw(request: RawClaimRequest) -> AdjudicationResult:
    result = _service.adjudicate_raw(request)
    get_store().save(result, raw_input=request.model_dump(mode="json"))
    return result


@router.get("/v1/claims/{claim_id}")
def get_claim(claim_id: str) -> dict[str, Any]:
    record = get_store().get(claim_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"claim {claim_id} not found")
    return record


@router.get("/v1/claims")
def list_claims(
    decision: str | None = Query(default=None),
    state: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    return get_store().list_claims(decision=decision, state=state, limit=limit, offset=offset)


@router.get("/v1/review-queue")
def review_queue(limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    return get_store().review_queue(limit=limit)


@router.post("/v1/claims/{claim_id}/review")
def review_claim(claim_id: str, request: ReviewRequest) -> dict[str, Any]:
    try:
        return get_store().review(
            claim_id,
            final_decision=Decision(request.decision),
            reviewer=request.reviewer,
            note=request.note,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"claim {claim_id} not found") from None
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/v1/metrics")
def metrics() -> dict[str, Any]:
    return get_store().metrics()


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics() -> str:
    m = get_store().metrics()
    lines = [
        "# HELP vericlaim_claims_total Total adjudicated claims",
        "# TYPE vericlaim_claims_total gauge",
        f"vericlaim_claims_total {m['total_claims']}",
        "# HELP vericlaim_claims_by_decision Claims by decision",
        "# TYPE vericlaim_claims_by_decision gauge",
    ]
    for decision, count in m["by_decision"].items():
        lines.append(f'vericlaim_claims_by_decision{{decision="{decision}"}} {count}')
    lines += [
        "# HELP vericlaim_human_review_pending Pending human reviews",
        "# TYPE vericlaim_human_review_pending gauge",
        f"vericlaim_human_review_pending {m['human_review_pending']}",
        "# HELP vericlaim_p95_latency_ms p95 adjudication latency in ms",
        "# TYPE vericlaim_p95_latency_ms gauge",
        f"vericlaim_p95_latency_ms {m['p95_latency_ms']:.3f}",
        "# HELP vericlaim_total_cost_usd Total estimated USD cost",
        "# TYPE vericlaim_total_cost_usd gauge",
        f"vericlaim_total_cost_usd {m['total_cost_usd']}",
        "# HELP vericlaim_cache_hit_rate Semantic cache hit rate",
        "# TYPE vericlaim_cache_hit_rate gauge",
        f"vericlaim_cache_hit_rate {m['cache_hit_rate']:.4f}",
    ]
    return "\n".join(lines) + "\n"


_DASHBOARD = Path(__file__).resolve().parent / "static" / "dashboard.html"


@router.get("/dashboard", response_class=FileResponse)
def dashboard() -> FileResponse:
    return FileResponse(_DASHBOARD, media_type="text/html")


@router.get("/", response_class=FileResponse, include_in_schema=False)
def dashboard_root() -> FileResponse:
    return FileResponse(_DASHBOARD, media_type="text/html")

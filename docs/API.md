# API

Run it: `vericlaim serve` (or `make run`), then open
http://localhost:8000/ for the dashboard. Interactive docs at
http://localhost:8000/docs (FastAPI's built-in Swagger UI).

Every adjudication is persisted to SQLite (`VERICLAIM_DB_PATH`,
default `data/vericlaim.db`) before the response returns. All
responses are JSON unless noted.

## Adjudicate

### `POST /v1/claims/adjudicate-raw`

Messy raw texts in, verdict out. This is the main entry point.

```json
{
  "claim_id": "CLM-001",
  "claim_type": "warranty_claim",
  "claim_date": "2026-03-10",
  "receipt_text": "ACME ELECTRONICS\nDATE: 2026-01-10\n...",
  "policy_text": "[W-1] Warranty covers manufacturing defects for 365 days from purchase.",
  "description": "My headphones stopped working.",
  "amount_claimed": "99.00"
}
```

Returns an `AdjudicationResult`: `decision` (APPROVE / DENY /
NEEDS_HUMAN_REVIEW), `state`, `confidence`, `verification` (5 checks
with `passed` and `failure_kind`), `rationale`, `cost` (model,
tokens, `cost_usd`, `cache_hit`), `latency_ms`, `model_used`, and
the `audit_trail` of state transitions.

### `POST /v1/claims/adjudicate`

Same, but for an already-structured `ClaimInput` (receipt +
policy clauses as JSON). Used by the CLI's `adjudicate` command.

## Claims & review queue

### `GET /v1/claims/{claim_id}`

The stored result, including the raw input, review status
(`pending` / `reviewed`), `final_decision`, `reviewer`, and
`review_note`. 404 if unknown.

### `GET /v1/claims?decision=&state=&limit=50&offset=0`

Stored results, newest first. `limit` max 200.

### `GET /v1/review-queue?limit=50`

Pending NEEDS_HUMAN_REVIEW claims, oldest first. This is the
human-in-the-loop worklist.

### `POST /v1/claims/{claim_id}/review`

```json
{"decision": "DENY", "reviewer": "alice", "note": "math does not reconcile"}
```

`decision` must be APPROVE or DENY. Only a pending
NEEDS_HUMAN_REVIEW claim can be reviewed; anything else returns 409,
an unknown claim returns 404. A successful review moves the claim to
CLOSED and appends the review (reviewer, decision, note) to the audit
trail. There is no way to re-open a reviewed claim — that is
deliberate: the audit trail must stay append-only.

## Observability

### `GET /v1/metrics`

Aggregate counts from the store: `total_claims`, `by_decision`,
`human_review_pending`, `human_review_rate`, `avg_latency_ms`,
`p95_latency_ms`, `total_cost_usd`, `cache_hit_rate`.

### `GET /metrics`

The same numbers in Prometheus text format
(`vericlaim_claims_total`, `vericlaim_claims_by_decision{decision}`,
`vericlaim_human_review_pending`, `vericlaim_p95_latency_ms`,
`vericlaim_total_cost_usd`, `vericlaim_cache_hit_rate`).

### `GET /health`

`{"status": "ok", "version": "0.1.0"}`.

Every request is also logged as a structured JSON line (method,
path, status, latency) via structlog.

## Dashboard

`GET /` and `GET /dashboard` serve a single-file dashboard (no build
step, no external dependencies): live metric cards, a claim
submission form, the human-review queue with Approve/Deny buttons,
recent claims with a detail view (checks, rationale, audit trail),
auto-refreshing every 10 seconds.

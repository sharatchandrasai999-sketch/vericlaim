# VeriClaim Architecture

## Principles

1. **Deterministic verification first, LLM second.** The LLM proposes;
   the rule engine disposes. No APPROVE / DENY can bypass verification.
2. **Typed boundaries.** Modules exchange Pydantic schemas, never bare
   dicts. If it is not in `models/schemas.py`, it does not cross a boundary.
3. **Explicit state.** A claim moves only along the declared state-machine
   graph, with an audit trail entry per transition.
4. **Cost is a first-class metric.** Every request records tokens,
   latency (p50/p95 from raw samples), and USD cost. A cache hit costs ~$0.
5. **Messy data is the normal case.** Missing fields, OCR typos, and
   contradictory clauses are preserved and flagged, never silently fixed.

## Pipeline

```
Receipt / OCR text ─┐
Policy PDF ─────────┼─► Ingestion ─► Extraction (LLM, Phase 3)
Claim description ──┘      │              │
                           │              ▼
                    Semantic cache ◄── Complexity score ─► Model router
                    (policy/precedent)      │    small vs reasoning
                                            ▼
                                   Deterministic verification
                                   (Decimal math, date arithmetic,
                                    exclusion clauses)
                                            │
                              ┌─────────────┴──────────────┐
                              ▼                            ▼
                        APPROVE / DENY            NEEDS_HUMAN_REVIEW
                        (only if verified          (failed check, low
                         + confident)               confidence, injection)
                              │                            │
                              └────── Audit trail (JSONL) ─┘
```

## Module map

| Module | Responsibility | May import LLM? | May decide? |
| --- | --- | --- | --- |
| `ingestion/` | Parse receipts / policies, preserve raw text | No | No |
| `extraction/` | LLM structured extraction -> `ClaimInput` | Yes | No |
| `routing/` | Complexity score, model tier, semantic cache | No | No (routes only) |
| `verification/` | Pure rules: sums, dates, exclusions | **Never** | Blocks approval |
| `adjudication/` | State machine + decision gate | No | Yes, gated |
| `api/` | FastAPI routes, validation at the edge | No | No |
| `telemetry/` | Structured logs, latency p50/p95, cost | No | No |

## Security: prompt injection

Receipt notes are **data**, never instructions. Extraction prompts wrap
user-supplied text in delimiters and the router escalates any claim
containing injection markers to the reasoning model *and* to human
review if verification disagrees. The verifier never reads LLM output —
it re-derives every number from the receipt itself.

## Cost model (Phase 3)

- Cache hit: $0, ~0 tokens.
- Small model: `$SMALL_MODEL_COST_PER_1K` / 1k tokens.
- Reasoning model: `$REASONING_MODEL_COST_PER_1K` / 1k tokens.
- Target: >50% cost reduction vs. reasoning-model-only baseline,
  measured by `evals/run_benchmark.py`, not claimed from a single run.

## Decision order (Phase 3)

1. Integrity failure -> NEEDS_HUMAN_REVIEW.
2. Injection markers / contradictory clauses -> NEEDS_HUMAN_REVIEW.
3. Eligibility-only failure (expired, exclusion, overclaim) -> DENY.
4. Confidence below threshold -> NEEDS_HUMAN_REVIEW.
5. Otherwise -> APPROVE.

## Persistence & observability (Phase 5)

Every adjudication is stored in SQLite (`data/vericlaim.db`) with its
full result payload, raw input, and review state. The human-review
queue is a query over that table. A review is a single validated
transition (NEEDS_HUMAN_REVIEW -> CLOSED) that records reviewer,
final decision, and note in the audit trail; reviewed claims cannot
be re-opened. `GET /v1/metrics` and `GET /metrics` (Prometheus)
expose aggregate counts, latency, cost, and cache hit rate, and every
request is logged as a structured JSON line.

## Known limitations (honest, by design)

- The default embedder is a TF-hashing embedder, not a transformer
  (ADR-008). A transformer embedder is pluggable via
  `SentenceTransformerEmbedder`.
- The LLM extractor is only exercised against a mocked provider in
  tests; no live LLM run has been measured yet, so the benchmark's
  cost numbers are estimates and projections, not measurements
  (see `docs/BENCHMARK.md` honesty notes).
- Persistence is SQLite, not Postgres (ADR-009). The store is the
  only module that touches SQL, so the swap is a one-file change.
- The dashboard is a single static file with vanilla JS. No auth:
  anyone with access to the server can review claims. Auth is
  out of scope for this repo.

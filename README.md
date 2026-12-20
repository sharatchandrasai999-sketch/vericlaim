# VeriClaim — Autonomous Consumer & Warranty Dispute Adjudicator

[![CI](https://github.com/sharatchandrasai999-sketch/vericlaim/actions/workflows/ci.yml/badge.svg)](https://github.com/sharatchandrasai999-sketch/vericlaim/actions/workflows/ci.yml)

Resolves messy billing disputes, warranty claims, and return denials by
cross-checking noisy receipt text / OCR, multi-column vendor policy PDFs,
and consumer-protection rules — with a deterministic rule engine that can
**veto** any LLM output before an `APPROVE` or `DENY` is issued.

> **Status: Phase 5 — FastAPI Backend + Observability Dashboard (done).
> All five phases complete.** `vericlaim serve` runs the API and the
> dashboard at http://localhost:8000/ — live metrics, a claim
> submission form, and a human-review queue where a reviewer closes
> NEEDS_HUMAN_REVIEW claims with APPROVE/DENY, reviewer, and note.
> Every adjudication is persisted to SQLite (`data/vericlaim.db`).
> Benchmark headline (Phase 4, `docs/BENCHMARK.md`): baseline **50.9%**
> accuracy with **17 unsafe approvals**; optimised **100.0%** accuracy,
> **0 unsafe approvals**, **100%** math/date and exclusion catch rates,
> **96.2%** projected LLM-mode cost savings.

## Architecture

```
                    ┌─────────────────────────────────────────────┐
                    │                 VeriClaim                    │
                    │                                              │
  Receipt / OCR ───►│  Ingestion                                   │
  Policy PDF ──────►│   receipt.py · policy.py · ocr.py            │
  Claim text ──────►│        │                                     │
                    │        ▼                                     │
                    │  Extraction (Phase 3)                        │
                    │   LLM proposer → Pydantic ClaimInput         │
                    │        │                                     │
                    │        ▼                                     │
                    │  Routing                                     │
                    │   ┌──────────────┐   ┌───────────────────┐   │
                    │   │ Complexity   │──►│ Model router      │   │
                    │   │ score (pure) │   │ small vs reasoning│   │
                    │   └──────────────┘   └───────────────────┘   │
                    │        │                 ▲                   │
                    │        ▼                 │                   │
                    │  Semantic cache ─────────┘                   │
                    │   (exact-match now, embeddings Phase 3)      │
                    │        │                                     │
                    │        ▼                                     │
                    │  ┌──────────────────────────────┐            │
                    │  │ Deterministic verification   │            │
                    │  │  • line-item sums (Decimal)  │            │
                    │  │  • total = subtotal + tax    │            │
                    │  │  • claim window (date math)  │            │
                    │  │  • exclusion clauses         │            │
                    │  │  Pure Python. No LLM.        │            │
                    │  └──────────────┬───────────────┘            │
                    │                 │                            │
                    │        ┌────────┴────────┐                   │
                    │        ▼                 ▼                   │
                    │  APPROVE / DENY   NEEDS_HUMAN_REVIEW        │
                    │  (verified +        (failed check, low       │
                    │   confident)         confidence, injection)  │
                    │        │                 │                   │
                    │        └──── Audit trail (JSONL) ───────────┘
                    │                                              │
                    │  Telemetry: structlog · p50/p95 · tokens · $ │
                    └─────────────────────────────────────────────┘
                              ▲
  FastAPI: POST /v1/claims/adjudicate · GET /health
  CLI:     vericlaim adjudicate <claim.json>
```

**The one rule that matters:** the verification layer re-derives every
number from the receipt itself. It never reads LLM output. If it fails,
the claim goes to `NEEDS_HUMAN_REVIEW` — whatever the model said.

## Directory tree

```
vericlaim/
├── src/vericlaim/              # importable package (src layout)
│   ├── __init__.py             # version 0.1.0
│   ├── config.py               # pydantic-settings; all thresholds here
│   ├── errors.py               # typed errors (no bare Exception)
│   ├── telemetry.py            # structlog, LatencyTracker p50/p95, CostRecord
│   ├── cli.py                  # `vericlaim` Typer CLI
│   ├── models/
│   │   └── schemas.py          # Pydantic v2: Receipt, ClaimInput, Decision,
│   │                           #   VerificationResult, AdjudicationResult
│   ├── ingestion/              # receipt.py, policy.py, ocr.py (Phase 3)
│   ├── extraction/             # extractor.py — LLM proposer interface (Phase 3)
│   ├── routing/                # complexity.py, router.py, cache.py
│   ├── verification/           # rules.py, engine.py — pure, deterministic
│   ├── adjudication/           # state_machine.py, decision.py — the gate
│   └── api/                    # main.py, routes.py, deps.py (FastAPI)
├── evals/
│   ├── run_benchmark.py        # Phase 4 harness (stubbed)
│   └── cases/                  # 50+ cases land here in Phase 2
├── scripts/
│   └── generate_messy_data.py  # Phase 2 generator (stubbed)
├── tests/                      # pytest: verification, state machine,
│   │                           #   schemas, routing
├── docs/
│   ├── ARCHITECTURE.md         # principles, pipeline, module map
│   ├── DECISIONS.md            # ADRs 001–005
│   ├── FAILURE_ANALYSIS.md     # Phase 4
│   └── API.md                  # Phase 5
├── data/{raw,processed}/        # generated cases (gitignored, except .gitkeep)
├── pyproject.toml
├── Dockerfile                  # multi-stage, non-root, healthcheck
├── docker-compose.yml          # api + redis (cache backend, Phase 3)
├── Makefile
├── .env.example
└── LICENSE (MIT)
```

## Dependencies

| Group | Packages | Why |
| --- | --- | --- |
| Core | `fastapi`, `uvicorn[standard]` | API server |
| Core | `pydantic>=2.9`, `pydantic-settings` | Typed schemas + config |
| Core | `httpx`, `tenacity` | Model-provider calls + retries |
| Core | `python-dateutil` | Date arithmetic in verification |
| Core | `typer`, `rich`, `structlog`, `orjson` | CLI, logs, telemetry |
| `llm` (optional) | `openai`, `anthropic` | Pluggable providers; never imported by `verification/` |
| `embeddings` (optional) | `sentence-transformers`, `numpy` | Semantic cache, Phase 3 |
| `ingestion` (optional) | `pypdf`, `pytesseract` | Policy PDFs + OCR, Phase 3 |
| `dev` | `pytest`, `pytest-asyncio`, `pytest-cov`, `ruff`, `mypy`, `pre-commit` | Tests, lint, strict typing |

Python `>=3.11`. Full pinned list: `pyproject.toml`.

## Quickstart (Phase 1)

```bash
cp .env.example .env
pip install -e ".[dev]"
make test        # verification + state machine + routing tests
make lint && make typecheck
make run         # uvicorn on :8000
curl localhost:8000/health
```

Docker:

```bash
docker compose up --build
```

## What Phase 3 proves (and what it deliberately does not)

Proves:

- The whole pipeline runs on messy raw text: `vericlaim adjudicate-case
  evals/cases/VC-027.json` returns NEEDS_HUMAN_REVIEW with the exact
  failing check, at $0, in ~2ms.
- **55/55** Phase 2 cases match ground truth end to end in
  deterministic mode (`tests/test_service.py`).
- The decision gate implements the integrity / eligibility taxonomy:
  bad math and impossible dates go to a human even when an eligibility
  failure also exists; expired / excluded / overclaimed claims are
  denied deterministically; injection and contradiction always
  escalate.
- The semantic cache is embedding-based (hashing embedder by default,
  transformer pluggable) with TTL, and a cache hit skips the model.
- The LLM extractor is real (httpx, tenacity retries, one repair
  retry, Pydantic validation) and tested against a mocked provider —
  but it never runs without a key, and the deterministic extractor is
  always the fallback.

Phase 4 measured what Phase 3 left unclaimed (see
`docs/BENCHMARK.md`): precision/recall per decision, p95 latency
(optimised 0.7 ms vs baseline 0.1 ms in deterministic mode — the
verification, cache, and state machine cost ~0.6 ms per claim), and
cost reduction (96.2% projected LLM-mode, 100% in deterministic
mode). The latency comparison flatters the baseline: a real
reasoning-model call would be far slower than the measured
deterministic latency.

## What Phase 1 proves (and what it deliberately does not)

Proves:

- Money math and date windows are caught deterministically — see
  `tests/test_verification.py` (line-sum, total-math, expired-warranty,
  claim-before-purchase).
- Only declared state transitions are possible — see
  `tests/test_state_machine.py`.
- Injection markers escalate to the reasoning tier — see
  `tests/test_routing.py`.
- Schemas reject out-of-range confidence and unknown decisions.

Does **not** claim yet: precision/recall, 100% catch rate on the full
50-case set, or >50% cost reduction. Those are Phase 4 benchmark
outputs, measured against the Phase 2 cases — not asserted here.

## Phased plan

| Phase | Deliverable | Status |
| --- | --- | --- |
| 1 | Architecture & scaffolding | Done |
| 2 | Messy-data pipeline + ground truth (55 cases) | Done |
| 3 | Core engine, cost router & verification | Done |
| 4 | Benchmark + failure analysis | Done |
| 5 | FastAPI backend + observability dashboard | Done |
| 4 | Benchmark + failure analysis (5 real failure modes) | After Phase 3 |
| 5 | FastAPI backend + observability dashboard | After Phase 4 |

## Contributing

See `CONTRIBUTING.md`. The short version: no auto-approval without a
benchmark, typed boundaries, messy-first tests, no secrets in fixtures.

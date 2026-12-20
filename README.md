# 🧾 VeriClaim: warranty and billing disputes, decided by checks, not guesses

[![CI](https://github.com/sharatchandrasai999-sketch/vericlaim/actions/workflows/ci.yml/badge.svg)](https://github.com/sharatchandrasai999-sketch/vericlaim/actions/workflows/ci.yml) ![Python](https://img.shields.io/badge/python-3.11%2B-blue) ![Pydantic](https://img.shields.io/badge/Pydantic-v2-e92063) ![FastAPI](https://img.shields.io/badge/FastAPI-API-009688) ![mypy](https://img.shields.io/badge/mypy-strict-blue) ![License](https://img.shields.io/github/license/sharatchandrasai999-sketch/vericlaim) [![Live demo](https://img.shields.io/badge/live%20demo-recorded%20run-brightgreen)](https://sharatchandrasai999-sketch.github.io/vericlaim/)

**A customer says the TV broke inside warranty and the receipt adds up. Should an AI approve the refund on its own?**

VeriClaim resolves messy billing disputes, warranty claims and return denials by cross-checking noisy receipt text / OCR, multi-column vendor policy PDFs and consumer-protection rules, with a deterministic rule engine that can **veto** any LLM output before an `APPROVE` or `DENY` is issued. On its 55-case benchmark the naive baseline scores **50.9% accuracy with 17 unsafe approvals**; VeriClaim scores **100.0% accuracy with 0 unsafe approvals** and a **96.2% projected LLM cost saving**, backed by **62 passing tests**.

| | |
|---|---|
| ▶️ **Live demo** | [sharatchandrasai999-sketch.github.io/vericlaim](https://sharatchandrasai999-sketch.github.io/vericlaim/) (recorded runs of this repo's code) |
| 🖥️ **Dashboard** | `vericlaim serve`, then open http://localhost:8000/ |
| 💻 **Code** | this repo, `src/vericlaim/` |
| 📏 **Proof** | `docs/BENCHMARK.md`, `docs/FAILURE_ANALYSIS.md` |

![VeriClaim demo: claim VC-001 approved, all 5 checks passed, $0 cost, 2.9 ms, matches ground truth](docs/screenshots/demo.png)

---

## The problem

Refund and warranty desks see the same tricks and mistakes every day: line items that do not add up, a claim dated before the purchase, an excluded part, an expired warranty, or text that tries to talk the model into approving. A language model alone will sometimes believe it. VeriClaim lets the model read the messy text, then re-checks every number and date itself before anything is approved.

## Results

| Metric (55 cases, `docs/BENCHMARK.md`) | Baseline | VeriClaim |
|---|---|---|
| Accuracy | 50.9% | **100.0%** |
| Unsafe approvals | 17 | **0** |
| Math / date catch rate | | **100%** |
| Exclusion catch rate | | **100%** |
| Projected LLM-mode cost saving | | **96.2%** |
| p95 latency (deterministic mode) | 0.1 ms | 0.7 ms |

The latency row flatters the baseline: a real reasoning-model call would be far slower than either number.

## How it works

```mermaid
flowchart LR
    A[Receipt / OCR] --> I[Ingestion]
    B[Policy PDF] --> I
    C[Claim text] --> I
    I --> X[Extraction<br/>LLM proposer or<br/>deterministic fallback]
    X --> R[Complexity score<br/>+ model router]
    R --> K[Semantic cache]
    K --> V[Deterministic verification<br/>sums, tax, dates, exclusions<br/>no LLM]
    V --> G{Decision gate}
    G -- verified + confident --> D[APPROVE / DENY]
    G -- failed check, low confidence,<br/>injection --> H[NEEDS_HUMAN_REVIEW]
    D --> T[Audit trail + SQLite<br/>+ dashboard]
    H --> T
```

| Step | What happens | Where |
|---|---|---|
| 1. Ingest | parse receipts, policy PDFs and OCR text | `ingestion/` |
| 2. Extract | an LLM proposes a typed `ClaimInput`; the deterministic extractor is always the fallback | `extraction/` |
| 3. Route | a pure complexity score picks a small or a reasoning model; a cache hit skips the model | `routing/` |
| 4. Verify | re-derive line-item sums (Decimal), total = subtotal + tax, claim window, exclusions | `verification/` |
| 5. Decide | only declared state transitions; failures and injection always go to a human | `adjudication/` |
| 6. Serve | FastAPI, SQLite persistence, metrics, review queue | `api/` |

## Run it yourself

```bash
git clone https://github.com/sharatchandrasai999-sketch/vericlaim.git
cd vericlaim
pip install -e ".[dev]"
vericlaim adjudicate-case evals/cases/VC-027.json    # one case, no key needed
vericlaim serve                                       # API + dashboard on :8000
python -m pytest -q                                   # 62 tests
```

More options (Docker, lint, type checks) are in the Quickstart section below.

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

## Limitations and next steps

- The 55 benchmark cases are generated messy data with ground truth, not real customer disputes.
- Deterministic mode is what the 100% figure measures; LLM-mode savings are projected, not billed.
- Next: real OCR on photographed receipts, more consumer-protection rule packs per region.

## Contributing

See `CONTRIBUTING.md`. The short version: no auto-approval without a
benchmark, typed boundaries, messy-first tests, no secrets in fixtures.

## License

MIT, see [LICENSE](LICENSE).

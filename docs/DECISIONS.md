# Architecture Decision Records

## ADR-001: Pydantic v2 schemas as the only cross-module contract

**Decision:** Every module boundary speaks a Pydantic model from
`src/vericlaim/models/schemas.py`. Bare dicts are rejected at the edge.

**Why:** The failure mode of dispute systems is silent schema drift —
an LLM returns `total` as a string, a parser drops `tax`, and the
decision is made on the wrong numbers. Typed schemas make that a
validation error, not a wrong verdict.

## ADR-002: Money is Decimal, never float

**Decision:** All currency fields are `Decimal`; verification tolerance
is 1 cent.

**Why:** Float rounding on tax math is exactly the discrepancy class
this system must catch. Using floats in the verifier would make the
verifier share the bug it is supposed to detect.

## ADR-003: Verification is pure Python, no LLM, no network

**Decision:** `verification/` imports nothing from `extraction/` or any
LLM provider. It re-derives sums and dates from the receipt itself.

**Why:** A verifier that trusts LLM output is not a verifier. Keeping
it pure also makes it trivially testable and gives the 100% catch-rate
target a real basis: the checks are arithmetic, not judgement.

## ADR-004: Complexity scoring is deterministic

**Decision:** The router scores messiness from observable features
(missing fields, contradictory clauses, injection markers, OCR
confidence) — no LLM call to decide which LLM to call.

**Why:** Reproducibility in the benchmark, and no extra cost / latency
on the routing decision itself.

## ADR-006: Deterministic extraction first, LLM only for complex claims

**Decision:** The service always runs the deterministic parser first
($0). The LLM is only called when an API key is configured *and* the
claim is complex (score >= 0.5) or low-confidence — and its output must
pass Pydantic validation (one repair retry) or the deterministic
result stands.

**Why:** Most claims are simple; paying reasoning-model prices for
them is the cost the router exists to avoid. The deterministic result
is also the fallback, so a provider outage degrades to a cheaper
pipeline, not to a failure.

## ADR-007: Failure kinds decide the verdict, not the failure count

**Decision:** Each verification check carries `failure_kind`:
`integrity` (bad math, impossible dates) routes to human review;
`eligibility` (expired window, exclusion, overclaim) routes to DENY
— but only when no integrity failure exists. Adversarial input
(injection, contradiction) routes to human review before any DENY.

**Why:** A single "verification failed" boolean cannot distinguish
"the numbers are wrong" from "the claim is disqualified". Conflating
them either auto-denies claims on untrustworthy numbers or sends
every expired warranty to a human.

## ADR-008: Hashing embedder as the default semantic cache

**Decision:** The default embedder is a deterministic TF-hashing
embedder (stdlib only). A transformer embedder is pluggable, not
required.

**Why:** The cache must work in CI and in the benchmark without a
model download or an API key, and its behaviour must be reproducible
for a fixed seed. A hashing embedder is a real similarity measure
(cosine over token + bigram vectors), not a keyword match — and it is
labelled as not-a-transformer, so nobody mistakes the benchmark's
cache-hit rate for a transformer result.

## ADR-009: SQLite (stdlib) for persistence, not Postgres

**Decision:** Phase 5 persists to SQLite via stdlib `sqlite3`, one
table, no ORM, no server. The store is the only module that touches
SQL, so swapping in Postgres is a one-file change behind the same
methods.

**Why:** The repo must run with `make run` and nothing else installed.
A Postgres dependency would make the demo un-runnable for a recruiter
without Docker, and the data model (one table, append-only audit
trail) does not need it. SQLite is a real durable database, not a
toy — the tradeoff is documented, not hidden.

## ADR-005: Phase 1 ships no auto-approval

**Decision:** `adjudication.decide()` returns NEEDS_HUMAN_REVIEW for
every claim in Phase 1.

**Why:** Auto-approval before an eval harness exists is an unmeasured
claim. The benchmark (Phase 4) is what earns the right to approve.

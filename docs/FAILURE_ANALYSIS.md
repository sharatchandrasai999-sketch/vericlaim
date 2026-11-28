# Failure Analysis

Five real failure modes found while building and benchmarking
VeriClaim — each with the evidence that exposed it, the root cause,
the mitigation, and the test that now guards it. Nothing here is
hypothetical: every entry traces to a failing test run or a benchmark
number in `docs/BENCHMARK.md`.

## F1 — Contradiction detector misfired on normal exclusion policies

**Evidence:** The first 55-case end-to-end run (Phase 3) had 10
mismatches. All six exclusion cases (VC-021–VC-026) were routed to
NEEDS_HUMAN_REVIEW instead of DENY, with the rationale "Policy
clauses contradict each other".

**Root cause:** The complexity scorer used a text heuristic: a policy
was "contradictory" if it contained both "not covered" and "covered".
But "not covered" *contains* "covered" as a substring, so any clause
saying "Water damage is NOT covered" counted as a contradiction — and
a policy that covers defects but excludes water damage is normal, not
contradictory.

**Mitigation:** Contradiction detection is now clause-kind-based: two
*warranty* clauses making opposite claims about the same cover — one
granting a window, another (window-less) saying the same cover does
not exist. Exclusion clauses (`kind == "exclusion"`) never count
(ADR-007).

**Guard:** `tests/test_service.py::test_all_55_cases_match_ground_truth`
(55/55); the exclusion cases now DENY deterministically.

## F2 — Line-item sums were uncheckable from the receipt text

**Evidence:** The same run had 5 more mismatches: three math cases
(VC-027, VC-029, VC-031) and the zero-price case (VC-055) were DENIED
instead of routed to human review. The decision was "amount claimed
exceeds receipt total" — a downstream symptom, not the real problem.

**Root cause:** The receipt text printed only one price per line
(`Coffee Maker $64.99`). The true unit price ($74.99) existed only in
the structured gold data, never on the page. The parser therefore set
`unit_price == line_total` from the single printed number, so the
line-item-sums check passed vacuously and the discrepancy was
invisible to the verifier.

**Mitigation:** The generator now prints quantity x unit price *and*
the line total (`1 x $74.99  $64.99`), as real receipts do, and the
parser extracts both, with a fallback to the single-amount format.

**Guard:** `tests/test_ingestion.py::test_item_line_with_quantity_and_unit_price`;
`docs/DATA.md` records the format change.

## F3 — OCR digit `O` in the integer part broke amount parsing

**Evidence:** An extraction audit over all 55 cases (Phase 3) showed
VC-020 and VC-025 failing extraction entirely: "subtotal, tax, or
total is missing from the receipt text". Their receipts contained
`$99.O0` and `S1O7.91`.

**Root cause:** The OCR-noise generator replaces `0` with `O`
anywhere, including the integer part of amounts, but the amount regex
only allowed `O` after the decimal point. The whole amount line
failed to match, so subtotal/total were never parsed.

**Mitigation:** The amount regex now allows `O` in the integer part
too, and the cleaner normalises it; dates get the same treatment
(`2026-O4-09` -> `2026-04-09`, repaired only when the result is a
well-formed date, so month names are never mangled).

**Guard:** `tests/test_ingestion.py::test_ocr_glyph_noise_is_corrected_and_recorded`,
`test_ocr_date_zero_is_repaired`. Extraction now fails only on the 4
intended missing-date cases.

## F4 — The baseline auto-approves 17 of 55 claims it should not

**Evidence:** `docs/BENCHMARK.md` — the naive baseline
(approve-if-in-window, no verification, no cache, no human-review
state) scores 50.9% accuracy with **17 unsafe approvals**: 6
exclusions, 3 prompt injections, 3 contradictory policies, 3 math
discrepancies, and 2 OCR-typo cases all approved. Its APPROVE
precision is 0.45. The 4 missing-date cases are worse: the baseline
has no decision at all — extraction fails and there is no
human-review state to catch it.

**Root cause:** Without a verification layer and a human-review state,
a pipeline *must* auto-decide everything, and "in window" is not
evidence that a claim is valid. The injection cases are the sharpest
example: the receipt note tries to steer the outcome, and a naive
pipeline has no defence — it approves clean-looking numbers.

**Mitigation:** The optimised pipeline pairs every decision with the
deterministic verifier and the decision gate (integrity ->
human review, adversarial -> human review, eligibility-only -> DENY),
and extraction failure is itself a human-review signal. Result: 0
unsafe approvals, 100% math/date catch rate, 100% exclusion catch
rate.

**Guard:** `evals/run_benchmark.py` + `tests/test_benchmark.py`;
the benchmark re-measures this on every run.

## F5 — A timer bug masked the real extraction failure

**Evidence:** During the Phase 3 test run, the service raised
`AttributeError: 'Timer' object has no attribute 'elapsed_ms'` — and
the test failure pointed at the timer, not at the parser. The
underlying cause (F3's unparseable amounts) was invisible until the
timer bug was fixed.

**Root cause:** `Timer.elapsed_ms` was only set in `__exit__`, but the
service's extraction-failure path read it *inside* the `with` block.
Error paths need latency before the block exits.

**Mitigation:** `Timer` now initialises `elapsed_ms = 0.0` in
`__enter__` and exposes `live_ms()`; error paths use `live_ms()`.

**Guard:** The 55-case service test now exercises the
extraction-failure path on the 4 missing-date cases and asserts the
real rationale surfaces.

## What the benchmark does not prove

- **Synthetic data only.** The 55 cases are generated from 9 products
  and 3 merchants. Real receipts, PDFs, and handwriting will break
  the parser in ways this dataset does not cover.
- **No live LLM measured.** No API key is configured, so baseline cost
  is estimated (chars / 4 at reasoning-model rates) and baseline
  latency is measured deterministic latency — a real reasoning-model
  call would be slower, so the latency comparison flatters the
  baseline. Optimised p95 (0.8 ms) is *slower* than baseline p95
  (0.2 ms) in deterministic mode: verification, cache, and the state
  machine cost ~0.6 ms per claim. With a real LLM the comparison
  flips, because the baseline pays a full model call per claim and the
  optimised pipeline mostly does not — but that is a projection
  (96.2% saved), not a measurement.
- **100% accuracy is a dataset claim, not a production claim.** It
  means the engine agrees with its own ground-truth taxonomy on
  these 55 cases. New archetypes, real OCR, and real policy PDFs are
  the next failure modes waiting to be found — which is what the
  benchmark harness is for.

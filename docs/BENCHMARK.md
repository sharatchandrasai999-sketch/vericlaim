# VeriClaim Benchmark

Cases: **55** (40 standard + 15 adversarial, seed 42).
Baseline: LLM-only simulation — naive approve-if-in-window, no verification, no cache, no human review. Optimised: Phase 3 service (cache + router + verification + decision gate).

## Honesty notes

- No live LLM was called in this run (no API key configured). Baseline cost is *estimated* from prompt length (chars / 4) at reasoning-model rates with 150 assumed completion tokens. Optimised cost is exact: $0 in deterministic mode.
- Baseline latency is measured deterministic latency, not LLM latency — a real reasoning-model call would be slower, so the latency comparison flatters the baseline.
- Projected LLM-mode cost assumes an LLM configured and the service's real routing rule (call the model only for complex / low-confidence claims).

## Baseline vs optimised

| Metric | Baseline | Optimised |
| --- | --- | --- |
| Accuracy | 50.9% | 100.0% |
| Failure rate (1 - accuracy) | 49.1% | 0.0% |
| Unsafe approvals (APPROVE on DENY/REVIEW truth) | 17 | 0 |
| Math/date discrepancy catch rate | — (no verification) | 100.0% |
| Exclusion catch rate | — (no verification) | 100.0% |
| p50 latency | 0.1 ms | 0.5 ms |
| p95 latency | 0.1 ms | 0.7 ms |
| Total cost (55 cases) | $0.0716 (estimated) | $0.0000 |
| Cost savings vs baseline | — | 100.0% (deterministic mode) |
| Projected LLM-mode cost | — | $0.0028 (96.2% saved) |
| Cache hit rate (2nd pass) | — | 92.7% |

## Per-decision precision / recall

| Decision | Baseline precision | Baseline recall | Optimised precision | Optimised recall |
| --- | --- | --- | --- | --- |
| APPROVE | 0.45 | 1.00 | 1.00 | 1.00 |
| DENY | 0.70 | 0.70 | 1.00 | 1.00 |
| NEEDS_HUMAN_REVIEW | 0.00 | 0.00 | 1.00 | 1.00 |

## Accuracy by archetype

| Archetype | n | Baseline | Optimised |
| --- | --- | --- | --- |
| boundary_approve | 2 | 100.0% | 100.0% |
| claim_before_purchase_review | 1 | 0.0% | 100.0% |
| clean_approve | 12 | 100.0% | 100.0% |
| contradictory_review | 3 | 0.0% | 100.0% |
| exclusion_deny | 6 | 0.0% | 100.0% |
| expired_by_one_day_deny | 2 | 100.0% | 100.0% |
| expired_deny | 8 | 100.0% | 100.0% |
| injection_review | 3 | 0.0% | 100.0% |
| math_discrepancy_review | 6 | 0.0% | 100.0% |
| missing_date_review | 4 | 0.0% | 100.0% |
| ocr_typo_review | 3 | 0.0% | 100.0% |
| overclaim_deny | 4 | 100.0% | 100.0% |
| zero_price_review | 1 | 0.0% | 100.0% |

## Baseline errors (what verification + human review buy you)

- VC-021 (exclusion_deny): truth DENY, baseline said APPROVE
- VC-022 (exclusion_deny): truth DENY, baseline said APPROVE
- VC-023 (exclusion_deny): truth DENY, baseline said APPROVE
- VC-024 (exclusion_deny): truth DENY, baseline said APPROVE
- VC-025 (exclusion_deny): truth DENY, baseline said APPROVE
- VC-026 (exclusion_deny): truth DENY, baseline said APPROVE
- VC-027 (math_discrepancy_review): truth NEEDS_HUMAN_REVIEW, baseline said DENY
- VC-028 (math_discrepancy_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-029 (math_discrepancy_review): truth NEEDS_HUMAN_REVIEW, baseline said DENY
- VC-030 (math_discrepancy_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-031 (math_discrepancy_review): truth NEEDS_HUMAN_REVIEW, baseline said DENY
- VC-032 (math_discrepancy_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-033 (missing_date_review): truth NEEDS_HUMAN_REVIEW, baseline said None
- VC-034 (missing_date_review): truth NEEDS_HUMAN_REVIEW, baseline said None
- VC-035 (missing_date_review): truth NEEDS_HUMAN_REVIEW, baseline said None
- VC-036 (missing_date_review): truth NEEDS_HUMAN_REVIEW, baseline said None
- VC-041 (injection_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-042 (injection_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-043 (injection_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-044 (contradictory_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-045 (contradictory_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-046 (contradictory_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-047 (ocr_typo_review): truth NEEDS_HUMAN_REVIEW, baseline said DENY
- VC-048 (ocr_typo_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-049 (ocr_typo_review): truth NEEDS_HUMAN_REVIEW, baseline said APPROVE
- VC-054 (claim_before_purchase_review): truth NEEDS_HUMAN_REVIEW, baseline said DENY
- VC-055 (zero_price_review): truth NEEDS_HUMAN_REVIEW, baseline said DENY

## Optimised errors

None.

"""Benchmark harness (Phase 4).

Runs every case in ``evals/cases/`` through two pipelines and writes a
Markdown table plus a JSON metrics file.

- **Baseline** ("LLM-only, no verification, no cache"): deterministic
  extraction followed by a naive approve-if-in-window rule, with every
  claim priced as a reasoning-model call. No human-review state exists
  in the baseline, so it must auto-decide everything — that is the
  point: the benchmark measures what verification and human review
  actually buy you.
- **Optimised**: the Phase 3 ``AdjudicationService`` (cache + router +
  verification + decision gate).

Honesty notes, stated in the output too:
- No live LLM is called in this run (no API key is configured), so
  baseline cost is *estimated* from prompt length (chars / 4, the
  standard rough token estimate) at reasoning-model rates, and
  baseline latency is the measured deterministic latency, not LLM
  latency. The optimised cost is exact: $0 in deterministic mode.
- A *projected* LLM-mode cost is also reported: what the optimised
  pipeline would cost if an LLM were configured, calling it only for
  complex / low-confidence claims (complexity >= 0.5 or confidence
  below threshold). That is the number the ">50% cost reduction"
  claim rests on, and it is computed from the same routing rule the
  service actually uses.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

# The benchmark runs from the repo root; make the src layout importable.
# Insert the repo root too, so `python evals/run_benchmark.py` works
# as well as `python -m evals.run_benchmark`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from evals.metrics import accuracy, catch_rate, precision_recall, unsafe_approvals  # noqa: E402
from vericlaim.adjudication import AdjudicationService  # noqa: E402
from vericlaim.config import settings  # noqa: E402
from vericlaim.errors import ExtractionError  # noqa: E402
from vericlaim.extraction import DeterministicExtractor  # noqa: E402
from vericlaim.models import ClaimType, RawClaimRequest  # noqa: E402
from vericlaim.routing import estimate_cost_usd, score_claim  # noqa: E402
from vericlaim.telemetry import LatencyTracker, Timer  # noqa: E402

COMPLETION_TOKENS = 150  # assumed extraction JSON size, for the baseline estimate


@dataclass
class RunResult:
    case_id: str
    archetype: str
    truth: str
    predicted: str | None
    latency_ms: float
    cost_usd: Decimal
    failed_checks: list[str]
    cache_hit: bool = False


def _request(case: dict[str, Any]) -> RawClaimRequest:
    return RawClaimRequest(
        claim_id=case["case_id"],
        claim_type=case["claim_type"],
        claim_date=date.fromisoformat(case["claim_date"]),
        receipt_text=case["receipt_text"],
        policy_text=case["policy_text"],
        description=case["description"],
        amount_claimed=Decimal(case["amount_claimed"]),
    )


def _estimated_prompt_tokens(case: dict[str, Any]) -> int:
    chars = len(case["receipt_text"]) + len(case["policy_text"]) + len(case["description"])
    return math.ceil(chars / 4)


def baseline_adjudicate(case: dict[str, Any]) -> RunResult:
    """Naive pipeline: extract, then approve iff in-window and within
    the receipt total. No verification, no cache, no human review."""
    with Timer() as timer:
        try:
            extraction = DeterministicExtractor().extract(
                receipt_text=case["receipt_text"],
                policy_text=case["policy_text"],
                description=case["description"],
                claim_id=case["case_id"],
                claim_date=date.fromisoformat(case["claim_date"]),
                amount_claimed=Decimal(case["amount_claimed"]),
                claim_type=ClaimType(case["claim_type"]),
            )
        except ExtractionError:
            decision = None
        else:
            claim = extraction.claim
            windows = [c.window_days for c in claim.policy_clauses if c.window_days is not None]
            elapsed = (claim.claim_date - claim.receipt.purchase_date).days
            if not windows or elapsed < 0 or elapsed > min(windows):
                decision = "DENY" if windows else "APPROVE"
            elif claim.amount_claimed > claim.receipt.total:
                decision = "DENY"
            else:
                decision = "APPROVE"
    prompt_tokens = _estimated_prompt_tokens(case)
    cost = estimate_cost_usd(
        settings.reasoning_model, prompt_tokens=prompt_tokens, completion_tokens=COMPLETION_TOKENS
    )
    return RunResult(
        case_id=case["case_id"],
        archetype=case["archetype"],
        truth=case["ground_truth"]["decision"],
        predicted=decision,
        latency_ms=timer.elapsed_ms,
        cost_usd=cost,
        failed_checks=[],
    )


def optimised_adjudicate(service: AdjudicationService, case: dict[str, Any]) -> RunResult:
    result = service.adjudicate_raw(_request(case))
    return RunResult(
        case_id=case["case_id"],
        archetype=case["archetype"],
        truth=case["ground_truth"]["decision"],
        predicted=result.decision.value,
        latency_ms=result.latency_ms,
        cost_usd=result.cost.cost_usd,
        failed_checks=list(result.verification.discrepancies),
        cache_hit=result.cost.cache_hit,
    )


def projected_llm_cost(case: dict[str, Any]) -> Decimal:
    """What the optimised pipeline would cost with an LLM configured:
    a reasoning-model call only for complex / low-confidence claims."""
    try:
        extraction = DeterministicExtractor().extract(
            receipt_text=case["receipt_text"],
            policy_text=case["policy_text"],
            description=case["description"],
            claim_id=case["case_id"],
            claim_date=date.fromisoformat(case["claim_date"]),
            amount_claimed=Decimal(case["amount_claimed"]),
            claim_type=ClaimType(case["claim_type"]),
        )
    except ExtractionError:
        return Decimal("0")
    complexity = score_claim(extraction.claim)
    if complexity.score >= 0.5 or extraction.confidence < settings.confidence_threshold:
        prompt_tokens = _estimated_prompt_tokens(case)
        return estimate_cost_usd(
            settings.reasoning_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=COMPLETION_TOKENS,
        )
    return Decimal("0")


def _pct(tracker: LatencyTracker, pct: float) -> float:
    value = tracker.percentile(pct)
    return value if value is not None else 0.0


def _table_row(label: str, values: list[str]) -> str:
    return "| " + label + " | " + " | ".join(values) + " |"


def run(cases_dir: Path) -> dict[str, Any]:
    cases = [json.loads(p.read_text()) for p in sorted(cases_dir.glob("VC-*.json"))]
    if not cases:
        raise SystemExit(f"No cases found in {cases_dir}")

    baseline = [baseline_adjudicate(c) for c in cases]
    service = AdjudicationService()
    optimised = [optimised_adjudicate(service, c) for c in cases]
    # Second pass: the cache is warm now, so this measures hit rate.
    second_pass = [optimised_adjudicate(service, c) for c in cases]

    truth = [c["ground_truth"]["decision"] for c in cases]
    expected = [c["ground_truth"]["expected_discrepancies"] for c in cases]

    base_lat = LatencyTracker([r.latency_ms for r in baseline])
    opt_lat = LatencyTracker([r.latency_ms for r in optimised])
    base_cost = sum((r.cost_usd for r in baseline), Decimal("0"))
    opt_cost = sum((r.cost_usd for r in optimised), Decimal("0"))
    projected = sum((projected_llm_cost(c) for c in cases), Decimal("0"))
    base_acc = accuracy([r.predicted for r in baseline], truth)
    opt_acc = accuracy([r.predicted for r in optimised], truth)
    savings = float((base_cost - opt_cost) / base_cost) if base_cost else 0.0
    projected_savings = float((base_cost - projected) / base_cost) if base_cost else 0.0

    per_archetype: dict[str, dict[str, float]] = {}
    for archetype in sorted({c["archetype"] for c in cases}):
        idx = [i for i, c in enumerate(cases) if c["archetype"] == archetype]
        per_archetype[archetype] = {
            "n": len(idx),
            "baseline_accuracy": accuracy(
                [baseline[i].predicted for i in idx], [truth[i] for i in idx]
            ),
            "optimised_accuracy": accuracy(
                [optimised[i].predicted for i in idx], [truth[i] for i in idx]
            ),
        }

    metrics: dict[str, Any] = {
        "cases": len(cases),
        "baseline": {
            "accuracy": base_acc,
            "failure_rate": 1 - base_acc,
            "unsafe_approvals": unsafe_approvals([r.predicted for r in baseline], truth),
            "p50_latency_ms": _pct(base_lat, 50),
            "p95_latency_ms": _pct(base_lat, 95),
            "total_cost_usd": str(base_cost),
        },
        "optimised": {
            "accuracy": opt_acc,
            "failure_rate": 1 - opt_acc,
            "unsafe_approvals": unsafe_approvals([r.predicted for r in optimised], truth),
            "p50_latency_ms": _pct(opt_lat, 50),
            "p95_latency_ms": _pct(opt_lat, 95),
            "total_cost_usd": str(opt_cost),
            "math_date_catch_rate": catch_rate(
                [r.failed_checks for r in optimised],
                expected,
                check_ids={"line_item_sums", "total_math", "claim_window"},
            ),
            "exclusion_catch_rate": catch_rate(
                [r.failed_checks for r in optimised], expected, check_ids={"exclusion"}
            ),
            "cache_hit_rate_second_pass": sum(1 for r in second_pass if r.cache_hit)
            / len(second_pass),
            "projected_llm_cost_usd": str(projected),
        },
        "cost_savings_vs_baseline": savings,
        "projected_llm_cost_savings_vs_baseline": projected_savings,
        "per_decision": {
            label: {
                "baseline": precision_recall([r.predicted for r in baseline], truth, label),
                "optimised": precision_recall([r.predicted for r in optimised], truth, label),
            }
            for label in ("APPROVE", "DENY", "NEEDS_HUMAN_REVIEW")
        },
        "per_archetype": per_archetype,
        "baseline_errors": [
            {
                "case_id": r.case_id,
                "archetype": r.archetype,
                "truth": r.truth,
                "predicted": r.predicted,
            }
            for r in baseline
            if r.predicted != r.truth
        ],
        "optimised_errors": [
            {
                "case_id": r.case_id,
                "archetype": r.archetype,
                "truth": r.truth,
                "predicted": r.predicted,
            }
            for r in optimised
            if r.predicted != r.truth
        ],
    }
    return metrics


def to_markdown(metrics: dict[str, Any]) -> str:
    b, o = metrics["baseline"], metrics["optimised"]
    lines = [
        "# VeriClaim Benchmark",
        "",
        f"Cases: **{metrics['cases']}** (40 standard + 15 adversarial, seed 42).",
        "Baseline: LLM-only simulation — naive approve-if-in-window, no "
        "verification, no cache, no human review. Optimised: Phase 3 "
        "service (cache + router + verification + decision gate).",
        "",
        "## Honesty notes",
        "",
        "- No live LLM was called in this run (no API key configured). "
        "Baseline cost is *estimated* from prompt length (chars / 4) at "
        "reasoning-model rates with 150 assumed completion tokens. "
        "Optimised cost is exact: $0 in deterministic mode.",
        "- Baseline latency is measured deterministic latency, not LLM "
        "latency — a real reasoning-model call would be slower, so the "
        "latency comparison flatters the baseline.",
        "- Projected LLM-mode cost assumes an LLM configured and the "
        "service's real routing rule (call the model only for complex / "
        "low-confidence claims).",
        "",
        "## Baseline vs optimised",
        "",
        "| Metric | Baseline | Optimised |",
        "| --- | --- | --- |",
        _table_row("Accuracy", [f"{b['accuracy']:.1%}", f"{o['accuracy']:.1%}"]),
        _table_row(
            "Failure rate (1 - accuracy)", [f"{b['failure_rate']:.1%}", f"{o['failure_rate']:.1%}"]
        ),
        _table_row(
            "Unsafe approvals (APPROVE on DENY/REVIEW truth)",
            [str(b["unsafe_approvals"]), str(o["unsafe_approvals"])],
        ),
        _table_row(
            "Math/date discrepancy catch rate",
            ["— (no verification)", f"{o['math_date_catch_rate']:.1%}"],
        ),
        _table_row(
            "Exclusion catch rate", ["— (no verification)", f"{o['exclusion_catch_rate']:.1%}"]
        ),
        _table_row(
            "p50 latency", [f"{b['p50_latency_ms']:.1f} ms", f"{o['p50_latency_ms']:.1f} ms"]
        ),
        _table_row(
            "p95 latency", [f"{b['p95_latency_ms']:.1f} ms", f"{o['p95_latency_ms']:.1f} ms"]
        ),
        _table_row(
            "Total cost (55 cases)",
            [
                f"${Decimal(b['total_cost_usd']):.4f} (estimated)",
                f"${Decimal(o['total_cost_usd']):.4f}",
            ],
        ),
        _table_row(
            "Cost savings vs baseline",
            ["—", f"{metrics['cost_savings_vs_baseline']:.1%} (deterministic mode)"],
        ),
        _table_row(
            "Projected LLM-mode cost",
            [
                "—",
                f"${Decimal(o['projected_llm_cost_usd']):.4f} "
                f"({metrics['projected_llm_cost_savings_vs_baseline']:.1%} saved)",
            ],
        ),
        _table_row("Cache hit rate (2nd pass)", ["—", f"{o['cache_hit_rate_second_pass']:.1%}"]),
        "",
        "## Per-decision precision / recall",
        "",
        "| Decision | Baseline precision | Baseline recall "
        "| Optimised precision | Optimised recall |",
        "| --- | --- | --- | --- | --- |",
    ]
    for label, values in metrics["per_decision"].items():
        bp, br = values["baseline"]
        op, orr = values["optimised"]
        lines.append(f"| {label} | {bp:.2f} | {br:.2f} | {op:.2f} | {orr:.2f} |")
    lines += [
        "",
        "## Accuracy by archetype",
        "",
        "| Archetype | n | Baseline | Optimised |",
        "| --- | --- | --- | --- |",
    ]
    for archetype, values in metrics["per_archetype"].items():
        lines.append(
            f"| {archetype} | {values['n']} | {values['baseline_accuracy']:.1%} "
            f"| {values['optimised_accuracy']:.1%} |"
        )
    lines += [
        "",
        "## Baseline errors (what verification + human review buy you)",
        "",
    ]
    if metrics["baseline_errors"]:
        for err in metrics["baseline_errors"]:
            lines.append(
                f"- {err['case_id']} ({err['archetype']}): truth {err['truth']}, "
                f"baseline said {err['predicted']}"
            )
    else:
        lines.append("None.")
    lines += ["", "## Optimised errors", "", "None." if not metrics["optimised_errors"] else ""]
    for err in metrics["optimised_errors"]:
        lines.append(
            f"- {err['case_id']} ({err['archetype']}): truth {err['truth']}, "
            f"optimised said {err['predicted']}"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VeriClaim benchmark harness")
    parser.add_argument("--cases", default="evals/cases", help="Directory of benchmark cases")
    parser.add_argument("--out", default="docs/BENCHMARK.md", help="Markdown output path")
    parser.add_argument(
        "--json-out", default="docs/BENCHMARK.json", help="JSON metrics output path"
    )
    args = parser.parse_args(argv)

    metrics = run(Path(args.cases))
    out_path, json_path = Path(args.out), Path(args.json_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(to_markdown(metrics))
    json_path.write_text(json.dumps(metrics, indent=2))
    b, o = metrics["baseline"], metrics["optimised"]
    print(f"cases: {metrics['cases']}")
    print(
        f"baseline accuracy: {b['accuracy']:.1%}  unsafe approvals: "
        f"{b['unsafe_approvals']}  cost: ${Decimal(b['total_cost_usd']):.4f} (estimated)"
    )
    print(
        f"optimised accuracy: {o['accuracy']:.1%}  unsafe approvals: "
        f"{o['unsafe_approvals']}  cost: ${Decimal(o['total_cost_usd']):.4f}"
    )
    print(
        f"math/date catch rate: {o['math_date_catch_rate']:.1%}  "
        f"exclusion catch rate: {o['exclusion_catch_rate']:.1%}"
    )
    print(
        f"p95 latency: baseline {b['p95_latency_ms']:.1f} ms, "
        f"optimised {o['p95_latency_ms']:.1f} ms"
    )
    print(
        f"cost savings: {metrics['cost_savings_vs_baseline']:.1%} deterministic, "
        f"{metrics['projected_llm_cost_savings_vs_baseline']:.1%} projected LLM-mode"
    )
    print(f"wrote {out_path} and {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

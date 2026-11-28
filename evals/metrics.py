"""Pure metric functions for the benchmark. No I/O, no model calls —
every number the benchmark reports is computed here from the raw
(decision, ground truth) pairs, so the arithmetic is independently
testable.
"""

from __future__ import annotations

DECISIONS = ("APPROVE", "DENY", "NEEDS_HUMAN_REVIEW")


def accuracy(predicted: list[str | None], truth: list[str]) -> float:
    if not truth:
        return 0.0
    return sum(1 for p, t in zip(predicted, truth, strict=True) if p == t) / len(truth)


def unsafe_approvals(predicted: list[str | None], truth: list[str]) -> int:
    """The dangerous failure: auto-APPROVE on a claim that should be
    denied or reviewed. An unsafe approval can pay out a claim the
    rules forbid."""
    return sum(
        1 for p, t in zip(predicted, truth, strict=True) if p == "APPROVE" and t != "APPROVE"
    )


def precision_recall(
    predicted: list[str | None], truth: list[str], label: str
) -> tuple[float, float]:
    tp = sum(1 for p, t in zip(predicted, truth, strict=True) if p == label and t == label)
    fp = sum(1 for p, t in zip(predicted, truth, strict=True) if p == label and t != label)
    fn = sum(1 for p, t in zip(predicted, truth, strict=True) if p != label and t == label)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return precision, recall


def catch_rate(
    failed_checks: list[list[str]], expected_discrepancies: list[list[str]], *, check_ids: set[str]
) -> float:
    """Fraction of cases whose expected discrepancy (in ``check_ids``)
    was actually caught by the verification engine. Cases with no
    expected discrepancy in ``check_ids`` are excluded."""
    caught = total = 0
    for failed, expected in zip(failed_checks, expected_discrepancies, strict=True):
        wanted = [e for e in expected if e in check_ids]
        if not wanted:
            continue
        total += 1
        if any(w in failed for w in wanted):
            caught += 1
    return caught / total if total else 1.0

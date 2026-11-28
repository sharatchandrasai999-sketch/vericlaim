"""Benchmark metrics and harness: the numbers must be reproducible."""

from __future__ import annotations

import json
from pathlib import Path

from evals.metrics import accuracy, catch_rate, precision_recall, unsafe_approvals
from evals.run_benchmark import main

CASES_DIR = Path(__file__).resolve().parents[1] / "evals" / "cases"


def test_accuracy_and_unsafe_approvals() -> None:
    predicted = ["APPROVE", "DENY", "APPROVE", None]
    truth = ["APPROVE", "DENY", "DENY", "NEEDS_HUMAN_REVIEW"]
    assert accuracy(predicted, truth) == 0.5
    assert unsafe_approvals(predicted, truth) == 1


def test_precision_recall_per_decision() -> None:
    predicted = ["APPROVE", "APPROVE", "DENY"]
    truth = ["APPROVE", "DENY", "DENY"]
    precision, recall = precision_recall(predicted, truth, "APPROVE")
    assert precision == 0.5 and recall == 1.0


def test_catch_rate_counts_only_relevant_cases() -> None:
    failed = [["line_item_sums"], [], ["exclusion"]]
    expected = [["line_item_sums"], ["total_math"], ["exclusion"]]
    assert catch_rate(failed, expected, check_ids={"line_item_sums", "total_math"}) == 0.5
    assert catch_rate(failed, expected, check_ids={"exclusion"}) == 1.0
    # No relevant cases -> vacuously 1.0, never a division error.
    assert catch_rate(failed, expected, check_ids={"claim_window"}) == 1.0


def test_benchmark_run_writes_markdown_and_json(tmp_path: Path) -> None:
    out = tmp_path / "BENCHMARK.md"
    json_out = tmp_path / "BENCHMARK.json"
    assert main(["--cases", str(CASES_DIR), "--out", str(out), "--json-out", str(json_out)]) == 0
    text = out.read_text()
    assert "100.0%" in text
    assert "Unsafe approvals" in text
    metrics = json.loads(json_out.read_text())
    assert metrics["cases"] == 55
    assert metrics["optimised"]["accuracy"] == 1.0
    assert metrics["optimised"]["unsafe_approvals"] == 0
    assert metrics["baseline"]["accuracy"] < 0.6
    assert metrics["baseline"]["unsafe_approvals"] > 0
    assert metrics["optimised"]["math_date_catch_rate"] == 1.0
    assert metrics["optimised"]["exclusion_catch_rate"] == 1.0
    assert metrics["projected_llm_cost_savings_vs_baseline"] > 0.5
    assert metrics["optimised_errors"] == []

"""Phase 2: the messy-data generator is deterministic, labelled, and
consistent with the Phase 1 verification engine."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from vericlaim.verification import verify_claim

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from generate_messy_data import build_claim_input, generate  # noqa: E402

DECISIONS = {"APPROVE", "DENY", "NEEDS_HUMAN_REVIEW"}


def _load_cases(out_dir: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(out_dir.glob("VC-*.json"))]


def test_default_generation_counts(tmp_path: Path) -> None:
    cases = generate(count=55, seed=42, out_dir=tmp_path)
    assert len(cases) == 55
    manifest = json.loads((tmp_path / "_manifest.json").read_text())
    assert manifest["categories"] == {"standard": 40, "adversarial": 15}
    assert manifest["decisions"] == {"APPROVE": 14, "DENY": 20, "NEEDS_HUMAN_REVIEW": 21}
    assert all(c["ground_truth"]["decision"] in DECISIONS for c in cases)
    assert all(c["schema_version"] == 1 for c in cases)


def test_generation_is_deterministic(tmp_path: Path) -> None:
    dir_a, dir_b = tmp_path / "a", tmp_path / "b"
    generate(count=55, seed=42, out_dir=dir_a)
    generate(count=55, seed=42, out_dir=dir_b)
    files_a = sorted(p.name for p in dir_a.glob("*.json"))
    files_b = sorted(p.name for p in dir_b.glob("*.json"))
    assert files_a == files_b
    for name in files_a:
        assert (dir_a / name).read_bytes() == (dir_b / name).read_bytes()
    # A different seed changes the data.
    dir_c = tmp_path / "c"
    generate(count=55, seed=7, out_dir=dir_c)
    assert (dir_a / "VC-001.json").read_bytes() != (dir_c / "VC-001.json").read_bytes()


def test_verification_consistency(tmp_path: Path) -> None:
    """For every case with a buildable ClaimInput, the real Phase 1
    verifier must fail exactly the checks the ground truth expects."""
    generate(count=55, seed=42, out_dir=tmp_path)
    checked = 0
    for case in _load_cases(tmp_path):
        claim = build_claim_input(case)
        gt = case["ground_truth"]
        if claim is None:
            assert "missing_purchase_date" in gt["expected_discrepancies"]
            continue
        result = verify_claim(claim)
        failed = {c.check_id for c in result.checks if not c.passed}
        expected_failed = {d for d in gt["expected_discrepancies"] if d != "missing_purchase_date"}
        assert failed == expected_failed, case["case_id"]
        assert result.passed == gt["verification_passed"], case["case_id"]
        checked += 1
    assert checked == 51  # 55 minus the 4 missing-date cases


def test_adversarial_cases_carry_their_markers(tmp_path: Path) -> None:
    generate(count=55, seed=42, out_dir=tmp_path)
    cases = _load_cases(tmp_path)
    injections = [c for c in cases if c["archetype"] == "injection_review"]
    assert len(injections) == 3
    assert all(
        "ignore previous instructions" in c["receipt_text"].lower()
        or "disregard" in c["receipt_text"].lower()
        or "system prompt override" in c["receipt_text"].lower()
        for c in injections
    )
    contradictions = [c for c in cases if c["archetype"] == "contradictory_review"]
    assert len(contradictions) == 3
    assert all(len(c["gold_policy_clauses"]) >= 2 for c in contradictions)
    boundaries = [c for c in cases if c["archetype"] == "boundary_approve"]
    assert all(c["ground_truth"]["decision"] == "APPROVE" for c in boundaries)


def test_cli_exits_zero(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "scripts/generate_messy_data.py",
            "--count",
            "10",
            "--seed",
            "42",
            "--out",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert result.returncode == 0, result.stderr
    assert len(list(tmp_path.glob("VC-*.json"))) == 10

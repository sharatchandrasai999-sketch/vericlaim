"""Typer CLI: `vericlaim` entry point."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import typer

from vericlaim.adjudication import AdjudicationService
from vericlaim.models import AdjudicationResult, ClaimInput, RawClaimRequest

app = typer.Typer(help="VeriClaim — dispute adjudicator CLI")


@app.command()
def version() -> None:
    from vericlaim import __version__

    typer.echo(f"vericlaim {__version__}")


@app.command()
def serve(port: int = 8000) -> None:
    """Run the API + dashboard (http://localhost:PORT/)."""
    import uvicorn

    typer.echo(f"VeriClaim dashboard at http://localhost:{port}/")
    uvicorn.run("vericlaim.api.main:app", host="0.0.0.0", port=port)


@app.command()
def adjudicate(claim_file: str) -> None:
    """Adjudicate one structured claim JSON file (a ClaimInput)."""
    with open(claim_file) as f:
        claim = ClaimInput.model_validate_json(f.read())
    result = AdjudicationService().adjudicate_claim(claim)
    _print_result(result)


@app.command()
def adjudicate_case(case_file: str) -> None:
    """Adjudicate one Phase 2 case JSON file (messy raw texts) and show
    the verdict next to the ground truth."""
    with open(case_file) as f:
        case = json.load(f)
    request = RawClaimRequest(
        claim_id=case["case_id"],
        claim_type=case["claim_type"],
        claim_date=date.fromisoformat(case["claim_date"]),
        receipt_text=case["receipt_text"],
        policy_text=case["policy_text"],
        description=case["description"],
        amount_claimed=Decimal(case["amount_claimed"]),
    )
    result = AdjudicationService().adjudicate_raw(request)
    _print_result(result)
    gt = case["ground_truth"]["decision"]
    mark = "MATCH" if result.decision.value == gt else "MISMATCH"
    typer.echo(f"ground truth: {gt} [{mark}]")


def _print_result(result: AdjudicationResult) -> None:
    typer.echo(f"{result.claim_id}: {result.decision.value} — {result.rationale}")
    typer.echo(
        f"checks: {[(c.check_id, c.passed) for c in result.verification.checks]} "
        f"model={result.model_used} cost=${result.cost.cost_usd} "
        f"cache_hit={result.cost.cache_hit} latency={result.latency_ms:.1f}ms"
    )
    typer.echo(json.dumps({"audit_trail": result.audit_trail}, indent=2))

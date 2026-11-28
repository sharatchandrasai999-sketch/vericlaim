"""Extraction: deterministic parser first, LLM with retry/repair/fallback."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from vericlaim.errors import ExtractionError
from vericlaim.extraction import DeterministicExtractor, LLMClaimExtractor
from vericlaim.models import ClaimType

RECEIPT = """ACME ELECTRONICS
123 Market Street
DATE: 2026-01-10
--------------------------------
Headphones X           $99.00
SUBTOTAL               $99.00
TAX (9%)               $8.91
TOTAL                  $107.91
--------------------------------
Thank you for shopping with us."""
POLICY = "[W-1] Warranty covers manufacturing defects for 365 days from purchase."
KWARGS = dict(
    receipt_text=RECEIPT,
    policy_text=POLICY,
    description="My headphones stopped working.",
    claim_id="CLM-001",
    claim_date=date(2026, 3, 10),
    amount_claimed=Decimal("99.00"),
    claim_type=ClaimType.WARRANTY_CLAIM,
)


def test_deterministic_extractor_builds_valid_claim() -> None:
    result = DeterministicExtractor().extract(**KWARGS)
    assert result.claim.receipt.total == Decimal("107.91")
    assert result.claim.receipt.purchase_date == date(2026, 1, 10)
    assert result.confidence == 1.0
    assert result.model_used == "deterministic"
    assert result.prompt_tokens == 0


def test_deterministic_extractor_refuses_missing_date() -> None:
    with pytest.raises(ExtractionError):
        DeterministicExtractor().extract(
            **{**KWARGS, "receipt_text": RECEIPT.replace("DATE: 2026-01-10", "DATE: ____-__-__")}
        )


def _llm_payload(**overrides) -> dict:
    data = {
        "receipt_id": "R-CLM-001",
        "merchant": "Acme Electronics",
        "purchase_date": "2026-01-10",
        "line_items": [
            {"name": "Headphones X", "quantity": 1, "unit_price": "99.00", "total": "99.00"}
        ],
        "subtotal": "99.00",
        "tax": "8.91",
        "total": "107.91",
        "policy_clauses": [
            {
                "clause_id": "W-1",
                "text": "Warranty covers manufacturing defects for 365 days.",
                "kind": "warranty_window",
                "window_days": 365,
                "applies_to": None,
            }
        ],
    }
    data.update(overrides)
    return {
        "choices": [{"message": {"content": json.dumps(data)}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 80},
    }


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_llm_extractor_success_with_mock() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_llm_payload())

    extractor = LLMClaimExtractor(
        model="gpt-4o-mini", api_key="test-key", client=_mock_client(handler)
    )
    result = extractor.extract(**KWARGS)
    assert result.claim.receipt.total == Decimal("107.91")
    assert result.prompt_tokens == 120 and result.completion_tokens == 80


def test_llm_extractor_repairs_invalid_output_once() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json=_llm_payload(merchant=None))
        return httpx.Response(200, json=_llm_payload())

    extractor = LLMClaimExtractor(
        model="gpt-4o-mini", api_key="test-key", client=_mock_client(handler), max_retries=1
    )
    result = extractor.extract(**KWARGS)
    assert calls["n"] == 2
    assert result.claim.receipt.merchant == "Acme Electronics"


def test_llm_extractor_without_key_raises() -> None:
    extractor = LLMClaimExtractor(model="gpt-4o-mini", api_key="")
    with pytest.raises(ExtractionError):
        extractor.extract(**KWARGS)

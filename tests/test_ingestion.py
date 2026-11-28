"""Ingestion: deterministic parsing of messy receipt / policy text."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from vericlaim.errors import ExtractionError
from vericlaim.ingestion import ingest
from vericlaim.ingestion.policy import PolicyParser
from vericlaim.ingestion.receipt import ReceiptParser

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


def test_clean_receipt_parses() -> None:
    parsed = ReceiptParser().parse(RECEIPT)
    assert parsed.merchant == "ACME ELECTRONICS"
    assert parsed.purchase_date == date(2026, 1, 10)
    assert parsed.subtotal == Decimal("99.00")
    assert parsed.total == Decimal("107.91")
    assert len(parsed.line_items) == 1
    assert parsed.issues == []
    receipt = parsed.to_receipt("R-1")
    assert receipt.total == Decimal("107.91")


def test_item_line_with_quantity_and_unit_price() -> None:
    text = RECEIPT.replace(
        "Headphones X           $99.00", "Headphones X           1 x $99.00  $89.00"
    )
    parsed = ReceiptParser().parse(text)
    assert len(parsed.line_items) == 1
    assert parsed.line_items[0].unit_price == Decimal("99.00")
    assert parsed.line_items[0].total == Decimal("89.00")


def test_missing_date_is_an_issue_not_an_invention() -> None:
    text = RECEIPT.replace("DATE: 2026-01-10", "DATE: ____-__-__")
    parsed = ReceiptParser().parse(text)
    assert parsed.purchase_date is None
    assert "missing_purchase_date" in parsed.issues
    with pytest.raises(ExtractionError):
        parsed.to_receipt("R-1")


def test_ocr_glyph_noise_is_corrected_and_recorded() -> None:
    text = RECEIPT.replace("SUBTOTAL               $99.00", "SUBTOTAL               S99.0O")
    parsed = ReceiptParser().parse(text)
    assert parsed.subtotal == Decimal("99.00")
    assert "ocr_glyph_noise_corrected" in parsed.issues
    assert parsed.ocr_confidence < 1.0


def test_ocr_date_zero_is_repaired() -> None:
    text = RECEIPT.replace("DATE: 2026-01-10", "DATE: 2026-O1-10")
    parsed = ReceiptParser().parse(text)
    assert parsed.purchase_date == date(2026, 1, 10)


def test_policy_parser_keeps_contradictions() -> None:
    clauses = PolicyParser().parse(
        "[W-1] Warranty covers manufacturing defects for 365 days from purchase.\n"
        "[W-2] Manufacturing defects are NOT covered under this warranty."
    )
    assert len(clauses) == 2
    assert clauses[0].kind == "warranty_window" and clauses[0].window_days == 365
    assert clauses[1].kind == "warranty_window" and clauses[1].window_days is None


def test_policy_parser_detects_exclusion_cause() -> None:
    clauses = PolicyParser().parse("[X-1] Water damage and liquid exposure are NOT covered.")
    assert clauses[0].kind == "exclusion"
    assert clauses[0].applies_to == "water damage"


def test_ingest_pipeline_flags_no_policy() -> None:
    ingested = ingest(RECEIPT, "")
    assert "no_policy_clauses" in ingested.issues

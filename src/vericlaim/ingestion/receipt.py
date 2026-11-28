"""Deterministic receipt parser (Phase 3).

Parses noisy receipt text into a ``ParsedReceipt``. Nothing is silently
corrected: OCR glyph noise (``S`` for ``$``, ``O`` for ``0``) is
normalised *and* recorded as an issue, with an estimated OCR confidence
that downstream stages use to route low-confidence receipts to human
review. A missing date stays missing — ``to_receipt()`` raises instead
of inventing one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from dateutil import parser as date_parser

from vericlaim.errors import ExtractionError
from vericlaim.models import LineItem, Receipt

_AMOUNT_RE = re.compile(r"^(?P<name>.+?)\s+(?P<amount>[S$]?[0-9O][0-9O,]*\.[0-9O]{2})\s*$")
# Item lines show quantity x unit price AND line total: "Headphones X  1 x $99.00  $99.00".
_ITEM_RE = re.compile(
    r"^(?P<name>.+?)\s+(?P<qty>\d+)\s*x\s+(?P<unit>[S$]?[0-9O][0-9O,]*\.[0-9O]{2})\s+(?P<total>[S$]?[0-9O][0-9O,]*\.[0-9O]{2})\s*$"
)
_DATE_RE = re.compile(r"DATE:\s*(?P<value>.+)", re.IGNORECASE)


def _clean_amount(token: str) -> tuple[Decimal, bool]:
    """Normalise an OCR amount token. Returns (value, was_noisy)."""
    noisy = False
    cleaned = token.strip().replace(",", "")
    if cleaned.startswith("S"):
        cleaned = "$" + cleaned[1:]
        noisy = True
    if "O" in cleaned or "o" in cleaned:
        cleaned = cleaned.replace("O", "0").replace("o", "0")
        noisy = True
    cleaned = cleaned.lstrip("$")
    try:
        return Decimal(cleaned), noisy
    except InvalidOperation as exc:
        raise ExtractionError(f"Unparseable amount {token!r}") from exc


def _parse_date(value: str) -> date | None:
    value = value.strip()
    if not value or set(value) <= set("_- "):
        return None
    # OCR often reads 0 as O inside an ISO date ("2026-O4-09"). Repair
    # only when the repaired value is a well-formed ISO/US date, so a
    # month name like "October" is never mangled.
    repaired = value.replace("O", "0").replace("o", "0")
    if re.match(r"^\d{4}[-/]\d{2}[-/]\d{2}$", repaired):
        value = repaired
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            from datetime import datetime

            return datetime.strptime(value, fmt).date()  # noqa: DTZ007
        except ValueError:
            continue
    try:
        return date_parser.parse(value, fuzzy=True).date()
    except (ValueError, OverflowError):
        return None


@dataclass
class ParsedReceipt:
    merchant: str | None
    purchase_date: date | None
    line_items: list[LineItem] = field(default_factory=list)
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    ocr_confidence: float = 1.0
    issues: list[str] = field(default_factory=list)
    raw_text: str = ""

    def to_receipt(self, receipt_id: str) -> Receipt:
        if self.purchase_date is None:
            raise ExtractionError(
                "Cannot build a Receipt: purchase date is missing from the receipt text."
            )
        if not self.line_items:
            raise ExtractionError(
                "Cannot build a Receipt: no line items parsed from the receipt text."
            )
        if self.subtotal is None or self.tax is None or self.total is None:
            raise ExtractionError(
                "Cannot build a Receipt: subtotal, tax, or total is missing from the receipt text."
            )
        return Receipt(
            receipt_id=receipt_id,
            merchant=self.merchant or "Unknown merchant",
            purchase_date=self.purchase_date,
            line_items=self.line_items,
            subtotal=self.subtotal,
            tax=self.tax,
            total=self.total,
            raw_text=self.raw_text,
            ocr_confidence=self.ocr_confidence,
        )


class ReceiptParser:
    """Deterministic parser for the receipt formats in evals/cases, plus
    common variants (ISO / US dates, $ amounts, SUBTOTAL/TAX/TOTAL lines)."""

    def parse(self, raw_text: str) -> ParsedReceipt:
        lines = [ln.strip() for ln in raw_text.strip().splitlines() if ln.strip()]
        parsed = ParsedReceipt(merchant=None, purchase_date=None, raw_text=raw_text)
        noisy_tokens = 0
        for line in lines:
            if parsed.merchant is None:
                parsed.merchant = line
                continue
            date_match = _DATE_RE.search(line)
            if date_match:
                parsed.purchase_date = _parse_date(date_match.group("value"))
                if parsed.purchase_date is None:
                    parsed.issues.append("missing_purchase_date")
                continue
            item_match = _ITEM_RE.match(line)
            if item_match:
                name = item_match.group("name").strip()
                unit_price, noisy_unit = _clean_amount(item_match.group("unit"))
                line_total, noisy_total = _clean_amount(item_match.group("total"))
                if noisy_unit or noisy_total:
                    noisy_tokens += 1
                    parsed.issues.append("ocr_glyph_noise_corrected")
                if "..." in name or "*" in name:
                    parsed.issues.append("partial_item_name")
                parsed.line_items.append(
                    LineItem(
                        name=name,
                        quantity=int(item_match.group("qty")),
                        unit_price=unit_price,
                        total=line_total,
                    )
                )
                continue
            amount_match = _AMOUNT_RE.match(line)
            if not amount_match:
                continue
            name = amount_match.group("name").strip()
            value, noisy = _clean_amount(amount_match.group("amount"))
            if noisy:
                noisy_tokens += 1
                parsed.issues.append("ocr_glyph_noise_corrected")
            upper = name.upper()
            if upper.startswith("SUBTOTAL"):
                parsed.subtotal = value
            elif upper.startswith("TAX"):
                parsed.tax = value
            elif upper.startswith("TOTAL"):
                parsed.total = value
            else:
                if "..." in name or "*" in name:
                    parsed.issues.append("partial_item_name")
                parsed.line_items.append(
                    LineItem(name=name, quantity=1, unit_price=value, total=value)
                )
        if parsed.purchase_date is None and "missing_purchase_date" not in parsed.issues:
            parsed.issues.append("missing_purchase_date")
        if not parsed.line_items:
            parsed.issues.append("no_line_items")
        # Heuristic OCR confidence: each corrected amount token and each
        # partial name costs confidence. This is an estimate, not a real
        # OCR score — real scores come from the OCR engine (ocr.py).
        parsed.ocr_confidence = max(
            0.5, 1.0 - 0.05 * noisy_tokens - 0.1 * parsed.issues.count("partial_item_name")
        )
        return parsed

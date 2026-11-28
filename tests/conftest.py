"""Shared fixtures: one clean claim, plus its broken variants."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from vericlaim.models import ClaimInput, ClaimType, LineItem, PolicyClause, Receipt


@pytest.fixture
def clean_claim() -> ClaimInput:
    return ClaimInput(
        claim_id="CLM-001",
        claim_type=ClaimType.WARRANTY_CLAIM,
        claim_date=date(2026, 3, 10),
        receipt=Receipt(
            receipt_id="R-1001",
            merchant="Acme Electronics",
            purchase_date=date(2026, 1, 10),
            line_items=[
                LineItem(
                    name="Headphones X",
                    quantity=1,
                    unit_price=Decimal("99.00"),
                    total=Decimal("99.00"),
                )
            ],
            subtotal=Decimal("99.00"),
            tax=Decimal("8.91"),
            total=Decimal("107.91"),
        ),
        policy_clauses=[
            PolicyClause(
                clause_id="W-1",
                text="Warranty covers defects for 365 days.",
                kind="warranty_window",
                window_days=365,
            )
        ],
        description="Headphones stopped charging after two months.",
        amount_claimed=Decimal("99.00"),
    )

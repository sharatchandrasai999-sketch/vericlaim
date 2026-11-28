"""Deterministic rules. Each rule is a pure function returning a
``VerificationCheck`` — independently testable, independently auditable.

Money uses ``Decimal`` with a 1-cent tolerance (tax rounding). Dates use
real date arithmetic: ``claim_date - purchase_date`` in days.

Every failing check carries a ``failure_kind``:
- ``integrity`` — the numbers cannot be trusted, so no verdict can be
  derived from them. The decision gate routes these to human review.
- ``eligibility`` — the numbers are sound and a clear rule disqualifies
  the claim. The decision gate may deterministically DENY these.
"""

from __future__ import annotations

from decimal import Decimal

from vericlaim.models import ClaimInput, VerificationCheck

CENT = Decimal("0.01")


def check_line_item_sums(claim: ClaimInput) -> VerificationCheck:
    """Every line item's total must equal quantity x unit price."""
    for item in claim.receipt.line_items:
        expected = item.unit_price * item.quantity
        if abs(item.total - expected) > CENT:
            return VerificationCheck(
                check_id="line_item_sums",
                name="Line-item sums",
                passed=False,
                detail=f"{item.name!r}: stated {item.total}, expected {expected} "
                f"({item.quantity} x {item.unit_price})",
                failure_kind="integrity",
            )
    return VerificationCheck(
        check_id="line_item_sums",
        name="Line-item sums",
        passed=True,
        detail="All line items sum correctly.",
    )


def check_total_math(claim: ClaimInput) -> VerificationCheck:
    """Receipt total must equal subtotal + tax, and subtotal must equal the line items."""
    receipt = claim.receipt
    line_sum = sum((i.total for i in receipt.line_items), Decimal("0"))
    if abs(line_sum - receipt.subtotal) > CENT:
        return VerificationCheck(
            check_id="total_math",
            name="Total math",
            passed=False,
            detail=f"Line items sum to {line_sum}, subtotal states {receipt.subtotal}.",
            failure_kind="integrity",
        )
    expected_total = receipt.subtotal + receipt.tax
    if abs(expected_total - receipt.total) > CENT:
        return VerificationCheck(
            check_id="total_math",
            name="Total math",
            passed=False,
            detail=f"Subtotal + tax = {expected_total}, total states {receipt.total}.",
            failure_kind="integrity",
        )
    return VerificationCheck(
        check_id="total_math",
        name="Total math",
        passed=True,
        detail="Subtotal and total reconcile.",
    )


def check_claim_window(claim: ClaimInput) -> VerificationCheck:
    """Claim must fall inside the policy window (purchase -> claim)."""
    windows = [c.window_days for c in claim.policy_clauses if c.window_days is not None]
    if not windows:
        return VerificationCheck(
            check_id="claim_window",
            name="Claim window",
            passed=True,
            detail="No window clause present; window check skipped (not a pass by evidence).",
        )
    window = min(windows)  # most restrictive window governs
    elapsed = (claim.claim_date - claim.receipt.purchase_date).days
    if elapsed < 0:
        return VerificationCheck(
            check_id="claim_window",
            name="Claim window",
            passed=False,
            detail=(
                f"Claim date {claim.claim_date} precedes "
                f"purchase date {claim.receipt.purchase_date}."
            ),
            failure_kind="integrity",
        )
    if elapsed > window:
        return VerificationCheck(
            check_id="claim_window",
            name="Claim window",
            passed=False,
            detail=f"Claim filed {elapsed} days after purchase; window is {window} days.",
            failure_kind="eligibility",
        )
    return VerificationCheck(
        check_id="claim_window",
        name="Claim window",
        passed=True,
        detail=f"Claim filed {elapsed} days after purchase; window is {window} days.",
    )


def check_exclusion(claim: ClaimInput) -> VerificationCheck:
    """An explicit exclusion clause that matches the claim cause blocks it.

    A clause only counts when its ``applies_to`` cause phrase appears in
    the customer's description or the receipt text. A generic
    "not covered" warranty clause is *not* an exclusion — it is a
    contradiction carrier, handled by the router / decision gate.
    """
    haystack = f"{claim.description} {claim.receipt.raw_text or ''}".lower()
    for clause in claim.policy_clauses:
        if clause.kind != "exclusion" or not clause.applies_to:
            continue
        if clause.applies_to.lower() in haystack:
            return VerificationCheck(
                check_id="exclusion",
                name="Exclusion clause",
                passed=False,
                detail=f"Claim cause matches exclusion clause {clause.clause_id}: {clause.text}",
                failure_kind="eligibility",
            )
    return VerificationCheck(
        check_id="exclusion",
        name="Exclusion clause",
        passed=True,
        detail="No exclusion clause matches the claim cause.",
    )


def check_amount_claimed(claim: ClaimInput) -> VerificationCheck:
    """The amount claimed cannot exceed the receipt total."""
    if claim.amount_claimed > claim.receipt.total + CENT:
        return VerificationCheck(
            check_id="amount_claimed",
            name="Amount claimed",
            passed=False,
            detail=(
                f"Amount claimed {claim.amount_claimed} exceeds "
                f"receipt total {claim.receipt.total}."
            ),
            failure_kind="eligibility",
        )
    return VerificationCheck(
        check_id="amount_claimed",
        name="Amount claimed",
        passed=True,
        detail="Amount claimed is within the receipt total.",
    )

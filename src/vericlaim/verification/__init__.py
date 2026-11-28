"""Deterministic verification layer.

Pure Python, no LLM, no network, no floats for money. This module is
the only thing allowed to *block* an APPROVE / DENY: if it fails, the
claim goes to NEEDS_HUMAN_REVIEW, whatever the LLM said.
"""

from vericlaim.verification.engine import verify_claim
from vericlaim.verification.rules import (
    check_amount_claimed,
    check_claim_window,
    check_exclusion,
    check_line_item_sums,
    check_total_math,
)

__all__ = [
    "check_amount_claimed",
    "check_claim_window",
    "check_exclusion",
    "check_line_item_sums",
    "check_total_math",
    "verify_claim",
]

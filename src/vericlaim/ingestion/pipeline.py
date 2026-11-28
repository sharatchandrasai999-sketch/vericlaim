"""Ingestion pipeline: raw texts -> parsed, typed, issue-flagged input.

One entry point, ``ingest()``, so the adjudication service never calls
the parsers directly. Ingestion never decides anything; it only parses,
normalises, and records what was wrong with the input.
"""

from __future__ import annotations

from dataclasses import dataclass

from vericlaim.ingestion.policy import PolicyParser
from vericlaim.ingestion.receipt import ParsedReceipt, ReceiptParser
from vericlaim.models import PolicyClause


@dataclass
class IngestedClaim:
    parsed_receipt: ParsedReceipt
    clauses: list[PolicyClause]
    issues: list[str]

    @property
    def ocr_confidence(self) -> float:
        return self.parsed_receipt.ocr_confidence


def ingest(receipt_text: str, policy_text: str) -> IngestedClaim:
    parsed = ReceiptParser().parse(receipt_text)
    clauses = PolicyParser().parse(policy_text)
    issues = list(parsed.issues)
    if not clauses:
        issues.append("no_policy_clauses")
    return IngestedClaim(parsed_receipt=parsed, clauses=clauses, issues=issues)

"""Ingestion: raw receipt text / OCR + vendor policy PDFs -> typed input.

Ingestion never decides anything. It parses, normalises, and preserves
the raw text alongside the parsed fields so the verifier can re-check
them.
"""

from vericlaim.ingestion.pipeline import IngestedClaim, ingest
from vericlaim.ingestion.policy import PolicyParser
from vericlaim.ingestion.receipt import ParsedReceipt, ReceiptParser

__all__ = ["IngestedClaim", "ParsedReceipt", "PolicyParser", "ReceiptParser", "ingest"]

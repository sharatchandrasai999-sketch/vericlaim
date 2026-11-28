"""Structured extraction: messy input -> validated ``ClaimInput``.

The LLM is a *proposer* here, never a decider. Its output must pass
Pydantic validation and the deterministic verifier before it can
influence a decision.
"""

from vericlaim.extraction.extractor import (
    ClaimExtractor,
    DeterministicExtractor,
    ExtractionResult,
    LLMClaimExtractor,
)

__all__ = ["ClaimExtractor", "DeterministicExtractor", "ExtractionResult", "LLMClaimExtractor"]

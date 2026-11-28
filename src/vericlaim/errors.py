"""Typed errors. The API maps these to status codes; nothing raises a
bare ``Exception`` across a module boundary.
"""


class VeriClaimError(Exception):
    """Base error for all VeriClaim failures."""


class InvalidTransitionError(VeriClaimError):
    """A state-machine transition that is not in the allowed graph."""


class ExtractionError(VeriClaimError):
    """Structured extraction failed after all retries / fallbacks."""


class VerificationError(VeriClaimError):
    """The deterministic verifier could not run (bad input, not a fail)."""


class CacheError(VeriClaimError):
    """Semantic-cache backend failure. Callers must fall through to the model."""

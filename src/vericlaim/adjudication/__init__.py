"""Adjudication: explicit state machine + decision rule.

The state machine is the only path a claim can take. The decision rule
is the only place APPROVE / DENY can be produced — and in Phase 1 it
never produces either without a passing verification *and* a Phase 3
extraction confidence, so unverified claims land in human review.
"""

from vericlaim.adjudication.decision import decide
from vericlaim.adjudication.service import AdjudicationService
from vericlaim.adjudication.state_machine import ALLOWED_TRANSITIONS, ClaimStateMachine

__all__ = ["ALLOWED_TRANSITIONS", "AdjudicationService", "ClaimStateMachine", "decide"]

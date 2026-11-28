"""Explicit claim state machine.

States are an enum, transitions are a declared graph, and every
transition is recorded in the audit trail. There is no implicit
"just set the status" anywhere in the codebase.
"""

from __future__ import annotations

from vericlaim.errors import InvalidTransitionError
from vericlaim.models import ClaimState

ALLOWED_TRANSITIONS: dict[ClaimState, set[ClaimState]] = {
    ClaimState.RECEIVED: {ClaimState.EXTRACTING, ClaimState.NEEDS_HUMAN_REVIEW},
    ClaimState.EXTRACTING: {ClaimState.VERIFYING, ClaimState.NEEDS_HUMAN_REVIEW},
    ClaimState.VERIFYING: {ClaimState.DECIDED, ClaimState.NEEDS_HUMAN_REVIEW},
    ClaimState.DECIDED: {ClaimState.CLOSED},
    ClaimState.NEEDS_HUMAN_REVIEW: {ClaimState.EXTRACTING, ClaimState.CLOSED},
    ClaimState.CLOSED: set(),
}


class ClaimStateMachine:
    def __init__(self, claim_id: str) -> None:
        self.claim_id = claim_id
        self.state = ClaimState.RECEIVED
        self.audit_trail: list[str] = [f"{claim_id}: RECEIVED"]

    def transition(self, to: ClaimState, *, reason: str = "") -> ClaimState:
        allowed = ALLOWED_TRANSITIONS[self.state]
        if to not in allowed:
            raise InvalidTransitionError(
                f"{self.claim_id}: {self.state.value} -> {to.value} is not allowed "
                f"(allowed: {sorted(s.value for s in allowed) or ['none']})"
            )
        self.state = to
        self.audit_trail.append(f"{self.claim_id}: {to.value}" + (f" ({reason})" if reason else ""))
        return self.state

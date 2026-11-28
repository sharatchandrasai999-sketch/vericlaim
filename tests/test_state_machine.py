"""State machine: only declared transitions are possible."""

from __future__ import annotations

import pytest

from vericlaim.adjudication import ClaimStateMachine
from vericlaim.errors import InvalidTransitionError
from vericlaim.models import ClaimState


def test_happy_path_transitions() -> None:
    m = ClaimStateMachine("CLM-001")
    assert m.state == ClaimState.RECEIVED
    m.transition(ClaimState.EXTRACTING)
    m.transition(ClaimState.VERIFYING)
    m.transition(ClaimState.NEEDS_HUMAN_REVIEW, reason="test")
    assert m.state == ClaimState.NEEDS_HUMAN_REVIEW
    assert len(m.audit_trail) == 4


def test_illegal_transition_raises() -> None:
    m = ClaimStateMachine("CLM-001")
    with pytest.raises(InvalidTransitionError):
        m.transition(ClaimState.CLOSED)  # RECEIVED -> CLOSED is not in the graph


def test_closed_is_terminal() -> None:
    m = ClaimStateMachine("CLM-001")
    m.transition(ClaimState.NEEDS_HUMAN_REVIEW)
    m.transition(ClaimState.CLOSED)
    with pytest.raises(InvalidTransitionError):
        m.transition(ClaimState.EXTRACTING)

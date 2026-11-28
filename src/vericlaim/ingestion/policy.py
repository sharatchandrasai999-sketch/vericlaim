"""Vendor-policy parser (Phase 3).

Extracts ``PolicyClause`` objects from policy text. Contradictory
clauses are kept as separate clauses — the parser never picks a winner.
A clause is an *exclusion* only when it names a specific cause
(accidental / water / commercial …); a generic "defects are NOT
covered" clause stays a warranty clause, because it is the
contradiction carrier, not an exclusion.
"""

from __future__ import annotations

import re

from vericlaim.models import PolicyClause

_CLAUSE_RE = re.compile(r"^\[(?P<cid>[A-Z]+-\d+)\]\s*(?P<text>.+)$")
_WINDOW_RE = re.compile(r"for\s+(?P<days>\d+)\s+days", re.IGNORECASE)
_EXCLUSION_CAUSES = (
    "accidental damage",
    "water damage",
    "liquid exposure",
    "commercial",
    "rental use",
    "drops",
    "cracked",
)


class PolicyParser:
    def parse(self, policy_text: str) -> list[PolicyClause]:
        clauses: list[PolicyClause] = []
        for i, raw_line in enumerate(policy_text.strip().splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            match = _CLAUSE_RE.match(line)
            clause_id, text = (
                (match.group("cid"), match.group("text")) if match else (f"C-{i}", line)
            )
            lower = text.lower()
            window_match = _WINDOW_RE.search(text)
            window_days = int(window_match.group("days")) if window_match else None
            cause = next((c for c in _EXCLUSION_CAUSES if c in lower), None)
            if cause and "not covered" in lower:
                kind, applies_to = "exclusion", cause
            elif "warranty" in lower or window_days is not None:
                kind, applies_to = "warranty_window", None
            else:
                kind, applies_to = "general", None
            clauses.append(
                PolicyClause(
                    clause_id=clause_id,
                    text=text,
                    kind=kind,
                    window_days=window_days,
                    applies_to=applies_to,
                )
            )
        return clauses

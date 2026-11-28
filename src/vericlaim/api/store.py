"""SQLite persistence (Phase 5).

One table, stdlib ``sqlite3``, no ORM and no server: every adjudication
is stored with its full result payload, its raw input, and its review
state. The human-review queue is a query, not a separate system:
claims whose decision is NEEDS_HUMAN_REVIEW and whose review is still
pending. A review is a single validated transition (NEEDS_HUMAN_REVIEW
-> CLOSED) that records who decided, what they decided, and why.

Production swap: this class is the only place that touches SQL, so
replacing it with a Postgres implementation behind the same methods
is a one-file change (see ADR-009).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from vericlaim.errors import InvalidTransitionError
from vericlaim.models import AdjudicationResult, Decision

_SCHEMA = """
CREATE TABLE IF NOT EXISTS adjudications (
    claim_id TEXT PRIMARY KEY,
    decision TEXT NOT NULL,
    state TEXT NOT NULL,
    confidence REAL NOT NULL,
    rationale TEXT NOT NULL,
    model_used TEXT,
    latency_ms REAL NOT NULL,
    cost_usd TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    cache_hit INTEGER NOT NULL,
    payload TEXT NOT NULL,
    raw_input TEXT,
    review_status TEXT NOT NULL DEFAULT 'pending',
    final_decision TEXT,
    reviewer TEXT,
    review_note TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);
"""


class SQLiteClaimStore:
    def __init__(self, path: str) -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute(_SCHEMA)
            self._conn.commit()

    # -- writes -----------------------------------------------------------
    def save(self, result: AdjudicationResult, raw_input: dict[str, Any] | None = None) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO adjudications
                (claim_id, decision, state, confidence, rationale, model_used,
                 latency_ms, cost_usd, prompt_tokens, completion_tokens, cache_hit,
                 payload, raw_input, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.claim_id,
                    result.decision.value,
                    result.state.value,
                    result.confidence,
                    result.rationale,
                    result.model_used,
                    result.latency_ms,
                    str(result.cost.cost_usd),
                    result.cost.prompt_tokens,
                    result.cost.completion_tokens,
                    int(result.cost.cache_hit),
                    result.model_dump_json(),
                    json.dumps(raw_input) if raw_input is not None else None,
                    datetime.now(UTC).isoformat(),
                ),
            )
            self._conn.commit()

    def review(
        self, claim_id: str, *, final_decision: Decision, reviewer: str, note: str = ""
    ) -> dict[str, Any]:
        """Human review: the only way a NEEDS_HUMAN_REVIEW claim closes."""
        row = self._conn.execute(
            "SELECT * FROM adjudications WHERE claim_id=?", (claim_id,)
        ).fetchone()
        if row is None:
            raise KeyError(claim_id)
        if (
            row["decision"] != Decision.NEEDS_HUMAN_REVIEW.value
            or row["review_status"] != "pending"
        ):
            raise InvalidTransitionError(
                f"{claim_id}: only a pending NEEDS_HUMAN_REVIEW claim can be reviewed "
                f"(decision={row['decision']}, review_status={row['review_status']})"
            )
        payload = json.loads(row["payload"])
        payload["audit_trail"].append(
            f"{claim_id}: CLOSED (human review by {reviewer}: {final_decision.value}"
            + (f" — {note}" if note else "")
            + ")"
        )
        with self._lock:
            self._conn.execute(
                """
                UPDATE adjudications
                SET state='CLOSED', review_status='reviewed', final_decision=?,
                    reviewer=?, review_note=?, reviewed_at=?, payload=?
                WHERE claim_id=?
                """,
                (
                    final_decision.value,
                    reviewer,
                    note,
                    datetime.now(UTC).isoformat(),
                    json.dumps(payload),
                    claim_id,
                ),
            )
            self._conn.commit()
        record = self.get(claim_id)
        assert record is not None  # just updated, so it exists
        return record

    # -- reads ------------------------------------------------------------
    def get(self, claim_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM adjudications WHERE claim_id=?", (claim_id,)
        ).fetchone()
        return self._row_to_record(row) if row else None

    def list_claims(
        self,
        *,
        decision: str | None = None,
        state: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM adjudications"
        params: list[object] = []
        clauses: list[str] = []
        if decision:
            clauses.append("decision=?")
            params.append(decision)
        if state:
            clauses.append("state=?")
            params.append(state)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = self._conn.execute(query, params).fetchall()
        return [self._row_to_record(r) for r in rows]

    def review_queue(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT * FROM adjudications
            WHERE decision='NEEDS_HUMAN_REVIEW' AND review_status='pending'
            ORDER BY created_at ASC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def metrics(self) -> dict[str, Any]:
        rows = self._conn.execute(
            "SELECT decision, latency_ms, cost_usd, cache_hit FROM adjudications"
        ).fetchall()
        total = len(rows)
        by_decision: dict[str, int] = {}
        latencies: list[float] = []
        total_cost = Decimal("0")
        cache_hits = 0
        for row in rows:
            by_decision[row["decision"]] = by_decision.get(row["decision"], 0) + 1
            latencies.append(float(row["latency_ms"]))
            total_cost += Decimal(row["cost_usd"])
            cache_hits += int(row["cache_hit"])
        latencies.sort()
        p95 = latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0.0
        pending = self._conn.execute(
            "SELECT COUNT(*) FROM adjudications "
            "WHERE decision='NEEDS_HUMAN_REVIEW' AND review_status='pending'"
        ).fetchone()[0]
        review_count = by_decision.get("NEEDS_HUMAN_REVIEW", 0)
        return {
            "total_claims": total,
            "by_decision": by_decision,
            "human_review_pending": pending,
            "human_review_rate": (review_count / total) if total else 0.0,
            "avg_latency_ms": (sum(latencies) / len(latencies)) if latencies else 0.0,
            "p95_latency_ms": p95,
            "total_cost_usd": str(total_cost),
            "cache_hit_rate": (cache_hits / total) if total else 0.0,
        }

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        payload: dict[str, Any] = json.loads(row["payload"])
        # The row columns are the source of truth for state/decision —
        # a review updates them, and the stored payload still carries
        # the pre-review state.
        payload["state"] = row["state"]
        payload["decision"] = row["decision"]
        payload["review_status"] = row["review_status"]
        payload["final_decision"] = row["final_decision"]
        payload["reviewer"] = row["reviewer"]
        payload["review_note"] = row["review_note"]
        payload["reviewed_at"] = row["reviewed_at"]
        payload["created_at"] = row["created_at"]
        payload["raw_input"] = json.loads(row["raw_input"]) if row["raw_input"] else None
        return payload

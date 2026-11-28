"""Adjudication service: the full pipeline in one place.

Order per request:
1. Deterministic extraction (always, $0) — parses the receipt and
   policy, and gives a first confidence.
2. Semantic-cache lookup on the policy question. A hit means the
   policy interpretation was already paid for.
3. Complexity score -> router. The LLM is only called for complex or
   low-confidence claims, and only when an API key is configured.
   Without a key the service runs in deterministic mode: every claim
   is extracted by the parser, verified by the rule engine, and
   decided by the gate. That mode is the default in this repo.
4. Deterministic verification (5 rules, Decimal math, date arithmetic).
5. Decision gate (integrity -> human review, adversarial -> human
   review, eligibility-only -> DENY, else APPROVE).
6. Cache store + telemetry (tokens, latency, USD cost) + audit trail.

Every step is recorded in the audit trail on the result.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from vericlaim.adjudication.decision import decide
from vericlaim.adjudication.state_machine import ClaimStateMachine
from vericlaim.config import settings
from vericlaim.errors import ExtractionError
from vericlaim.extraction import DeterministicExtractor, LLMClaimExtractor
from vericlaim.ingestion import ingest
from vericlaim.models import (
    AdjudicationResult,
    ClaimInput,
    ClaimState,
    CostRecord,
    Decision,
    PolicyClause,
    RawClaimRequest,
    VerificationCheck,
    VerificationResult,
)
from vericlaim.routing import InMemorySemanticCache, estimate_cost_usd, route_for_claim, score_claim
from vericlaim.telemetry import Timer, log
from vericlaim.verification import verify_claim


def _policy_summary(clauses: list[PolicyClause]) -> str:
    windows = sorted({c.window_days for c in clauses if c.window_days is not None})
    exclusions = sorted({c.applies_to for c in clauses if c.kind == "exclusion" and c.applies_to})
    return f"windows:{windows};exclusions:{exclusions}"


def _cache_query(request: RawClaimRequest) -> str:
    return f"{request.claim_type.value} {request.policy_text}"


@dataclass
class AdjudicationService:
    cache: InMemorySemanticCache = field(default_factory=InMemorySemanticCache)
    llm_model: str | None = None

    def __post_init__(self) -> None:
        if self.llm_model is None:
            self.llm_model = settings.reasoning_model if settings.openai_api_key else None

    # -- structured path (caller already extracted) ----------------------
    def adjudicate_claim(self, claim: ClaimInput) -> AdjudicationResult:
        machine = ClaimStateMachine(claim.claim_id)
        with Timer() as timer:
            machine.transition(ClaimState.EXTRACTING, reason="structured claim supplied by caller")
            machine.transition(ClaimState.VERIFYING, reason="verification engine")
            verification = verify_claim(claim)
            complexity = score_claim(claim)
            decision, rationale = decide(verification, confidence=1.0, complexity=complexity)
            machine.transition(
                ClaimState.NEEDS_HUMAN_REVIEW
                if decision == Decision.NEEDS_HUMAN_REVIEW
                else ClaimState.DECIDED,
                reason=rationale,
            )
        log.info(
            "claim adjudicated",
            claim_id=claim.claim_id,
            decision=decision.value,
            latency_ms=timer.elapsed_ms,
        )
        return AdjudicationResult(
            claim_id=claim.claim_id,
            decision=decision,
            state=machine.state,
            confidence=1.0,
            verification=verification,
            rationale=rationale,
            latency_ms=timer.elapsed_ms,
            model_used="deterministic",
            audit_trail=machine.audit_trail,
        )

    # -- raw path (messy text in, verdict out) ---------------------------
    def adjudicate_raw(self, request: RawClaimRequest) -> AdjudicationResult:
        machine = ClaimStateMachine(request.claim_id)
        with Timer() as timer:
            machine.transition(ClaimState.EXTRACTING, reason="deterministic extraction first ($0)")
            try:
                extraction = DeterministicExtractor().extract(
                    receipt_text=request.receipt_text,
                    policy_text=request.policy_text,
                    description=request.description,
                    claim_id=request.claim_id,
                    claim_date=request.claim_date,
                    amount_claimed=request.amount_claimed,
                    claim_type=request.claim_type,
                )
            except ExtractionError as exc:
                return self._extraction_failed(request, machine, str(exc), timer.live_ms())
            claim = extraction.claim
            confidence = extraction.confidence
            model_used = "deterministic"
            prompt_tokens = completion_tokens = 0
            cache_hit = self.cache.lookup(_cache_query(request)) is not None
            complexity = score_claim(claim)
            route = route_for_claim(complexity, cache_hit=cache_hit)
            if (
                self.llm_model
                and not cache_hit
                and (complexity.score >= 0.5 or confidence < settings.confidence_threshold)
            ):
                try:
                    llm_result = LLMClaimExtractor(model=route.model).extract(
                        receipt_text=request.receipt_text,
                        policy_text=request.policy_text,
                        description=request.description,
                        claim_id=request.claim_id,
                        claim_date=request.claim_date,
                        amount_claimed=request.amount_claimed,
                        claim_type=request.claim_type,
                    )
                    claim, confidence = llm_result.claim, llm_result.confidence
                    model_used = llm_result.model_used
                    prompt_tokens, completion_tokens = (
                        llm_result.prompt_tokens,
                        llm_result.completion_tokens,
                    )
                    machine.audit_trail.append(
                        f"{request.claim_id}: LLM extraction used ({model_used})"
                    )
                except ExtractionError as exc:
                    machine.audit_trail.append(
                        f"{request.claim_id}: LLM extraction failed, "
                        f"deterministic fallback kept ({exc})"
                    )
            machine.transition(ClaimState.VERIFYING, reason="verification engine")
            verification = verify_claim(claim)
            decision, rationale = decide(verification, confidence=confidence, complexity=complexity)
            machine.transition(
                ClaimState.NEEDS_HUMAN_REVIEW
                if decision == Decision.NEEDS_HUMAN_REVIEW
                else ClaimState.DECIDED,
                reason=rationale,
            )
            self.cache.store(_cache_query(request), _policy_summary(claim.policy_clauses))
        cost = CostRecord(
            model=model_used,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=estimate_cost_usd(
                model_used, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
            ),
            cache_hit=cache_hit,
        )
        log.info(
            "claim adjudicated",
            claim_id=request.claim_id,
            decision=decision.value,
            model=model_used,
            cache_hit=cache_hit,
            latency_ms=timer.elapsed_ms,
        )
        return AdjudicationResult(
            claim_id=request.claim_id,
            decision=decision,
            state=machine.state,
            confidence=confidence,
            verification=verification,
            rationale=rationale,
            cost=cost,
            latency_ms=timer.elapsed_ms,
            model_used=model_used,
            audit_trail=machine.audit_trail,
        )

    def _extraction_failed(
        self, request: RawClaimRequest, machine: ClaimStateMachine, error: str, elapsed_ms: float
    ) -> AdjudicationResult:
        """Extraction could not form a valid claim (e.g. missing date).
        That is a human-review signal, never an invented value."""
        ingested = ingest(request.receipt_text, request.policy_text)
        discrepancies = [
            i for i in ingested.issues if i in ("missing_purchase_date", "no_line_items")
        ]
        checks = [
            VerificationCheck(
                check_id="claim_window"
                if "missing_purchase_date" in discrepancies
                else "ingestion",
                name="Ingestion",
                passed=False,
                detail=f"Extraction failed: {error}",
                failure_kind="integrity",
            )
        ]
        verification = VerificationResult(
            claim_id=request.claim_id,
            passed=False,
            checks=checks,
            discrepancies=discrepancies or ["ingestion"],
        )
        rationale = f"Extraction failed ({error}); a human must read the receipt."
        machine.transition(ClaimState.NEEDS_HUMAN_REVIEW, reason=rationale)
        return AdjudicationResult(
            claim_id=request.claim_id,
            decision=Decision.NEEDS_HUMAN_REVIEW,
            state=machine.state,
            confidence=0.0,
            verification=verification,
            rationale=rationale,
            latency_ms=elapsed_ms,
            model_used="deterministic",
            audit_trail=machine.audit_trail,
        )

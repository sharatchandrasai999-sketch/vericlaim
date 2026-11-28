"""Custom telemetry: structured logs + latency / cost accounting.

No LLM call, cache lookup, or verification run happens without a
``TelemetryEvent``. Latency percentiles are computed from the raw
samples, never from a single averaged number.
"""

from __future__ import annotations

import logging
import statistics
import time
from dataclasses import dataclass, field
from decimal import Decimal

import structlog

log = structlog.get_logger("vericlaim")


def configure_logging(level: str = "INFO") -> None:
    # make_filtering_bound_logger takes an int level, not a name.
    level_no = getattr(logging, level.upper(), logging.INFO)
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.add_log_level,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level_no),
    )


@dataclass
class CostRecord:
    """Exact per-request cost accounting (Phase 3 router fills this in)."""

    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    cache_hit: bool = False


@dataclass
class LatencyTracker:
    """Collects raw latency samples; p50/p95 are derived, not averaged."""

    samples_ms: list[float] = field(default_factory=list)

    def record(self, latency_ms: float) -> None:
        self.samples_ms.append(latency_ms)

    def percentile(self, pct: float) -> float | None:
        if not self.samples_ms:
            return None
        if len(self.samples_ms) == 1:
            return self.samples_ms[0]
        return float(statistics.quantiles(self.samples_ms, n=100, method="inclusive")[int(pct) - 1])

    @property
    def p50_ms(self) -> float | None:
        return self.percentile(50)

    @property
    def p95_ms(self) -> float | None:
        return self.percentile(95)


class Timer:
    """Context manager: ``with Timer() as t: ...`` then ``t.elapsed_ms``.

    ``elapsed_ms`` is also readable *inside* the block (via a live
    computation), because error paths need the latency before the
    block exits.
    """

    def __enter__(self) -> Timer:
        self._start = time.perf_counter()
        self.elapsed_ms = 0.0
        return self

    def __exit__(self, *exc: object) -> None:
        self.elapsed_ms = (time.perf_counter() - self._start) * 1000

    def live_ms(self) -> float:
        return (time.perf_counter() - self._start) * 1000

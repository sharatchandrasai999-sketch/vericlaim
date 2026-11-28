"""FastAPI app factory (Phase 5: full API + dashboard)."""

from __future__ import annotations

import time

from fastapi import FastAPI, Request

from vericlaim.api.routes import router
from vericlaim.telemetry import configure_logging, log

configure_logging()


def create_app() -> FastAPI:
    app = FastAPI(
        title="VeriClaim",
        version="0.1.0",
        description="Autonomous Consumer & Warranty Dispute Adjudicator",
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):  # type: ignore[no-untyped-def]
        start = time.perf_counter()
        response = await call_next(request)
        log.info(
            "http request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            latency_ms=(time.perf_counter() - start) * 1000,
        )
        return response

    app.include_router(router)
    return app


app = create_app()

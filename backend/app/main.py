"""CLINEXUS backend application factory.

Run (from backend/):
    uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log --no-server-header
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import REQUEST_ID_HEADER, register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware

logger = logging.getLogger("clinexus.app")

TELEMETRY_DISABLED = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,  # also ignores FASTAPI_OTEL_AUTO_CONFIGURE=true
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.secret_values())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "service starting",
            extra={"fields": {"service": settings.app_name, "version": settings.app_version, "env": settings.app_env}},
        )
        yield
        logger.info("service stopping", extra={"fields": {"service": settings.app_name}})

    app = FastAPI(
        title="CLINEXUS Backend",
        version=settings.app_version,
        debug=False,  # never: debug responses would leak tracebacks
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
        # FastAPI's built-in OpenTelemetry would record request bodies, exception messages
        # and stack traces (potential PHI) and could export them via OTLP environment
        # variables. Off until an approved, PHI-safe observability design exists.
        telemetry=TELEMETRY_DISABLED,
    )
    app.state.settings = settings

    register_exception_handlers(app)

    # Middleware order: the last one added is the outermost.
    # RequestContext (inner) gives every response a request id + security headers and
    # converts crashes to the standard 500. CORS (outer) then decorates every
    # response, including those 500s, so browsers can read errors.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # explicit allowlist, never "*"
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
        max_age=600,
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    if settings.demo_mode:  # synthetic demo dataset only; see app/api/v1/demo.py
        from app.api.v1 import demo

        app.include_router(demo.router, prefix=settings.api_v1_prefix)
    return app

"""FastAPI application factory."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from evidencehub.config import get_settings
from evidencehub.errors import install_error_handlers
from evidencehub.logging_config import configure_logging, org_id_var, request_id_var, user_id_var
from evidencehub.metrics import HTTP_LATENCY, HTTP_REQUESTS
from evidencehub.routers import (
    auth,
    chat,
    conversations,
    documents,
    evaluation,
    organization,
    retrieval,
    system,
)

log = logging.getLogger("evidencehub.http")

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Endpoints that must work without the CSRF header (probes, scrapers).
_CSRF_EXEMPT = {"/health", "/ready", "/metrics"}


def _warm_up_models() -> None:
    """Load embedding/reranker models in the background so the first chat isn't slow."""
    try:
        from evidencehub.embeddings import get_embedder
        from evidencehub.retrieval.rerank import get_reranker

        get_embedder().embed_query("warm up")
        reranker = get_reranker()
        if reranker:
            reranker.score("warm up", ["warm up"])
        log.info("models_warm")
        from evidencehub.llm.factory import get_llm

        get_llm()  # resolve LLM_PROVIDER=auto now rather than on the first question
    except Exception:  # pragma: no cover - surfaced on first real request instead
        log.exception("model_warmup_failed")
    if get_settings().bootstrap_demo_data:
        _bootstrap_demo_data()


def _bootstrap_demo_data() -> None:
    """Public demo: load the sample documents in this process (reuses the loaded models).

    Runs after the server is listening, so the host's health check passes while the
    samples are embedded. Already-ingested samples are skipped (matched by content hash).
    """
    try:
        from evidencehub.samples import ingest_demo_samples

        ingest_demo_samples()
        log.info("demo_data_ready")
    except Exception:  # pragma: no cover - visible in logs and on the Documents page
        log.exception("demo_data_bootstrap_failed")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if get_settings().environment != "test":
        threading.Thread(target=_warm_up_models, name="warmup", daemon=True).start()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    app = FastAPI(
        title="EvidenceHub API",
        version="0.1.0",
        description="Multi-tenant knowledge copilot with grounded, cited answers.",
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        request_id_var.set(rid)
        user_id_var.set(None)
        org_id_var.set(None)

        if (
            request.method in _UNSAFE_METHODS
            and request.url.path not in _CSRF_EXEMPT
            and request.headers.get(settings.csrf_header_name) != settings.csrf_header_value
        ):
            return JSONResponse(
                {
                    "error": {
                        "code": "csrf_failed",
                        "request_id": rid,
                        "details": {},
                        "message": "Missing anti-CSRF header.",
                    }
                },
                status_code=403,
                headers={"X-Request-ID": rid},
            )

        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            elapsed = time.perf_counter() - start
            route = request.scope.get("route")
            route_path = getattr(route, "path", "unmatched")
            HTTP_REQUESTS.labels(request.method, route_path, str(status)).inc()
            HTTP_LATENCY.labels(request.method, route_path).observe(elapsed)
            if request.url.path not in ("/health", "/metrics"):
                log.info(
                    "request",
                    extra={
                        "method": request.method,
                        "path": request.url.path,
                        "route": route_path,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 1),
                    },
                )
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    # CORS must be the outermost middleware so preflights and errors carry CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", settings.csrf_header_name, "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    for router in (
        system.router,
        auth.router,
        organization.router,
        documents.router,
        conversations.router,
        chat.router,
        retrieval.router,
        evaluation.router,
    ):
        app.include_router(router)

    return app


app = create_app()

"""Health, readiness, metrics and (non-secret) runtime configuration."""

from __future__ import annotations

import logging
from typing import Any

import redis
from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from evidencehub.config import get_settings
from evidencehub.db import get_engine
from evidencehub.deps import AuthContext, get_auth
from evidencehub.llm.factory import describe_llm

router = APIRouter(tags=["system"])
log = logging.getLogger(__name__)


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: the process is up. Does not touch dependencies."""
    return {"status": "ok"}


@router.get("/ready")
def ready() -> JSONResponse:
    """Readiness: dependencies needed to serve traffic are reachable."""
    settings = get_settings()
    checks: dict[str, str] = {}
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        log.warning("ready_check_database_failed", extra={"error": str(exc)[:200]})
        checks["database"] = "unavailable"

    if settings.queue_backend == "redis" and settings.redis_url:
        try:
            redis.Redis.from_url(settings.redis_url, socket_timeout=1).ping()
            checks["redis"] = "ok"
        except redis.RedisError:
            checks["redis"] = "unavailable"
    else:
        checks["redis"] = "skipped"

    ok = all(v in ("ok", "skipped") for v in checks.values())
    return JSONResponse(
        {"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503
    )


@router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/system/config")
def system_config(_: AuthContext = Depends(get_auth)) -> dict[str, Any]:
    """Non-secret configuration, shown on the Settings page."""
    s = get_settings()
    return {
        "environment": s.environment,
        "llm": describe_llm(),
        "embedding": {
            "provider": s.embedding_provider,
            "model": s.embedding_model,
            "dimensions": s.embedding_dim,
        },
        "reranker": {"enabled": s.reranker_enabled, "model": s.reranker_model},
        "retrieval": {
            "vector_k": s.retrieval_vector_k,
            "lexical_k": s.retrieval_lexical_k,
            "rrf_k": s.retrieval_rrf_k,
            "rerank_candidates": s.retrieval_rerank_candidates,
            "final_k": s.retrieval_final_k,
            "evidence_min_rerank_score": s.evidence_min_rerank_score,
            "context_token_budget": s.context_token_budget,
        },
        "chunking": {
            "target_tokens": s.chunk_target_tokens,
            "max_tokens": s.chunk_max_tokens,
            "overlap_tokens": s.chunk_overlap_tokens,
        },
        "uploads": {"max_mb": s.max_upload_mb, "allowed_file_types": s.allowed_file_types},
        "queue_backend": s.queue_backend,
        "storage_backend": s.storage_backend,
    }

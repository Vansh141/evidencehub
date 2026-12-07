"""Background job queue for document ingestion.

The database `documents.status` column is the source of truth; the queue only carries
"please process document X" messages. That makes the worker idempotent and lets it
recover from lost messages by sweeping for stale `queued`/`processing` documents.

Backends:
* redis  - production/local Docker. API LPUSHes, worker BRPOPs.
* inline - no Redis required: the API process ingests in a background thread.
           Handy for tests and running without Docker.
"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Protocol

import redis

from evidencehub.config import get_settings

log = logging.getLogger(__name__)

INGEST_QUEUE = "evidencehub:ingest"


class JobQueue(Protocol):
    def enqueue_ingestion(self, document_id: uuid.UUID) -> None: ...


class RedisJobQueue:
    def __init__(self, client: redis.Redis) -> None:
        self.redis = client

    def enqueue_ingestion(self, document_id: uuid.UUID) -> None:
        self.redis.lpush(INGEST_QUEUE, str(document_id))

    def dequeue(self, timeout_seconds: int = 5) -> uuid.UUID | None:
        item = self.redis.brpop([INGEST_QUEUE], timeout=timeout_seconds)
        if item is None:
            return None
        _, raw = item
        value = raw.decode() if isinstance(raw, bytes) else str(raw)
        try:
            return uuid.UUID(value)
        except ValueError:
            log.warning("invalid_job_payload", extra={"payload": value[:100]})
            return None


class InlineJobQueue:
    def __init__(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")

    def enqueue_ingestion(self, document_id: uuid.UUID) -> None:
        from evidencehub.ingestion.pipeline import ingest_document

        self._pool.submit(_safe_ingest, ingest_document, document_id)


def _safe_ingest(fn: object, document_id: uuid.UUID) -> None:
    try:
        fn(document_id)  # type: ignore[operator]
    except Exception:  # pragma: no cover - logged and recorded on the document row
        log.exception("inline_ingestion_failed", extra={"document_id": str(document_id)})


@lru_cache
def get_job_queue() -> JobQueue:
    settings = get_settings()
    if settings.queue_backend == "redis":
        if not settings.redis_url:
            raise RuntimeError("QUEUE_BACKEND=redis requires REDIS_URL")
        return RedisJobQueue(redis.Redis.from_url(settings.redis_url))
    return InlineJobQueue()

"""EvidenceHub ingestion worker.

Consumes document ids from the Redis queue and runs the ingestion pipeline. The database
row is the source of truth, so the worker also *recovers* work on startup and every
minute: documents stuck in `queued` (lost message) or `processing` (crashed worker) are
re-enqueued until `WORKER_MAX_ATTEMPTS`, then marked failed with a clear message.

Run:  python -m evidencehub_worker
"""

from __future__ import annotations

import logging
import signal
import time
from datetime import UTC, datetime, timedelta
from types import FrameType

import redis
from sqlalchemy import or_, select

from evidencehub.config import get_settings
from evidencehub.db import session_scope
from evidencehub.embeddings import get_embedder
from evidencehub.ingestion.pipeline import ingest_document
from evidencehub.jobqueue import RedisJobQueue
from evidencehub.logging_config import configure_logging, request_id_var
from evidencehub.models import Document, DocumentStatus

log = logging.getLogger("evidencehub.worker")

SWEEP_INTERVAL_SECONDS = 60
_running = True


def _stop(signum: int, _frame: FrameType | None) -> None:
    global _running
    log.info("worker_stopping", extra={"signal": signum})
    _running = False


def recover_stale_jobs(queue: RedisJobQueue) -> int:
    """Re-enqueue lost/crashed jobs; fail documents that exhausted their attempts."""
    settings = get_settings()
    stale_before = datetime.now(UTC) - timedelta(seconds=settings.worker_stuck_after_seconds)
    requeued = 0
    with session_scope() as db:
        docs = db.scalars(
            select(Document).where(
                or_(
                    Document.status == DocumentStatus.queued,
                    (Document.status == DocumentStatus.processing)
                    & (Document.processing_started_at < stale_before),
                ),
                Document.updated_at < datetime.now(UTC) - timedelta(seconds=30),
            )
        ).all()
        for doc in docs:
            if doc.attempts >= settings.worker_max_attempts:
                doc.status = DocumentStatus.failed
                doc.error_message = (
                    f"Ingestion did not complete after {doc.attempts} attempts. "
                    "Use 'Retry' to try again."
                )
                continue
            if doc.status == DocumentStatus.processing:
                doc.status = DocumentStatus.queued
            queue.enqueue_ingestion(doc.id)
            requeued += 1
    if requeued:
        log.info("stale_jobs_requeued", extra={"count": requeued})
    return requeued


def run() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    if not settings.redis_url:
        raise SystemExit("The worker needs REDIS_URL (or use QUEUE_BACKEND=inline instead).")

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    queue = RedisJobQueue(redis.Redis.from_url(settings.redis_url))
    log.info("worker_loading_models")
    get_embedder().embed_query("warm up")  # fail fast if the model can't be loaded
    log.info("worker_started", extra={"queue": "evidencehub:ingest"})

    last_sweep = 0.0
    while _running:
        try:
            if time.monotonic() - last_sweep > SWEEP_INTERVAL_SECONDS:
                recover_stale_jobs(queue)
                last_sweep = time.monotonic()
            document_id = queue.dequeue(timeout_seconds=5)
            if document_id is None:
                continue
            request_id_var.set(f"job-{document_id.hex[:12]}")
            ingest_document(document_id)
            request_id_var.set(None)
        except redis.ConnectionError:
            log.warning("worker_redis_unavailable_retrying")
            time.sleep(3)
        except Exception:
            log.exception("worker_loop_error")
            time.sleep(1)
    log.info("worker_stopped")


if __name__ == "__main__":
    run()

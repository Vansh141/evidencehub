"""Document ingestion: read -> parse -> chunk -> embed -> store. Idempotent per document."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete

from evidencehub.config import get_settings
from evidencehub.db import session_scope
from evidencehub.embeddings import get_embedder
from evidencehub.ingestion.chunking import ChunkDraft, chunk_blocks
from evidencehub.ingestion.parsers import ParsedDocument, ParseError, parse_document
from evidencehub.metrics import INGESTION_JOBS, INGESTION_LATENCY
from evidencehub.models import Chunk, Document, DocumentStatus
from evidencehub.storage import get_storage

log = logging.getLogger(__name__)

EMBED_BATCH = 64


def chunk_parsed(parsed: ParsedDocument) -> list[ChunkDraft]:
    s = get_settings()
    return chunk_blocks(
        parsed.blocks,
        target_tokens=s.chunk_target_tokens,
        max_tokens=s.chunk_max_tokens,
        overlap_tokens=s.chunk_overlap_tokens,
    )


def source_uri(document_id: uuid.UUID, page_number: int | None, chunk_index: int) -> str:
    uri = f"evidencehub://documents/{document_id}"
    return uri + (f"#page={page_number}" if page_number else f"#chunk={chunk_index}")


def ingest_document(document_id: uuid.UUID) -> bool:
    """Process one document. Returns True on success. Safe to call repeatedly."""
    started = time.perf_counter()

    # Phase 1: claim the job.
    with session_scope() as db:
        doc = db.get(Document, document_id, with_for_update=True)
        if doc is None:
            log.warning("ingest_document_missing", extra={"document_id": str(document_id)})
            return False
        if doc.status == DocumentStatus.ready:
            return True
        doc.status = DocumentStatus.processing
        doc.attempts += 1
        doc.processing_started_at = datetime.now(UTC)
        doc.error_message = None
        org_id, file_type, storage_uri = doc.organization_id, doc.file_type, doc.storage_uri

    log.info("ingest_started", extra={"document_id": str(document_id), "file_type": file_type})

    # Phase 2: heavy work outside any transaction.
    try:
        data = get_storage().read(storage_uri)
        parsed = parse_document(file_type, data)
        drafts = chunk_parsed(parsed)
        if not drafts:
            raise ParseError("No text could be extracted from this document.")
        with session_scope() as db:
            doc = db.get(Document, document_id)
            if doc is None:  # deleted while we were working
                return False
            title = doc.title
        embedder = get_embedder()
        texts = [d.embedding_text(title) for d in drafts]
        vectors: list[list[float]] = []
        for i in range(0, len(texts), EMBED_BATCH):
            vectors.extend(embedder.embed_documents(texts[i : i + EMBED_BATCH]))
    except ParseError as exc:
        _fail(document_id, str(exc))
        return False
    except FileNotFoundError:
        _fail(document_id, "The uploaded file is missing from storage. Please re-upload it.")
        return False
    except Exception as exc:
        log.exception("ingest_crashed", extra={"document_id": str(document_id)})
        _fail(
            document_id,
            f"Unexpected ingestion error ({exc.__class__.__name__}). "
            "Retry, or contact an administrator if it persists.",
        )
        return False

    # Phase 3: replace chunks atomically.
    with session_scope() as db:
        doc = db.get(Document, document_id, with_for_update=True)
        if doc is None:
            return False
        db.execute(delete(Chunk).where(Chunk.document_id == document_id))
        db.add_all(
            Chunk(
                organization_id=org_id,
                document_id=document_id,
                chunk_index=d.chunk_index,
                content=d.text,
                document_title=doc.title,
                page_number=d.page_number,
                section_heading=d.section,
                source_uri=source_uri(document_id, d.page_number, d.chunk_index),
                content_hash=d.content_hash,
                token_count=d.token_count,
                embedding=v,
            )
            for d, v in zip(drafts, vectors, strict=True)
        )
        doc.status = DocumentStatus.ready
        doc.chunk_count = len(drafts)
        doc.page_count = parsed.page_count
        doc.ingested_at = datetime.now(UTC)
        doc.error_message = None

    elapsed = time.perf_counter() - started
    INGESTION_JOBS.labels("success").inc()
    INGESTION_LATENCY.observe(elapsed)
    log.info(
        "ingest_finished",
        extra={
            "document_id": str(document_id),
            "chunks": len(drafts),
            "duration_ms": round(elapsed * 1000),
        },
    )
    return True


def _fail(document_id: uuid.UUID, message: str) -> None:
    INGESTION_JOBS.labels("failed").inc()
    log.warning("ingest_failed", extra={"document_id": str(document_id), "reason": message})
    with session_scope() as db:
        doc = db.get(Document, document_id)
        if doc is not None:
            doc.status = DocumentStatus.failed
            doc.error_message = message[:1000]

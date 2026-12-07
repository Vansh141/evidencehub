"""Load the bundled sample knowledge base into the database or an in-memory store."""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import select

from evidencehub.config import REPO_ROOT
from evidencehub.db import session_scope
from evidencehub.embeddings import Embedder
from evidencehub.ingestion.chunking import chunk_blocks
from evidencehub.ingestion.parsers import parse_document
from evidencehub.ingestion.pipeline import ingest_document, source_uri
from evidencehub.ingestion.validation import validate_upload
from evidencehub.models import Document, DocumentStatus, Organization
from evidencehub.retrieval.store import InMemoryChunkStore
from evidencehub.retrieval.types import ChunkRecord
from evidencehub.storage import get_storage

log = logging.getLogger(__name__)

SAMPLES_DIR = REPO_ROOT / "samples"


@dataclass(frozen=True)
class SampleDoc:
    path: Path
    title: str


def load_manifest(samples_dir: Path = SAMPLES_DIR) -> list[SampleDoc]:
    raw = yaml.safe_load((samples_dir / "manifest.yaml").read_text(encoding="utf-8"))
    return [SampleDoc(samples_dir / d["file"], d["title"]) for d in raw["documents"]]


def build_memory_store(
    docs: list[SampleDoc], embedder: Embedder, organization_id: uuid.UUID
) -> tuple[InMemoryChunkStore, dict[str, uuid.UUID]]:
    """Parse, chunk and embed sample docs into an in-memory store (no database needed)."""
    store = InMemoryChunkStore()
    titles: dict[str, uuid.UUID] = {}
    for doc in docs:
        data = doc.path.read_bytes()
        file_type = doc.path.suffix.lstrip(".").lower()
        doc_id = uuid.uuid5(uuid.NAMESPACE_URL, f"sample:{doc.path.name}")
        titles[doc.title] = doc_id
        drafts = chunk_blocks(parse_document(file_type, data).blocks)
        vectors = embedder.embed_documents([d.embedding_text(doc.title) for d in drafts])
        for d, v in zip(drafts, vectors, strict=True):
            store.add(
                ChunkRecord(
                    chunk_id=uuid.uuid5(doc_id, str(d.chunk_index)),
                    document_id=doc_id,
                    document_title=doc.title,
                    chunk_index=d.chunk_index,
                    content=d.text,
                    page_number=d.page_number,
                    section_heading=d.section,
                    source_uri=source_uri(doc_id, d.page_number, d.chunk_index),
                    token_count=d.token_count,
                ),
                organization_id=organization_id,
                embedding=v,
            )
    return store, titles


def ingest_samples_into_org(
    org_slug: str, docs: list[SampleDoc] | None = None, *, synchronous: bool = True
) -> list[uuid.UUID]:
    """Upload sample files into an organization (skips files already present by hash)."""
    docs = docs if docs is not None else load_manifest()
    created: list[uuid.UUID] = []
    with session_scope() as db:
        org = db.scalar(select(Organization).where(Organization.slug == org_slug))
        if org is None:
            raise SystemExit(f"Organization '{org_slug}' not found. Run `make seed` first.")
        org_id = org.id

    for doc in docs:
        data = doc.path.read_bytes()
        content_hash = hashlib.sha256(data).hexdigest()
        validated = validate_upload(
            doc.path.name,
            data,
            allowed_types=["pdf", "docx", "md", "txt", "html"],
            max_bytes=50 * 1024 * 1024,
        )
        with session_scope() as db:
            existing = db.scalar(
                select(Document).where(
                    Document.organization_id == org_id, Document.content_hash == content_hash
                )
            )
            if existing is not None:
                if existing.status == DocumentStatus.ready:
                    log.info("sample_exists", extra={"title": doc.title})
                    continue
                document_id = existing.id
            else:
                document_id = uuid.uuid4()
                uri = get_storage().save(f"{org_id}/{document_id}/{validated.filename}", data)
                db.add(
                    Document(
                        id=document_id,
                        organization_id=org_id,
                        title=doc.title,
                        filename=validated.filename,
                        file_type=validated.file_type,
                        mime_type=validated.mime_type,
                        size_bytes=len(data),
                        content_hash=content_hash,
                        storage_uri=uri,
                        status=DocumentStatus.queued,
                    )
                )
        created.append(document_id)
        if synchronous:
            ok = ingest_document(document_id)
            print(f"  {'ok ' if ok else 'ERR'} {doc.title}")
        else:
            from evidencehub.jobqueue import get_job_queue

            get_job_queue().enqueue_ingestion(document_id)
            print(f"  queued {doc.title}")
    return created


def ingest_demo_samples(*, include_isolation_demo: bool = True, synchronous: bool = True) -> None:
    """Load the sample knowledge base into the demo org (+ the Globex isolation doc)."""
    from evidencehub.seed import DEMO_ORG_SLUG, ISOLATION_ORG_SLUG

    print(f"Ingesting sample documents into '{DEMO_ORG_SLUG}'...")
    ingest_samples_into_org(DEMO_ORG_SLUG, synchronous=synchronous)
    if include_isolation_demo:
        print(f"Ingesting isolation-demo document into '{ISOLATION_ORG_SLUG}'...")
        ingest_samples_into_org(
            ISOLATION_ORG_SLUG,
            [
                SampleDoc(
                    SAMPLES_DIR / "globex" / "globex-security-handbook.md",
                    "Globex Security Handbook",
                )
            ],
            synchronous=synchronous,
        )

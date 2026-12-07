"""Test configuration.

Unit tests need no infrastructure: hash embeddings, no reranker download, extractive LLM.
Integration tests (tests/integration) need PostgreSQL + pgvector via TEST_DATABASE_URL and
are skipped otherwise.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

# Must happen before any evidencehub import: settings are cached on first use.
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "EMBEDDING_PROVIDER": "hash",
        "RERANKER_ENABLED": "false",
        "QUEUE_BACKEND": "inline",
        "REDIS_URL": "",
        "LLM_PROVIDER": "extractive",
        "LOG_JSON": "false",
        "LOG_LEVEL": "WARNING",
        "RATE_LIMIT_CHAT_PER_MINUTE": "1000",
        "RATE_LIMIT_UPLOAD_PER_MINUTE": "1000",
        "RATE_LIMIT_AUTH_PER_MINUTE": "1000",
        # Hash embeddings are lexical; use a gate that suits them.
        "EVIDENCE_MIN_VECTOR_SCORE": "0.2",
    }
)
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.setdefault("STORAGE_DIR", str(Path(__file__).parent / ".storage"))

import pytest

from evidencehub.embeddings import HashEmbedder
from evidencehub.models import Role
from evidencehub.retrieval.store import InMemoryChunkStore
from evidencehub.retrieval.types import AccessScope, ChunkRecord

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLES = REPO_ROOT / "samples"


class KeywordReranker:
    """Deterministic stand-in for the cross-encoder: overlap of query terms, centered."""

    name = "fake-keyword-reranker"

    def score(self, query: str, passages: list[str]) -> list[float]:
        from evidencehub.retrieval.lexical import stemmed_terms

        q = stemmed_terms(query)
        return [len(q & stemmed_terms(p)) * 2.0 - 3.0 for p in passages]


def make_record(
    doc_id: uuid.UUID,
    title: str,
    idx: int,
    content: str,
    section: str | None = None,
    page: int | None = None,
) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=uuid.uuid5(doc_id, str(idx)),
        document_id=doc_id,
        document_title=title,
        chunk_index=idx,
        content=content,
        page_number=page,
        section_heading=section,
        source_uri=f"evidencehub://documents/{doc_id}#chunk={idx}",
        token_count=len(content.split()),
    )


@pytest.fixture
def embedder() -> HashEmbedder:
    return HashEmbedder(384)


@pytest.fixture
def two_tenant_store(
    embedder: HashEmbedder,
) -> Iterator[tuple[InMemoryChunkStore, AccessScope, AccessScope]]:
    """Org A and org B both have a password policy with different values."""
    store = InMemoryChunkStore()
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    doc_a, doc_b, doc_secret = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    rows = [
        (
            org_a,
            make_record(
                doc_a,
                "A Security Policy",
                0,
                "Passwords must be at least 14 characters long.",
                "Passwords",
            ),
            "viewer",
        ),
        (
            org_a,
            make_record(
                doc_a, "A Security Policy", 1, "Visitors must sign in at reception.", "Visitors"
            ),
            "viewer",
        ),
        (
            org_a,
            make_record(
                doc_secret,
                "A Board Minutes",
                0,
                "Password policy exceptions were approved for the board.",
                "Minutes",
            ),
            "admin",
        ),
        (
            org_b,
            make_record(
                doc_b,
                "B Security Policy",
                0,
                "Passwords must be at least 8 characters long.",
                "Passwords",
            ),
            "viewer",
        ),
    ]
    for org, record, access in rows:
        store.add(
            record,
            organization_id=org,
            embedding=embedder.embed_documents([record.rerank_text()])[0],
            access_role=access,
        )
    yield (
        store,
        AccessScope.for_role(org_a, Role.viewer),
        AccessScope.for_role(org_b, Role.viewer),
    )

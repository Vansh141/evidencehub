"""Chunk stores: the only place that knows how chunks are searched.

`PgChunkStore` is used in production. `InMemoryChunkStore` implements the same contract
for fast, infrastructure-free unit tests and evaluation runs.

Both enforce `AccessScope` *inside* the search, so a tenant's results can never contain
another tenant's chunks, even before ranking.
"""

from __future__ import annotations

import math
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import Session

from evidencehub.models import Chunk, Document, DocumentStatus
from evidencehub.retrieval.lexical import query_terms, to_or_tsquery
from evidencehub.retrieval.lexical import stem as _stem
from evidencehub.retrieval.types import AccessScope, ChunkRecord

ScoredChunks = list[tuple[ChunkRecord, float]]


class ChunkStore(Protocol):
    def vector_search(self, scope: AccessScope, embedding: list[float], k: int) -> ScoredChunks:
        """Return up to k chunks by cosine similarity (higher is better)."""
        ...

    def lexical_search(self, scope: AccessScope, query: str, k: int) -> ScoredChunks:
        """Return up to k chunks by full-text relevance (higher is better)."""
        ...


def _record(row: Any) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=row.id,
        document_id=row.document_id,
        document_title=row.document_title,
        chunk_index=row.chunk_index,
        content=row.content,
        page_number=row.page_number,
        section_heading=row.section_heading,
        source_uri=row.source_uri,
        token_count=row.token_count,
    )


class PgChunkStore:
    def __init__(self, session: Session, hnsw_ef_search: int = 100) -> None:
        self.session = session
        self.hnsw_ef_search = hnsw_ef_search

    def _scoped(self, stmt: Select[Any], scope: AccessScope) -> Select[Any]:
        stmt = stmt.join(Document, Document.id == Chunk.document_id).where(
            Chunk.organization_id == scope.organization_id,
            Document.organization_id == scope.organization_id,
            Document.status == DocumentStatus.ready,
            Document.access_role.in_(scope.allowed_access_roles),
        )
        if scope.document_ids:
            stmt = stmt.where(Chunk.document_id.in_(scope.document_ids))
        return stmt

    def vector_search(self, scope: AccessScope, embedding: list[float], k: int) -> ScoredChunks:
        distance = Chunk.embedding.cosine_distance(embedding)
        stmt = (
            self._scoped(select(Chunk, (1 - distance).label("score")), scope)
            .order_by(distance)
            .limit(k)
        )
        # Higher ef_search improves HNSW recall when the org filter discards candidates.
        self.session.execute(text(f"SET LOCAL hnsw.ef_search = {int(self.hnsw_ef_search)}"))
        return [(_record(row.Chunk), float(row.score)) for row in self.session.execute(stmt)]

    def lexical_search(self, scope: AccessScope, query: str, k: int) -> ScoredChunks:
        terms = query_terms(query)
        if not terms:
            return []
        tsquery = func.to_tsquery("english", to_or_tsquery(terms))
        rank = func.ts_rank_cd(Chunk.search_vector, tsquery, 32)  # 32: rank/(rank+1)
        stmt = (
            self._scoped(select(Chunk, rank.label("score")), scope)
            .where(Chunk.search_vector.op("@@")(tsquery))
            .order_by(rank.desc(), Chunk.chunk_index)
            .limit(k)
        )
        return [(_record(row.Chunk), float(row.score)) for row in self.session.execute(stmt)]


# --- In-memory implementation -----------------------------------------------------------


@dataclass
class _Entry:
    record: ChunkRecord
    organization_id: uuid.UUID
    access_role: str
    embedding: list[float]
    terms: Counter[str]


class InMemoryChunkStore:
    """Cosine similarity + BM25 over a Python list. For tests and offline evaluation."""

    def __init__(self) -> None:
        self._entries: list[_Entry] = []

    def add(
        self,
        record: ChunkRecord,
        *,
        organization_id: uuid.UUID,
        embedding: list[float],
        access_role: str = "viewer",
    ) -> None:
        text_for_terms = " ".join(
            filter(None, [record.document_title, record.section_heading, record.content])
        )
        terms = Counter(_stem(t) for t in query_terms(text_for_terms, max_terms=100_000))
        self._entries.append(_Entry(record, organization_id, access_role, embedding, terms))

    def _visible(self, scope: AccessScope) -> list[_Entry]:
        return [
            e
            for e in self._entries
            if e.organization_id == scope.organization_id
            and e.access_role in scope.allowed_access_roles
            and (scope.document_ids is None or e.record.document_id in scope.document_ids)
        ]

    def vector_search(self, scope: AccessScope, embedding: list[float], k: int) -> ScoredChunks:
        def cosine(a: list[float], b: list[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b, strict=True))
            na = math.sqrt(sum(x * x for x in a)) or 1.0
            nb = math.sqrt(sum(y * y for y in b)) or 1.0
            return dot / (na * nb)

        scored = [(e.record, cosine(e.embedding, embedding)) for e in self._visible(scope)]
        scored.sort(key=lambda x: -x[1])
        return scored[:k]

    def lexical_search(self, scope: AccessScope, query: str, k: int) -> ScoredChunks:
        q_terms = [_stem(t) for t in query_terms(query)]
        entries = self._visible(scope)
        if not q_terms or not entries:
            return []
        n = len(entries)
        avg_len = sum(sum(e.terms.values()) for e in entries) / n
        k1, b = 1.2, 0.75
        scored: ScoredChunks = []
        for e in entries:
            doc_len = sum(e.terms.values())
            score = 0.0
            for term in q_terms:
                tf = e.terms.get(term, 0)
                if not tf:
                    continue
                df = sum(1 for other in entries if term in other.terms)
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * doc_len / avg_len))
            if score > 0:
                scored.append((e.record, score))
        scored.sort(key=lambda x: -x[1])
        return scored[:k]

"""Retrieval data types. Independent of the database and the LLM."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from evidencehub.models import Role


@dataclass(frozen=True)
class AccessScope:
    """Who is retrieving. Applied inside every store query, never after the fact."""

    organization_id: uuid.UUID
    allowed_access_roles: tuple[str, ...]
    document_ids: tuple[uuid.UUID, ...] | None = None

    @classmethod
    def for_role(
        cls, organization_id: uuid.UUID, role: Role, document_ids: list[uuid.UUID] | None = None
    ) -> AccessScope:
        return cls(
            organization_id=organization_id,
            allowed_access_roles=tuple(role.roles_at_or_below()),
            document_ids=tuple(document_ids) if document_ids else None,
        )


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    chunk_index: int
    content: str
    page_number: int | None
    section_heading: str | None
    source_uri: str
    token_count: int

    def rerank_text(self) -> str:
        header = self.document_title
        if self.section_heading:
            header += f" — {self.section_heading}"
        return f"{header}\n{self.content}"


@dataclass
class Candidate:
    chunk: ChunkRecord
    vector_score: float | None = None
    vector_rank: int | None = None
    lexical_score: float | None = None
    lexical_rank: int | None = None
    fused_score: float = 0.0
    fused_rank: int | None = None
    rerank_score: float | None = None
    final_rank: int | None = None

    @property
    def relevance(self) -> float:
        """The score shown to users: rerank logit if available, else fused RRF score."""
        return self.rerank_score if self.rerank_score is not None else self.fused_score

    def to_debug(self) -> dict[str, Any]:
        return {
            "chunk_id": str(self.chunk.chunk_id),
            "document_id": str(self.chunk.document_id),
            "document_title": self.chunk.document_title,
            "page_number": self.chunk.page_number,
            "section_heading": self.chunk.section_heading,
            "chunk_index": self.chunk.chunk_index,
            "token_count": self.chunk.token_count,
            "preview": self.chunk.content[:280],
            "vector_score": _r(self.vector_score),
            "vector_rank": self.vector_rank,
            "lexical_score": _r(self.lexical_score),
            "lexical_rank": self.lexical_rank,
            "fused_score": _r(self.fused_score),
            "fused_rank": self.fused_rank,
            "rerank_score": _r(self.rerank_score),
            "final_rank": self.final_rank,
        }


def _r(value: float | None) -> float | None:
    return None if value is None else round(float(value), 5)


@dataclass
class RetrievalResult:
    query: str
    candidates: list[Candidate]  # every fused candidate, best first
    selected: list[Candidate]  # what the retriever recommends sending to the LLM
    evidence_sufficient: bool
    evidence_reason: str
    timings_ms: dict[str, float] = field(default_factory=dict)
    embedder: str = ""
    reranker: str | None = None

    def to_debug(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "evidence_sufficient": self.evidence_sufficient,
            "evidence_reason": self.evidence_reason,
            "timings_ms": {k: round(v, 1) for k, v in self.timings_ms.items()},
            "embedder": self.embedder,
            "reranker": self.reranker,
            "candidates": [c.to_debug() for c in self.candidates],
            "selected_chunk_ids": [str(c.chunk.chunk_id) for c in self.selected],
        }

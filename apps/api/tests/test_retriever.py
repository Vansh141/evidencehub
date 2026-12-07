"""Hybrid retriever behavior, including tenant isolation and access filtering."""

from __future__ import annotations

import uuid

from evidencehub.embeddings import HashEmbedder
from evidencehub.models import Role
from evidencehub.retrieval.retriever import HybridRetriever, RetrievalConfig, sub_queries
from evidencehub.retrieval.store import InMemoryChunkStore
from evidencehub.retrieval.types import AccessScope

from .conftest import KeywordReranker


def test_tenant_isolation_never_returns_other_org_chunks(
    two_tenant_store: tuple[InMemoryChunkStore, AccessScope, AccessScope],
    embedder: HashEmbedder,
) -> None:
    store, scope_a, scope_b = two_tenant_store
    retriever = HybridRetriever(store, embedder, KeywordReranker())

    result_a = retriever.retrieve("minimum password length characters", scope_a)
    result_b = retriever.retrieve("minimum password length characters", scope_b)

    assert {c.chunk.document_title for c in result_a.candidates} <= {"A Security Policy"}
    assert {c.chunk.document_title for c in result_b.candidates} == {"B Security Policy"}
    assert "14 characters" in result_a.selected[0].chunk.content
    assert "8 characters" in result_b.selected[0].chunk.content


def test_document_access_role_is_enforced_inside_the_search(
    two_tenant_store: tuple[InMemoryChunkStore, AccessScope, AccessScope],
    embedder: HashEmbedder,
) -> None:
    store, scope_a_viewer, _ = two_tenant_store
    scope_a_admin = AccessScope.for_role(scope_a_viewer.organization_id, Role.admin)
    retriever = HybridRetriever(store, embedder, KeywordReranker())

    viewer_titles = {
        c.chunk.document_title
        for c in retriever.retrieve("password policy", scope_a_viewer).candidates
    }
    admin_titles = {
        c.chunk.document_title
        for c in retriever.retrieve("password policy", scope_a_admin).candidates
    }
    assert "A Board Minutes" not in viewer_titles
    assert "A Board Minutes" in admin_titles


def test_scores_and_ranks_are_recorded_for_the_debugger(
    two_tenant_store: tuple[InMemoryChunkStore, AccessScope, AccessScope],
    embedder: HashEmbedder,
) -> None:
    store, scope_a, _ = two_tenant_store
    result = HybridRetriever(store, embedder, KeywordReranker()).retrieve(
        "password characters", scope_a
    )
    top = result.candidates[0]
    assert top.vector_rank is not None and top.lexical_rank is not None
    assert top.fused_score > 0 and top.rerank_score is not None and top.final_rank == 1
    debug = result.to_debug()
    assert {"timings_ms", "candidates", "selected_chunk_ids"} <= debug.keys()
    assert {"embed_query", "vector_search", "lexical_search", "fusion", "rerank", "total"} <= (
        debug["timings_ms"].keys()
    )


def test_evidence_gate_refuses_irrelevant_questions(
    two_tenant_store: tuple[InMemoryChunkStore, AccessScope, AccessScope],
    embedder: HashEmbedder,
) -> None:
    store, scope_a, _ = two_tenant_store
    retriever = HybridRetriever(
        store, embedder, KeywordReranker(), RetrievalConfig(min_rerank_score=0.0)
    )
    result = retriever.retrieve("quarterly revenue forecast for Europe", scope_a)
    assert not result.evidence_sufficient
    assert result.selected == []


def test_empty_org_returns_no_candidates(embedder: HashEmbedder) -> None:
    retriever = HybridRetriever(InMemoryChunkStore(), embedder, None)
    result = retriever.retrieve("anything", AccessScope.for_role(uuid.uuid4(), Role.admin))
    assert result.candidates == [] and not result.evidence_sufficient
    assert result.evidence_reason == "no_candidates"


def test_sub_queries_split_compound_questions_only() -> None:
    assert sub_queries("What is the minimum password length?") == [
        "What is the minimum password length?"
    ]
    parts = sub_queries("Who approves a $7,000 sponsorship, and how long do I have to submit it?")
    assert parts[1:] == ["Who approves a $7,000 sponsorship", "how long do I have to submit it?"]

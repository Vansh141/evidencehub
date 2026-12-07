"""Hybrid retrieval: vector + lexical -> RRF -> cross-encoder rerank -> evidence gate.

This module knows nothing about HTTP or LLMs, so it can be unit tested and evaluated
on its own (see `tests/test_retriever.py` and `evidencehub.evaluation`).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from evidencehub.config import Settings
from evidencehub.embeddings import Embedder
from evidencehub.retrieval.fusion import reciprocal_rank_fusion
from evidencehub.retrieval.lexical import query_terms
from evidencehub.retrieval.rerank import Reranker
from evidencehub.retrieval.store import ChunkStore
from evidencehub.retrieval.types import AccessScope, Candidate, RetrievalResult

_QUESTION_WORDS = r"(?:how|what|who|whom|when|where|which|why|can|could|do|does|is|are|should|must)"
_SPLIT_RE = re.compile(rf"(?:[,;]\s*and\s+|\s+and\s+|[;?]\s+)(?={_QUESTION_WORDS}\b)", re.I)


def sub_queries(query: str) -> list[str]:
    """The full query plus its clauses when it chains several questions.

    "Who approves a $7,000 sponsorship, and how long do I have to submit receipts?"
    -> [full, "Who approves a $7,000 sponsorship", "how long do I have to submit receipts?"]
    """
    parts = [p.strip(" ,;") for p in _SPLIT_RE.split(query) if p.strip(" ,;")]
    parts = [p for p in parts if len(query_terms(p)) >= 2]
    return [query, *parts] if len(parts) >= 2 else [query]


@dataclass(frozen=True)
class RetrievalConfig:
    vector_k: int = 30
    lexical_k: int = 30
    rrf_k: int = 60
    rerank_candidates: int = 20
    final_k: int = 6
    min_rerank_score: float = -2.0
    # Candidates this far below the gate threshold are still allowed into the context
    # (helps multi-hop questions where the 2nd source is weaker), anything lower is noise.
    context_rerank_margin: float = 4.0
    min_vector_score: float = 0.55

    @classmethod
    def from_settings(cls, s: Settings) -> RetrievalConfig:
        return cls(
            vector_k=s.retrieval_vector_k,
            lexical_k=s.retrieval_lexical_k,
            rrf_k=s.retrieval_rrf_k,
            rerank_candidates=s.retrieval_rerank_candidates,
            final_k=s.retrieval_final_k,
            min_rerank_score=s.evidence_min_rerank_score,
            min_vector_score=s.evidence_min_vector_score,
        )


class HybridRetriever:
    def __init__(
        self,
        store: ChunkStore,
        embedder: Embedder,
        reranker: Reranker | None,
        config: RetrievalConfig | None = None,
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.reranker = reranker
        self.config = config or RetrievalConfig()

    def retrieve(
        self, query: str, scope: AccessScope, final_k: int | None = None
    ) -> RetrievalResult:
        cfg = self.config
        final_k = final_k or cfg.final_k
        timings: dict[str, float] = {}
        t0 = time.perf_counter()

        def lap(name: str, since: float) -> float:
            now = time.perf_counter()
            timings[name] = (now - since) * 1000
            return now

        query_vec = self.embedder.embed_query(query)
        t = lap("embed_query", t0)
        vector_hits = self.store.vector_search(scope, query_vec, cfg.vector_k)
        t = lap("vector_search", t)
        lexical_hits = self.store.lexical_search(scope, query, cfg.lexical_k)
        t = lap("lexical_search", t)

        by_id: dict[object, Candidate] = {}
        for rank, (record, score) in enumerate(vector_hits, start=1):
            cand = by_id.setdefault(record.chunk_id, Candidate(chunk=record))
            cand.vector_score, cand.vector_rank = score, rank
        for rank, (record, score) in enumerate(lexical_hits, start=1):
            cand = by_id.setdefault(record.chunk_id, Candidate(chunk=record))
            cand.lexical_score, cand.lexical_rank = score, rank

        fused = reciprocal_rank_fusion(
            [[r.chunk_id for r, _ in vector_hits], [r.chunk_id for r, _ in lexical_hits]],
            k=cfg.rrf_k,
        )
        candidates: list[Candidate] = []
        for rank, (chunk_id, score) in enumerate(fused, start=1):
            cand = by_id[chunk_id]
            cand.fused_score, cand.fused_rank = score, rank
            candidates.append(cand)
        t = lap("fusion", t)

        shortlist = candidates[: cfg.rerank_candidates]
        if self.reranker and shortlist:
            passages = [c.chunk.rerank_text() for c in shortlist]
            # Compound questions ("who approves X, and how long do I have to Y?") score
            # poorly as a whole against single-topic chunks; score each part too and keep
            # the best match per chunk.
            per_query = [self.reranker.score(q, passages) for q in sub_queries(query)]
            scores = [max(col) for col in zip(*per_query, strict=True)]
            for cand, score in zip(shortlist, scores, strict=True):
                cand.rerank_score = score
            shortlist.sort(key=lambda c: -(c.rerank_score or 0.0))
            candidates = shortlist + candidates[cfg.rerank_candidates :]
            lap("rerank", t)

        for rank, cand in enumerate(candidates, start=1):
            cand.final_rank = rank

        sufficient, reason = self._evidence_gate(candidates)
        selected = self._select(candidates, final_k) if sufficient else []
        timings["total"] = (time.perf_counter() - t0) * 1000

        return RetrievalResult(
            query=query,
            candidates=candidates,
            selected=selected,
            evidence_sufficient=sufficient,
            evidence_reason=reason,
            timings_ms=timings,
            embedder=self.embedder.name,
            reranker=self.reranker.name if self.reranker else None,
        )

    def _evidence_gate(self, candidates: list[Candidate]) -> tuple[bool, str]:
        cfg = self.config
        if not candidates:
            return False, "no_candidates"
        best = candidates[0]
        if self.reranker:
            score = best.rerank_score if best.rerank_score is not None else float("-inf")
            if score < cfg.min_rerank_score:
                return False, f"best_rerank_score {score:.2f} < {cfg.min_rerank_score:.2f}"
            return True, f"best_rerank_score {score:.2f}"
        best_vec = max((c.vector_score or 0.0) for c in candidates)
        has_lexical = any(c.lexical_score for c in candidates)
        if best_vec < cfg.min_vector_score or not has_lexical:
            return False, f"best_vector_score {best_vec:.2f}, lexical_hit={has_lexical}"
        return True, f"best_vector_score {best_vec:.2f}"

    def _select(self, candidates: list[Candidate], final_k: int) -> list[Candidate]:
        top = candidates[:final_k]
        if not self.reranker:
            return top
        floor = self.config.min_rerank_score - self.config.context_rerank_margin
        return [c for c in top if c.rerank_score is not None and c.rerank_score >= floor]

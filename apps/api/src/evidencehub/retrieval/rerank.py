"""Cross-encoder reranking.

Bi-encoder embeddings compress a passage into one vector before seeing the question; a
cross-encoder reads (question, passage) together and scores relevance directly. It is
too slow to run over the whole corpus, so we run it over the ~20 fused candidates.
"""

from __future__ import annotations

import threading
from functools import lru_cache
from typing import Protocol

from evidencehub.config import get_settings
from evidencehub.embeddings import model_cache_dir, onnx_options


class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = f"fastembed:{model_name}"
        self._model = TextCrossEncoder(
            model_name=model_name, cache_dir=model_cache_dir(), **onnx_options()
        )
        self._batch_size = get_settings().rerank_batch_size
        self._lock = threading.Lock()

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        with self._lock:
            return [
                float(s) for s in self._model.rerank(query, passages, batch_size=self._batch_size)
            ]


@lru_cache
def get_reranker() -> Reranker | None:
    settings = get_settings()
    if not settings.reranker_enabled:
        return None
    return CrossEncoderReranker(settings.reranker_model)

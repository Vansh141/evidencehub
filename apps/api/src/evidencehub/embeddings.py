"""Local embedding models.

* fastembed - ONNX `BAAI/bge-small-en-v1.5` (384-d). Runs on CPU, no paid API.
* hash      - deterministic feature-hashing embedder for fast unit tests/CI. It captures
              lexical overlap only; never use it to judge retrieval quality.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from functools import lru_cache
from itertools import pairwise
from typing import Any, Protocol

from evidencehub.config import REPO_ROOT, get_settings


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


def model_cache_dir() -> str:
    settings = get_settings()
    path = settings.model_cache_dir or (REPO_ROOT / ".cache" / "models")
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def onnx_options() -> dict[str, Any]:
    """Keyword arguments shared by every fastembed model (threads, memory arena)."""
    settings = get_settings()
    options: dict[str, Any] = {"threads": settings.model_threads}
    if not settings.onnx_memory_arena:
        options["enable_cpu_mem_arena"] = False
    return options


class FastEmbedEmbedder:
    def __init__(self, model_name: str, dim: int) -> None:
        from fastembed import TextEmbedding

        self.name = f"fastembed:{model_name}"
        self.dim = dim
        settings = get_settings()
        self._batch_size = settings.embedding_batch_size
        self._model = TextEmbedding(
            model_name=model_name, cache_dir=model_cache_dir(), **onnx_options()
        )
        self._lock = threading.Lock()  # ONNX sessions are thread-safe, but batching is not

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with self._lock:
            vectors = list(self._model.embed(texts, batch_size=self._batch_size))
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        with self._lock:
            vector = next(iter(self._model.query_embed(text)))
        return list(vector.tolist())


_WORD_RE = re.compile(r"[a-z0-9]+")


class HashEmbedder:
    def __init__(self, dim: int = 384) -> None:
        self.name = "hash"
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        tokens = _WORD_RE.findall(text.lower())
        features = tokens + [f"{a}_{b}" for a, b in pairwise(tokens)]
        vec = [0.0] * self.dim
        for feature in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[index] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    if settings.embedding_provider == "hash":
        return HashEmbedder(settings.embedding_dim)
    return FastEmbedEmbedder(settings.embedding_model, settings.embedding_dim)

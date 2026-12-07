"""Application configuration.

Every setting is read from environment variables (or a `.env` file at the repo root).
See `.env.example` for documentation of each variable.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- General -------------------------------------------------------------------------
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = True
    # Public demo deployments: allow the demo-user seed even when ENVIRONMENT=production,
    # and load the sample knowledge base in the background on startup.
    allow_demo_seed: bool = False
    bootstrap_demo_data: bool = False

    # --- HTTP / security -------------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    session_cookie_name: str = "eh_session"
    session_ttl_hours: int = 24 * 7
    cookie_secure: bool = False
    # Mutating requests must carry this header; browsers cannot send custom headers
    # cross-origin without a CORS preflight, which blocks CSRF from other sites.
    csrf_header_name: str = "X-Requested-With"
    csrf_header_value: str = "evidencehub"

    # --- Data stores -----------------------------------------------------------------------
    database_url: str = "postgresql+psycopg://evidencehub:evidencehub@localhost:5432/evidencehub"
    redis_url: str | None = "redis://localhost:6379/0"
    queue_backend: Literal["redis", "inline"] = "redis"

    # --- Storage ---------------------------------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: Path = REPO_ROOT / "storage"

    # --- Uploads ---------------------------------------------------------------------------
    max_upload_mb: int = 25
    allowed_file_types: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["pdf", "docx", "md", "txt", "html"]
    )

    # --- Rate limits (requests per minute, per user) ---------------------------------------
    rate_limit_chat_per_minute: int = 20
    rate_limit_upload_per_minute: int = 10
    rate_limit_auth_per_minute: int = 10

    # --- Chunking --------------------------------------------------------------------------
    chunk_target_tokens: int = 650
    chunk_max_tokens: int = 800
    chunk_overlap_tokens: int = 80

    # --- Embeddings & reranking ------------------------------------------------------------
    embedding_provider: Literal["fastembed", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    reranker_enabled: bool = True
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path | None = None
    # ONNX threads per model (None = library default). Small hosts: 1.
    model_threads: int | None = None
    # Texts embedded / passages reranked per batch. Lower them on low-memory hosts.
    embedding_batch_size: int = 32
    rerank_batch_size: int = 32
    # ONNX Runtime's memory arena keeps peak allocations for reuse (faster). Turning it off
    # roughly halves resident memory, which matters on 512 MB hosts.
    onnx_memory_arena: bool = True

    # --- Retrieval -------------------------------------------------------------------------
    retrieval_vector_k: int = 30
    retrieval_lexical_k: int = 30
    retrieval_rrf_k: int = 60
    retrieval_rerank_candidates: int = 20
    retrieval_final_k: int = 6
    # Evidence gate: refuse to answer when the best reranked candidate scores below this.
    # ms-marco cross-encoder logits: relevant passages are usually > 0, unrelated < -5.
    evidence_min_rerank_score: float = -2.0
    # Evidence gate when the reranker is disabled: minimum cosine similarity of the best
    # vector hit, *and* at least one lexical hit.
    evidence_min_vector_score: float = 0.55
    context_token_budget: int = 3500

    # --- LLM -------------------------------------------------------------------------------
    # auto = anthropic (if key set) -> ollama (if reachable) -> extractive demo mode
    llm_provider: Literal["auto", "ollama", "anthropic", "extractive"] = "auto"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-5"
    llm_max_tokens: int = 1024
    llm_temperature: float = 0.1
    llm_timeout_seconds: float = 120.0

    # --- Worker ----------------------------------------------------------------------------
    worker_max_attempts: int = 3
    worker_stuck_after_seconds: int = 900

    @field_validator("cors_origins", "allowed_file_types", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        # Accept "a,b,c" (documented form) or a JSON list '["a","b"]'.
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return json.loads(text)
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @field_validator("anthropic_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, value: object) -> object:
        return None if value in ("", None) else value

    @field_validator("redis_url", mode="before")
    @classmethod
    def _empty_redis_is_none(cls, value: object) -> object:
        return None if value in ("", None) else value

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

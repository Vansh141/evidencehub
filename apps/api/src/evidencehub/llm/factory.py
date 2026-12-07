"""Resolve the configured LLM provider.

LLM_PROVIDER=auto picks, in order: Anthropic (if ANTHROPIC_API_KEY is set), Ollama (if
the server is reachable and the model is pulled), then the extractive demo provider.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from evidencehub.config import get_settings
from evidencehub.llm.anthropic_provider import AnthropicProvider
from evidencehub.llm.base import LLMProvider
from evidencehub.llm.extractive import ExtractiveProvider
from evidencehub.llm.ollama import OllamaProvider

log = logging.getLogger(__name__)

_AUTO_CACHE_SECONDS = 30.0
_auto_cache: tuple[float, LLMProvider] | None = None
_refresh_lock = threading.Lock()
_refresh_thread: threading.Thread | None = None


def _ollama() -> OllamaProvider:
    s = get_settings()
    return OllamaProvider(s.ollama_base_url, s.ollama_model, s.llm_timeout_seconds)


def get_llm() -> LLMProvider:
    s = get_settings()
    if s.llm_provider == "anthropic":
        if not s.anthropic_api_key:
            raise RuntimeError("LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY")
        return AnthropicProvider(
            s.anthropic_api_key.get_secret_value(), s.anthropic_model, s.llm_timeout_seconds
        )
    if s.llm_provider == "ollama":
        return _ollama()
    if s.llm_provider == "extractive":
        return ExtractiveProvider()

    # auto: resolve once (blocking), then re-probe in the background when the cache expires.
    # Probing an Ollama that isn't running can take seconds (on Windows a refused connection
    # to localhost is retried), so a chat request must never wait for it.
    cached = _auto_cache
    if cached is None:
        return _store(_resolve_auto())
    if time.monotonic() - cached[0] >= _AUTO_CACHE_SECONDS:
        _refresh_in_background()
    return cached[1]


def _resolve_auto() -> LLMProvider:
    s = get_settings()
    if s.anthropic_api_key:
        return AnthropicProvider(
            s.anthropic_api_key.get_secret_value(), s.anthropic_model, s.llm_timeout_seconds
        )
    ollama = _ollama()
    return ollama if ollama.is_available() else ExtractiveProvider()


def _store(provider: LLMProvider) -> LLMProvider:
    global _auto_cache
    previous = _auto_cache[1] if _auto_cache else None
    if previous is None or previous.name != provider.name:
        log.info(
            "llm_provider_selected", extra={"provider": provider.name, "model": provider.model}
        )
    _auto_cache = (time.monotonic(), provider)
    return provider


def _refresh_in_background() -> None:
    global _refresh_thread
    with _refresh_lock:
        if _refresh_thread is not None and _refresh_thread.is_alive():
            return

        def run() -> None:
            try:
                _store(_resolve_auto())
            except Exception:  # pragma: no cover - keep serving the cached provider
                log.exception("llm_probe_failed")

        _refresh_thread = threading.Thread(target=run, name="llm-probe", daemon=True)
        _refresh_thread.start()


def describe_llm() -> dict[str, Any]:
    s = get_settings()
    try:
        provider = get_llm()
        return {
            "configured": s.llm_provider,
            "active_provider": provider.name,
            "model": provider.model,
            "anthropic_configured": s.anthropic_api_key is not None,
            "ollama_base_url": s.ollama_base_url,
            "demo_mode": provider.name == "extractive",
        }
    except RuntimeError as exc:
        return {"configured": s.llm_provider, "error": str(exc)}

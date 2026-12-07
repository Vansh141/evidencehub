"""LLM_PROVIDER=auto: resolution order and non-blocking re-probing."""

from __future__ import annotations

import time

import pytest

from evidencehub.config import get_settings
from evidencehub.llm import factory
from evidencehub.llm.ollama import OllamaProvider


@pytest.fixture
def auto_mode(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    get_settings.cache_clear()
    monkeypatch.setattr(factory, "_auto_cache", None)
    yield
    get_settings.cache_clear()


def test_auto_falls_back_to_extractive_then_picks_up_ollama_without_blocking(
    auto_mode, monkeypatch: pytest.MonkeyPatch
):
    available = {"value": False}
    monkeypatch.setattr(OllamaProvider, "is_available", lambda self: available["value"])

    assert factory.get_llm().name == "extractive"

    # Ollama comes up; the cache has expired.
    available["value"] = True
    stamp, provider = factory._auto_cache
    factory._auto_cache = (stamp - factory._AUTO_CACHE_SECONDS - 1, provider)

    # The expired lookup returns the cached provider immediately and refreshes in the background.
    assert factory.get_llm().name == "extractive"
    assert factory._refresh_thread is not None
    factory._refresh_thread.join(timeout=5)
    assert factory.get_llm().name == "ollama"


def test_slow_probe_never_blocks_a_cached_lookup(auto_mode, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(OllamaProvider, "is_available", lambda self: False)
    factory.get_llm()
    stamp, provider = factory._auto_cache
    factory._auto_cache = (stamp - factory._AUTO_CACHE_SECONDS - 1, provider)

    def slow_probe(self: OllamaProvider) -> bool:
        time.sleep(1.0)
        return False

    monkeypatch.setattr(OllamaProvider, "is_available", slow_probe)
    started = time.perf_counter()
    factory.get_llm()
    assert time.perf_counter() - started < 0.2
    assert factory._refresh_thread is not None
    factory._refresh_thread.join(timeout=5)


def test_anthropic_key_takes_precedence(auto_mode, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    get_settings.cache_clear()
    assert factory.get_llm().name == "anthropic"

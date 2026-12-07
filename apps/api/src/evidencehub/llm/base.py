"""LLM provider interface. Providers only stream text; grounding logic lives in `rag/`."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Protocol


class LLMError(RuntimeError):
    """A provider failed (unreachable, bad credentials, model missing...)."""


@dataclass(frozen=True)
class PromptSource:
    index: int  # 1-based citation number, e.g. [1]
    title: str
    page_number: int | None
    section: str | None
    text: str


@dataclass(frozen=True)
class LLMRequest:
    system: str
    messages: list[dict[str, str]]  # chat history + final user turn (contains sources)
    question: str
    sources: list[PromptSource] = field(default_factory=list)
    max_tokens: int = 1024
    temperature: float = 0.1


class LLMProvider(Protocol):
    name: str
    model: str

    def stream(self, request: LLMRequest) -> Iterator[str]:
        """Yield text deltas. Raise LLMError on provider failures."""
        ...

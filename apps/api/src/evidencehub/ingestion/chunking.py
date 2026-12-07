"""Structure-aware chunking.

Rules (easy to explain, easy to test):
1. A chunk never crosses a section heading or a PDF page boundary, so every chunk has
   exactly one citation location (page + section).
2. Inside a section, whole paragraphs are packed into a window until it reaches
   ~`target_tokens`; a window never exceeds `max_tokens`.
3. Paragraphs longer than `max_tokens` are split on sentence boundaries (and, as a last
   resort, on words).
4. Consecutive windows of the same section overlap by ~`overlap_tokens` of trailing
   sentences, so facts that straddle a boundary are still retrievable.

Token counts use a fast regex approximation (words + punctuation), which tracks BPE token
counts for English prose closely enough for budgeting.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from itertools import groupby

from evidencehub.ingestion.parsers import Block

_TOKEN_RE = re.compile(r"\w+|[^\w\s]")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")


def count_tokens(text: str) -> int:
    return len(_TOKEN_RE.findall(text))


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_RE.split(text) if s.strip()]


@dataclass(frozen=True)
class ChunkDraft:
    chunk_index: int
    text: str
    page_number: int | None
    section: str | None
    token_count: int

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()

    def embedding_text(self, document_title: str) -> str:
        """Text sent to the embedding model: a contextual header + the chunk body."""
        header = document_title if not self.section else f"{document_title} — {self.section}"
        return f"{header}\n\n{self.text}"


def _split_long(text: str, max_tokens: int) -> list[str]:
    """Split an oversized paragraph into sentence groups (words as a last resort)."""
    pieces: list[str] = []
    current: list[str] = []
    current_tokens = 0
    for sentence in split_sentences(text) or [text]:
        sentence_tokens = count_tokens(sentence)
        if sentence_tokens > max_tokens:
            words = sentence.split()
            step = max(1, int(len(words) * max_tokens / sentence_tokens * 0.9))
            sub = [" ".join(words[i : i + step]) for i in range(0, len(words), step)]
        else:
            sub = [sentence]
        for s in sub:
            t = count_tokens(s)
            if current and current_tokens + t > max_tokens:
                pieces.append(" ".join(current))
                current, current_tokens = [], 0
            current.append(s)
            current_tokens += t
    if current:
        pieces.append(" ".join(current))
    return pieces


def _overlap_tail(text: str, overlap_tokens: int) -> str:
    if overlap_tokens <= 0:
        return ""
    tail: list[str] = []
    total = 0
    for sentence in reversed(split_sentences(text)):
        t = count_tokens(sentence)
        if total + t > overlap_tokens:
            break
        tail.insert(0, sentence)
        total += t
    return " ".join(tail)


def chunk_blocks(
    blocks: list[Block],
    *,
    target_tokens: int = 650,
    max_tokens: int = 800,
    overlap_tokens: int = 80,
) -> list[ChunkDraft]:
    if not 0 < target_tokens <= max_tokens:
        raise ValueError("Require 0 < target_tokens <= max_tokens")
    if overlap_tokens >= target_tokens:
        raise ValueError("overlap_tokens must be smaller than target_tokens")

    drafts: list[ChunkDraft] = []

    def emit(text: str, page: int | None, section: str | None) -> None:
        text = text.strip()
        if text:
            drafts.append(ChunkDraft(len(drafts), text, page, section, count_tokens(text)))

    for (page, section), group in groupby(blocks, key=lambda b: (b.page_number, b.section)):
        paragraphs: list[str] = []
        for block in group:
            if count_tokens(block.text) > max_tokens:
                paragraphs.extend(_split_long(block.text, max_tokens - overlap_tokens))
            elif block.text.strip():
                paragraphs.append(block.text.strip())

        window: list[str] = []
        window_tokens = 0
        for para in paragraphs:
            para_tokens = count_tokens(para)
            if window and window_tokens + para_tokens > target_tokens:
                body = "\n\n".join(window)
                emit(body, page, section)
                tail = _overlap_tail(body, overlap_tokens)
                window = [tail] if tail and count_tokens(tail) + para_tokens <= max_tokens else []
                window_tokens = count_tokens(window[0]) if window else 0
            window.append(para)
            window_tokens += para_tokens
        if window:
            emit("\n\n".join(window), page, section)

    return drafts

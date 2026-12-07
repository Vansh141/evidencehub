from __future__ import annotations

from itertools import pairwise

import pytest

from evidencehub.ingestion.chunking import (
    chunk_blocks,
    count_tokens,
    split_sentences,
)
from evidencehub.ingestion.parsers import Block


def sentence(i: int) -> str:
    return f"Sentence number {i} explains an important policy detail about topic {i}."


def test_chunks_never_cross_section_or_page_boundaries() -> None:
    blocks = [
        Block("Intro paragraph about the company.", 1, "Welcome"),
        Block("Paid time off is 25 days.", 2, "PTO"),
        Block("Carry over up to 5 days.", 2, "PTO"),
        Block("Sick leave is 10 days.", 3, "PTO"),  # same heading, new page -> new chunk
        Block("Parental leave is 16 weeks.", 3, "Parental Leave"),
    ]
    chunks = chunk_blocks(blocks)
    assert [(c.page_number, c.section) for c in chunks] == [
        (1, "Welcome"),
        (2, "PTO"),
        (3, "PTO"),
        (3, "Parental Leave"),
    ]
    assert "25 days" in chunks[1].text and "5 days" in chunks[1].text
    assert [c.chunk_index for c in chunks] == [0, 1, 2, 3]


def test_long_sections_are_windowed_within_limits_with_overlap() -> None:
    paragraphs = [" ".join(sentence(p * 10 + i) for i in range(10)) for p in range(12)]
    blocks = [Block(p, None, "Long Section") for p in paragraphs]
    chunks = chunk_blocks(blocks, target_tokens=300, max_tokens=400, overlap_tokens=40)

    assert len(chunks) > 3
    assert all(c.token_count <= 400 for c in chunks)
    assert all(c.section == "Long Section" for c in chunks)
    # Consecutive chunks share trailing/leading sentences (overlap).
    for prev, nxt in pairwise(chunks):
        last_sentence = split_sentences(prev.text)[-1]
        assert last_sentence in nxt.text


def test_oversized_paragraph_is_split_on_sentences() -> None:
    giant = " ".join(sentence(i) for i in range(200))
    chunks = chunk_blocks(
        [Block(giant, 4, "Giant")], target_tokens=200, max_tokens=250, overlap_tokens=20
    )
    assert len(chunks) > 5
    assert all(c.token_count <= 250 for c in chunks)
    assert all(c.page_number == 4 for c in chunks)
    # Splits land on sentence boundaries.
    assert all(c.text.rstrip().endswith(".") for c in chunks)


def test_embedding_text_has_contextual_header() -> None:
    [chunk] = chunk_blocks([Block("Meals are $75 per day.", None, "Travel > Meals")])
    assert chunk.embedding_text("Expense Policy").startswith("Expense Policy — Travel > Meals")
    assert len(chunk.content_hash) == 64


def test_invalid_configuration_is_rejected() -> None:
    with pytest.raises(ValueError):
        chunk_blocks([], target_tokens=500, max_tokens=400)
    with pytest.raises(ValueError):
        chunk_blocks([], target_tokens=100, max_tokens=200, overlap_tokens=100)


def test_token_count_approximation() -> None:
    assert count_tokens("Hello, world!") == 4
    assert count_tokens("") == 0

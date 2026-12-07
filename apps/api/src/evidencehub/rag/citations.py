"""Citation validation: the model may only cite sources it was actually given.

After generation we:
1. parse [n] markers,
2. drop markers that don't map to a provided source (never show an invented citation),
3. attach the exact supporting snippet from the cited chunk,
4. classify the answer as grounded / refused / unverified.
"""

from __future__ import annotations

import re
from typing import Any

from evidencehub.ingestion.chunking import split_sentences
from evidencehub.rag.prompt import REFUSAL
from evidencehub.retrieval.lexical import stemmed_terms
from evidencehub.retrieval.types import Candidate

CITATION_RE = re.compile(r"\[(\d{1,2})\]")
_REFUSAL_KEY = "could not find this in the available documents"


def cited_indices(text: str) -> list[int]:
    seen: list[int] = []
    for m in CITATION_RE.finditer(text):
        n = int(m.group(1))
        if n not in seen:
            seen.append(n)
    return seen


def is_refusal(text: str) -> bool:
    return _REFUSAL_KEY in text.lower()


def remove_invalid_markers(text: str, valid: set[int]) -> str:
    cleaned = CITATION_RE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", text)
    return re.sub(r"[ \t]+([.,;:])", r"\1", cleaned)


def claims_citing(answer: str, index: int) -> str:
    """Sentences/lines of the answer that cite source `index`."""
    marker = f"[{index}]"
    # Don't split before a marker: "...equipment. [2]" belongs to the preceding sentence.
    parts = [p for p in re.split(r"(?<=[.!?])\s+(?!\[\d)|\n+", answer) if p.strip()]
    return " ".join(p for p in parts if marker in p)


def best_snippet(chunk_text: str, claim: str, max_chars: int = 360) -> str:
    """Pick the chunk sentence(s) with the most word overlap with the citing claim."""
    sentences = split_sentences(chunk_text.replace("\n", " ")) or [chunk_text]
    claim_terms = stemmed_terms(claim)
    if not claim_terms:
        best_i = 0
    else:
        scores = [len(stemmed_terms(s) & claim_terms) for s in sentences]
        best_i = max(range(len(sentences)), key=lambda i: (scores[i], -i))
    snippet = sentences[best_i]
    # Add the following sentence when it fits: it often carries the qualifying detail.
    if best_i + 1 < len(sentences) and len(snippet) + len(sentences[best_i + 1]) < max_chars:
        snippet = f"{snippet} {sentences[best_i + 1]}"
    if len(snippet) > max_chars:
        snippet = snippet[: max_chars - 1].rsplit(" ", 1)[0] + "…"
    return snippet.strip()


def build_citations(
    answer: str, context: list[Candidate]
) -> tuple[list[dict[str, Any]], list[int], str]:
    """Returns (citations, invalid_indices, cleaned_answer)."""
    indices = cited_indices(answer)
    valid = {i for i in indices if 1 <= i <= len(context)}
    invalid = [i for i in indices if i not in valid]
    cleaned = remove_invalid_markers(answer, valid) if invalid else answer

    citations: list[dict[str, Any]] = []
    for i in indices:
        if i not in valid:
            continue
        cand = context[i - 1]
        chunk = cand.chunk
        citations.append(
            {
                "index": i,
                "chunk_id": str(chunk.chunk_id),
                "document_id": str(chunk.document_id),
                "document_title": chunk.document_title,
                "page_number": chunk.page_number,
                "section_heading": chunk.section_heading,
                "snippet": best_snippet(chunk.content, claims_citing(answer, i)),
                "relevance": None if cand.relevance is None else round(cand.relevance, 4),
                "source_uri": chunk.source_uri,
            }
        )
    return citations, invalid, cleaned


def grounding_status(answer: str, citations: list[dict[str, Any]], invalid: list[int]) -> str:
    if is_refusal(answer):
        return "refused"
    if citations and not invalid:
        return "grounded"
    return "unverified"


__all__ = [
    "REFUSAL",
    "best_snippet",
    "build_citations",
    "cited_indices",
    "grounding_status",
    "is_refusal",
]

"""Extractive demo provider: no model at all.

Used when neither Anthropic nor Ollama is configured, so the full product (upload,
retrieval, citations, debugger) still works out of the box. It quotes the most relevant
sentence from each of the top sources verbatim and cites it. It cannot synthesize,
compare, or explain conflicts; configure Ollama or Anthropic for real answers.
"""

from __future__ import annotations

from collections.abc import Iterator

from evidencehub.ingestion.chunking import split_sentences
from evidencehub.llm.base import LLMRequest
from evidencehub.retrieval.lexical import stemmed_terms

MAX_POINTS = 4
DEMO_NOTE = "Demo mode (no LLM configured): the most relevant passages, quoted verbatim.\n\n"


def _score(sentence: str, terms: set[str]) -> float:
    words = stemmed_terms(sentence)
    if not words:
        return 0.0
    hits = len(words & terms)
    # Prefer sentences that state a concrete fact (numbers, amounts, durations).
    has_fact = any(ch.isdigit() for ch in sentence)
    return hits + (0.5 if has_fact and hits else 0.0) + hits / len(words)


class ExtractiveProvider:
    name = "extractive"
    model = "extractive-demo"

    def stream(self, request: LLMRequest) -> Iterator[str]:
        terms = stemmed_terms(request.question)
        points: list[tuple[str, int, float]] = []
        for source in request.sources:
            sentences = [
                s.replace("\n", " ").strip().lstrip("- ")
                for s in split_sentences(source.text.replace("\n\n", ". "))
                if 20 <= len(s) <= 500
            ]
            scored = sorted(((s, _score(s, terms)) for s in sentences), key=lambda x: -x[1])
            if not scored or scored[0][1] < 1.0:
                continue
            # The top source's opening sentence usually states its main rule; quote it too.
            if source.index == 1 and sentences and sentences[0] != scored[0][0]:
                lead_score = _score(sentences[0], terms)
                if lead_score >= 1.0:
                    points.append((sentences[0], source.index, max(lead_score, scored[0][1])))
            points.append((scored[0][0], source.index, scored[0][1]))

        if not points:
            yield "I could not find this in the available documents."
            return

        # Keep the strongest sentences; sources are already ordered by relevance.
        best = points[0][2]
        kept = [p for p in points if p[2] >= best * 0.5][:MAX_POINTS]
        yield DEMO_NOTE
        for sentence, index, _ in kept:
            end = "" if sentence.endswith((".", "!", "?")) else "."
            yield f"- {sentence}{end} [{index}]\n"

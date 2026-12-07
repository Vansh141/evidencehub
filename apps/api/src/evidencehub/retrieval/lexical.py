"""Query term extraction shared by the Postgres and in-memory lexical search."""

from __future__ import annotations

import re

STOPWORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
        "get",
        "got",
        "need",
        "may",
        "might",
        "must",
        "shall",
        "please",
        "tell",
        "know",
    ]
)
_TERM_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")


def query_terms(query: str, max_terms: int = 32) -> list[str]:
    """Lowercased content words, de-duplicated, in order of appearance."""
    seen: set[str] = set()
    terms: list[str] = []
    for raw in _TERM_RE.findall(query.lower()):
        for term in raw.replace("'", "").split("-"):
            if len(term) < 2 or term in STOPWORDS or term in seen:
                continue
            seen.add(term)
            terms.append(term)
    return terms[:max_terms]


def stem(term: str) -> str:
    """Tiny suffix stripper so "passwords" matches "password" in Python-side scoring."""
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if term.endswith(suffix) and len(term) - len(suffix) >= 3:
            return term[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return term


def stemmed_terms(text: str) -> set[str]:
    return {stem(t) for t in query_terms(text, max_terms=10_000)}


def to_or_tsquery(terms: list[str]) -> str:
    """Build a safe OR tsquery string. Terms are already [a-z0-9]+ so no escaping is needed.

    OR semantics (rather than websearch_to_tsquery's AND) suit natural-language questions,
    where many words won't appear verbatim; ts_rank_cd still rewards chunks matching more terms.
    """
    return " | ".join(terms)

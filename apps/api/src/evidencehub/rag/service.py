"""Grounded answering: retrieve -> evidence gate -> prompt -> stream -> validate citations.

`stream_answer` yields plain dict events; the chat router serializes them as SSE.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from evidencehub.config import get_settings
from evidencehub.embeddings import get_embedder
from evidencehub.ingestion.chunking import count_tokens
from evidencehub.llm.base import LLMError, LLMProvider, LLMRequest
from evidencehub.llm.factory import get_llm
from evidencehub.metrics import CHAT_ANSWERS, RETRIEVAL_LATENCY
from evidencehub.models import Conversation, Message, Role, utcnow
from evidencehub.rag.citations import build_citations, grounding_status
from evidencehub.rag.prompt import (
    REFUSAL,
    SYSTEM_PROMPT,
    build_context,
    build_user_message,
    estimate_prompt_tokens,
    history_messages,
)
from evidencehub.retrieval.lexical import query_terms
from evidencehub.retrieval.rerank import get_reranker
from evidencehub.retrieval.retriever import HybridRetriever, RetrievalConfig
from evidencehub.retrieval.store import PgChunkStore
from evidencehub.retrieval.types import AccessScope, RetrievalResult

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatActor:
    """Plain identifiers (no ORM objects) so the stream can use its own DB session."""

    user_id: uuid.UUID
    org_id: uuid.UUID
    role: Role


def build_retriever(db: Session) -> HybridRetriever:
    return HybridRetriever(
        PgChunkStore(db),
        get_embedder(),
        get_reranker(),
        RetrievalConfig.from_settings(get_settings()),
    )


def retrieval_query(question: str, history: list[tuple[str, str]]) -> str:
    """Short follow-ups ("what about contractors?") borrow the previous question's terms."""
    if len(query_terms(question)) >= 4:
        return question
    previous = next((c for r, c in reversed(history) if r == "user"), None)
    return f"{previous} {question}" if previous else question


@dataclass
class AnswerResult:
    text: str
    citations: list[dict[str, Any]]
    grounding: str
    context_chunk_ids: list[str]


def answer_once(
    question: str, result: RetrievalResult, llm: LLMProvider, token_budget: int
) -> AnswerResult:
    """Non-streaming answer from an existing retrieval result (used by evaluation)."""
    context = build_context(result.selected, token_budget)
    if not result.evidence_sufficient or not context.sources:
        return AnswerResult(REFUSAL, [], "refused", [])
    messages = [{"role": "user", "content": build_user_message(question, context.sources)}]
    text = "".join(
        llm.stream(
            LLMRequest(
                system=SYSTEM_PROMPT, messages=messages, question=question, sources=context.sources
            )
        )
    ).strip()
    citations, invalid, cleaned = build_citations(text, context.candidates)
    return AnswerResult(
        cleaned,
        citations,
        grounding_status(cleaned, citations, invalid),
        [str(c.chunk.chunk_id) for c in context.candidates],
    )


def message_dict(msg: Message, include_debug: bool) -> dict[str, Any]:
    return {
        "id": str(msg.id),
        "role": msg.role,
        "content": msg.content,
        "citations": msg.citations or [],
        "grounding": msg.grounding,
        "provider": msg.provider,
        "model": msg.model,
        "latency_ms": msg.latency_ms,
        "created_at": msg.created_at.isoformat(),
        "debug": msg.debug if include_debug else None,
    }


def stream_answer(
    db: Session,
    actor: ChatActor,
    conversation_id: uuid.UUID,
    question: str,
    llm: LLMProvider | None = None,
    retriever: HybridRetriever | None = None,
) -> Iterator[dict[str, Any]]:
    settings = get_settings()
    started = time.perf_counter()
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == actor.org_id,
            Conversation.user_id == actor.user_id,
        )
    )
    if conversation is None:  # pragma: no cover - router validates first
        yield {"type": "error", "code": "not_found", "message": "Conversation not found."}
        return

    history = [(m.role, m.content) for m in conversation.messages if m.content]
    user_msg = Message(
        conversation_id=conversation.id,
        organization_id=actor.org_id,
        role="user",
        content=question,
        citations=[],
    )
    db.add(user_msg)
    if conversation.title == "New conversation":
        conversation.title = question[:80] + ("…" if len(question) > 80 else "")
    db.commit()

    assistant_id = uuid.uuid4()
    yield {
        "type": "meta",
        "conversation_id": str(conversation.id),
        "conversation_title": conversation.title,
        "user_message_id": str(user_msg.id),
        "assistant_message_id": str(assistant_id),
    }

    # 1. Retrieve (scoped to org + document access role).
    retriever = retriever or build_retriever(db)
    scope = AccessScope.for_role(actor.org_id, actor.role)
    query = retrieval_query(question, history)
    result: RetrievalResult = retriever.retrieve(query, scope)
    RETRIEVAL_LATENCY.observe(result.timings_ms.get("total", 0) / 1000)
    yield {
        "type": "status",
        "stage": "retrieved",
        "candidates": len(result.candidates),
        "selected": len(result.selected),
        "evidence_sufficient": result.evidence_sufficient,
    }

    # 2. Evidence gate: no adequate evidence -> refuse without calling the model.
    context = build_context(result.selected, settings.context_token_budget)
    llm_info: dict[str, Any] = {}
    answer_parts: list[str] = []
    error: str | None = None
    provider_name = model_name = None

    if not result.evidence_sufficient or not context.sources:
        answer_parts.append(REFUSAL)
        yield {"type": "token", "delta": REFUSAL}
        llm_info = {"provider": None, "model": None, "skipped": "evidence_gate"}
    else:
        llm = llm or get_llm()
        provider_name, model_name = llm.name, llm.model
        messages = [
            *history_messages(history),
            {"role": "user", "content": build_user_message(question, context.sources)},
        ]
        request = LLMRequest(
            system=SYSTEM_PROMPT,
            messages=messages,
            question=question,
            sources=context.sources,
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
        )
        t_llm = time.perf_counter()
        first_token_ms: float | None = None
        try:
            for delta in llm.stream(request):
                if first_token_ms is None:
                    first_token_ms = (time.perf_counter() - t_llm) * 1000
                answer_parts.append(delta)
                yield {"type": "token", "delta": delta}
        except LLMError as exc:
            log.warning("llm_failed", extra={"provider": llm.name, "error": str(exc)})
            error = str(exc)
        llm_info = {
            "provider": llm.name,
            "model": llm.model,
            "prompt_tokens_est": estimate_prompt_tokens(SYSTEM_PROMPT, messages),
            "completion_tokens_est": count_tokens("".join(answer_parts)),
            "first_token_ms": None if first_token_ms is None else round(first_token_ms, 1),
            "generation_ms": round((time.perf_counter() - t_llm) * 1000, 1),
        }

    answer = "".join(answer_parts).strip()
    if error and not answer:
        answer = (
            "The language model is currently unavailable, so I couldn't generate an answer. "
            "The retrieved sources are listed in the debugger. Please try again shortly."
        )
    citations, invalid, cleaned = build_citations(answer, context.candidates)
    grounding = grounding_status(cleaned, citations, invalid) if not error else "unverified"
    latency_ms = int((time.perf_counter() - started) * 1000)

    debug = {
        "retrieval": result.to_debug(),
        "retrieval_query": query,
        "context": {
            "chunk_ids": [str(c.chunk.chunk_id) for c in context.candidates],
            "dropped_for_budget": [str(c.chunk.chunk_id) for c in context.dropped_for_budget],
            "context_tokens_est": context.context_tokens,
            "token_budget": settings.context_token_budget,
        },
        "llm": llm_info,
        "invalid_citations_removed": invalid,
        "error": error,
        "latency_ms": latency_ms,
    }
    assistant = Message(
        id=assistant_id,
        conversation_id=conversation.id,
        organization_id=actor.org_id,
        role="assistant",
        content=cleaned,
        citations=citations,
        grounding=grounding,
        debug=debug,
        provider=provider_name,
        model=model_name,
        latency_ms=latency_ms,
    )
    db.add(assistant)
    conversation.updated_at = assistant.created_at = utcnow()
    db.commit()
    CHAT_ANSWERS.labels(grounding, provider_name or "none").inc()
    log.info(
        "chat_answered",
        extra={
            "grounding": grounding,
            "provider": provider_name,
            "latency_ms": latency_ms,
            "citations": len(citations),
            "evidence_reason": result.evidence_reason,
        },
    )

    if error:
        yield {"type": "error", "code": "llm_unavailable", "message": error}
    yield {"type": "done", "message": message_dict(assistant, actor.role == Role.admin)}

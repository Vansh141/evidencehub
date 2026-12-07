"""Streaming chat endpoint (Server-Sent Events over a POST response).

Event stream (each line `data: {json}`):
    meta    -> conversation + message ids
    status  -> retrieval finished (candidate counts, evidence gate)
    token   -> answer text delta
    error   -> provider failure (answer may be partial)
    done    -> final message: cleaned content, validated citations, grounding, debug (admins)
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from evidencehub.config import get_settings
from evidencehub.db import get_db, get_sessionmaker
from evidencehub.deps import AuthContext, get_auth
from evidencehub.logging_config import org_id_var, request_id_var, user_id_var
from evidencehub.models import Conversation
from evidencehub.rag.service import ChatActor, stream_answer
from evidencehub.ratelimit import enforce
from evidencehub.routers.conversations import get_conversation_or_404
from evidencehub.schemas import ChatIn

router = APIRouter(tags=["chat"])
log = logging.getLogger(__name__)


def sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


@router.post("/chat")
def chat(
    payload: ChatIn, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> StreamingResponse:
    settings = get_settings()
    enforce("chat", str(auth.user_id), settings.rate_limit_chat_per_minute)

    if payload.conversation_id:
        conversation_id = get_conversation_or_404(db, auth, payload.conversation_id).id
    else:
        conv = Conversation(organization_id=auth.org_id, user_id=auth.user_id)
        db.add(conv)
        db.commit()
        conversation_id = conv.id

    actor = ChatActor(user_id=auth.user_id, org_id=auth.org_id, role=auth.role)
    # Context vars don't follow the generator into the threadpool; capture and re-set them.
    ctx = (request_id_var.get(), org_id_var.get(), user_id_var.get())

    def events() -> Iterator[str]:
        request_id_var.set(ctx[0])
        org_id_var.set(ctx[1])
        user_id_var.set(ctx[2])
        session = get_sessionmaker()()
        try:
            for event in stream_answer(session, actor, conversation_id, payload.question):
                yield sse(event)
        except Exception:
            log.exception("chat_stream_failed")
            yield sse(
                {
                    "type": "error",
                    "code": "internal_error",
                    "message": "Something went wrong while answering. Please try again.",
                }
            )
        finally:
            session.close()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

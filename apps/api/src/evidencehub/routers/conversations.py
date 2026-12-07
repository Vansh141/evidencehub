"""Conversation history (per user, per organization)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from evidencehub.db import get_db
from evidencehub.deps import AuthContext, get_auth
from evidencehub.errors import NotFound
from evidencehub.models import Conversation, Role
from evidencehub.schemas import (
    ConversationDetailOut,
    ConversationOut,
    ConversationUpdateIn,
    MessageOut,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


def get_conversation_or_404(
    db: Session, auth: AuthContext, conversation_id: uuid.UUID, with_messages: bool = False
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == auth.org_id,
        Conversation.user_id == auth.user_id,
    )
    if with_messages:
        stmt = stmt.options(selectinload(Conversation.messages))
    conv = db.scalar(stmt)
    if conv is None:
        raise NotFound("Conversation not found.")
    return conv


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[ConversationOut]:
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.organization_id == auth.org_id, Conversation.user_id == auth.user_id)
        .order_by(Conversation.updated_at.desc())
        .limit(100)
    ).all()
    return [ConversationOut.model_validate(c) for c in rows]


@router.post("", response_model=ConversationOut, status_code=201)
def create_conversation(
    auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> ConversationOut:
    conv = Conversation(organization_id=auth.org_id, user_id=auth.user_id)
    db.add(conv)
    db.commit()
    return ConversationOut.model_validate(conv)


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> ConversationDetailOut:
    conv = get_conversation_or_404(db, auth, conversation_id, with_messages=True)
    is_admin = auth.role == Role.admin
    return ConversationDetailOut(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[
            MessageOut.model_validate(m).model_copy(update={"debug": m.debug if is_admin else None})
            for m in conv.messages
        ],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdateIn,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> ConversationOut:
    conv = get_conversation_or_404(db, auth, conversation_id)
    conv.title = payload.title.strip()
    db.commit()
    return ConversationOut.model_validate(conv)


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    conv = get_conversation_or_404(db, auth, conversation_id)
    db.delete(conv)
    db.commit()
    return Response(status_code=204)

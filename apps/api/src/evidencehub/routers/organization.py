"""Organization members (admin) and workspace overview."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from evidencehub.db import get_db
from evidencehub.deps import AuthContext, get_auth, require_role
from evidencehub.errors import AppError, Conflict, NotFound
from evidencehub.models import (
    Chunk,
    Conversation,
    Document,
    DocumentStatus,
    Membership,
    Role,
    User,
)
from evidencehub.schemas import (
    DocumentOut,
    MemberCreateIn,
    MemberOut,
    MemberUpdateIn,
    WorkspaceStatsOut,
)
from evidencehub.security import hash_password

router = APIRouter(tags=["organization"])


def _member_out(m: Membership, u: User) -> MemberOut:
    return MemberOut(
        user_id=u.id, email=u.email, full_name=u.full_name, role=m.role, joined_at=m.created_at
    )


@router.get("/organization/members", response_model=list[MemberOut])
def list_members(
    auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[MemberOut]:
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == auth.org_id)
        .order_by(User.full_name)
    ).all()
    return [_member_out(m, u) for m, u in rows]


@router.post("/organization/members", response_model=MemberOut, status_code=201)
def add_member(
    payload: MemberCreateIn,
    auth: AuthContext = Depends(require_role(Role.admin)),
    db: Session = Depends(get_db),
) -> MemberOut:
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None:
        if not payload.password:
            raise AppError(
                "A password is required to create a new account.", code="password_required"
            )
        user = User(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
        )
        db.add(user)
        db.flush()
    existing = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id, Membership.organization_id == auth.org_id
        )
    )
    if existing:
        raise Conflict("That user is already a member of this workspace.")
    membership = Membership(user_id=user.id, organization_id=auth.org_id, role=payload.role)
    db.add(membership)
    db.commit()
    return _member_out(membership, user)


def _get_membership(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    membership = db.scalar(
        select(Membership).where(
            Membership.organization_id == org_id, Membership.user_id == user_id
        )
    )
    if membership is None:
        raise NotFound("Member not found.")
    return membership


def _ensure_not_last_admin(db: Session, org_id: uuid.UUID, membership: Membership) -> None:
    if membership.role != Role.admin:
        return
    admins = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.organization_id == org_id, Membership.role == Role.admin)
    )
    if (admins or 0) <= 1:
        raise AppError("A workspace must keep at least one admin.", code="last_admin")


@router.patch("/organization/members/{user_id}", response_model=MemberOut)
def update_member(
    user_id: uuid.UUID,
    payload: MemberUpdateIn,
    auth: AuthContext = Depends(require_role(Role.admin)),
    db: Session = Depends(get_db),
) -> MemberOut:
    membership = _get_membership(db, auth.org_id, user_id)
    if payload.role != Role.admin:
        _ensure_not_last_admin(db, auth.org_id, membership)
    membership.role = payload.role
    db.commit()
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("Member not found.")
    return _member_out(membership, user)


@router.delete("/organization/members/{user_id}", status_code=204)
def remove_member(
    user_id: uuid.UUID,
    auth: AuthContext = Depends(require_role(Role.admin)),
    db: Session = Depends(get_db),
) -> Response:
    membership = _get_membership(db, auth.org_id, user_id)
    _ensure_not_last_admin(db, auth.org_id, membership)
    db.delete(membership)
    db.commit()
    return Response(status_code=204)


@router.get("/workspace/stats", response_model=WorkspaceStatsOut)
def workspace_stats(
    auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> WorkspaceStatsOut:
    org = auth.org_id
    # Counts and titles respect document access levels: a viewer must not learn about
    # admin-only documents from the overview.
    visible = (
        Document.organization_id == org,
        Document.access_role.in_(auth.role.roles_at_or_below()),
    )
    by_status = dict(
        db.execute(
            select(Document.status, func.count()).where(*visible).group_by(Document.status)
        ).all()
    )
    recent = db.scalars(
        select(Document)
        .options(selectinload(Document.uploaded_by))
        .where(*visible)
        .order_by(Document.created_at.desc())
        .limit(5)
    ).all()
    visible_chunks = int(
        db.scalar(select(func.count()).select_from(Chunk).join(Document).where(*visible)) or 0
    )

    def count(model: type, *where: object) -> int:
        return int(
            db.scalar(select(func.count()).select_from(model).where(*where)) or 0  # type: ignore[arg-type]
        )

    return WorkspaceStatsOut(
        documents_total=sum(by_status.values()),
        documents_ready=by_status.get(DocumentStatus.ready, 0),
        documents_processing=by_status.get(DocumentStatus.processing, 0)
        + by_status.get(DocumentStatus.queued, 0),
        documents_failed=by_status.get(DocumentStatus.failed, 0),
        chunks_total=visible_chunks,
        conversations_total=count(
            Conversation,
            Conversation.organization_id == org,
            Conversation.user_id == auth.user_id,
        ),
        members_total=count(Membership, Membership.organization_id == org),
        recent_documents=[DocumentOut.model_validate(d) for d in recent],
    )

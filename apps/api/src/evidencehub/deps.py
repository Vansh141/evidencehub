"""FastAPI dependencies: authentication, active organization and role checks."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from evidencehub.config import get_settings
from evidencehub.db import get_db
from evidencehub.errors import Forbidden, Unauthorized
from evidencehub.logging_config import org_id_var, user_id_var
from evidencehub.models import AuthSession, Membership, Organization, Role, User
from evidencehub.security import hash_token


@dataclass(frozen=True)
class AuthContext:
    """Who is calling, and in which organization. Passed to every scoped query."""

    user: User
    organization: Organization
    role: Role
    session_id: uuid.UUID

    @property
    def org_id(self) -> uuid.UUID:
        return self.organization.id

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id


def get_auth(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise Unauthorized("Please sign in.")

    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    now = datetime.now(UTC)
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise Unauthorized("Your session has expired. Please sign in again.")

    row = db.execute(
        select(User, Membership, Organization)
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(
            User.id == session.user_id,
            Membership.organization_id == session.organization_id,
        )
    ).first()
    if row is None:
        raise Unauthorized("You no longer have access to this workspace.")
    user, membership, org = row
    if not user.is_active:
        raise Unauthorized("This account is disabled.")

    user_id_var.set(str(user.id))
    org_id_var.set(str(org.id))
    return AuthContext(user=user, organization=org, role=membership.role, session_id=session.id)


def require_role(minimum: Role) -> Callable[..., AuthContext]:
    def checker(auth: AuthContext = Depends(get_auth)) -> AuthContext:
        if not auth.role.at_least(minimum):
            raise Forbidden(f"This action requires the {minimum.value} role.")
        return auth

    return checker


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"

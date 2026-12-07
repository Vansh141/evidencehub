"""Sign up, sign in, sign out, current user, and organization switching."""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from evidencehub.config import get_settings
from evidencehub.db import get_db
from evidencehub.deps import AuthContext, client_ip, get_auth
from evidencehub.errors import Conflict, Forbidden, Unauthorized
from evidencehub.models import AuthSession, Membership, Organization, Role, User
from evidencehub.ratelimit import enforce
from evidencehub.schemas import (
    MembershipOut,
    MeOut,
    OrganizationOut,
    SignInIn,
    SignUpIn,
    SwitchOrgIn,
    UserOut,
)
from evidencehub.security import (
    burn_verify_time,
    hash_password,
    hash_token,
    needs_rehash,
    new_session_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "workspace"
    return f"{slug}-{secrets.token_hex(3)}"


def _start_session(
    db: Session, response: Response, request: Request, user: User, org_id: object
) -> None:
    settings = get_settings()
    token = new_session_token()
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            organization_id=org_id,
            expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
            user_agent=(request.headers.get("user-agent") or "")[:400],
            ip_address=client_ip(request),
        )
    )
    db.commit()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def build_me(db: Session, auth: AuthContext) -> MeOut:
    rows = db.execute(
        select(Membership, Organization)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == auth.user_id)
        .order_by(Organization.name)
    ).all()
    return MeOut(
        user=UserOut.model_validate(auth.user),
        organization=OrganizationOut.model_validate(auth.organization),
        role=auth.role,
        memberships=[
            MembershipOut(organization=OrganizationOut.model_validate(org), role=m.role)
            for m, org in rows
        ],
    )


@router.post("/signup", response_model=MeOut, status_code=201)
def signup(
    payload: SignUpIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> MeOut:
    settings = get_settings()
    enforce("auth", client_ip(request), settings.rate_limit_auth_per_minute)
    if db.scalar(select(User).where(User.email == payload.email)):
        raise Conflict("An account with this email already exists.", code="email_taken")

    user = User(
        email=payload.email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    org = Organization(
        name=payload.organization_name.strip(), slug=slugify(payload.organization_name)
    )
    db.add_all([user, org])
    db.flush()
    db.add(Membership(user_id=user.id, organization_id=org.id, role=Role.admin))
    db.commit()

    _start_session(db, response, request, user, org.id)
    auth = AuthContext(user=user, organization=org, role=Role.admin, session_id=user.id)
    return build_me(db, auth)


@router.post("/signin", response_model=MeOut)
def signin(
    payload: SignInIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> MeOut:
    settings = get_settings()
    enforce("auth", client_ip(request), settings.rate_limit_auth_per_minute)

    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None:
        burn_verify_time(payload.password)
        raise Unauthorized("Incorrect email or password.", code="invalid_credentials")
    if not verify_password(payload.password, user.password_hash) or not user.is_active:
        raise Unauthorized("Incorrect email or password.", code="invalid_credentials")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    row = db.execute(
        select(Membership, Organization)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at)
    ).first()
    if row is None:
        raise Forbidden("Your account is not a member of any workspace.", code="no_workspace")
    membership, org = row

    _start_session(db, response, request, user, org.id)
    auth = AuthContext(user=user, organization=org, role=membership.role, session_id=user.id)
    return build_me(db, auth)


@router.post("/signout", status_code=204)
def signout(request: Request, response: Response, db: Session = Depends(get_db)) -> Response:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        db.execute(
            update(AuthSession)
            .where(AuthSession.token_hash == hash_token(token))
            .values(revoked_at=datetime.now(UTC))
        )
        db.commit()
    response.status_code = 204
    response.delete_cookie(settings.session_cookie_name, path="/")
    return response


@router.get("/me", response_model=MeOut)
def me(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> MeOut:
    return build_me(db, auth)


@router.post("/switch-organization", response_model=MeOut)
def switch_organization(
    payload: SwitchOrgIn, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> MeOut:
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == auth.user_id,
            Membership.organization_id == payload.organization_id,
        )
    )
    if membership is None:
        raise Forbidden("You are not a member of that workspace.")
    session = db.get(AuthSession, auth.session_id)
    if session is None:
        raise Unauthorized("Your session has expired. Please sign in again.")
    session.organization_id = payload.organization_id
    db.commit()
    org = db.get(Organization, payload.organization_id)
    if org is None:
        raise Forbidden("That workspace no longer exists.")
    return build_me(
        db,
        AuthContext(user=auth.user, organization=org, role=membership.role, session_id=session.id),
    )

"""Seed demo organizations and users. Idempotent: safe to run repeatedly.

Demo credentials are for local development only. Never run this against production.
"""

from __future__ import annotations

import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from evidencehub.config import get_settings
from evidencehub.db import session_scope
from evidencehub.models import Membership, Organization, Role, User
from evidencehub.security import hash_password

DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "demo-password-123")
DEMO_ORG_SLUG = "brightpath-demo"
ISOLATION_ORG_SLUG = "globex-demo"

ORGS = [
    (DEMO_ORG_SLUG, "Brightpath Software (Demo)"),
    (ISOLATION_ORG_SLUG, "Globex Corp (Isolation Demo)"),
]
USERS = [
    ("admin@example.com", "Ada Admin"),
    ("editor@example.com", "Eddie Editor"),
    ("viewer@example.com", "Vera Viewer"),
    ("outsider@example.com", "Otto Outsider"),
]
MEMBERSHIPS = [
    ("admin@example.com", DEMO_ORG_SLUG, Role.admin),
    ("editor@example.com", DEMO_ORG_SLUG, Role.editor),
    ("viewer@example.com", DEMO_ORG_SLUG, Role.viewer),
    ("outsider@example.com", ISOLATION_ORG_SLUG, Role.admin),
    # The demo admin can switch into Globex to see isolation from the other side.
    ("admin@example.com", ISOLATION_ORG_SLUG, Role.viewer),
]


def _get_or_create_org(db: Session, slug: str, name: str) -> Organization:
    org = db.scalar(select(Organization).where(Organization.slug == slug))
    if org is None:
        org = Organization(slug=slug, name=name)
        db.add(org)
        db.flush()
    return org


def _get_or_create_user(db: Session, email: str, name: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, full_name=name, password_hash=hash_password(DEMO_PASSWORD))
        db.add(user)
        db.flush()
    return user


def seed() -> None:
    settings = get_settings()
    if settings.is_production and not settings.allow_demo_seed:
        raise SystemExit(
            "Refusing to seed demo users when ENVIRONMENT=production "
            "(set ALLOW_DEMO_SEED=true for a public demo)."
        )
    with session_scope() as db:
        orgs = {slug: _get_or_create_org(db, slug, name) for slug, name in ORGS}
        users = {email: _get_or_create_user(db, email, name) for email, name in USERS}
        for email, slug, role in MEMBERSHIPS:
            user, org = users[email], orgs[slug]
            exists = db.scalar(
                select(Membership).where(
                    Membership.user_id == user.id, Membership.organization_id == org.id
                )
            )
            if exists is None:
                db.add(Membership(user_id=user.id, organization_id=org.id, role=role))
    print("Seeded demo organizations and users:")
    for email, _ in USERS:
        print(f"  {email:<24} password: {DEMO_PASSWORD}")

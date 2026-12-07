"""Integration fixtures: a migrated PostgreSQL database (TEST_DATABASE_URL) and API clients."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

if not os.environ.get("TEST_DATABASE_URL"):
    pytest.skip("TEST_DATABASE_URL not set; skipping integration tests", allow_module_level=True)

from evidencehub.db import get_engine
from evidencehub.ingestion.pipeline import ingest_document
from evidencehub.main import app

CSRF = {"X-Requested-With": "evidencehub"}
PASSWORD = "integration-pass-123"


class SyncQueue:
    """Ingest immediately in the request thread so tests are deterministic."""

    def enqueue_ingestion(self, document_id: uuid.UUID) -> None:
        ingest_document(document_id)


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    from alembic.config import Config

    from alembic import command

    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.execute(text("DROP TYPE IF EXISTS role, document_status CASCADE"))
    command.upgrade(Config(str(Path(__file__).resolve().parents[2] / "alembic.ini")), "head")
    yield


@pytest.fixture(autouse=True)
def sync_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("evidencehub.routers.documents.get_job_queue", lambda: SyncQueue())


@pytest.fixture
def make_client() -> Callable[..., TestClient]:
    def factory(csrf: bool = True) -> TestClient:
        return TestClient(app, headers=CSRF if csrf else {})

    return factory


def _signup(client: TestClient, org: str, email: str | None = None) -> dict[str, object]:
    email = email or f"{uuid.uuid4().hex[:10]}@example.com"
    resp = client.post(
        "/auth/signup",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": "Test User",
            "organization_name": org,
        },
    )
    assert resp.status_code == 201, resp.text
    return dict(resp.json())


@pytest.fixture
def admin_client(make_client: Callable[..., TestClient]) -> tuple[TestClient, dict[str, object]]:
    client = make_client()
    return client, _signup(client, "Acme")


@pytest.fixture
def signup() -> Callable[..., dict[str, object]]:
    return _signup


HANDBOOK_MD = b"""# Acme Handbook

## Paid Time Off

Full-time employees receive 25 days of paid time off per year. Up to 5 days carry over.

## Passwords

Passwords must be at least 14 characters long and stored in the password manager.
"""


def upload(
    client: TestClient, name: str = "handbook.md", data: bytes = HANDBOOK_MD, **form: str
) -> dict[str, object]:
    resp = client.post("/documents", files={"file": (name, data, "text/markdown")}, data=form)
    assert resp.status_code == 201, resp.text
    return dict(resp.json())

"""API integration tests against PostgreSQL + pgvector."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from evidencehub.db import session_scope
from evidencehub.models import Chunk

from .conftest import HANDBOOK_MD, PASSWORD, upload

pytestmark = pytest.mark.integration


def chat(
    client: TestClient, question: str, conversation_id: str | None = None
) -> list[dict[str, Any]]:
    body: dict[str, Any] = {"question": question}
    if conversation_id:
        body["conversation_id"] = conversation_id
    with client.stream("POST", "/chat", json=body) as resp:
        assert resp.status_code == 200, resp.read()
        assert resp.headers["content-type"].startswith("text/event-stream")
        return [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]


# --- Auth ------------------------------------------------------------------------------


def test_signup_signin_me_signout(
    make_client: Callable[..., TestClient], signup: Callable[..., dict[str, Any]]
) -> None:
    client = make_client()
    me = signup(client, "Initech", "pat@example.com")
    assert me["role"] == "admin" and me["organization"]["name"] == "Initech"
    cookie = client.cookies.get("eh_session")
    assert cookie

    assert client.get("/auth/me").json()["user"]["email"] == "pat@example.com"
    assert client.post("/auth/signout").status_code == 204
    assert client.get("/auth/me").status_code == 401
    # The old cookie value is revoked server-side, not just deleted client-side.
    client.cookies.set("eh_session", cookie)
    assert client.get("/auth/me").status_code == 401

    fresh = make_client()
    bad = fresh.post("/auth/signin", json={"email": "pat@example.com", "password": "nope-nope"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    ok = fresh.post("/auth/signin", json={"email": "PAT@example.com", "password": PASSWORD})
    assert ok.status_code == 200


def test_duplicate_email_and_weak_password(
    make_client: Callable[..., TestClient], signup: Callable[..., dict[str, Any]]
) -> None:
    client = make_client()
    signup(client, "Org", "dup@example.com")
    again = make_client().post(
        "/auth/signup",
        json={
            "email": "dup@example.com",
            "password": PASSWORD,
            "full_name": "X",
            "organization_name": "Yoyodyne",
        },
    )
    assert again.status_code == 409
    weak = make_client().post(
        "/auth/signup",
        json={
            "email": "weak@example.com",
            "password": "short",
            "full_name": "X",
            "organization_name": "Yoyodyne",
        },
    )
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "validation_error"


def test_csrf_header_required_for_mutations(make_client: Callable[..., TestClient]) -> None:
    resp = make_client(csrf=False).post(
        "/auth/signin", json={"email": "a@example.com", "password": "x"}
    )
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "csrf_failed"


def test_unauthenticated_requests_are_rejected(make_client: Callable[..., TestClient]) -> None:
    client = make_client()
    for path in ("/documents", "/conversations", "/workspace/stats", "/auth/me"):
        assert client.get(path).status_code == 401


# --- Documents ---------------------------------------------------------------------------


def test_upload_ingest_list_search_and_delete(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    doc = upload(client)
    assert doc["status"] == "ready" and doc["chunk_count"] >= 2
    assert doc["uploaded_by"]["full_name"] == "Test User"

    listing = client.get("/documents", params={"q": "handbook"}).json()
    assert listing["total"] == 1
    assert client.get("/documents", params={"status": "failed"}).json()["total"] == 0

    chunks = client.get(f"/documents/{doc['id']}/chunks").json()
    assert {c["section_heading"] for c in chunks} == {
        "Acme Handbook > Paid Time Off",
        "Acme Handbook > Passwords",
    }

    dup = client.post("/documents", files={"file": ("copy.md", HANDBOOK_MD, "text/markdown")})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_document"

    assert client.delete(f"/documents/{doc['id']}").status_code == 204
    assert client.get(f"/documents/{doc['id']}").status_code == 404
    with session_scope() as db:
        remaining = db.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.document_id == doc["id"])
        )
    assert remaining == 0


def test_upload_validation_errors(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    bad_type = client.post("/documents", files={"file": ("x.exe", b"MZ", "application/x")})
    assert bad_type.status_code == 422 and bad_type.json()["error"]["code"] == "unsupported_type"
    fake_pdf = client.post("/documents", files={"file": ("x.pdf", b"hi", "application/pdf")})
    assert fake_pdf.json()["error"]["code"] == "invalid_content"


def test_failed_ingestion_reports_useful_error(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    doc = upload(client, "blank.md", b"\n\n   \n")
    assert doc["status"] == "failed"
    assert "no text" in doc["error_message"].lower()


def test_roles_are_enforced(
    admin_client: tuple[TestClient, Any], make_client: Callable[..., TestClient]
) -> None:
    admin, _ = admin_client
    doc = upload(admin)
    for role in ("viewer", "editor"):
        resp = admin.post(
            "/organization/members",
            json={
                "email": f"{role}-rbac@example.com",
                "full_name": role,
                "role": role,
                "password": PASSWORD,
            },
        )
        assert resp.status_code == 201
    viewer, editor = make_client(), make_client()
    viewer.post("/auth/signin", json={"email": "viewer-rbac@example.com", "password": PASSWORD})
    editor.post("/auth/signin", json={"email": "editor-rbac@example.com", "password": PASSWORD})

    assert viewer.get("/documents").json()["total"] == 1
    assert viewer.post("/documents", files={"file": ("v.md", b"# V\n\ntext")}).status_code == 403
    assert viewer.delete(f"/documents/{doc['id']}").status_code == 403
    assert (
        viewer.post(
            "/organization/members",
            json={"email": "z@example.com", "full_name": "z", "password": PASSWORD},
        ).status_code
        == 403
    )
    assert editor.post("/evaluation/runs").status_code == 403
    assert (
        editor.post("/documents", files={"file": ("e.md", b"# E\n\nEditor text here.")}).status_code
        == 201
    )


def test_admin_only_documents_are_hidden_from_viewers(
    admin_client: tuple[TestClient, Any], make_client: Callable[..., TestClient]
) -> None:
    admin, _ = admin_client
    secret = upload(
        admin, "board.md", b"# Board\n\nThe acquisition code name is BLUEBIRD.", access_role="admin"
    )
    admin.post(
        "/organization/members",
        json={
            "email": "viewer-acl@example.com",
            "full_name": "v",
            "role": "viewer",
            "password": PASSWORD,
        },
    )
    viewer = make_client()
    viewer.post("/auth/signin", json={"email": "viewer-acl@example.com", "password": PASSWORD})
    assert viewer.get(f"/documents/{secret['id']}").status_code == 404
    events = chat(viewer, "What is the acquisition code name BLUEBIRD?")
    assert "BLUEBIRD" not in events[-1]["message"]["content"]
    # The overview must not reveal the restricted document's title or counts either.
    viewer_stats = viewer.get("/workspace/stats").json()
    admin_stats = admin.get("/workspace/stats").json()
    assert all(d["id"] != secret["id"] for d in viewer_stats["recent_documents"])
    assert viewer_stats["documents_total"] == admin_stats["documents_total"] - 1
    assert viewer_stats["chunks_total"] < admin_stats["chunks_total"]


# --- Tenant isolation --------------------------------------------------------------------


def test_tenant_isolation_across_documents_chat_and_retrieval(
    make_client: Callable[..., TestClient], signup: Callable[..., dict[str, Any]]
) -> None:
    alpha, beta = make_client(), make_client()
    signup(alpha, "Alpha")
    signup(beta, "Beta")
    alpha_doc = upload(alpha, "alpha.md", b"# Alpha\n\nAlpha passwords must be 31 characters.")
    upload(beta, "beta.md", b"# Beta\n\nBeta passwords must be 9 characters.")

    # Documents and chunks are invisible across tenants (404, not 403: no existence leak).
    assert beta.get(f"/documents/{alpha_doc['id']}").status_code == 404
    assert beta.get(f"/documents/{alpha_doc['id']}/chunks").status_code == 404
    assert beta.delete(f"/documents/{alpha_doc['id']}").status_code == 404
    assert [d["title"] for d in beta.get("/documents").json()["items"]] == ["Beta"]

    # Retrieval and chat only ever see the caller's org.
    debug = beta.post("/retrieval/search", json={"query": "password characters"}).json()
    assert {c["document_title"] for c in debug["candidates"]} == {"Beta"}
    events = chat(beta, "How many characters must passwords have?")
    final = events[-1]["message"]
    assert "31" not in final["content"]
    assert all(c["document_title"] == "Beta" for c in final["citations"])

    # Conversations are private too.
    conv_id = events[0]["conversation_id"]
    assert alpha.get(f"/conversations/{conv_id}").status_code == 404
    assert (
        alpha.post("/chat", json={"question": "hi", "conversation_id": conv_id}).status_code == 404
    )


def test_switch_organization_changes_scope(
    make_client: Callable[..., TestClient], signup: Callable[..., dict[str, Any]]
) -> None:
    owner, other = make_client(), make_client()
    me = signup(owner, "Home Org", "switcher@example.com")
    signup(other, "Other Org")
    upload(other, "other.md", b"# Other\n\nOther org content about invoices.")
    other.post(
        "/organization/members",
        json={"email": "switcher@example.com", "full_name": "s", "role": "viewer"},
    )

    memberships = owner.get("/auth/me").json()["memberships"]
    target = next(m for m in memberships if m["organization"]["name"] == "Other Org")
    resp = owner.post(
        "/auth/switch-organization", json={"organization_id": target["organization"]["id"]}
    )
    assert resp.json()["role"] == "viewer"
    assert [d["title"] for d in owner.get("/documents").json()["items"]] == ["Other"]
    stranger_org = me["organization"]["id"]
    assert (
        other.post("/auth/switch-organization", json={"organization_id": stranger_org}).status_code
        == 403
    )


# --- Chat --------------------------------------------------------------------------------


def test_chat_streams_grounded_answer_with_citations(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    doc = upload(client)
    events = chat(client, "How many days of paid time off do employees receive?")
    types = [e["type"] for e in events]
    assert types[0] == "meta" and types[1] == "status" and types[-1] == "done"
    assert "token" in types

    final = events[-1]["message"]
    assert final["grounding"] == "grounded"
    assert "25 days" in final["content"]
    cite = final["citations"][0]
    assert cite["document_id"] == doc["id"]
    assert cite["section_heading"] == "Acme Handbook > Paid Time Off"
    assert "25 days" in cite["snippet"]
    # Admins get the retrieval debugger payload.
    debug = final["debug"]
    assert debug["retrieval"]["candidates"] and debug["context"]["chunk_ids"]
    assert debug["llm"]["provider"] == "extractive"

    conv = client.get(f"/conversations/{events[0]['conversation_id']}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    assert conv["title"].startswith("How many days")


def test_chat_refuses_without_evidence(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    upload(client)
    final = chat(client, "What is the quarterly revenue in Brazil?")[-1]["message"]
    assert final["grounding"] == "refused"
    assert final["citations"] == []
    assert final["debug"]["llm"]["skipped"] == "evidence_gate"


def test_viewer_does_not_receive_debug_payload(
    admin_client: tuple[TestClient, Any], make_client: Callable[..., TestClient]
) -> None:
    admin, _ = admin_client
    upload(admin)
    admin.post(
        "/organization/members",
        json={
            "email": "viewer-debug@example.com",
            "full_name": "v",
            "role": "viewer",
            "password": PASSWORD,
        },
    )
    viewer = make_client()
    viewer.post("/auth/signin", json={"email": "viewer-debug@example.com", "password": PASSWORD})
    final = chat(viewer, "How many days of paid time off do employees receive?")[-1]["message"]
    assert final["debug"] is None
    conv = viewer.get("/conversations").json()[0]
    detail = viewer.get(f"/conversations/{conv['id']}").json()
    assert all(m["debug"] is None for m in detail["messages"])


def test_chat_validation(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    assert client.post("/chat", json={"question": "   "}).status_code == 422
    assert client.post("/chat", json={"question": "x" * 2001}).status_code == 422


# --- Members & ops -----------------------------------------------------------------------


def test_last_admin_cannot_be_demoted(admin_client: tuple[TestClient, Any]) -> None:
    client, me = admin_client
    resp = client.patch(f"/organization/members/{me['user']['id']}", json={"role": "viewer"})
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "last_admin"


def test_health_ready_metrics_and_request_id(make_client: Callable[..., TestClient]) -> None:
    client = make_client()
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready").json()
    assert ready["checks"]["database"] == "ok"
    resp = client.get("/metrics")
    assert "evidencehub_http_requests_total" in resp.text
    echoed = client.get("/health", headers={"X-Request-ID": "test-request-1234"})
    assert echoed.headers["X-Request-ID"] == "test-request-1234"


def test_workspace_stats(admin_client: tuple[TestClient, Any]) -> None:
    client, _ = admin_client
    upload(client)
    stats = client.get("/workspace/stats").json()
    assert stats["documents_total"] == 1 and stats["documents_ready"] == 1
    assert stats["chunks_total"] >= 2 and stats["members_total"] == 1

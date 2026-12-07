# API reference

Base URL: `http://localhost:8000`. Interactive OpenAPI docs are at `/docs` and the schema is at `/openapi.json`.

## Conventions

- **Auth:** a session cookie (`eh_session`, HTTP-only, SameSite=Lax) set by `/auth/signin` or `/auth/signup`. Browsers must send credentials (`fetch(..., { credentials: "include" })`).
- **CSRF:** every `POST`, `PUT`, `PATCH` and `DELETE` must include `X-Requested-With: evidencehub`, or the API returns 403 `csrf_failed`. `/health`, `/ready` and `/metrics` are exempt.
- **Scoping:** every resource belongs to the caller's *active* organization. Resources in other organizations return 404, not 403, so their existence isn't revealed.
- **Roles:** `viewer < editor < admin`. The minimum role is listed per endpoint.
- **Request IDs:** every response has `X-Request-ID`. A valid inbound value is reused.
- **Errors** share one shape:

```json
{ "error": { "code": "duplicate_document", "message": "This file was already uploaded as “Expense Policy”.", "request_id": "…", "details": {} } }
```

Common codes: `validation_error` (422, with `details.issues`), `unauthorized` (401), `forbidden` (403), `csrf_failed` (403), `not_found` (404), `duplicate_document` / `email_taken` / `last_admin` (409), `unsupported_type` / `file_too_large` / `invalid_content` / `empty_file` (400/413), `rate_limited` (429, with `Retry-After`), `internal_error` (500).

## Auth

| Method & path | Role | Body | Returns |
| --- | --- | --- | --- |
| `POST /auth/signup` | public | `{email, password (≥10), full_name, organization_name}` | 201 `Me`; creates the user and a new organization with them as admin; sets the cookie |
| `POST /auth/signin` | public | `{email, password}` | `Me`; sets the cookie. 401 `invalid_credentials` |
| `POST /auth/signout` | any | – | 204; revokes the session server-side |
| `GET /auth/me` | any | – | `Me` = `{user, organization, role, memberships[]}` |
| `POST /auth/switch-organization` | any | `{organization_id}` | `Me`; must be a member |

Sign-up and sign-in are rate-limited per IP (`RATE_LIMIT_AUTH_PER_MINUTE`).

## Organization

| Method & path | Role | Notes |
| --- | --- | --- |
| `GET /organization/members` | viewer | Members of the active org |
| `POST /organization/members` | admin | `{email, full_name, role, password?}`. Adds an existing user, or creates one (`password` required for new accounts) |
| `PATCH /organization/members/{user_id}` | admin | `{role}`. 409 `last_admin` if it would leave no admin |
| `DELETE /organization/members/{user_id}` | admin | 204. Same last-admin guard |
| `GET /workspace/stats` | viewer | Document, chunk, conversation and member counts, plus recent documents (respects access level) |

## Documents

| Method & path | Role | Notes |
| --- | --- | --- |
| `GET /documents?q=&status=&file_type=&limit=&offset=` | viewer | `{items, total}`. Only documents the caller's role may see |
| `POST /documents` | editor | `multipart/form-data`: `file`, optional `title`, `access_role` (`viewer`/`editor`/`admin`). 201 `Document` with `status: "queued"`. Rate-limited per user |
| `GET /documents/{id}` | viewer | `Document` (status, error_message, chunk_count, page_count, …) |
| `PATCH /documents/{id}` | editor | `{title?, access_role?}` |
| `GET /documents/{id}/chunks` | viewer | Chunks with `page_number`, `section_heading`, `token_count`, `content` |
| `DELETE /documents/{id}` | editor | 204. Deletes the file, chunks and embeddings |
| `POST /documents/{id}/reingest` | editor | Re-queues the document (e.g. after a failure) |

Upload example:

```bash
curl -b cookies.txt -H "X-Requested-With: evidencehub" \
  -F "file=@samples/expense-policy.md" -F "access_role=viewer" \
  http://localhost:8000/documents
```

## Conversations

| Method & path | Role | Notes |
| --- | --- | --- |
| `GET /conversations` | viewer | The caller's conversations in the active org, newest first |
| `POST /conversations` | viewer | `{title?}` |
| `GET /conversations/{id}` | owner | Conversation and messages. `debug` is included only for admins |
| `PATCH /conversations/{id}` | owner | `{title}` |
| `DELETE /conversations/{id}` | owner | 204 |

## Chat (streaming)

`POST /chat` (viewer; rate-limited per user) with body `{ "question": "...", "conversation_id": "<uuid>" | null }`. Omitting `conversation_id` starts a new conversation.

The response is `text/event-stream`. Each event is `data: <json>\n\n` with a `type`:

| type | Payload | Meaning |
| --- | --- | --- |
| `meta` | `conversation_id, conversation_title, user_message_id, assistant_message_id` | Sent first |
| `status` | `stage: "retrieved", candidates, selected, evidence_sufficient` | Retrieval finished |
| `token` | `delta` | Answer text chunk |
| `error` | `code, message` | e.g. `llm_unavailable`; the stream still ends with `done` when possible |
| `done` | `message` (see below) | Final, persisted assistant message |

`message`:

```json
{
  "id": "…", "role": "assistant", "content": "Hotels are capped at $350 per night in high-cost cities [1]…",
  "grounding": "grounded",
  "citations": [
    { "index": 1, "chunk_id": "…", "document_id": "…", "document_title": "Expense & Travel Policy",
      "page_number": null, "section_heading": "Travel > Lodging",
      "snippet": "The nightly hotel cap is $250 … and $350 per night in high-cost cities.",
      "relevance": 0.99, "source_uri": "evidencehub://documents/…#chunk=3" }
  ],
  "debug": { "...": "admins only: retrieval candidates, scores, timings, context, token estimates, provider/model" },
  "created_at": "…"
}
```

`grounding` is `grounded`, `refused` or `unverified`.

```bash
curl -N -b cookies.txt -H "X-Requested-With: evidencehub" -H "Content-Type: application/json" \
  -d '{"question":"How many PTO days do I get?"}' http://localhost:8000/chat
```

## Retrieval debugger

`POST /retrieval/search` (editor) with body `{query, k?}` returns the same debug payload the chat stores: every candidate with `vector_score/rank`, `lexical_score/rank`, `fused_score/rank` and `rerank_score/rank`; the selected chunks; the evidence-gate decision and reason; and per-stage timings. No LLM call.

## Evaluation

| Method & path | Role | Notes |
| --- | --- | --- |
| `GET /evaluation/runs` | viewer | Run summaries for the active org |
| `GET /evaluation/runs/{id}` | viewer | Summary and per-question results |
| `POST /evaluation/runs` | admin | Runs the bundled dataset (retrieval mode) against the active org's documents and stores the result |

## Operations

| Path | Notes |
| --- | --- |
| `GET /health` | Liveness: `{"status":"ok"}` |
| `GET /ready` | Readiness: database and Redis checks; 503 when degraded |
| `GET /metrics` | Prometheus text format |
| `GET /system/config` | Non-secret configuration (models, retrieval parameters, active LLM). Any signed-in user |

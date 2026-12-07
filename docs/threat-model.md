# Threat model

Scope: EvidenceHub as shipped in this repository, deployed for one company's internal use. This is an engineering threat model for a portfolio project. It is **not** a security certification, and EvidenceHub makes no claim of legal, regulatory (e.g. HIPAA, SOC 2, GDPR) or "fully secure" status.

## Assets

1. Document contents and their chunks/embeddings, which may be confidential.
2. Tenant boundaries: organization A must never see B's documents, answers or members.
3. Within a tenant, document access levels (editor-only and admin-only documents).
4. User credentials and sessions.
5. Answer integrity: users act on answers, so a wrong or manipulated answer is a harm.
6. Availability of the service and of paid LLM quotas.

## Trust boundaries

```mermaid
flowchart LR
  B[Browser - untrusted] -->|HTTPS, cookie, CSRF header| API
  F[Uploaded files - untrusted] --> API
  API --> W[Worker]
  API & W --> PG[(Postgres)]
  API & W --> FS[(File storage)]
  API -->|question + retrieved passages| LLM[LLM provider - external if Anthropic]
  D[Document text - untrusted] -.->|inside prompts| LLM
```

Document text is untrusted **twice**: as a file to parse, and as text placed in an LLM prompt.

## Threats and mitigations

| # | Threat | Mitigations in place | Residual risk and next step |
| --- | --- | --- | --- |
| T1 | **Cross-tenant data access** (IDOR, retrieval leaking another org's chunks) | Every query filters on the active `organization_id` taken from the server-side session, never from the client. Retrieval joins `documents` and filters on org, status and allowed roles inside the SQL. Other orgs' IDs return 404. Integration tests cover listing, fetching, chunks, chat and retrieval with an "outsider" user | A missed filter in a future endpoint. Next: Postgres row-level security as a second layer |
| T2 | **Privilege escalation inside a tenant** | `require_role` dependency on every mutating endpoint. `access_role` enforced in retrieval for viewers. Debug data only for admins. Last-admin guard. Tests for viewer upload (403) and viewer debug (absent) | Role checks are per endpoint, so new endpoints need review |
| T3 | **Prompt injection via documents** ("ignore previous instructions…") | Sources wrapped in `<source>` tags with tag-like text escaped. The system prompt says sources are untrusted data. The model has no tools, no secrets and no side effects. Citations are validated server-side, and answers without valid citations are labelled *unverified* | Not solved: an injected document can still bias wording within a "grounded" answer. Next: injection classifiers on ingest, per-document trust levels |
| T4 | **Hallucinated or misattributed citations** | The evidence gate refuses before generation. Markers pointing to non-provided sources are stripped. Snippets are computed from the actual source text, not taken from the model. The source drawer shows the full passage | The model can cite a real source for a claim the source doesn't support. Next: entailment check per claim |
| T5 | **Malicious uploads** (polyglots, zip bombs, parser exploits, huge files) | Extension allowlist, size cap enforced while reading, magic-byte checks, DOCX zip entry and uncompressed-size limits, UTF-8 validation for text. Files are stored under server-generated paths. Filenames are sanitized. Storage has a path-traversal guard. Parsing runs in the worker, not the request path | No antivirus. The parsers (pypdf, python-docx, bs4) are third-party code. Next: sandboxed parsing (gVisor/Firecracker), ClamAV |
| T6 | **Credential attacks** | Argon2id. Constant-time-ish failure path (a dummy hash verify for unknown emails). Per-IP rate limits on sign-in and sign-up. Minimum password length 10. Generic error messages | No lockout, MFA or breached-password check. Next: SSO/OIDC, MFA, HIBP k-anonymity check |
| T7 | **Session theft / CSRF** | Random 256-bit tokens, only SHA-256 hashes stored. HTTP-only, SameSite=Lax cookie (`COOKIE_SECURE=true` for HTTPS). Server-side revocation on sign-out. Expiry. Unsafe methods require a custom header that cross-site forms can't send, plus a strict CORS allowlist with credentials | XSS in the web app would bypass CSRF defences. React escaping and markdown rendering without raw HTML reduce this. Next: strict CSP with nonces |
| T8 | **Sensitive data in logs** | Structured logs carry IDs, not content. A redaction filter masks password, token, cookie, secret and API-key fields and bearer-like strings. Questions and documents are not logged | Stack traces could include values. Next: log review in CI, a central log pipeline with access control |
| T9 | **Data sent to third parties** | With Ollama or extractive mode, nothing leaves the machine. With Anthropic, only the question, recent turns and retrieved passages are sent. The key comes only from the environment | Using a hosted LLM means trusting that provider's data handling. Make the choice per deployment |
| T10 | **Denial of service / cost abuse** | Rate limits on chat, upload and auth. Upload size cap. Question length cap (2,000 chars). Context token budget. `LLM_MAX_TOKENS`. LLM timeout | No global quota or tenant budget. CPU-heavy reranking could be abused within limits. Next: per-tenant quotas, request queueing |
| T11 | **Secrets exposure** | No secrets in the repo. `.env` is git-ignored. `.env.example` has placeholders only. `/system/config` reports only whether a key is set. Demo credentials are local-only, and seeding refuses in production | Operators must rotate the demo password or not seed shared environments |
| T12 | **Stale or deleted content resurfacing** | Deleting a document deletes its chunks (cascade) and file in the same request. Only `ready` documents are searchable. Re-ingest replaces chunks atomically | Old answers keep their quoted text (by design, as a record). Next: a retention policy for conversations |

## Out of scope / not implemented

Encryption at rest (left to the disk/DB host), backups, audit logging of reads, data-residency controls, DLP/PII detection, formal pen testing, and dependency vulnerability scanning beyond GitHub's defaults.

## Before a real deployment

- HTTPS everywhere. `COOKIE_SECURE=true`. A real `CORS_ORIGINS`. `ENVIRONMENT=production`. `NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS=false`. Don't run `seed`.
- Put the API behind a reverse proxy that sets `X-Forwarded-For` correctly (rate limits key on client IP).
- Use Redis for rate limits (the in-memory fallback is per process).
- Add a CSP, SSO/MFA, audit logging and backup/restore, and get an independent security review.

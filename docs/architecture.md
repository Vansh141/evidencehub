# Architecture

EvidenceHub is a monorepo with three runtime processes (web, API, worker) and two data stores (PostgreSQL + pgvector, Redis), plus local file storage.

```mermaid
flowchart TB
  subgraph web["apps/web — Next.js 16"]
    UI[Pages: Workspace · Chat · Documents · Evaluation · Settings]
    Q[TanStack Query cache]
    SSE[SSE reader for /chat]
  end
  subgraph api["apps/api — FastAPI"]
    MW[Middleware: request ID · CSRF · metrics · access log · security headers]
    AUTH[Auth: sessions, Argon2id, RBAC, org scoping]
    DOCS[Documents: validate → store → enqueue]
    CHAT[Chat: retrieve → gate → generate → validate citations]
    RET[HybridRetriever]
    EVAL[Evaluation runs]
  end
  subgraph worker["apps/worker"]
    LOOP[BRPOP loop + stale-job sweep]
    PIPE[ingest_document: parse → chunk → embed → replace chunks]
  end
  PG[(PostgreSQL 16 + pgvector)]
  RD[(Redis)]
  FS[(Storage: local:// · s3:// interface)]
  UI --> Q --> AUTH
  SSE --> CHAT
  DOCS --> FS
  DOCS --> RD --> LOOP --> PIPE
  PIPE --> FS
  PIPE --> PG
  CHAT --> RET --> PG
  AUTH --> PG
```

## Components

| Component | Responsibility | Key files |
| --- | --- | --- |
| Web | UI, auth guard, streaming chat, citations drawer, debugger, documents, evaluation, settings | `apps/web/src/app`, `apps/web/src/components` |
| API | HTTP surface, auth and RBAC, upload validation, chat orchestration | `apps/api/src/evidencehub/main.py`, `routers/` |
| Domain library | Parsing, chunking, embeddings, retrieval, prompting, evaluation (shared by API and worker) | `ingestion/`, `retrieval/`, `rag/`, `llm/`, `evaluation/` |
| Worker | Consumes ingestion jobs, retries, recovers stuck jobs | `apps/worker/src/evidencehub_worker/main.py` |
| Shared types | TypeScript mirror of API responses | `packages/shared/src/index.ts` |

## Data model

```mermaid
erDiagram
  organizations ||--o{ memberships : has
  users ||--o{ memberships : has
  users ||--o{ auth_sessions : has
  organizations ||--o{ documents : owns
  documents ||--o{ chunks : "split into"
  organizations ||--o{ conversations : scopes
  users ||--o{ conversations : owns
  conversations ||--o{ messages : contains
  organizations ||--o{ evaluation_runs : has
```

- `memberships.role` is `admin | editor | viewer`. A user can belong to several organizations. The session stores the active one.
- `documents`: `content_hash` is unique per organization (dedupe). `access_role` is the minimum role allowed to retrieve the document. `status` is `queued | processing | ready | failed` and is the source of truth for ingestion. The queue only carries IDs.
- `chunks`: `embedding vector(384)` with an HNSW cosine index. `search_vector` is a **generated** weighted `tsvector` (heading A, document title B, content C) with a GIN index. Chunks also carry `page_number`, `section_heading` (a breadcrumb path) and `token_count`.
- `messages` store `citations` and `debug` as JSONB. Debug data is returned only to admins.

## Ingestion pipeline

1. **Upload** (`POST /documents`, editor+). Read at most `MAX_UPLOAD_MB + 1` bytes. Validate the extension allowlist, size, magic bytes (`%PDF`), DOCX structure (zip entry count and uncompressed-size limits) and UTF-8 for text. Compute SHA-256 and return 409 on a duplicate. Save to storage under `org_id/document_id/filename`. Insert the row as `queued` and enqueue.
2. **Claim**. The worker sets `processing` and increments `attempts` in a short transaction.
3. **Parse** into blocks that carry page and heading context:
   - PDF: per-page text; repeated running headers and footers are detected and dropped; heading heuristics for numbered Title Case and ALL CAPS lines.
   - DOCX: paragraph styles give heading levels; tables become pipe-separated rows.
   - Markdown/HTML: real heading structure; scripts, styles and navigation are stripped.
   - TXT: paragraphs, plus a heading heuristic.
4. **Chunk** (`chunk_blocks`): target 650, max 800 and overlap 80 estimated tokens. A chunk **never crosses a heading or page boundary**, so each one has exactly one citable location. Long blocks split on sentence boundaries. The text that gets embedded is prefixed with `title > section` (a contextual header) so short chunks keep their meaning.
5. **Embed** with FastEmbed `BAAI/bge-small-en-v1.5` (384-d, ONNX, CPU).
6. **Replace** the document's chunks atomically and mark it `ready` (or `failed` with a user-facing message after `WORKER_MAX_ATTEMPTS`).

The worker re-queues `queued` jobs and resets `processing` jobs older than `WORKER_STUCK_AFTER_SECONDS` on start-up and every 60 s, so a crash never strands a document. With `QUEUE_BACKEND=inline` the API runs the same function in a thread pool instead.

## Retrieval and answering

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API /chat
  participant R as HybridRetriever
  participant P as Postgres
  participant X as Cross-encoder
  participant L as LLM
  U->>A: POST /chat {question} (SSE)
  A-->>U: meta (conversation + message IDs)
  A->>R: retrieve(query, scope=org+allowed roles)
  R->>P: vector top-30 (HNSW, ef_search=100)
  R->>P: full-text top-30 (OR tsquery, ts_rank_cd)
  R->>R: RRF (k=60) → top-20
  R->>X: rescore (max over sub-questions)
  R-->>A: candidates + evidence gate decision
  A-->>U: status (retrieved, evidence_sufficient)
  alt weak evidence
    A-->>U: token: "I could not find this in the available documents."
  else enough evidence
    A->>L: system rules + <sources> (escaped, ≤3500 tokens) + question
    L-->>A: token stream
    A-->>U: token …
    A->>A: validate [n] markers, build citations + snippets
  end
  A-->>U: done (message, citations, grounding, debug if admin)
```

Details worth knowing:

- **Scoping is inside the query.** Both searches join `documents` and filter on `organization_id = :org`, `status = 'ready'` and `access_role IN (:roles visible to the caller)`. Nothing is fetched and then filtered in Python.
- **Lexical query.** Stop words are removed, and the remaining terms are OR-ed (`to_tsquery`), so a long natural-language question still matches. Ranking is `ts_rank_cd` with length normalization.
- **Compound questions** ("who approves X, and how long do I have to submit Y?") are split into sub-questions for reranking. Each candidate keeps its best score, so a chunk that answers only one half still ranks well.
- **Evidence gate.** The best rerank score must be ≥ `EVIDENCE_MIN_RERANK_SCORE` (−2.0, chosen from the eval set; see [evaluation.md](evaluation.md)). Context chunks must also score within 4.0 of the gate. Without a reranker, the gate becomes cosine ≥ 0.55 plus at least one full-text hit.
- **Context packing.** The highest-scoring chunks are added in order until `CONTEXT_TOKEN_BUDGET`. Each becomes a numbered `<source id="n" title=… location=…>` block, with any `<source>` / `<sources>` tags in document text escaped.
- **Follow-ups.** Short follow-up questions ("and for managers?") are retrieved together with the previous question. The model also sees the last two question/answer turns, with old citation markers stripped.
- **Citation validation.** `[n]` markers for sources the model never received are removed. Each valid citation gets a snippet: the sentence in the source that best overlaps the claim, using stemmed term overlap. Grounding is *grounded* (≥1 valid citation), *refused* (exact refusal) or *unverified* (an answer without citations, flagged in the UI).

## LLM providers

`llm/` defines a small `LLMProvider` protocol (`name`, `model`, `stream(request)`), with three adapters:

| Provider | When | Notes |
| --- | --- | --- |
| `anthropic` | `ANTHROPIC_API_KEY` set | Messages API, streaming |
| `ollama` | `/api/tags` reachable and model pulled | `/api/chat` streaming; checked every 30 s |
| `extractive` | fallback | No model; quotes the best-matching sentences with citations. Keeps the whole app demoable offline |

## Observability

- **Logs:** one JSON object per line with `request_id` (accepted from a valid inbound `X-Request-ID` or generated), `org_id`, `user_id`, method, path, status and duration. Keys and values that look like secrets (passwords, tokens, cookies, API keys) are redacted.
- **Metrics** (`/metrics`): HTTP requests and latency by route template, retrieval latency, chat answers by grounding status, ingestion jobs by outcome and their latency.
- **Health:** `/health` (process up) and `/ready` (database reachable; Redis reachable when configured; 503 otherwise).

## Key decisions

| Decision | Why | Trade-off |
| --- | --- | --- |
| pgvector instead of a vector DB | One datastore. Transactional deletes (chunks vanish with their document). Tenant filters in the same SQL as the search | Needs partitioning at large scale |
| Postgres FTS instead of Elasticsearch | Good enough BM25-like ranking, zero extra infrastructure | Weaker analyzers, no BM25 proper |
| RRF instead of weighted score blending | No calibration between cosine and `ts_rank` | Ignores score magnitudes |
| Cross-encoder + gate | Best single lever for precision and for refusals | ~60 ms CPU per question for 20 pairs |
| Server-side sessions instead of JWT | Instant revocation, simple, HTTP-only | A DB lookup per request (indexed) |
| Status column as source of truth | Queue loss is recoverable; the UI reads one place | Needs the periodic sweep |
| Local models by default | Free, private, reproducible evals | Lower quality than hosted embeddings |

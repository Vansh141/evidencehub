# EvidenceHub

> **Picking this project up again?** Start with [PROJECT_STATUS.md](PROJECT_STATUS.md): what is done, what is left, and how to run it.


**A multi-tenant internal knowledge copilot that answers employees' questions from company documents, and shows its evidence.**

**Live demo: [evidencehub-2goz.onrender.com](https://evidencehub-2goz.onrender.com)**. Sign in with the Admin, Editor or Viewer button. It runs on Render's free plan, so the first visit after a quiet spell takes about a minute, and answers use demo (quote) mode. See [Deploy a free public demo](#deploy-a-free-public-demo-render).

Every answer cites the document, page or section, and the exact passage it relied on. When the documents don't cover a question, EvidenceHub says *"I could not find this in the available documents"* instead of guessing. Retrieval is hybrid (pgvector + PostgreSQL full-text search), fused with reciprocal rank fusion and reranked by a local cross-encoder. A built-in debugger shows every score.

Runs fully locally and for free: local embeddings (FastEmbed), a local reranker, and either [Ollama](https://ollama.com) or a no-LLM demo mode. Anthropic Claude is optional.

> Portfolio project. It is built carefully and tested, but it is **not** a certified or "fully secure" product, and it makes no legal, HIPAA or other compliance claims. See [Security and limitations](#security-and-limitations).

| Grounded answer + refusal | Source drawer | Retrieval debugger |
| --- | --- | --- |
| ![Chat with citations and a refusal](docs/screenshots/chat.png) | ![Citation source drawer](docs/screenshots/citation.png) | ![Retrieval debugger](docs/screenshots/debugger.png) |
| **Documents** | **Evaluation** | |
| ![Documents](docs/screenshots/documents.png) | ![Evaluation dashboard](docs/screenshots/evaluation.png) | |

*Screenshots are from demo mode (no LLM), so answers are verbatim quotes. Regenerate them with `node scripts/capture-screenshots.mjs` while the app is running.*

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Why hybrid search + reranking?](#why-hybrid-search--reranking)
- [Quick start (Docker)](#quick-start-docker)
- [Local development (Windows, macOS, Linux)](#local-development-windows-macos-linux)
- [Language models: Ollama, Anthropic, or demo mode](#language-models-ollama-anthropic-or-demo-mode)
- [Deploy a free public demo (Render)](#deploy-a-free-public-demo-render)
- [Demo accounts](#demo-accounts)
- [Testing and evaluation](#testing-and-evaluation)
- [Project structure](#project-structure)
- [Security and limitations](#security-and-limitations)
- [Roadmap](#roadmap)
- [What I would change at 10x scale](#what-i-would-change-at-10x-scale)

## Features

**Grounded chat**
- Streaming answers (Server-Sent Events) with citation chips. Each chip opens a source drawer with the document, page/section, the quoted excerpt, the relevance score and the full passage.
- An **evidence gate**: if the best reranked passage is too weak, the model is never called. The answer is a refusal.
- Citations are **validated server-side**. Markers that point to sources the model wasn't given are stripped, and every answer is labelled *grounded*, *refused* or *unverified*.
- Documents are treated as **untrusted input**. They are wrapped and escaped in the prompt, and the model is told to ignore instructions inside them.
- Conflicting sources are surfaced. The sample knowledge base deliberately contains an outdated 2023 travel FAQ that disagrees with the 2025 policy.
- Conversation history, starter questions, and follow-up questions that borrow context from the previous turn.

**Documents**
- Upload PDF, DOCX, Markdown, TXT and HTML with drag and drop and progress.
- Validation by extension, size and magic bytes, including DOCX zip-bomb guards. SHA-256 dedupe per workspace.
- Background ingestion through a Redis queue and a worker. Retries, stuck-job recovery, and user-facing error messages.
- Structure-aware chunking: chunks never cross a heading or page boundary and keep their page number and section path. PDF running headers and footers are removed.
- Search and filter. Delete removes the file, its chunks and its embeddings. Re-ingest. Per-document access level (everyone / editors+ / admins only).

**Multi-tenancy and auth**
- Organizations with admin, editor and viewer roles. One user can belong to several organizations and switch between them.
- Argon2id passwords. Server-side sessions in an HTTP-only cookie, with only a SHA-256 hash of the token stored. CSRF header check.
- Every query is scoped by organization *and* by document access level **inside the SQL** that retrieves chunks, not filtered afterwards.

**Ops and quality**
- JSON logs with request, org and user IDs and secret redaction. `/health`, `/ready` and `/metrics` (Prometheus). Per-user and per-IP rate limits.
- Admin **retrieval debugger**: vector, lexical, fused and rerank scores for every candidate, the evidence-gate decision, the exact LLM context, token estimates, per-stage latency, and the provider and model.
- **Evaluation suite**: 25 questions (factual, multi-hop, ambiguous, unsupported, conflicting). It reports recall@k, section recall, MRR, refusal rates, citation hit rate and latency, with an optional LLM judge. A baseline file fails CI on regressions.
- Tests: 81 Python tests (unit + API integration against real Postgres/pgvector), one Playwright E2E test, strict mypy, ruff and ESLint. GitHub Actions runs all of them.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    W[Next.js app<br/>TanStack Query]
  end
  subgraph API[FastAPI]
    A[Auth + RBAC<br/>org scoping]
    D[Documents API]
    C[Chat SSE]
    R[Hybrid retriever]
    G[Evidence gate +<br/>citation validator]
  end
  subgraph Worker[Ingestion worker]
    P[Parse → chunk → embed]
  end
  PG[(PostgreSQL 16<br/>pgvector + FTS)]
  RD[(Redis<br/>queue + rate limits)]
  FS[(File storage<br/>local / S3-ready)]
  LLM{{LLM: Ollama / Anthropic /<br/>extractive demo}}
  EM{{FastEmbed: bge-small<br/>+ MiniLM cross-encoder}}

  W -- cookie session --> A
  W --> D & C
  D -- save file --> FS
  D -- enqueue --> RD
  RD --> P
  P -- read --> FS
  P -- chunks + vectors --> PG
  P --- EM
  C --> R
  R -- vector + full-text, org/role filtered --> PG
  R -- rerank --- EM
  R --> G
  G -- grounded prompt --> LLM
  G -- SSE tokens, citations --> W
```

**Request path for a question:** embed the query → pgvector cosine top-30 and Postgres full-text top-30, both filtered to the user's organization and allowed access levels → reciprocal rank fusion → cross-encoder rescoring of the top 20 → evidence gate → pack the best chunks into a token budget → stream the LLM answer → validate citations → persist the message with its debug trace.

More detail: [docs/architecture.md](docs/architecture.md) · API reference: [docs/api.md](docs/api.md)

## Why hybrid search + reranking?

Company questions mix two kinds of queries:

- **Semantic:** "will the company pay for a desk chair for my house?" should find the *Home Office Equipment* section. In the sample KB, vector search ranks it 1st; full-text search, matching only "desk" and "chair", ranks it 4th behind unrelated handbook sections.
- **Exact:** "SEV1", "YubiKey", "$5,000", policy codes and product names. Small embedding models blur rare tokens and numbers. BM25-style full-text search nails them.

Neither alone is reliable, so EvidenceHub runs both and merges them with **reciprocal rank fusion** (RRF, k=60). RRF only uses ranks, so it needs no score calibration between two very different scoring systems. Fusion still ranks by *similarity*, not by *whether the passage answers the question*. A **cross-encoder** reads the question and passage together and rescores the top 20. That rerank score is also what the **evidence gate** uses to decide when to refuse. A raw cosine score is a poor "is this actually answered?" signal; a cross-encoder score is much better.

Measured on the bundled eval set (see [docs/evaluation.md](docs/evaluation.md)), the cross-encoder is what separates the closest unsupported question (best rerank score −3.3) from the weakest answerable one (+1.9) with a clear margin around the −2.0 threshold.

## Quick start (Docker)

Requirements: Docker Desktop (or Docker Engine + Compose v2.24+), ~4 GB free RAM.

```bash
cp .env.example .env            # optional: every value has a working default
docker compose up --build
```

On Windows PowerShell use `Copy-Item .env.example .env`.

The first start builds the images, runs migrations, seeds the demo users, downloads the embedding and reranker models (~200 MB, cached in a volume) and ingests the sample documents. Then open:

| What | URL |
| --- | --- |
| Web app | http://localhost:3000 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Health / readiness | http://localhost:8000/health · http://localhost:8000/ready |
| Prometheus metrics | http://localhost:8000/metrics |

Stop with `docker compose down`. Add `-v` to also delete the database, uploads and model cache.

> The Compose setup was written for this project but **could not be run on the machine it was developed on** (no Docker there). The same commands it runs (migrate, seed, download-models, ingest-samples, uvicorn, worker, Next.js standalone) were each verified locally. If something in the Docker path breaks, the local workflow below is the verified one.

## Local development (Windows, macOS, Linux)

Requirements: **Python 3.12+**, **Node 20.9+**, and PostgreSQL 16 with pgvector plus Redis. The easiest way to get those is `docker compose up -d postgres redis`.

```bash
make setup        # .venv + pip install -e apps/api[dev] apps/worker + npm install, creates .env
make dev-infra    # Postgres + Redis in Docker
make migrate seed models ingest
make dev          # API :8000 (reload), worker, web :3000
```

**Windows without `make`:** `scripts/tasks.ps1` has the same targets:

```powershell
./scripts/tasks.ps1 setup
./scripts/tasks.ps1 dev-infra
./scripts/tasks.ps1 migrate; ./scripts/tasks.ps1 seed; ./scripts/tasks.ps1 models; ./scripts/tasks.ps1 ingest
./scripts/tasks.ps1 dev-api      # terminal 1
./scripts/tasks.ps1 dev-worker   # terminal 2
./scripts/tasks.ps1 dev-web      # terminal 3
```

**No Docker at all?** Run Postgres 16 + pgvector from pip with `python scripts/dev_postgres.py` (best effort; it prints a `DATABASE_URL`). Then skip Redis by setting `REDIS_URL=` and `QUEUE_BACKEND=inline` in `.env`, so ingestion runs inside the API process. This is how the project was developed and tested.

**macOS / Linux** use the same `make` targets. On Apple Silicon the ONNX models run natively on CPU.

Useful extras:

```bash
make help                                  # every target
python -m evidencehub.cli ingest-samples --org <slug>   # sample KB into another workspace
python -m evidencehub.cli ingest-samples --queue        # via the worker instead of inline
```

## Language models: Ollama, Anthropic, or demo mode

`LLM_PROVIDER=auto` (default) picks, in order: **Anthropic** if `ANTHROPIC_API_KEY` is set → **Ollama** if it is reachable and the model is pulled → **extractive demo mode**.

**Ollama (free, local).** Install it from https://ollama.com, then:

```bash
ollama pull llama3.2:3b        # ~2 GB; good default for a laptop
# better answers, more RAM:  ollama pull llama3.1:8b   and set OLLAMA_MODEL=llama3.1:8b
ollama serve                   # if it isn't already running as a service
```

From Docker, the API reaches the host's Ollama at `http://host.docker.internal:11434` (preconfigured). To run Ollama in Compose instead: `docker compose --profile ollama up -d`, then `docker compose exec ollama ollama pull llama3.2:3b`, and set `OLLAMA_BASE_URL_DOCKER=http://ollama:11434` in `.env`.

**Anthropic (optional, paid).** Set `ANTHROPIC_API_KEY=...` in `.env` and restart the API. The default model is `claude-sonnet-5-5` (`ANTHROPIC_MODEL`). Only the retrieved passages and the question are sent.

**Demo mode (no LLM).** Everything works except free-form generation. The "answer" is the most relevant sentences quoted verbatim with citations, and the UI labels it as demo mode. Retrieval, the evidence gate, citations, the debugger and the evaluation all behave exactly as with a real model.

Settings → System shows which provider is active.

## Deploy a free public demo (Render)

[`render.yaml`](render.yaml) is a Render Blueprint that runs the whole app on Render's free plan: **Dashboard → New → Blueprint → pick this repository**. When asked for `API_PROXY_TARGET`, enter the API service's URL (for example `https://evidencehub-api.onrender.com`).

| Service | What it runs |
| --- | --- |
| `evidencehub` | The Next.js app. It forwards `/api/*` to the API ([route handler](apps/web/src/app/api/[...path]/route.ts)), so the session cookie stays first-party. |
| `evidencehub-api` | FastAPI. Migrates and seeds on start, then loads the sample documents in the background. Ingestion runs inline, so no Redis or worker is needed. |
| `evidencehub-db` | Postgres 16 with pgvector. |

Free-plan trade-offs:

- **No LLM.** 512 MB is too small for a local model, so answers use demo (quote) mode. Add `ANTHROPIC_API_KEY` and set `LLM_PROVIDER=auto` on the API service to get written answers.
- **Memory.** The API keeps under 512 MB with `MODEL_THREADS=1`, small batches and `ONNX_MEMORY_ARENA=false`. These were measured at about 420 MB steady and 480 MB peak while the samples load.
- **Sleep.** Services sleep after 15 idle minutes. The first visit after that takes about a minute.
- **Database expiry.** The free database expires after 30 days.

## Demo accounts

Created by `make seed` (and by the Docker `init` service). **Local development only:** the seed refuses to run when `ENVIRONMENT=production`. Change `DEMO_PASSWORD` in `.env` if the app is reachable by anyone else, and set `NEXT_PUBLIC_SHOW_DEMO_ACCOUNTS=false` to hide the sign-in shortcuts.

| Email | Password | Workspace and role | Try |
| --- | --- | --- | --- |
| `admin@example.com` | `demo-password-123` | Brightpath (admin), Globex (viewer) | Debugger, members, evaluation, workspace switching |
| `editor@example.com` | `demo-password-123` | Brightpath (editor) | Uploads, deletes |
| `viewer@example.com` | `demo-password-123` | Brightpath (viewer) | Ask only; no debug data |
| `outsider@example.com` | `demo-password-123` | Globex (admin) | Tenant isolation: cannot see Brightpath data |

Questions to try: *"How many PTO days do I get, and how many can I carry over?"*, *"What's the hotel cap in a high-cost city?"* (a conflict between two sources), *"What is the dental insurance deductible?"* (not in the documents, so it is refused).

## Testing and evaluation

| Command | What it does | Result on the dev machine |
| --- | --- | --- |
| `make lint` | ruff check + format check, ESLint | clean |
| `make typecheck` | mypy `--strict` (56 files), `tsc --noEmit` | no issues |
| `make test-unit` | 63 unit tests: chunking, parsers, RRF, retriever + tenant isolation, citations, refusal, security, validation, LLM provider selection, eval runner | 63 passed |
| `make test` | + 18 API integration tests against real Postgres/pgvector (auth, CSRF, RBAC, access levels, tenant isolation, streaming chat, refusal, validation, ops endpoints). Needs `TEST_DATABASE_URL`; **that database is wiped** | 81 passed |
| `make eval` | 25-question retrieval eval on an in-memory index; fails below `evals/baseline.json` | recall@6 1.00 · section recall 1.00 · MRR 1.00 · refusal 1.00 · false refusals 0.00 · PASSED |
| `make eval-full` | + answer generation with the configured LLM (`JUDGE=1` adds an LLM judge) | Ollama llama3.1:8b: citation hit 1.00 · criteria pass 0.89 · answer p50 0.8 s · PASSED (demo mode: 0.79) |
| `make eval-db` | the same retrieval eval through PostgreSQL (pgvector + full-text) | PASSED |
| `make e2e` | Playwright: sign in → upload → wait for ingestion → ask → citation appears → source drawer | 1 passed |

Read the evaluation numbers with care. The dataset is small and was written by the same person who tuned the system, so perfect retrieval scores here mean "no regressions on known cases", **not** "perfect in production". [docs/evaluation.md](docs/evaluation.md) covers the methodology, its limits and how to extend it.

## Project structure

```
apps/
  api/                FastAPI service (also the domain library used by the worker)
    alembic/          migrations (schema, pgvector HNSW + GIN full-text indexes)
    src/evidencehub/
      routers/        auth, organization, documents, conversations, chat (SSE), retrieval, evaluation, system
      ingestion/      validation, parsers (pdf/docx/md/txt/html), structure-aware chunking, pipeline
      retrieval/      store (pgvector + FTS, in-memory), RRF fusion, cross-encoder rerank, hybrid retriever
      rag/            prompt building, citation validation, answer streaming service
      llm/            provider adapters: ollama, anthropic, extractive (demo)
      evaluation/     dataset loader, metrics, baseline check, CLI
    tests/            unit tests + integration/ (real Postgres)
  worker/             Redis queue consumer, stale-job recovery
  web/                Next.js 16 app (App Router, Tailwind 4, shadcn/ui, TanStack Query)
    e2e/              Playwright test
packages/shared/      TypeScript API types shared by the web app
samples/              sample knowledge base (PDF, DOCX, MD, HTML, TXT) + manifest
evals/                dataset.yaml (25 questions) + baseline.json (CI thresholds)
docs/                 architecture, API, evaluation, threat model, interview talk track
scripts/              sample generation, no-Docker Postgres, Windows task runner
```

## Security and limitations

What is in place: Argon2id hashing, HTTP-only SameSite=Lax session cookies with hashed tokens, a CSRF header requirement, RBAC on every endpoint, organization and access-level filtering inside the retrieval SQL, upload validation (type, size, magic bytes, zip-bomb guards), rate limits, security headers, log redaction, and prompt-injection mitigations (delimited and escaped sources, an untrusted-content rule, server-side citation validation).

Known limitations, deliberately listed:

- **Prompt injection is mitigated, not solved.** A malicious document can still influence wording inside a grounded answer. Citations make that visible; they don't prevent it.
- No SSO, MFA, email verification, password reset or account lockout (only rate limits). No audit log of document access.
- Files are stored unencrypted on local disk (encryption at rest is up to the host). There is no malware scanning of uploads.
- The S3 storage backend is an interface stub.
- The in-memory rate-limit fallback is per process. Use Redis in any multi-process deployment.
- Answers can still be wrong. The UI tells users to check sources for decisions that matter.

The full threat model is in [docs/threat-model.md](docs/threat-model.md).

## Roadmap

- SSO (OIDC/SAML) and SCIM provisioning; document-level ACLs synced from the source system.
- Connectors (Google Drive, Confluence, SharePoint) with incremental sync.
- OCR for scanned PDFs; table-aware chunking.
- Answer feedback (👍/👎) feeding the eval set; per-workspace eval dashboards over time.
- S3 storage backend with KMS encryption; virus scanning on upload.
- Semantic caching for repeated questions.

## What I would change at 10x scale

- **Ingestion:** move from a Redis list to a durable queue with visibility timeouts and dead-lettering (SQS or Redis Streams with consumer groups). Batch embeddings on a GPU embedding service instead of embedding in-process on CPU.
- **Retrieval storage:** keep pgvector while it fits. Partition `chunks` by organization (or give large tenants their own partition) so HNSW indexes stay small and filtered search stays exact. Tune `ef_search` per tenant size. Move to a dedicated vector engine only when measurements say so.
- **Reranking:** run the cross-encoder as a separate, batched, autoscaled service. Cap candidates adaptively from fusion score gaps.
- **Serving:** run several stateless API replicas behind a load balancer (sessions are already in Postgres, rate limits in Redis). Add connection pooling (PgBouncer) and read replicas for retrieval.
- **Quality:** replace the hand-written eval set with sampled real questions plus human labels, track metrics per release, and run online A/B tests on retrieval changes.
- **Cost and latency:** route easy questions to a small model, cache embeddings of frequent queries, use prompt caching for the system prompt, and set per-tenant token budgets.
- **Compliance posture:** audit logging, retention policies, data-residency options and a formal security review, before any claim beyond "built carefully".

---

Interview prep for this project: [docs/interview-talk-track.md](docs/interview-talk-track.md)

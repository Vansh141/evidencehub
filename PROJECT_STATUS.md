# EvidenceHub: project status (read this first)

Last updated: 7 December 2026

This file explains, in plain words, what this project is, what is finished, what is left, and how to run it. If you are an AI assistant picking this project up, read this file, then `README.md`.

---

## Where this project lives

- Code: public GitHub repository **github.com/Vansh141/evidencehub** (owner's personal account). Push only there, never to any other account.
- Commits use GitHub's private "noreply" email, not a personal email.
- Never commit `.env`, uploaded files, the local database or model files (`.gitignore` covers them).
- On this computer, the app's servers listen on `127.0.0.1` (this computer only), never on `0.0.0.0`. (On Render they must listen on `0.0.0.0`, which is fine there.)

---

## 🌐 Live website (Render, free)

- **Live link: https://evidencehub-2goz.onrender.com**. Sign in with a demo button (Admin / Editor / Viewer; password `demo-password-123`).
- It is hosted on the owner's own **Render** account, on the free plan ($0). The setup is the Blueprint named **evidencehub**, defined in `render.yaml`, which creates 3 things:
  - **Website** `evidencehub`, at `https://evidencehub-2goz.onrender.com`. It forwards `/api/...` to the API.
  - **API** `evidencehub-api`, at `https://evidencehub-api.onrender.com`. On start it sets up the database, creates the demo users and loads the sample documents by itself.
  - **Database** `evidencehub-db`, Postgres 16 with pgvector.
- **No AI-written answers online.** The free server (512 MB memory) is too small for an AI model, so the live site uses "demo mode": the best matching sentences, quoted with sources. To get written answers, add an `ANTHROPIC_API_KEY` (paid) on the `evidencehub-api` service and set `LLM_PROVIDER=auto`.
- **Sleeps when unused.** After 15 minutes with no visitors it sleeps. The next visit takes about 1 minute; open the link before showing it to someone.
- **The free database expires on 6 January 2027.** Render deletes it 14 days after that unless it is upgraded. To restart for free: delete the old database in Render and click "Manual sync" on the Blueprint, and a new one is created and filled again automatically.
- **Updates:** a `git push` to `main` does not redeploy by itself (the repo was added by its public URL). In Render, open each service and click **Manual Deploy → Deploy latest commit**.
- Checked on 7 Dec 2026: sign-in, documents, streamed answers with citations, and the full browser test (upload → ask → citation) all passed on the live site.

---

## What is this project?

**EvidenceHub** is a website where employees ask questions about company documents (policies, handbooks, guides) and get answers that **show their proof**. Each answer has small numbered buttons, and clicking one shows the exact document, page and sentence it came from.

If the documents don't contain the answer, it says **"I could not find this in the available documents"** instead of making something up.

It was built as a **portfolio / interview project**. It runs for free on this computer: no paid AI is required.

**AI model:** Ollama is installed (7 Dec 2026) with the **llama3.1:8b** model, running on the RTX 3060 graphics card, on this computer only. The setting is in `.env` (`OLLAMA_MODEL=llama3.1:8b`; that file is git-ignored). Ollama starts automatically with Windows (tray icon). If Ollama is closed, the app falls back to "demo mode" (quoted sentences) on its own.

---

## How to open it

**Easiest (one command):**

```powershell
cd "D:\AI PROJECTS"
./scripts/start-local.ps1
```

This starts the database, opens two windows (API and website), and opens the app in your browser. **Close those two windows to stop the app.** (Tested on 7 Dec 2026.)

**Note:** the first question after a restart can take up to about a minute, while Ollama loads the model onto the graphics card. After that, answers take about 1 second. Ollama unloads the model after about 5 minutes of no use, and the next question reloads it (faster the second time).

- Website: **http://localhost:3100** (port 3000 is used by another project on this PC)
- API docs: http://localhost:8000/docs

**Demo logins** (password for all: `demo-password-123`, local testing only):

| Email | What it is for |
| --- | --- |
| `admin@example.com` | Full access: debugger, members, evaluation |
| `editor@example.com` | Can upload and delete documents |
| `viewer@example.com` | Can only ask questions |
| `outsider@example.com` | A different company; proves it can't see the first company's data |

Questions to try: *"How many PTO days do I get?"*, *"What is the hotel cap in a high-cost city?"* (two documents disagree), *"What is the dental insurance deductible?"* (not in the documents, so it is refused).

---

## ✅ What is done

**Website pages**
- Sign in / sign up / sign out
- **Workspace:** overview with counts and recent documents
- **Chat:** streaming answers, citation buttons, source drawer, refusals, chat history
- **Documents:** upload (PDF, Word, Markdown, TXT, HTML), search, filter, delete, re-process, access level per document
- **Evaluation:** run a 25-question quality test and see the scores
- **Settings:** profile, team members (add, change role, remove), system info
- **Debug retrieval** button (admins): shows how each answer was found, with scores and timings

**Behind the scenes**
- Several companies in one app, kept fully separate (tested)
- Roles: admin, editor, viewer (tested)
- Smart search: meaning-based + keyword search, merged, then re-ranked by a small local AI model
- Refuses when evidence is weak, without calling the AI
- Answers' citations are checked so fake ones are removed
- Security basics: strong password hashing, secure cookies, CSRF protection, rate limits, file checks, hidden secrets in logs
- Health and monitoring pages: `/health`, `/ready`, `/metrics`

**Quality checks (all passing on 7 Dec 2026, locally and on GitHub Actions: Python, Evaluation, Web and E2E jobs all green on the first run)**
- 81 backend tests (63 unit + 18 with a real database)
- 1 browser test that clicks through: sign in → upload → wait → ask → citation appears
- Code style and type checks: Python (ruff, mypy strict) and website (ESLint, TypeScript)
- Quality test: search found the right source for 100% of questions, refused 4/4 unanswerable questions, and wrongly refused 0
- With the real AI model (llama3.1:8b): answers cited the right document 100% of the time and contained the expected facts in **17 of 19** answerable questions (89%). The 2 misses were model mistakes: f08 said "10 minutes" instead of 15, and m04 wrongly said part of the question wasn't covered

**Documents written** (in `docs/`)
- `architecture.md`: how it works inside
- `api.md`: every API endpoint
- `evaluation.md`: how quality is measured, with honest limits
- `threat-model.md`: security risks and what's done about them
- `interview-talk-track.md`: how to explain this project in an interview (30-second and 2-minute versions + 5 Q&As)
- `README.md`: full guide with screenshots (`docs/screenshots/`)

**Bugs found and fixed during testing**
- Viewers could see titles of admin-only documents on the Workspace page → fixed + tested
- Comma-separated settings in `.env` crashed the API → fixed + tested
- Answers sometimes took 3+ seconds on Windows (Ollama check) → fixed (now ~0.1 s) + tested
- The website was reachable from other devices on Wi-Fi → now this computer only

---

## ⏳ What is left (can be done later; nothing here blocks using the app)

| Item | Why it's not done | How to do it |
| --- | --- | --- |
| AI-written answers on the live site | Free Render plan is too small for a local model | Add `ANTHROPIC_API_KEY` on the Render `evidencehub-api` service (paid; ask the owner first) |
| Better answer accuracy | llama3.1:8b gets 17/19; it sometimes mixes up similar facts and doesn't always point out when two documents disagree | Try a bigger model (e.g. `ollama pull qwen2.5:14b`, set `OLLAMA_MODEL` in `.env`), or set `ANTHROPIC_API_KEY` in `.env` (paid; questions and document passages are then sent to Anthropic, so ask the owner first). Re-test with `./scripts/tasks.ps1 eval-full` |
| **Docker setup not tested** | Docker isn't installed on this PC | Install Docker Desktop, run `docker compose up --build`, fix anything that breaks. Files: `docker-compose.yml`, `apps/api/Dockerfile`, `apps/web/Dockerfile` |
| **`make` commands not tested** | `make` isn't installed on Windows | Use `./scripts/tasks.ps1 <name>` instead (same names; tested) |
| Confirm before removing a team member | Small extra; removal can be undone by re-adding | Add a confirm dialog in `apps/web/src/app/(app)/settings/page.tsx` |
| No LICENSE file | Owner hasn't chosen one | Add one (e.g. MIT) if others should be allowed to reuse the code |
| Ideas for later | Not required | Password reset/MFA, OCR for scanned PDFs, Google Drive/Confluence import, thumbs-up/down feedback (see README "Roadmap") |

---

## Where things are

```
apps/api/        Backend (Python, FastAPI): login, documents, search, chat, evaluation
apps/worker/     Background document processor (used with Redis/Docker)
apps/web/        Website (Next.js + React)
packages/shared/ Shared TypeScript types
samples/         5 example company documents used for demos and tests
evals/           25 test questions + minimum quality scores
docs/            Explanations, API docs, security, interview notes, screenshots
scripts/         start-local.ps1 (start app), tasks.ps1 (all commands), helpers
.env.example     Every setting explained (copy to .env to change settings)
```

Local-only data (not saved in git): `.venv/` (Python packages), `node_modules/`, `.cache/models/` (AI model files, ~200 MB), `.local/pgdata/` (the database), `storage/` (uploaded files), `reports/` (test reports).

---

## Useful commands (PowerShell, from `D:\AI PROJECTS`)

| Command | What it does |
| --- | --- |
| `./scripts/start-local.ps1` | Start everything and open the app |
| `./scripts/tasks.ps1 test` | Run all backend tests (needs the database running) |
| `./scripts/tasks.ps1 eval` | Run the 25-question quality test |
| `./scripts/tasks.ps1 lint` / `typecheck` | Code checks |
| `npm run e2e` | Browser test (set `$env:E2E_PORT=3100` first if the app is running on 3100) |
| `./scripts/tasks.ps1 help` | List every command |

Database notes: the app uses a local PostgreSQL started by `scripts/dev_postgres.py` (data in `.local/pgdata`). Running tests needs `TEST_DATABASE_URL` set to the `evidencehub_test` database that script prints. **That test database is wiped on every test run.**

---

## History (git commits)

```
git log --oneline
```

All work is on branch `main`, pushed to `origin` = github.com/Vansh141/evidencehub.

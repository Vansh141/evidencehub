# Interview talk track: EvidenceHub

## 30-second version

> EvidenceHub is a multi-tenant knowledge copilot. Employees ask questions and get answers grounded in company documents, with citations down to the page and section and the exact quoted passage. When the documents don't cover a question, it refuses instead of guessing. Under the hood it's hybrid retrieval in Postgres (pgvector plus full-text search), merged with reciprocal rank fusion and reranked by a cross-encoder. That rerank score also drives an evidence gate that decides when to refuse. It runs entirely locally for free, has an admin debugger that shows every retrieval score, and has an evaluation suite that fails CI when retrieval or refusals regress.

## 2-minute walkthrough

1. **Problem (15 s).** Internal policies are scattered across PDFs, Word docs and wikis. A plain chatbot over them is risky: it hallucinates confidently, and nobody can check it. I wanted every answer to be checkable and every gap admitted.
2. **Ingestion (25 s).** Uploads are validated (type, size, magic bytes, zip-bomb limits), deduplicated by hash and queued in Redis. A worker parses five formats into blocks that keep page and heading context. It strips PDF running headers and chunks so that a chunk never crosses a heading or page. That's what makes a citation like "Employee Handbook, p.2, Paid Time Off" precise. Chunks are embedded locally with bge-small.
3. **Retrieval (30 s).** A question goes to two searches: pgvector cosine for meaning, and Postgres full-text for exact tokens like "SEV1" or "$5,000". Both are filtered by tenant and document access level inside the SQL. Reciprocal rank fusion merges them without score calibration. Then a cross-encoder rescores the top 20 by reading question and passage together. Compound questions are split, so each half finds its evidence.
4. **Grounding (25 s).** If the best rerank score is below a threshold I tuned on the eval set, we refuse without calling the LLM. Otherwise the model gets numbered, escaped sources, rules to cite everything and to treat sources as untrusted, and it streams over SSE. Server-side, I strip citations to sources it never saw, attach the best-matching sentence as the snippet, and label the answer grounded, refused or unverified.
5. **Proving it (25 s).** A 25-question eval covers factual, multi-hop, ambiguous, unsupported and conflicting questions, including a deliberately outdated FAQ that contradicts the current policy. It reports recall@k, section recall, MRR and refusal rates, and a baseline file fails CI on regressions. There are 81 Python tests, including tenant-isolation tests against real Postgres, plus a Playwright test of the whole upload-to-citation flow.

## Five likely questions

**1. Why not just use a vector database and embeddings?**
Embeddings blur exact tokens: incident levels, dollar amounts, product codes. Those are exactly what policy questions hinge on. Full-text search catches them. Keeping both in Postgres also means one transaction deletes a document and its vectors, and tenant filters live in the same SQL as the search. I'd only add a dedicated vector store when measurements show pgvector can't keep up, and partitioning by tenant would come first.

**2. How do you know when to refuse?**
Cosine similarity is a poor "is this answered?" signal, because related-but-unhelpful passages score high. The cross-encoder score separates them much better. On my eval set the closest unsupported question scored −3.3 and the weakest answerable one +1.9, so I set the gate at −2.0. It's tuned on a small self-written set with no held-out split, which I'm explicit about. The next step is labelling real user questions. I also found a bug through the eval: a compound question was being refused because neither half dominated, which led to per-sub-question reranking.

**3. How do you handle prompt injection from documents?**
Mitigate, not solve. Sources are wrapped in delimited tags with tag-like text escaped. The system prompt says they're data, not instructions. The model has no tools or secrets, so the blast radius is the answer text. Server-side citation validation means a manipulated answer still has to point at real passages the user can open. What I'd add next: injection detection at ingest and per-claim entailment checks.

**4. How is multi-tenancy enforced?**
The active organization comes from the server-side session, never the request. Every query filters on it, including inside the retrieval SQL, along with document status and the caller's allowed access levels. Other tenants' IDs return 404, so their existence isn't leaked. I have integration tests where an outsider tries to list, fetch, read chunks of, and retrieve another org's documents. With more time I'd add Postgres row-level security as defence in depth.

**5. What breaks first at scale, and what would you change?**
CPU-bound embedding and reranking in the API and worker processes, and HNSW indexes shared across tenants. I'd move embedding and reranking to batched GPU services, partition chunks by tenant, swap the Redis list for a queue with visibility timeouts and dead-lettering, and run stateless API replicas (sessions are already in Postgres, rate limits in Redis). On quality: real-question eval sets, per-release metric tracking and A/B tests on retrieval changes.

## Demo script (3 minutes)

1. Sign in as `admin@example.com`. Workspace page: 5 documents, demo-mode banner (or a live model).
2. Ask *"How many PTO days do I get, and how many can I carry over?"* Click a citation chip to show page 2 and the highlighted passage.
3. Ask *"What's the hotel cap in a high-cost city?"* Show both sources: the conflict between the 2025 policy and the 2023 FAQ.
4. Ask *"What is the dental insurance deductible?"* It refuses. Open **Debug retrieval** to show the gate decision and the scores.
5. Documents: upload a file, watch it go Queued → Processing → Ready, then ask about it.
6. Sign in as `outsider@example.com` (Globex) and show that none of Brightpath's documents are visible.
7. Evaluation page: run it and walk through the metrics and the baseline.

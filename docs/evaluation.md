# Evaluation

The evaluation suite answers one question on every change: **did retrieval, refusals or citations get worse?**

## Dataset

`evals/dataset.yaml` has 25 questions over the sample knowledge base in `samples/`:

| Category | Count | What it tests | Example |
| --- | --- | --- | --- |
| factual | 12 | One fact, one location | "What is the minimum password length?" |
| multi_hop | 4 | Two facts, often from different documents | "For a business trip to London, what is my hotel cap and daily meal allowance?" |
| ambiguous | 2 | Under-specified questions; reported, not gated | "What is the limit?" |
| unsupported | 4 | The answer is not in the documents → must refuse | "What is the deductible on the company dental insurance plan?" |
| conflicting | 3 | The 2025 policy and the 2023 FAQ disagree → both should be surfaced | "What is the hotel cap per night in standard cities?" |

Each answerable question lists `expected_sources` (document title plus page and/or section). It also lists `must_include` strings for answer checks, where `a|b` accepts either alternative.

The sample knowledge base covers five formats on purpose (PDF with a running header, DOCX with a table, Markdown, HTML and TXT), so parsing problems show up as retrieval failures.

## Metrics

| Metric | Definition |
| --- | --- |
| `recall_at_k` | Share of expected source *documents* present in the top-k chunks, averaged over answerable questions |
| `section_recall_at_k` | The same, but the chunk must also match the expected page or section |
| `hit_rate_at_k` | Share of answerable questions with at least one expected source in the top k |
| `mrr` | Mean reciprocal rank of the first correct chunk |
| `unsupported_refusal_rate` | Share of unsupported questions where the evidence gate refused |
| `false_refusal_rate` | Share of answerable questions that were refused (lower is better) |
| `retrieval_latency_ms` | p50 / p95 per question, including reranking |
| `citation_hit_rate` *(full mode)* | Share of answered questions whose citations include an expected source |
| `criteria_pass_rate` *(full mode)* | Share of answers containing every `must_include` item |
| `answer_refusal_rate` *(full mode)* | Share of unsupported questions whose final answer is the refusal |
| `judge_score` *(full mode, `--judge`)* | Mean 1–5 score from the configured LLM grading the answer against the criteria |

## Commands

```bash
make eval        # retrieval mode, in-memory index (pgvector-free), real embedding + reranker models
make eval-full   # + answer generation with the configured LLM; JUDGE=1 adds the LLM judge
make eval-db     # retrieval through PostgreSQL (pgvector + full-text) in an isolated "evaluation-sandbox" org
python -m evidencehub.evaluation --help     # --k, --dataset, --output, --store, --mode, --judge, --check-baseline
```

Reports are written to `reports/*.json` (summary plus per-question detail: top chunks, scores, the gate reason and the answer). Admins can also run a retrieval evaluation from the **Evaluation** page against their workspace's own documents.

## Regression gate

`evals/baseline.json` holds minimum and maximum thresholds. `--check-baseline` exits non-zero if any metric is out of bounds. CI runs the in-memory full-mode eval and the PostgreSQL retrieval eval on every pull request.

```json
{ "min": { "recall_at_k": 0.9, "section_recall_at_k": 0.85, "hit_rate_at_k": 0.95, "mrr": 0.8,
           "unsupported_refusal_rate": 0.75 },
  "max": { "false_refusal_rate": 0.1 } }
```

The thresholds sit below the current scores on purpose, so model-download nondeterminism or a harmless reordering doesn't fail CI, while a real regression does. Change them deliberately and attach the report to the PR.

## Latest results (development machine, CPU)

Retrieval (k = 6, `bge-small-en-v1.5` + `ms-marco-MiniLM-L-6-v2`), identical for the in-memory and PostgreSQL stores:

| Metric | Value |
| --- | --- |
| recall@6 / section recall@6 / hit rate / MRR | 1.00 / 1.00 / 1.00 / 1.00 |
| unsupported refusal rate | 1.00 (4/4) |
| false refusal rate | 0.00 (0/19) |
| retrieval latency p50 / p95 | ~80 ms / ~210 ms |

Full mode with the **extractive demo provider** (no LLM): citation hit rate 1.00, answer refusal rate 1.00, criteria pass rate **0.79** (15/19). The four misses (f02, f08, f12, m04) had the right passages retrieved and cited. The demo provider quoted neighbouring sentences instead of the one with the answer, which is exactly what a real LLM fixes. With **Ollama `llama3.1:8b`** (local, RTX 3060): citation hit rate 1.00, answer refusal rate 1.00, criteria pass rate **0.89** (17/19), answer latency p50 0.8 s / p95 1.9 s once the model is loaded. The two misses are model errors: f08 answered "10 minutes" (the on-call escalation rule) instead of the 15-minute SEV1 acknowledgement, and m04 wrongly claimed part of a compound question wasn't covered. Numbers depend on the model; re-run `make eval-full` after changing it.

### Choosing the evidence-gate threshold

Best cross-encoder score per question:

| Group | Scores |
| --- | --- |
| Answerable (19) | weakest +1.87 (f03), then +3.90 (m01); most are +5 to +10 |
| Ambiguous | −0.68 (a01: answered), −2.39 (a02: refused) |
| Unsupported (4) | −3.31 (u02, the closest), then about −10.8 to −11.3 |

The threshold `EVIDENCE_MIN_RERANK_SCORE = −2.0` sits between the closest unsupported question and the weakest answerable one, with margin on both sides. Compound questions are reranked per sub-question (max score). Before that change, m04 scored −2.52 and was wrongly refused.

## Limitations, honestly

- **Small and self-authored.** 25 questions written by the same person who built and tuned the system. Perfect retrieval scores mean "no regressions on known cases", not production quality. The threshold above was tuned on this same set, with no held-out split.
- **Document-level labels.** Recall uses document plus page/section matches, not human-judged passage relevance.
- **String criteria** (`must_include`) are crude: they miss paraphrases and can't judge reasoning. The optional LLM judge helps but inherits the judge model's biases.
- **Conflicting questions** are scored on retrieval (both sources found). Whether the answer *explains* the conflict is checked only through `must_include` and the judge.

## Extending it

1. Add documents under `samples/` and list them in `samples/manifest.yaml`.
2. Add questions to `evals/dataset.yaml` (copy an existing entry; give it `expected_sources`, `answer_criteria` and `must_include`, or `expect_refusal: true`).
3. Run `make eval` and inspect `reports/eval-latest.json` for misses. Update `evals/baseline.json` only with a reason.
4. Best next step: sample real user questions (with consent), label them, and keep a held-out split for threshold tuning.

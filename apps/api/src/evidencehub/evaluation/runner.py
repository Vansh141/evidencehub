"""Evaluation metrics for retrieval and (optionally) generated answers.

Retrieval metrics (no LLM needed):
  recall_at_k          mean fraction of expected source documents found in the top-k chunks
  section_recall_at_k  same, but the chunk must also match the expected page/section
  hit_rate_at_k        fraction of answerable questions with >= 1 expected document in top-k
  mrr                  mean reciprocal rank of the first chunk from an expected document
  unsupported_refusal_rate  unsupported questions stopped by the evidence gate
  false_refusal_rate   answerable questions wrongly stopped by the evidence gate

Answer metrics (mode=full, needs an LLM provider; the extractive demo provider works too):
  citation_hit_rate    answerable questions whose answer cites >= 1 expected document
  criteria_pass_rate   answers containing every `must_include` string
  answer_refusal_rate  unsupported questions answered with the refusal message
  judge_score          optional 1-5 LLM-as-judge score against `answer_criteria`
"""

from __future__ import annotations

import json
import re
import statistics
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evidencehub.config import REPO_ROOT
from evidencehub.evaluation.dataset import EvalDataset, EvalQuestion, ExpectedSource
from evidencehub.llm.base import LLMProvider, LLMRequest
from evidencehub.rag.service import answer_once
from evidencehub.retrieval.retriever import HybridRetriever
from evidencehub.retrieval.types import AccessScope, ChunkRecord

DEFAULT_BASELINE = REPO_ROOT / "evals" / "baseline.json"


class TitleResolver:
    """Map expected document titles (case-insensitive) to document ids."""

    def __init__(self, titles_to_ids: dict[str, uuid.UUID]) -> None:
        self._map = {t.strip().lower(): i for t, i in titles_to_ids.items()}

    def doc_id(self, title: str) -> uuid.UUID | None:
        return self._map.get(title.strip().lower())


def doc_matches(expected: ExpectedSource, chunk: ChunkRecord, resolver: TitleResolver) -> bool:
    return resolver.doc_id(expected.document) == chunk.document_id


def location_matches(expected: ExpectedSource, chunk: ChunkRecord, resolver: TitleResolver) -> bool:
    if not doc_matches(expected, chunk, resolver):
        return False
    if expected.page is not None and chunk.page_number != expected.page:
        return False
    return not (
        expected.section and expected.section.lower() not in (chunk.section_heading or "").lower()
    )


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[idx]


def _mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 4) if values else None


@dataclass
class EvalReport:
    summary: dict[str, Any]
    results: list[dict[str, Any]] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps({"summary": self.summary, "results": self.results}, indent=2, default=str)


def evaluate_retrieval(
    dataset: EvalDataset,
    retriever: HybridRetriever,
    scope: AccessScope,
    resolver: TitleResolver,
    k: int | None = None,
) -> EvalReport:
    k = k or retriever.config.final_k
    results: list[dict[str, Any]] = []
    for q in dataset.questions:
        start = time.perf_counter()
        r = retriever.retrieve(q.question, scope, final_k=k)
        latency_ms = (time.perf_counter() - start) * 1000
        top = [c.chunk for c in r.candidates[:k]]

        row: dict[str, Any] = {
            "id": q.id,
            "category": q.category,
            "question": q.question,
            "latency_ms": round(latency_ms, 1),
            "evidence_sufficient": r.evidence_sufficient,
            "evidence_reason": r.evidence_reason,
            "top_chunks": [
                {
                    "document": c.document_title,
                    "page": c.page_number,
                    "section": c.section_heading,
                    "score": round(cand.relevance, 4),
                }
                for c, cand in zip(top, r.candidates[:k], strict=False)
            ],
        }
        if q.answerable:
            doc_found = [any(doc_matches(e, c, resolver) for c in top) for e in q.expected_sources]
            loc_found = [
                any(location_matches(e, c, resolver) for c in top) for e in q.expected_sources
            ]
            first_rank = next(
                (
                    i
                    for i, c in enumerate(top, 1)
                    if any(doc_matches(e, c, resolver) for e in q.expected_sources)
                ),
                None,
            )
            row.update(
                recall=sum(doc_found) / len(doc_found),
                section_recall=sum(loc_found) / len(loc_found),
                hit=any(doc_found),
                reciprocal_rank=1 / first_rank if first_rank else 0.0,
                false_refusal=not r.evidence_sufficient,
                missing=[
                    e.model_dump()
                    for e, f in zip(q.expected_sources, loc_found, strict=True)
                    if not f
                ],
            )
        if q.expect_refusal:
            row["correct_refusal"] = not r.evidence_sufficient
        results.append(row)

    return EvalReport(summary=summarize(results, k), results=results)


def summarize(results: list[dict[str, Any]], k: int) -> dict[str, Any]:
    answerable = [r for r in results if "recall" in r]
    unsupported = [r for r in results if "correct_refusal" in r]
    latencies = [r["latency_ms"] for r in results]
    by_category: dict[str, int] = {}
    for r in results:
        by_category[r["category"]] = by_category.get(r["category"], 0) + 1
    summary: dict[str, Any] = {
        "k": k,
        "questions": len(results),
        "by_category": by_category,
        "recall_at_k": _mean([r["recall"] for r in answerable]),
        "section_recall_at_k": _mean([r["section_recall"] for r in answerable]),
        "hit_rate_at_k": _mean([1.0 if r["hit"] else 0.0 for r in answerable]),
        "mrr": _mean([r["reciprocal_rank"] for r in answerable]),
        "unsupported_refusal_rate": _mean(
            [1.0 if r["correct_refusal"] else 0.0 for r in unsupported]
        ),
        "false_refusal_rate": _mean([1.0 if r["false_refusal"] else 0.0 for r in answerable]),
        "retrieval_latency_ms": {
            "p50": round(_pct(latencies, 0.5), 1),
            "p95": round(_pct(latencies, 0.95), 1),
        },
    }
    answered = [r for r in results if "answer" in r]
    if answered:
        cite = [r for r in answered if "citation_hit" in r]
        crit = [r for r in answered if "criteria_pass" in r]
        refusals = [r for r in answered if "answer_refused_correctly" in r]
        judged = [r["judge_score"] for r in answered if r.get("judge_score") is not None]
        gen_lat = [r["answer_latency_ms"] for r in answered]
        summary.update(
            citation_hit_rate=_mean([1.0 if r["citation_hit"] else 0.0 for r in cite]),
            criteria_pass_rate=_mean([1.0 if r["criteria_pass"] else 0.0 for r in crit]),
            answer_refusal_rate=_mean(
                [1.0 if r["answer_refused_correctly"] else 0.0 for r in refusals]
            ),
            judge_score=_mean(judged),
            answer_latency_ms={
                "p50": round(_pct(gen_lat, 0.5), 1),
                "p95": round(_pct(gen_lat, 0.95), 1),
            },
        )
    return summary


def criteria_pass(answer: str, must_include: list[str]) -> bool:
    lowered = answer.lower()
    return all(
        any(alt.strip().lower() in lowered for alt in requirement.split("|"))
        for requirement in must_include
    )


JUDGE_SYSTEM = (
    "You grade answers from a company-policy assistant. Score 1-5 how well the ANSWER meets "
    "the CRITERIA using only what the answer says (5 = fully correct and complete, 1 = wrong "
    'or unsupported). Respond with JSON only: {"score": <1-5>, "reason": "<one sentence>"}'
)


def judge(llm: LLMProvider, q: EvalQuestion, answer: str) -> tuple[float | None, str]:
    prompt = f"QUESTION: {q.question}\nCRITERIA: {q.answer_criteria}\nANSWER: {answer}"
    try:
        text = "".join(
            llm.stream(
                LLMRequest(
                    system=JUDGE_SYSTEM,
                    question=q.question,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=200,
                    temperature=0.0,
                )
            )
        )
        m = re.search(r"\{.*\}", text, re.DOTALL)
        data = json.loads(m.group(0)) if m else {}
        score = float(data.get("score") or 0)
        return (score if 1 <= score <= 5 else None), str(data.get("reason", ""))[:300]
    except Exception as exc:
        return None, f"judge_failed: {exc.__class__.__name__}"


def evaluate_answers(
    dataset: EvalDataset,
    report: EvalReport,
    retriever: HybridRetriever,
    scope: AccessScope,
    resolver: TitleResolver,
    llm: LLMProvider,
    token_budget: int,
    use_judge: bool = False,
) -> EvalReport:
    rows = {r["id"]: r for r in report.results}
    for q in dataset.questions:
        row = rows[q.id]
        start = time.perf_counter()
        retrieval = retriever.retrieve(q.question, scope)
        answer = answer_once(q.question, retrieval, llm, token_budget)
        row["answer_latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
        row["answer"] = answer.text
        row["grounding"] = answer.grounding
        row["citations"] = [
            {
                "document": c["document_title"],
                "page": c["page_number"],
                "section": c["section_heading"],
            }
            for c in answer.citations
        ]
        if q.answerable:
            cited_docs = {uuid.UUID(c["document_id"]) for c in answer.citations}
            expected_docs = {resolver.doc_id(e.document) for e in q.expected_sources}
            row["citation_hit"] = bool(cited_docs & expected_docs)
            if q.must_include:
                row["criteria_pass"] = criteria_pass(answer.text, q.must_include)
        if q.expect_refusal:
            row["answer_refused_correctly"] = answer.grounding == "refused"
        if use_judge and llm.name != "extractive":
            row["judge_score"], row["judge_reason"] = judge(llm, q, answer.text)
    report.summary = summarize(report.results, report.summary["k"])
    report.summary["provider"] = f"{llm.name}:{llm.model}"
    return report


def load_baseline(path: Path | None = None) -> dict[str, Any]:
    p = path or DEFAULT_BASELINE
    return dict(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else {}


def summary_vs_baseline(summary: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    for metric, minimum in baseline.get("min", {}).items():
        value = summary.get(metric)
        if value is not None and value < minimum:
            failures.append(f"{metric}={value} < min {minimum}")
    for metric, maximum in baseline.get("max", {}).items():
        value = summary.get(metric)
        if value is not None and value > maximum:
            failures.append(f"{metric}={value} > max {maximum}")
    return {
        "passed": not failures,
        "failures": failures,
        "thresholds": {k: v for k, v in baseline.items() if k in ("min", "max")},
    }

"""Evaluation CLI.

python -m evidencehub.evaluation                      # retrieval metrics, in-memory store
python -m evidencehub.evaluation --store postgres     # against the real pgvector store
python -m evidencehub.evaluation --mode full --judge  # + answers, citations, LLM judge
python -m evidencehub.evaluation --check-baseline     # exit 1 on regression (CI)
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

from evidencehub.config import REPO_ROOT, get_settings
from evidencehub.embeddings import get_embedder
from evidencehub.evaluation.dataset import load_dataset
from evidencehub.evaluation.runner import (
    TitleResolver,
    evaluate_answers,
    evaluate_retrieval,
    load_baseline,
    summary_vs_baseline,
)
from evidencehub.models import Role
from evidencehub.retrieval.rerank import get_reranker
from evidencehub.retrieval.retriever import HybridRetriever, RetrievalConfig
from evidencehub.retrieval.types import AccessScope
from evidencehub.samples import build_memory_store, load_manifest

EVAL_ORG_SLUG = "evaluation-sandbox"


def _postgres_setup() -> tuple[HybridRetriever, AccessScope, TitleResolver]:
    from sqlalchemy import select

    from evidencehub.db import get_sessionmaker, session_scope
    from evidencehub.models import Document, Organization
    from evidencehub.retrieval.store import PgChunkStore
    from evidencehub.samples import ingest_samples_into_org

    with session_scope() as db:
        if db.scalar(select(Organization).where(Organization.slug == EVAL_ORG_SLUG)) is None:
            db.add(Organization(slug=EVAL_ORG_SLUG, name="Evaluation Sandbox"))
    print("Ensuring sample documents are ingested into the evaluation sandbox...")
    ingest_samples_into_org(EVAL_ORG_SLUG)
    db = get_sessionmaker()()
    org = db.scalar(select(Organization).where(Organization.slug == EVAL_ORG_SLUG))
    if org is None:
        raise SystemExit("Evaluation sandbox organization is missing.")
    titles = {
        d.title: d.id
        for d in db.scalars(select(Document).where(Document.organization_id == org.id))
    }
    retriever = HybridRetriever(
        PgChunkStore(db),
        get_embedder(),
        get_reranker(),
        RetrievalConfig.from_settings(get_settings()),
    )
    return retriever, AccessScope.for_role(org.id, Role.admin), TitleResolver(titles)


def _memory_setup() -> tuple[HybridRetriever, AccessScope, TitleResolver]:
    org_id = uuid.uuid4()
    store, titles = build_memory_store(load_manifest(), get_embedder(), org_id)
    retriever = HybridRetriever(
        store, get_embedder(), get_reranker(), RetrievalConfig.from_settings(get_settings())
    )
    return retriever, AccessScope.for_role(org_id, Role.admin), TitleResolver(titles)


def _fmt(value: object) -> str:
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the EvidenceHub evaluation suite.")
    parser.add_argument("--store", choices=["memory", "postgres"], default="memory")
    parser.add_argument("--mode", choices=["retrieval", "full"], default="retrieval")
    parser.add_argument("--k", type=int, default=None, help="top-k (default: RETRIEVAL_FINAL_K)")
    parser.add_argument("--judge", action="store_true", help="LLM-as-judge (mode=full)")
    parser.add_argument("--dataset", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "reports" / "eval-latest.json")
    parser.add_argument("--check-baseline", action="store_true")
    args = parser.parse_args(argv)

    dataset = load_dataset(args.dataset)
    print(f"Loaded {len(dataset.questions)} questions. Building retriever ({args.store})...")
    retriever, scope, resolver = _postgres_setup() if args.store == "postgres" else _memory_setup()
    report = evaluate_retrieval(dataset, retriever, scope, resolver, k=args.k)

    if args.mode == "full":
        from evidencehub.llm.factory import get_llm

        llm = get_llm()
        print(f"Generating answers with {llm.name}:{llm.model}...")
        report = evaluate_answers(
            dataset,
            report,
            retriever,
            scope,
            resolver,
            llm,
            get_settings().context_token_budget,
            use_judge=args.judge,
        )

    verdict = summary_vs_baseline(report.summary, load_baseline())
    report.summary["baseline"] = verdict
    report.summary["store"] = args.store
    report.summary["embedder"] = retriever.embedder.name
    report.summary["reranker"] = retriever.reranker.name if retriever.reranker else None

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report.to_json(), encoding="utf-8")

    print("\nPer-question results")
    for r in report.results:
        flags = []
        if "recall" in r:
            flags.append(f"recall={r['recall']:.2f} section={r['section_recall']:.2f}")
            if r["false_refusal"]:
                flags.append("FALSE-REFUSAL")
        if "correct_refusal" in r:
            flags.append("refused" if r["correct_refusal"] else "NOT-REFUSED")
        if "criteria_pass" in r:
            flags.append("criteria=" + ("pass" if r["criteria_pass"] else "FAIL"))
        print(f"  {r['id']:<4} {r['category']:<12} {' '.join(flags):<40} {r['evidence_reason']}")

    print("\nSummary")
    for key, value in report.summary.items():
        if key not in ("baseline", "by_category"):
            print(f"  {key:<26} {_fmt(value)}")
    print(f"\nBaseline check: {'PASSED' if verdict['passed'] else 'FAILED'}")
    for failure in verdict["failures"]:
        print(f"  - {failure}")
    print(f"Report written to {args.output}")

    if args.check_baseline and not verdict["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

import uuid

from evidencehub.embeddings import HashEmbedder
from evidencehub.evaluation.dataset import load_dataset
from evidencehub.evaluation.runner import (
    TitleResolver,
    criteria_pass,
    evaluate_retrieval,
    summary_vs_baseline,
)
from evidencehub.models import Role
from evidencehub.retrieval.retriever import HybridRetriever
from evidencehub.retrieval.types import AccessScope
from evidencehub.samples import build_memory_store, load_manifest


def test_dataset_is_valid_and_covers_all_categories() -> None:
    dataset = load_dataset()
    assert len(dataset.questions) >= 20
    assert {q.category for q in dataset.questions} == {
        "factual",
        "multi_hop",
        "ambiguous",
        "unsupported",
        "conflicting",
    }
    titles = {d.title for d in load_manifest()}
    for q in dataset.questions:
        for source in q.expected_sources:
            assert source.document in titles, f"{q.id}: unknown document {source.document}"


def test_criteria_pass_supports_alternatives() -> None:
    assert criteria_pass("You get 25 days.", ["25"])
    assert criteria_pass("SMS is not permitted.", ["not allowed|not permitted"])
    assert not criteria_pass("You get 20 days.", ["25"])


def test_baseline_comparison() -> None:
    baseline = {"min": {"recall_at_k": 0.9}, "max": {"false_refusal_rate": 0.1}}
    assert summary_vs_baseline({"recall_at_k": 0.95, "false_refusal_rate": 0.0}, baseline)["passed"]
    verdict = summary_vs_baseline({"recall_at_k": 0.5, "false_refusal_rate": 0.5}, baseline)
    assert not verdict["passed"] and len(verdict["failures"]) == 2


def test_retrieval_eval_runs_end_to_end_on_memory_store() -> None:
    """Smoke test with lexical hash embeddings; quality is measured by `make eval`."""
    org = uuid.uuid4()
    embedder = HashEmbedder()
    store, titles = build_memory_store(load_manifest(), embedder, org)
    report = evaluate_retrieval(
        load_dataset(),
        HybridRetriever(store, embedder, None),
        AccessScope.for_role(org, Role.admin),
        TitleResolver(titles),
    )
    assert report.summary["questions"] >= 20
    assert report.summary["recall_at_k"] is not None and report.summary["recall_at_k"] > 0.5

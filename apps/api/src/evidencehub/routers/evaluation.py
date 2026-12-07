"""Run the retrieval evaluation against the active workspace and view past runs."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from evidencehub.db import get_db
from evidencehub.deps import AuthContext, get_auth, require_role
from evidencehub.errors import NotFound
from evidencehub.evaluation.dataset import load_dataset
from evidencehub.evaluation.runner import (
    TitleResolver,
    evaluate_retrieval,
    load_baseline,
    summary_vs_baseline,
)
from evidencehub.models import Document, EvaluationRun, Role
from evidencehub.rag.service import build_retriever
from evidencehub.retrieval.types import AccessScope

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


def _run_out(run: EvaluationRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "created_at": run.created_at.isoformat(),
        "summary": run.summary,
        "results": run.results,
    }


@router.get("/runs")
def list_runs(
    auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    runs = db.scalars(
        select(EvaluationRun)
        .where(EvaluationRun.organization_id == auth.org_id)
        .order_by(EvaluationRun.created_at.desc())
        .limit(20)
    ).all()
    return [
        {"id": str(r.id), "created_at": r.created_at.isoformat(), "summary": r.summary}
        for r in runs
    ]


@router.get("/runs/{run_id}")
def get_run(
    run_id: str, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    run = db.scalar(
        select(EvaluationRun).where(
            EvaluationRun.id == run_id, EvaluationRun.organization_id == auth.org_id
        )
    )
    if run is None:
        raise NotFound("Evaluation run not found.")
    return _run_out(run)


@router.post("/runs", status_code=201)
def run_evaluation(
    auth: AuthContext = Depends(require_role(Role.admin)), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Retrieval-only evaluation of the bundled dataset against this workspace's documents.

    Answer generation is skipped here to keep it fast; use `make eval` for the full run.
    """
    dataset = load_dataset()
    titles = {
        d.title: d.id
        for d in db.scalars(select(Document).where(Document.organization_id == auth.org_id))
    }
    report = evaluate_retrieval(
        dataset,
        build_retriever(db),
        AccessScope.for_role(auth.org_id, auth.role),
        TitleResolver(titles),
    )
    report.summary["baseline"] = summary_vs_baseline(report.summary, load_baseline())
    run = EvaluationRun(
        organization_id=auth.org_id,
        triggered_by_id=auth.user_id,
        summary=report.summary,
        results=report.results,
    )
    db.add(run)
    db.commit()
    return _run_out(run)

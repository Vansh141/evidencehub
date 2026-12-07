"""Retrieval-only search: useful for debugging and evaluation without an LLM."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from evidencehub.db import get_db
from evidencehub.deps import AuthContext, require_role
from evidencehub.models import Role
from evidencehub.rag.service import build_retriever
from evidencehub.retrieval.types import AccessScope
from evidencehub.schemas import SearchIn

router = APIRouter(prefix="/retrieval", tags=["retrieval"])


@router.post("/search")
def search(
    payload: SearchIn,
    auth: AuthContext = Depends(require_role(Role.editor)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = build_retriever(db).retrieve(
        payload.query, AccessScope.for_role(auth.org_id, auth.role), final_k=payload.k
    )
    return result.to_debug()

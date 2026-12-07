"""Evaluation dataset schema and loader."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from evidencehub.config import REPO_ROOT

DEFAULT_DATASET = REPO_ROOT / "evals" / "dataset.yaml"

Category = Literal["factual", "multi_hop", "ambiguous", "unsupported", "conflicting"]


class ExpectedSource(BaseModel):
    document: str
    page: int | None = None
    section: str | None = None


class EvalQuestion(BaseModel):
    id: str
    category: Category
    question: str
    expected_sources: list[ExpectedSource] = Field(default_factory=list)
    answer_criteria: str = ""
    must_include: list[str] = Field(default_factory=list)
    expect_refusal: bool = False

    @property
    def answerable(self) -> bool:
        return bool(self.expected_sources) and not self.expect_refusal


class EvalDataset(BaseModel):
    version: int = 1
    questions: list[EvalQuestion]


def load_dataset(path: Path | None = None) -> EvalDataset:
    raw = yaml.safe_load((path or DEFAULT_DATASET).read_text(encoding="utf-8"))
    dataset = EvalDataset.model_validate(raw)
    ids = [q.id for q in dataset.questions]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate question ids in evaluation dataset")
    return dataset

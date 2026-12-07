from __future__ import annotations

import pytest

from evidencehub.retrieval.fusion import reciprocal_rank_fusion


def test_rrf_scores_match_formula() -> None:
    fused = dict(reciprocal_rank_fusion([["a", "b"], ["b", "c"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["c"] == pytest.approx(1 / 62)


def test_item_in_both_lists_beats_single_list_top_hit() -> None:
    order = [item for item, _ in reciprocal_rank_fusion([["x", "both"], ["y", "both"]])]
    assert order[0] == "both"


def test_ties_are_broken_by_first_appearance() -> None:
    order = [item for item, _ in reciprocal_rank_fusion([["a"], ["b"]])]
    assert order == ["a", "b"]


def test_empty_and_invalid_inputs() -> None:
    assert reciprocal_rank_fusion([[], []]) == []
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([["a"]], k=0)

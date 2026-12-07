"""Reciprocal Rank Fusion (Cormack et al., 2009).

RRF merges ranked lists without needing comparable scores: a cosine similarity and a
ts_rank_cd value live on different scales, but their *ranks* are comparable.

    score(d) = sum over lists L containing d of 1 / (k + rank_L(d))

k = 60 is the value from the original paper; it damps the advantage of the very top ranks.
"""

from __future__ import annotations

from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion[K: Hashable](
    rankings: Sequence[Sequence[K]], k: int = 60
) -> list[tuple[K, float]]:
    """Fuse ranked lists of ids (best first). Returns (id, score) sorted best first.

    Ties are broken by first appearance across the input lists, which keeps the output
    deterministic.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    scores: dict[K, float] = {}
    first_seen: dict[K, int] = {}
    order = 0
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
            if item not in first_seen:
                first_seen[item] = order
                order += 1
    return sorted(scores.items(), key=lambda kv: (-kv[1], first_seen[kv[0]]))

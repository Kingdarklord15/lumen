"""Two small ranking helpers shared by passage search and figure search."""
from __future__ import annotations

from typing import Hashable, Sequence

import numpy as np

RRF_K = 60


def top(scores: np.ndarray, k: int, allowed: np.ndarray | None = None, above: float = -np.inf) -> list[int]:
    """Positions of the `k` best scores, best first.

    allowed: True/False per item. Items marked False are ignored, so the k results all come from the allowed ones.
    above:   only keep scores greater than this."""
    keep = scores > above
    if allowed is not None:
        keep &= allowed
    positions = np.flatnonzero(keep)
    best_first = np.argsort(-scores[positions], kind="stable")
    return positions[best_first[:k]].tolist()


def rrf(rankings: Sequence[Sequence[Hashable]], k: int = RRF_K) -> dict:
    """Reciprocal Rank Fusion: merge several rankings into one score per item.
    Being near the top of a list earns more, and being in several lists adds up."""
    fused: dict = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            fused[item] = fused.get(item, 0.0) + 1.0 / (k + rank + 1)
    return fused

"""Second-stage reranking of retrieved passages.

Hybrid retrieval (dense + BM25) is good at recall; a cross-encoder reads the query and
each passage together and is much better at precision. Best available first:
fastembed cross-encoder (ONNX) → sentence-transformers CrossEncoder → a lexical
reranker (query-term coverage + phrase proximity) that needs no model at all.

After scoring, a diversity pass keeps one paper from filling every slot."""
from __future__ import annotations

import math
import threading
from typing import Protocol, Sequence

from ..config import settings
from .embedder import tokenize


class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: Sequence[str]) -> list[float]: ...


class LexicalReranker:
    """Coverage of distinct query terms, weighted by rarity, plus a bonus when terms appear close together."""
    name = "lexical"

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        q = list(dict.fromkeys(tokenize(query)))
        if not q:
            return [0.0] * len(passages)
        toks = [tokenize(p) for p in passages]
        n = len(passages) or 1
        df = {t: sum(1 for ts in toks if t in ts) for t in q}
        w = {t: math.log(1 + n / (1 + df[t])) + 0.1 for t in q}
        total = sum(w.values())
        out = []
        for ts in toks:
            present = set(ts)
            cover = sum(w[t] for t in q if t in present) / total
            pos = [i for i, t in enumerate(ts) if t in w]
            # tightest window that holds all matched terms (proximity bonus)
            prox = 0.0
            matched = {t for t in q if t in present}
            if len(matched) > 1 and pos:
                best = len(ts)
                last: dict[str, int] = {}
                for i, t in enumerate(ts):
                    if t in matched:
                        last[t] = i
                        if len(last) == len(matched):
                            best = min(best, i - min(last.values()) + 1)
                prox = len(matched) / best if best else 0.0
            out.append(cover + 0.3 * prox)
        return out


class FastEmbedCrossEncoder:
    def __init__(self) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder  # type: ignore

        self.model = TextCrossEncoder(settings.rerank_model)
        self.name = f"cross-encoder:{settings.rerank_model}"

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [float(s) for s in self.model.rerank(query, list(passages), batch_size=16)] if passages else []


class STCrossEncoder:
    def __init__(self) -> None:
        from sentence_transformers import CrossEncoder  # type: ignore

        self.model = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        self.name = "cross-encoder:ms-marco-MiniLM-L-6-v2"

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        return [float(s) for s in self.model.predict([(query, p) for p in passages])] if passages else []


_reranker: Reranker | None = None
_lock = threading.Lock()


def get_reranker() -> Reranker | None:
    global _reranker
    choice = settings.reranker
    if choice == "none":
        return None
    with _lock:
        if _reranker is None:
            if choice == "lexical":
                _reranker = LexicalReranker()
            else:
                for factory in (FastEmbedCrossEncoder, STCrossEncoder):
                    try:
                        _reranker = factory()
                        break
                    except Exception:
                        continue
                else:
                    if choice == "cross-encoder":
                        raise RuntimeError("no cross-encoder installed (pip install fastembed)")
                    _reranker = LexicalReranker()
        return _reranker


def loaded_name() -> str | None:
    """Name of the reranker, or None while it is still loading."""
    return "none" if settings.reranker == "none" else _reranker.name if _reranker else None


def set_reranker(r: Reranker | None) -> None:
    global _reranker
    _reranker = r


def diversify(items: list, key, max_per_group: int = 3) -> list:
    """Keep order but cap how many items come from the same group (paper)."""
    seen: dict[str, int] = {}
    kept, overflow = [], []
    for it in items:
        g = key(it)
        if seen.get(g, 0) < max_per_group:
            seen[g] = seen.get(g, 0) + 1
            kept.append(it)
        else:
            overflow.append(it)
    return kept + overflow

"""Hybrid search: dense + BM25 for every query variant, fused with Reciprocal Rank
Fusion, then reranked by a cross-encoder and diversified across papers."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from ..db import get_conn, one
from .embedder import embed_query
from .index import get_or_build
from .rerank import diversify, get_reranker

RRF_K = 60
POOL = 60          # candidates per ranking
RERANK_POOL = 30   # candidates the cross-encoder reads


@dataclass
class Hit:
    unit_id: str
    publication_id: str
    title: str
    year: int | None
    doi: str | None
    page: int | None
    section: str
    text: str
    score: float          # final score (rerank score when reranked, else fused RRF)
    dense: float          # cosine similarity (confidence signal for the acquire loop)
    is_fulltext: bool
    rrf: float = 0.0
    rerank: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def rrf(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, uid in enumerate(ranking):
            fused[uid] = fused.get(uid, 0.0) + 1.0 / (k + rank + 1)
    return fused


def _resolve(uid: str) -> dict | None:
    with get_conn() as c:
        if uid.startswith("abs:"):
            p = one(c, "SELECT id, title, year, doi, abstract FROM publications WHERE id=?", (uid[4:],))
            if not p:
                return None
            return {"publication_id": p["id"], "title": p["title"], "year": p["year"], "doi": p["doi"], "page": None,
                    "section": "abstract", "text": p["abstract"] or p["title"], "is_fulltext": False}
        r = one(c, """SELECT ch.publication_id, ch.page, ch.section, ch.text, p.title, p.year, p.doi
                      FROM chunks ch JOIN publications p ON p.id=ch.publication_id WHERE ch.id=?""", (uid,))
        if not r:
            return None
        return {**r, "is_fulltext": True}


def _allowed_units(publication_ids: list[str]) -> set[str]:
    with get_conn() as c:
        ids = {r[0] for r in c.execute(
            f"SELECT id FROM chunks WHERE publication_id IN ({','.join('?' * len(publication_ids))})", publication_ids)}
    return ids | {f"abs:{p}" for p in publication_ids}


def search(wid: str, query: str, k: int = 8, publication_ids: list[str] | None = None,
           extra_queries: list[str] | None = None, rerank: bool = True, max_per_paper: int = 3) -> list[Hit]:
    """`query` is the user's question; `extra_queries` are rewrites that widen recall.
    The reranker always scores against the original question."""
    idx = get_or_build(wid)
    if not idx.ids:
        return []
    allowed = _allowed_units(publication_ids) if publication_ids else None
    queries = [query] + [q for q in (extra_queries or []) if q and q.strip() and q.strip() != query]
    rankings: list[list[str]] = []
    best_dense: dict[str, float] = {}
    for qi, q in enumerate(queries):
        qv = embed_query(q)
        sims = idx.vectors @ qv if len(idx.ids) else np.zeros(0)
        order = np.argsort(-sims)
        dense_rank = [idx.ids[i] for i in order if allowed is None or idx.ids[i] in allowed][:POOL]
        sparse_rank = [u for u, _ in idx.bm25.search(q, k=POOL * 3) if allowed is None or u in allowed][:POOL]
        rankings += [dense_rank, sparse_rank]
        if qi == 0:
            best_dense = dict(zip(idx.ids, sims.tolist()))
    fused = rrf(rankings)
    ranked = sorted(fused.items(), key=lambda x: -x[1])

    hits: list[Hit] = []
    limit = max(k, RERANK_POOL) if rerank else k * 2
    for uid, s in ranked:
        info = _resolve(uid)
        if not info:
            continue
        hits.append(Hit(unit_id=uid, score=round(s, 5), dense=round(best_dense.get(uid, 0.0), 4), rrf=round(s, 5), **info))
        if len(hits) >= limit:
            break

    reranker = get_reranker() if rerank else None
    if reranker and hits:
        scores = reranker.score(query, [f"{h.title}\n{h.text}" for h in hits])
        top_rrf = max(h.rrf for h in hits) or 1.0
        for h, sc in zip(hits, scores):
            h.rerank = round(float(sc), 4)
            # keep the hybrid rank as a small tie-breaker so strong matches aren't thrown away
            h.score = round(float(sc) + 0.1 * h.rrf / top_rrf, 4)
        hits.sort(key=lambda h: -h.score)
    hits = diversify(hits, key=lambda h: h.publication_id, max_per_group=max_per_paper)
    return hits[:k]


def reranker_name() -> str:
    r = get_reranker()
    return r.name if r else "none"

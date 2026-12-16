"""Hybrid search: dense + BM25 for every query variant, fused with Reciprocal Rank
Fusion, then reranked by a cross-encoder and diversified across papers."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from ..db import get_conn, rows
from .embedder import embed_query
from .index import get_or_build
from .ranking import rrf, top
from .rerank import diversify, get_reranker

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


def _details(unit_ids: list[str]) -> dict[str, dict]:
    """Title, page, text etc. for each passage id, fetched in one go."""
    paper_ids = [uid[4:] for uid in unit_ids if uid.startswith("abs:")]
    chunk_ids = [uid for uid in unit_ids if not uid.startswith("abs:")]

    def marks(items: list[str]) -> str:
        return ",".join("?" * len(items))

    found: dict[str, dict] = {}
    with get_conn() as c:
        for p in rows(c, f"SELECT id, title, year, doi, abstract FROM publications WHERE id IN ({marks(paper_ids)})", paper_ids):
            found[f"abs:{p['id']}"] = {
                "publication_id": p["id"], "title": p["title"], "year": p["year"], "doi": p["doi"], "page": None,
                "section": "abstract", "text": p["abstract"] or p["title"], "is_fulltext": False}
        for r in rows(c, f"""SELECT ch.id AS unit_id, ch.publication_id, ch.page, ch.section, ch.text, p.title, p.year, p.doi
                             FROM chunks ch JOIN publications p ON p.id=ch.publication_id
                             WHERE ch.id IN ({marks(chunk_ids)})""", chunk_ids):
            unit_id = r.pop("unit_id")
            found[unit_id] = {**r, "is_fulltext": True}
    return found


def search(wid: str, query: str, k: int = 8, publication_ids: list[str] | None = None,
           extra_queries: list[str] | None = None, rerank: bool = True, max_per_paper: int = 3) -> list[Hit]:
    """`query` is the user's question; `extra_queries` are rewrites that widen recall.
    The reranker always scores against the original question."""
    idx = get_or_build(wid)
    if not idx.ids:
        return []
    allowed = np.isin(idx.papers, publication_ids) if publication_ids else None
    queries = [query] + [q for q in (extra_queries or []) if q and q.strip() and q.strip() != query]

    # 1. Rank every passage twice per query: by meaning and by keywords
    similarity = [idx.vectors @ embed_query(q) for q in queries]
    rankings = []
    for q, sims in zip(queries, similarity):
        rankings.append(top(sims, POOL, allowed))
        rankings.append(top(idx.bm25.scores(q), POOL, allowed, above=0))

    # 2. Merge the rankings and look up the best passages
    ranked = sorted(rrf(rankings).items(), key=lambda x: -x[1])
    limit = max(k, RERANK_POOL) if rerank else k * 2
    ranked = ranked[:limit]
    details = _details([idx.ids[i] for i, _ in ranked])
    hits = [Hit(unit_id=idx.ids[i], score=round(s, 5), dense=round(float(similarity[0][i]), 4), rrf=round(s, 5),
                **details[idx.ids[i]])
            for i, s in ranked if idx.ids[i] in details]

    # 3. Let the reranker read the best ones properly, then spread the results over several papers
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

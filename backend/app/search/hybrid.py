"""Hybrid search: dense (MiniLM) + BM25 fused with Reciprocal Rank Fusion."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from ..db import get_conn, one
from .embedder import get_embedder
from .index import get_or_build

RRF_K = 60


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
    score: float          # fused RRF score
    dense: float          # cosine similarity (confidence signal for the acquire loop)
    is_fulltext: bool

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


def search(wid: str, query: str, k: int = 8, publication_ids: list[str] | None = None) -> list[Hit]:
    idx = get_or_build(wid)
    if not idx.ids:
        return []
    qv = get_embedder().embed([query])[0]
    dense = idx.dense_search(qv, k=60)
    sparse = idx.bm25.search(query, k=60)
    dense_score = dict(zip(idx.ids, (idx.vectors @ qv).tolist()))
    fused = rrf([[u for u, _ in dense], [u for u, _ in sparse]])
    hits: list[Hit] = []
    for uid, s in sorted(fused.items(), key=lambda x: -x[1]):
        info = _resolve(uid)
        if not info:
            continue
        if publication_ids and info["publication_id"] not in publication_ids:
            continue
        hits.append(Hit(unit_id=uid, score=round(s, 5), dense=round(dense_score.get(uid, 0.0), 4), **info))
        if len(hits) >= k:
            break
    return hits

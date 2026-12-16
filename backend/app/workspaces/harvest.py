"""Discovery: find the papers that belong in a workspace, verify them, link them."""
from __future__ import annotations

import logging
from typing import Callable

from ..harvesters import crossref, openalex, semantic_scholar
from ..harvesters.base import Work, merge_works
from ..verification.author_verifier import AuthorVerifier
from . import service
from .rules import VerificationRules

log = logging.getLogger(__name__)
Progress = Callable[[float, str], None]


def _noop(_p: float, _m: str) -> None:
    pass


def _dedupe(works: list[Work]) -> list[Work]:
    by_key: dict[str, Work] = {}
    for w in works:
        key = w.get("doi") or w.get("openalex_id") or (w.get("title", "").lower()[:120])
        if not key:
            continue
        by_key[key] = merge_works(by_key[key], w) if key in by_key else w
    return list(by_key.values())


def harvest_researcher(wid: str, rules: VerificationRules, progress: Progress = _noop, limit: int = 500) -> dict:
    progress(0.05, "Querying OpenAlex")
    works: list[Work] = []
    if rules.author_ids:
        works += openalex.works_by_authors(rules.author_ids, limit=limit)
    else:
        for v in rules.name_variants[:3]:
            works += openalex.works_by_name(v, limit=limit // 2)
    progress(0.4, f"OpenAlex returned {len(works)} works; querying Crossref")
    try:
        works += crossref.works_by_author_name(rules.name_variants[:2], rows=100)
    except Exception as e:  # secondary source; never fatal
        log.warning("crossref failed: %s", e)
    progress(0.6, "Verifying authorship")
    verifier = AuthorVerifier(rules)
    accepted = rejected = new = 0
    candidates = _dedupe(works)
    for i, w in enumerate(candidates):
        v = verifier.verify(w)
        if not v.accepted:
            rejected += 1
            continue
        accepted += 1
        pid = service.upsert_publication(w)
        new += service.link_publication(wid, pid, score=v.score, added_by="harvest")
        if i % 25 == 0:
            progress(0.6 + 0.4 * i / max(1, len(candidates)), f"Verified {i}/{len(candidates)}")
    return {"candidates": len(candidates), "accepted": accepted, "rejected": rejected, "new": new}


def topic_query(ws: dict) -> str:
    seed = ws.get("seed") or {}
    return seed.get("query") or " ".join(seed.get("topics") or []) or ws["name"]


# Similarity floors differ by embedding model: BGE/nomic cosines run much higher than MiniLM/hashing ones
SIM_FLOOR = {"fastembed": 0.63, "ollama": 0.5}


def harvest_topic(wid: str, ws: dict, rules: VerificationRules, progress: Progress = _noop, limit: int = 300) -> dict:
    from ..search.embedder import cosine, embed_query, get_embedder
    from ..search.index import abstract_text, embed_texts

    query = topic_query(ws)
    seed = ws.get("seed") or {}
    progress(0.05, f"Searching OpenAlex for “{query}”")
    works = openalex.search_works(query, limit=limit, from_year=seed.get("from_year"))
    progress(0.4, "Searching Semantic Scholar")
    try:
        works += semantic_scholar.search_papers(query, limit=40)
    except Exception as e:
        log.warning("semantic scholar failed: %s", e)
    candidates = _dedupe(works)
    progress(0.6, f"Scoring {len(candidates)} candidates")
    qv = embed_query(query)
    min_sim = max(rules.min_similarity, SIM_FLOOR.get(get_embedder().name.split(":")[0], 0.0))
    # exactly the text the search index uses, so the index can reuse these vectors
    texts = [abstract_text(w.get("title", ""), w.get("abstract")) for w in candidates]
    vecs = embed_texts(wid, texts, progress=lambda p, _: progress(0.6 + 0.3 * p, f"Scored {round(p * 100)}% of the new papers"))
    terms = [t.lower() for t in (seed.get("topics") or []) + rules.domain_topics]
    negs = [t.lower() for t in rules.negative_terms]
    accepted = new = 0
    for w, v, text in zip(candidates, vecs, texts):
        sim = cosine(qv, v)
        low = text.lower() + " " + " ".join(w.get("concepts") or []).lower()
        if any(n in low for n in negs):
            continue
        keyword = any(t in low for t in terms) if terms else False
        score = round(min(1.0, sim + (0.15 if keyword else 0.0)), 3)
        if score < min_sim:
            continue
        accepted += 1
        pid = service.upsert_publication(w)
        new += service.link_publication(wid, pid, score=score, added_by="harvest")
    return {"candidates": len(candidates), "accepted": accepted, "new": new}


def harvest_lab(wid: str, progress: Progress = _noop) -> dict:
    """A lab merges its members' researcher workspaces."""
    from ..db import get_conn

    with get_conn() as c:
        members = [r[0] for r in c.execute("SELECT researcher_workspace_id FROM members WHERE lab_workspace_id=?", (wid,))]
    new = 0
    for i, mid in enumerate(members):
        progress(i / max(1, len(members)), f"Merging member {i + 1}/{len(members)}")
        for pid in service.workspace_publication_ids(mid):
            new += service.link_publication(wid, pid, added_by="harvest")
    return {"members": len(members), "new": new}


def harvest(wid: str, progress: Progress = _noop) -> dict:
    ws = service.get_workspace(wid)
    rules = VerificationRules.from_dict(ws["rules"])
    if ws["type"] == "researcher":
        return harvest_researcher(wid, rules, progress)
    if ws["type"] == "topic":
        return harvest_topic(wid, ws, rules, progress)
    if ws["type"] == "lab":
        return harvest_lab(wid, progress)
    return {"skipped": f"{ws['type']} workspaces are filled by the user"}


def add_by_doi(wid: str, doi: str, added_by: str = "user") -> str | None:
    w = openalex.work_by_doi(doi)
    for extra in (semantic_scholar.paper_by_doi, crossref.work_by_doi):
        try:
            other = extra(doi)
        except Exception:
            other = None
        if other:
            w = merge_works(w, other) if w else other
    if not w:
        return None
    pid = service.upsert_publication(w)
    service.link_publication(wid, pid, added_by=added_by)
    return pid

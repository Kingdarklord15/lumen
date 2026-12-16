"""ScholarLens profile: timeline, top papers, co-authors and topics for a Researcher workspace."""
from __future__ import annotations

from collections import Counter

from ..verification.author_verifier import names_match
from . import service


def _items(wid: str) -> list[dict]:
    return service.workspace_publications(wid, limit=5000)["items"]


def coauthor_counts(wid: str, items: list[dict] | None = None) -> list[dict]:
    """Most frequent co-authors. Pass `items` when the papers are already loaded."""
    ws = service.get_workspace(wid)
    variants = ws["rules"].get("name_variants") or [ws["name"]]
    ids = set(ws["rules"].get("author_ids") or [])
    counts: Counter = Counter()
    last_year: dict[str, int] = {}
    inst: dict[str, str] = {}
    for p in items if items is not None else _items(wid):
        for a in p.get("authors") or []:
            name = a.get("name") or ""
            if not name or (a.get("openalex_id") in ids) or any(names_match(name, v) for v in variants):
                continue
            counts[name] += 1
            if p.get("year"):
                last_year[name] = max(last_year.get(name, 0), p["year"])
            if a.get("institutions"):
                inst[name] = a["institutions"][0]
    return [{"name": n, "papers": c, "last_year": last_year.get(n), "institution": inst.get(n)}
            for n, c in counts.most_common(50)]


def build_profile(wid: str) -> dict:
    ws = service.get_workspace(wid)
    items = _items(wid)
    years = Counter(p["year"] for p in items if p.get("year"))
    cites_by_year: Counter = Counter()
    topics: Counter = Counter()
    venues: Counter = Counter()
    for p in items:
        if p.get("year"):
            cites_by_year[p["year"]] += p.get("cited_by_count") or 0
        topics.update(p.get("concepts") or [])
        if p.get("venue"):
            venues[p["venue"]] += 1
    cites = sorted((p.get("cited_by_count") or 0 for p in items), reverse=True)
    h_index = sum(1 for i, c in enumerate(cites, 1) if c >= i)
    top = sorted(items, key=lambda p: -(p.get("cited_by_count") or 0))[:10]
    return {
        "workspace": {"id": ws["id"], "name": ws["name"], "type": ws["type"], "description": ws.get("description")},
        "affiliations": ws["rules"].get("affiliations") or [],
        "metrics": {"papers": len(items), "citations": sum(cites), "h_index": h_index,
                    "first_year": min(years) if years else None, "last_year": max(years) if years else None,
                    "fulltext": sum(1 for p in items if p.get("fulltext_state") == "ingested")},
        "timeline": [{"year": y, "papers": years[y], "citations": cites_by_year[y]} for y in sorted(years)],
        "top_papers": [{"id": p["id"], "title": p["title"], "year": p["year"], "venue": p.get("venue"),
                        "cited_by_count": p.get("cited_by_count"), "doi": p.get("doi"),
                        "fulltext_state": p.get("fulltext_state")} for p in top],
        "coauthors": coauthor_counts(wid, items)[:15],
        "topics": [{"name": t, "papers": n} for t, n in topics.most_common(15)],
        "venues": [{"name": v, "papers": n} for v, n in venues.most_common(8)],
    }

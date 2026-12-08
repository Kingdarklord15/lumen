"""OpenAlex harvester. Name variants and author IDs are always arguments,
never constants."""
from __future__ import annotations

from typing import Any, Iterable

from .. import http
from .base import Work, normalize_doi, short_openalex_id

BASE = "https://api.openalex.org"


def _params(extra: dict) -> dict:
    from ..config import settings

    p = dict(extra)
    if settings.contact_email:
        p["mailto"] = settings.contact_email
    if settings.openalex_api_key:
        p["api_key"] = settings.openalex_api_key
    return p


def reconstruct_abstract(inv: dict[str, list[int]] | None) -> str:
    if not inv:
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inv.items():
        positions.extend((i, word) for i in idxs)
    return " ".join(w for _, w in sorted(positions))


def to_work(item: dict[str, Any]) -> Work:
    authors = []
    for a in item.get("authorships") or []:
        insts = a.get("institutions") or []
        authors.append({
            "name": (a.get("author") or {}).get("display_name") or a.get("raw_author_name") or "",
            "openalex_id": short_openalex_id((a.get("author") or {}).get("id")),
            "institutions": [i.get("display_name", "") for i in insts if i.get("display_name")],
            "institution_ids": [short_openalex_id(i.get("id")) for i in insts if i.get("id")],
        })
    oa = item.get("open_access") or {}
    best = item.get("best_oa_location") or {}
    loc = item.get("primary_location") or {}
    concepts = [c.get("display_name") for c in (item.get("topics") or item.get("concepts") or []) if c.get("display_name")]
    pdf = best.get("pdf_url") or oa.get("oa_url") if oa.get("is_oa") else None
    return {
        "doi": normalize_doi(item.get("doi")),
        "openalex_id": short_openalex_id(item.get("id")),
        "s2_id": None,
        "title": item.get("display_name") or item.get("title") or "",
        "abstract": reconstruct_abstract(item.get("abstract_inverted_index")),
        "year": item.get("publication_year"),
        "venue": ((loc.get("source") or {}).get("display_name")) or "",
        "authors": authors,
        "concepts": concepts[:12],
        "cited_by_count": item.get("cited_by_count") or 0,
        "referenced_works": [short_openalex_id(r) for r in item.get("referenced_works") or []],
        "oa_status": oa.get("oa_status") or ("closed" if oa else "unknown"),
        "oa_pdf_url": pdf,
        "source_api": "openalex",
    }


def search_authors(name: str, per_page: int = 10) -> list[dict[str, Any]]:
    """Candidate cards for disambiguation (no photos)."""
    data = http.get_json(f"{BASE}/authors", params=_params({"search": name, "per-page": per_page})) or {}
    out = []
    for a in data.get("results", []):
        insts = a.get("last_known_institutions") or ([a["last_known_institution"]] if a.get("last_known_institution") else [])
        years = sorted(c["year"] for c in a.get("counts_by_year") or [] if c.get("works_count"))
        topics = [t.get("display_name") for t in (a.get("topics") or a.get("x_concepts") or [])][:5]
        out.append({
            "openalex_id": short_openalex_id(a.get("id")),
            "name": a.get("display_name"),
            "alternatives": a.get("display_name_alternatives") or [],
            "institutions": [i.get("display_name") for i in insts if i],
            "institution_ids": [short_openalex_id(i.get("id")) for i in insts if i and i.get("id")],
            "works_count": a.get("works_count", 0),
            "cited_by_count": a.get("cited_by_count", 0),
            "h_index": (a.get("summary_stats") or {}).get("h_index"),
            "years_active": [years[0], years[-1]] if years else None,
            "top_topics": [t for t in topics if t],
        })
    return out


def _paginate(path: str, params: dict, limit: int) -> Iterable[dict]:
    """Cursor paging needs a (free) OpenAlex API key; without one, page=N reaches the first 10,000 results."""
    from ..config import settings

    if not settings.openalex_api_key:
        per = min(200, limit)
        fetched, page = 0, 1
        while fetched < limit and page * per <= 10_000:
            data = http.get_json(f"{BASE}/{path}", params=_params({**params, "per-page": per, "page": page})) or {}
            results = data.get("results", [])
            for r in results:
                yield r
                fetched += 1
                if fetched >= limit:
                    return
            if len(results) < per:
                return
            page += 1
        return
    cursor = "*"
    fetched = 0
    while cursor and fetched < limit:
        data = http.get_json(f"{BASE}/{path}", params=_params({**params, "per-page": min(200, limit), "cursor": cursor})) or {}
        results = data.get("results", [])
        if not results:
            break
        for r in results:
            yield r
            fetched += 1
            if fetched >= limit:
                return
        cursor = (data.get("meta") or {}).get("next_cursor")


def works_by_authors(author_ids: list[str], limit: int = 500) -> list[Work]:
    if not author_ids:
        return []
    flt = "author.id:" + "|".join(author_ids)
    return [to_work(w) for w in _paginate("works", {"filter": flt, "sort": "publication_year:desc"}, limit)]


def works_by_name(name: str, limit: int = 200) -> list[Work]:
    """Fallback when no author IDs are pinned: raw author-name search."""
    return [to_work(w) for w in _paginate("works", {"filter": f"raw_author_name.search:{name}"}, limit)]


def search_works(query: str, limit: int = 50, open_access_only: bool = False, from_year: int | None = None) -> list[Work]:
    filters = []
    if open_access_only:
        filters.append("is_oa:true")
    if from_year:
        filters.append(f"from_publication_date:{from_year}-01-01")
    params: dict[str, Any] = {"search": query}
    if filters:
        params["filter"] = ",".join(filters)
    return [to_work(w) for w in _paginate("works", params, limit)]


def work_by_doi(doi: str) -> Work | None:
    d = normalize_doi(doi)
    if not d:
        return None
    data = http.get_json(f"{BASE}/works/https://doi.org/{d}", params=_params({}))
    return to_work(data) if data else None


def works_by_ids(openalex_ids: list[str]) -> list[Work]:
    out: list[Work] = []
    for i in range(0, len(openalex_ids), 50):
        batch = openalex_ids[i:i + 50]
        data = http.get_json(f"{BASE}/works", params=_params({"filter": "openalex:" + "|".join(batch), "per-page": 50})) or {}
        out.extend(to_work(w) for w in data.get("results", []))
    return out


def search_institutions(name: str) -> list[dict[str, Any]]:
    data = http.get_json(f"{BASE}/institutions", params=_params({"search": name, "per-page": 8})) or {}
    return [{"openalex_id": short_openalex_id(i.get("id")), "name": i.get("display_name"),
             "country": i.get("country_code"), "works_count": i.get("works_count")} for i in data.get("results", [])]

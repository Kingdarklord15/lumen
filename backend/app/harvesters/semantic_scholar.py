"""Semantic Scholar harvester: open-access PDFs, references and author lookup."""
from __future__ import annotations

from typing import Any

from .. import http
from ..config import settings
from .base import Work, normalize_doi

BASE = "https://api.semanticscholar.org/graph/v1"
FIELDS = "title,abstract,year,venue,authors,externalIds,citationCount,openAccessPdf,fieldsOfStudy"


def _headers() -> dict:
    return {"x-api-key": settings.semantic_scholar_api_key} if settings.semantic_scholar_api_key else {}


def to_work(item: dict[str, Any]) -> Work:
    ext = item.get("externalIds") or {}
    pdf = (item.get("openAccessPdf") or {}).get("url") or None
    return {
        "doi": normalize_doi(ext.get("DOI")),
        "openalex_id": None,
        "s2_id": item.get("paperId"),
        "title": item.get("title") or "",
        "abstract": item.get("abstract") or "",
        "year": item.get("year"),
        "venue": item.get("venue") or "",
        "authors": [{"name": a.get("name", ""), "openalex_id": None, "institutions": [], "institution_ids": []}
                    for a in item.get("authors") or []],
        "concepts": item.get("fieldsOfStudy") or [],
        "cited_by_count": item.get("citationCount") or 0,
        "referenced_works": [],
        "oa_status": "green" if pdf else "unknown",
        "oa_pdf_url": pdf,
        "source_api": "semantic_scholar",
    }


def paper_by_doi(doi: str) -> Work | None:
    d = normalize_doi(doi)
    if not d:
        return None
    data = http.get_json(f"{BASE}/paper/DOI:{d}", params={"fields": FIELDS}, headers=_headers())
    return to_work(data) if data else None


def search_papers(query: str, limit: int = 20) -> list[Work]:
    data = http.get_json(f"{BASE}/paper/search", params={"query": query, "limit": limit, "fields": FIELDS},
                         headers=_headers()) or {}
    return [to_work(p) for p in data.get("data", [])]


def papers_by_author_names(name_variants: list[str], limit: int = 100) -> list[Work]:
    out: list[Work] = []
    for name in name_variants:
        data = http.get_json(f"{BASE}/author/search", params={"query": name, "limit": 3}, headers=_headers()) or {}
        for author in data.get("data", [])[:1]:
            papers = http.get_json(f"{BASE}/author/{author['authorId']}/papers",
                                   params={"fields": FIELDS, "limit": limit}, headers=_headers()) or {}
            out.extend(to_work(p) for p in papers.get("data", []))
    return out

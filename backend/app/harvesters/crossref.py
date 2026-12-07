"""Crossref harvester: metadata by DOI and author-name search."""
from __future__ import annotations

import re
from typing import Any

from .. import http
from .base import Work, normalize_doi

BASE = "https://api.crossref.org"


def _strip_jats(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


def to_work(item: dict[str, Any]) -> Work:
    year = None
    for key in ("published-print", "published-online", "issued", "created"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and parts[0][0]:
            year = parts[0][0]
            break
    authors = []
    for a in item.get("author") or []:
        name = " ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "")
        authors.append({"name": name, "openalex_id": None,
                        "institutions": [af.get("name", "") for af in a.get("affiliation") or [] if af.get("name")],
                        "institution_ids": []})
    pdf = None
    for link in item.get("link") or []:
        if link.get("content-type") == "application/pdf":
            pdf = link.get("URL")
            break
    return {
        "doi": normalize_doi(item.get("DOI")),
        "openalex_id": None,
        "s2_id": None,
        "title": _strip_jats((item.get("title") or [""])[0]),
        "abstract": _strip_jats(item.get("abstract", "")),
        "year": year,
        "venue": (item.get("container-title") or [""])[0],
        "authors": authors,
        "concepts": item.get("subject") or [],
        "cited_by_count": item.get("is-referenced-by-count", 0),
        "referenced_works": [],
        "oa_status": "unknown",
        "oa_pdf_url": pdf,
        "source_api": "crossref",
    }


def work_by_doi(doi: str) -> Work | None:
    d = normalize_doi(doi)
    if not d:
        return None
    data = http.get_json(f"{BASE}/works/{d}")
    return to_work(data["message"]) if data and data.get("message") else None


def works_by_author_name(name_variants: list[str], rows: int = 100) -> list[Work]:
    out: list[Work] = []
    seen: set[str] = set()
    for name in name_variants:
        data = http.get_json(f"{BASE}/works", params={"query.author": name, "rows": rows}) or {}
        for item in (data.get("message") or {}).get("items", []):
            w = to_work(item)
            if w["doi"] and w["doi"] not in seen:
                seen.add(w["doi"])
                out.append(w)
    return out

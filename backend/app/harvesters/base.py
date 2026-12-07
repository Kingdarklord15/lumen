"""Normalized work record shared by every harvester."""
from __future__ import annotations

import re
from typing import Any, TypedDict


class Author(TypedDict, total=False):
    name: str
    openalex_id: str | None
    institutions: list[str]
    institution_ids: list[str]


class Work(TypedDict, total=False):
    doi: str | None
    openalex_id: str | None
    s2_id: str | None
    title: str
    abstract: str
    year: int | None
    venue: str
    authors: list[Author]
    concepts: list[str]
    cited_by_count: int
    referenced_works: list[str]
    oa_status: str
    oa_pdf_url: str | None
    source_api: str


_DOI_RE = re.compile(r"10\.\d{4,9}/\S+", re.I)


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    m = _DOI_RE.search(doi.strip())
    return m.group(0).rstrip(".,;)").lower() if m else None


def short_openalex_id(oid: str | None) -> str | None:
    if not oid:
        return None
    return oid.rstrip("/").rsplit("/", 1)[-1]


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def merge_works(primary: Work, other: Work) -> Work:
    """Fill gaps in `primary` from `other` without overwriting known values."""
    out: dict[str, Any] = dict(primary)
    for k, v in other.items():
        if v in (None, "", [], 0, "unknown"):
            continue
        if out.get(k) in (None, "", [], 0, "unknown"):
            out[k] = v
    return out  # type: ignore[return-value]

"""Find a legal open-access PDF for a paper: OpenAlex → Semantic Scholar → Unpaywall → arXiv.
Never bypasses paywalls or bot protection."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .. import http
from ..config import settings
from ..harvesters import openalex, semantic_scholar
from ..harvesters.base import normalize_title


def _openalex(pub: dict) -> tuple[str | None, str | None]:
    if pub.get("oa_pdf_url"):
        return pub["oa_pdf_url"], pub.get("oa_status")
    if not pub.get("doi"):
        return None, None
    w = openalex.work_by_doi(pub["doi"])
    return (w.get("oa_pdf_url"), w.get("oa_status")) if w else (None, None)


def _s2(pub: dict) -> tuple[str | None, str | None]:
    if not pub.get("doi"):
        return None, None
    w = semantic_scholar.paper_by_doi(pub["doi"])
    return (w.get("oa_pdf_url"), "green") if w and w.get("oa_pdf_url") else (None, None)


def _unpaywall(pub: dict) -> tuple[str | None, str | None]:
    if not pub.get("doi") or not settings.contact_email:
        return None, None  # Unpaywall requires an email
    data = http.get_json(f"https://api.unpaywall.org/v2/{pub['doi']}", params={"email": settings.contact_email})
    if not data:
        return None, None
    best = data.get("best_oa_location") or {}
    return best.get("url_for_pdf"), data.get("oa_status")


def _arxiv(pub: dict) -> tuple[str | None, str | None]:
    title = pub.get("title") or ""
    if len(title) < 15:
        return None, None
    q = re.sub(r"[^\w\s]", " ", title)
    resp = http.request("GET", "https://export.arxiv.org/api/query",
                        params={"search_query": f'ti:"{q}"', "max_results": 3})
    if resp.status_code != 200:
        return None, None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError:
        return None, None
    want = normalize_title(title)
    for entry in root.findall("a:entry", ns):
        t = normalize_title(entry.findtext("a:title", default="", namespaces=ns))
        if t == want:
            for link in entry.findall("a:link", ns):
                if link.get("title") == "pdf":
                    return link.get("href"), "green"
    return None, None


RESOLVERS = [("openalex", _openalex), ("semantic_scholar", _s2), ("unpaywall", _unpaywall), ("arxiv", _arxiv)]


def resolve(pub: dict) -> dict:
    """Returns {url, oa_status, source, tried:[...]}; url is None when no OA copy exists."""
    tried = []
    for name, fn in RESOLVERS:
        try:
            url, status = fn(pub)
        except Exception as e:
            tried.append(f"{name}: error {e}")
            continue
        tried.append(f"{name}: {'found' if url else 'none'}")
        if url:
            return {"url": url, "oa_status": status or "green", "source": name, "tried": tried}
    return {"url": None, "oa_status": "closed", "source": None, "tried": tried}

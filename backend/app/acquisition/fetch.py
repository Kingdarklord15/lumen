"""Resolve → download → ingest for one publication. Records the diagnostic fulltext_state."""
from __future__ import annotations

import logging

from ..ingest.pipeline import ingest_pdf, ingest_text, store_pdf
from ..workspaces import service
from .downloader import DownloadError, download_pdf
from .oa_resolver import resolve

log = logging.getLogger(__name__)


def fetch_fulltext(pid: str) -> dict:
    pub = service.get_publication(pid)
    if pub["fulltext_state"] == "ingested":
        return {"publication_id": pid, "state": "ingested", "skipped": True}
    r = resolve(pub)
    if not r["url"]:
        service.set_publication_fields(pid, fulltext_state="no_oa_copy", oa_status=r["oa_status"])
        return {"publication_id": pid, "state": "no_oa_copy", "tried": r["tried"]}
    service.set_publication_fields(pid, oa_pdf_url=r["url"], oa_status=r["oa_status"])
    try:
        data = download_pdf(r["url"])
    except (DownloadError, Exception) as e:
        service.set_publication_fields(pid, fulltext_state="download_failed")
        return {"publication_id": pid, "state": "download_failed", "error": str(e), "source": r["source"]}
    path = store_pdf(pid, data)
    res = ingest_pdf(pid, path)
    state = "ingested" if res.get("ok") else "parse_failed"
    return {"publication_id": pid, "state": state, "source": r["source"], **res}


def ingest_url(url: str) -> tuple[bytes | None, str]:
    """Fetch a user-given URL: returns (pdf_bytes, "") or (None, extracted_text)."""
    from .. import http

    resp = http.request("GET", url, timeout=60)
    if resp.status_code >= 400:
        raise DownloadError(f"HTTP {resp.status_code}")
    ctype = (resp.headers.get("content-type") or "").lower()
    if "pdf" in ctype or resp.content[:5] == b"%PDF-":
        return resp.content, ""
    try:
        from bs4 import BeautifulSoup  # type: ignore

        soup = BeautifulSoup(resp.content, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
            tag.decompose()
        title = soup.title.get_text(strip=True) if soup.title else url
        body = soup.find("article") or soup.body or soup
        return None, title + "\n" + body.get_text("\n")
    except ImportError:
        import re

        return None, re.sub(r"<[^>]+>", " ", resp.text)


__all__ = ["fetch_fulltext", "ingest_url", "ingest_text"]

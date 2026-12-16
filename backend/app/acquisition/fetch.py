"""Resolve → download → ingest for one publication. Records the diagnostic fulltext_state."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterator

from ..ingest.pipeline import ingest_pdf, ingest_text, store_pdf
from ..workspaces import service
from .downloader import DownloadError, download_pdf
from .oa_resolver import resolve


WORKERS = 4          # papers fetched at the same time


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
    except Exception as e:
        service.set_publication_fields(pid, fulltext_state="download_failed")
        return {"publication_id": pid, "state": "download_failed", "error": str(e), "source": r["source"]}
    path = store_pdf(pid, data)
    res = ingest_pdf(pid, path)
    state = "ingested" if res.get("ok") else "parse_failed"
    return {"publication_id": pid, "state": state, "source": r["source"], **res}


def fetch_many(pids: list[str]) -> Iterator[tuple[str, dict]]:
    """Fetch several papers at the same time: nearly all the time goes into waiting for other servers.
    Yields (publication id, result) as each one finishes. One failing paper never stops the others."""
    def fetch_one(pid: str) -> dict:
        try:
            return fetch_fulltext(pid)
        except Exception as e:
            return {"publication_id": pid, "state": "download_failed", "error": str(e)}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        waiting = {pool.submit(fetch_one, pid): pid for pid in pids}
        for finished in as_completed(waiting):
            yield waiting[finished], finished.result()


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


__all__ = ["fetch_fulltext", "fetch_many", "ingest_url", "ingest_text"]

"""Download an open-access PDF safely: size cap, content-type and magic-byte checks."""
from __future__ import annotations

from .. import http
from ..config import settings


class DownloadError(RuntimeError):
    pass


def download_pdf(url: str) -> bytes:
    cap = settings.max_pdf_mb * 1024 * 1024
    resp = http.request("GET", url, stream=True, timeout=60, headers={"Accept": "application/pdf"})
    if resp.status_code in (401, 402, 403):
        raise DownloadError(f"access denied ({resp.status_code}); not bypassing")
    if resp.status_code >= 400:
        raise DownloadError(f"HTTP {resp.status_code}")
    ctype = (resp.headers.get("content-type") or "").lower()
    length = int(resp.headers.get("content-length") or 0)
    if length and length > cap:
        raise DownloadError(f"PDF larger than {settings.max_pdf_mb} MB")
    if "html" in ctype:
        raise DownloadError("got an HTML page instead of a PDF (landing page or bot check)")
    chunks, total = [], 0
    iterator = resp.iter_content(65536) if hasattr(resp, "iter_content") else [resp.content]
    for part in iterator:
        if not part:
            continue
        total += len(part)
        if total > cap:
            raise DownloadError(f"PDF larger than {settings.max_pdf_mb} MB")
        chunks.append(part)
    data = b"".join(chunks)
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise DownloadError("response is not a PDF")
    return data

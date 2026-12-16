"""Ingest a PDF (or web page) for a publication: chunks + figures, then refresh indexes."""
from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from ..config import settings
from ..db import get_conn, new_id
from ..workspaces import service
from .chunker import chunk_pages
from .figures import extract_figures
from .pdf_parser import ParseError, extract_pages

log = logging.getLogger(__name__)

# PyMuPDF can crash Python when two threads use it at once, so PDFs are opened one at a time
_pdf_lock = threading.Lock()


def store_pdf(pid: str, data: bytes) -> Path:
    path = settings.papers_dir / f"{pid}.pdf"
    path.write_bytes(data)
    return path


def ingest_pdf(pid: str, pdf_path: Path) -> dict:
    """Parse, chunk and extract figures. Sets fulltext_state; never raises on a bad PDF."""
    dest = settings.papers_dir / f"{pid}.pdf"
    if pdf_path.resolve() != dest.resolve():
        shutil.copyfile(pdf_path, dest)
    try:
        with _pdf_lock:
            pages = extract_pages(dest)
    except ParseError as e:
        service.set_publication_fields(pid, fulltext_state="parse_failed", pdf_path=str(dest))
        return {"ok": False, "error": str(e)}
    chunks = chunk_pages(pages)
    if not chunks:
        service.set_publication_fields(pid, fulltext_state="parse_failed", pdf_path=str(dest))
        return {"ok": False, "error": "no extractable text (scanned PDF?)"}
    try:
        with _pdf_lock:
            figs = extract_figures(dest, settings.figures_dir, pid)
    except Exception as e:  # figures are a bonus; text ingestion still counts
        log.warning("figure extraction failed for %s: %s", pid, e)
        figs = []
    with get_conn() as c:
        c.execute("DELETE FROM chunks WHERE publication_id=?", (pid,))
        c.execute("DELETE FROM figures WHERE publication_id=?", (pid,))
        c.executemany("INSERT INTO chunks (id,publication_id,seq,page,section,text) VALUES (?,?,?,?,?,?)",
                      [(f"{pid}:{ch.seq}", pid, ch.seq, ch.page, ch.section, ch.text) for ch in chunks])
        c.executemany("INSERT INTO figures (id,publication_id,page,label,caption,image_path) VALUES (?,?,?,?,?,?)",
                      [(new_id(), pid, f.page, f.label, f.caption, str(f.image_path)) for f in figs])
        c.execute("UPDATE publications SET fulltext_state='ingested', pdf_path=? WHERE id=?", (str(dest), pid))
    return {"ok": True, "pages": len(pages), "chunks": len(chunks), "figures": len(figs)}


def ingest_text(pid: str, text: str, page: int = 1) -> dict:
    """Ingest plain text (e.g. an HTML article) as page-1 chunks."""
    chunks = chunk_pages([(page, text)])
    with get_conn() as c:
        c.execute("DELETE FROM chunks WHERE publication_id=?", (pid,))
        c.executemany("INSERT INTO chunks (id,publication_id,seq,page,section,text) VALUES (?,?,?,?,?,?)",
                      [(f"{pid}:{ch.seq}", pid, ch.seq, ch.page, ch.section, ch.text) for ch in chunks])
        c.execute("UPDATE publications SET fulltext_state=? WHERE id=?", ("ingested" if chunks else "parse_failed", pid))
    return {"ok": bool(chunks), "chunks": len(chunks)}


def after_ingest(pids: list[str]) -> None:
    """Refresh every workspace index that contains these papers, plus the figure index."""
    from ..figures.figure_index import add_publications as add_figs
    from ..search.index import rebuild

    if not pids:
        return
    with get_conn() as c:
        wids = {r[0] for r in c.execute(
            f"SELECT DISTINCT workspace_id FROM workspace_publications WHERE publication_id IN ({','.join('?' * len(pids))})", pids)}
    for wid in wids:
        rebuild(wid)
    try:
        add_figs(pids)
    except Exception as e:
        log.warning("figure index update failed: %s", e)

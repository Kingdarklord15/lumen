"""Authors, jobs, papers (Reader), figures and claims endpoints."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..claims import verdict as claims
from ..config import settings
from ..db import get_conn, rows
from ..figures import figure_index
from ..harvesters import openalex
from ..jobs.queue import get_job, list_jobs
from ..workspaces import service

router = APIRouter()


# ---- authors (disambiguation candidate cards) ----

@router.get("/authors/search", tags=["authors"])
def author_search(name: str):
    if len(name.strip()) < 2:
        raise HTTPException(422, "name too short")
    try:
        return openalex.search_authors(name.strip())
    except Exception as e:
        raise HTTPException(502, f"OpenAlex unavailable: {e}")


@router.get("/institutions/search", tags=["authors"])
def institution_search(name: str):
    try:
        return openalex.search_institutions(name)
    except Exception as e:
        raise HTTPException(502, f"OpenAlex unavailable: {e}")


# ---- jobs ----

@router.get("/jobs", tags=["jobs"])
def jobs(workspace_id: str | None = None, limit: int = 50):
    return list_jobs(workspace_id, limit)


@router.get("/jobs/{jid}", tags=["jobs"])
def job(jid: str):
    j = get_job(jid)
    if not j:
        raise HTTPException(404, "job not found")
    return j


# ---- papers (Reader) ----

@router.get("/papers/{pid}", tags=["papers"])
def paper(pid: str):
    try:
        p = service.get_publication(pid)
    except service.NotFound as e:
        raise HTTPException(404, str(e))
    with get_conn() as c:
        p["pages"] = [dict(r) for r in c.execute(
            "SELECT page, COUNT(*) AS chunks, GROUP_CONCAT(DISTINCT section) AS sections FROM chunks WHERE publication_id=? GROUP BY page ORDER BY page", (pid,))]
        p["figures"] = rows(c, "SELECT id, page, label, caption FROM figures WHERE publication_id=? ORDER BY page", (pid,))
        p["workspaces"] = rows(c, "SELECT w.id, w.name FROM workspace_publications wp JOIN workspaces w ON w.id=wp.workspace_id WHERE wp.publication_id=?", (pid,))
    for f in p["figures"]:
        f["image_url"] = f"/api/figures/{f['id']}/image"
    p.pop("pdf_path", None)
    return p


@router.get("/papers/{pid}/chunks", tags=["papers"])
def paper_chunks(pid: str, page: int | None = None):
    with get_conn() as c:
        if page:
            return rows(c, "SELECT id, seq, page, section, text FROM chunks WHERE publication_id=? AND page=? ORDER BY seq", (pid, page))
        return rows(c, "SELECT id, seq, page, section, text FROM chunks WHERE publication_id=? ORDER BY seq", (pid,))


@router.get("/papers/{pid}/pdf", tags=["papers"])
def paper_pdf(pid: str):
    path = settings.papers_dir / f"{pid}.pdf"
    if not path.is_file():
        raise HTTPException(404, "no PDF stored for this paper")
    return FileResponse(path, media_type="application/pdf")


# ---- figures (module 2) ----

class FigureQuery(BaseModel):
    query: str = Field(min_length=2)
    workspace_id: str | None = None
    k: int = 24


@router.post("/figures/search", tags=["figures"])
def figure_search(body: FigureQuery):
    return figure_index.search_text(body.query, k=min(body.k, 100), workspace_id=body.workspace_id)


@router.post("/figures/search-image", tags=["figures"])
async def figure_search_image(file: UploadFile = File(...), workspace_id: str | None = None, k: int = 24):
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "image too large")
    try:
        return figure_index.search_image(data, k=min(k, 100), workspace_id=workspace_id)
    except Exception as e:
        raise HTTPException(422, f"could not read image: {e}")


@router.get("/figures/{fid}/image", tags=["figures"])
def figure_image(fid: str):
    with get_conn() as c:
        r = c.execute("SELECT image_path FROM figures WHERE id=?", (fid,)).fetchone()
    if not r:
        raise HTTPException(404, "figure not found")
    path = Path(r[0]).resolve()
    if settings.figures_dir.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "image missing")
    return FileResponse(path, media_type="image/png")


@router.post("/figures/reindex", tags=["figures"])
def figure_reindex():
    return {"figures": figure_index.rebuild()}


# ---- claims (module 3) ----

class ClaimIn(BaseModel):
    text: str = Field(min_length=5, max_length=3000)
    workspace_id: str | None = None
    allow_acquire: bool = True


@router.post("/claims/check", tags=["claims"])
def claim_check(body: ClaimIn):
    return claims.check_claim(body.text, workspace_id=body.workspace_id, allow_acquire=body.allow_acquire)


@router.get("/claims", tags=["claims"])
def claim_history(limit: int = 50):
    return claims.list_claims(limit)


@router.get("/claims/{cid}", tags=["claims"])
def claim(cid: str):
    c = claims.get_claim(cid)
    if not c:
        raise HTTPException(404, "claim not found")
    return c

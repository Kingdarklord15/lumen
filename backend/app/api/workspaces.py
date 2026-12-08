"""Workspaces, their library, sources, search and the Ask agent."""
from __future__ import annotations

import re
from typing import Any, Literal

import json

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..agent.research_agent import ask, ask_stream
from ..rag import memory
from ..config import settings
from ..db import get_conn
from ..ingest.pipeline import store_pdf
from ..jobs.queue import enqueue
from ..search import hybrid
from ..workspaces import harvest as harvesting
from ..workspaces import seed_loader, service

router = APIRouter(tags=["workspaces"])

WorkspaceType = Literal["researcher", "topic", "lab", "library", "patent_watch"]


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: WorkspaceType
    description: str = ""
    seed: dict[str, Any] = {}
    rules: dict[str, Any] = {}
    domain_prompt: str = ""
    refresh_schedule: Literal["off", "weekly", "monthly"] = "off"
    build: bool = True            # queue harvest (+ open-access fetch) right away
    member_workspace_ids: list[str] = []   # lab workspaces


class WorkspacePatch(BaseModel):
    name: str | None = None
    description: str | None = None
    seed: dict[str, Any] | None = None
    rules: dict[str, Any] | None = None
    domain_prompt: str | None = None
    refresh_schedule: Literal["off", "weekly", "monthly"] | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    allow_acquire: bool = True
    conversation_id: str | None = None
    publication_ids: list[str] | None = None      # limit the answer to these papers
    save: bool = False                            # store the turn in a conversation


class ConversationIn(BaseModel):
    title: str = Field(default="New chat", max_length=120)
    publication_ids: list[str] = []


class SourceIn(BaseModel):
    doi: str | None = None
    url: str | None = None


def _ws_or_404(wid: str) -> dict:
    try:
        return service.get_workspace(wid)
    except service.NotFound as e:
        raise HTTPException(404, str(e))


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceIn):
    try:
        ws = service.create_workspace(body.name, body.type, description=body.description, seed=body.seed,
                                      rules=body.rules, domain_prompt=body.domain_prompt,
                                      refresh_schedule=body.refresh_schedule)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if body.type == "lab":
        with get_conn() as c:
            c.executemany("INSERT OR IGNORE INTO members (lab_workspace_id, researcher_workspace_id) VALUES (?,?)",
                          [(ws["id"], m) for m in body.member_workspace_ids])
    job = None
    if body.build and body.type in ("researcher", "topic", "lab"):
        job = enqueue("harvest", ws["id"], then_fetch=True)
    return {**ws, "job": job}


@router.get("/workspaces")
def list_workspaces():
    return service.list_workspaces()


@router.get("/workspaces/{wid}")
def get_workspace(wid: str):
    ws = _ws_or_404(wid)
    return {**ws, "stats": service.workspace_stats(wid)}


@router.patch("/workspaces/{wid}")
def patch_workspace(wid: str, body: WorkspacePatch):
    _ws_or_404(wid)
    return service.update_workspace(wid, **body.model_dump(exclude_none=True))


@router.delete("/workspaces/{wid}", status_code=204)
def delete_workspace(wid: str):
    _ws_or_404(wid)
    service.delete_workspace(wid)


@router.get("/workspaces/{wid}/stats")
def stats(wid: str):
    _ws_or_404(wid)
    return service.workspace_stats(wid)


@router.post("/workspaces/{wid}/harvest", status_code=202)
def harvest(wid: str, then_fetch: bool = True):
    _ws_or_404(wid)
    return enqueue("harvest", wid, then_fetch=then_fetch)


@router.post("/workspaces/{wid}/fetch-oa", status_code=202)
def fetch_oa(wid: str, limit: int = 40):
    _ws_or_404(wid)
    return enqueue("fetch_oa", wid, limit=limit)


@router.get("/workspaces/{wid}/publications")
def publications(wid: str, q: str = "", oa: str = "", fulltext: str = "", year_from: int | None = None,
                 sort: str = "year", limit: int = 100, offset: int = 0):
    _ws_or_404(wid)
    return service.workspace_publications(wid, q=q, oa=oa, fulltext=fulltext, year_from=year_from, sort=sort,
                                          limit=min(limit, 500), offset=offset)


@router.delete("/workspaces/{wid}/publications/{pid}", status_code=204)
def remove_publication(wid: str, pid: str):
    _ws_or_404(wid)
    service.unlink_publication(wid, pid)


@router.post("/workspaces/{wid}/publications/{pid}/fetch", status_code=202)
def fetch_one(wid: str, pid: str):
    _ws_or_404(wid)
    return enqueue("fetch_oa", wid, publication_ids=[pid])


@router.post("/workspaces/{wid}/sources", status_code=201)
def add_source(wid: str, body: SourceIn):
    """Add a paper by DOI, or a PDF / web page by URL."""
    _ws_or_404(wid)
    if body.doi:
        pid = harvesting.add_by_doi(wid, body.doi)
        if not pid:
            raise HTTPException(404, f"no metadata found for DOI {body.doi}")
        job = enqueue("fetch_oa", wid, publication_ids=[pid])
        return {"publication_id": pid, "job": job}
    if body.url:
        if not re.match(r"^https?://", body.url):
            raise HTTPException(422, "url must start with http:// or https://")
        from ..agent.tools import tool_ingest_url

        try:
            return tool_ingest_url(wid, body.url)
        except Exception as e:
            raise HTTPException(502, f"could not ingest URL: {e}")
    raise HTTPException(422, "give a doi or a url")


@router.post("/workspaces/{wid}/sources/upload", status_code=201)
async def upload_pdf(wid: str, file: UploadFile = File(...), title: str = Form("")):
    _ws_or_404(wid)
    data = await file.read()
    if len(data) > settings.max_pdf_mb * 1024 * 1024:
        raise HTTPException(413, f"PDF larger than {settings.max_pdf_mb} MB")
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise HTTPException(415, "file is not a PDF")
    pid = service.upsert_publication({"title": title or (file.filename or "Uploaded PDF").removesuffix(".pdf"),
                                      "source_api": "upload"})
    service.link_publication(wid, pid, added_by="user")
    path = store_pdf(pid, data)
    job = enqueue("ingest_upload", wid, publication_id=pid, path=str(path))
    return {"publication_id": pid, "job": job}


@router.get("/workspaces/{wid}/search")
def search(wid: str, q: str, k: int = 10):
    _ws_or_404(wid)
    return [h.to_dict() for h in hybrid.search(wid, q, k=min(k, 50))]


@router.post("/workspaces/{wid}/ask")
def ask_workspace(wid: str, body: AskIn):
    _ws_or_404(wid)
    try:
        return ask(wid, body.question, allow_acquire=body.allow_acquire, conversation_id=body.conversation_id,
                   publication_ids=body.publication_ids, save=body.save)
    except memory.NotFound:
        raise HTTPException(404, "conversation not found")


@router.post("/workspaces/{wid}/ask/stream")
def ask_workspace_stream(wid: str, body: AskIn):
    """Server-sent events: start, trace, citations, delta (answer text), reset, done, error.
    Streamed turns are saved to a conversation (a new one when no conversation_id is given)."""
    _ws_or_404(wid)
    if body.conversation_id:
        try:
            memory.get(body.conversation_id)
        except memory.NotFound:
            raise HTTPException(404, "conversation not found")

    def events():
        try:
            for ev in ask_stream(wid, body.question, allow_acquire=body.allow_acquire,
                                 conversation_id=body.conversation_id, publication_ids=body.publication_ids, save=True):
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        except Exception as e:  # surface failures to the UI instead of a silent cut-off
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/workspaces/{wid}/conversations")
def list_conversations(wid: str):
    _ws_or_404(wid)
    return memory.list_for(wid)


@router.post("/workspaces/{wid}/conversations", status_code=201)
def create_conversation(wid: str, body: ConversationIn):
    _ws_or_404(wid)
    return memory.create(wid, body.title, body.publication_ids)


@router.get("/conversations/{cid}")
def get_conversation(cid: str):
    try:
        return {**memory.get(cid), "messages": memory.messages(cid)}
    except memory.NotFound:
        raise HTTPException(404, "conversation not found")


@router.patch("/conversations/{cid}")
def rename_conversation(cid: str, body: ConversationIn):
    try:
        return memory.rename(cid, body.title)
    except memory.NotFound:
        raise HTTPException(404, "conversation not found")


@router.delete("/conversations/{cid}", status_code=204)
def delete_conversation(cid: str):
    memory.delete(cid)


@router.post("/workspaces/{wid}/members", status_code=201)
def add_members(wid: str, member_workspace_ids: list[str]):
    ws = _ws_or_404(wid)
    if ws["type"] != "lab":
        raise HTTPException(422, "members only apply to lab workspaces")
    with get_conn() as c:
        c.executemany("INSERT OR IGNORE INTO members (lab_workspace_id, researcher_workspace_id) VALUES (?,?)",
                      [(wid, m) for m in member_workspace_ids])
    return enqueue("harvest", wid)


@router.get("/seeds")
def seeds():
    return seed_loader.available_seeds()


@router.post("/seeds/{file_name}", status_code=201)
def load_seed(file_name: str):
    try:
        ws = seed_loader.load_seed(file_name)
    except FileNotFoundError:
        raise HTTPException(404, "seed not found")
    for doi in ws.get("seed_dois", []):
        try:
            harvesting.add_by_doi(ws["id"], doi, added_by="seed")
        except Exception:
            pass
    job = enqueue("harvest", ws["id"], then_fetch=True) if ws["type"] in ("researcher", "topic") else None
    return {**ws, "job": job}

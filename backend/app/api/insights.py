"""Trend Radar, Lit Review + Gap Finder, Paper Explainer and Compare."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..insights import compare as comparing
from ..insights import explainer, review, trends
from ..jobs.queue import enqueue
from ..workspaces import service

router = APIRouter(tags=["insights"])


def _ws_or_404(wid: str) -> dict:
    try:
        return service.get_workspace(wid)
    except service.NotFound as e:
        raise HTTPException(404, str(e))


class CompareIn(BaseModel):
    publication_ids: list[str] = Field(min_length=2, max_length=6)
    aspects: list[str] | None = None


@router.get("/workspaces/{wid}/trends")
def get_trends(wid: str):
    _ws_or_404(wid)
    return trends.compute(wid)


@router.get("/workspaces/{wid}/trends/briefing")
def get_briefing(wid: str):
    _ws_or_404(wid)
    return {"briefing": trends.narrate(wid, trends.compute(wid))}


@router.post("/workspaces/{wid}/review", status_code=202)
def start_review(wid: str):
    _ws_or_404(wid)
    if len(service.workspace_publication_ids(wid)) < 3:
        raise HTTPException(422, "A literature review needs at least 3 papers in the workspace.")
    return enqueue("review", wid)


@router.get("/workspaces/{wid}/review")
def get_review(wid: str):
    _ws_or_404(wid)
    return {"latest": review.latest(wid), "versions": review.versions(wid)}


@router.get("/reviews/{rid}")
def get_review_version(rid: str):
    rv = review.get(rid)
    if not rv:
        raise HTTPException(404, "review not found")
    return rv


@router.get("/papers/{pid}/explain")
def explain_paper(pid: str, level: str = "student", workspace_id: str | None = None, refresh: bool = False):
    try:
        return explainer.explain(pid, level, workspace_id, refresh)
    except service.NotFound as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.post("/workspaces/{wid}/compare")
def compare_papers(wid: str, body: CompareIn):
    _ws_or_404(wid)
    try:
        return comparing.compare(wid, body.publication_ids, body.aspects)
    except ValueError as e:
        raise HTTPException(422, str(e))

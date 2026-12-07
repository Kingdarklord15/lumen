"""ScholarLens profile endpoint."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..workspaces import service
from ..workspaces.profile import build_profile, coauthor_counts  # noqa: F401

router = APIRouter(tags=["profile"])


@router.get("/workspaces/{wid}/profile")
def get_profile(wid: str):
    try:
        return build_profile(wid)
    except service.NotFound as e:
        raise HTTPException(404, str(e))

"""Lumen API — run with: uvicorn app.main:app --reload --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import insights, misc, profile, workspaces
from .config import settings
from .db import init_db
from .jobs import handlers  # noqa: F401
from .jobs.queue import start_worker, stop_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.start_worker:
        start_worker()
    yield
    stop_worker()


def create_app() -> FastAPI:
    app = FastAPI(title="Lumen", version="0.1.0", lifespan=lifespan,
                  description="General research intelligence: grounded, citable answers over any slice of the literature.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
    for r in (workspaces.router, profile.router, misc.router, insights.router):
        app.include_router(r, prefix="/api")

    @app.get("/api/health")
    def health():
        from .llm.client import available, model_name
        from .search import rerank
        from .search.embedder import get_embedder

        up = available()
        r = rerank._reranker
        return {"ok": True, "app": settings.app_name, "llm": settings.llm_provider if up else "none",
                "llm_model": model_name() if up else None, "llm_configured": settings.llm_provider,
                "embedder": get_embedder().name, "reranker": r.name if r else settings.reranker,
                "query_rewrite": settings.query_rewrite, "contact_email_set": bool(settings.contact_email)}

    return app


app = create_app()

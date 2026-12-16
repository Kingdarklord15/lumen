"""Lumen API — run with: uvicorn app.main:app --reload --port 8765"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import insights, misc, profile, workspaces
from .config import settings
from .db import init_db
from .jobs import handlers  # noqa: F401
from .jobs.queue import start_worker, stop_worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def load_models() -> None:
    """Load the search models in the background at start-up, so the first question doesn't have to wait for them."""
    from .search.embedder import get_embedder
    from .search.rerank import get_reranker

    try:
        get_embedder()
        get_reranker()
    except Exception:
        logging.getLogger(__name__).exception("could not load the search models")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    threading.Thread(target=load_models, name="lumen-load-models", daemon=True).start()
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
        from .llm import client as llm
        from .search import embedder, rerank

        problem = llm.problem()
        return {"ok": True, "app": settings.app_name, "llm": "none" if problem else settings.llm_provider,
                "llm_model": None if problem else llm.model_name(), "llm_problem": problem,
                # null while the search models are still loading
                "embedder": embedder.loaded_name(), "reranker": rerank.loaded_name(),
                "query_rewrite": settings.query_rewrite, "contact_email_set": bool(settings.contact_email)}

    return app


app = create_app()

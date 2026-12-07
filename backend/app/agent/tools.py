"""Agent tools. Every tool takes workspace_id first, so nothing is tied to one researcher."""
from __future__ import annotations

from typing import Any, Callable

from ..harvesters import openalex
from ..search import hybrid
from ..workspaces import service


def tool_semantic_search(workspace_id: str, query: str, k: int = 8) -> list[dict]:
    return [h.to_dict() for h in hybrid.search(workspace_id, query, k=k)]


def tool_get_publication(workspace_id: str, publication_id: str) -> dict:
    return service.get_publication(publication_id)


def tool_list_publications(workspace_id: str, q: str = "", limit: int = 20) -> list[dict]:
    return service.workspace_publications(workspace_id, q=q, limit=limit)["items"]


def tool_workspace_stats(workspace_id: str) -> dict:
    return service.workspace_stats(workspace_id)


def tool_publication_discovery(workspace_id: str, query: str, limit: int = 10, open_access_only: bool = True) -> list[dict]:
    """Find papers online (OpenAlex) and add them to the workspace as agent-suggested."""
    found = []
    for w in openalex.search_works(query, limit=limit, open_access_only=open_access_only):
        pid = service.upsert_publication(w)
        is_new = service.link_publication(workspace_id, pid, added_by="agent")
        found.append({"publication_id": pid, "title": w.get("title"), "year": w.get("year"),
                      "oa_pdf_url": w.get("oa_pdf_url"), "new": is_new})
    return found


def tool_fetch_fulltext(workspace_id: str, publication_id: str) -> dict:
    from ..acquisition.fetch import fetch_fulltext

    return fetch_fulltext(publication_id)


def tool_ingest_url(workspace_id: str, url: str, title: str = "") -> dict:
    from ..acquisition.fetch import ingest_url
    from ..ingest.pipeline import after_ingest, ingest_pdf, ingest_text, store_pdf

    pdf, text = ingest_url(url)
    pid = service.upsert_publication({"title": title or url, "source_api": "url", "oa_pdf_url": url if pdf else None})
    service.link_publication(workspace_id, pid, added_by="user")
    res = ingest_pdf(pid, store_pdf(pid, pdf)) if pdf else ingest_text(pid, text)
    after_ingest([pid])
    return {"publication_id": pid, **res}


def tool_resolve_author(workspace_id: str, name: str) -> list[dict]:
    return openalex.search_authors(name)


def tool_figure_search(workspace_id: str, query: str, k: int = 12) -> list[dict]:
    from ..figures.figure_index import search_text

    return search_text(query, k=k, workspace_id=workspace_id)


def tool_check_claim(workspace_id: str, claim: str) -> dict:
    from ..claims.verdict import check_claim

    return check_claim(claim, workspace_id=workspace_id)


def tool_coauthors(workspace_id: str, limit: int = 20) -> list[dict]:
    from ..workspaces.profile import coauthor_counts

    return coauthor_counts(workspace_id)[:limit]


TOOLS: dict[str, tuple[Callable[..., Any], str]] = {
    "semantic_search": (tool_semantic_search, "Hybrid search over the workspace's papers; returns passages with page numbers"),
    "get_publication": (tool_get_publication, "Metadata for one paper"),
    "list_publications": (tool_list_publications, "List papers in the workspace, optionally filtered by text"),
    "workspace_stats": (tool_workspace_stats, "Counts: papers, full texts, citations, figures"),
    "publication_discovery": (tool_publication_discovery, "Find papers online and add them to the workspace"),
    "fetch_fulltext": (tool_fetch_fulltext, "Resolve the open-access PDF for a paper and ingest it"),
    "ingest_url": (tool_ingest_url, "Ingest a user-given PDF or web URL"),
    "resolve_author": (tool_resolve_author, "Search OpenAlex authors and return candidate cards"),
    "figure_search": (tool_figure_search, "Text search over figures and captions"),
    "check_claim": (tool_check_claim, "Decompose a claim, retrieve evidence and assign a verdict"),
    "coauthors": (tool_coauthors, "Most frequent co-authors in the workspace"),
}


def call(name: str, workspace_id: str, **kwargs: Any) -> Any:
    if name not in TOOLS:
        raise KeyError(f"unknown tool {name}")
    return TOOLS[name][0](workspace_id, **kwargs)

"""Job handlers: harvest, fetch open-access, ingest an upload, refresh."""
from __future__ import annotations

from pathlib import Path

from ..acquisition.fetch import fetch_many
from ..db import get_conn, now
from ..ingest.pipeline import after_ingest, ingest_pdf
from ..search.index import rebuild
from ..workspaces import harvest as harvesting
from ..workspaces import service
from .queue import JobContext, handler


@handler("harvest")
def harvest_job(ctx: JobContext) -> dict:
    wid = ctx.workspace_id
    result = harvesting.harvest(wid, progress=lambda p, m: ctx.progress(p * 0.9, m))
    rebuild(wid, progress=lambda p, m: ctx.progress(0.9 + 0.1 * p, m))
    with get_conn() as c:
        c.execute("UPDATE workspaces SET last_refreshed_at=? WHERE id=?", (now(), wid))
    if ctx.params.get("then_fetch"):
        from .queue import enqueue

        enqueue("fetch_oa", wid, limit=ctx.params.get("fetch_limit", 40))
    return result


@handler("fetch_oa")
def fetch_oa_job(ctx: JobContext) -> dict:
    """Fetch open-access full text for papers that don't have it yet."""
    wid = ctx.workspace_id
    limit = int(ctx.params.get("limit", 40))
    pids = ctx.params.get("publication_ids")
    if not pids:
        with get_conn() as c:
            pids = [r[0] for r in c.execute(
                """SELECT p.id FROM workspace_publications wp JOIN publications p ON p.id=wp.publication_id
                   WHERE wp.workspace_id=? AND p.fulltext_state IN ('not_attempted','download_failed')
                   ORDER BY p.cited_by_count DESC LIMIT ?""", (wid, limit))]
    counts: dict[str, int] = {}
    ingested: list[str] = []
    pending: list[str] = []          # indexed in batches of 10
    for n_done, (pid, res) in enumerate(fetch_many(pids), 1):
        state = res.get("state", "unknown")
        counts[state] = counts.get(state, 0) + 1
        if state == "ingested" and not res.get("skipped"):
            ingested.append(pid)
            pending.append(pid)
        ctx.progress(n_done / len(pids), f"{service.get_publication(pid)['title'][:70]} → {state}")
        if len(pending) >= 10:
            after_ingest(pending)
            pending = []
    after_ingest(pending)
    return {"attempted": len(pids), "states": counts, "ingested": ingested}


@handler("ingest_upload")
def ingest_upload_job(ctx: JobContext) -> dict:
    pid = ctx.params["publication_id"]
    res = ingest_pdf(pid, Path(ctx.params["path"]))
    ctx.progress(0.9, f"parsed: {res}")
    after_ingest([pid])
    return res


@handler("refresh")
def refresh_job(ctx: JobContext) -> dict:
    wid = ctx.workspace_id
    before = set(service.workspace_publication_ids(wid))
    result = harvesting.harvest(wid, progress=lambda p, m: ctx.progress(p * 0.5, m))
    new = [p for p in service.workspace_publication_ids(wid) if p not in before]
    ctx.progress(0.5, f"{len(new)} new papers; fetching open-access copies")
    to_fetch = new[:40]
    for n_done, (pid, res) in enumerate(fetch_many(to_fetch), 1):
        ctx.progress(0.5 + 0.45 * n_done / len(to_fetch), f"{service.get_publication(pid)['title'][:70]} → {res['state']}")
    after_ingest(to_fetch)
    with get_conn() as c:
        c.execute("UPDATE workspaces SET last_refreshed_at=? WHERE id=?", (now(), wid))
    return {**result, "new_publication_ids": new}


@handler("review")
def review_job(ctx: JobContext) -> dict:
    """Write (or rewrite) the workspace's literature review with its gap analysis."""
    from ..insights import review

    rv = review.build(ctx.workspace_id, progress=ctx.progress)
    return {"review_id": rv["id"], "version": rv["version"]}


@handler("reindex")
def reindex_job(ctx: JobContext) -> dict:
    """Catch the search index up with the library (e.g. the app was closed while papers were downloading)."""
    idx = rebuild(ctx.workspace_id, progress=ctx.progress)
    return {"passages": len(idx.ids)}

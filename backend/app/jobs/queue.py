"""In-process job queue: a worker thread polls the jobs table. The UI polls /jobs/{id}.
Swap for RQ/Celery + Redis only when one process is no longer enough."""
from __future__ import annotations

import json
import logging
import threading
import time
import traceback
from typing import Any, Callable

from ..db import get_conn, new_id, now, one, rows

log = logging.getLogger(__name__)
Handler = Callable[["JobContext"], dict]
HANDLERS: dict[str, Handler] = {}


def handler(kind: str):
    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn
    return deco


class JobContext:
    def __init__(self, job: dict):
        self.job = job
        self.id = job["id"]
        self.workspace_id = job.get("workspace_id")
        self.params = job.get("params") or {}

    def progress(self, frac: float, message: str = "") -> None:
        with get_conn() as c:
            if message:
                c.execute("UPDATE jobs SET progress=?, log=log || ? WHERE id=?",
                          (round(max(0.0, min(1.0, frac)), 3), f"[{time.strftime('%H:%M:%S')}] {message}\n", self.id))
            else:
                c.execute("UPDATE jobs SET progress=? WHERE id=?", (round(frac, 3), self.id))


def enqueue(kind: str, workspace_id: str | None = None, **params: Any) -> dict:
    from . import handlers  # noqa: F401  (registers the built-in handlers)

    if kind not in HANDLERS:
        raise ValueError(f"unknown job kind {kind}")
    jid = new_id()
    with get_conn() as c:
        c.execute("INSERT INTO jobs (id,workspace_id,kind,params_json,status,created_at) VALUES (?,?,?,?, 'queued', ?)",
                  (jid, workspace_id, kind, json.dumps(params), now()))
    _wake.set()
    return get_job(jid)


def get_job(jid: str) -> dict | None:
    with get_conn() as c:
        return one(c, "SELECT * FROM jobs WHERE id=?", (jid,))


def list_jobs(workspace_id: str | None = None, limit: int = 50) -> list[dict]:
    """Recent jobs without their log, which can be long; /jobs/{id} has it."""
    sql = "SELECT id, workspace_id, kind, params_json, status, progress, result_json, created_at, started_at, finished_at FROM jobs"
    with get_conn() as c:
        if workspace_id:
            return rows(c, f"{sql} WHERE workspace_id=? ORDER BY created_at DESC LIMIT ?", (workspace_id, limit))
        return rows(c, f"{sql} ORDER BY created_at DESC LIMIT ?", (limit,))


# Network-bound jobs (downloads, harvests) run in their own lane so analysis jobs
# such as a literature review don't wait behind dozens of PDF downloads.
NETWORK_KINDS = ("harvest", "fetch_oa", "refresh", "ingest_upload")


def run_one(lane: str | None = None) -> bool:
    """Claim and run the oldest queued job (optionally only one lane's kinds). False when none is queued."""
    marks = ",".join("?" * len(NETWORK_KINDS))
    where = {"network": f" AND kind IN ({marks})", "analysis": f" AND kind NOT IN ({marks})"}.get(lane or "", "")
    params = NETWORK_KINDS if lane in ("network", "analysis") else ()
    with get_conn() as c:
        job = one(c, f"SELECT * FROM jobs WHERE status='queued'{where} ORDER BY created_at LIMIT 1", params)
        if not job:
            return False
        claimed = c.execute("UPDATE jobs SET status='running', started_at=? WHERE id=? AND status='queued'",
                            (now(), job["id"])).rowcount
    if not claimed:
        return True
    from . import handlers  # noqa: F401

    ctx = JobContext(job)
    try:
        result = HANDLERS[job["kind"]](ctx)
        with get_conn() as c:
            c.execute("UPDATE jobs SET status='done', progress=1, result_json=?, finished_at=? WHERE id=?",
                      (json.dumps(result or {}), now(), job["id"]))
    except Exception as e:
        log.exception("job %s failed", job["id"])
        ctx.progress(1.0, f"failed: {e}")
        with get_conn() as c:
            c.execute("UPDATE jobs SET status='failed', result_json=?, finished_at=? WHERE id=?",
                      (json.dumps({"error": str(e), "trace": traceback.format_exc()[-2000:]}), now(), job["id"]))
    return True


def drain(max_jobs: int = 100) -> int:
    """Run queued jobs synchronously (tests, CLI)."""
    n = 0
    while n < max_jobs and run_one():
        n += 1
    return n


_wake = threading.Event()
_stop = threading.Event()
_threads: list[threading.Thread] = []


def _loop(lane: str) -> None:
    from .scheduler import due_refreshes

    last_sched = 0.0
    while not _stop.is_set():
        try:
            if lane == "network" and time.time() - last_sched > 300:
                due_refreshes()
                last_sched = time.time()
            if not run_one(lane):
                _wake.wait(2.0)
                _wake.clear()
        except Exception:
            log.exception("worker loop error")
            time.sleep(2)


def start_worker() -> None:
    if any(t.is_alive() for t in _threads):
        return
    with get_conn() as c:  # jobs interrupted by a restart go back in the queue
        c.execute("UPDATE jobs SET status='queued' WHERE status='running'")
    _stop.clear()
    _threads.clear()
    for lane in ("network", "analysis"):
        t = threading.Thread(target=_loop, args=(lane,), name=f"lumen-worker-{lane}", daemon=True)
        t.start()
        _threads.append(t)


def stop_worker() -> None:
    _stop.set()
    _wake.set()

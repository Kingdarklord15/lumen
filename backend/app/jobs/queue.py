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
    with get_conn() as c:
        if workspace_id:
            return rows(c, "SELECT * FROM jobs WHERE workspace_id=? ORDER BY created_at DESC LIMIT ?", (workspace_id, limit))
        return rows(c, "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,))


def run_one() -> bool:
    """Claim and run the oldest queued job. Returns False when the queue is empty."""
    with get_conn() as c:
        job = one(c, "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1")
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
_thread: threading.Thread | None = None


def _loop() -> None:
    from .scheduler import due_refreshes

    last_sched = 0.0
    while not _stop.is_set():
        try:
            if time.time() - last_sched > 300:
                due_refreshes()
                last_sched = time.time()
            if not run_one():
                _wake.wait(2.0)
                _wake.clear()
        except Exception:
            log.exception("worker loop error")
            time.sleep(2)


def start_worker() -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    with get_conn() as c:  # jobs interrupted by a restart go back in the queue
        c.execute("UPDATE jobs SET status='queued' WHERE status='running'")
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="lumen-worker", daemon=True)
    _thread.start()


def stop_worker() -> None:
    _stop.set()
    _wake.set()

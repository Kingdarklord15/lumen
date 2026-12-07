"""Queues refresh jobs for workspaces whose weekly/monthly schedule is due."""
from __future__ import annotations

import time

from ..db import get_conn, rows

PERIOD = {"weekly": 7 * 86400, "monthly": 30 * 86400}


def due_refreshes(at: float | None = None) -> list[str]:
    from .queue import enqueue

    t = at or time.time()
    queued = []
    with get_conn() as c:
        wss = rows(c, "SELECT id, refresh_schedule, last_refreshed_at, created_at FROM workspaces WHERE refresh_schedule IN ('weekly','monthly')")
        pending = {r[0] for r in c.execute("SELECT workspace_id FROM jobs WHERE kind='refresh' AND status IN ('queued','running')")}
    for ws in wss:
        last = ws["last_refreshed_at"] or ws["created_at"]
        if t - last >= PERIOD[ws["refresh_schedule"]] and ws["id"] not in pending:
            enqueue("refresh", ws["id"])
            queued.append(ws["id"])
    return queued

"""Conversation memory: chats are stored per workspace so follow-up questions
("what about its limitations?") can be resolved against earlier turns."""
from __future__ import annotations

import json
import re

from ..db import get_conn, new_id, now, one, rows

HISTORY_TURNS = 6          # messages passed to the model as context
TAG_RE = re.compile(r"\s*\[E\d+(?:\s*,\s*E\d+)*\]")


class NotFound(KeyError):
    pass


def create(workspace_id: str, title: str, scope: list[str] | None = None) -> dict:
    cid = new_id()
    t = now()
    with get_conn() as c:
        c.execute("INSERT INTO conversations (id,workspace_id,title,scope_json,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                  (cid, workspace_id, title[:120] or "New chat", json.dumps(scope or []), t, t))
    return get(cid)


def get(cid: str) -> dict:
    with get_conn() as c:
        conv = one(c, "SELECT * FROM conversations WHERE id=?", (cid,))
    if not conv:
        raise NotFound(cid)
    return conv


def list_for(workspace_id: str, limit: int = 50) -> list[dict]:
    with get_conn() as c:
        return rows(c, """SELECT cv.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=cv.id) AS n_messages
                          FROM conversations cv WHERE workspace_id=? ORDER BY updated_at DESC LIMIT ?""", (workspace_id, limit))


def messages(cid: str) -> list[dict]:
    with get_conn() as c:
        return rows(c, "SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at, rowid", (cid,))


def add(cid: str, role: str, content: str, payload: dict | None = None) -> dict:
    mid = new_id()
    t = now()
    with get_conn() as c:
        c.execute("INSERT INTO messages (id,conversation_id,role,content,payload_json,created_at) VALUES (?,?,?,?,?,?)",
                  (mid, cid, role, content, json.dumps(payload or {}), t))
        c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (t, cid))
    return {"id": mid, "conversation_id": cid, "role": role, "content": content, "payload": payload or {}, "created_at": t}


def rename(cid: str, title: str) -> dict:
    with get_conn() as c:
        c.execute("UPDATE conversations SET title=? WHERE id=?", (title[:120], cid))
    return get(cid)


def delete(cid: str) -> None:
    with get_conn() as c:
        c.execute("DELETE FROM conversations WHERE id=?", (cid,))


def history(cid: str | None, turns: int = HISTORY_TURNS) -> list[dict]:
    """Recent turns as chat messages. Old evidence tags are stripped: they pointed at
    passages from earlier turns and would confuse the numbering of new evidence."""
    if not cid:
        return []
    out = []
    for m in messages(cid)[-turns:]:
        text = TAG_RE.sub("", m["content"]).strip()
        if text:
            out.append({"role": m["role"], "content": text[:2000]})
    return out

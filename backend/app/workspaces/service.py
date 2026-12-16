"""Workspace + publication persistence."""
from __future__ import annotations

import json
import shutil
from typing import Any

from ..config import settings
from ..db import get_conn, new_id, now, one, rows
from ..harvesters.base import Work, normalize_title
from .rules import WORKSPACE_TYPES, VerificationRules


class NotFound(LookupError):
    pass


# ---------- workspaces ----------

def create_workspace(name: str, type: str, *, description: str = "", seed: dict | None = None,
                     rules: dict | None = None, domain_prompt: str = "", refresh_schedule: str = "off") -> dict:
    if type not in WORKSPACE_TYPES:
        raise ValueError(f"type must be one of {WORKSPACE_TYPES}")
    if refresh_schedule not in ("off", "weekly", "monthly"):
        raise ValueError("refresh_schedule must be off, weekly or monthly")
    wid = new_id()
    rules_obj = VerificationRules.from_dict(rules)
    with get_conn() as c:
        c.execute(
            "INSERT INTO workspaces (id,name,type,description,seed_json,rules_json,domain_prompt,refresh_schedule,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (wid, name.strip(), type, description, json.dumps(seed or {}), json.dumps(rules_obj.to_dict()),
             domain_prompt, refresh_schedule, now()),
        )
    return get_workspace(wid)


def get_workspace(wid: str) -> dict:
    with get_conn() as c:
        ws = one(c, "SELECT * FROM workspaces WHERE id=?", (wid,))
    if not ws:
        raise NotFound(f"workspace {wid} not found")
    ws["rules"] = VerificationRules.from_dict(ws.get("rules")).to_dict()
    return ws


def list_workspaces() -> list[dict]:
    with get_conn() as c:
        return rows(c, """
            SELECT w.*, COUNT(wp.publication_id) AS paper_count,
                   SUM(CASE WHEN p.fulltext_state='ingested' THEN 1 ELSE 0 END) AS fulltext_count
            FROM workspaces w
            LEFT JOIN workspace_publications wp ON wp.workspace_id = w.id
            LEFT JOIN publications p ON p.id = wp.publication_id
            GROUP BY w.id ORDER BY w.created_at DESC""")


def update_workspace(wid: str, **fields: Any) -> dict:
    get_workspace(wid)
    allowed = {"name", "description", "domain_prompt", "refresh_schedule", "seed", "rules"}
    sets, vals = [], []
    for k, v in fields.items():
        if k not in allowed or v is None:
            continue
        if k == "rules":
            v = json.dumps(VerificationRules.from_dict(v).to_dict())
            k = "rules_json"
        elif k == "seed":
            v = json.dumps(v)
            k = "seed_json"
        sets.append(f"{k}=?")
        vals.append(v)
    if sets:
        with get_conn() as c:
            c.execute(f"UPDATE workspaces SET {', '.join(sets)} WHERE id=?", (*vals, wid))
    return get_workspace(wid)


def delete_workspace(wid: str) -> None:
    """Delete a workspace with its jobs, reviews, chats and search index. The papers themselves stay."""
    get_workspace(wid)
    with get_conn() as c:
        for table in ("workspace_publications", "jobs", "reviews"):
            c.execute(f"DELETE FROM {table} WHERE workspace_id=?", (wid,))
        c.execute("DELETE FROM members WHERE lab_workspace_id=? OR researcher_workspace_id=?", (wid, wid))
        c.execute("DELETE FROM workspaces WHERE id=?", (wid,))      # its chats are deleted with it (ON DELETE CASCADE)
    shutil.rmtree(settings.workspace_dir(wid), ignore_errors=True)


# ---------- publications ----------

def _find_existing(c, w: Work) -> dict | None:
    if w.get("doi"):
        p = one(c, "SELECT * FROM publications WHERE doi=?", (w["doi"],))
        if p:
            return p
    if w.get("openalex_id"):
        p = one(c, "SELECT * FROM publications WHERE openalex_id=?", (w["openalex_id"],))
        if p:
            return p
    title_key = normalize_title(w.get("title", ""))
    if len(title_key) > 20:          # short titles ("Introduction") are too common to match on
        return one(c, "SELECT * FROM publications WHERE title_key=? AND (year IS ? OR year IS NULL)",
                   (title_key, w.get("year")))
    return None


_JSON_FIELDS = {"authors", "concepts", "referenced_works"}
_PLAIN_FIELDS = ("doi", "openalex_id", "s2_id", "title", "abstract", "year", "venue", "cited_by_count",
                 "oa_status", "oa_pdf_url", "source_api")


def upsert_publication(w: Work) -> str:
    """Insert or enrich a publication; returns its id. A paper is stored once."""
    with get_conn() as c:
        existing = _find_existing(c, w)
        if existing:
            updates: dict[str, Any] = {}
            for k in _PLAIN_FIELDS:
                v = w.get(k)
                if v not in (None, "", 0, "unknown") and existing.get(k) in (None, "", 0, "unknown"):
                    updates[k] = v
            for k in _JSON_FIELDS:
                if w.get(k) and not existing.get(k):
                    updates[f"{k}_json"] = json.dumps(w[k])
            if updates:
                # avoid UNIQUE clashes when another row already owns the doi/openalex id
                for key in ("doi", "openalex_id"):
                    if key in updates and one(c, f"SELECT id FROM publications WHERE {key}=?", (updates[key],)):
                        updates.pop(key)
                if updates:
                    c.execute(f"UPDATE publications SET {', '.join(f'{k}=?' for k in updates)} WHERE id=?",
                              (*updates.values(), existing["id"]))
            return existing["id"]
        pid = new_id()
        c.execute(
            "INSERT INTO publications (id,doi,openalex_id,s2_id,title,abstract,year,venue,authors_json,concepts_json,"
            "cited_by_count,referenced_works_json,oa_status,oa_pdf_url,source_api,title_key,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, w.get("doi"), w.get("openalex_id"), w.get("s2_id"), w.get("title") or "(untitled)",
             w.get("abstract", ""), w.get("year"), w.get("venue", ""), json.dumps(w.get("authors") or []),
             json.dumps(w.get("concepts") or []), w.get("cited_by_count") or 0,
             json.dumps(w.get("referenced_works") or []), w.get("oa_status") or "unknown", w.get("oa_pdf_url"),
             w.get("source_api", ""), normalize_title(w.get("title") or "(untitled)"), now()),
        )
        return pid


def link_publication(wid: str, pid: str, *, score: float | None = None, added_by: str = "harvest") -> bool:
    """Returns True when the paper is new to this workspace."""
    with get_conn() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO workspace_publications (workspace_id,publication_id,verification_score,added_by,added_at)"
            " VALUES (?,?,?,?,?)", (wid, pid, score, added_by, now()))
        return cur.rowcount > 0


def unlink_publication(wid: str, pid: str) -> None:
    with get_conn() as c:
        c.execute("DELETE FROM workspace_publications WHERE workspace_id=? AND publication_id=?", (wid, pid))


def get_publication(pid: str) -> dict:
    with get_conn() as c:
        p = one(c, "SELECT * FROM publications WHERE id=?", (pid,))
    if not p:
        raise NotFound(f"publication {pid} not found")
    return p


def set_publication_fields(pid: str, **fields: Any) -> None:
    if not fields:
        return
    with get_conn() as c:
        c.execute(f"UPDATE publications SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), pid))


# Everything a list of papers needs. Left out: the reference list, which is long and only used for one paper at a time.
_LIST_COLUMNS = ", ".join(f"p.{col}" for col in (
    "id", "doi", "openalex_id", "title", "abstract", "year", "venue", "authors_json", "concepts_json", "cited_by_count",
    "oa_status", "oa_pdf_url", "fulltext_state", "source_api", "created_at"))


def workspace_publications(wid: str, *, q: str = "", oa: str = "", fulltext: str = "", year_from: int | None = None,
                           limit: int = 200, offset: int = 0, sort: str = "year") -> dict:
    where, params = ["wp.workspace_id=?"], [wid]
    if q:
        where.append("(p.title LIKE ? OR p.abstract LIKE ? OR p.authors_json LIKE ?)")
        params += [f"%{q}%"] * 3
    if oa:
        where.append("p.oa_status=?")
        params.append(oa)
    if fulltext:
        where.append("p.fulltext_state=?")
        params.append(fulltext)
    if year_from:
        where.append("p.year>=?")
        params.append(year_from)
    order = {"year": "p.year DESC", "cited": "p.cited_by_count DESC", "added": "wp.added_at DESC",
             "score": "wp.verification_score DESC"}.get(sort, "p.year DESC")
    sql_where = " AND ".join(where)
    with get_conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM workspace_publications wp JOIN publications p ON p.id=wp.publication_id WHERE {sql_where}", params).fetchone()[0]
        items = rows(c, f"""SELECT {_LIST_COLUMNS}, wp.verification_score, wp.added_by, wp.added_at
                            FROM workspace_publications wp JOIN publications p ON p.id=wp.publication_id
                            WHERE {sql_where} ORDER BY {order} LIMIT ? OFFSET ?""", (*params, limit, offset))
    return {"total": total, "items": items}


def workspace_publication_ids(wid: str) -> list[str]:
    with get_conn() as c:
        return [r[0] for r in c.execute("SELECT publication_id FROM workspace_publications WHERE workspace_id=?", (wid,))]


def workspace_stats(wid: str) -> dict:
    with get_conn() as c:
        base = "FROM workspace_publications wp JOIN publications p ON p.id=wp.publication_id WHERE wp.workspace_id=?"
        total = c.execute(f"SELECT COUNT(*) {base}", (wid,)).fetchone()[0]
        fulltext = c.execute(f"SELECT COUNT(*) {base} AND p.fulltext_state='ingested'", (wid,)).fetchone()[0]
        oa = c.execute(f"SELECT COUNT(*) {base} AND p.oa_status NOT IN ('closed','unknown')", (wid,)).fetchone()[0]
        cites = c.execute(f"SELECT COALESCE(SUM(p.cited_by_count),0) {base}", (wid,)).fetchone()[0]
        by_year = [dict(r) for r in c.execute(f"SELECT p.year AS year, COUNT(*) AS n {base} AND p.year IS NOT NULL GROUP BY p.year ORDER BY p.year", (wid,))]
        states = {r[0]: r[1] for r in c.execute(f"SELECT p.fulltext_state, COUNT(*) {base} GROUP BY p.fulltext_state", (wid,))}
        figures = c.execute("SELECT COUNT(*) FROM figures f JOIN workspace_publications wp ON wp.publication_id=f.publication_id WHERE wp.workspace_id=?", (wid,)).fetchone()[0]
        chunks = c.execute("SELECT COUNT(*) FROM chunks ch JOIN workspace_publications wp ON wp.publication_id=ch.publication_id WHERE wp.workspace_id=?", (wid,)).fetchone()[0]
    return {"papers": total, "fulltext": fulltext, "open_access": oa, "citations": cites, "figures": figures,
            "chunks": chunks, "by_year": by_year, "fulltext_states": states}

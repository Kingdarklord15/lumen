"""Claim Check: decompose → retrieve (acquiring open-access papers if needed) → stance → verdict."""
from __future__ import annotations

import json

from ..agent.research_agent import Trace, acquire, is_weak
from ..db import get_conn, new_id, now, rows
from ..search import hybrid
from ..workspaces import service
from .decomposer import decompose
from .stance import stance

LIBRARY_NAME = "Claim Check library"


def claim_workspace() -> str:
    """Claims checked without a workspace collect their evidence in one library workspace."""
    for ws in service.list_workspaces():
        if ws["type"] == "library" and ws["name"] == LIBRARY_NAME:
            return ws["id"]
    return service.create_workspace(LIBRARY_NAME, "library",
                                    description="Papers gathered while checking claims")["id"]


def label(stances: list[dict]) -> str:
    sup = sum(1 for s in stances if s["stance"] == "support")
    con = sum(1 for s in stances if s["stance"] == "contradict")
    if not sup and not con:
        return "No evidence"
    if sup and con:
        return "Mixed" if min(sup, con) / max(sup, con) >= 0.34 else ("Supported" if sup > con else "Contradicted")
    return "Supported" if sup else "Contradicted"


def overall(labels: list[str]) -> str:
    s = set(labels)
    if s == {"Supported"}:
        return "Supported"
    if s == {"Contradicted"}:
        return "Contradicted"
    if s == {"No evidence"}:
        return "No evidence"
    return "Mixed"


def check_atomic(wid: str, claim: str, trace: Trace, allow_acquire: bool = True) -> dict:
    hits = hybrid.search(wid, claim, k=6)
    weak, why = is_weak(hits)
    if weak and allow_acquire:
        trace.add("acquire", f"“{claim[:60]}”: {why}")
        acquire(wid, claim, trace)
        hits = hybrid.search(wid, claim, k=6)
    st = stance(claim, [h.text for h in hits])
    evidence = [{"publication_id": h.publication_id, "title": h.title, "year": h.year, "doi": h.doi, "page": h.page,
                 "is_fulltext": h.is_fulltext, **s} for h, s in zip(hits, st) if s["stance"] != "neutral"]
    return {"claim": claim, "verdict": label(st), "evidence": evidence}


def check_claim(text: str, workspace_id: str | None = None, allow_acquire: bool = True) -> dict:
    wid = workspace_id or claim_workspace()
    trace = Trace()
    atoms = decompose(text)
    trace.add("decompose", f"{len(atoms)} atomic claim(s)", claims=atoms)
    results = [check_atomic(wid, a, trace, allow_acquire) for a in atoms]
    verdict = overall([r["verdict"] for r in results])
    cid = new_id()
    with get_conn() as c:
        c.execute("INSERT INTO claims (id,workspace_id,text,verdict,evidence_json,created_at) VALUES (?,?,?,?,?,?)",
                  (cid, workspace_id, text, verdict, json.dumps(results), now()))
    return {"id": cid, "text": text, "verdict": verdict, "claims": results, "workspace_id": wid, "trace": trace.steps}


def list_claims(limit: int = 50) -> list[dict]:
    with get_conn() as c:
        return rows(c, "SELECT * FROM claims ORDER BY created_at DESC LIMIT ?", (limit,))


def get_claim(cid: str) -> dict | None:
    with get_conn() as c:
        r = rows(c, "SELECT * FROM claims WHERE id=?", (cid,))
    if not r:
        return None
    d = r[0]
    d["claims"] = d.pop("evidence")
    return d

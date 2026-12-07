"""Per-workspace indexes: one dense index (vector_index.npz) and one BM25 index (bm25.pkl).
The dense index is appended incrementally; BM25 is rebuilt after each ingest batch.
Both are guarded by a per-workspace lock (file lock when `filelock` is installed)."""
from __future__ import annotations

import pickle
import threading
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from ..config import settings
from ..db import get_conn
from .bm25 import BM25
from .embedder import get_embedder

_locks: dict[str, threading.RLock] = {}
_cache: dict[str, tuple[float, "WorkspaceIndex"]] = {}
_guard = threading.Lock()


@contextmanager
def ws_lock(wid: str):
    with _guard:
        lk = _locks.setdefault(wid, threading.RLock())
    with lk:
        try:
            from filelock import FileLock  # type: ignore

            with FileLock(str(settings.workspace_dir(wid) / ".index.lock"), timeout=120):
                yield
        except ImportError:
            yield


def _paths(wid: str) -> tuple[Path, Path]:
    d = settings.workspace_dir(wid)
    return d / "vector_index.npz", d / "bm25.pkl"


def workspace_units(wid: str, only_pids: list[str] | None = None) -> list[tuple[str, str]]:
    """(unit_id, text) for every searchable unit: full-text chunks, or the abstract
    as a stand-in when a paper has no full text yet."""
    with get_conn() as c:
        sql_pubs = "SELECT p.id, p.title, p.abstract, p.fulltext_state FROM workspace_publications wp JOIN publications p ON p.id=wp.publication_id WHERE wp.workspace_id=?"
        pubs = c.execute(sql_pubs, (wid,)).fetchall()
        if only_pids is not None:
            keep = set(only_pids)
            pubs = [p for p in pubs if p["id"] in keep]
        units: list[tuple[str, str]] = []
        for p in pubs:
            if p["fulltext_state"] == "ingested":
                for ch in c.execute("SELECT id, text, section FROM chunks WHERE publication_id=? ORDER BY seq", (p["id"],)):
                    units.append((ch["id"], f"{p['title']} — {ch['section']}\n{ch['text']}"))
            elif p["title"]:
                units.append((f"abs:{p['id']}", f"{p['title']}\n{p['abstract'] or ''}"))
    return units


class WorkspaceIndex:
    def __init__(self, ids: list[str], vectors: np.ndarray, bm25: BM25, embedder: str):
        self.ids, self.vectors, self.bm25, self.embedder = ids, vectors, bm25, embedder

    def dense_search(self, qv: np.ndarray, k: int = 50) -> list[tuple[str, float]]:
        if not self.ids:
            return []
        sims = self.vectors @ qv
        top = np.argsort(-sims)[:k]
        return [(self.ids[i], float(sims[i])) for i in top]


def rebuild(wid: str) -> WorkspaceIndex:
    """Full rebuild (used after a harvest, or when the embedder changes)."""
    emb = get_embedder()
    with ws_lock(wid):
        units = workspace_units(wid)
        ids = [u[0] for u in units]
        texts = [u[1] for u in units]
        vecs = emb.embed(texts) if texts else np.zeros((0, emb.dim), dtype=np.float32)
        bm = BM25().build(ids, texts)
        _save(wid, ids, vecs, bm, emb.name)
        idx = WorkspaceIndex(ids, vecs, bm, emb.name)
        _cache.pop(wid, None)
        return idx


def append_publications(wid: str, pids: list[str]) -> None:
    """Incremental: drop the papers' old units, embed only their new units, rebuild BM25."""
    emb = get_embedder()
    with ws_lock(wid):
        idx = load(wid, use_cache=False)
        if idx is None or idx.embedder != emb.name:
            rebuild(wid)
            return
        pidset = set(pids)
        new_units = workspace_units(wid, only_pids=pids)
        with get_conn() as c:
            stale = {r[0] for r in c.execute(
                f"SELECT id FROM chunks WHERE publication_id IN ({','.join('?' * len(pids))})", pids)} if pids else set()
        stale |= {f"abs:{p}" for p in pidset}
        keep = [i for i, uid in enumerate(idx.ids) if uid not in stale]
        ids = [idx.ids[i] for i in keep] + [u[0] for u in new_units]
        vecs = np.vstack([idx.vectors[keep] if keep else np.zeros((0, emb.dim), dtype=np.float32),
                          emb.embed([u[1] for u in new_units]) if new_units else np.zeros((0, emb.dim), dtype=np.float32)])
        all_units = dict(workspace_units(wid))
        bm = BM25().build(ids, [all_units.get(i, "") for i in ids])
        _save(wid, ids, vecs, bm, emb.name)
        _cache.pop(wid, None)


def _save(wid: str, ids: list[str], vecs: np.ndarray, bm: BM25, embedder: str) -> None:
    vpath, bpath = _paths(wid)
    tmp = vpath.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, ids=np.array(ids, dtype=object), vectors=vecs.astype(np.float32), embedder=np.array(embedder))
    tmp.replace(vpath)
    with open(bpath.with_suffix(".tmp"), "wb") as f:
        pickle.dump(bm, f)
    bpath.with_suffix(".tmp").replace(bpath)


def load(wid: str, use_cache: bool = True) -> WorkspaceIndex | None:
    vpath, bpath = _paths(wid)
    if not vpath.exists() or not bpath.exists():
        return None
    mtime = vpath.stat().st_mtime
    if use_cache and wid in _cache and _cache[wid][0] == mtime:
        return _cache[wid][1]
    data = np.load(vpath, allow_pickle=True)
    with open(bpath, "rb") as f:
        bm = pickle.load(f)  # our own file, written by _save
    idx = WorkspaceIndex(list(data["ids"]), data["vectors"], bm, str(data["embedder"]))
    _cache[wid] = (mtime, idx)
    return idx


def get_or_build(wid: str) -> WorkspaceIndex:
    idx = load(wid)
    if idx is None or idx.embedder != get_embedder().name:
        idx = rebuild(wid)
    return idx

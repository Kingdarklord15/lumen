"""The search index of each workspace: a vector for every passage (search by meaning) and a BM25
keyword index (search by words). Both are saved in the workspace's folder.

There is one way to update it: `rebuild`. It lists everything that should be searchable and gets the
vectors from `embed_texts`, which only computes the ones it doesn't have yet. That matters: turning
text into vectors is by far the slowest step in Lumen.
Before each search, `stale_publications` checks that the index still matches the library, so papers
that were added, read or removed in the meantime are picked up by themselves."""
from __future__ import annotations

import hashlib
import pickle
from pathlib import Path
from typing import Callable

import numpy as np
from filelock import FileLock, Timeout

from ..config import settings
from ..db import get_conn
from .bm25 import BM25
from .embedder import get_embedder

Progress = Callable[[float, str], None]

EMBED_BATCH = 64           # texts embedded between two progress updates
SYNC_REPAIR_MAX = 10       # up to this many out-of-date papers are fixed during a search; more go to a background job


class WorkspaceIndex:
    """One row per searchable passage; `ids`, `papers` and `vectors` are in the same order."""

    def __init__(self, ids: list[str], papers: list[str], vectors: np.ndarray, bm25: BM25, embedder: str):
        self.ids, self.vectors, self.bm25, self.embedder = ids, vectors, bm25, embedder
        self.papers = np.array(papers, dtype=str)                       # which paper each passage belongs to
        self.kinds = {p: _kind(uid) for uid, p in zip(ids, papers)}     # paper → "abstract" | "fulltext"


_cache: dict[str, tuple[float, WorkspaceIndex]] = {}      # workspace id → (file time, index)
_recent: dict[tuple[str, str], np.ndarray] = {}           # (embedder, fingerprint) → vector made since the last save


def _kind(unit_id: str) -> str:
    return "abstract" if unit_id.startswith("abs:") else "fulltext"


def _paths(wid: str) -> tuple[Path, Path]:
    d = settings.workspace_dir(wid)
    return d / "vector_index.npz", d / "bm25.pkl"


def _fingerprint(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=8).hexdigest()


# ---------- what should be searchable ----------

def abstract_text(title: str, abstract: str | None) -> str:
    """The searchable text of a paper whose full text Lumen hasn't read."""
    return f"{title}\n{abstract or ''}"


_PAPERS_SQL = """
    SELECT p.id, p.title, p.abstract,
           p.fulltext_state = 'ingested' AND EXISTS (SELECT 1 FROM chunks WHERE publication_id = p.id) AS has_text
    FROM workspace_publications wp JOIN publications p ON p.id = wp.publication_id
    WHERE wp.workspace_id = ?"""


def workspace_units(wid: str) -> list[tuple[str, str, str]]:
    """(passage id, paper id, text) for everything searchable: the full-text passages of papers
    Lumen has read, or the abstract for the others."""
    units: list[tuple[str, str, str]] = []
    with get_conn() as c:
        for pid, title, abstract, has_text in c.execute(_PAPERS_SQL, (wid,)).fetchall():
            if has_text:
                chunks = c.execute("SELECT id, section, text FROM chunks WHERE publication_id=? ORDER BY seq", (pid,))
                units += [(cid, pid, f"{title} — {section}\n{text}") for cid, section, text in chunks]
            elif title:
                units.append((f"abs:{pid}", pid, abstract_text(title, abstract)))
    return units


def stale_publications(wid: str, idx: WorkspaceIndex) -> list[str]:
    """Papers where the index and the library disagree: not indexed yet, read in full since the last
    update, or removed from the workspace."""
    with get_conn() as c:
        wanted = {pid: "fulltext" if has_text else "abstract"
                  for pid, title, _, has_text in c.execute(_PAPERS_SQL, (wid,)) if title or has_text}
    return sorted(pid for pid in wanted.keys() | idx.kinds.keys() if wanted.get(pid) != idx.kinds.get(pid))


# ---------- saving and loading ----------

def _save(wid: str, idx: WorkspaceIndex, fingerprints: list[str]) -> None:
    """Write to temporary files first, then swap them in, so a crash never leaves a half-written index."""
    vpath, bpath = _paths(wid)
    vtmp, btmp = vpath.with_suffix(".tmp.npz"), bpath.with_suffix(".tmp")
    np.savez(vtmp, ids=np.array(idx.ids, dtype=str), papers=idx.papers, fingerprints=np.array(fingerprints, dtype=str),
             vectors=idx.vectors, embedder=np.array(idx.embedder))
    btmp.write_bytes(pickle.dumps(idx.bm25))
    btmp.replace(bpath)
    vtmp.replace(vpath)
    _cache[wid] = (vpath.stat().st_mtime, idx)


def load(wid: str, use_cache: bool = True) -> WorkspaceIndex | None:
    """The saved index, or None when there isn't a usable one."""
    vpath, bpath = _paths(wid)
    if not vpath.exists() or not bpath.exists():
        return None
    mtime = vpath.stat().st_mtime
    if use_cache and wid in _cache and _cache[wid][0] == mtime:
        return _cache[wid][1]
    with np.load(vpath, allow_pickle=True) as data:
        if "papers" not in data:
            return None                                # saved by an older version of Lumen
        ids, papers, vectors = data["ids"].tolist(), data["papers"].tolist(), data["vectors"]
        embedder = str(data["embedder"])
    bm25 = pickle.loads(bpath.read_bytes())            # our own file, written by _save
    if bm25.ids != ids:
        return None                                    # the two files don't belong together
    idx = WorkspaceIndex(ids, papers, vectors, bm25, embedder)
    _cache[wid] = (mtime, idx)
    return idx


def _saved_vectors(wid: str, embedder: str, fingerprint_of: dict[str, str] | None = None) -> dict[str, np.ndarray]:
    """Fingerprint of a text → its vector, from the saved index.
    Older versions of Lumen didn't save fingerprints; for those, `fingerprint_of` (passage id → fingerprint) fills in."""
    vpath, _ = _paths(wid)
    if not vpath.exists():
        return {}
    with np.load(vpath, allow_pickle=True) as data:
        if str(data["embedder"]) != embedder:
            return {}                                  # vectors from different models can't be mixed
        ids, vectors = data["ids"].tolist(), data["vectors"]
        if "fingerprints" in data:
            fingerprints = data["fingerprints"].tolist()
        else:
            fingerprints = [(fingerprint_of or {}).get(uid, "") for uid in ids]
    return dict(zip(fingerprints, vectors))


# ---------- updating ----------

def embed_texts(wid: str, texts: list[str], saved: dict[str, np.ndarray] | None = None,
                progress: Progress | None = None) -> np.ndarray:
    """One vector per text. Texts this workspace has embedded before are looked up instead of computed again."""
    embedder = get_embedder()
    if saved is None:
        saved = _saved_vectors(wid, embedder.name)
    fingerprints = [_fingerprint(text) for text in texts]
    vectors = np.zeros((len(texts), embedder.dim), dtype=np.float32)
    missing = []
    for i, fingerprint in enumerate(fingerprints):
        known = saved.get(fingerprint)
        if known is None:
            known = _recent.get((embedder.name, fingerprint))
        if known is None:
            missing.append(i)
        else:
            vectors[i] = known
    for start in range(0, len(missing), EMBED_BATCH):
        batch = missing[start:start + EMBED_BATCH]
        vectors[batch] = embedder.embed([texts[i] for i in batch])
        for i in batch:
            _recent[embedder.name, fingerprints[i]] = vectors[i]
        if progress:
            done = start + len(batch)
            progress(done / len(missing), f"Indexed {done}/{len(missing)} new passages")
    return vectors


def rebuild(wid: str, progress: Progress | None = None, wait: bool = True) -> WorkspaceIndex | None:
    """Bring the index up to date and return it.
    Only one update runs at a time per workspace. With wait=False, return None if one is already running."""
    lock = FileLock(str(settings.workspace_dir(wid) / ".index.lock"))
    try:
        lock.acquire(timeout=-1 if wait else 0)
    except Timeout:
        return None
    try:
        return _rebuild(wid, progress)
    finally:
        lock.release()


def _rebuild(wid: str, progress: Progress | None) -> WorkspaceIndex:
    embedder = get_embedder()
    units = workspace_units(wid)
    texts = [text for _, _, text in units]
    ids = [uid for uid, _, _ in units]
    fingerprints = [_fingerprint(text) for text in texts]
    saved = _saved_vectors(wid, embedder.name, dict(zip(ids, fingerprints)))
    vectors = embed_texts(wid, texts, saved, progress)
    idx = WorkspaceIndex(ids, [pid for _, pid, _ in units], vectors, BM25().build(ids, texts), embedder.name)
    _save(wid, idx, fingerprints)
    _recent.clear()
    return idx


def get_or_build(wid: str) -> WorkspaceIndex:
    """The index to search with, updated first when that is quick."""
    idx = load(wid)
    if idx is None or idx.embedder != get_embedder().name:
        return rebuild(wid)  # type: ignore[return-value]
    stale = stale_publications(wid, idx)
    if len(stale) > SYNC_REPAIR_MAX:
        _queue_repair(wid)                             # a big catch-up: search the current index meanwhile
    elif stale:
        return rebuild(wid, wait=False) or idx         # already being updated? then use what we have
    return idx


def _queue_repair(wid: str) -> None:
    from ..jobs.queue import enqueue

    with get_conn() as c:
        busy = c.execute("SELECT 1 FROM jobs WHERE workspace_id=? AND kind='reindex' AND status IN ('queued','running')",
                         (wid,)).fetchone()
    if not busy:
        enqueue("reindex", wid)

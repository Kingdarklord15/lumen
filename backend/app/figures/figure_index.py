"""Global figure index (data/global/figure_index.npz) with hybrid scoring:
caption BM25 + caption text embedding + CLIP text→image (when CLIP is installed).
Reverse image search ranks by image-embedding similarity."""
from __future__ import annotations

import io
import threading
from dataclasses import dataclass

import numpy as np
from PIL import Image

from ..config import settings
from ..db import get_conn, rows
from ..search.bm25 import BM25
from ..search.embedder import embed_query, get_embedder
from ..search.ranking import rrf, top
from .clip_embedder import get_image_embedder

POOL = 100           # candidates per ranking
IMAGE_BATCH = 32     # images opened at the same time
_lock = threading.RLock()


@dataclass
class FigureIndex:
    """One row per figure; every field is in the same order."""
    ids: list[str]
    papers: np.ndarray           # which paper each figure belongs to
    img: np.ndarray              # image vectors
    cap: np.ndarray              # caption vectors
    captions: BM25


_cache: tuple[float, FigureIndex] | None = None          # (file time, index)


def _path():
    return settings.global_dir / "figure_index.npz"


def _read() -> dict | None:
    p = _path()
    if not p.exists():
        return None
    with np.load(p, allow_pickle=True) as d:
        return {"ids": d["ids"].tolist(), "img": d["img"], "cap": d["cap"], "img_model": str(d["img_model"]),
                "txt_model": str(d["txt_model"])}


def _save(ids: list[str], img: np.ndarray, cap: np.ndarray) -> None:
    tmp = _path().with_suffix(".tmp.npz")
    np.savez(tmp, ids=np.array(ids, dtype=str), img=img.astype(np.float32), cap=cap.astype(np.float32),
             img_model=np.array(get_image_embedder().name), txt_model=np.array(get_embedder().name))
    tmp.replace(_path())


def _open_image(path: str) -> Image.Image:
    try:
        with Image.open(path) as im:
            return im.convert("RGB")            # reads the pixels and closes the file
    except Exception:
        return Image.new("RGB", (32, 32), "white")


def _embed_figures(figs: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    """(image vectors, caption vectors). Images are opened a few at a time to save memory."""
    images, texts = get_image_embedder(), get_embedder()
    if not figs:
        return np.zeros((0, images.dim), dtype=np.float32), np.zeros((0, texts.dim), dtype=np.float32)
    img = [images.embed_images([_open_image(f["image_path"]) for f in figs[i:i + IMAGE_BATCH]])
           for i in range(0, len(figs), IMAGE_BATCH)]
    return np.vstack(img), texts.embed([f"{f['label']}: {f['caption']}" for f in figs])


def rebuild() -> int:
    with _lock:
        with get_conn() as c:
            figs = rows(c, "SELECT * FROM figures ORDER BY id")
        _save([f["id"] for f in figs], *_embed_figures(figs))
        return len(figs)


def add_publications(pids: list[str]) -> None:
    """Add the figures of newly read papers, and drop figures that no longer exist."""
    with _lock:
        old = _read()
        if old is None or old["img_model"] != get_image_embedder().name or old["txt_model"] != get_embedder().name:
            rebuild()
            return
        with get_conn() as c:
            new = rows(c, f"SELECT * FROM figures WHERE publication_id IN ({','.join('?' * len(pids))})", pids)
            alive = {r[0] for r in c.execute("SELECT id FROM figures")}
        new_ids = [f["id"] for f in new]
        keep = [i for i, fid in enumerate(old["ids"]) if fid in alive and fid not in set(new_ids)]
        if not new and len(keep) == len(old["ids"]):
            return                              # nothing changed
        img, cap = _embed_figures(new)
        _save([old["ids"][i] for i in keep] + new_ids, np.vstack([old["img"][keep], img]), np.vstack([old["cap"][keep], cap]))


def _get_index() -> FigureIndex:
    """The figure index, read from disk only when the file has changed."""
    global _cache
    with _lock:
        if not _path().exists():
            rebuild()
        mtime = _path().stat().st_mtime
        if _cache is None or _cache[0] != mtime:
            data = _read()
            with get_conn() as c:
                info = {r["id"]: r for r in rows(c, "SELECT id, publication_id, label, caption FROM figures")}
            found = [info.get(fid, {}) for fid in data["ids"]]
            _cache = (mtime, FigureIndex(
                ids=data["ids"], papers=np.array([f.get("publication_id", "") for f in found], dtype=str),
                img=data["img"], cap=data["cap"],
                captions=BM25().build(data["ids"], [f"{f.get('label', '')} {f.get('caption', '')}" for f in found])))
        return _cache[1]


def _in_workspace(idx: FigureIndex, workspace_id: str | None) -> np.ndarray | None:
    """True/False per figure: does it belong to this workspace? None means every figure counts."""
    if not workspace_id:
        return None
    with get_conn() as c:
        pids = [r[0] for r in c.execute("SELECT publication_id FROM workspace_publications WHERE workspace_id=?", (workspace_id,))]
    return np.isin(idx.papers, pids)


def _results(scored: list[tuple[str, float]]) -> list[dict]:
    """(figure id, score) pairs → what the page shows."""
    with get_conn() as c:
        info = {r["id"]: r for r in rows(c, f"""
            SELECT f.id, f.publication_id, f.page, f.label, f.caption, p.title AS paper_title, p.year, p.doi
            FROM figures f JOIN publications p ON p.id=f.publication_id
            WHERE f.id IN ({','.join('?' * len(scored))})""", [fid for fid, _ in scored])}
    return [{**info[fid], "score": score, "image_url": f"/api/figures/{fid}/image"} for fid, score in scored if fid in info]


def search_text(query: str, k: int = 24, workspace_id: str | None = None) -> list[dict]:
    idx = _get_index()
    if not idx.ids:
        return []
    allowed = _in_workspace(idx, workspace_id)
    rankings = [top(idx.captions.scores(query), POOL, allowed, above=0),
                top(idx.cap @ embed_query(query), POOL, allowed)]
    images = get_image_embedder()
    if images.supports_text:
        rankings.append(top(idx.img @ images.embed_texts([query])[0], POOL, allowed))
    ranked = sorted(rrf(rankings).items(), key=lambda x: -x[1])[:k]
    return _results([(idx.ids[i], round(s, 5)) for i, s in ranked])


def search_image(image_bytes: bytes, k: int = 24, workspace_id: str | None = None) -> list[dict]:
    idx = _get_index()
    if not idx.ids:
        return []
    similarity = idx.img @ get_image_embedder().embed_images([Image.open(io.BytesIO(image_bytes))])[0]
    return _results([(idx.ids[i], round(float(similarity[i]), 4))
                     for i in top(similarity, k, _in_workspace(idx, workspace_id))])

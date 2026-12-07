"""Global figure index (data/global/figure_index.npz) with hybrid scoring:
caption BM25 + caption text embedding + CLIP text→image (when CLIP is installed).
Reverse image search ranks by image-embedding similarity."""
from __future__ import annotations

import io
import threading

import numpy as np

from ..config import settings
from ..db import get_conn, rows
from ..search.bm25 import BM25
from ..search.embedder import get_embedder
from ..search.hybrid import rrf
from .clip_embedder import get_image_embedder

_lock = threading.RLock()


def _path():
    return settings.global_dir / "figure_index.npz"


def _all_figures() -> list[dict]:
    with get_conn() as c:
        return rows(c, """SELECT f.*, p.title AS paper_title, p.year, p.doi FROM figures f
                          JOIN publications p ON p.id=f.publication_id ORDER BY f.id""")


def _load() -> dict | None:
    p = _path()
    if not p.exists():
        return None
    d = np.load(p, allow_pickle=True)
    return {"ids": list(d["ids"]), "img": d["img"], "cap": d["cap"], "img_model": str(d["img_model"]),
            "txt_model": str(d["txt_model"])}


def _save(ids, img, cap, img_model, txt_model) -> None:
    tmp = _path().with_suffix(".tmp.npz")
    np.savez_compressed(tmp, ids=np.array(ids, dtype=object), img=img.astype(np.float32), cap=cap.astype(np.float32),
                        img_model=np.array(img_model), txt_model=np.array(txt_model))
    tmp.replace(_path())


def _embed_figs(figs: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    ie, te = get_image_embedder(), get_embedder()
    imgs = []
    for f in figs:
        try:
            from PIL import Image

            imgs.append(Image.open(f["image_path"]))
        except Exception:
            from PIL import Image

            imgs.append(Image.new("RGB", (32, 32), "white"))
    img = ie.embed_images(imgs) if imgs else np.zeros((0, ie.dim), dtype=np.float32)
    cap = te.embed([f"{f['label']}: {f['caption']}" for f in figs]) if figs else np.zeros((0, te.dim), dtype=np.float32)
    return img, cap


def rebuild() -> int:
    with _lock:
        figs = _all_figures()
        img, cap = _embed_figs(figs)
        _save([f["id"] for f in figs], img, cap, get_image_embedder().name, get_embedder().name)
        return len(figs)


def add_publications(pids: list[str]) -> None:
    with _lock:
        idx = _load()
        if idx is None or idx["img_model"] != get_image_embedder().name or idx["txt_model"] != get_embedder().name:
            rebuild()
            return
        with get_conn() as c:
            new = rows(c, f"SELECT f.*, p.title AS paper_title FROM figures f JOIN publications p ON p.id=f.publication_id "
                          f"WHERE f.publication_id IN ({','.join('?' * len(pids))})", pids) if pids else []
        new_ids = {f["id"] for f in new}
        # drop figures that were re-extracted (or deleted) for these publications
        with get_conn() as c:
            live = {r[0] for r in c.execute("SELECT id FROM figures")}
        keep = [i for i, fid in enumerate(idx["ids"]) if fid in live and fid not in new_ids]
        img, cap = _embed_figs(new)
        ids = [idx["ids"][i] for i in keep] + [f["id"] for f in new]
        _save(ids, np.vstack([idx["img"][keep], img]) if len(ids) else img,
              np.vstack([idx["cap"][keep], cap]) if len(ids) else cap, idx["img_model"], idx["txt_model"])


def _get_index() -> dict:
    idx = _load()
    if idx is None:
        rebuild()
        idx = _load()
    return idx  # type: ignore[return-value]


def _figure_rows(ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    with get_conn() as c:
        rs = rows(c, f"""SELECT f.id, f.publication_id, f.page, f.label, f.caption, p.title AS paper_title, p.year, p.doi
                          FROM figures f JOIN publications p ON p.id=f.publication_id
                          WHERE f.id IN ({','.join('?' * len(ids))})""", ids)
    return {r["id"]: r for r in rs}


def _allowed(workspace_id: str | None) -> set[str] | None:
    if not workspace_id:
        return None
    with get_conn() as c:
        return {r[0] for r in c.execute("SELECT publication_id FROM workspace_publications WHERE workspace_id=?", (workspace_id,))}


def search_text(query: str, k: int = 24, workspace_id: str | None = None) -> list[dict]:
    idx = _get_index()
    if not idx["ids"]:
        return []
    meta = _figure_rows(idx["ids"])
    ids = idx["ids"]
    rankings = []
    bm = BM25().build(ids, [f"{meta.get(i, {}).get('label', '')} {meta.get(i, {}).get('caption', '')}" for i in ids])
    rankings.append([u for u, _ in bm.search(query, k=100)])
    qv = get_embedder().embed([query])[0]
    cap_sims = idx["cap"] @ qv
    rankings.append([ids[i] for i in np.argsort(-cap_sims)[:100]])
    ie = get_image_embedder()
    if ie.supports_text:
        tv = ie.embed_texts([query])[0]
        img_sims = idx["img"] @ tv
        rankings.append([ids[i] for i in np.argsort(-img_sims)[:100]])
    fused = rrf(rankings)
    allowed = _allowed(workspace_id)
    out = []
    for fid, s in sorted(fused.items(), key=lambda x: -x[1]):
        m = meta.get(fid)
        if not m or (allowed is not None and m["publication_id"] not in allowed):
            continue
        out.append({**m, "score": round(s, 5), "image_url": f"/api/figures/{fid}/image"})
        if len(out) >= k:
            break
    return out


def search_image(image_bytes: bytes, k: int = 24, workspace_id: str | None = None) -> list[dict]:
    from PIL import Image

    idx = _get_index()
    if not idx["ids"]:
        return []
    qv = get_image_embedder().embed_images([Image.open(io.BytesIO(image_bytes))])[0]
    sims = idx["img"] @ qv
    meta = _figure_rows(idx["ids"])
    allowed = _allowed(workspace_id)
    out = []
    for i in np.argsort(-sims):
        fid = idx["ids"][i]
        m = meta.get(fid)
        if not m or (allowed is not None and m["publication_id"] not in allowed):
            continue
        out.append({**m, "score": round(float(sims[i]), 4), "image_url": f"/api/figures/{fid}/image"})
        if len(out) >= k:
            break
    return out

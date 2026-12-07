"""Image embeddings for reverse figure search.
CLIP (open_clip ViT-B/32, 512-dim) when installed — this also enables text→image search.
Otherwise a lightweight visual fingerprint (colour histogram + edge/layout thumbnail), image→image only."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Sequence

import numpy as np

from ..config import settings

DIM = 512


class FingerprintEmbedder:
    name = "fingerprint"
    dim = DIM
    supports_text = False

    def embed_images(self, images: Sequence) -> np.ndarray:
        from PIL import Image, ImageFilter

        out = []
        for im in images:
            img = im if isinstance(im, Image.Image) else Image.open(im)
            img = img.convert("RGB")
            # 4x4x4 colour histogram (64)
            small = np.asarray(img.resize((64, 64))).reshape(-1, 3) // 64
            hist = np.bincount(small[:, 0] * 16 + small[:, 1] * 4 + small[:, 2], minlength=64).astype(np.float32)
            hist /= hist.sum() or 1
            # 16x16 grey layout (256) + 12x16 edge map (192)
            grey = np.asarray(img.convert("L").resize((16, 16)), dtype=np.float32).ravel() / 255.0
            edges = np.asarray(img.convert("L").filter(ImageFilter.FIND_EDGES).resize((16, 12)), dtype=np.float32).ravel() / 255.0
            v = np.concatenate([hist * 4, grey - grey.mean(), edges - edges.mean()])
            n = np.linalg.norm(v)
            out.append(v / n if n else v)
        return np.vstack(out) if out else np.zeros((0, DIM), dtype=np.float32)

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        raise NotImplementedError


class ClipEmbedder:
    name = "clip-vit-b32"
    dim = DIM
    supports_text = True

    def __init__(self) -> None:
        import open_clip  # type: ignore
        import torch  # type: ignore

        self.torch = torch
        self.model, _, self.preprocess = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
        self.tokenizer = open_clip.get_tokenizer("ViT-B-32")
        self.model.eval()

    def embed_images(self, images: Sequence) -> np.ndarray:
        from PIL import Image

        batch = [self.preprocess((im if isinstance(im, Image.Image) else Image.open(im)).convert("RGB")) for im in images]
        if not batch:
            return np.zeros((0, DIM), dtype=np.float32)
        with self.torch.no_grad():
            f = self.model.encode_image(self.torch.stack(batch))
            f = f / f.norm(dim=-1, keepdim=True)
        return f.cpu().numpy().astype(np.float32)

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        with self.torch.no_grad():
            f = self.model.encode_text(self.tokenizer(list(texts)))
            f = f / f.norm(dim=-1, keepdim=True)
        return f.cpu().numpy().astype(np.float32)


_emb = None
_lock = threading.Lock()


def get_image_embedder():
    global _emb
    with _lock:
        if _emb is None:
            if settings.image_embedder in ("clip", "auto"):
                try:
                    _emb = ClipEmbedder()
                except Exception:
                    if settings.image_embedder == "clip":
                        raise
                    _emb = FingerprintEmbedder()
            else:
                _emb = FingerprintEmbedder()
        return _emb


def set_image_embedder(e) -> None:
    global _emb
    _emb = e


def load_path(p: str | Path):
    from PIL import Image

    return Image.open(p)

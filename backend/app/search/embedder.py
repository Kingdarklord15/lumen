"""Text embeddings. MiniLM (sentence-transformers, 384-dim) when installed,
otherwise a dependency-free hashing embedder so Lumen still runs and tests stay fast."""
from __future__ import annotations

import hashlib
import math
import re
import threading
from typing import Protocol, Sequence

import numpy as np

from ..config import settings

DIM = 384
_TOKEN = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
STOP = set("""a an the of and or in on at to for from by with without into onto over under is are was were be been
being this that these those it its as we our you your they their he she his her them i me my not no yes can could
would should may might will shall do does did done have has had having than then there here which who whom whose what
when where why how all any each few more most other some such only own same so too very s t just also using use used
via per et al""".split())


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in STOP and len(t) > 1]


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: Sequence[str]) -> np.ndarray: ...


class HashingEmbedder:
    """Feature-hashed unigrams + bigrams + char trigrams, L2-normalised."""
    name = "hashing"
    dim = DIM

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = tokenize(text)
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        for t in toks:
            padded = f"#{t}#"
            feats += [padded[i:i + 3] for i in range(len(padded) - 2)]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            weight = 1.0 if "_" not in f and len(f) != 3 else 0.5
            v[h % self.dim] += weight if (h >> 63) & 1 else -weight
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not len(texts):
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._vec(t) for t in texts])


class MiniLMEmbedder:
    name = "minilm"
    dim = 384

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer  # type: ignore

        self.model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not len(texts):
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.asarray(self.model.encode(list(texts), batch_size=32, normalize_embeddings=True), dtype=np.float32)


_embedder: Embedder | None = None
_lock = threading.Lock()


def get_embedder() -> Embedder:
    global _embedder
    with _lock:
        if _embedder is None:
            choice = settings.embedder
            if choice in ("minilm", "auto"):
                try:
                    _embedder = MiniLMEmbedder()
                except Exception:
                    if choice == "minilm":
                        raise
                    _embedder = HashingEmbedder()
            else:
                _embedder = HashingEmbedder()
        return _embedder


def set_embedder(e: Embedder | None) -> None:
    global _embedder
    _embedder = e


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    return float(np.dot(a, b) / (na * nb)) if na and nb else 0.0


def idf_like(n_docs: int, df: int) -> float:
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))

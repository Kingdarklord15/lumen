"""Text embeddings, best available first:
fastembed (BGE-small via ONNX, no PyTorch) → MiniLM (sentence-transformers) → an Ollama
embedding model → a dependency-free hashing embedder so Lumen still runs and tests stay fast.

Retrieval models embed queries and documents differently, so every embedder has
`embed` (documents) and `embed_query`."""
from __future__ import annotations

import hashlib
import math
import re
import threading
from functools import lru_cache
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

    def embed_query(self, text: str) -> np.ndarray: ...


def _norm(m: np.ndarray) -> np.ndarray:
    m = np.asarray(m, dtype=np.float32)
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    n[n == 0] = 1
    return m / n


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

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)


class FastEmbedEmbedder:
    """BAAI/bge-small-en-v1.5 (384-dim) through fastembed's ONNX runtime."""

    def __init__(self, model: str | None = None) -> None:
        from fastembed import TextEmbedding  # type: ignore

        self.model_id = model or settings.fastembed_model
        self.model = TextEmbedding(self.model_id)
        self.name = f"fastembed:{self.model_id}"
        self.dim = len(next(iter(self.model.embed(["probe"]))))

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not len(texts):
            return np.zeros((0, self.dim), dtype=np.float32)
        return _norm(np.vstack(list(self.model.embed(list(texts), batch_size=32))))

    def embed_query(self, text: str) -> np.ndarray:
        return _norm(np.vstack(list(self.model.query_embed([text]))))[0]


class OllamaEmbedder:
    """An Ollama embedding model (default nomic-embed-text: `ollama pull nomic-embed-text`)."""

    def __init__(self, model: str | None = None) -> None:
        from .. import http

        self.http = http
        self.model_id = model or settings.ollama_embed_model
        self.url = f"{settings.ollama_base_url.rstrip('/')}/api/embed"
        self.name = f"ollama:{self.model_id}"
        self.nomic = "nomic" in self.model_id
        self.dim = self._call(["probe"]).shape[1]

    def _call(self, texts: list[str]) -> np.ndarray:
        out = []
        for i in range(0, len(texts), 32):
            resp = self.http.request("POST", self.url, json={"model": self.model_id, "input": texts[i:i + 32]},
                                     retries=2, timeout=120)
            if resp.status_code >= 400:
                raise RuntimeError(f"ollama embed error {resp.status_code}")
            out.append(np.asarray(resp.json()["embeddings"], dtype=np.float32))
        return _norm(np.vstack(out))

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        if not len(texts):
            return np.zeros((0, self.dim), dtype=np.float32)
        return self._call([f"search_document: {t}" if self.nomic else t for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._call([f"search_query: {text}" if self.nomic else text])[0]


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

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text])[0]


_embedder: Embedder | None = None
_lock = threading.Lock()


_FACTORIES = {"fastembed": FastEmbedEmbedder, "minilm": MiniLMEmbedder, "ollama": OllamaEmbedder,
              "hashing": HashingEmbedder}


def get_embedder() -> Embedder:
    global _embedder
    with _lock:
        if _embedder is None:
            choice = settings.embedder
            if choice in _FACTORIES:
                _embedder = _FACTORIES[choice]()        # explicit choice: fail loudly
            else:
                for name in ("fastembed", "minilm", "ollama"):
                    try:
                        _embedder = _FACTORIES[name]()
                        break
                    except Exception:
                        continue
                else:
                    _embedder = HashingEmbedder()
        return _embedder


def embed_query(text: str) -> np.ndarray:
    """The vector for a search query. Recent ones are remembered: Compare, for example, asks the same
    five questions about every paper."""
    return _remembered_query(get_embedder().name, text)


@lru_cache(maxsize=256)
def _remembered_query(embedder_name: str, text: str) -> np.ndarray:
    return get_embedder().embed_query(text)


def loaded_name() -> str | None:
    """Name of the embedding model, or None while it is still loading."""
    return _embedder.name if _embedder else None


def set_embedder(e: Embedder | None) -> None:
    global _embedder
    _embedder = e


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    return float(np.dot(a, b) / (na * nb)) if na and nb else 0.0


def idf_like(n_docs: int, df: int) -> float:
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))

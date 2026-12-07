"""Okapi BM25 over chunk texts (no external dependency)."""
from __future__ import annotations

from collections import Counter

from .embedder import idf_like, tokenize


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.ids: list[str] = []
        self.tfs: list[Counter] = []
        self.lens: list[int] = []
        self.df: Counter = Counter()

    def build(self, ids: list[str], texts: list[str]) -> "BM25":
        self.ids, self.tfs, self.lens, self.df = [], [], [], Counter()
        for i, t in zip(ids, texts):
            toks = tokenize(t)
            tf = Counter(toks)
            self.ids.append(i)
            self.tfs.append(tf)
            self.lens.append(len(toks))
            self.df.update(tf.keys())
        return self

    def search(self, query: str, k: int = 50) -> list[tuple[str, float]]:
        if not self.ids:
            return []
        q = tokenize(query)
        n = len(self.ids)
        avg = sum(self.lens) / n or 1
        idf = {t: idf_like(n, self.df.get(t, 0)) for t in set(q)}
        scores = []
        for idx, (tf, dl) in enumerate(zip(self.tfs, self.lens)):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if f:
                    s += idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / avg))
            if s > 0:
                scores.append((self.ids[idx], s))
        scores.sort(key=lambda x: -x[1])
        return scores[:k]

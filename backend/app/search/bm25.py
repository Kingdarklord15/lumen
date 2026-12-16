"""BM25: the classic keyword-search score (no extra library needed).

A text scores higher when it contains the query's words often, when those words are rare in the
library, and when the text is short. `postings` works like the index at the back of a book: for each
word it lists which texts contain it, so a search only looks at those texts instead of all of them."""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .embedder import idf_like, tokenize
from .ranking import top


class BM25:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.ids: list[str] = []
        self.lengths = np.zeros(0)
        self.postings: dict[str, tuple[np.ndarray, np.ndarray]] = {}    # word → (text numbers, times it appears in each)

    def build(self, ids: list[str], texts: list[str]) -> "BM25":
        found: dict[str, tuple[list[int], list[int]]] = defaultdict(lambda: ([], []))
        lengths = []
        for number, text in enumerate(texts):
            words = tokenize(text)
            lengths.append(len(words))
            for word, count in Counter(words).items():
                found[word][0].append(number)
                found[word][1].append(count)
        self.ids = list(ids)
        self.lengths = np.array(lengths, dtype=float)
        self.postings = {word: (np.array(numbers), np.array(counts)) for word, (numbers, counts) in found.items()}
        return self

    def scores(self, query: str) -> np.ndarray:
        """One score per text; 0 means no query word appears in it."""
        total = np.zeros(len(self.ids))
        if not self.ids:
            return total
        average = self.lengths.mean() or 1
        for word in tokenize(query):
            if word not in self.postings:
                continue
            numbers, counts = self.postings[word]
            rarity = idf_like(len(self.ids), len(numbers))
            length_penalty = self.k1 * (1 - self.b + self.b * self.lengths[numbers] / average)
            total[numbers] += rarity * counts * (self.k1 + 1) / (counts + length_penalty)
        return total

    def search(self, query: str, k: int = 50) -> list[tuple[str, float]]:
        scores = self.scores(query)
        return [(self.ids[i], float(scores[i])) for i in top(scores, k, above=0)]

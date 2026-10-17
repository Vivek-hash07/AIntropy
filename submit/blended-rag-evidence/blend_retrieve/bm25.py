"""Fielded BM25. One index per field, Lucene idf, no query-side saturation."""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from blend_retrieve.taxonomy import B, K1


class BM25:
    def __init__(self, docs: list[tuple[str, ...]], k1: float = K1, b: float = B) -> None:
        self.k1 = k1
        self.b = b
        self.n = len(docs)
        self.dl = np.asarray([len(doc) for doc in docs], dtype=np.float64)
        self.avgdl = float(self.dl.mean()) if self.n else 0.0
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for doc_index, doc in enumerate(docs):
            counts: dict[str, int] = defaultdict(int)
            for token in doc:
                counts[token] += 1
            for token, tf in counts.items():
                postings[token].append((doc_index, tf))
        self.postings = dict(postings)

    def idf(self, df: int) -> float:
        return math.log(1.0 + (self.n - df + 0.5) / (df + 0.5))

    def score(self, query: tuple[str, ...]) -> np.ndarray:
        scores = np.zeros(self.n, dtype=np.float64)
        if self.n == 0 or self.avgdl == 0.0:
            return scores
        seen: list[str] = []
        for token in query:
            if token not in seen:
                seen.append(token)
        for token in seen:
            rows = self.postings.get(token)
            if not rows:
                continue
            weight = self.idf(len(rows))
            for doc_index, tf in rows:
                norm = self.k1 * (1.0 - self.b + self.b * self.dl[doc_index] / self.avgdl)
                scores[doc_index] += weight * (tf * (self.k1 + 1.0)) / (tf + norm)
        return scores

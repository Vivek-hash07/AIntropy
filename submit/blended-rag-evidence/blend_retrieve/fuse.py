"""Query classes and reciprocal-rank fusion."""

from __future__ import annotations

from collections import defaultdict

from blend_retrieve.taxonomy import QUESTION_START, RRF_K, WEIGHTS
from blend_retrieve.tokenize import tokenize


def route(text: str) -> str:
    """lexical, semantic, or hybrid. Question wins over a digit in the same line."""
    tokens = tokenize(text, drop_stop=False)
    if "?" in text or (tokens and tokens[0] in QUESTION_START):
        return "semantic"
    if len(tokens) <= 1 or any(any(ch.isdigit() for ch in token) for token in tokens):
        return "lexical"
    return "hybrid"


def weights_for(name: str) -> dict[str, float]:
    return dict(WEIGHTS[name])


def rrf(rankings: list[tuple[list[str], float]], k: int = RRF_K) -> list[str]:
    """Higher weight pulls that list harder. Ties break toward the smaller id."""
    scores: dict[str, float] = defaultdict(float)
    for ranking, weight in rankings:
        if weight <= 0.0:
            continue
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] += weight / (k + rank)
    return sorted(scores, key=lambda doc_id: (-scores[doc_id], doc_id))

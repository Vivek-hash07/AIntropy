"""Silver relevance. A window is positive only when the correct option is lexically separable."""

from __future__ import annotations

import hashlib

import numpy as np

from aintropy_retrieve.index import Doc
from aintropy_retrieve.taxonomy import HARD_NEGATIVE_CAP


def distinctive(question: dict[str, object]) -> set[str]:
    """Correct-option tokens that are not in the question and not in any distractor."""
    banned = set(question["query_tokens"])
    correct: set[str] = set()
    for option in question["options"]:
        tokens = set(option["tokens"])
        if option["letter"] == question["answer"]:
            correct = tokens
        else:
            banned |= tokens
    return correct - banned


def _hits(doc_tokens: frozenset[str], option_tokens: set[str]) -> int:
    return len(doc_tokens & option_tokens)


def positives_for(question: dict[str, object], docs: list[Doc], granularity: str) -> list[Doc]:
    """Docs of this question's video whose text favors the correct option."""
    marks = distinctive(question)
    if not marks:
        return []
    correct: set[str] = set()
    distractors: list[set[str]] = []
    for option in question["options"]:
        tokens = set(option["tokens"])
        if option["letter"] == question["answer"]:
            correct = tokens
        else:
            distractors.append(tokens)
    video_id = str(question["video_id"])
    kept: list[Doc] = []
    for doc in docs:
        if doc.video_id != video_id or doc.granularity != granularity:
            continue
        if not marks & doc.token_set:
            continue
        correct_hits = _hits(doc.token_set, correct)
        if any(correct_hits <= _hits(doc.token_set, other) for other in distractors):
            continue
        kept.append(doc)
    return kept


def hard_negatives(video_id: str, sub_category: str, videos: list[dict[str, object]]) -> list[dict[str, str]]:
    """Same topic, other video, drawn from every corpus. Capped, and not tuned."""
    pool = [
        video
        for video in videos
        if video["sub_category"] == sub_category and video["video_id"] != video_id
    ]
    pool.sort(key=lambda video: str(video["video_id"]))
    if len(pool) <= HARD_NEGATIVE_CAP:
        chosen = pool
    else:
        seed = int(hashlib.sha256(video_id.encode("utf-8")).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        pick = sorted(int(index) for index in rng.choice(len(pool), size=HARD_NEGATIVE_CAP, replace=False))
        chosen = [pool[index] for index in pick]
    return [
        {"video_id": str(video["video_id"]), "corpus": str(video["corpus"])} for video in chosen
    ]

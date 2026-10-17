"""Passages and a BM25 ranker.

k1 is 1.2 and b is 0.75. Those are the sparse-baseline settings. They were
not tuned on this fixture. A passage is one markdown section, heading included.
"""

from __future__ import annotations

import math
import re

from devreel.taxonomy import QUERIES, Passage


TOKEN = re.compile(r"[a-z0-9]+")
HEADING = re.compile(r"(?m)^(?=#{1,3} )")


def tokenize(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def split_passages(path: str, text: str) -> list[Passage]:
    if path.endswith(".py"):
        body = text.strip()
        if not body:
            return []
        return [Passage(f"{path}#1", path, "", body)]
    chunks = [part.strip() for part in HEADING.split(text) if part.strip()]
    passages = []
    for index, chunk in enumerate(chunks, start=1):
        heading = ""
        first = chunk.splitlines()[0]
        if first.startswith("#"):
            heading = first.lstrip("#").strip()
        passages.append(Passage(f"{path}#{index}", path, heading, chunk))
    return passages


def passages_for(files: list[tuple[str, str]]) -> list[Passage]:
    found: list[Passage] = []
    for path, text in files:
        found.extend(split_passages(path, text))
    return found


def bm25(passages: list[Passage], query: str, k1: float = 1.2, b: float = 0.75) -> list[float]:
    docs = [tokenize(item.text) for item in passages]
    count = len(docs)
    if count == 0:
        return []
    average = sum(len(doc) for doc in docs) / count or 1
    df: dict[str, int] = {}
    for doc in docs:
        for token in set(doc):
            df[token] = df.get(token, 0) + 1
    scores = []
    for doc in docs:
        tf: dict[str, int] = {}
        for token in doc:
            tf[token] = tf.get(token, 0) + 1
        score = 0.0
        for token in tokenize(query):
            if token not in tf:
                continue
            idf = math.log(1 + (count - df[token] + 0.5) / (df[token] + 0.5))
            freq = tf[token]
            denom = freq + k1 * (1 - b + b * len(doc) / average)
            score += idf * (freq * (k1 + 1)) / denom
        scores.append(score)
    return scores


def ranked(passages: list[Passage], beat: str) -> list[tuple[Passage, float]]:
    scores = bm25(passages, QUERIES[beat])
    order = sorted(range(len(passages)), key=lambda index: (-scores[index], passages[index].id))
    return [(passages[index], scores[index]) for index in order]

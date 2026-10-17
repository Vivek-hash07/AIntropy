"""A task index over the public functions.

The document is the signature plus the first line of the docstring. BM25
ranks that. k1 is 1.2 and b is 0.75. They were not tuned on this fixture.
"""

from __future__ import annotations

import math
import re

from docdesk.taxonomy import Symbol


TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def _bm25(docs: list[list[str]], query: str, k1: float = 1.2, b: float = 0.75) -> list[float]:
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


def ask(symbols: list[Symbol], query: str) -> dict | None:
    public = [item for item in symbols if not item.name.startswith("_")]
    if not public or not query.strip():
        return None
    docs = [tokenize(f"{item.name} {item.signature} {item.doc}") for item in public]
    scores = _bm25(docs, query)
    order = sorted(range(len(public)), key=lambda index: (-scores[index], public[index].name))
    if scores[order[0]] <= 0:
        return None
    top = public[order[0]]
    return {
        "symbol": top.name,
        "signature": top.signature,
        "path": top.path,
        "doc": top.doc.split(".")[0].strip(),
    }

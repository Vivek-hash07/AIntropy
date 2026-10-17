"""Documents and a BM25 index. IDF can be fit on a different corpus than the one searched."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import NamedTuple

from aintropy_retrieve.srt import Cue
from aintropy_retrieve.taxonomy import B, FRAME_WINDOW_S, K1, SECTION_WINDOW_S
from aintropy_retrieve.text import tokenize


class Doc(NamedTuple):
    doc_id: str
    video_id: str
    corpus: str
    granularity: str
    start: float
    end: float
    text: str
    tokens: tuple[str, ...]
    token_set: frozenset[str]


def _doc(
    video: dict[str, object],
    granularity: str,
    start: float,
    end: float,
    text: str,
) -> Doc | None:
    tokens = tuple(tokenize(text))
    if not tokens:
        return None
    video_id = str(video["video_id"])
    return Doc(
        doc_id=f"{video_id}:{granularity}:{int(start)}",
        video_id=video_id,
        corpus=str(video["corpus"]),
        granularity=granularity,
        start=start,
        end=end,
        text=text,
        tokens=tokens,
        token_set=frozenset(tokens),
    )


def _windows(video: dict[str, object], cues: list[Cue], granularity: str, window_s: float) -> list[Doc]:
    bins: dict[int, list[Cue]] = defaultdict(list)
    for cue in cues:
        mid = (cue.start + cue.end) / 2.0
        bins[int(mid // window_s)].append(cue)
    docs: list[Doc] = []
    for bin_id in sorted(bins):
        group = bins[bin_id]
        text = " ".join(cue.text for cue in group)
        start = bin_id * window_s
        doc = _doc(video, granularity, start, start + window_s, text)
        if doc is not None:
            docs.append(doc)
    return docs


def build_docs(videos: list[dict[str, object]], cues: dict[str, list[Cue]]) -> list[Doc]:
    docs: list[Doc] = []
    for video in videos:
        video_cues = cues.get(str(video["video_id"]), [])
        if not video_cues:
            continue
        docs.extend(_windows(video, video_cues, "frame", FRAME_WINDOW_S))
        docs.extend(_windows(video, video_cues, "section", SECTION_WINDOW_S))
        text = " ".join(cue.text for cue in video_cues)
        end = video_cues[-1].end
        whole = _doc(video, "video", video_cues[0].start, end, text)
        if whole is not None:
            docs.append(whole)
    return docs


class BM25:
    """Postings come from `docs`. Document frequency comes from `fit`, or from `docs`."""

    def __init__(self, docs: list[Doc], fit: list[Doc] | None = None):
        self.docs = docs
        self.doc_ids = [doc.doc_id for doc in docs]
        self.k1 = K1
        self.b = B
        source = docs if fit is None else fit
        self.n_fit = len(source)
        total = 0
        df: dict[str, int] = defaultdict(int)
        for doc in source:
            total += len(doc.tokens)
            for token in doc.token_set:
                df[token] += 1
        self.avgdl = (total / self.n_fit) if self.n_fit else 1.0
        if self.avgdl <= 0:
            self.avgdl = 1.0
        n_fit = self.n_fit
        self.idf = {
            token: math.log(1.0 + (n_fit - count + 0.5) / (count + 0.5)) for token, count in df.items()
        }
        self.unseen_idf = math.log(1.0 + (n_fit + 0.5) / 0.5) if n_fit else math.log(2.0)
        self.dl = [len(doc.tokens) for doc in docs]
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for index, doc in enumerate(docs):
            counts: dict[str, int] = defaultdict(int)
            for token in doc.tokens:
                counts[token] += 1
            for token, tf in counts.items():
                postings[token].append((index, tf))
        self.postings = postings

    def score(self, query_tokens: tuple[str, ...] | list[str]) -> list[float]:
        scores = [0.0] * len(self.docs)
        if not self.docs:
            return scores
        seen: set[str] = set()
        k1 = self.k1
        norm_b = self.b
        avgdl = self.avgdl
        for token in query_tokens:
            if token in seen:
                continue
            seen.add(token)
            rows = self.postings.get(token)
            if not rows:
                continue
            idf = self.idf.get(token, self.unseen_idf)
            for doc_i, tf in rows:
                denom = tf + k1 * (1.0 - norm_b + norm_b * self.dl[doc_i] / avgdl)
                scores[doc_i] += idf * (tf * (k1 + 1.0)) / denom
        return scores

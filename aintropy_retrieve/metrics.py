"""Ranking scores, the stratified headline, and the deploy rule.

Hit rate, nDCG, and MRR are standard. Answer regret is the share of questions
the reader can answer from the full transcript and cannot answer from the
retrieved text. A retrieval metric earns its place by agreeing with that.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from aintropy_retrieve.taxonomy import N_BOOT, SEED, TIE


def rank_order(scores: list[float], doc_ids: list[str]) -> list[int]:
    """Highest score first. Ties break toward the smaller document id."""
    paired = sorted(range(len(scores)), key=lambda index: (-scores[index], doc_ids[index]))
    return paired


def first_relevant(order_ids: list[str], positives: set[str]) -> int | None:
    for rank, doc_id in enumerate(order_ids, start=1):
        if doc_id in positives:
            return rank
    return None


def hit_at(rank: int | None, k: int) -> int:
    return int(rank is not None and rank <= k)


def recall_at(order_ids: list[str], positives: set[str], k: int) -> float:
    if not positives:
        return 0.0
    found = sum(1 for doc_id in order_ids[:k] if doc_id in positives)
    return found / len(positives)


def ndcg_at(order_ids: list[str], positives: set[str], k: int) -> float | None:
    if not positives:
        return None
    dcg = 0.0
    for index, doc_id in enumerate(order_ids[:k]):
        if doc_id in positives:
            dcg += 1.0 / math.log2(index + 2)
    ideal = sum(1.0 / math.log2(index + 2) for index in range(min(k, len(positives))))
    if ideal == 0:
        return None
    return dcg / ideal


def video_rank(order_videos: list[str], source: str) -> int | None:
    """Rank among unique videos, so five chunks of one video count as one hit."""
    seen: list[str] = []
    for video_id in order_videos:
        if video_id in seen:
            continue
        seen.append(video_id)
        if video_id == source:
            return len(seen)
    return None


def mcc(left: list[int], right: list[int]) -> float | None:
    """Matthews correlation. None when either side is constant."""
    tp = tn = fp = fn = 0
    for a, b in zip(left, right):
        if a and b:
            tp += 1
        elif a and not b:
            fp += 1
        elif not a and b:
            fn += 1
        else:
            tn += 1
    denom = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    if denom == 0:
        return None
    return (tp * tn - fp * fn) / denom


def stratified_mean(rows: list[dict[str, object]], key: str, corpus_order: list[str]) -> float | None:
    """Each scope inside a corpus counts once, then each corpus counts once."""
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        value = row.get(key)
        if value is None:
            continue
        groups[(str(row["corpus"]), str(row["scope"]))].append(float(value))
    corpus_means: list[float] = []
    for corpus in corpus_order:
        scopes = sorted({scope for (name, scope) in groups if name == corpus})
        scope_means = [sum(groups[(corpus, scope)]) / len(groups[(corpus, scope)]) for scope in scopes]
        if scope_means:
            corpus_means.append(sum(scope_means) / len(scope_means))
    if not corpus_means:
        return None
    return sum(corpus_means) / len(corpus_means)


def micro_mean(rows: list[dict[str, object]], key: str) -> float | None:
    values = [float(row[key]) for row in rows if row.get(key) is not None]
    if not values:
        return None
    return sum(values) / len(values)


def support(rows: list[dict[str, object]], key: str) -> int:
    return sum(1 for row in rows if row.get(key) is not None)


def bootstrap(
    rows: list[dict[str, object]],
    key: str,
    corpus_order: list[str],
    n_reps: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float] | None:
    """Resample questions inside each corpus and scope, then recompute the headline."""
    cells: dict[tuple[str, str], list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        if row.get(key) is None:
            continue
        cells[(str(row["corpus"]), str(row["scope"]))].append(index)
    if not cells:
        return None
    rng = np.random.default_rng(seed)
    stats = np.empty(n_reps, dtype=np.float64)
    for rep in range(n_reps):
        sample: list[dict[str, object]] = []
        for indexes in cells.values():
            pick = rng.choice(indexes, size=len(indexes), replace=True)
            sample.extend(rows[int(item)] for item in pick)
        value = stratified_mean(sample, key, corpus_order)
        stats[rep] = np.nan if value is None else value
    finite = stats[np.isfinite(stats)]
    if finite.size == 0:
        return None
    return {
        "mean": float(finite.mean()),
        "ci95_low": float(np.percentile(finite, 2.5)),
        "ci95_high": float(np.percentile(finite, 97.5)),
    }


def choose_deployed(systems: dict[str, dict[str, object]]) -> str:
    """Lowest answer regret. Within TIE, higher answer accuracy. A leftover tie ships the video index."""
    names = [name for name in ("routed", "section", "video") if name in systems]

    def regret(name: str) -> float | None:
        value = systems[name].get("conditional_answer_regret")
        return None if value is None else float(value)

    def accuracy(name: str) -> float:
        value = systems[name].get("answer_accuracy")
        return 0.0 if value is None else float(value)

    known = [name for name in names if regret(name) is not None]
    pool = known or names
    best = min(pool, key=lambda name: regret(name) if regret(name) is not None else 0.0)
    floor = regret(best)
    if floor is None:
        band = names
    else:
        band = [name for name in pool if regret(name) is not None and regret(name) <= floor + TIE]
    band.sort(key=lambda name: (-accuracy(name), 0 if name == "video" else 1))
    return band[0]


def entropy(labels: list[str]) -> dict[str, float | int]:
    counts: dict[str, int] = defaultdict(int)
    for label in labels:
        counts[label] += 1
    total = sum(counts.values())
    if total == 0:
        return {"n": 0, "classes": 0, "entropy_nats": 0.0, "perplexity": 0.0}
    h = 0.0
    for count in counts.values():
        p = count / total
        h -= p * math.log(p)
    return {
        "n": total,
        "classes": len(counts),
        "entropy_nats": h,
        "perplexity": math.exp(h),
    }

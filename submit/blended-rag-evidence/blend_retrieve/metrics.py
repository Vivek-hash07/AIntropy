"""Hit rate, MRR, graded nDCG, and the pre-registered ship rule."""

from __future__ import annotations

import math

import numpy as np

from blend_retrieve.taxonomy import N_BOOT, SEED, TIE


def graded_ndcg(order: list[str], grades: dict[str, int], k: int) -> float:
    if not grades:
        return 0.0
    dcg = 0.0
    for index, doc_id in enumerate(order[:k]):
        grade = grades.get(doc_id, 0)
        if grade:
            dcg += (2.0**grade - 1.0) / math.log2(index + 2.0)
    ideal = sorted(grades.values(), reverse=True)
    idcg = 0.0
    for index, grade in enumerate(ideal[:k]):
        idcg += (2.0**grade - 1.0) / math.log2(index + 2.0)
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def first_relevant(order: list[str], grades: dict[str, int]) -> int | None:
    for rank, doc_id in enumerate(order, start=1):
        if grades.get(doc_id, 0) > 0:
            return rank
    return None


def hit_at(rank: int | None, k: int) -> int:
    return int(rank is not None and rank <= k)


def per_query(order: list[str], grades: dict[str, int]) -> dict[str, float]:
    rank = first_relevant(order, grades)
    return {
        "hit5": float(hit_at(rank, 5)),
        "hit10": float(hit_at(rank, 10)),
        "rr": 0.0 if rank is None else 1.0 / rank,
        "ndcg10": graded_ndcg(order, grades, 10),
    }


def mean_interval(values: list[float], n_boot: int = N_BOOT, seed: int = SEED) -> dict[str, float]:
    array = np.asarray(values, dtype=np.float64)
    if array.size == 0:
        return {"mean": 0.0, "lo": 0.0, "hi": 0.0}
    rng = np.random.default_rng(seed)
    draws = rng.choice(array, size=(n_boot, array.size), replace=True).mean(axis=1)
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {"mean": float(array.mean()), "lo": float(lo), "hi": float(hi)}


def ship(rows: list[dict[str, float]]) -> str:
    """Highest Hit@5. Systems within 0.01 of that Hit@5 break the tie on nDCG@10."""
    if not rows:
        raise ValueError("no systems")
    leader = max(float(row["hit5"]) for row in rows)
    band = [row for row in rows if leader - float(row["hit5"]) < TIE]
    winner = max(band, key=lambda row: (float(row["ndcg10"]), float(row["hit5"]), str(row["name"])))
    return str(winner["name"])

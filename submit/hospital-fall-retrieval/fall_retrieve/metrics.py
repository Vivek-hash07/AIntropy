"""Precision, MRR, and the ship rule. The headline is the mean of the three families."""

from __future__ import annotations

import numpy as np

from fall_retrieve.taxonomy import N_BOOT, SEED, TIE, TOP_K


def precision_at(order: list[str], positives: set[str], k: int = TOP_K) -> float:
    if k <= 0:
        return 0.0
    return sum(1 for frame_id in order[:k] if frame_id in positives) / k


def reciprocal_rank(order: list[str], positives: set[str]) -> float:
    for rank, frame_id in enumerate(order, start=1):
        if frame_id in positives:
            return 1.0 / rank
    return 0.0


def mean_interval(values: list[float], n_boot: int = N_BOOT, seed: int = SEED) -> dict[str, float]:
    array = np.asarray(values, dtype=np.float64)
    if array.size == 0:
        return {"mean": 0.0, "lo": 0.0, "hi": 0.0}
    rng = np.random.default_rng(seed)
    draws = rng.choice(array, size=(n_boot, array.size), replace=True).mean(axis=1)
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {"mean": float(array.mean()), "lo": float(lo), "hi": float(hi)}


def macro(family_means: dict[str, float]) -> float:
    if not family_means:
        return 0.0
    return float(sum(family_means.values()) / len(family_means))


def ship(rows: list[dict[str, float]]) -> str:
    """Highest macro precision@5. A gap under 0.01 is broken by macro MRR."""
    leader = max(float(row["precision5"]) for row in rows)
    band = [row for row in rows if leader - float(row["precision5"]) < TIE]
    winner = max(band, key=lambda row: (float(row["mrr"]), float(row["precision5"]), str(row["name"])))
    return str(winner["name"])

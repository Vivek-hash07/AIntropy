"""Scores for the query router.

Macro-F1 treats every scope as equal. Retrieval regret is the number this
task cares about: missing the evidence is expensive, fetching a wider index
is not. The reported regret is the mean pair cost divided by the worst pair
cost, so it sits in [0, 1]. Lower is better.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    cohen_kappa_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

from aintropy_intent.taxonomy import (
    FANOUT_COST,
    MAX_PAIR_COST,
    pair_cost,
    rank_of,
)


def classification_report(y_true: np.ndarray, y_pred: np.ndarray, labels: list[str]) -> dict[str, object]:
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, zero_division=0
    )
    per_class = []
    for i, label in enumerate(labels):
        per_class.append(
            {
                "label": label,
                "precision": float(precision[i]),
                "recall": float(recall[i]),
                "f1": float(f1[i]),
                "support": int(support[i]),
            }
        )
    matrix = confusion_matrix(y_true, y_pred, labels=labels)
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "macro_f1": float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)),
        "weighted_f1": float(f1_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0)),
        "cohen_kappa": float(cohen_kappa_score(y_true, y_pred)),
        "retrieval_regret": retrieval_regret(y_true, y_pred),
        "mean_pair_cost": mean_pair_cost(y_true, y_pred),
        "underretrieve_rate": underretrieve_rate(y_true, y_pred),
        "per_class": per_class,
        "labels": labels,
        "confusion_matrix": matrix.astype(int).tolist(),
    }


def mean_pair_cost(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    return float(np.mean([pair_cost(str(a), str(b)) for a, b in zip(y_true, y_pred)]))


def retrieval_regret(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return mean_pair_cost(y_true, y_pred) / MAX_PAIR_COST


def underretrieve_rate(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Fraction of questions sent to a narrower index than they need."""
    if len(y_true) == 0:
        return 0.0
    flags = [rank_of(str(a)) < rank_of(str(b)) for a, b in zip(y_true, y_pred)]
    return float(np.mean(flags))


def abstain_regret(y_true: np.ndarray, proba: np.ndarray, labels: list[str], tau: float) -> dict[str, float]:
    """Fan out when the top probability is below tau, and rescore regret."""
    if len(y_true) == 0:
        return {"retrieval_regret": 0.0, "abstain_rate": 0.0, "mean_pair_cost": 0.0}
    chosen = proba.argmax(axis=1)
    confidence = proba.max(axis=1)
    costs = []
    abstained = 0
    for i, truth in enumerate(y_true):
        if confidence[i] < tau:
            costs.append(FANOUT_COST)
            abstained += 1
        else:
            costs.append(pair_cost(str(truth), labels[int(chosen[i])]))
    mean_cost = float(np.mean(costs))
    return {
        "retrieval_regret": mean_cost / MAX_PAIR_COST,
        "abstain_rate": abstained / len(y_true),
        "mean_pair_cost": mean_cost,
        "tau": tau,
    }


def stratified_bootstrap(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    labels: list[str],
    n_reps: int = 1000,
    seed: int = 0,
) -> dict[str, dict[str, float]]:
    """Percentile intervals from resampling questions inside each scope."""
    rng = np.random.default_rng(seed)
    pools = {label: np.flatnonzero(y_true == label) for label in labels}
    macro = []
    regret = []
    under = []
    for _ in range(n_reps):
        draw = []
        for label in labels:
            pool = pools[label]
            if pool.size == 0:
                continue
            draw.append(rng.choice(pool, size=pool.size, replace=True))
        idx = np.concatenate(draw)
        macro.append(float(f1_score(y_true[idx], y_pred[idx], labels=labels, average="macro", zero_division=0)))
        regret.append(retrieval_regret(y_true[idx], y_pred[idx]))
        under.append(underretrieve_rate(y_true[idx], y_pred[idx]))

    def pack(values: list[float]) -> dict[str, float]:
        arr = np.asarray(values, dtype=np.float64)
        return {
            "mean": float(arr.mean()),
            "ci95_low": float(np.percentile(arr, 2.5)),
            "ci95_high": float(np.percentile(arr, 97.5)),
        }

    return {
        "macro_f1": pack(macro),
        "retrieval_regret": pack(regret),
        "underretrieve_rate": pack(under),
    }


def latency_summary(seconds: np.ndarray) -> dict[str, float]:
    return {
        "mean_ms": float(np.mean(seconds) * 1e3),
        "p50_ms": float(np.percentile(seconds, 50) * 1e3),
        "p95_ms": float(np.percentile(seconds, 95) * 1e3),
    }

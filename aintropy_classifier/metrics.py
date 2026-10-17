"""Scores for the chunking router.

Macro-F1 treats every class as equal, which matters because gameplay and news
are rare and a majority classifier would look strong on plain accuracy.

Chunking regret is the metric this task actually cares about. It charges a
small cost when the predicted chunker is in the same family, and a large cost
when a dense video is sent to a sparse speech chunker. The number reported is
the mean pair cost divided by the worst pair cost, so it sits in [0, 1].
Lower is better.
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

from aintropy_classifier.taxonomy import (
    GENERIC_COST,
    MAX_PAIR_COST,
    family_of,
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
        "family_accuracy": float(np.mean([family_of(a) == family_of(b) for a, b in zip(y_true, y_pred)])),
        "chunking_regret": chunking_regret(y_true, y_pred),
        "mean_pair_cost": mean_pair_cost(y_true, y_pred),
        "underchunk_rate": underchunk_rate(y_true, y_pred),
        "per_class": per_class,
        "labels": labels,
        "confusion_matrix": matrix.astype(int).tolist(),
    }


def mean_pair_cost(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    return float(np.mean([pair_cost(a, b) for a, b in zip(y_true, y_pred)]))


def chunking_regret(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return mean_pair_cost(y_true, y_pred) / MAX_PAIR_COST


def underchunk_rate(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    flags = [rank_of(a) > rank_of(b) for a, b in zip(y_true, y_pred)]
    return float(np.mean(flags))


def abstain_regret(y_true: np.ndarray, proba: np.ndarray, labels: list[str], tau: float) -> dict[str, float]:
    """Route low-confidence videos to the generic chunker and rescore regret."""
    if len(y_true) == 0:
        return {"chunking_regret": 0.0, "abstain_rate": 0.0, "mean_pair_cost": 0.0}
    chosen = proba.argmax(axis=1)
    confidence = proba.max(axis=1)
    costs = []
    abstained = 0
    for i, truth in enumerate(y_true):
        if confidence[i] < tau:
            costs.append(GENERIC_COST)
            abstained += 1
        else:
            costs.append(pair_cost(str(truth), labels[int(chosen[i])]))
    mean_cost = float(np.mean(costs))
    return {
        "chunking_regret": mean_cost / MAX_PAIR_COST,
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
    """Percentile intervals from resampling videos inside each class."""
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
        regret.append(chunking_regret(y_true[idx], y_pred[idx]))
        under.append(underchunk_rate(y_true[idx], y_pred[idx]))

    def pack(values: list[float]) -> dict[str, float]:
        arr = np.asarray(values, dtype=np.float64)
        return {
            "mean": float(arr.mean()),
            "ci95_low": float(np.percentile(arr, 2.5)),
            "ci95_high": float(np.percentile(arr, 97.5)),
        }

    return {"macro_f1": pack(macro), "chunking_regret": pack(regret), "underchunk_rate": pack(under)}


def latency_summary(seconds: np.ndarray, durations: np.ndarray) -> dict[str, float]:
    per_minute = seconds / np.maximum(durations / 60.0, 1e-6)
    def pack(arr: np.ndarray) -> dict[str, float]:
        return {
            "mean": float(np.mean(arr)),
            "p50": float(np.percentile(arr, 50)),
            "p95": float(np.percentile(arr, 95)),
        }
    return {"per_video_s": pack(seconds), "per_source_minute_s": pack(per_minute)}

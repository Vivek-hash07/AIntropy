"""L2 logistic regression on the fixed audiovisual feature vector.

Hyperparameters are fixed (C=1, L2, balanced class weights). They are not
searched on the evaluation videos.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from aintropy_classifier.features import FEATURE_NAMES, FEATURE_VERSION
from aintropy_classifier.taxonomy import ABSTAIN_TAU


def make_pipeline() -> Pipeline:
    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(
                    C=1.0,
                    class_weight="balanced",
                    solver="lbfgs",
                    max_iter=2000,
                ),
            ),
        ]
    )


def fit_pipeline(x: np.ndarray, y: np.ndarray) -> Pipeline:
    pipe = make_pipeline()
    pipe.fit(x, y)
    return pipe


def save_router(path: str | Path, pipe: Pipeline) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "pipeline": pipe,
            "feature_names": list(FEATURE_NAMES),
            "feature_version": FEATURE_VERSION,
            "abstain_tau": ABSTAIN_TAU,
        },
        path,
    )


def load_router(path: str | Path) -> dict[str, object]:
    payload = joblib.load(path)
    if payload.get("feature_version") != FEATURE_VERSION:
        raise RuntimeError("saved router was trained with a different feature version")
    return payload


def parameter_count(pipe: Pipeline) -> int:
    clf: LogisticRegression = pipe.named_steps["clf"]
    return int(clf.coef_.size + clf.intercept_.size)


def top_coefficients(pipe: Pipeline, k: int = 5) -> dict[str, list[dict[str, float]]]:
    clf: LogisticRegression = pipe.named_steps["clf"]
    out: dict[str, list[dict[str, float]]] = {}
    for index, label in enumerate(clf.classes_):
        coef = clf.coef_[index]
        order = np.argsort(np.abs(coef))[::-1][:k]
        out[str(label)] = [
            {"feature": FEATURE_NAMES[int(j)], "coefficient": float(coef[int(j)])} for j in order
        ]
    return out

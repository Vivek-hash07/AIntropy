"""L2 logistic regression on the question vector.

Hyperparameters are fixed (C=1, L2, balanced class weights). They are not
searched on the evaluation questions.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from aintropy_intent.features import FEATURE_VERSION, HAND_NAMES, extract_features, vectorize
from aintropy_intent.taxonomy import ABSTAIN_TAU, treatment_of

# Deploy the linear model with the lower out-of-fold retrieval regret.
# A gap smaller than this keeps the hashed model, because a fixed lexicon
# misses paraphrases the hash can still bucket. Fixed before the run.
DEPLOY_MARGIN = 0.01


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
                    random_state=42,
                ),
            ),
        ]
    )


def fit_pipeline(x: np.ndarray, y: np.ndarray) -> Pipeline:
    pipe = make_pipeline()
    pipe.fit(x, y)
    return pipe


def choose_deployed(full_regret: float, hand_regret: float, margin: float = DEPLOY_MARGIN) -> str:
    if hand_regret + margin < full_regret:
        return "hand"
    return "full"


def names_for(mode: str) -> tuple[str, ...]:
    from aintropy_intent.features import FEATURE_NAMES

    if mode == "hand":
        return HAND_NAMES
    if mode == "full":
        return FEATURE_NAMES
    raise ValueError(f"unknown feature mode {mode!r}")


def save_router(path: str | Path, pipe: Pipeline, mode: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    names = names_for(mode)
    joblib.dump(
        {
            "pipeline": pipe,
            "feature_names": list(names),
            "feature_mode": mode,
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


def top_coefficients(pipe: Pipeline, names: list[str], k: int = 6) -> dict[str, list[dict[str, float]]]:
    clf: LogisticRegression = pipe.named_steps["clf"]
    out: dict[str, list[dict[str, float]]] = {}
    for index, label in enumerate(clf.classes_):
        coef = clf.coef_[index]
        order = np.argsort(np.abs(coef))[::-1][:k]
        out[str(label)] = [
            {"feature": names[int(j)], "coefficient": float(coef[int(j)])} for j in order
        ]
    return out


def classify_question(question: str, payload: dict[str, object]) -> dict[str, object]:
    names = [str(name) for name in payload["feature_names"]]  # type: ignore[index]
    pipe: Pipeline = payload["pipeline"]  # type: ignore[assignment]
    # The shipped hand model never builds the hash. The ablation does.
    feats = extract_features(question, with_hash=payload.get("feature_mode") != "hand")
    proba = pipe.predict_proba(vectorize(feats, names).reshape(1, -1))[0]
    classes = [str(label) for label in pipe.named_steps["clf"].classes_]
    route, predicted, confidence = decide(classes, proba, float(payload.get("abstain_tau", ABSTAIN_TAU)))
    order = sorted(range(len(classes)), key=lambda i: proba[i], reverse=True)
    return {
        "question": question,
        "route": route,
        "predicted_class": predicted,
        "confidence": confidence,
        "abstain_tau": float(payload.get("abstain_tau", ABSTAIN_TAU)),
        "feature_mode": payload.get("feature_mode"),
        "treatment": treatment_of(route),
        "scores": {classes[i]: float(proba[i]) for i in order},
    }


def decide(classes: list[str], proba: np.ndarray, tau: float) -> tuple[str, str, float]:
    top = int(np.argmax(proba))
    predicted = classes[top]
    confidence = float(proba[top])
    route = predicted if confidence >= tau else "fanout"
    return route, predicted, confidence

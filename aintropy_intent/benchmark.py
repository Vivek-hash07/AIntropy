"""Out-of-fold benchmark on the 270 Video-MME sample questions.

Folds are grouped by video, so the three questions on one video never sit on
both sides of a split. The label is the question's scope, not the video's.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.model_selection import StratifiedGroupKFold

from aintropy_intent.baseline import lexicon_rule
from aintropy_intent.data import load_questions
from aintropy_intent.features import FEATURE_NAMES, FEATURE_VERSION, HAND_NAMES, extract_features, vectorize
from aintropy_intent.metrics import (
    abstain_regret,
    classification_report,
    latency_summary,
    retrieval_regret,
    stratified_bootstrap,
)
from aintropy_intent.model import (
    choose_deployed,
    classify_question,
    fit_pipeline,
    load_router,
    parameter_count,
    save_router,
    top_coefficients,
)
from aintropy_intent.taxonomy import ABSTAIN_TAU, CLASSES

N_SPLITS = 5
SEED = 42


def _cache_path(out_dir: Path) -> Path:
    return out_dir / "intent_features.jsonl"


def _question_sha(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()[:16]


def _load_cache(path: Path) -> dict[str, dict[str, object]]:
    if not path.exists():
        return {}
    cached: dict[str, dict[str, object]] = {}
    with path.open() as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("feature_version") == FEATURE_VERSION:
                cached[row["question_id"]] = row
    return cached


def _append_cache(path: Path, row: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(row) + "\n")


def collect_rows(root: Path, out_dir: Path) -> list[dict[str, object]]:
    records = load_questions(root)
    cache = _load_cache(_cache_path(out_dir))
    rows: list[dict[str, object]] = []
    for index, record in enumerate(records, start=1):
        question_id = str(record["question_id"])
        question = str(record["question"])
        sha = _question_sha(question)
        cached = cache.get(question_id)
        if cached is None or cached.get("question_sha") != sha:
            feats = extract_features(question)
            cached = {
                "question_id": question_id,
                "question_sha": sha,
                "feature_version": FEATURE_VERSION,
                "video_id": record["video_id"],
                "question": question,
                "task_type": record["task_type"],
                "label": record["label"],
                "domain": record["domain"],
                "duration_bucket": record["duration_bucket"],
                "features": feats,
            }
            _append_cache(_cache_path(out_dir), cached)
            print(f"[{index}/{len(records)}] {question_id} {record['label']}", flush=True)
        else:
            print(f"[{index}/{len(records)}] {question_id} cached", flush=True)
        rows.append(cached)
    return rows


def _oof_predict(
    x: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    labels: list[str],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    splitter = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    pred = np.empty(len(y), dtype=object)
    proba = np.zeros((len(y), len(labels)), dtype=np.float64)
    majority = np.empty(len(y), dtype=object)
    for train_idx, test_idx in splitter.split(x, y, groups):
        pipe = fit_pipeline(x[train_idx], y[train_idx])
        fold_pred = pipe.predict(x[test_idx])
        fold_proba = pipe.predict_proba(x[test_idx])
        pred[test_idx] = fold_pred
        class_index = {label: i for i, label in enumerate(pipe.named_steps["clf"].classes_)}
        for column, label in enumerate(labels):
            if label in class_index:
                proba[test_idx, column] = fold_proba[:, class_index[label]]
        values, counts = np.unique(y[train_idx], return_counts=True)
        majority[test_idx] = values[int(np.argmax(counts))]
    return pred, proba, majority


def _tree_baseline(x: np.ndarray, y: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Depth-3 gradient boosting on the same vectors. Reported, not shipped."""
    splitter = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    pred = np.empty(len(y), dtype=object)
    for train_idx, test_idx in splitter.split(x, y, groups):
        clf = GradientBoostingClassifier(
            max_depth=3,
            n_estimators=50,
            learning_rate=0.1,
            random_state=SEED,
        )
        clf.fit(x[train_idx], y[train_idx])
        pred[test_idx] = clf.predict(x[test_idx])
    return pred


def _route_latency(questions: list[str], model_path: Path) -> np.ndarray:
    payload = load_router(model_path)
    classify_question(questions[0], payload)
    times = np.empty(len(questions), dtype=np.float64)
    for i, question in enumerate(questions):
        started = time.perf_counter()
        classify_question(question, payload)
        times[i] = time.perf_counter() - started
    return times


def run_benchmark(root: Path, out_dir: Path) -> dict[str, object]:
    rows = collect_rows(root, out_dir)
    y = np.asarray([row["label"] for row in rows])
    groups = np.asarray([row["video_id"] for row in rows])
    labels = [label for label in CLASSES if np.any(y == label)]
    full_x = np.vstack([vectorize(row["features"], FEATURE_NAMES) for row in rows])
    hand_x = np.vstack([vectorize(row["features"], HAND_NAMES) for row in rows])

    full_pred, full_proba, majority = _oof_predict(full_x, y, groups, labels)
    hand_pred, hand_proba, _ = _oof_predict(hand_x, y, groups, labels)
    tree_pred = _tree_baseline(full_x, y, groups)
    rule_pred = np.asarray([lexicon_rule(row["features"]) for row in rows], dtype=object)

    full_regret = retrieval_regret(y, full_pred)
    hand_regret = retrieval_regret(y, hand_pred)
    mode = choose_deployed(full_regret, hand_regret)
    deployed_pred = full_pred if mode == "full" else hand_pred
    deployed_proba = full_proba if mode == "full" else hand_proba
    deployed_x = full_x if mode == "full" else hand_x

    fitted = fit_pipeline(deployed_x, y)
    model_path = out_dir / "intent_router.joblib"
    save_router(model_path, fitted, mode)
    names = list(FEATURE_NAMES if mode == "full" else HAND_NAMES)
    questions = [str(row["question"]) for row in rows]
    route_s = _route_latency(questions, model_path)

    report = {
        "dataset": "aintropy-ai/video-mme-sample10",
        "n_questions": int(len(y)),
        "n_videos": int(len(set(groups.tolist()))),
        "feature_version": FEATURE_VERSION,
        "deployed_feature_mode": mode,
        "deploy_rule": (
            "Out-of-fold retrieval regret. The hand-only model ships only if it "
            "beats the hashed model by more than 0.01. Otherwise the hash ships, "
            "because a fixed lexicon misses paraphrases."
        ),
        "model": "StandardScaler + L2 logistic regression (C=1, class_weight=balanced)",
        "validation": (
            f"stratified group {N_SPLITS}-fold by video_id, shuffle, seed {SEED}. "
            "Questions from the same video stay in one fold."
        ),
        "labels_are": "silver crosswalk from Video-MME task_type, not human retrieval labels",
        "full_regret": full_regret,
        "hand_regret": hand_regret,
        "router": classification_report(y, deployed_pred, labels),
        "full_model": classification_report(y, full_pred, labels),
        "hand_only": classification_report(y, hand_pred, labels),
        "majority_baseline": classification_report(y, majority, labels),
        "lexicon_rule": classification_report(y, rule_pred, labels),
        "tree_baseline": classification_report(y, tree_pred, labels),
        "bootstrap_95": stratified_bootstrap(y, deployed_pred, labels),
        "abstain": abstain_regret(y, deployed_proba, labels, ABSTAIN_TAU),
        "latency": latency_summary(route_s),
        "model_file_bytes": model_path.stat().st_size,
        "parameter_count": parameter_count(fitted),
        "n_features": len(names),
        "top_coefficients": top_coefficients(fitted, names),
        "by_task_type": _by_task_type(rows, deployed_pred),
        "predictions": [
            {
                "question_id": row["question_id"],
                "video_id": row["video_id"],
                "task_type": row["task_type"],
                "silver_label": row["label"],
                "prediction": str(deployed_pred[i]),
                "confidence": float(deployed_proba[i].max()),
            }
            for i, row in enumerate(rows)
        ],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "intent_benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    _print_summary(report)
    return report


def _by_task_type(rows: list[dict[str, object]], pred: np.ndarray) -> list[dict[str, object]]:
    buckets: dict[str, list[int]] = {}
    for i, row in enumerate(rows):
        buckets.setdefault(str(row["task_type"]), []).append(i)
    out = []
    for task in sorted(buckets):
        idx = buckets[task]
        truth = rows[idx[0]]["label"]
        hits = sum(str(pred[i]) == truth for i in idx)
        out.append(
            {
                "task_type": task,
                "silver_label": truth,
                "n": len(idx),
                "accuracy": hits / len(idx),
            }
        )
    return out


def _fmt(value: float) -> str:
    return f"{value:.3f}"


def _print_summary(report: dict[str, object]) -> None:
    router = report["router"]
    majority = report["majority_baseline"]
    rule = report["lexicon_rule"]
    hand = report["hand_only"]
    full = report["full_model"]
    tree = report["tree_baseline"]
    boot = report["bootstrap_95"]
    latency = report["latency"]
    print("")
    print(f"questions              {report['n_questions']}")
    print(f"deployed mode          {report['deployed_feature_mode']}")
    print(f"macro-F1 router        {_fmt(router['macro_f1'])}  95% CI [{_fmt(boot['macro_f1']['ci95_low'])}, {_fmt(boot['macro_f1']['ci95_high'])}]")
    print(f"macro-F1 full          {_fmt(full['macro_f1'])}")
    print(f"macro-F1 hand-only     {_fmt(hand['macro_f1'])}")
    print(f"macro-F1 lexicon rule  {_fmt(rule['macro_f1'])}")
    print(f"macro-F1 majority      {_fmt(majority['macro_f1'])}")
    print(f"macro-F1 tree          {_fmt(tree['macro_f1'])}")
    print(f"balanced accuracy      {_fmt(router['balanced_accuracy'])}")
    print(f"cohen kappa            {_fmt(router['cohen_kappa'])}")
    print(f"retrieval regret       {_fmt(router['retrieval_regret'])}  95% CI [{_fmt(boot['retrieval_regret']['ci95_low'])}, {_fmt(boot['retrieval_regret']['ci95_high'])}]")
    print(f"under-retrieve rate    {_fmt(router['underretrieve_rate'])}")
    abstain = report["abstain"]
    print(f"regret with fan-out    {_fmt(abstain['retrieval_regret'])}  fan-out rate {_fmt(abstain['abstain_rate'])}")
    print(f"latency p50 / p95      {latency['p50_ms']:.3f} ms / {latency['p95_ms']:.3f} ms")
    print(f"parameters / file      {report['parameter_count']} / {report['model_file_bytes']} bytes")
    print(f"features               {report['n_features']}")

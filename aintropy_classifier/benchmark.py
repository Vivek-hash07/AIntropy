"""Out-of-fold benchmark on the Video-MME 10% sample."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from sklearn.model_selection import StratifiedKFold

from aintropy_classifier.data import load_records
from aintropy_classifier.features import FEATURE_NAMES, FEATURE_VERSION, extract_features, vectorize
from aintropy_classifier.metrics import (
    abstain_regret,
    classification_report,
    latency_summary,
    stratified_bootstrap,
)
from aintropy_classifier.model import fit_pipeline, parameter_count, save_router, top_coefficients
from aintropy_classifier.taxonomy import ABSTAIN_TAU, CLASSES

N_SPLITS = 3
SEED = 42


def _cache_path(out_dir: Path) -> Path:
    return out_dir / "features.jsonl"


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
                cached[row["video_id"]] = row
    return cached


def _append_cache(path: Path, row: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(row) + "\n")


def collect_matrix(root: Path, out_dir: Path) -> tuple[list[dict[str, object]], np.ndarray, np.ndarray]:
    records = load_records(root)
    missing = [row["video_id"] for row in records if not Path(str(row["path"])).exists()]
    if missing:
        preview = ", ".join(str(v) for v in missing[:8])
        raise FileNotFoundError(
            f"{len(missing)} videos are missing under {root / 'videos'}. "
            f"Run: python -m aintropy_classifier download. First missing: {preview}"
        )
    cache = _load_cache(_cache_path(out_dir))
    rows: list[dict[str, object]] = []
    for index, record in enumerate(records, start=1):
        video_id = str(record["video_id"])
        cached = cache.get(video_id)
        if cached is None:
            started = time.perf_counter()
            feats = extract_features(str(record["path"]))
            elapsed = time.perf_counter() - started
            cached = {
                "video_id": video_id,
                "feature_version": FEATURE_VERSION,
                "label": record["label"],
                "sub_category": record["sub_category"],
                "domain": record["domain"],
                "duration_bucket": record["duration_bucket"],
                "duration_s": float(np.expm1(feats["log_duration"])),
                "extract_s": elapsed,
                "features": feats,
            }
            _append_cache(_cache_path(out_dir), cached)
            print(f"[{index}/{len(records)}] {video_id} {record['label']} {elapsed:.2f}s", flush=True)
        else:
            print(f"[{index}/{len(records)}] {video_id} cached", flush=True)
        rows.append(cached)
    x = np.vstack([vectorize(row["features"]) for row in rows])
    y = np.asarray([row["label"] for row in rows])
    return rows, x, y


def _oof_predict(x: np.ndarray, y: np.ndarray, labels: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    splitter = StratifiedKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    pred = np.empty(len(y), dtype=object)
    proba = np.zeros((len(y), len(labels)), dtype=np.float64)
    majority = np.empty(len(y), dtype=object)
    for train_idx, test_idx in splitter.split(x, y):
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


def _motion_baseline(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """One-feature logistic regression on temporal change. Same folds as the full model."""
    column = FEATURE_NAMES.index("temporal_mae_mean")
    motion = x[:, [column]]
    splitter = StratifiedKFold(n_splits=N_SPLITS, shuffle=True, random_state=SEED)
    pred = np.empty(len(y), dtype=object)
    for train_idx, test_idx in splitter.split(motion, y):
        pipe = fit_pipeline(motion[train_idx], y[train_idx])
        pred[test_idx] = pipe.predict(motion[test_idx])
    return pred


def run_benchmark(root: Path, out_dir: Path) -> dict[str, object]:
    rows, x, y = collect_matrix(root, out_dir)
    labels = [label for label in CLASSES if np.any(y == label)]
    pred, proba, majority = _oof_predict(x, y, labels)
    motion_pred = _motion_baseline(x, y)
    full = fit_pipeline(x, y)
    model_path = out_dir / "chunk_router.joblib"
    save_router(model_path, full)
    durations = np.asarray([float(row["duration_s"]) for row in rows], dtype=np.float64)
    extract_s = np.asarray([float(row["extract_s"]) for row in rows], dtype=np.float64)
    report = {
        "dataset": "aintropy-ai/video-mme-sample10",
        "n_videos": int(len(y)),
        "n_features": len(FEATURE_NAMES),
        "feature_version": FEATURE_VERSION,
        "model": "StandardScaler + L2 logistic regression (C=1, class_weight=balanced)",
        "validation": f"stratified {N_SPLITS}-fold, shuffle, seed {SEED}",
        "labels_are": "silver crosswalk from Video-MME sub_category, not human chunking labels",
        "router": classification_report(y, pred, labels),
        "majority_baseline": classification_report(y, majority, labels),
        "motion_only_baseline": classification_report(y, motion_pred, labels),
        "bootstrap_95": stratified_bootstrap(y, pred, labels),
        "abstain": abstain_regret(y, proba, labels, ABSTAIN_TAU),
        "latency": latency_summary(extract_s, durations),
        "model_file_bytes": model_path.stat().st_size,
        "parameter_count": parameter_count(full),
        "top_coefficients": top_coefficients(full),
        "predictions": [
            {
                "video_id": row["video_id"],
                "silver_label": row["label"],
                "sub_category": row["sub_category"],
                "duration_bucket": row["duration_bucket"],
                "prediction": str(pred[i]),
                "confidence": float(proba[i].max()),
                "extract_s": float(row["extract_s"]),
            }
            for i, row in enumerate(rows)
        ],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    _print_summary(report)
    return report


def _fmt(value: float) -> str:
    return f"{value:.3f}"


def _print_summary(report: dict[str, object]) -> None:
    router = report["router"]
    majority = report["majority_baseline"]
    motion = report["motion_only_baseline"]
    boot = report["bootstrap_95"]
    latency = report["latency"]["per_video_s"]
    print("")
    print(f"videos                 {report['n_videos']}")
    print(f"macro-F1 router        {_fmt(router['macro_f1'])}  95% CI [{_fmt(boot['macro_f1']['ci95_low'])}, {_fmt(boot['macro_f1']['ci95_high'])}]")
    print(f"macro-F1 majority      {_fmt(majority['macro_f1'])}")
    print(f"macro-F1 motion-only   {_fmt(motion['macro_f1'])}")
    print(f"balanced accuracy      {_fmt(router['balanced_accuracy'])}")
    print(f"cohen kappa            {_fmt(router['cohen_kappa'])}")
    print(f"family accuracy        {_fmt(router['family_accuracy'])}")
    print(f"chunking regret        {_fmt(router['chunking_regret'])}  95% CI [{_fmt(boot['chunking_regret']['ci95_low'])}, {_fmt(boot['chunking_regret']['ci95_high'])}]")
    print(f"under-chunk rate       {_fmt(router['underchunk_rate'])}")
    abstain = report["abstain"]
    print(f"regret with abstain    {_fmt(abstain['chunking_regret'])}  abstain rate {_fmt(abstain['abstain_rate'])}")
    print(f"latency p50 / p95      {latency['p50']:.2f}s / {latency['p95']:.2f}s")
    print(f"parameters / file      {report['parameter_count']} / {report['model_file_bytes']} bytes")

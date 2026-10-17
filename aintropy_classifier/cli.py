"""Command line for download, benchmark, and single-video classification."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aintropy_classifier.data import DATASET_ID, dataset_dir
from aintropy_classifier.features import extract_features, vectorize
from aintropy_classifier.model import load_router
from aintropy_classifier.taxonomy import ABSTAIN_TAU, CLASS_SPEC


def _download(dest: Path, metadata_only: bool) -> None:
    from huggingface_hub import snapshot_download

    patterns = None
    if metadata_only:
        patterns = ["qa/*", "manifest.json", "sample_ids.txt", "README.md", "checksums.sha256"]
    snapshot_download(
        repo_id=DATASET_ID,
        repo_type="dataset",
        local_dir=str(dest),
        allow_patterns=patterns,
    )
    print(f"downloaded {DATASET_ID} to {dest}")


def _classify(video: Path, model_path: Path) -> None:
    payload = load_router(model_path)
    pipe = payload["pipeline"]
    feats = extract_features(str(video))
    proba = pipe.predict_proba(vectorize(feats).reshape(1, -1))[0]
    classes = [str(label) for label in pipe.named_steps["clf"].classes_]
    order = sorted(range(len(classes)), key=lambda i: proba[i], reverse=True)
    top = classes[order[0]]
    confidence = float(proba[order[0]])
    tau = float(payload.get("abstain_tau", ABSTAIN_TAU))
    route = top if confidence >= tau else "generic"
    strategy = (
        CLASS_SPEC[route]["strategy"]
        if route in CLASS_SPEC
        else "Shot-boundary chunking at a low frame rate. Used when the router is not confident."
    )
    result = {
        "video": str(video),
        "route": route,
        "predicted_class": top,
        "confidence": confidence,
        "abstain_tau": tau,
        "strategy": strategy,
        "scores": {classes[i]: float(proba[i]) for i in order},
    }
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chunking-route classifier for incoming video.")
    sub = parser.add_subparsers(dest="command", required=True)

    download = sub.add_parser("download", help="Download the Video-MME 10% sample.")
    download.add_argument("--dest", type=Path, default=None)
    download.add_argument("--metadata-only", action="store_true")

    benchmark = sub.add_parser("benchmark", help="Extract features and run stratified cross-validation.")
    benchmark.add_argument("--data", type=Path, default=None)
    benchmark.add_argument("--out", type=Path, default=Path("results"))

    classify = sub.add_parser("classify", help="Route one video.")
    classify.add_argument("video", type=Path)
    classify.add_argument("--model", type=Path, default=Path("results/chunk_router.joblib"))

    args = parser.parse_args(argv)
    if args.command == "download":
        dest = args.dest or dataset_dir()
        _download(dest, args.metadata_only)
        return 0
    if args.command == "benchmark":
        from aintropy_classifier.benchmark import run_benchmark

        run_benchmark(args.data or dataset_dir(), args.out)
        return 0
    if args.command == "classify":
        _classify(args.video, args.model)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Command line for download, benchmark, and single-question routing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aintropy_classifier.data import DATASET_ID, dataset_dir
from aintropy_intent.model import classify_question, load_router


def _download(dest: Path, with_videos: bool) -> None:
    from huggingface_hub import snapshot_download

    patterns = None
    if not with_videos:
        patterns = ["qa/*", "manifest.json", "sample_ids.txt", "README.md", "checksums.sha256"]
    snapshot_download(
        repo_id=DATASET_ID,
        repo_type="dataset",
        local_dir=str(dest),
        allow_patterns=patterns,
    )
    print(f"downloaded {DATASET_ID} to {dest}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Query-intent router for video retrieval.")
    sub = parser.add_subparsers(dest="command", required=True)

    download = sub.add_parser("download", help="Download the Video-MME 10% sample. Metadata only unless --with-videos.")
    download.add_argument("--dest", type=Path, default=None)
    download.add_argument("--with-videos", action="store_true")

    benchmark = sub.add_parser("benchmark", help="Fit the intent router with grouped cross-validation.")
    benchmark.add_argument("--data", type=Path, default=None)
    benchmark.add_argument("--out", type=Path, default=Path("results"))

    classify = sub.add_parser("classify", help="Route one question.")
    classify.add_argument("question", nargs="+", help="The user query.")
    classify.add_argument("--model", type=Path, default=Path("results/intent_router.joblib"))

    args = parser.parse_args(argv)
    if args.command == "download":
        _download(args.dest or dataset_dir(), args.with_videos)
        return 0
    if args.command == "benchmark":
        from aintropy_intent.benchmark import run_benchmark

        run_benchmark(args.data or dataset_dir(), args.out)
        return 0
    if args.command == "classify":
        payload = load_router(args.model)
        result = classify_question(" ".join(args.question), payload)
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

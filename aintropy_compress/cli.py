"""Command line for a one-file decision and the corpus rollup."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aintropy_compress.benchmark import DATASET, run_benchmark
from aintropy_compress.decide import decide
from aintropy_compress.probe import probe_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lossy-conversion decision for Qwen3-VL captioning.")
    sub = parser.add_subparsers(dest="command", required=True)

    benchmark = sub.add_parser("benchmark", help="Decide the Video-MME sample from metadata.")
    benchmark.add_argument("--data", type=Path, default=DATASET)
    benchmark.add_argument("--out", type=Path, default=Path("results"))

    one = sub.add_parser("decide", help="Decide one video from its metadata.")
    one.add_argument("video", type=Path)

    args = parser.parse_args(argv)
    if args.command == "benchmark":
        run_benchmark(args.data, args.out)
        return 0
    if args.command == "decide":
        choice = decide(probe_file(args.video))
        json.dump(choice, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

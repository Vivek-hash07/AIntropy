"""Command line for one video and for the corpus rollup."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aintropy_chunker.benchmark import DATASET, run_benchmark
from aintropy_chunker.cut import chunk_signal
from aintropy_chunker.scan import sample_video
from aintropy_chunker.taxonomy import POLICIES, resolve


def _chunk_one(path: Path, label: str) -> dict[str, object]:
    name = resolve(label)
    policy = POLICIES[name]
    sample = sample_video(str(path), fps=float(policy["sample_fps"]), need_audio=bool(policy["needs_audio"]))
    chunks = chunk_signal(name, sample.duration_s, sample.times, sample.gray, sample.rms)
    return {
        "video": str(path),
        "label": name,
        "duration_s": sample.duration_s,
        "decode_s": sample.decode_s,
        "n_chunks": len(chunks),
        "chunks": chunks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Type-specific chunker. Emits spans, not an index.")
    sub = parser.add_subparsers(dest="command", required=True)

    benchmark = sub.add_parser("benchmark", help="Chunk the Video-MME sample from the silver class.")
    benchmark.add_argument("--data", type=Path, default=DATASET)
    benchmark.add_argument("--out", type=Path, default=Path("results"))
    benchmark.add_argument("--jobs", type=int, default=4)

    one = sub.add_parser("chunk", help="Chunk one video. Pass the class the router chose.")
    one.add_argument("video", type=Path)
    one.add_argument("--class", dest="label", default="generic")

    args = parser.parse_args(argv)
    if args.command == "benchmark":
        run_benchmark(args.data, args.out, jobs=args.jobs)
        return 0
    if args.command == "chunk":
        json.dump(_chunk_one(args.video, args.label), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

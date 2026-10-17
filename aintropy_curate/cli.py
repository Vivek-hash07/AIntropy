"""Command line for the control-contract gate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aintropy_curate.benchmark import DATASET, run_benchmark
from aintropy_curate.pipeline import explain


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Curate gameplay logs before world-model training.")
    sub = parser.add_subparsers(dest="command", required=True)

    benchmark = sub.add_parser("benchmark", help="Score the gate on the Pearce metadata.")
    benchmark.add_argument("--data", type=Path, default=DATASET)
    benchmark.add_argument("--out", type=Path, default=Path("results"))

    sub.add_parser("explain", help="Print the pipeline and the SDK gaps.")

    args = parser.parse_args(argv)
    if args.command == "benchmark":
        report = run_benchmark(args.data, args.out)
        _print_summary(report)
        return 0
    if args.command == "explain":
        json.dump(explain(), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    return 2


def _print_summary(report: dict[str, object]) -> None:
    pool = report["pool"]
    print("eligible", ", ".join(pool["eligible"]) or "(none)")
    for row in pool["refused"]:
        print("refused", row["source"], ",".join(row["reasons"]))
    for name, row in report["strategies"].items():
        null_share = row["null_share"]["value"]
        blocked = row["blocked_recall"]["value"]
        print(f"{name}: kept {row['kept']} null_share {null_share} blocked_recall {blocked}")


if __name__ == "__main__":
    raise SystemExit(main())

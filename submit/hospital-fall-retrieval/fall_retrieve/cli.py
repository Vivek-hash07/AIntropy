"""Commands: benchmark, explain, query."""

from __future__ import annotations

import argparse
import sys

from fall_retrieve.taxonomy import CLIP_MODEL, IMPACT_G, QUERIES, STRIDE


def explain() -> str:
    return "\n".join(
        [
            "Hospital-at-home falls desk. A witness says someone went down.",
            "The desk has a side-view room camera and a wearable, and it has",
            "to return the seconds. Lying on the couch is not the event.",
            "",
            "The corpus is the University of Rzeszow fall set, cam0 only:",
            "fall-01 through fall-10 and adl-01 through adl-10.",
            f"Every {STRIDE}th PNG is a frame. The mp4 is not required for the join,",
            "because the depth CSV is keyed by that PNG number.",
            "",
            "Pixeltable holds the stills. The index is",
            f"clip.using(model_id={CLIP_MODEL!r}) on the image column.",
            "A query is table.image.similarity(string=...) ordered descending.",
            f"The wearable gate keeps a frame when peak g in the previous 2 seconds",
            f"is at least {IMPACT_G:g} for a fall query, and below that for an upright query.",
            "The depth baseline ranks by body height from the published depth features.",
            "The blend is reciprocal rank fusion of the CLIP list and the height list.",
            "",
            "Ship the highest macro precision@5 across fall-motion, floor-lying,",
            "and upright. A gap under 0.01 is broken by macro MRR.",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fall_retrieve")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("benchmark")
    sub.add_parser("explain")
    query = sub.add_parser("query")
    query.add_argument("text", nargs="+")
    args = parser.parse_args(argv)

    if args.cmd == "explain":
        print(explain())
        return 0
    if args.cmd == "query":
        text = " ".join(args.text)
        print(text)
        print("Known queries:")
        for family, known, impact in QUERIES:
            mark = " <--" if known.lower() == text.lower() else ""
            print(f"  {family:12} impact={impact!s:5} {known}{mark}")
        print("Run benchmark to search the frame index.")
        return 0
    from fall_retrieve.benchmark import run_benchmark

    payload = run_benchmark()
    print(f"shipped {payload['shipped']}")
    print(f"frames {payload['frames']} labels {payload['labels']}")
    for row in payload["systems"]:
        print(
            f"{row['name']:18} macro P@5 {row['precision5']:.3f}  macro MRR {row['mrr']:.3f}"
        )
    print(f"wrote results/fall_benchmark.json in {payload['seconds']:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

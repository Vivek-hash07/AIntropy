"""Command line for the retrieval benchmark and one query."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aintropy_classifier.data import DATASET_ID, dataset_dir
from aintropy_retrieve.taxonomy import GRANULARITY


def _download(dest: Path, with_videos: bool) -> None:
    from huggingface_hub import snapshot_download

    patterns = None
    if not with_videos:
        patterns = [
            "qa/*",
            "subtitles/*",
            "manifest.json",
            "sample_ids.txt",
            "README.md",
            "checksums.sha256",
        ]
    snapshot_download(
        repo_id=DATASET_ID,
        repo_type="dataset",
        local_dir=str(dest),
        allow_patterns=patterns,
    )
    print(f"downloaded {DATASET_ID} to {dest}")


def _query(text: str, scope: str, data: Path | None) -> dict[str, object]:
    from aintropy_retrieve.benchmark import _indexes, _order_from_scores, _videos
    from aintropy_retrieve.data import corpus_roots, load_corpora, load_cues
    from aintropy_retrieve.index import build_docs
    from aintropy_retrieve.text import tokenize

    corpora = load_corpora(data, None)
    questions = [question for rows in corpora.values() for question in rows]
    roots = corpus_roots(data, None)
    cues = {}
    for name, rows in corpora.items():
        cues.update(load_cues(roots[name], {str(question["video_id"]) for question in rows}))
    docs = build_docs(_videos(questions), cues)
    indexes = _indexes(docs)
    granularity = GRANULARITY[scope]
    index = indexes[granularity]
    tokens = tuple(tokenize(text))
    order = _order_from_scores(index, index.score(tokens))
    hits = []
    for rank, index_i in enumerate(order[:5], start=1):
        doc = index.docs[index_i]
        hits.append(
            {
                "rank": rank,
                "doc_id": doc.doc_id,
                "video_id": doc.video_id,
                "corpus": doc.corpus,
                "start": doc.start,
                "end": doc.end,
                "text": doc.text[:240],
            }
        )
    return {"scope": scope, "granularity": granularity, "query": text, "hits": hits}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a retrieval benchmark for three video corpora.")
    sub = parser.add_subparsers(dest="command", required=True)

    download = sub.add_parser("download", help="Download questions and subtitles. Videos only with --with-videos.")
    download.add_argument("--dest", type=Path, default=None)
    download.add_argument("--with-videos", action="store_true")

    benchmark = sub.add_parser("benchmark", help="Build the benchmark and score BM25 on it.")
    benchmark.add_argument("--data", type=Path, default=None, help="Video-MME sample. Split into short, medium, and long.")
    benchmark.add_argument(
        "--corpus",
        action="append",
        default=None,
        help="NAME=DIR with qa/test.jsonl and subtitles/. Pass three.",
    )
    benchmark.add_argument("--out", type=Path, default=Path("results"))

    query = sub.add_parser("query", help="Retrieve the top sections for one question.")
    query.add_argument("question", nargs="+")
    query.add_argument("--scope", default="section", choices=sorted(GRANULARITY))
    query.add_argument("--data", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.command == "download":
        _download(args.dest or dataset_dir(), args.with_videos)
        return 0
    if args.command == "benchmark":
        from aintropy_retrieve.benchmark import run_benchmark

        run_benchmark(args.data, args.corpus, args.out)
        return 0
    if args.command == "query":
        payload = _query(" ".join(args.question), args.scope, args.data)
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

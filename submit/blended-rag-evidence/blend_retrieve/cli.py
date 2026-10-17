"""Commands: benchmark, explain, query."""

from __future__ import annotations

import argparse
import sys

from blend_retrieve.fuse import route, weights_for
from blend_retrieve.taxonomy import DENSE_MODEL, RRF_K, SPARSE_MODEL, WEIGHTS


def explain() -> str:
    lines = [
        "Nutrition evidence desk. The corpus is NFCorpus: NutritionFacts.org",
        "headlines as queries, PubMed abstracts as documents, title and abstract",
        "kept as separate fields.",
        "",
        "1. Tokenize. BM25 drops stopwords. The router does not.",
        "2. BM25 on the title, BM25 on the abstract, BM25 on the bag of both.",
        "   best_fields takes the max. most_fields takes the sum.",
        "3. Dense kNN. BGE small, passage and query encoders, stored in Chroma.",
        f"   model {DENSE_MODEL}.",
        "4. SPLADE sparse encoder, its own inverted index.",
        f"   model {SPARSE_MODEL}.",
        f"5. Reciprocal rank fusion, k={RRF_K}.",
        "   rrf_dense_best is kNN plus best field.",
        "   rrf_splade_best is the sparse encoder plus best field.",
        "   rrf_all is the three lists at equal weight.",
        "6. The router reads the query string:",
        "   a question mark or a leading question word -> semantic",
        "   one token, or any digit -> lexical",
        "   otherwise -> hybrid",
        "   weights " + json_weights(),
        "7. Ship the highest Hit@5. A gap under 0.01 is broken by nDCG@10.",
    ]
    return "\n".join(lines)


def json_weights() -> str:
    parts = []
    for name, weights in WEIGHTS.items():
        rendered = ", ".join(f"{key}={value:g}" for key, value in weights.items())
        parts.append(f"{name} ({rendered})")
    return "; ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="blend_retrieve")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("benchmark")
    sub.add_parser("explain")
    query = sub.add_parser("query")
    query.add_argument("text")
    args = parser.parse_args(argv)

    if args.cmd == "explain":
        print(explain())
        return 0
    if args.cmd == "query":
        kind = route(args.text)
        print(f"route {kind}")
        print(f"weights {weights_for(kind)}")
        print("Run benchmark to build the index. This command only classifies the query.")
        return 0
    if args.cmd == "benchmark":
        from blend_retrieve.benchmark import run_benchmark

        payload = run_benchmark()
        print(f"shipped {payload['shipped']}")
        print(f"queries {payload['queries']} docs {payload['docs']} routes {payload['routes']}")
        for row in payload["systems"]:
            print(
                f"{row['name']:18} hit@5 {row['hit5']:.3f}  nDCG@10 {row['ndcg10']:.3f}  MRR {row['mrr']:.3f}"
            )
        print(f"wrote results/blend_benchmark.json in {payload['seconds']:.1f}s")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())

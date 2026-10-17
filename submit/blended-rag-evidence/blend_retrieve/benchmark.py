"""Build the three indexes, fuse them, and score the NFCorpus test split."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from blend_retrieve.bm25 import BM25
from blend_retrieve.fuse import rrf, route, weights_for
from blend_retrieve.index import (
    CACHE,
    DenseEncoder,
    DenseIndex,
    SparseEncoder,
    SparseIndex,
    cache_dense,
    cache_sparse,
    load_dense,
    load_sparse,
)
from blend_retrieve.load import ROOT, load_corpus, load_qrels, load_test_queries
from blend_retrieve.metrics import mean_interval, per_query, ship
from blend_retrieve.taxonomy import DENSE_MODEL, SPARSE_MODEL, TOP_K
from blend_retrieve.tokenize import tokenize

RESULTS = ROOT / "results" / "blend_benchmark.json"

SYSTEMS = (
    "bm25_text",
    "bm25_title",
    "bm25_cross",
    "bm25_best",
    "bm25_most",
    "dense",
    "splade",
    "rrf_dense_best",
    "rrf_splade_best",
    "rrf_all",
    "routed",
)


def _top(scores: np.ndarray, ids: list[str], k: int) -> list[str]:
    if scores.size == 0:
        return []
    order = np.lexsort((np.asarray(ids), -scores))
    return [ids[int(index)] for index in order[:k]]


def _passage(doc: dict[str, str]) -> str:
    title = doc["title"].strip()
    text = doc["text"].strip()
    if title and text:
        return f"{title}\n{text}"
    return title or text


def run_benchmark() -> dict[str, object]:
    started = time.perf_counter()
    docs = load_corpus()
    queries = load_test_queries()
    qrels = load_qrels()
    ids = [doc["id"] for doc in docs]
    titles = [tokenize(doc["title"], drop_stop=True) for doc in docs]
    texts = [tokenize(doc["text"], drop_stop=True) for doc in docs]
    bags = [title + text for title, text in zip(titles, texts, strict=True)]

    title_index = BM25(titles)
    text_index = BM25(texts)
    cross_index = BM25(bags)

    passages = [_passage(doc) for doc in docs]
    dense_path = CACHE / "dense.npz"
    sparse_path = CACHE / "splade.npz"
    cached_dense = load_dense(dense_path)
    cached_sparse = load_sparse(sparse_path)
    dense_encoder = DenseEncoder()
    sparse_encoder = SparseEncoder()
    if cached_dense is not None and cached_dense[0] == ids:
        dense_matrix = cached_dense[1]
    else:
        dense_matrix = dense_encoder.passages(passages)
        cache_dense(dense_path, ids, dense_matrix)
    if cached_sparse is not None and cached_sparse[0] == ids:
        sparse_rows = cached_sparse[1]
    else:
        sparse_rows = sparse_encoder.passages(passages)
        cache_sparse(sparse_path, ids, sparse_rows)

    dense_index = DenseIndex(ids, dense_matrix)
    sparse_index = SparseIndex(ids, sparse_rows)
    query_text = [query["text"] for query in queries]
    dense_queries = dense_encoder.queries(query_text)
    sparse_queries = sparse_encoder.queries(query_text)

    per_system: dict[str, list[dict[str, float]]] = {name: [] for name in SYSTEMS}
    routes: list[str] = []
    timings: dict[str, list[float]] = defaultdict(list)

    for query_index, query in enumerate(queries):
        grades = qrels[query["id"]]
        kind = route(query["text"])
        routes.append(kind)
        tokens = tokenize(query["text"], drop_stop=True)

        t0 = time.perf_counter()
        title_scores = title_index.score(tokens)
        text_scores = text_index.score(tokens)
        cross_scores = cross_index.score(tokens)
        title_top = _top(title_scores, ids, TOP_K)
        text_top = _top(text_scores, ids, TOP_K)
        cross_top = _top(cross_scores, ids, TOP_K)
        best_top = _top(np.maximum(title_scores, text_scores), ids, TOP_K)
        most_top = _top(title_scores + text_scores, ids, TOP_K)
        timings["bm25"].append(time.perf_counter() - t0)

        t0 = time.perf_counter()
        dense_top = dense_index.search(dense_queries[query_index], TOP_K)
        timings["dense"].append(time.perf_counter() - t0)

        t0 = time.perf_counter()
        term_ids, term_values = sparse_queries[query_index]
        splade_top = sparse_index.search(term_ids, term_values, TOP_K)
        timings["splade"].append(time.perf_counter() - t0)

        fused = {
            "bm25_text": text_top,
            "bm25_title": title_top,
            "bm25_cross": cross_top,
            "bm25_best": best_top,
            "bm25_most": most_top,
            "dense": dense_top,
            "splade": splade_top,
            "rrf_dense_best": rrf([(dense_top, 1.0), (best_top, 1.0)]),
            "rrf_splade_best": rrf([(splade_top, 1.0), (best_top, 1.0)]),
            "rrf_all": rrf([(dense_top, 1.0), (splade_top, 1.0), (best_top, 1.0)]),
            "routed": rrf(
                [
                    (best_top, weights_for(kind)["bm25_best"]),
                    (splade_top, weights_for(kind)["splade"]),
                    (dense_top, weights_for(kind)["dense"]),
                ]
            ),
        }
        for name, order in fused.items():
            per_system[name].append(per_query(order, grades))

    rows = []
    by_route: dict[str, dict[str, dict[str, float]]] = {}
    for name in SYSTEMS:
        hit5 = [row["hit5"] for row in per_system[name]]
        hit10 = [row["hit10"] for row in per_system[name]]
        rr = [row["rr"] for row in per_system[name]]
        ndcg = [row["ndcg10"] for row in per_system[name]]
        summary = {
            "name": name,
            "hit5": mean_interval(hit5)["mean"],
            "hit5_lo": mean_interval(hit5)["lo"],
            "hit5_hi": mean_interval(hit5)["hi"],
            "hit10": mean_interval(hit10)["mean"],
            "mrr": mean_interval(rr)["mean"],
            "ndcg10": mean_interval(ndcg)["mean"],
            "ndcg10_lo": mean_interval(ndcg)["lo"],
            "ndcg10_hi": mean_interval(ndcg)["hi"],
        }
        rows.append(summary)
        by_route[name] = {}
        for kind in ("lexical", "semantic", "hybrid"):
            chosen = [per_system[name][index] for index, label in enumerate(routes) if label == kind]
            by_route[name][kind] = {
                "n": len(chosen),
                "hit5": mean_interval([row["hit5"] for row in chosen])["mean"] if chosen else 0.0,
                "ndcg10": mean_interval([row["ndcg10"] for row in chosen])["mean"] if chosen else 0.0,
            }

    winner = ship(rows)
    route_counts = {kind: routes.count(kind) for kind in ("lexical", "semantic", "hybrid")}
    latency = {}
    for name, samples in timings.items():
        array = np.asarray(samples, dtype=np.float64) * 1000.0
        latency[name] = {
            "median_ms": float(np.percentile(array, 50)),
            "p95_ms": float(np.percentile(array, 95)),
        }
    payload = {
        "dataset": "BeIR/nfcorpus test",
        "docs": len(docs),
        "queries": len(queries),
        "dense_model": DENSE_MODEL,
        "sparse_model": SPARSE_MODEL,
        "routes": route_counts,
        "systems": rows,
        "by_route": by_route,
        "shipped": winner,
        "latency_ms": latency,
        "seconds": time.perf_counter() - started,
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload

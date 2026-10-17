"""Build the benchmark set and score a BM25 retriever on it.

The headline is a mean of scopes inside each duration corpus, then a mean of
the three corpora. A corpus with more questions does not get a louder vote.
"""

from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from aintropy_retrieve.data import corpus_roots, load_corpora, load_cues
from aintropy_retrieve.index import BM25, Doc, build_docs
from aintropy_retrieve.judge import hard_negatives, positives_for
from aintropy_retrieve.metrics import (
    bootstrap,
    choose_deployed,
    entropy,
    first_relevant,
    hit_at,
    mcc,
    micro_mean,
    ndcg_at,
    rank_order,
    recall_at,
    stratified_mean,
    support,
    video_rank,
)
from aintropy_retrieve.reader import predict
from aintropy_retrieve.taxonomy import GRANULARITY, HEADLINE_K, N_BOOT, REPORT_KS, SEED

SYSTEMS = ("routed", "section", "video", "random")
_METRIC_NAMES = {
    "hit_at_1": "hit_at_1",
    "hit_at_5": "hit_at_5",
    "hit_at_10": "hit_at_10",
    "video_hit_at_1": "video_hit_at_1",
    "video_hit_at_5": "video_hit_at_5",
    "video_hit_at_10": "video_hit_at_10",
    "mrr": "mrr",
    "ndcg_at_10": "ndcg_at_10",
    "recall_at_5": "recall_at_5",
    "correct": "answer_accuracy",
    "lost": "conditional_answer_regret",
}


def _videos(questions: list[dict[str, object]]) -> list[dict[str, object]]:
    seen: set[str] = set()
    rows: list[dict[str, object]] = []
    for question in questions:
        video_id = str(question["video_id"])
        if video_id in seen:
            continue
        seen.add(video_id)
        rows.append(
            {
                "video_id": video_id,
                "corpus": question["corpus"],
                "sub_category": question["sub_category"],
            }
        )
    return rows


def _stratum_weights(questions: list[dict[str, object]]) -> dict[str, float]:
    counts: Counter[tuple[str, str]] = Counter(
        (str(question["corpus"]), str(question["scope"])) for question in questions
    )
    scopes_in: dict[str, set[str]] = defaultdict(set)
    for corpus, scope in counts:
        scopes_in[corpus].add(scope)
    n_corpora = len(scopes_in)
    weights: dict[str, float] = {}
    for question in questions:
        corpus = str(question["corpus"])
        scope = str(question["scope"])
        weights[str(question["question_id"])] = 1.0 / (n_corpora * len(scopes_in[corpus]) * counts[(corpus, scope)])
    return weights


def _indexes(docs: list[Doc], fit: list[Doc] | None = None) -> dict[str, BM25]:
    grouped: dict[str, list[Doc]] = defaultdict(list)
    fit_grouped: dict[str, list[Doc]] = defaultdict(list)
    for doc in docs:
        grouped[doc.granularity].append(doc)
    if fit is not None:
        for doc in fit:
            fit_grouped[doc.granularity].append(doc)
    built: dict[str, BM25] = {}
    for granularity, rows in grouped.items():
        fit_rows = None if fit is None else fit_grouped.get(granularity, [])
        built[granularity] = BM25(rows, fit_rows)
    return built


def _order_from_scores(index: BM25, scores: list[float]) -> list[int]:
    return rank_order(scores, index.doc_ids)


def _random_order(question_id: str, index: BM25) -> list[int]:
    seed = int.from_bytes(question_id.encode("utf-8"), "little", signed=False) % (2**32)
    # Mix in a fixed salt so a short id does not collide with SEED elsewhere.
    rng = np.random.default_rng((seed ^ SEED) & 0xFFFFFFFF)
    noise = rng.random(len(index.docs))
    return rank_order(noise.tolist(), index.doc_ids)


def _moment(
    order: list[int],
    docs: list[Doc],
    positive_ids: set[str],
) -> dict[str, float | int | None]:
    """None when this index has no relevant document. That is coverage, not a miss."""
    if not positive_ids:
        return {
            "hit_at_1": None,
            "hit_at_5": None,
            "hit_at_10": None,
            "mrr": None,
            "ndcg_at_10": None,
            "recall_at_5": None,
        }
    order_ids = [docs[index].doc_id for index in order]
    rank = first_relevant(order_ids, positive_ids)
    out: dict[str, float | int | None] = {}
    for k in REPORT_KS:
        out[f"hit_at_{k}"] = hit_at(rank, k)
    out["mrr"] = 0.0 if rank is None else 1.0 / rank
    out["ndcg_at_10"] = ndcg_at(order_ids, positive_ids, 10)
    out["recall_at_5"] = recall_at(order_ids, positive_ids, HEADLINE_K)
    return out


def _video_hits(order: list[int], docs: list[Doc], source: str, present: bool) -> dict[str, int | None]:
    if not present:
        return {f"video_hit_at_{k}": None for k in REPORT_KS}
    rank = video_rank([docs[index].video_id for index in order], source)
    return {f"video_hit_at_{k}": hit_at(rank, k) for k in REPORT_KS}


def _reader_correct(order: list[int], docs: list[Doc], question: dict[str, object], present: bool) -> int | None:
    if not present or not order:
        return None
    tokens: list[str] = []
    for index in order[:HEADLINE_K]:
        tokens.extend(docs[index].tokens)
    return int(predict(tokens, question["options"]) == question["answer"])


def _lost(oracle_correct: int | None, retrieved_correct: int | None) -> int | None:
    if oracle_correct != 1 or retrieved_correct is None:
        return None
    return int(retrieved_correct == 0)


def _score_index(
    index: BM25,
    query_tokens: tuple[str, ...],
    question: dict[str, object],
    positive_ids: set[str],
    order: list[int] | None = None,
) -> dict[str, object]:
    source = str(question["video_id"])
    present = any(doc.video_id == source for doc in index.docs)
    if order is None:
        order = _order_from_scores(index, index.score(query_tokens))
    row: dict[str, object] = {}
    row.update(_moment(order, index.docs, positive_ids))
    row.update(_video_hits(order, index.docs, source, present))
    row["correct"] = _reader_correct(order, index.docs, question, present)
    row["top1_corpus"] = index.docs[order[0]].corpus if order else None
    return row


def _pack(rows: list[dict[str, object]], corpus_order: list[str]) -> dict[str, object]:
    packed: dict[str, object] = {}
    for key, name in _METRIC_NAMES.items():
        packed[name] = stratified_mean(rows, key, corpus_order)
        packed[f"{name}_micro"] = micro_mean(rows, key)
        packed[f"n_{name}"] = support(rows, key)
    return packed


def _phi(rows: list[dict[str, object]], hit_key: str) -> dict[str, object]:
    paired = [row for row in rows if row.get(hit_key) is not None and row.get("correct") is not None]
    if not paired:
        return {"n": 0, "phi": None}
    value = mcc([int(row[hit_key]) for row in paired], [int(row["correct"]) for row in paired])
    return {"n": len(paired), "phi": value}


def _by_scope(rows: list[dict[str, object]], corpus_order: list[str]) -> list[dict[str, object]]:
    scopes = sorted({str(row["scope"]) for row in rows})
    table = []
    for scope in scopes:
        subset = [row for row in rows if row["scope"] == scope]
        table.append(
            {
                "scope": scope,
                "n": len(subset),
                "hit_at_5": stratified_mean(subset, "hit_at_5", corpus_order),
                "video_hit_at_5": stratified_mean(subset, "video_hit_at_5", corpus_order),
                "answer_accuracy": stratified_mean(subset, "correct", corpus_order),
                "conditional_answer_regret": stratified_mean(subset, "lost", corpus_order),
                "moment_hit_phi": _phi(subset, "hit_at_5")["phi"],
                "video_hit_phi": _phi(subset, "video_hit_at_5")["phi"],
            }
        )
    return table


def _by_corpus(rows: list[dict[str, object]], corpus_order: list[str]) -> list[dict[str, object]]:
    table = []
    for corpus in corpus_order:
        subset = [row for row in rows if row["corpus"] == corpus]
        table.append(
            {
                "corpus": corpus,
                "n": len(subset),
                "hit_at_5": stratified_mean(subset, "hit_at_5", [corpus]),
                "video_hit_at_5": stratified_mean(subset, "video_hit_at_5", [corpus]),
                "answer_accuracy": stratified_mean(subset, "correct", [corpus]),
                "conditional_answer_regret": stratified_mean(subset, "lost", [corpus]),
                "mrr": stratified_mean(subset, "mrr", [corpus]),
                "ndcg_at_10": stratified_mean(subset, "ndcg_at_10", [corpus]),
            }
        )
    return table


def _cell_counts(questions: list[dict[str, object]]) -> dict[str, object]:
    counts: Counter[tuple[str, str, str]] = Counter(
        (str(q["corpus"]), str(q["scope"]), str(q["domain"])) for q in questions
    )
    corpora = sorted({key[0] for key in counts})
    scopes = sorted({key[1] for key in counts})
    domains = sorted({key[2] for key in counts})
    filled = [
        {"corpus": corpus, "scope": scope, "domain": domain, "n": counts[(corpus, scope, domain)]}
        for corpus, scope, domain in sorted(counts)
    ]
    grid = len(corpora) * len(scopes) * len(domains)
    return {
        "filled_cells": len(filled),
        "grid_cells": grid,
        "empty_cells": grid - len(filled),
        "min_cell": min(counts.values()) if counts else 0,
        "max_cell": max(counts.values()) if counts else 0,
        "cells": filled,
    }


def _fmt(value: object) -> str:
    if value is None:
        return "  n/a"
    return f"{float(value):.3f}"


def _print_summary(report: dict[str, object]) -> None:
    print("")
    print(f"questions              {report['n_questions']}")
    print(f"with transcript        {report['n_with_transcript']}")
    print(f"moment-judged          {report['n_moment_judged']}")
    print(f"deployed index         {report['deployed']}")
    print(f"oracle accuracy        {_fmt(report['oracle_accuracy'])}")
    print(f"closed-book accuracy   {_fmt(report['closed_book_accuracy'])}")
    for name in SYSTEMS:
        system = report["systems"][name]
        print(
            f"{name:<22} hit@5 {_fmt(system['hit_at_5'])}  "
            f"video@5 {_fmt(system['video_hit_at_5'])}  "
            f"answer {_fmt(system['answer_accuracy'])}  "
            f"regret {_fmt(system['conditional_answer_regret'])}"
        )
    boot = report["bootstrap_95"][str(report["deployed"])]["answer_accuracy"]
    if boot is not None:
        print(f"deployed answer CI     {_fmt(boot['ci95_low'])} .. {_fmt(boot['ci95_high'])}")
    latency = report["latency"]
    print(f"latency p50 / p95      {latency['p50_ms']:.3f} ms / {latency['p95_ms']:.3f} ms")
    phi = report["predictor"]
    print(f"phi moment hit vs ans  {_fmt(phi['moment_hit']['phi'])}  n={phi['moment_hit']['n']}")
    print(f"phi video hit vs ans   {_fmt(phi['video_hit']['phi'])}  n={phi['video_hit']['n']}")


def run_benchmark(
    data: str | Path | None = None,
    corpus_args: list[str] | None = None,
    out_dir: str | Path = "results",
) -> dict[str, object]:
    started = time.perf_counter()
    corpora = load_corpora(data, corpus_args)
    corpus_order = list(corpora)
    questions = [question for name in corpus_order for question in corpora[name]]
    roots = corpus_roots(data, corpus_args)
    cues = {}
    for name in corpus_order:
        ids = {str(question["video_id"]) for question in corpora[name]}
        cues.update(load_cues(roots[name], ids))
    videos = _videos(questions)
    docs = build_docs(videos, cues)
    if not docs:
        raise RuntimeError("no subtitle text to index. Run: python -m aintropy_retrieve download")
    weights = _stratum_weights(questions)
    negatives = {
        str(video["video_id"]): hard_negatives(str(video["video_id"]), str(video["sub_category"]), videos)
        for video in videos
    }
    buckets: dict[tuple[str, str], list[Doc]] = defaultdict(list)
    for doc in docs:
        buckets[(doc.video_id, doc.granularity)].append(doc)
    video_doc = {doc.video_id: doc for doc in docs if doc.granularity == "video"}

    by_corpus: dict[str, list[Doc]] = defaultdict(list)
    for doc in docs:
        by_corpus[doc.corpus].append(doc)
    pooled = _indexes(docs)
    native = {name: _indexes(by_corpus[name]) for name in corpus_order}
    foreign = {}
    for name in corpus_order:
        others = [doc for other, rows in by_corpus.items() if other != name for doc in rows]
        foreign[name] = _indexes(by_corpus[name], others)

    system_rows: dict[str, list[dict[str, object]]] = {name: [] for name in SYSTEMS}
    cross_rows: list[dict[str, object]] = []
    items: list[dict[str, object]] = []
    predictions: list[dict[str, object]] = []
    oracle_rows: list[dict[str, object]] = []
    closed_rows: list[dict[str, object]] = []

    for question in questions:
        video_id = str(question["video_id"])
        scope = str(question["scope"])
        own = GRANULARITY[scope]
        positive_sets = {
            granularity: {
                doc.doc_id
                for doc in positives_for(question, buckets.get((video_id, granularity), []), granularity)
            }
            for granularity in ("frame", "section", "video")
        }
        whole = video_doc.get(video_id)
        oracle_correct = None if whole is None else int(predict(list(whole.tokens), question["options"]) == question["answer"])
        closed_correct = int(predict(list(question["query_tokens"]), question["options"]) == question["answer"])
        base = {"question_id": question["question_id"], "corpus": question["corpus"], "scope": scope, "domain": question["domain"]}
        oracle_rows.append({**base, "correct": oracle_correct})
        closed_rows.append({**base, "correct": closed_correct})

        scored: dict[str, dict[str, object]] = {}
        for name, granularity, index in (
            ("routed", own, pooled[own]),
            ("section", "section", pooled["section"]),
            ("video", "video", pooled["video"]),
        ):
            started_q = time.perf_counter()
            order = _order_from_scores(index, index.score(question["query_tokens"]))
            elapsed = time.perf_counter() - started_q
            row = _score_index(index, question["query_tokens"], question, positive_sets[granularity], order)
            row["lost"] = _lost(oracle_correct, row["correct"])
            row.update(base)
            if name == "routed":
                row["latency_s"] = elapsed
            system_rows[name].append(row)
            scored[name] = row

        random_index = pooled[own]
        random_order = _random_order(str(question["question_id"]), random_index)
        random_row = _score_index(
            random_index,
            question["query_tokens"],
            question,
            positive_sets[own],
            random_order,
        )
        random_row["lost"] = _lost(oracle_correct, random_row["correct"])
        random_row.update(base)
        system_rows["random"].append(random_row)

        native_index = native[str(question["corpus"])][own]
        foreign_index = foreign[str(question["corpus"])][own]
        native_row = _score_index(
            native_index, question["query_tokens"], question, positive_sets[own]
        )
        foreign_row = _score_index(
            foreign_index, question["query_tokens"], question, positive_sets[own]
        )
        cross_rows.append(
            {
                **base,
                "hit_at_5": native_row["hit_at_5"],
                "foreign_hit_at_5": foreign_row["hit_at_5"],
                "correct": native_row["correct"],
                "foreign_correct": foreign_row["correct"],
                "lost": _lost(oracle_correct, native_row["correct"]),
                "foreign_lost": _lost(oracle_correct, foreign_row["correct"]),
                "video_hit_at_5": native_row["video_hit_at_5"],
                "foreign_video_hit_at_5": foreign_row["video_hit_at_5"],
            }
        )

        own_positives = [
            doc
            for doc in positives_for(question, buckets.get((video_id, own), []), own)
        ]
        items.append(
            {
                "question_id": question["question_id"],
                "video_id": video_id,
                "corpus": question["corpus"],
                "scope": scope,
                "domain": question["domain"],
                "sub_category": question["sub_category"],
                "task_type": question["task_type"],
                "query": question["question"],
                "answer": question["answer"],
                "moment_judged": bool(own_positives),
                "has_transcript": video_id in video_doc,
                "positive_doc_ids": [doc.doc_id for doc in own_positives],
                "positive_spans": [
                    {"doc_id": doc.doc_id, "start": doc.start, "end": doc.end} for doc in own_positives
                ],
                "hard_negatives": negatives[video_id],
                "stratum_weight": weights[str(question["question_id"])],
            }
        )
        routed = scored["routed"]
        predictions.append(
            {
                "question_id": question["question_id"],
                "video_id": video_id,
                "corpus": question["corpus"],
                "scope": scope,
                "domain": question["domain"],
                "moment_judged": bool(own_positives),
                "oracle_correct": oracle_correct,
                "closed_correct": closed_correct,
                "routed_hit_at_5": routed["hit_at_5"],
                "routed_video_hit_at_5": routed["video_hit_at_5"],
                "routed_correct": routed["correct"],
                "routed_lost": routed["lost"],
                "section_hit_at_5": scored["section"]["hit_at_5"],
                "section_correct": scored["section"]["correct"],
                "video_hit_at_5": scored["video"]["hit_at_5"],
                "video_correct": scored["video"]["correct"],
                "random_hit_at_5": random_row["hit_at_5"],
                "random_correct": random_row["correct"],
                "native_hit_at_5": native_row["hit_at_5"],
                "foreign_hit_at_5": foreign_row["hit_at_5"],
                "top1_corpus": routed["top1_corpus"],
            }
        )

    systems = {name: _pack(system_rows[name], corpus_order) for name in SYSTEMS}
    deployed = choose_deployed(systems)
    cross_pack = {
        "native_hit_at_5": stratified_mean(cross_rows, "hit_at_5", corpus_order),
        "foreign_hit_at_5": stratified_mean(cross_rows, "foreign_hit_at_5", corpus_order),
        "native_video_hit_at_5": stratified_mean(cross_rows, "video_hit_at_5", corpus_order),
        "foreign_video_hit_at_5": stratified_mean(cross_rows, "foreign_video_hit_at_5", corpus_order),
        "native_answer_accuracy": stratified_mean(cross_rows, "correct", corpus_order),
        "foreign_answer_accuracy": stratified_mean(cross_rows, "foreign_correct", corpus_order),
        "native_conditional_answer_regret": stratified_mean(cross_rows, "lost", corpus_order),
        "foreign_conditional_answer_regret": stratified_mean(cross_rows, "foreign_lost", corpus_order),
        "by_corpus": [],
    }
    for corpus in corpus_order:
        subset = [row for row in cross_rows if row["corpus"] == corpus]
        cross_pack["by_corpus"].append(
            {
                "corpus": corpus,
                "native_hit_at_5": stratified_mean(subset, "hit_at_5", [corpus]),
                "foreign_hit_at_5": stratified_mean(subset, "foreign_hit_at_5", [corpus]),
                "native_answer_accuracy": stratified_mean(subset, "correct", [corpus]),
                "foreign_answer_accuracy": stratified_mean(subset, "foreign_correct", [corpus]),
            }
        )

    confusion = {corpus: {other: 0 for other in corpus_order} for corpus in corpus_order}
    for row in system_rows["routed"]:
        top = row.get("top1_corpus")
        corpus = str(row["corpus"])
        if top in confusion.get(corpus, {}):
            confusion[corpus][str(top)] += 1

    other_corpus_negatives = 0
    negative_total = 0
    for item in items:
        for negative in item["hard_negatives"]:
            negative_total += 1
            if negative["corpus"] != item["corpus"]:
                other_corpus_negatives += 1

    latencies = [float(row["latency_s"]) for row in system_rows["routed"] if "latency_s" in row]
    latency_arr = np.asarray(latencies, dtype=np.float64) if latencies else np.asarray([0.0])
    boot = {
        name: {
            "hit_at_5": bootstrap(system_rows[name], "hit_at_5", corpus_order),
            "video_hit_at_5": bootstrap(system_rows[name], "video_hit_at_5", corpus_order),
            "answer_accuracy": bootstrap(system_rows[name], "correct", corpus_order),
            "conditional_answer_regret": bootstrap(system_rows[name], "lost", corpus_order),
        }
        for name in SYSTEMS
    }
    report: dict[str, object] = {
        "dataset": "three duration corpora from the Video-MME 10% sample",
        "corpora": corpus_order,
        "n_questions": len(questions),
        "n_videos": len(videos),
        "n_documents": {granularity: sum(1 for doc in docs if doc.granularity == granularity) for granularity in ("frame", "section", "video")},
        "n_with_transcript": sum(1 for question in questions if str(question["video_id"]) in video_doc),
        "n_moment_judged": sum(1 for item in items if item["moment_judged"]),
        "deployed": deployed,
        "deploy_rule": (
            "Ship the eligible index with the lowest conditional answer regret. "
            "Indexes within 0.01 regret are broken by answer accuracy, then by the video index."
        ),
        "headline": "Unweighted mean of the three scopes inside a corpus, then of the three corpora.",
        "oracle_accuracy": stratified_mean(oracle_rows, "correct", corpus_order),
        "oracle_accuracy_micro": micro_mean(oracle_rows, "correct"),
        "closed_book_accuracy": stratified_mean(closed_rows, "correct", corpus_order),
        "closed_book_accuracy_micro": micro_mean(closed_rows, "correct"),
        "systems": systems,
        "by_scope": _by_scope(system_rows["routed"], corpus_order),
        "by_corpus": _by_corpus(system_rows["routed"], corpus_order),
        "video_by_scope": _by_scope(system_rows["video"], corpus_order),
        "video_by_corpus": _by_corpus(system_rows["video"], corpus_order),
        "cross_dataset": cross_pack,
        "top1_corpus_counts": confusion,
        "predictor": {
            "moment_hit": _phi(system_rows["routed"], "hit_at_5"),
            "video_hit": _phi(system_rows["routed"], "video_hit_at_5"),
            "by_scope": _by_scope(system_rows["routed"], corpus_order),
        },
        "diversity": {
            "corpus": entropy([str(question["corpus"]) for question in questions]),
            "scope": entropy([str(question["scope"]) for question in questions]),
            "domain": entropy([str(question["domain"]) for question in questions]),
            "task_type": entropy([str(question["task_type"]) for question in questions]),
            "sub_category": entropy([str(question["sub_category"]) for question in questions]),
            "cells": _cell_counts(questions),
            "hard_negative_cross_corpus_rate": (
                other_corpus_negatives / negative_total if negative_total else None
            ),
            "stratum_weight_sum": sum(weights.values()),
        },
        "latency": {
            "mean_ms": float(latency_arr.mean() * 1e3),
            "p50_ms": float(np.percentile(latency_arr, 50) * 1e3),
            "p95_ms": float(np.percentile(latency_arr, 95) * 1e3),
        },
        "bootstrap_95": boot,
        "bootstrap_reps": N_BOOT,
        "protocol": {
            "ranker": "bm25",
            "k1": 1.2,
            "b": 0.75,
            "headline_k": HEADLINE_K,
            "frame_window_s": 8.0,
            "section_window_s": 30.0,
            "query": "question text only; options are not query terms",
            "video_relevant": "the video the question was written for",
            "moment_relevant": (
                "a window of the source video that contains a correct-option token "
                "absent from the question and from every distractor, and that contains "
                "more correct-option tokens than any distractor. A question with no "
                "such window is left out of hit rate"
            ),
            "reader": "option whose tokens occur most often in the top-5 texts; a tie abstains",
            "oracle": "the same reader on the full source transcript",
            "cross": "held-out corpus is the index; IDF is fit on the other two corpora",
            "pooled": "one index over all three corpora, which is the real-world candidate set",
        },
        "predictions": predictions,
        "elapsed_s": time.perf_counter() - started,
    }

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "retrieval_benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    with (out / "retrieval_queries.jsonl").open("w") as handle:
        for item in items:
            handle.write(json.dumps(item) + "\n")
    _print_summary(report)
    print(f"wrote {out / 'retrieval_benchmark.json'}")
    return report

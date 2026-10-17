"""Sample the room camera, rank frames, and score the three query families."""

from __future__ import annotations

import json
import time
from collections import defaultdict

import numpy as np

from fall_retrieve.index import clip_orders
from fall_retrieve.labels import (
    Frame,
    impact_at,
    kind_of,
    load_accel,
    load_features,
    passes_gate,
    relevant,
    time_of,
)
from fall_retrieve.media import DATA, ROOT, ensure_sequence, ensure_tables, extract_png, frame_number, png_names
from fall_retrieve.metrics import macro, mean_interval, precision_at, reciprocal_rank, ship
from fall_retrieve.taxonomy import FAMILIES, QUERIES, SEED, SEQUENCES, STRIDE, TOP_K

RESULTS = ROOT / "results" / "fall_benchmark.json"
RRF_K = 60


def build_frames() -> list[Frame]:
    falls_csv, adls_csv = ensure_tables()
    features = load_features(falls_csv)
    features.update(load_features(adls_csv))
    frames: list[Frame] = []
    for sequence in SEQUENCES:
        archive, accel_path = ensure_sequence(sequence)
        samples = load_accel(accel_path)
        kind = kind_of(sequence)
        for name in png_names(archive):
            number = frame_number(name)
            if (number - 1) % STRIDE:
                continue
            found = features.get((sequence, number))
            if found is None:
                continue
            label, height = found
            stamp = time_of(number)
            dest = DATA / "frames" / sequence / f"{number:03d}.png"
            extract_png(archive, name, dest)
            frames.append(
                Frame(
                    frame_id=f"{sequence}:{number:03d}",
                    sequence=sequence,
                    kind=kind,
                    frame_no=number,
                    time_s=stamp,
                    label=label,
                    height=height,
                    impact=impact_at(samples, stamp),
                    image=dest,
                )
            )
    frames.sort(key=lambda frame: frame.frame_id)
    return frames


def height_order(frames: list[Frame], family: str) -> list[str]:
    sign = -1.0 if family == "upright" else 1.0
    ranked = sorted(frames, key=lambda frame: (sign * frame.height, frame.frame_id))
    return [frame.frame_id for frame in ranked]


def random_order(frames: list[Frame], text: str) -> list[str]:
    rng = np.random.default_rng(SEED + (sum(text.encode()) % 997))
    order = [frame.frame_id for frame in frames]
    rng.shuffle(order)
    return order


def rrf(rankings: list[list[str]], k: int = RRF_K) -> list[str]:
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, frame_id in enumerate(ranking, start=1):
            scores[frame_id] += 1.0 / (k + rank)
    return sorted(scores, key=lambda frame_id: (-scores[frame_id], frame_id))


def gate_order(order: list[str], by_id: dict[str, Frame], expect_impact: bool) -> list[str]:
    return [frame_id for frame_id in order if passes_gate(by_id[frame_id], expect_impact)]


def _family_means(values: list[tuple[str, float]]) -> dict[str, float]:
    buckets: dict[str, list[float]] = {family: [] for family in FAMILIES}
    for family, value in values:
        buckets[family].append(value)
    return {
        family: mean_interval(bucket)["mean"] if bucket else 0.0
        for family, bucket in buckets.items()
    }


def run_benchmark() -> dict[str, object]:
    started = time.perf_counter()
    frames = build_frames()
    if not frames:
        raise RuntimeError("no frames sampled")
    by_id = {frame.frame_id: frame for frame in frames}
    texts = [text for _, text, _ in QUERIES]
    visual = clip_orders(frames, texts)

    systems = ("random", "clip", "clip_gate", "height", "rrf_clip_height")
    precision: dict[str, list[tuple[str, float]]] = {name: [] for name in systems}
    rr: dict[str, list[tuple[str, float]]] = {name: [] for name in systems}
    couch: dict[str, list[float]] = {name: [] for name in systems}
    examples = []

    for index, (family, text, expect_impact) in enumerate(QUERIES):
        positives = {frame.frame_id for frame in frames if relevant(frame, family)}
        orders = {
            "random": random_order(frames, text),
            "clip": visual[index],
            "clip_gate": gate_order(visual[index], by_id, expect_impact),
            "height": height_order(frames, family),
            "rrf_clip_height": rrf([visual[index], height_order(frames, family)]),
        }
        for name, order in orders.items():
            precision[name].append((family, precision_at(order, positives, TOP_K)))
            rr[name].append((family, reciprocal_rank(order, positives)))
            if family == "fall_floor":
                hits = 0
                for frame_id in order[:TOP_K]:
                    frame = by_id[frame_id]
                    if frame.kind == "adl" and frame.label == 1:
                        hits += 1
                couch[name].append(hits / TOP_K)
        top = visual[index][:3]
        examples.append(
            {
                "family": family,
                "text": text,
                "top": [
                    {
                        "frame_id": frame_id,
                        "kind": by_id[frame_id].kind,
                        "label": by_id[frame_id].label,
                        "time_s": round(by_id[frame_id].time_s, 2),
                        "impact": round(by_id[frame_id].impact, 3),
                    }
                    for frame_id in top
                    if frame_id in by_id
                ],
            }
        )

    base = {}
    for family in FAMILIES:
        positives = sum(1 for frame in frames if relevant(frame, family))
        base[family] = {"relevant": positives, "rate": positives / len(frames)}

    rows = []
    by_family = {}
    for name in systems:
        prec_means = _family_means(precision[name])
        rr_means = _family_means(rr[name])
        micro = [value for _, value in precision[name]]
        rows.append(
            {
                "name": name,
                "precision5": macro(prec_means),
                "mrr": macro(rr_means),
                "micro_precision5": mean_interval(micro)["mean"],
            }
        )
        by_family[name] = {
            family: {"precision5": prec_means[family], "mrr": rr_means[family]}
            for family in FAMILIES
        }
        if couch[name]:
            by_family[name]["fall_floor"]["adl_lying_share"] = mean_interval(couch[name])["mean"]

    labels = {label: sum(1 for frame in frames if frame.label == label) for label in (-1, 0, 1)}
    kinds = {kind: sum(1 for frame in frames if frame.kind == kind) for kind in ("fall", "adl")}
    payload = {
        "dataset": "UR Fall Detection cam0, sequences fall-01..10 and adl-01..10",
        "frames": len(frames),
        "queries": len(QUERIES),
        "labels": {str(key): value for key, value in labels.items()},
        "kinds": kinds,
        "base_rate": base,
        "systems": rows,
        "by_family": by_family,
        "shipped": ship(rows),
        "examples": examples,
        "seconds": time.perf_counter() - started,
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload

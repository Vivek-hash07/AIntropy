"""Chunk the Video-MME sample. The silver class is given. Routing is not re-scored."""

from __future__ import annotations

import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from aintropy_chunker.cut import chunk_signal, generic_chunks, max_events_for, reference_events, uniform_chunks
from aintropy_chunker.evaluate import band_rate, coverage, regret
from aintropy_chunker.scan import sample_video
from aintropy_chunker.taxonomy import POLICIES, resolve

DATASET = Path("data") / "video-mme-sample10"


def _records(root: Path) -> list[dict[str, str]]:
    from aintropy_classifier.data import load_records

    return [
        {
            "video_id": str(row["video_id"]),
            "label": str(row["label"]),
            "path": str(row["path"]),
            "duration_bucket": str(row["duration_bucket"]),
        }
        for row in load_records(root)
    ]


def _score_one(record: dict[str, str]) -> dict[str, object]:
    label = resolve(record["label"])
    policy = POLICIES[label]
    sample = sample_video(
        record["path"],
        fps=float(policy["sample_fps"]),
        need_audio=bool(policy["needs_audio"]),
    )
    duration = sample.duration_s
    chunks = chunk_signal(label, duration, sample.times, sample.gray, sample.rms)
    events = reference_events(label, sample.times, sample.gray, sample.rms)
    budget = max_events_for(label)
    generic = generic_chunks(duration, sample.times, sample.gray)
    uniform = uniform_chunks(duration, float(policy["max_s"]))
    return {
        "video_id": record["video_id"],
        "label": label,
        "duration_bucket": record["duration_bucket"],
        "duration_s": duration,
        "decode_s": sample.decode_s,
        "n_chunks": len(chunks),
        "n_events": len(events),
        "regret": regret(chunks, events, budget),
        "generic_regret": regret(generic, events, budget),
        "uniform_regret": regret(uniform, events, budget),
        "coverage": coverage(chunks, duration),
        "band_rate": band_rate(
            chunks,
            float(policy["min_s"]),
            float(policy["max_s"]),
            float(policy["overlap_s"]),
        ),
        "chunks": chunks,
    }


def _mean(rows: list[dict[str, object]], key: str) -> float | None:
    if not rows:
        return None
    return float(np.mean([float(row[key]) for row in rows]))


def _per_minute(rows: list[dict[str, object]]) -> float | None:
    duration = sum(float(row["duration_s"]) for row in rows)
    if duration <= 0:
        return None
    return sum(float(row["decode_s"]) for row in rows) / (duration / 60.0)


def run_benchmark(
    root: str | Path | None = None,
    out: str | Path | None = None,
    jobs: int = 4,
) -> dict[str, object]:
    base = Path(root) if root is not None else DATASET
    dest = Path(out) if out is not None else Path("results")
    records = _records(base)
    if jobs <= 1:
        rows = [_score_one(record) for record in records]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            rows = list(pool.map(_score_one, records))

    by_label: dict[str, list[dict[str, object]]] = defaultdict(list)
    by_bucket: dict[str, list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        by_label[str(row["label"])].append(row)
        by_bucket[str(row["duration_bucket"])].append(row)

    summary = {
        "videos": len(rows),
        "regret": _mean(rows, "regret"),
        "generic_regret": _mean(rows, "generic_regret"),
        "uniform_regret": _mean(rows, "uniform_regret"),
        "coverage": _mean(rows, "coverage"),
        "band_rate": _mean(rows, "band_rate"),
        "decode_s": sum(float(row["decode_s"]) for row in rows),
        "sec_per_minute": _per_minute(rows),
        "by_label": {
            label: {
                "videos": len(group),
                "regret": _mean(group, "regret"),
                "generic_regret": _mean(group, "generic_regret"),
                "uniform_regret": _mean(group, "uniform_regret"),
            }
            for label, group in sorted(by_label.items())
        },
        "by_bucket": {
            bucket: {
                "videos": len(group),
                "sec_per_minute": _per_minute(group),
                "hours": sum(float(row["duration_s"]) for row in group) / 3600.0,
            }
            for bucket, group in sorted(by_bucket.items())
        },
    }
    dest.mkdir(parents=True, exist_ok=True)
    public = [{key: value for key, value in row.items() if key != "chunks"} for row in rows]
    (dest / "chunk_benchmark.json").write_text(json.dumps({"summary": summary, "videos": public}, indent=2))
    with (dest / "chunks.jsonl").open("w") as handle:
        for row in rows:
            handle.write(
                json.dumps(
                    {
                        "video_id": row["video_id"],
                        "label": row["label"],
                        "chunks": row["chunks"],
                    }
                )
                + "\n"
            )
    print(
        f"videos {summary['videos']}  "
        f"regret {summary['regret']:.3f}  "
        f"generic {summary['generic_regret']:.3f}  "
        f"uniform {summary['uniform_regret']:.3f}  "
        f"sec_per_min {summary['sec_per_minute']:.3f}  "
        f"decode_min {summary['decode_s'] / 60:.2f}"
    )
    return summary

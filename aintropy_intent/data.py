"""Load questions from the Video-MME 10% sample and attach the scope label.

task_type, domain, and the answer are kept for the report. They are not
features. The feature function receives the question string alone, which is
what an open query looks like at serving time. Options are not read.
"""

from __future__ import annotations

import json
from pathlib import Path

from aintropy_classifier.data import DATASET_ID, dataset_dir
from aintropy_intent.taxonomy import SILVER_MAP

__all__ = ["DATASET_ID", "dataset_dir", "load_questions"]


def load_questions(root: str | Path | None = None) -> list[dict[str, object]]:
    base = dataset_dir(root)
    qa_path = base / "qa" / "test.jsonl"
    if not qa_path.exists():
        raise FileNotFoundError(
            f"missing {qa_path}. Run: python -m aintropy_intent download"
        )
    rows: list[dict[str, object]] = []
    with qa_path.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            task = row["task_type"]
            if task not in SILVER_MAP:
                raise KeyError(f"no retrieval crosswalk for Video-MME task_type {task!r}")
            rows.append(
                {
                    "question_id": row["question_id"],
                    "video_id": row["video_id"],
                    "question": row["question"],
                    "task_type": task,
                    "label": SILVER_MAP[task],
                    "duration_bucket": row["duration"],
                    "domain": row["domain"],
                }
            )
    rows.sort(key=lambda item: (str(item["video_id"]), str(item["question_id"])))
    return rows

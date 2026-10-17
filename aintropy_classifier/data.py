"""Load the Video-MME 10% sample and attach the chunking silver label."""

from __future__ import annotations

import json
from pathlib import Path

from aintropy_classifier.taxonomy import SILVER_MAP

DATASET_ID = "aintropy-ai/video-mme-sample10"


def dataset_dir(root: str | Path | None = None) -> Path:
    if root is not None:
        return Path(root)
    return Path("data") / "video-mme-sample10"


def load_records(root: str | Path | None = None) -> list[dict[str, object]]:
    base = dataset_dir(root)
    qa_path = base / "qa" / "test.jsonl"
    if not qa_path.exists():
        raise FileNotFoundError(
            f"missing {qa_path}. Run: python -m aintropy_classifier download"
        )
    by_video: dict[str, dict[str, object]] = {}
    with qa_path.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            video_id = row["video_id"]
            if video_id in by_video:
                continue
            sub = row["sub_category"]
            if sub not in SILVER_MAP:
                raise KeyError(f"no chunking crosswalk for Video-MME sub_category {sub!r}")
            by_video[video_id] = {
                "video_id": video_id,
                "sub_category": sub,
                "domain": row["domain"],
                "duration_bucket": row["duration"],
                "label": SILVER_MAP[sub],
                "path": str(base / "videos" / f"{video_id}.mp4"),
            }
    return [by_video[key] for key in sorted(by_video)]

"""Load questions and split them into the three duration corpora.

A directory is one corpus when it is passed as NAME=DIR. The Video-MME sample
is one directory, and the duration field is the corpus name.
"""

from __future__ import annotations

import json
from pathlib import Path

from aintropy_classifier.data import dataset_dir
from aintropy_intent.taxonomy import SILVER_MAP
from aintropy_retrieve.srt import Cue, parse_srt
from aintropy_retrieve.taxonomy import CORPORA
from aintropy_retrieve.text import split_option, tokenize


def _question(row: dict, corpus: str) -> dict[str, object]:
    task = row["task_type"]
    if task not in SILVER_MAP:
        raise KeyError(f"no retrieval scope for task_type {task!r}")
    options = []
    for raw in row["options"]:
        letter, body = split_option(str(raw))
        if letter is None:
            raise ValueError(f"option has no letter: {raw!r}")
        options.append({"letter": letter, "body": body, "tokens": tuple(tokenize(body))})
    letters = {item["letter"] for item in options}
    answer = str(row["answer"]).strip().upper()
    if answer not in letters:
        raise ValueError(f"answer {answer!r} is not among the options")
    return {
        "question_id": str(row["question_id"]),
        "video_id": str(row["video_id"]),
        "corpus": corpus,
        "scope": SILVER_MAP[task],
        "domain": str(row["domain"]),
        "sub_category": str(row["sub_category"]),
        "task_type": task,
        "question": str(row["question"]),
        "query_tokens": tuple(tokenize(str(row["question"]))),
        "answer": answer,
        "options": options,
    }


def _read_qa(path: Path, corpus_from_duration: bool, corpus_name: str | None) -> list[dict[str, object]]:
    if not path.exists():
        raise FileNotFoundError(f"missing {path}")
    rows: list[dict[str, object]] = []
    with path.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            if corpus_from_duration:
                corpus = str(raw["duration"])
            else:
                corpus = str(corpus_name)
            rows.append(_question(raw, corpus))
    return rows


def load_corpora(
    data: str | Path | None = None,
    corpus_args: list[str] | None = None,
) -> dict[str, list[dict[str, object]]]:
    """Return exactly three corpora keyed by name."""
    grouped: dict[str, list[dict[str, object]]] = {}
    if corpus_args:
        if len(corpus_args) != 3:
            raise ValueError("pass three --corpus NAME=DIR arguments")
        for item in corpus_args:
            if "=" not in item:
                raise ValueError(f"corpus must be NAME=DIR, got {item!r}")
            name, raw_path = item.split("=", 1)
            name = name.strip()
            if not name or name in grouped:
                raise ValueError(f"duplicate or empty corpus name in {item!r}")
            root = Path(raw_path)
            grouped[name] = _read_qa(root / "qa" / "test.jsonl", False, name)
    else:
        root = dataset_dir(data)
        for row in _read_qa(root / "qa" / "test.jsonl", True, None):
            grouped.setdefault(str(row["corpus"]), []).append(row)
        missing = [name for name in CORPORA if name not in grouped]
        if missing:
            raise ValueError(f"duration corpora missing from the sample: {missing}")
        grouped = {name: grouped[name] for name in CORPORA}
    if len(grouped) != 3:
        raise ValueError(f"expected 3 corpora, found {sorted(grouped)}")
    for rows in grouped.values():
        rows.sort(key=lambda item: (str(item["video_id"]), str(item["question_id"])))
    return grouped


def load_cues(root: Path, video_ids: set[str]) -> dict[str, list[Cue]]:
    subtitle_dir = root / "subtitles"
    cues: dict[str, list[Cue]] = {}
    if not subtitle_dir.exists():
        return cues
    for video_id in video_ids:
        path = subtitle_dir / f"{video_id}.srt"
        if not path.exists():
            continue
        parsed = parse_srt(path.read_text(encoding="utf-8", errors="replace"))
        if parsed:
            cues[video_id] = parsed
    return cues


def corpus_roots(data: str | Path | None, corpus_args: list[str] | None) -> dict[str, Path]:
    """Directory that holds subtitles for each corpus name."""
    if corpus_args:
        roots = {}
        for item in corpus_args:
            name, raw_path = item.split("=", 1)
            roots[name.strip()] = Path(raw_path)
        return roots
    root = dataset_dir(data)
    return {name: root for name in CORPORA}

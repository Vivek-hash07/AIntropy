"""NFCorpus, the BEIR packaging of the nutrition-facts retrieval set."""

from __future__ import annotations

import json
import urllib.request
import zipfile
from pathlib import Path

from blend_retrieve.taxonomy import ZIP_URL

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CORPUS_DIR = DATA / "nfcorpus"


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def ensure_corpus() -> Path:
    marker = CORPUS_DIR / "corpus.jsonl"
    if marker.exists():
        return CORPUS_DIR
    archive = DATA / "nfcorpus.zip"
    if not archive.exists():
        _download(ZIP_URL, archive)
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as handle:
        handle.extractall(DATA)
    if not marker.exists():
        raise FileNotFoundError(f"corpus.jsonl missing after extracting {archive}")
    return CORPUS_DIR


def load_corpus(path: Path | None = None) -> list[dict[str, str]]:
    folder = path or ensure_corpus()
    docs: list[dict[str, str]] = []
    with (folder / "corpus.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            docs.append(
                {
                    "id": str(row["_id"]),
                    "title": str(row.get("title") or ""),
                    "text": str(row.get("text") or ""),
                }
            )
    return docs


def load_test_queries(path: Path | None = None) -> list[dict[str, str]]:
    folder = path or ensure_corpus()
    qrels = _qrels(folder / "qrels" / "test.tsv")
    queries: list[dict[str, str]] = []
    with (folder / "queries.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            query_id = str(row["_id"])
            if query_id not in qrels:
                continue
            queries.append({"id": query_id, "text": str(row["text"])})
    queries.sort(key=lambda row: row["id"])
    return queries


def load_qrels(path: Path | None = None) -> dict[str, dict[str, int]]:
    folder = path or ensure_corpus()
    return _qrels(folder / "qrels" / "test.tsv")


def _qrels(path: Path) -> dict[str, dict[str, int]]:
    grades: dict[str, dict[str, int]] = {}
    with path.open(encoding="utf-8") as handle:
        header = handle.readline()
        if "query-id" not in header:
            raise ValueError(f"unexpected qrels header in {path}: {header!r}")
        for line in handle:
            query_id, doc_id, score = line.rstrip("\n").rstrip("\r").split("\t")
            grade = int(score)
            if grade <= 0:
                continue
            grades.setdefault(query_id, {})[doc_id] = grade
    return grades

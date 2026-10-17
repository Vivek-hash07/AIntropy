"""Dense kNN in Chroma, and a SPLADE inverted index beside it."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from blend_retrieve.load import DATA
from blend_retrieve.taxonomy import CHROMA_COLLECTION, DENSE_MODEL, SPARSE_MODEL, TOP_K

CACHE = DATA / "cache"
CHROMA_PATH = DATA / "chroma"


def _cache_env() -> None:
    os.environ.setdefault("FASTEMBED_CACHE_PATH", str(CACHE / "fastembed"))
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


class DenseIndex:
    """Chroma holds the passage vectors. Queries use fastembed's query encoder."""

    def __init__(self, ids: list[str], embeddings: np.ndarray) -> None:
        import chromadb

        CHROMA_PATH.mkdir(parents=True, exist_ok=True)
        self.ids = ids
        self.client = chromadb.PersistentClient(path=str(CHROMA_PATH))
        existing = {col.name for col in self.client.list_collections()}
        if CHROMA_COLLECTION in existing:
            self.client.delete_collection(CHROMA_COLLECTION)
        self.collection = self.client.create_collection(
            name=CHROMA_COLLECTION,
            metadata={"hnsw:space": "cosine", "hnsw:search_ef": 1000},
        )
        batch = 500
        matrix = np.asarray(embeddings, dtype=np.float32)
        for start in range(0, len(ids), batch):
            stop = start + batch
            self.collection.add(
                ids=ids[start:stop],
                embeddings=matrix[start:stop].tolist(),
            )

    def search(self, vector: np.ndarray, k: int = TOP_K) -> list[str]:
        result = self.collection.query(
            query_embeddings=[np.asarray(vector, dtype=np.float32).tolist()],
            n_results=min(k, len(self.ids)),
        )
        found = result.get("ids") or [[]]
        return list(found[0])


class DenseEncoder:
    def __init__(self) -> None:
        _cache_env()
        from fastembed import TextEmbedding

        self.model = TextEmbedding(DENSE_MODEL)

    def passages(self, texts: list[str]) -> np.ndarray:
        rows = list(self.model.passage_embed(texts, batch_size=64))
        return np.vstack(rows).astype(np.float32)

    def queries(self, texts: list[str]) -> np.ndarray:
        rows = list(self.model.query_embed(texts, batch_size=64))
        return np.vstack(rows).astype(np.float32)


class SparseIndex:
    def __init__(self, ids: list[str], embeddings: list[tuple[np.ndarray, np.ndarray]]) -> None:
        self.ids = ids
        inverted: dict[int, list[tuple[int, float]]] = {}
        for doc_index, (indices, values) in enumerate(embeddings):
            for term, value in zip(indices.tolist(), values.tolist(), strict=True):
                inverted.setdefault(int(term), []).append((doc_index, float(value)))
        self.inverted = inverted

    def search(self, indices: np.ndarray, values: np.ndarray, k: int = TOP_K) -> list[str]:
        scores: dict[int, float] = {}
        for term, value in zip(indices.tolist(), values.tolist(), strict=True):
            rows = self.inverted.get(int(term))
            if not rows or value == 0.0:
                continue
            for doc_index, weight in rows:
                scores[doc_index] = scores.get(doc_index, 0.0) + float(value) * weight
        if not scores:
            return []
        ranked = sorted(scores, key=lambda doc_index: (-scores[doc_index], self.ids[doc_index]))
        return [self.ids[doc_index] for doc_index in ranked[:k]]


class SparseEncoder:
    def __init__(self) -> None:
        _cache_env()
        from fastembed import SparseTextEmbedding

        self.model = SparseTextEmbedding(SPARSE_MODEL)

    def _pack(self, embeddings: object) -> list[tuple[np.ndarray, np.ndarray]]:
        rows = []
        for embedding in embeddings:
            rows.append(
                (
                    np.asarray(embedding.indices, dtype=np.int32),
                    np.asarray(embedding.values, dtype=np.float32),
                )
            )
        return rows

    def passages(self, texts: list[str]) -> list[tuple[np.ndarray, np.ndarray]]:
        return self._pack(self.model.passage_embed(texts, batch_size=16))

    def queries(self, texts: list[str]) -> list[tuple[np.ndarray, np.ndarray]]:
        return self._pack(self.model.query_embed(texts, batch_size=16))


def cache_dense(path: Path, ids: list[str], embeddings: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, ids=np.asarray(ids), embeddings=embeddings)


def load_dense(path: Path) -> tuple[list[str], np.ndarray] | None:
    if not path.exists():
        return None
    handle = np.load(path, allow_pickle=False)
    return [str(item) for item in handle["ids"].tolist()], handle["embeddings"]


def cache_sparse(path: Path, ids: list[str], rows: list[tuple[np.ndarray, np.ndarray]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    indptr = [0]
    indices: list[int] = []
    values: list[float] = []
    for term_ids, term_values in rows:
        indices.extend(int(term) for term in term_ids.tolist())
        values.extend(float(value) for value in term_values.tolist())
        indptr.append(len(indices))
    np.savez_compressed(
        path,
        ids=np.asarray(ids),
        indptr=np.asarray(indptr, dtype=np.int64),
        indices=np.asarray(indices, dtype=np.int32),
        values=np.asarray(values, dtype=np.float32),
    )


def load_sparse(path: Path) -> tuple[list[str], list[tuple[np.ndarray, np.ndarray]]] | None:
    if not path.exists():
        return None
    handle = np.load(path, allow_pickle=False)
    ids = [str(item) for item in handle["ids"].tolist()]
    indptr = handle["indptr"]
    indices = handle["indices"]
    values = handle["values"]
    rows = []
    for start, stop in zip(indptr[:-1].tolist(), indptr[1:].tolist(), strict=True):
        rows.append((indices[start:stop], values[start:stop]))
    return ids, rows

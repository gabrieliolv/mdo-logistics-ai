"""FAISS-backed vector index with chunk metadata."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Sequence

import faiss
import numpy as np

from app.services.document_processor import DocumentChunk


class VectorStoreError(RuntimeError):
    """Raised when the vector index cannot be built or queried."""


@dataclass(frozen=True)
class SearchResult:
    chunk: DocumentChunk
    score: float


class VectorStore:
    """Cosine-similarity search using normalized vectors and IndexFlatIP."""

    def __init__(self) -> None:
        self.index: faiss.Index | None = None
        self.chunks: list[DocumentChunk] = []
        self.dimension: int | None = None

    @staticmethod
    def _normalize(vectors: np.ndarray) -> np.ndarray:
        array = np.ascontiguousarray(vectors, dtype=np.float32)
        if array.ndim != 2:
            raise VectorStoreError("Embeddings devem ser uma matriz bidimensional.")
        if array.shape[0]:
            faiss.normalize_L2(array)
        return array

    def build(self, embeddings: np.ndarray, chunks: Sequence[DocumentChunk]) -> None:
        vectors = self._normalize(embeddings)
        if len(chunks) == 0:
            raise VectorStoreError("Não há chunks para indexar.")
        if vectors.shape[0] != len(chunks):
            raise VectorStoreError("A quantidade de embeddings não corresponde aos chunks.")
        if vectors.shape[1] == 0:
            raise VectorStoreError("Os embeddings não possuem dimensões.")

        self.dimension = int(vectors.shape[1])
        self.index = faiss.IndexFlatIP(self.dimension)
        self.index.add(vectors)
        self.chunks = list(chunks)

    def search(self, query_embedding: Sequence[float], top_k: int) -> list[SearchResult]:
        if self.index is None or not self.chunks:
            raise VectorStoreError("O índice vetorial ainda não foi construído.")
        if top_k <= 0:
            return []

        query = self._normalize(np.asarray([query_embedding], dtype=np.float32))
        if query.shape[1] != self.dimension:
            raise VectorStoreError("A dimensão da consulta difere da dimensão do índice.")

        limit = min(top_k, len(self.chunks))
        scores, indexes = self.index.search(query, limit)
        return [
            SearchResult(chunk=self.chunks[int(index)], score=float(score))
            for score, index in zip(scores[0], indexes[0])
            if index >= 0
        ]

    @staticmethod
    def _cache_paths(directory: Path) -> tuple[Path, Path, Path]:
        """Build cache paths without resolving a custom directory."""
        cache_dir = Path(directory).expanduser()
        return cache_dir, cache_dir / "index.faiss", cache_dir / "metadata.json"

    def save(self, directory: Path, fingerprint: str) -> None:
        if self.index is None:
            raise VectorStoreError("Não há índice para salvar.")
        cache_dir, index_path, metadata_path = self._cache_paths(directory)
        cache_dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(index_path))
        payload = {
            "fingerprint": fingerprint,
            "chunks": [chunk.to_dict() for chunk in self.chunks],
        }
        metadata_path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    @classmethod
    def load(cls, directory: Path, expected_fingerprint: str) -> "VectorStore" | None:
        _, index_path, metadata_path = cls._cache_paths(directory)
        if not index_path.exists() or not metadata_path.exists():
            return None
        try:
            payload = json.loads(metadata_path.read_text(encoding="utf-8"))
            if payload.get("fingerprint") != expected_fingerprint:
                return None
            store = cls()
            store.index = faiss.read_index(str(index_path))
            store.dimension = store.index.d
            store.chunks = [DocumentChunk.from_dict(item) for item in payload["chunks"]]
            if store.index.ntotal != len(store.chunks):
                return None
            return store
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            return None

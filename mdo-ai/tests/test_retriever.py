import os
from pathlib import Path
import shutil
from uuid import uuid4

import numpy as np

from app.services.document_processor import DocumentChunk
from app.services.embeddings import EmbeddingService
from app.services.retriever import Retriever
from app.services.vector_store import VectorStore
from app.utils.config import _safe_windows_cache_dir


class FakeEmbeddingService(EmbeddingService):
    @property
    def provider_name(self) -> str:
        return "fake"

    def embed_texts(self, texts, *, input_type: str) -> np.ndarray:
        del input_type
        vectors = []
        for text in texts:
            lowered = text.casefold()
            vectors.append(
                [
                    float("d+1" in lowered),
                    float("dilab" in lowered or "pronto" in lowered),
                    float("bloco" in lowered),
                ]
            )
        return np.asarray(vectors, dtype=np.float32)


def _retriever(top_k: int = 2) -> Retriever:
    chunks = [
        DocumentChunk("D+1 significa próximo dia útil.", "guia.pdf", 1, 0),
        DocumentChunk("Pedido pronto: consultar o DILAB.", "faq.pdf", 2, 1),
        DocumentChunk("Bloco sem estoque acrescenta 3 dias úteis.", "faq.pdf", 3, 2),
    ]
    embeddings = FakeEmbeddingService().embed_documents(chunks)
    store = VectorStore()
    store.build(embeddings, chunks)
    return Retriever(FakeEmbeddingService(), store, top_k=top_k)


def test_question_returns_chunks_with_origin() -> None:
    results = _retriever().retrieve("O que é D+1?")

    assert results
    assert results[0].chunk.source == "guia.pdf"
    assert results[0].chunk.page == 1


def test_results_are_limited_by_top_k() -> None:
    results = _retriever(top_k=1).retrieve("pedido pronto DILAB")

    assert len(results) == 1
    assert results[0].chunk.source == "faq.pdf"


def test_empty_question_returns_no_context() -> None:
    assert _retriever().retrieve("   ") == []


def test_save_creates_directory_and_loads_faiss_index(tmp_path: Path) -> None:
    store = VectorStore()
    chunks = [DocumentChunk("D+1 significa próximo dia útil.", "guia.pdf", 1, 0)]
    store.build(np.asarray([[1.0, 0.0]], dtype=np.float32), chunks)
    cache_root = tmp_path / "inexistente"
    if os.name == "nt":
        cache_root = _safe_windows_cache_dir().parent / f"pytest-{uuid4().hex}"
    cache_dir = cache_root / "vector_store"

    try:
        store.save(cache_dir, "fingerprint-de-teste")
        loaded = VectorStore.load(cache_dir, "fingerprint-de-teste")

        assert cache_dir.is_dir()
        assert (cache_dir / "index.faiss").is_file()
        assert (cache_dir / "metadata.json").is_file()
        assert loaded is not None
        assert loaded.chunks == chunks
        assert loaded.search([1.0, 0.0], top_k=1)[0].chunk == chunks[0]
    finally:
        if os.name == "nt":
            shutil.rmtree(cache_root, ignore_errors=True)

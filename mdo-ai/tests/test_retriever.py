import numpy as np

from app.services.document_processor import DocumentChunk
from app.services.embeddings import EmbeddingService
from app.services.retriever import Retriever
from app.services.vector_store import VectorStore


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

"""Question-to-context retrieval without answer generation."""

from __future__ import annotations

from typing import Sequence

from app.services.embeddings import EmbeddingService
from app.services.vector_store import SearchResult, VectorStore


class Retriever:
    """Embed a query and return only relevant source chunks."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
        top_k: int = 4,
        minimum_relevance: float = 0.0,
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self.top_k = top_k
        self.minimum_relevance = minimum_relevance

    def retrieve(self, question: str) -> list[SearchResult]:
        normalized_question = question.strip()
        if not normalized_question:
            return []
        query_embedding = self.embedding_service.embed_text(normalized_question)
        results = self.vector_store.search(query_embedding, self.top_k)
        return [result for result in results if result.score >= self.minimum_relevance]

    @staticmethod
    def format_context(results: Sequence[SearchResult]) -> str:
        sections = []
        for result in results:
            chunk = result.chunk
            sections.append(
                f"[Fonte: {chunk.source}, página {chunk.page}]\n{chunk.content}"
            )
        return "\n\n---\n\n".join(sections)

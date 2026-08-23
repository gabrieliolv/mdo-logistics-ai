"""Build the cached, provider-agnostic RAG runtime shared by UI and CLI."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from pathlib import Path

from app.services.agent import LogisticsAgent, create_generation_service
from app.services.document_processor import DocumentProcessingError, DocumentProcessor
from app.services.embeddings import EmbeddingService, create_embedding_service
from app.services.retriever import Retriever
from app.services.vector_store import VectorStore
from app.utils.config import Settings


LOGGER = logging.getLogger(__name__)


@dataclass
class Runtime:
    """The services and knowledge-base details needed for one RAG session."""

    retriever: Retriever
    agent: LogisticsAgent
    embedding_provider: str
    generation_provider: str
    document_count: int
    chunk_count: int


def knowledge_fingerprint(
    pdfs: list[Path], settings: Settings, embedding_service: EmbeddingService
) -> str:
    """Identify the inputs that make a persisted vector index valid."""
    digest = hashlib.sha256()
    digest.update(embedding_service.provider_name.encode("utf-8"))
    digest.update(f"{settings.chunk_size}:{settings.chunk_overlap}".encode("utf-8"))
    for path in pdfs:
        digest.update(path.name.encode("utf-8"))
        with path.open("rb") as document:
            for block in iter(lambda: document.read(64 * 1024), b""):
                digest.update(block)
    return digest.hexdigest()


def create_runtime(settings: Settings) -> Runtime:
    """Load a valid FAISS cache or build it once from the configured PDFs."""
    processor = DocumentProcessor(
        data_dir=settings.data_dir,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    pdfs = processor.find_pdfs()
    if not pdfs:
        raise DocumentProcessingError(
            f"Nenhum documento PDF foi encontrado em {settings.data_dir}."
        )

    embedding_service = create_embedding_service(settings)
    fingerprint = knowledge_fingerprint(pdfs, settings, embedding_service)
    vector_store = VectorStore.load(settings.cache_dir, fingerprint)
    if vector_store is None:
        chunks = processor.process_documents(pdfs)
        embeddings = embedding_service.embed_documents(chunks)
        vector_store = VectorStore()
        vector_store.build(embeddings, chunks)
        try:
            vector_store.save(settings.cache_dir, fingerprint)
        except OSError:
            LOGGER.warning(
                "Não foi possível persistir o índice local; seguindo em memória."
            )

    generation_service = create_generation_service(settings)
    retriever = Retriever(
        embedding_service=embedding_service,
        vector_store=vector_store,
        top_k=settings.top_k,
        minimum_relevance=settings.minimum_relevance,
    )
    return Runtime(
        retriever=retriever,
        agent=LogisticsAgent(generation_service),
        embedding_provider=embedding_service.provider_name,
        generation_provider=generation_service.provider_name,
        document_count=len(pdfs),
        chunk_count=len(vector_store.chunks),
    )

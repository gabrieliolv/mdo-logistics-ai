from pathlib import Path

import pytest

from app.services.agent import (
    GenerationService,
    LocalGroundedGenerationService,
    LogisticsAgent,
    NOT_FOUND_ANSWER,
)
from app.services.document_processor import DocumentChunk, DocumentProcessor
from app.services.embeddings import LocalHashEmbeddingService
from app.services.retriever import Retriever
from app.services.vector_store import SearchResult, VectorStore


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class MockGenerationService(GenerationService):
    def __init__(self, answer: str) -> None:
        self.generated_answer = answer
        self.calls: list[tuple[str, str]] = []

    @property
    def provider_name(self) -> str:
        return "mock"

    def generate(self, question: str, context: str) -> str:
        self.calls.append((question, context))
        return self.generated_answer


def test_agent_sends_only_retrieved_context_to_generator() -> None:
    generator = MockGenerationService("Próximo dia útil.")
    agent = LogisticsAgent(generator)
    result = SearchResult(
        DocumentChunk("D+1 significa próximo dia útil.", "guia.pdf", 4, 0), 0.9
    )

    response = agent.answer("O que significa D+1?", [result])

    assert response.answer == "Próximo dia útil."
    assert len(generator.calls) == 1
    assert "D+1 significa próximo dia útil" in generator.calls[0][1]
    assert response.sources[0].document == "guia.pdf"
    assert response.sources[0].page == 4


def test_agent_does_not_call_generator_without_context() -> None:
    generator = MockGenerationService("resposta inventada")

    response = LogisticsAgent(generator).answer("Pergunta sem fonte", [])

    assert response.answer == NOT_FOUND_ANSWER
    assert not generator.calls
    assert response.sources == ()


@pytest.fixture(scope="module")
def local_rag() -> tuple[Retriever, LogisticsAgent]:
    processor = DocumentProcessor(PROJECT_ROOT / "data", 1000, 150)
    chunks = processor.process_documents()
    embeddings = LocalHashEmbeddingService(512)
    store = VectorStore()
    store.build(embeddings.embed_documents(chunks), chunks)
    retriever = Retriever(embeddings, store, top_k=4, minimum_relevance=0.12)
    return retriever, LogisticsAgent(LocalGroundedGenerationService())


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("O que significa D+1?", "Próximo dia útil"),
        ("Onde consulto se o pedido está pronto?", "DILAB"),
        ("O que acontece se não houver bloco em estoque?", "3 dias úteis"),
    ],
)
def test_reference_scenarios(local_rag, question: str, expected: str) -> None:
    retriever, agent = local_rag

    response = agent.answer(question, retriever.retrieve(question))

    assert expected.casefold() in response.answer.casefold()
    assert response.sources


def test_out_of_documentation_question_is_refused(local_rag) -> None:
    retriever, agent = local_rag
    question = "Qual é o valor do frete para Uberaba?"

    response = agent.answer(question, retriever.retrieve(question))

    assert response.answer == NOT_FOUND_ANSWER
    assert response.sources == ()

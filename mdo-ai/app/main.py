"""Streamlit interface for MDO Logistics AI."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from pathlib import Path

import streamlit as st

from app.services.agent import AgentError, LogisticsAgent, create_generation_service
from app.services.document_processor import DocumentProcessingError, DocumentProcessor
from app.services.embeddings import EmbeddingError, EmbeddingService, create_embedding_service
from app.services.retriever import Retriever
from app.services.vector_store import VectorStore, VectorStoreError
from app.utils.config import ConfigurationError, Settings


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
LOGGER = logging.getLogger(__name__)

SUGGESTED_QUESTIONS = (
    "Qual o prazo para AR externo?",
    "O que significa D+1?",
    "O que acontece se não houver bloco em estoque?",
    "Onde consulto se o pedido está pronto?",
    "Como funciona o envio de Ituiutaba?",
    "O que acontece quando um pedido perde uma rota?",
)


@dataclass
class Runtime:
    retriever: Retriever
    agent: LogisticsAgent
    embedding_provider: str
    generation_provider: str
    document_count: int
    chunk_count: int


def _knowledge_fingerprint(
    pdfs: list[Path], settings: Settings, embedding_service: EmbeddingService
) -> str:
    digest = hashlib.sha256()
    digest.update(embedding_service.provider_name.encode("utf-8"))
    digest.update(f"{settings.chunk_size}:{settings.chunk_overlap}".encode("utf-8"))
    for path in pdfs:
        digest.update(path.name.encode("utf-8"))
        with path.open("rb") as document:
            for block in iter(lambda: document.read(64 * 1024), b""):
                digest.update(block)
    return digest.hexdigest()


@st.cache_resource(show_spinner="Preparando a base de conhecimento...")
def build_runtime(settings: Settings) -> Runtime:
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
    fingerprint = _knowledge_fingerprint(pdfs, settings, embedding_service)
    vector_store = VectorStore.load(settings.cache_dir, fingerprint)
    if vector_store is None:
        chunks = processor.process_documents(pdfs)
        embeddings = embedding_service.embed_documents(chunks)
        vector_store = VectorStore()
        vector_store.build(embeddings, chunks)
        try:
            vector_store.save(settings.cache_dir, fingerprint)
        except OSError:
            LOGGER.warning("Não foi possível persistir o índice local; seguindo em memória.")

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


def _display_name(filename: str) -> str:
    return Path(filename).stem.replace("_", " ").title()


def main() -> None:
    st.set_page_config(
        page_title="MDO Logistics AI",
        page_icon="🚚",
        layout="centered",
    )
    st.title("MDO Logistics AI")
    st.caption(
        "Agente inteligente para consulta de logística, prazos e rastreamento de pedidos."
    )

    try:
        settings = Settings.from_env()
        runtime = build_runtime(settings)
    except (ConfigurationError, DocumentProcessingError, EmbeddingError, VectorStoreError) as exc:
        LOGGER.exception("Falha ao inicializar a aplicação")
        st.error(str(exc))
        st.info("Revise os documentos da pasta data e as variáveis do arquivo .env.")
        return
    except Exception:
        LOGGER.exception("Falha inesperada ao inicializar a aplicação")
        st.error("Não foi possível preparar a base de conhecimento.")
        st.info("Consulte os logs da aplicação para obter os detalhes técnicos.")
        return

    with st.sidebar:
        st.subheader("Base de conhecimento")
        st.write(f"{runtime.document_count} documentos · {runtime.chunk_count} trechos")
        st.caption(f"Embeddings: {runtime.embedding_provider}")
        st.caption(f"Resposta: {runtime.generation_provider}")
        st.divider()
        st.caption(
            "As respostas são limitadas aos documentos disponíveis. "
            "O agente não consulta o status atual dos pedidos."
        )

    st.subheader("Sugestões de perguntas")
    suggestion_columns = st.columns(2)
    for index, suggestion in enumerate(SUGGESTED_QUESTIONS):
        suggestion_columns[index % 2].button(
            suggestion,
            key=f"suggestion_{index}",
            use_container_width=True,
            on_click=lambda value=suggestion: st.session_state.update(user_question=value),
        )

    with st.form("question_form"):
        question = st.text_input(
            "Faça uma pergunta sobre logística",
            key="user_question",
            placeholder="Ex.: O que significa D+1?",
        )
        submitted = st.form_submit_button("Consultar", type="primary")

    if not submitted:
        return
    if not question.strip():
        st.warning("Digite uma pergunta antes de consultar.")
        return

    st.markdown("#### Pergunta")
    st.write(question.strip())
    try:
        with st.spinner("Consultando a documentação..."):
            results = runtime.retriever.retrieve(question)
            response = runtime.agent.answer(question, results)
    except (EmbeddingError, VectorStoreError, AgentError) as exc:
        LOGGER.exception("Falha ao responder à pergunta")
        st.error(str(exc))
        return
    except Exception:
        LOGGER.exception("Falha inesperada ao responder à pergunta")
        st.error("Não foi possível concluir a consulta. Tente novamente.")
        return

    st.markdown("#### Resposta")
    st.write(response.answer)
    if response.sources:
        with st.expander("Fontes utilizadas", expanded=True):
            for source in response.sources:
                st.markdown(
                    f"- **{_display_name(source.document)}** — página {source.page}"
                )
    else:
        st.caption("Nenhuma fonte relevante foi localizada para esta pergunta.")


if __name__ == "__main__":
    main()

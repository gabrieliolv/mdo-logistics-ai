"""Streamlit interface for MDO Logistics AI."""

from __future__ import annotations

import logging
from pathlib import Path

import streamlit as st

from app.services.agent import AgentError
from app.services.document_processor import DocumentProcessingError
from app.services.embeddings import EmbeddingError
from app.services.runtime import Runtime, create_runtime
from app.services.vector_store import VectorStoreError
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


@st.cache_resource(show_spinner="Preparando a base de conhecimento...")
def build_runtime(settings: Settings) -> Runtime:
    return create_runtime(settings)


def _display_name(filename: str) -> str:
    return Path(filename).stem.replace("_", " ").title()


def _show_retrieved_context(results, *, show_debug: bool) -> None:
    """Render the evidence that was supplied to the grounded generator."""
    if not results:
        return
    with st.expander("Ver contexto recuperado"):
        for index, result in enumerate(results):
            chunk = result.chunk
            st.markdown(f"**Fonte:** {_display_name(chunk.source)}")
            st.markdown(f"**Página:** {chunk.page}")
            if show_debug:
                st.caption(
                    f"Debug RAG · chunk {chunk.chunk_index} · "
                    f"score de similaridade: {result.score:.3f}"
                )
            st.markdown("**Trecho:**")
            st.write(chunk.content)
            if index < len(results) - 1:
                st.divider()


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
                relevance = (
                    f" · relevância {source.score:.3f}"
                    if settings.show_rag_debug
                    else ""
                )
                st.markdown(
                    f"- **{_display_name(source.document)}** — página {source.page}{relevance}"
                )
    else:
        st.caption("Nenhuma fonte relevante foi localizada para esta pergunta.")

    _show_retrieved_context(results, show_debug=settings.show_rag_debug)


if __name__ == "__main__":
    main()

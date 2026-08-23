"""Query the local MDO Logistics RAG without starting Streamlit."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.agent import AgentError
from app.services.document_processor import DocumentProcessingError
from app.services.embeddings import EmbeddingError
from app.services.runtime import create_runtime
from app.services.vector_store import VectorStoreError
from app.utils.config import ConfigurationError, Settings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Consulta os PDFs locais usando o pipeline RAG do projeto."
    )
    parser.add_argument("question", help="Pergunta a ser respondida pelos PDFs locais.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Exibe os chunks recuperados e seus scores de similaridade.",
    )
    args = parser.parse_args()

    try:
        settings = Settings.from_env()
        runtime = create_runtime(settings)
        results = runtime.retriever.retrieve(args.question)
        response = runtime.agent.answer(args.question, results)
    except (
        AgentError,
        ConfigurationError,
        DocumentProcessingError,
        EmbeddingError,
        VectorStoreError,
    ) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print(f"Pergunta:\n{args.question.strip()}\n")
    print(f"Resposta:\n{response.answer}\n")
    print("Fontes:")
    if response.sources:
        for source in response.sources:
            print(f"- {source.document} — página {source.page}")
    else:
        print("- Nenhuma fonte relevante.")

    if args.debug or settings.show_rag_debug:
        print("\nContexto recuperado:")
        if not results:
            print("- Nenhum chunk recuperado.")
        for result in results:
            chunk = result.chunk
            print(
                f"- {chunk.source} — página {chunk.page} — "
                f"chunk {chunk.chunk_index} — score {result.score:.3f}"
            )
            print(f"  {chunk.content}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

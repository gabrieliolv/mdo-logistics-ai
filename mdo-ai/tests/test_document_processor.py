from pathlib import Path

import pytest

from app.services.document_processor import DocumentProcessingError, DocumentProcessor


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_finds_expected_pdfs() -> None:
    processor = DocumentProcessor(PROJECT_ROOT / "data", 1000, 150)

    assert [path.name for path in processor.find_pdfs()] == [
        "faq_cenarios.pdf",
        "guia_logistica.pdf",
    ]


def test_extracts_text_chunks_and_preserves_metadata() -> None:
    processor = DocumentProcessor(PROJECT_ROOT / "data", 1000, 150)

    chunks = processor.process_documents()

    assert chunks
    assert all(chunk.content for chunk in chunks)
    assert all(chunk.source.endswith(".pdf") for chunk in chunks)
    assert all(chunk.page >= 1 for chunk in chunks)
    assert any("D+1" in chunk.content for chunk in chunks)
    assert {chunk.source for chunk in chunks} == {
        "faq_cenarios.pdf",
        "guia_logistica.pdf",
    }


def test_chunking_uses_overlap() -> None:
    processor = DocumentProcessor(PROJECT_ROOT / "data", 80, 15)
    chunks = processor.split_text(" ".join(f"palavra{i}" for i in range(50)))

    assert len(chunks) > 1
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert set(chunks[0].split()[-1:]) & set(chunks[1].split()[:3])


def test_missing_documents_has_clear_error(tmp_path: Path) -> None:
    processor = DocumentProcessor(tmp_path, 1000, 150)

    with pytest.raises(DocumentProcessingError, match="Nenhum documento PDF"):
        processor.process_documents()

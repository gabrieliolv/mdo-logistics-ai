"""PDF discovery, extraction, normalization, and chunking."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Iterable

from pypdf import PdfReader


class DocumentProcessingError(RuntimeError):
    """Raised when the knowledge-base documents cannot be processed."""


@dataclass(frozen=True)
class DocumentChunk:
    """A searchable fragment and the source metadata needed for citations."""

    content: str
    source: str
    page: int
    chunk_index: int

    def to_dict(self) -> dict[str, str | int]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, str | int]) -> "DocumentChunk":
        return cls(
            content=str(value["content"]),
            source=str(value["source"]),
            page=int(value["page"]),
            chunk_index=int(value["chunk_index"]),
        )


class DocumentProcessor:
    """Turns PDF pages into overlapping chunks while preserving their origin."""

    def __init__(self, data_dir: Path, chunk_size: int, chunk_overlap: int) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size deve ser maior que zero.")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap deve estar entre zero e chunk_size.")
        self.data_dir = Path(data_dir)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def find_pdfs(self) -> list[Path]:
        """Return all PDF files in stable filename order."""
        if not self.data_dir.exists():
            return []
        return sorted(
            (path for path in self.data_dir.glob("*.pdf") if path.is_file()),
            key=lambda path: path.name.casefold(),
        )

    @staticmethod
    def normalize_text(text: str) -> str:
        """Remove extraction noise without joining unrelated paragraphs."""
        text = text.replace("\u00ad", "").replace("\xa0", " ")
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
        text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]

        paragraphs: list[str] = []
        current: list[str] = []
        for line in lines:
            if line:
                current.append(line)
            elif current:
                paragraphs.append(" ".join(current))
                current = []
        if current:
            paragraphs.append(" ".join(current))
        return "\n\n".join(paragraphs).strip()

    def split_text(self, text: str) -> list[str]:
        """Split text on nearby whitespace and keep a character overlap."""
        normalized = self.normalize_text(text)
        if not normalized:
            return []
        if len(normalized) <= self.chunk_size:
            return [normalized]

        chunks: list[str] = []
        start = 0
        text_length = len(normalized)
        while start < text_length:
            proposed_end = min(start + self.chunk_size, text_length)
            end = proposed_end
            if proposed_end < text_length:
                minimum_break = start + int(self.chunk_size * 0.6)
                candidates = [
                    normalized.rfind("\n\n", minimum_break, proposed_end),
                    normalized.rfind(". ", minimum_break, proposed_end),
                    normalized.rfind(" ", minimum_break, proposed_end),
                ]
                best_break = max(candidates)
                if best_break > start:
                    end = best_break + (1 if normalized[best_break] == " " else 2)

            chunk = normalized[start:end].strip()
            if chunk:
                chunks.append(chunk)
            if end >= text_length:
                break

            next_start = max(0, end - self.chunk_overlap)
            while next_start < end and normalized[next_start].isspace():
                next_start += 1
            if next_start <= start:
                next_start = end
            start = next_start
        return chunks

    def process_pdf(self, path: Path) -> list[DocumentChunk]:
        """Extract all text-bearing pages from one PDF."""
        try:
            reader = PdfReader(path)
        except Exception as exc:
            raise DocumentProcessingError(f"Não foi possível abrir o PDF {path.name}.") from exc

        chunks: list[DocumentChunk] = []
        chunk_index = 0
        for page_number, page in enumerate(reader.pages, start=1):
            try:
                page_text = page.extract_text() or ""
            except Exception as exc:
                raise DocumentProcessingError(
                    f"Não foi possível extrair a página {page_number} de {path.name}."
                ) from exc
            for content in self.split_text(page_text):
                chunks.append(
                    DocumentChunk(
                        content=content,
                        source=path.name,
                        page=page_number,
                        chunk_index=chunk_index,
                    )
                )
                chunk_index += 1
        return chunks

    def process_documents(self, paths: Iterable[Path] | None = None) -> list[DocumentChunk]:
        """Build chunks for the full knowledge base."""
        pdfs = list(paths) if paths is not None else self.find_pdfs()
        if not pdfs:
            raise DocumentProcessingError(
                f"Nenhum documento PDF foi encontrado em {self.data_dir}."
            )

        chunks: list[DocumentChunk] = []
        for path in pdfs:
            chunks.extend(self.process_pdf(path))
        if not chunks:
            raise DocumentProcessingError(
                "Os PDFs encontrados não contêm texto pesquisável. "
                "Use documentos com camada de texto ou aplique OCR."
            )
        return chunks

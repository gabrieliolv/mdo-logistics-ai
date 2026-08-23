"""Embedding providers isolated behind a small application interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
import hashlib
import logging
from pathlib import Path
import re
import unicodedata
from typing import Sequence

import numpy as np

from app.services.document_processor import DocumentChunk
from app.utils.config import ConfigurationError, Settings


LOGGER = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    """Raised when vector generation fails."""


class EmbeddingService(ABC):
    """Provider-independent interface for document and query vectors."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Stable provider identifier used by logs and caches."""

    @abstractmethod
    def embed_texts(self, texts: Sequence[str], *, input_type: str) -> np.ndarray:
        """Embed multiple texts as a float32 matrix."""

    def embed_text(self, text: str) -> list[float]:
        vectors = self.embed_texts([text], input_type="SEARCH_QUERY")
        return vectors[0].tolist()

    def embed_documents(self, chunks: Sequence[DocumentChunk]) -> np.ndarray:
        return self.embed_texts(
            [chunk.content for chunk in chunks], input_type="SEARCH_DOCUMENT"
        )


def _normalize_rows(vectors: np.ndarray) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.ndim != 2:
        raise EmbeddingError("O provider retornou embeddings em formato inválido.")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return np.ascontiguousarray(vectors / norms, dtype=np.float32)


class LocalHashEmbeddingService(EmbeddingService):
    """Deterministic lexical embeddings for local use without external models."""

    TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:\+[0-9]+)?", re.IGNORECASE)
    STOPWORDS = {
        "a", "as", "ao", "aos", "com", "como", "da", "das", "de", "do", "dos",
        "e", "ela", "ele", "em", "entre", "essa", "esse", "esta", "este", "foi",
        "ha", "isso", "na", "nas", "no", "nos", "o", "os", "ou", "para", "pela",
        "pelo", "por", "qual", "quando", "que", "se", "sem", "ser", "sera", "um",
        "uma",
    }

    def __init__(self, dimension: int = 512) -> None:
        if dimension <= 0:
            raise ValueError("dimension deve ser maior que zero.")
        self.dimension = dimension

    @property
    def provider_name(self) -> str:
        return f"local-hash-{self.dimension}"

    @staticmethod
    def _plain_text(text: str) -> str:
        normalized = unicodedata.normalize("NFKD", text.casefold())
        return "".join(char for char in normalized if not unicodedata.combining(char))

    @staticmethod
    def _feature_hash(feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        number = int.from_bytes(digest, "little")
        sign = 1.0 if number & 1 else -1.0
        return number, sign

    def _embed(self, text: str) -> np.ndarray:
        tokens = [
            token
            for token in self.TOKEN_PATTERN.findall(self._plain_text(text))
            if token not in self.STOPWORDS
        ]
        vector = np.zeros(self.dimension, dtype=np.float32)
        features = list(tokens)
        features.extend(f"{left}_{right}" for left, right in zip(tokens, tokens[1:]))
        for token in tokens:
            if len(token) >= 4:
                features.extend(f"#{token[index:index + 3]}" for index in range(len(token) - 2))

        for feature in features:
            number, sign = self._feature_hash(feature)
            weight = 1.4 if "_" in feature else (0.35 if feature.startswith("#") else 1.0)
            vector[number % self.dimension] += sign * weight
        return vector

    def embed_texts(self, texts: Sequence[str], *, input_type: str) -> np.ndarray:
        del input_type
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        return _normalize_rows(np.vstack([self._embed(text) for text in texts]))


class OCIEmbeddingService(EmbeddingService):
    """OCI Generative AI embedding adapter."""

    MAX_BATCH_SIZE = 96

    def __init__(self, settings: Settings) -> None:
        if not settings.has_oci_embedding_config():
            raise ConfigurationError("A configuração de embeddings OCI está incompleta.")
        self.settings = settings
        self._oci, self._client = self._build_client(settings)

    @property
    def provider_name(self) -> str:
        return f"oci-{self.settings.oci_embedding_model_id}"

    @staticmethod
    def _build_client(settings: Settings):
        try:
            import oci
        except ImportError as exc:
            raise ConfigurationError("Instale o pacote 'oci' para usar o provider OCI.") from exc

        endpoint = (
            f"https://inference.generativeai.{settings.oci_region}.oci.oraclecloud.com"
        )
        try:
            if settings.oci_auth_type == "resource_principal":
                signer = oci.auth.signers.get_resource_principals_signer()
                client = oci.generative_ai_inference.GenerativeAiInferenceClient(
                    config={"region": settings.oci_region},
                    signer=signer,
                    service_endpoint=endpoint,
                )
            elif settings.oci_auth_type == "instance_principal":
                signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
                client = oci.generative_ai_inference.GenerativeAiInferenceClient(
                    config={"region": settings.oci_region},
                    signer=signer,
                    service_endpoint=endpoint,
                )
            elif settings.oci_auth_type == "config_file":
                config = oci.config.from_file(
                    str(Path(settings.oci_config_file).expanduser()),
                    settings.oci_config_profile,
                )
                config["region"] = settings.oci_region
                client = oci.generative_ai_inference.GenerativeAiInferenceClient(
                    config=config, service_endpoint=endpoint
                )
            else:
                raise ConfigurationError(
                    "OCI_AUTH_TYPE deve ser config_file, resource_principal "
                    "ou instance_principal."
                )
        except ConfigurationError:
            raise
        except Exception as exc:
            raise ConfigurationError(
                "Não foi possível configurar a autenticação OCI. Verifique o arquivo, "
                "perfil e região."
            ) from exc
        return oci, client

    def embed_texts(self, texts: Sequence[str], *, input_type: str) -> np.ndarray:
        if not texts:
            return np.empty((0, 0), dtype=np.float32)
        all_vectors: list[list[float]] = []
        models = self._oci.generative_ai_inference.models
        try:
            for start in range(0, len(texts), self.MAX_BATCH_SIZE):
                batch = list(texts[start : start + self.MAX_BATCH_SIZE])
                details = models.EmbedTextDetails(
                    compartment_id=self.settings.oci_compartment_id,
                    serving_mode=models.OnDemandServingMode(
                        serving_type="ON_DEMAND",
                        model_id=self.settings.oci_embedding_model_id,
                    ),
                    inputs=batch,
                    input_type=input_type,
                    truncate="END",
                )
                response = self._client.embed_text(embed_text_details=details)
                all_vectors.extend(response.data.embeddings)
        except Exception as exc:
            LOGGER.exception("Falha ao gerar embeddings com OCI Generative AI")
            raise EmbeddingError(
                "Não foi possível gerar embeddings com o OCI Generative AI."
            ) from exc
        return _normalize_rows(np.asarray(all_vectors, dtype=np.float32))


def create_embedding_service(settings: Settings) -> EmbeddingService:
    """Build the configured provider without leaking OCI details to callers."""
    provider = settings.resolved_embedding_provider()
    if provider == "oci":
        return OCIEmbeddingService(settings)
    return LocalHashEmbeddingService(settings.local_embedding_dimension)

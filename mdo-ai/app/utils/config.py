"""Centralized, environment-driven application configuration."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class ConfigurationError(ValueError):
    """Raised when a requested provider is missing required configuration."""


def _positive_int(name: str, default: int) -> int:
    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} deve ser um número inteiro.") from exc
    if value <= 0:
        raise ConfigurationError(f"{name} deve ser maior que zero.")
    return value


def _float_between_zero_and_one(name: str, default: float) -> float:
    raw_value = os.getenv(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} deve ser um número decimal.") from exc
    if not 0 <= value <= 1:
        raise ConfigurationError(f"{name} deve estar entre 0 e 1.")
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable settings shared across the application."""

    data_dir: Path
    cache_dir: Path
    chunk_size: int
    chunk_overlap: int
    top_k: int
    minimum_relevance: float
    embedding_provider: str
    generation_provider: str
    local_embedding_dimension: int
    oci_region: str
    oci_compartment_id: str
    oci_generation_model_id: str
    oci_embedding_model_id: str
    oci_config_file: str
    oci_config_profile: str
    oci_auth_type: str

    @classmethod
    def from_env(cls) -> "Settings":
        chunk_size = _positive_int("CHUNK_SIZE", 1000)
        chunk_overlap = _positive_int("CHUNK_OVERLAP", 150)
        if chunk_overlap >= chunk_size:
            raise ConfigurationError("CHUNK_OVERLAP deve ser menor que CHUNK_SIZE.")

        data_dir = Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()
        cache_dir = Path(
            os.getenv("CACHE_DIR", str(PROJECT_ROOT / ".cache" / "vector_store"))
        ).expanduser()

        return cls(
            data_dir=data_dir,
            cache_dir=cache_dir,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            top_k=_positive_int("TOP_K", 4),
            minimum_relevance=_float_between_zero_and_one("MINIMUM_RELEVANCE", 0.12),
            embedding_provider=os.getenv("EMBEDDING_PROVIDER", "auto").lower(),
            generation_provider=os.getenv("GENERATION_PROVIDER", "auto").lower(),
            local_embedding_dimension=_positive_int("LOCAL_EMBEDDING_DIMENSION", 512),
            oci_region=os.getenv("OCI_REGION", ""),
            oci_compartment_id=os.getenv("OCI_COMPARTMENT_ID", ""),
            oci_generation_model_id=os.getenv("OCI_GENERATION_MODEL_ID", ""),
            oci_embedding_model_id=os.getenv("OCI_EMBEDDING_MODEL_ID", ""),
            oci_config_file=os.getenv("OCI_CONFIG_FILE", "~/.oci/config"),
            oci_config_profile=os.getenv("OCI_CONFIG_PROFILE", "DEFAULT"),
            oci_auth_type=os.getenv("OCI_AUTH_TYPE", "config_file").lower(),
        )

    def has_oci_embedding_config(self) -> bool:
        return bool(self.oci_region and self.oci_compartment_id and self.oci_embedding_model_id)

    def has_oci_generation_config(self) -> bool:
        return bool(self.oci_region and self.oci_compartment_id and self.oci_generation_model_id)

    def resolved_embedding_provider(self) -> str:
        if self.embedding_provider == "auto":
            return "oci" if self.has_oci_embedding_config() else "local"
        if self.embedding_provider not in {"oci", "local"}:
            raise ConfigurationError("EMBEDDING_PROVIDER deve ser auto, oci ou local.")
        if self.embedding_provider == "oci" and not self.has_oci_embedding_config():
            raise ConfigurationError(
                "Embeddings OCI exigem OCI_REGION, OCI_COMPARTMENT_ID e "
                "OCI_EMBEDDING_MODEL_ID."
            )
        return self.embedding_provider

    def resolved_generation_provider(self) -> str:
        if self.generation_provider == "auto":
            return "oci" if self.has_oci_generation_config() else "local"
        if self.generation_provider not in {"oci", "local"}:
            raise ConfigurationError("GENERATION_PROVIDER deve ser auto, oci ou local.")
        if self.generation_provider == "oci" and not self.has_oci_generation_config():
            raise ConfigurationError(
                "Geração OCI exige OCI_REGION, OCI_COMPARTMENT_ID e "
                "OCI_GENERATION_MODEL_ID."
            )
        return self.generation_provider

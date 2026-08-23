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


def _boolean(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name, str(default)).strip().lower()
    if raw_value in {"1", "true", "yes", "on"}:
        return True
    if raw_value in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} deve ser true ou false.")


def _contains_non_ascii(path: Path) -> bool:
    return not str(path).isascii()


def _windows_short_path(path: Path) -> Path | None:
    """Return an ASCII 8.3 path when Windows makes one available."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        required = ctypes.windll.kernel32.GetShortPathNameW(str(path), None, 0)
        if not required:
            return None
        buffer = ctypes.create_unicode_buffer(required)
        written = ctypes.windll.kernel32.GetShortPathNameW(
            str(path), buffer, required
        )
    except (AttributeError, OSError):
        return None
    if written and buffer.value.isascii():
        return Path(buffer.value)
    return None


def _safe_windows_cache_dir() -> Path:
    """Choose an ASCII-compatible cache path outside a Unicode project path."""
    for variable in ("LOCALAPPDATA", "TEMP", "TMP"):
        raw_base = os.getenv(variable, "").strip()
        if not raw_base:
            continue
        base = Path(raw_base).expanduser()
        if str(base).isascii():
            return base / "mdo-logistics-ai" / "vector_store"
        short_base = _windows_short_path(base)
        if short_base is not None:
            return short_base / "mdo-logistics-ai" / "vector_store"

    # Avoid deriving the fallback from PROJECT_ROOT: it may contain Unicode.
    drive = os.getenv("SystemDrive", "C:").rstrip("\\/") or "C:"
    return Path(f"{drive}\\Users\\Public\\Documents\\mdo-logistics-ai\\vector_store")


def _default_cache_dir(*, platform_name: str | None = None) -> Path:
    project_cache = PROJECT_ROOT / ".cache" / "vector_store"
    if (platform_name or os.name) == "nt" and _contains_non_ascii(project_cache):
        return _safe_windows_cache_dir()
    return project_cache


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
    show_rag_debug: bool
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
        raw_cache_dir = os.getenv("CACHE_DIR", "").strip()
        # Do not resolve this path: CACHE_DIR may intentionally be external.
        cache_dir = (
            Path(raw_cache_dir).expanduser() if raw_cache_dir else _default_cache_dir()
        )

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
            show_rag_debug=_boolean("SHOW_RAG_DEBUG"),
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

from pathlib import Path

from app.utils import config
from app.utils.config import ConfigurationError, Settings


def test_local_providers_are_selected_without_oci_configuration(monkeypatch) -> None:
    for name in (
        "EMBEDDING_PROVIDER",
        "GENERATION_PROVIDER",
        "OCI_REGION",
        "OCI_COMPARTMENT_ID",
        "OCI_EMBEDDING_MODEL_ID",
        "OCI_GENERATION_MODEL_ID",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = Settings.from_env()

    assert settings.resolved_embedding_provider() == "local"
    assert settings.resolved_generation_provider() == "local"


def test_show_rag_debug_reads_boolean_environment(monkeypatch) -> None:
    monkeypatch.setenv("SHOW_RAG_DEBUG", "true")

    assert Settings.from_env().show_rag_debug is True


def test_show_rag_debug_rejects_invalid_value(monkeypatch) -> None:
    monkeypatch.setenv("SHOW_RAG_DEBUG", "perhaps")

    try:
        Settings.from_env()
    except ConfigurationError as exc:
        assert "SHOW_RAG_DEBUG" in str(exc)
    else:
        raise AssertionError("A configuração inválida deveria falhar.")


def test_custom_cache_dir_is_respected_without_resolution(monkeypatch, tmp_path: Path) -> None:
    custom_cache_dir = tmp_path / "cache externo" / "vector_store"
    monkeypatch.setenv("CACHE_DIR", str(custom_cache_dir))

    assert Settings.from_env().cache_dir == custom_cache_dir


def test_windows_unicode_project_uses_ascii_local_cache(monkeypatch) -> None:
    monkeypatch.setattr(config, "PROJECT_ROOT", Path("C:/Users/Usuário/mdo-ai"))
    monkeypatch.setenv("LOCALAPPDATA", "C:/mdo-test-cache-base")

    cache_dir = config._default_cache_dir(platform_name="nt")

    assert cache_dir == Path("C:/mdo-test-cache-base/mdo-logistics-ai/vector_store")
    assert str(cache_dir).isascii()

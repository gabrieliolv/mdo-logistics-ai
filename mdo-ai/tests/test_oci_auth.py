from dataclasses import replace
import sys
from types import SimpleNamespace

from app.services.embeddings import OCIEmbeddingService
from app.utils.config import Settings


class FakeInferenceClient:
    def __init__(self, *, config, signer, service_endpoint):
        self.config = config
        self.signer = signer
        self.service_endpoint = service_endpoint


def test_resource_principal_builds_client_without_key_file(monkeypatch) -> None:
    resource_signer = object()
    fake_oci = SimpleNamespace(
        auth=SimpleNamespace(
            signers=SimpleNamespace(
                get_resource_principals_signer=lambda: resource_signer,
            )
        ),
        generative_ai_inference=SimpleNamespace(
            GenerativeAiInferenceClient=FakeInferenceClient,
        ),
    )
    monkeypatch.setitem(sys.modules, "oci", fake_oci)
    settings = replace(
        Settings.from_env(),
        oci_region="sa-saopaulo-1",
        oci_auth_type="resource_principal",
    )

    _, client = OCIEmbeddingService._build_client(settings)

    assert client.signer is resource_signer
    assert client.config == {"region": "sa-saopaulo-1"}
    assert "sa-saopaulo-1" in client.service_endpoint

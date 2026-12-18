import pytest


@pytest.fixture(autouse=True)
def _httpx_transport(monkeypatch):
    """Use httpx's native transport in tests so respx can mock every request."""
    monkeypatch.setenv("TIN_LOCAL_TRANSPORT", "httpx")


@pytest.fixture(autouse=True)
def _clear_bedrock(monkeypatch):
    for name in (
        "TIN_BEDROCK_API_KEY_FILE",
        "AWS_BEARER_TOKEN_BEDROCK",
        "TIN_BEDROCK_MODEL",
        "TIN_BEDROCK_REGION",
    ):
        monkeypatch.delenv(name, raising=False)

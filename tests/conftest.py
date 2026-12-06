import pytest


@pytest.fixture(autouse=True)
def _httpx_transport(monkeypatch):
    """Use httpx's native transport in tests so respx can mock every request."""
    monkeypatch.setenv("TIN_LOCAL_TRANSPORT", "httpx")

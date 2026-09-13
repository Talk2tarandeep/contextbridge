"""Fixtures shared by the API integration tests."""

import pytest
from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge

BASE = "http://127.0.0.1:8787"
WEB = "http://127.0.0.1:5173"


@pytest.fixture
def client(bridge: LocalContextBridge) -> TestClient:
    api = ApiSettings(_env_file=None)  # type: ignore[call-arg]
    app = create_app(api_settings=api, port=bridge)
    return TestClient(app, base_url=BASE, raise_server_exceptions=False, follow_redirects=False)


def sign_in(client: TestClient, bridge: LocalContextBridge) -> None:
    """Sign the local owner in on this client (its session cookie jar keeps the cookie)."""
    code = bridge.issue_login_link().code
    response = client.get("/api/v1/auth/local/callback", params={"code": code})
    assert response.status_code == 303, response.text

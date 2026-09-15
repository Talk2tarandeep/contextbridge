"""Fixtures for tests/security/. ``bridge``/``clock`` come from tests/conftest.py; ``client``
mirrors tests/api/conftest.py's fixture of the same name (a sibling directory's conftest.py is not
inherited, so it is redefined here rather than imported — importing a ``@pytest.fixture`` by name
into a module that then shadows it with a same-named test parameter reads as an unused-import bug
to static analysis, even though pytest resolves it correctly)."""

import pytest
from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge

BASE = "http://127.0.0.1:8787"


@pytest.fixture
def client(bridge: LocalContextBridge) -> TestClient:
    api = ApiSettings(_env_file=None)  # type: ignore[call-arg]
    app = create_app(api_settings=api, port=bridge)
    return TestClient(app, base_url=BASE, raise_server_exceptions=False, follow_redirects=False)

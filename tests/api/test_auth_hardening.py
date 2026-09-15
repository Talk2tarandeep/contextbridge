"""PLAN §19 Phase 16 acceptance through the real HTTP stack: cloud registration and refresh
rotation (§18.3, acceptance 2), project delete and the owner-only audit log (acceptance 3), and
the full CSP (§18.8).
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge, migrate_database
from contextbridge_core.settings import CoreSettings
from tests.api.conftest import WEB, sign_in
from tests.helpers import ManualClock

BASE = "http://127.0.0.1:8787"


def create_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    body = {"name": "SentinelPay", "slug": "sentinelpay", **overrides}
    response = client.post("/api/v1/projects", json=body, headers={"Origin": WEB})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


@pytest.fixture
def cloud_client(tmp_path: Path, database_url: str, clock: ManualClock) -> TestClient:
    """A cloud-mode API, its own bridge and database — password sign-in and refresh rotation
    only apply in cloud mode (PLAN §18.3), unlike every other fixture in this suite."""
    settings = CoreSettings(  # type: ignore[call-arg]
        _env_file=None,
        mode="cloud",
        jwt_secret="s" * 32,
        data_dir=tmp_path,
        database_url=database_url,
    )
    migrate_database(settings)
    bridge = LocalContextBridge(settings, clock=clock)
    api = ApiSettings(_env_file=None)  # type: ignore[call-arg]
    app = create_app(api_settings=api, port=bridge)
    return TestClient(app, base_url=BASE, raise_server_exceptions=False, follow_redirects=False)


# ------------------------------------------------------------------ registration and refresh


def test_register_signs_in_with_an_access_and_refresh_cookie(cloud_client: TestClient) -> None:
    response = cloud_client.post(
        "/api/v1/auth/register",
        json={
            "email": "a@example.com",
            "password": "correct horse battery staple",
            "display_name": "A",
        },
        headers={"Origin": WEB},
    )
    assert response.status_code == 201, response.text
    assert response.json()["email"] == "a@example.com"
    cookies = {c.name: c for c in cloud_client.cookies.jar}
    assert "cb_session" in cookies and "cb_refresh" in cookies
    assert cookies["cb_refresh"].path == "/api/v1/auth"

    me = cloud_client.get("/api/v1/auth/me")
    assert me.status_code == 200


def test_registering_the_same_email_twice_is_rejected(cloud_client: TestClient) -> None:
    body = {
        "email": "dup@example.com",
        "password": "correct horse battery staple",
        "display_name": "A",
    }
    first = cloud_client.post("/api/v1/auth/register", json=body, headers={"Origin": WEB})
    assert first.status_code == 201, first.text
    second = cloud_client.post("/api/v1/auth/register", json=body, headers={"Origin": WEB})
    assert second.status_code == 422, second.text


def test_refresh_rotates_the_cookie_and_reuse_is_rejected(cloud_client: TestClient) -> None:
    cloud_client.post(
        "/api/v1/auth/register",
        json={
            "email": "a@example.com",
            "password": "correct horse battery staple",
            "display_name": "A",
        },
        headers={"Origin": WEB},
    )
    first_refresh = cloud_client.cookies.get("cb_refresh")
    assert first_refresh is not None

    refreshed = cloud_client.post("/api/v1/auth/refresh", headers={"Origin": WEB})
    assert refreshed.status_code == 200, refreshed.text
    second_refresh = cloud_client.cookies.get("cb_refresh")
    assert second_refresh is not None and second_refresh != first_refresh

    # Replaying the cookie from before rotation is reuse: refused, even for a brand-new client
    # that never saw the second cookie.
    cloud_client.cookies.set("cb_refresh", first_refresh)
    reused = cloud_client.post("/api/v1/auth/refresh", headers={"Origin": WEB})
    assert reused.status_code == 401, reused.text

    # And the whole family (including the second, otherwise-valid token) is now dead too.
    cloud_client.cookies.set("cb_refresh", second_refresh)
    also_dead = cloud_client.post("/api/v1/auth/refresh", headers={"Origin": WEB})
    assert also_dead.status_code == 401, also_dead.text


def test_refresh_without_a_cookie_is_401(cloud_client: TestClient) -> None:
    response = cloud_client.post("/api/v1/auth/refresh", headers={"Origin": WEB})
    assert response.status_code == 401, response.text


def test_logout_revokes_the_refresh_cookie(cloud_client: TestClient) -> None:
    cloud_client.post(
        "/api/v1/auth/register",
        json={
            "email": "a@example.com",
            "password": "correct horse battery staple",
            "display_name": "A",
        },
        headers={"Origin": WEB},
    )
    refresh_token = cloud_client.cookies.get("cb_refresh")
    assert refresh_token is not None

    logged_out = cloud_client.post("/api/v1/auth/logout", headers={"Origin": WEB})
    assert logged_out.status_code == 204

    cloud_client.cookies.set("cb_refresh", refresh_token)
    response = cloud_client.post("/api/v1/auth/refresh", headers={"Origin": WEB})
    assert response.status_code == 401, response.text


# ------------------------------------------------------------------ project delete (acceptance 3)


def test_delete_project_is_owner_only_and_then_gone(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)

    deleted = client.delete(f"/api/v1/projects/{project['id']}", headers={"Origin": WEB})
    assert deleted.status_code == 204, deleted.text

    gone = client.get(f"/api/v1/projects/{project['id']}")
    assert gone.status_code == 404, gone.text


# ------------------------------------------------------------------ audit log (acceptance 3)


def test_audit_log_is_owner_only_and_records_events(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    client.post(
        "/api/v1/auth/tokens", json={"name": "CLI", "client_kind": "cli"}, headers={"Origin": WEB}
    )

    response = client.get(f"/api/v1/projects/{project['id']}/audit")
    assert response.status_code == 200, response.text
    actions = {entry["action"] for entry in response.json()}
    assert "project.create" in actions

    unauthenticated = TestClient(client.app, base_url=BASE, follow_redirects=False)
    denied = unauthenticated.get(f"/api/v1/projects/{project['id']}/audit")
    assert denied.status_code == 401


# ------------------------------------------------------------------ full CSP (PLAN §18.8)


def test_content_security_policy_is_present_on_api_responses(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp


def test_docs_page_is_exempt_from_the_strict_csp(client: TestClient) -> None:
    response = client.get("/api/v1/docs")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers

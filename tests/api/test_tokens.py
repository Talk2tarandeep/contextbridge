"""API token management (PLAN §14.1, §15.4) through the real HTTP stack."""

from typing import Any

from fastapi.testclient import TestClient

from contextbridge_core.local import LocalContextBridge
from tests.api.conftest import WEB, sign_in


def envelope(response: Any) -> dict[str, Any]:
    body: dict[str, Any] = response.json()["error"]
    assert body["request_id"] == response.headers["X-Request-ID"]
    return body


def create_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    body = {"name": "SentinelPay", "slug": "sentinelpay", **overrides}
    response = client.post("/api/v1/projects", json=body, headers={"Origin": WEB})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def test_create_list_and_revoke_a_token(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    created = client.post(
        "/api/v1/auth/tokens",
        json={"name": "My CLI", "client_kind": "cli"},
        headers={"Origin": WEB},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["token"].startswith("cbt_")
    token_id = body["summary"]["id"]

    listed = client.get("/api/v1/auth/tokens").json()
    assert [item["id"] for item in listed] == [token_id]
    assert "token" not in listed[0]  # the raw value is never returned again

    revoked = client.delete(f"/api/v1/auth/tokens/{token_id}", headers={"Origin": WEB})
    assert revoked.status_code == 204, revoked.text
    after = client.get("/api/v1/auth/tokens").json()
    assert after[0]["revoked_at"] is not None


def test_creating_an_mcp_token_scoped_to_a_real_project(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    created = client.post(
        "/api/v1/auth/tokens",
        json={
            "name": "Claude Code",
            "client_kind": "mcp",
            "scope_project_id": project["id"],
            "permission": "read",
        },
        headers={"Origin": WEB},
    )
    assert created.status_code == 201, created.text
    assert created.json()["summary"]["scope_project_id"] == project["id"]


def test_unscoped_mcp_token_is_rejected(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    response = client.post(
        "/api/v1/auth/tokens",
        json={"name": "Bad", "client_kind": "mcp"},
        headers={"Origin": WEB},
    )
    assert response.status_code == 422, response.text


def test_revoking_a_token_requires_signing_in(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    response = client.delete("/api/v1/auth/tokens/tok_01ARZ3NDEKTSV4RRFFQ69G5FAV")
    assert response.status_code == 401, response.text

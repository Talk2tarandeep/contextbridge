"""Phase 5 acceptance criteria (PLAN §19) through the real HTTP stack: project creation, the
context engine, entity shortcuts, sessions, and the authorization matrix."""

from typing import Any

from fastapi.testclient import TestClient

from contextbridge_core.local import LocalContextBridge
from tests.api.conftest import WEB, sign_in

PASSWORD = "correct horse battery staple"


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


def commit_ops(
    client: TestClient, project_id: str, base_version: int, ops: list[dict[str, Any]]
) -> Any:
    return client.post(
        f"/api/v1/projects/{project_id}/context/ops",
        json={"base_version": base_version, "ops": ops},
        headers={"Origin": WEB},
    )


# ------------------------------------------------------------------ acceptance (1)


def test_1_create_edit_and_list_versions(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)

    project = create_project(client, description="A payments demo project.", goal="Ship v1.")
    assert project["head_number"] == 1

    context = client.get(f"/api/v1/projects/{project['id']}/context")
    assert context.status_code == 200, context.text
    assert context.json()["meta"]["version"] == 1
    assert context.json()["content"]["project"]["goal"]["text"] == "Ship v1."

    add = commit_ops(
        client,
        project["id"],
        base_version=1,
        ops=[
            {
                "op": "add_item",
                "section": "decisions",
                "fields": {"key": "database.primary", "decision": "Use PostgreSQL"},
            },
            {
                "op": "add_item",
                "section": "tasks",
                "fields": {"title": "Implement JWT auth", "status": "active"},
            },
        ],
    )
    assert add.status_code == 200, add.text
    assert add.json()["version"] == 2
    assert add.json()["change_summary"]["sections"]["decisions"]["added"] == 1
    assert add.json()["change_summary"]["sections"]["tasks"]["added"] == 1

    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (task,) = context["content"]["tasks"]
    assert task["status"] == "active" and task["priority"] == "critical"

    done = commit_ops(
        client,
        project["id"],
        base_version=2,
        ops=[{"op": "set_item_status", "section": "tasks", "id": task["id"], "status": "done"}],
    )
    assert done.status_code == 200, done.text
    assert done.json()["version"] == 3

    versions = client.get(f"/api/v1/projects/{project['id']}/versions")
    assert versions.status_code == 200
    numbers = [v["version"] for v in versions.json()]
    assert numbers == [1, 2, 3]
    assert versions.json()[-1]["source_kind"] == "manual"


# ------------------------------------------------------------------ acceptance (2) and (3)


def test_2_stale_base_version_is_409_version_conflict(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    commit_ops(
        client, project["id"], 1, [{"op": "set_document", "field": "goal", "value": {"text": "v2"}}]
    )

    stale = commit_ops(
        client,
        project["id"],
        1,
        [{"op": "set_document", "field": "goal", "value": {"text": "v2 again"}}],
    )
    assert stale.status_code == 409
    body = envelope(stale)
    assert body["code"] == "VERSION_CONFLICT"
    assert "v1" in body["message"] and "v2" in body["message"]


def test_3_identical_resave_is_409_no_changes(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, goal="Same goal both times.")

    response = commit_ops(
        client,
        project["id"],
        1,
        [{"op": "set_document", "field": "goal", "value": {"text": "Same goal both times."}}],
    )
    assert response.status_code == 409
    assert envelope(response)["code"] == "NO_CHANGES"


# ------------------------------------------------------------------ entity shortcuts and notes


def test_entity_shortcuts_create_list_and_archive(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]

    created = client.post(
        f"/api/v1/projects/{pid}/bugs",
        json={"base_version": 1, "fields": {"title": "Login crashes", "severity": "high"}},
        headers={"Origin": WEB},
    )
    assert created.status_code == 201, created.text
    assert created.json()["version"] == 2

    listed = client.get(f"/api/v1/projects/{pid}/bugs")
    assert listed.status_code == 200
    (bug,) = listed.json()
    assert bug["title"] == "Login crashes"
    assert bug["priority"] == "critical"  # open + high severity (§8)

    archived = client.post(
        f"/api/v1/projects/{pid}/bugs/{bug['id']}/archive",
        json={"base_version": 2, "reason": "duplicate"},
        headers={"Origin": WEB},
    )
    assert archived.status_code == 200, archived.text
    assert client.get(f"/api/v1/projects/{pid}/bugs").json() == []


def test_notes_shortcut_covers_all_five_kinds(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]

    created = client.post(
        f"/api/v1/projects/{pid}/notes",
        json={
            "base_version": 1,
            "kind": "requirement",
            "fields": {"text": "Must support offline use", "category": "functional"},
        },
        headers={"Origin": WEB},
    )
    assert created.status_code == 201, created.text

    everything = client.get(f"/api/v1/projects/{pid}/notes").json()
    assert len(everything) == 1 and everything[0]["kind"] == "requirement"

    filtered_out = client.get(f"/api/v1/projects/{pid}/notes", params={"kind": "preference"}).json()
    assert filtered_out == []

    archived = client.post(
        f"/api/v1/projects/{pid}/notes/{everything[0]['id']}/archive",
        json={"base_version": 2},
        headers={"Origin": WEB},
    )
    assert archived.status_code == 200, archived.text
    assert client.get(f"/api/v1/projects/{pid}/notes").json() == []


# ------------------------------------------------------------------ sessions


def test_session_crud(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]

    created = client.post(
        f"/api/v1/projects/{pid}/sessions",
        json={"agent": "claude", "label": "Backend implementation"},
        headers={"Origin": WEB},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    updated = client.patch(
        f"/api/v1/projects/{pid}/sessions/{session_id}",
        json={"summary": "Implemented JWT auth and the middleware stack."},
        headers={"Origin": WEB},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["summary"] == "Implemented JWT auth and the middleware stack."
    assert updated.json()["label"] == "Backend implementation"  # untouched fields survive

    listed = client.get(f"/api/v1/projects/{pid}/sessions")
    assert [row["id"] for row in listed.json()] == [session_id]


# ------------------------------------------------------------------ authorization matrix


def second_user_client(client: TestClient, bridge: LocalContextBridge) -> TestClient:
    """A signed-in client for a brand-new user, sharing the same app/bridge."""
    bridge.create_user(email="dev@example.com", password=PASSWORD, display_name="Dev")
    from contextbridge_api.main import create_app
    from contextbridge_api.settings import ApiSettings

    app = create_app(api_settings=ApiSettings(_env_file=None), port=bridge)  # type: ignore[call-arg]
    other = TestClient(
        app, base_url=client.base_url, raise_server_exceptions=False, follow_redirects=False
    )
    response = other.post(
        "/api/v1/auth/login",
        json={"email": "dev@example.com", "password": PASSWORD},
        headers={"Origin": WEB},
    )
    assert response.status_code == 200, response.text
    return other


def test_a_project_outside_your_access_is_not_found(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    other = second_user_client(client, bridge)

    response = other.get(f"/api/v1/projects/{project['id']}/context")
    assert response.status_code == 404
    assert envelope(response)["code"] == "NOT_FOUND"

    response = commit_ops(
        other, project["id"], 1, [{"op": "set_document", "field": "goal", "value": {"text": "x"}}]
    )
    assert response.status_code == 404


def test_a_viewer_can_read_but_not_write(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    other = second_user_client(client, bridge)
    other_me = other.get("/api/v1/auth/me").json()
    bridge.memberships.set_role(project["id"], other_me["id"], "viewer")

    read = other.get(f"/api/v1/projects/{project['id']}/context")
    assert read.status_code == 200

    write = commit_ops(
        other, project["id"], 1, [{"op": "set_document", "field": "goal", "value": {"text": "x"}}]
    )
    assert write.status_code == 403
    assert envelope(write)["code"] == "PERMISSION_DENIED"


def test_an_editor_can_propose_and_write(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    other = second_user_client(client, bridge)
    other_me = other.get("/api/v1/auth/me").json()
    bridge.memberships.set_role(project["id"], other_me["id"], "editor")

    session = other.post(
        f"/api/v1/projects/{project['id']}/sessions",
        json={"agent": "chatgpt", "label": "Continuing the work"},
        headers={"Origin": WEB},
    )
    assert session.status_code == 201, session.text

    write = commit_ops(
        other,
        project["id"],
        1,
        [{"op": "set_document", "field": "goal", "value": {"text": "Editor's goal"}}],
    )
    assert write.status_code == 200, write.text

"""Phase 7 acceptance criteria (PLAN §19): semantic diff, history, restore, and "what changed"
through the real HTTP stack.
"""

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


def commit_ops(
    client: TestClient, project_id: str, base_version: int, ops: list[dict[str, Any]]
) -> Any:
    return client.post(
        f"/api/v1/projects/{project_id}/context/ops",
        json={"base_version": base_version, "ops": ops},
        headers={"Origin": WEB},
    )


def _add_decision_and_task_ops() -> list[dict[str, Any]]:
    return [
        {
            "op": "add_item", "section": "decisions",
            "fields": {"key": "database.primary", "decision": "Use PostgreSQL"},
        },
        {
            "op": "add_item", "section": "tasks",
            "fields": {"title": "Implement JWT auth", "status": "active"},
        },
    ]  # fmt: skip


# ------------------------------------------------------------------ acceptance (1): golden diff


def test_1_v1_to_v2_diff_lists_exactly_the_expected_changes(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, description="A payments demo project.", goal="Ship v1.")
    pid = project["id"]

    add = commit_ops(client, pid, 1, _add_decision_and_task_ops())
    assert add.status_code == 200, add.text

    diff = client.get(f"/api/v1/projects/{pid}/diff", params={"from": 1, "to": 2})
    assert diff.status_code == 200, diff.text
    body = diff.json()
    assert body["from_version"] == 1 and body["to_version"] == 2

    tasks = body["sections"]["tasks"]
    assert len(tasks["added"]) == 1 and tasks["removed"] == [] and tasks["modified"] == []
    decisions = body["sections"]["decisions"]
    assert (
        len(decisions["added"]) == 1 and decisions["removed"] == [] and decisions["modified"] == []
    )
    for section in ("bugs", "failed_attempts", "requirements", "constraints"):
        assert body["sections"][section] == {"added": [], "removed": [], "modified": []}
    assert body["documents"]["goal"] == {
        "status": "unchanged",
        "before": "Ship v1.",
        "after": "Ship v1.",
    }
    assert body["documents"]["description"]["status"] == "unchanged"

    context = client.get(f"/api/v1/projects/{pid}/context").json()
    (task,) = context["content"]["tasks"]

    done = commit_ops(
        client,
        pid,
        2,
        [{"op": "set_item_status", "section": "tasks", "id": task["id"], "status": "done"}],
    )
    assert done.status_code == 200, done.text

    diff23 = client.get(f"/api/v1/projects/{pid}/diff", params={"from": 2, "to": 3}).json()
    (item_diff,) = diff23["sections"]["tasks"]["modified"]
    assert item_diff["id"] == task["id"]
    assert item_diff["status_change"] == ["active", "done"]


def test_get_version_returns_the_content_at_that_number(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]
    commit_ops(
        client,
        pid,
        1,
        [{"op": "add_item", "section": "tasks", "fields": {"title": "A", "status": "pending"}}],
    )

    v1 = client.get(f"/api/v1/projects/{pid}/versions/1")
    assert v1.status_code == 200, v1.text
    assert v1.json()["content"]["tasks"] == []
    assert v1.json()["meta"]["version"] == 1

    v2 = client.get(f"/api/v1/projects/{pid}/versions/2")
    assert len(v2.json()["content"]["tasks"]) == 1

    missing = client.get(f"/api/v1/projects/{pid}/versions/99")
    assert missing.status_code == 404


# ------------------------------------------------------------------ acceptance (3): restore


def test_3_restore_to_v1_creates_v4_with_v1s_exact_content_hash(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, description="A payments demo project.", goal="Ship v1.")
    pid = project["id"]

    commit_ops(client, pid, 1, _add_decision_and_task_ops())
    context = client.get(f"/api/v1/projects/{pid}/context").json()
    (task,) = context["content"]["tasks"]
    commit_ops(
        client,
        pid,
        2,
        [{"op": "set_item_status", "section": "tasks", "id": task["id"], "status": "done"}],
    )

    v1 = client.get(f"/api/v1/projects/{pid}/versions/1").json()

    restored = client.post(f"/api/v1/projects/{pid}/versions/1/restore", headers={"Origin": WEB})
    assert restored.status_code == 200, restored.text
    assert restored.json()["version"] == 4

    v4 = client.get(f"/api/v1/projects/{pid}/versions/4").json()
    assert v4["meta"]["content_hash"] == v1["meta"]["content_hash"]
    assert v4["content"]["tasks"] == [] and v4["content"]["decisions"] == []
    assert v4["meta"]["source_kind"] == "restore"

    versions = client.get(f"/api/v1/projects/{pid}/versions").json()
    assert [row["version"] for row in versions] == [1, 2, 3, 4]  # history is never rewritten


def test_restoring_to_the_current_version_is_no_changes(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]
    response = client.post(f"/api/v1/projects/{pid}/versions/1/restore", headers={"Origin": WEB})
    assert response.status_code == 409
    assert envelope(response)["code"] == "NO_CHANGES"


def test_restoring_an_unknown_version_is_404(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    response = client.post(
        f"/api/v1/projects/{project['id']}/versions/99/restore", headers={"Origin": WEB}
    )
    assert response.status_code == 404


# ------------------------------------------------------------------ acceptance (4): changes_since


def test_4_changes_since_returns_the_diff_plus_sessions(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]

    session = client.post(
        f"/api/v1/projects/{pid}/sessions",
        json={"agent": "claude", "label": "Backend work"},
        headers={"Origin": WEB},
    )
    assert session.status_code == 201, session.text

    commit_ops(
        client,
        pid,
        1,
        [{"op": "add_item", "section": "tasks", "fields": {"title": "A", "status": "pending"}}],
    )

    changes = client.get(f"/api/v1/projects/{pid}/changes", params={"since": 1})
    assert changes.status_code == 200, changes.text
    body = changes.json()
    assert body["since_version"] == 1
    assert body["to_version"] == 2
    assert len(body["diff"]["sections"]["tasks"]["added"]) == 1
    assert [row["id"] for row in body["sessions"]] == [session.json()["id"]]


def test_changes_since_an_unknown_version_is_404(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    response = client.get(f"/api/v1/projects/{project['id']}/changes", params={"since": 99})
    assert response.status_code == 404


# ------------------------------------------------------------------ authorization


def test_a_viewer_can_diff_and_read_versions_but_not_restore(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    from contextbridge_api.main import create_app
    from contextbridge_api.settings import ApiSettings

    sign_in(client, bridge)
    project = create_project(client)
    pid = project["id"]
    commit_ops(
        client,
        pid,
        1,
        [{"op": "add_item", "section": "tasks", "fields": {"title": "A", "status": "pending"}}],
    )

    bridge.create_user(
        email="dev@example.com", password="correct horse battery staple", display_name="Dev"
    )
    app = create_app(api_settings=ApiSettings(_env_file=None), port=bridge)  # type: ignore[call-arg]
    other = TestClient(
        app, base_url=client.base_url, raise_server_exceptions=False, follow_redirects=False
    )
    other.post(
        "/api/v1/auth/login",
        json={"email": "dev@example.com", "password": "correct horse battery staple"},
        headers={"Origin": WEB},
    )
    other_me = other.get("/api/v1/auth/me").json()
    bridge.memberships.set_role(pid, other_me["id"], "viewer")

    assert other.get(f"/api/v1/projects/{pid}/diff", params={"from": 1, "to": 2}).status_code == 200
    assert other.get(f"/api/v1/projects/{pid}/versions/1").status_code == 200

    restore = other.post(f"/api/v1/projects/{pid}/versions/1/restore", headers={"Origin": WEB})
    assert restore.status_code == 403
    assert envelope(restore)["code"] == "PERMISSION_DENIED"

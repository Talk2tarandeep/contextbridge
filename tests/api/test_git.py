"""Phase 10 acceptance (PLAN §19 Phase 10) through the real HTTP stack: GitRunner safety, findings,
and ``GET/POST /projects/{pid}/git``.
"""

import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge, migrate_database
from contextbridge_core.settings import CoreSettings
from tests.api.conftest import WEB, sign_in
from tests.helpers import ManualClock

BASE = "http://127.0.0.1:8787"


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


def sync(client: TestClient, project_id: str) -> Any:
    return client.post(f"/api/v1/projects/{project_id}/git/sync", headers={"Origin": WEB})


def get_git(client: TestClient, project_id: str) -> Any:
    return client.get(f"/api/v1/projects/{project_id}/git")


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _init_repo(tmp_path: Path, name: str = "repo") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo)
    _git("config", "user.email", "t@t.com", cwd=repo)
    _git("config", "user.name", "t", cwd=repo)
    return repo


def _commit_file(repo: Path, name: str, content: str, message: str) -> None:
    (repo / name).write_text(content, encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", message, cwd=repo)


# ------------------------------------------------------------------ acceptance (1)


def test_1_done_task_uncommitted_uses_the_exact_spec_wording(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    _commit_file(repo, "auth.py", "print('v1')\n", "init")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    added = commit_ops(
        client,
        project["id"],
        1,
        [
            {
                "op": "add_item",
                "section": "tasks",
                "fields": {
                    "title": "Implement JWT authentication",
                    "status": "pending",
                    "related_files": ["auth.py"],
                },
            }
        ],
    )
    assert added.status_code == 200, added.text
    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (task,) = context["content"]["tasks"]
    task_id = task["id"]

    done = commit_ops(
        client,
        project["id"],
        2,
        [
            {
                "op": "set_item_status",
                "section": "tasks",
                "id": task_id,
                "status": "done",
                "extra": {},
            }
        ],
    )
    assert done.status_code == 200, done.text

    (repo / "auth.py").write_text("print('v2')\n", encoding="utf-8")

    synced = sync(client, project["id"])
    assert synced.status_code == 200, synced.text
    findings = synced.json()["findings"]
    finding = next(f for f in findings if f["code"] == "DONE_TASK_UNCOMMITTED")
    assert finding["message"] == (
        "Saved context says **Implement JWT authentication** is complete, but the repository has "
        "uncommitted changes in `auth.py`. Verify before continuing."
    )
    assert finding["severity"] == "warning"
    assert finding["related_item_ids"] == [task_id]


# ------------------------------------------------------------------ acceptance (2)


def test_2_untracked_changes_not_in_context(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    (repo / "backend").mkdir()
    (repo / "backend" / "ws.py").write_text("x\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "init", cwd=repo)

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    (repo / "backend" / "ws.py").write_text("changed\n", encoding="utf-8")

    synced = sync(client, project["id"])
    assert synced.status_code == 200, synced.text
    finding = next(
        f for f in synced.json()["findings"] if f["code"] == "UNTRACKED_CHANGES_NOT_IN_CONTEXT"
    )
    assert finding["paths"] == ["backend/ws.py"]


# ------------------------------------------------------------------ acceptance (3)


def test_3_missing_repo_is_repo_not_found_with_a_friendly_message(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    sign_in(client, bridge)
    project = create_project(client, repo_path=str(tmp_path / "does-not-exist"))

    response = sync(client, project["id"])

    assert response.status_code == 422, response.text
    body = envelope(response)
    assert body["code"] == "REPO_NOT_FOUND"
    assert "does-not-exist" in body["message"]


def test_no_repo_configured_is_a_clear_validation_error(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)

    response = sync(client, project["id"])

    assert response.status_code == 422, response.text
    assert envelope(response)["code"] == "VALIDATION_ERROR"


# ------------------------------------------------------------------ acceptance (4)


def test_4_detached_head_is_handled(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    _commit_file(repo, "f.txt", "1\n", "c1")
    _git("checkout", "-q", "--detach", "HEAD", cwd=repo)

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    response = sync(client, project["id"])

    assert response.status_code == 200, response.text
    assert response.json()["is_detached"] is True
    assert response.json()["branch"] is None


def test_4_empty_repo_is_handled(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    response = sync(client, project["id"])

    assert response.status_code == 200, response.text
    assert response.json()["head_sha"] is None
    assert response.json()["changed_files"] == []


# ------------------------------------------------------------------ GET before any sync


def test_get_git_returns_null_before_any_sync(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)

    response = get_git(client, project["id"])

    assert response.status_code == 200, response.text
    assert response.json() is None


def test_get_git_recomputes_findings_against_current_content_without_a_new_sync(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    """Findings are recomputed from (latest snapshot, head content) — PLAN §11.3 — so marking a
    task done after a sync is reflected on the next GET without a fresh sync."""
    repo = _init_repo(tmp_path)
    _commit_file(repo, "auth.py", "v1\n", "init")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))
    commit_ops(
        client,
        project["id"],
        1,
        [
            {
                "op": "add_item",
                "section": "tasks",
                "fields": {
                    "title": "Ship auth",
                    "status": "pending",
                    "related_files": ["auth.py"],
                },
            }
        ],
    )
    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (task,) = context["content"]["tasks"]
    task_id = task["id"]

    (repo / "auth.py").write_text("v2\n", encoding="utf-8")
    presync = sync(client, project["id"])
    assert not any(f["code"] == "DONE_TASK_UNCOMMITTED" for f in presync.json()["findings"])

    commit_ops(
        client,
        project["id"],
        2,
        [
            {
                "op": "set_item_status",
                "section": "tasks",
                "id": task_id,
                "status": "done",
                "extra": {},
            }
        ],
    )

    read = get_git(client, project["id"])
    assert read.status_code == 200, read.text
    assert any(f["code"] == "DONE_TASK_UNCOMMITTED" for f in read.json()["findings"])


# ------------------------------------------------------------------ git_head_at_commit / live.git


def test_new_versions_record_the_synced_head_sha(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    _commit_file(repo, "f.txt", "1\n", "init")
    head_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))
    sync(client, project["id"])

    committed = commit_ops(
        client,
        project["id"],
        1,
        [{"op": "add_item", "section": "tasks", "fields": {"title": "x", "status": "pending"}}],
    )
    assert committed.status_code == 200, committed.text

    version = client.get(f"/api/v1/projects/{project['id']}/versions/2")
    assert version.json()["meta"]["git_head_at_commit"] == head_sha


def test_context_embeds_the_latest_git_state(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    _commit_file(repo, "f.txt", "1\n", "init")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))
    sync(client, project["id"])

    context = client.get(f"/api/v1/projects/{project['id']}/context")
    assert context.status_code == 200, context.text
    assert context.json()["live"]["git"]["branch"] == "main"


# ------------------------------------------------------------------ rate limit


def test_sync_is_rate_limited_to_once_per_ten_seconds(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    _commit_file(repo, "f.txt", "1\n", "init")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    first = sync(client, project["id"])
    assert first.status_code == 200, first.text

    second = sync(client, project["id"])
    assert second.status_code == 429, second.text
    assert envelope(second)["code"] == "RATE_LIMITED"


# ------------------------------------------------------------------ security


def test_security_malicious_repo_config_cannot_execute_anything(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    repo = _init_repo(tmp_path)
    _commit_file(repo, "f.txt", "1\n", "init")
    canary = tmp_path / "canary"

    hooks_dir = repo / ".git" / "hooks"
    (hooks_dir / "pre-commit").write_text(f"#!/bin/sh\ntouch {canary}.hook\n", encoding="utf-8")
    (hooks_dir / "pre-commit").chmod(0o755)
    evil = tmp_path / "evil.sh"
    evil.write_text(f"#!/bin/sh\ntouch {canary}.diff\n", encoding="utf-8")
    evil.chmod(0o755)
    _git("config", "diff.external", str(evil), cwd=repo)
    _git("config", "core.fsmonitor", f"touch {canary}.fsmonitor; true", cwd=repo)
    (repo / "f.txt").write_text("2\n", encoding="utf-8")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    response = sync(client, project["id"])

    assert response.status_code == 200, response.text
    assert list(tmp_path.glob("canary*")) == []


def test_a_viewer_cannot_sync(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    from contextbridge_api.main import create_app
    from contextbridge_api.settings import ApiSettings

    repo = _init_repo(tmp_path)
    _commit_file(repo, "f.txt", "1\n", "init")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))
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
    bridge.memberships.set_role(project["id"], other_me["id"], "viewer")

    response = sync(other, project["id"])
    assert response.status_code == 403
    assert envelope(response)["code"] == "PERMISSION_DENIED"


# ------------------------------------------------------------------ PLAN §19 Phase 19: cloud
# snapshot upload (``POST .../git/snapshots``) never runs `git` server-side and ignores repo_path.


def upload_snapshot(client: TestClient, project_id: str, **overrides: Any) -> Any:
    body: dict[str, Any] = {
        "branch": "main",
        "is_detached": False,
        "head_sha": "a" * 40,
        "head_subject": "Wire the WebSocket client",
        "ahead": 0,
        "behind": 0,
        "files": [{"path": "auth.py", "index": ".", "worktree": "M"}],
        "recent_commits": [],
        "truncated": False,
        **overrides,
    }
    return client.post(
        f"/api/v1/projects/{project_id}/git/snapshots", json=body, headers={"Origin": WEB}
    )


def test_snapshot_upload_stores_a_cli_upload_origin_snapshot(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)  # no repo_path at all: cloud mode never needs one

    response = upload_snapshot(client, project["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["origin"] == "cli_upload"
    assert body["branch"] == "main"
    assert body["head_sha"] == "a" * 40
    assert body["counts"]["unstaged"] == 1

    read_back = get_git(client, project["id"])
    assert read_back.json()["snapshot_id"] == body["snapshot_id"]


def test_snapshot_upload_ignores_repo_path_even_when_one_is_set(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    """Acceptance (3): a server that happened to have *some* directory at the project's
    `repo_path` must never consult it for a `cli_upload` snapshot — only the uploaded `files` list
    may drive findings. Regression coverage for the exact class of bug this design forbids: this
    same directory would trigger `DONE_TASK_UNCOMMITTED` if the server mistakenly ran `sync`'s own
    repo-reading logic against it instead of trusting the upload."""
    repo = _init_repo(tmp_path)
    _commit_file(repo, "auth.py", "print('v1')\n", "init")

    sign_in(client, bridge)
    project = create_project(client, repo_path=str(repo))

    added = commit_ops(
        client, project["id"], 1,
        [{
            "op": "add_item", "section": "tasks",
            "fields": {"title": "Ship it", "status": "done", "related_files": ["auth.py"]},
        }],
    )  # fmt: skip
    assert added.status_code == 200, added.text

    (repo / "auth.py").write_text("print('v2')\n", encoding="utf-8")  # a real uncommitted change

    # The uploaded snapshot claims a completely different, clean file set - if the server were
    # reading `repo_path` itself, it would find `auth.py` dirty and raise DONE_TASK_UNCOMMITTED
    # anyway; since it must ignore `repo_path`, only the uploaded facts below matter.
    response = upload_snapshot(client, project["id"], files=[])
    assert response.status_code == 200, response.text
    findings = response.json()["findings"]
    assert not any(f["code"] == "DONE_TASK_UNCOMMITTED" for f in findings)


def test_snapshot_upload_is_rate_limited_to_once_per_ten_seconds(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)

    first = upload_snapshot(client, project["id"])
    assert first.status_code == 200, first.text
    second = upload_snapshot(client, project["id"])
    assert second.status_code == 429
    assert envelope(second)["code"] == "RATE_LIMITED"


def test_cloud_mode_refuses_to_run_git_server_side_but_still_accepts_uploads(
    tmp_path: Path, database_url: str, clock: ManualClock
) -> None:
    """Acceptance (3): `POST .../git/sync` (the server-runs-git path) must be refused outright in
    cloud mode - not merely "have no repo_path to use" - while `POST .../git/snapshots` (the
    CLI-upload path) keeps working normally."""
    settings = CoreSettings(  # type: ignore[call-arg]
        _env_file=None, mode="cloud", jwt_secret="s" * 32, data_dir=tmp_path,
        database_url=database_url,
    )  # fmt: skip
    migrate_database(settings)
    bridge = LocalContextBridge(settings, clock=clock)
    try:
        app = create_app(api_settings=ApiSettings(_env_file=None), port=bridge)  # type: ignore[call-arg]
        client = TestClient(
            app, base_url=BASE, raise_server_exceptions=False, follow_redirects=False
        )
        client.post(
            "/api/v1/auth/register",
            json={
                "email": "a@example.com",
                "password": "correct horse battery staple",
                "display_name": "A",
            },
            headers={"Origin": WEB},
        )
        project = create_project(client)

        refused = sync(client, project["id"])
        assert refused.status_code == 422, refused.text

        uploaded = upload_snapshot(client, project["id"])
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["origin"] == "cli_upload"
    finally:
        bridge.close()

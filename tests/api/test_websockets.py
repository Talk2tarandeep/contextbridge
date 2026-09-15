"""PLAN §19 Phase 17 acceptance, through a real WebSocket connection: extraction progress updates
live (1), a second connection sees a new version without polling (2), a socket cannot subscribe to
a project it is not a member of (3). Reconnect-with-backoff (4) is a frontend concern, tested in
``apps/web``.

Unlike every other API test file, these build their own app via ``create_app(core_settings=...)``
(no ``port=``) rather than sharing the ``bridge``/``client`` fixtures, so ``create_app`` builds its
own bridge and its own ``ConnectionHub`` together and wires the two to each other. A dedicated
regression test (``test_a_pre_built_bridge_and_hub_still_receive_events``) covers the *other* real
wiring shape instead — the one every actual caller (`manage.py`'s ``serve()``) uses: a bridge built
externally with ``events=hub``, then handed to ``create_app(port=bridge, ws_hub=hub)``. An earlier
version of this phase's own code passed that first shape's tests while being completely broken in
the second: ``create_app`` built a fresh, unrelated hub whenever a pre-built ``port`` was passed in,
so the real hub `manage.py` had already wired into the bridge's services was never bound to a
running event loop, and every `publish()` silently went nowhere. Caught only by hand in the
browser, not by this file, which is why that shape now has its own explicit test.
"""

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_api.ws import ConnectionHub
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.port import ContextBridgePort
from contextbridge_core.settings import CoreSettings
from tests.helpers import ManualClock

BASE = "http://127.0.0.1:8787"
WEB = "http://127.0.0.1:5173"
WS_URL = "ws://127.0.0.1:8787/api/v1/ws"


@pytest.fixture
def app_and_port(core_settings: CoreSettings, clock: ManualClock) -> tuple[Any, ContextBridgePort]:
    api = ApiSettings(_env_file=None)  # type: ignore[call-arg]
    app = create_app(core_settings=core_settings, api_settings=api)
    return app, app.state.port


def sign_in(client: TestClient, port: ContextBridgePort) -> None:
    code = port.issue_login_link().code
    response = client.get("/api/v1/auth/local/callback", params={"code": code})
    assert response.status_code == 303, response.text


def create_project(client: TestClient, **overrides: Any) -> dict[str, Any]:
    body = {"name": "SentinelPay", "slug": "sentinelpay", **overrides}
    response = client.post("/api/v1/projects", json=body, headers={"Origin": WEB})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


# ------------------------------------------------------------------ handshake rejections


# A rejected handshake surfaces as a WebSocketDisconnect or a closed-handshake error depending on
# exactly when the server closes the connection — either way is a rejection, so these tests assert
# only that *something* raised, not a specific exception type.


def test_connecting_without_a_session_cookie_is_rejected(app_and_port: tuple[Any, Any]) -> None:
    app, _port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:  # noqa: SIM117
        with (
            pytest.raises(Exception),  # noqa: B017
            client.websocket_connect(WS_URL, headers={"origin": WEB}),
        ):
            pass


def test_connecting_from_a_disallowed_origin_is_rejected(app_and_port: tuple[Any, Any]) -> None:
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        with (
            pytest.raises(Exception),  # noqa: B017
            client.websocket_connect(WS_URL, headers={"origin": "https://evil.example"}),
        ):
            pass


def test_connecting_with_a_disallowed_host_is_rejected(app_and_port: tuple[Any, Any]) -> None:
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        with (
            pytest.raises(Exception),  # noqa: B017
            client.websocket_connect("ws://evil.example/api/v1/ws", headers={"origin": WEB}),
        ):
            pass


# ------------------------------------------------------------------ acceptance (3): membership


def test_subscribing_to_a_project_you_are_not_a_member_of_is_refused(
    app_and_port: tuple[Any, Any],
) -> None:
    """A project id with no membership row for the signed-in actor — whether it belongs to
    someone else or does not exist at all — is refused identically (the same "not visible" shape
    every authorize() check in this codebase denies; see tests/security/test_idor_matrix.py for
    the equivalent sweep over plain HTTP)."""
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": "prj_00000000000000000000000000"})
            reply = ws.receive_json()
            assert reply["type"] == "error"


def test_subscribing_to_your_own_project_succeeds(app_and_port: tuple[Any, Any]) -> None:
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        project = create_project(client)
        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            reply = ws.receive_json()
            assert reply == {"type": "subscribed", "project_id": project["id"]}


# ------------------------------------------------------------------ acceptance (1)/(2): live events


def test_a_pre_built_bridge_and_hub_still_receive_events(
    core_settings: CoreSettings, clock: ManualClock
) -> None:
    """The exact shape `manage.py`'s ``serve()`` uses: a bridge built externally with its own
    ``events=hub``, then handed to ``create_app`` alongside that same hub via ``ws_hub=``. See the
    module docstring — this is the wiring the other tests in this file do not exercise."""
    hub = ConnectionHub()
    bridge = LocalContextBridge(core_settings, clock=clock, events=hub)
    try:
        api = ApiSettings(_env_file=None)  # type: ignore[call-arg]
        app = create_app(api_settings=api, port=bridge, ws_hub=hub)
        with TestClient(app, base_url=BASE, follow_redirects=False) as client:
            sign_in(client, bridge)
            project = create_project(client)
            with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
                ws.send_json({"action": "subscribe", "project_id": project["id"]})
                assert ws.receive_json()["type"] == "subscribed"

                commit = client.post(
                    f"/api/v1/projects/{project['id']}/context/ops",
                    json={
                        "base_version": 1,
                        "ops": [
                            {
                                "op": "add_item",
                                "section": "tasks",
                                "fields": {"title": "Ship it", "status": "pending"},
                            }
                        ],
                    },
                    headers={"Origin": WEB},
                )
                assert commit.status_code == 200, commit.text

                event = ws.receive_json()
                assert event["type"] == "context.version_created"
                assert event["data"]["version"] == 2
    finally:
        bridge.close()


def test_a_commit_pushes_context_version_created_to_a_subscribed_socket(
    app_and_port: tuple[Any, Any],
) -> None:
    """This is the literal shape of acceptance (2): a second connection (a second browser tab, in
    the real app) sees a new version exists without ever polling for it."""
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        project = create_project(client)
        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            assert ws.receive_json()["type"] == "subscribed"

            commit = client.post(
                f"/api/v1/projects/{project['id']}/context/ops",
                json={
                    "base_version": 1,
                    "ops": [
                        {
                            "op": "add_item",
                            "section": "tasks",
                            "fields": {"title": "Ship it", "status": "pending"},
                        }
                    ],
                },
                headers={"Origin": WEB},
            )
            assert commit.status_code == 200, commit.text

            event = ws.receive_json()
            assert event["type"] == "context.version_created"
            assert event["project_id"] == project["id"]
            assert event["data"]["version"] == 2


def test_an_import_job_pushes_progress_then_done(app_and_port: tuple[Any, Any]) -> None:
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        project = create_project(client)
        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            assert ws.receive_json()["type"] == "subscribed"

            started = client.post(
                f"/api/v1/projects/{project['id']}/imports",
                json={"raw_text": "Decision: use Postgres. Reason: team knows SQL well."},
                headers={"Origin": WEB},
            )
            assert started.status_code == 201, started.text
            job_id = started.json()["job_id"]

            progress = ws.receive_json()
            assert progress["type"] == "job.progress"
            assert progress["data"]["job_id"] == job_id
            assert progress["data"]["status"] == "running"

            done = ws.receive_json()
            assert done["type"] == "job.done"
            assert done["data"]["job_id"] == job_id
            assert done["data"]["status"] == "succeeded"


def test_unsubscribe_stops_further_events(app_and_port: tuple[Any, Any]) -> None:
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        project = create_project(client)
        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            assert ws.receive_json()["type"] == "subscribed"
            ws.send_json({"action": "unsubscribe", "project_id": project["id"]})
            assert ws.receive_json() == {"type": "unsubscribed", "project_id": project["id"]}

            after_unsubscribe = client.post(
                f"/api/v1/projects/{project['id']}/context/ops",
                json={
                    "base_version": 1,
                    "ops": [
                        {
                            "op": "add_item",
                            "section": "tasks",
                            "fields": {"title": "Ship it", "status": "pending"},
                        }
                    ],
                },
                headers={"Origin": WEB},
            )
            assert after_unsubscribe.status_code == 200, after_unsubscribe.text
            # No event should arrive: send a ping-like round trip to prove the socket is alive
            # and simply has nothing queued, rather than merely timing out.
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            reply = ws.receive_json()
            assert reply == {"type": "subscribed", "project_id": project["id"]}


# ------------------------------------------------------------------ git.synced and conflict.created


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo)
    _git("config", "user.email", "t@t.com", cwd=repo)
    _git("config", "user.name", "t", cwd=repo)
    (repo / "README.md").write_text("hello\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "init", cwd=repo)
    return repo


def test_a_git_sync_pushes_git_synced(app_and_port: tuple[Any, Any], tmp_path: Path) -> None:
    app, port = app_and_port
    repo = _init_repo(tmp_path)
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        project = create_project(client, repo_path=str(repo))
        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            assert ws.receive_json()["type"] == "subscribed"

            synced = client.post(
                f"/api/v1/projects/{project['id']}/git/sync", headers={"Origin": WEB}
            )
            assert synced.status_code == 200, synced.text

            event = ws.receive_json()
            assert event["type"] == "git.synced"
            assert event["project_id"] == project["id"]
            assert event["data"]["branch"] == "main"


DECISION_TEXT = (
    "## Decisions\n"
    "- key: database.primary\n"
    "  decision: Use PostgreSQL for the ledger\n"
    "  value: PostgreSQL\n"
    "  reason: Strong consistency for concurrent transactions\n"
)
CONFLICTING_TEXT = (
    "## Decisions\n"
    "- key: database.primary\n"
    "  decision: Use MongoDB, the schema is flexible\n"
    "  value: MongoDB\n"
)


def _import_and_propose(client: TestClient, project_id: str, raw_text: str) -> dict[str, Any]:
    started = client.post(
        f"/api/v1/projects/{project_id}/imports", json={"raw_text": raw_text},
        headers={"Origin": WEB},
    )  # fmt: skip
    assert started.status_code == 201, started.text
    job_id = started.json()["job_id"]
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["status"] == "succeeded", job
    proposal: dict[str, Any] = client.get(
        f"/api/v1/projects/{project_id}/proposals/{job['result_ref']}"
    ).json()
    return proposal


def test_applying_a_deferred_conflict_pushes_conflict_created(
    app_and_port: tuple[Any, Any],
) -> None:
    app, port = app_and_port
    with TestClient(app, base_url=BASE, follow_redirects=False) as client:
        sign_in(client, port)
        project = create_project(client)

        # Seed an active decision first (heuristic extraction runs synchronously here — no
        # background thread involved, since this is the local, non-LLM provider).
        seed_proposal = _import_and_propose(client, project["id"], DECISION_TEXT)
        auto_ids = [c["id"] for c in seed_proposal["changes"] if c["cls"] == "AUTO"]
        seeded = client.post(
            f"/api/v1/projects/{project['id']}/proposals/{seed_proposal['id']}/apply",
            json={"selected_change_ids": auto_ids},
            headers={"Origin": WEB},
        )
        assert seeded.status_code == 200, seeded.text

        conflict_proposal = _import_and_propose(client, project["id"], CONFLICTING_TEXT)
        (conflict_change,) = [c for c in conflict_proposal["changes"] if c["cls"] == "CONFLICT"]
        assert conflict_change["reason_code"] == "DECISION_VALUE_CONFLICT"

        with client.websocket_connect(WS_URL, headers={"origin": WEB}) as ws:
            ws.send_json({"action": "subscribe", "project_id": project["id"]})
            assert ws.receive_json()["type"] == "subscribed"

            # Deferring (the default) is exactly what creates a live, unresolved conflict.
            applied = client.post(
                f"/api/v1/projects/{project['id']}/proposals/{conflict_proposal['id']}/apply",
                json={"selected_change_ids": []},
                headers={"Origin": WEB},
            )
            assert applied.status_code == 200, applied.text

            event = ws.receive_json()
            assert event["type"] == "conflict.created"
            assert event["project_id"] == project["id"]
            assert event["data"]["proposal_id"] == conflict_proposal["id"]

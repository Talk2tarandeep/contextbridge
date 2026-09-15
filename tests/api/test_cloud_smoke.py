"""PLAN §19 Phase 19 acceptance (2): "the deployed stack passes a smoke test (register → project
→ import → handoff)." Runs that exact journey against a cloud-mode-configured app (password
sign-in, not a local sign-in link) through the real HTTP stack, the closest this test suite gets
to a genuinely deployed instance without an actual network and TLS terminator in front of it.
"""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge, migrate_database
from contextbridge_core.settings import CoreSettings
from tests.api.conftest import WEB
from tests.helpers import ManualClock

BASE = "http://127.0.0.1:8787"


def test_register_project_import_and_handoff(
    tmp_path: Path, database_url: str, clock: ManualClock
) -> None:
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

        # register
        registered = client.post(
            "/api/v1/auth/register",
            json={
                "email": "smoke@example.com",
                "password": "correct horse battery staple",
                "display_name": "Smoke Test",
            },
            headers={"Origin": WEB},
        )
        assert registered.status_code == 201, registered.text
        assert "cb_session" in {c.name for c in client.cookies.jar}

        # project
        created = client.post(
            "/api/v1/projects",
            json={"name": "SentinelPay", "slug": "sentinelpay"},
            headers={"Origin": WEB},
        )
        assert created.status_code == 201, created.text
        project_id = created.json()["id"]

        # import
        raw_text = "## Tasks\n- [pending] Ship the smoke test\n"
        started = client.post(
            f"/api/v1/projects/{project_id}/imports",
            json={"raw_text": raw_text, "source_kind": "paste"},
            headers={"Origin": WEB},
        )
        assert started.status_code == 201, started.text
        import_id = started.json()["import_id"]
        imported = _poll_import(client, project_id, import_id)
        assert imported["status"] == "proposed", imported
        proposal_id = imported["proposal_id"]

        proposal = client.get(f"/api/v1/projects/{project_id}/proposals/{proposal_id}")
        auto_ids = [c["id"] for c in proposal.json()["changes"] if c["cls"] == "AUTO"]
        applied = client.post(
            f"/api/v1/projects/{project_id}/proposals/{proposal_id}/apply",
            json={"selected_change_ids": auto_ids},
            headers={"Origin": WEB},
        )
        assert applied.status_code == 200, applied.text

        # handoff
        handoff = client.post(
            f"/api/v1/projects/{project_id}/handoffs",
            json={"target": "claude", "override_warnings": True},
            headers={"Origin": WEB},
        )
        assert handoff.status_code == 201, handoff.text
        assert "Ship the smoke test" in handoff.json()["content_markdown"]
    finally:
        bridge.close()


def _poll_import(client: TestClient, project_id: str, import_id: str) -> dict[str, Any]:
    """The import's own background task already ran synchronously by the time `start_import`'s
    request handler returned (``TestClient`` executes `BackgroundTasks` inline before the response
    is sent) — one read is enough; no polling loop needed here, unlike ``RemoteContextBridge``'s
    real network case."""
    response = client.get(f"/api/v1/projects/{project_id}/imports/{import_id}")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result

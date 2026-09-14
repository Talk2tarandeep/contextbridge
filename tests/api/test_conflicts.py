"""Phase 11 acceptance (PLAN §19 Phase 11) through the real HTTP stack: the conflict lifecycle,
re-import dedup, rebase, and the obsolete-conflict auto-dismiss.
"""

import time
from typing import Any

from fastapi.testclient import TestClient

from contextbridge_core.local import LocalContextBridge
from tests.api.conftest import WEB, sign_in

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


def wait_for_job(client: TestClient, job_id: str, *, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    job: dict[str, Any] = client.get(f"/api/v1/jobs/{job_id}").json()
    while job["status"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.05)
        job = client.get(f"/api/v1/jobs/{job_id}").json()
    return job


def import_and_propose(client: TestClient, project_id: str, raw_text: str) -> dict[str, Any]:
    started = client.post(
        f"/api/v1/projects/{project_id}/imports", json={"raw_text": raw_text},
        headers={"Origin": WEB},
    )  # fmt: skip
    assert started.status_code == 201, started.text
    job = wait_for_job(client, started.json()["job_id"])
    assert job["status"] == "succeeded", job
    proposal: dict[str, Any] = client.get(
        f"/api/v1/projects/{project_id}/proposals/{job['result_ref']}"
    ).json()
    return proposal


def apply(client: TestClient, project_id: str, proposal: dict[str, Any], **body: Any) -> Any:
    return client.post(
        f"/api/v1/projects/{project_id}/proposals/{proposal['id']}/apply",
        json={"selected_change_ids": [], **body},
        headers={"Origin": WEB},
    )


def seed_active_decision(client: TestClient, project_id: str) -> None:
    proposal = import_and_propose(client, project_id, DECISION_TEXT)
    auto_ids = [c["id"] for c in proposal["changes"] if c["cls"] == "AUTO"]
    response = apply(client, project_id, proposal, selected_change_ids=auto_ids)
    assert response.status_code == 200, response.text


def import_conflicting_decision(client: TestClient, project_id: str) -> dict[str, Any]:
    proposal = import_and_propose(client, project_id, CONFLICTING_TEXT)
    (conflict_change,) = [c for c in proposal["changes"] if c["cls"] == "CONFLICT"]
    assert conflict_change["reason_code"] == "DECISION_VALUE_CONFLICT"
    return proposal


# ------------------------------------------------------------------ apply -> unresolved conflict


def test_conflict_change_deferred_by_default_creates_an_unresolved_conflict(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])

    response = apply(client, project["id"], proposal)
    assert response.status_code == 200, response.text

    conflicts = client.get(f"/api/v1/projects/{project['id']}/conflicts").json()
    (conflict,) = [c for c in conflicts if c["status"] == "unresolved"]
    assert conflict["kind"] == "decision_value"
    assert conflict["incoming_value"]["value_norm"] == "mongodb"

    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    assert len(context["live"]["open_conflicts"]) == 1
    # Nothing about the active decision changed — deferring never applies the incoming value.
    (decision,) = context["content"]["decisions"]
    assert decision["value_norm"] == "postgresql"


# ------------------------------------------------------------------ acceptance (2): dedup


def test_2_reimporting_the_same_conflicting_chat_creates_no_duplicate_conflict(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])

    first = import_conflicting_decision(client, project["id"])
    apply(client, project["id"], first)
    second = import_conflicting_decision(client, project["id"])
    apply(client, project["id"], second)

    conflicts = client.get(f"/api/v1/projects/{project['id']}/conflicts?status=unresolved").json()
    assert len(conflicts) == 1


# ------------------------------------------------------------------ resolve


def test_resolve_keep_existing_creates_no_new_version(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])
    apply(client, project["id"], proposal)
    (conflict,) = client.get(f"/api/v1/projects/{project['id']}/conflicts?status=unresolved").json()
    before_version = client.get(f"/api/v1/projects/{project['id']}").json()["head_number"]

    response = client.post(
        f"/api/v1/projects/{project['id']}/conflicts/{conflict['id']}/resolve",
        json={"choice": "keep_existing", "note": "Staying on Postgres."},
        headers={"Origin": WEB},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "kept_existing"
    assert response.json()["resolved_in_version"] is None

    after_version = client.get(f"/api/v1/projects/{project['id']}").json()["head_number"]
    assert after_version == before_version


def test_resolve_accept_incoming_commits_a_new_version(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])
    apply(client, project["id"], proposal)
    (conflict,) = client.get(f"/api/v1/projects/{project['id']}/conflicts?status=unresolved").json()

    response = client.post(
        f"/api/v1/projects/{project['id']}/conflicts/{conflict['id']}/resolve",
        json={"choice": "accept_incoming"},
        headers={"Origin": WEB},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted_incoming"
    assert response.json()["resolved_in_version"] is not None

    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (decision,) = context["content"]["decisions"]
    assert decision["value_norm"] == "mongodb"
    assert context["live"]["open_conflicts"] == []


def test_resolve_already_resolved_conflict_is_rejected(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])
    apply(client, project["id"], proposal)
    (conflict,) = client.get(f"/api/v1/projects/{project['id']}/conflicts?status=unresolved").json()
    client.post(
        f"/api/v1/projects/{project['id']}/conflicts/{conflict['id']}/resolve",
        json={"choice": "keep_existing"},
        headers={"Origin": WEB},
    )

    response = client.post(
        f"/api/v1/projects/{project['id']}/conflicts/{conflict['id']}/resolve",
        json={"choice": "accept_incoming"},
        headers={"Origin": WEB},
    )
    assert response.status_code == 422, response.text
    assert envelope(response)["code"] == "VALIDATION_ERROR"


# ------------------------------------------------------------------ acceptance (4): obsolete


def test_4_obsolete_conflict_is_auto_dismissed(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    """PLAN §9.9: if the head no longer holds `existing_value` when a deferred conflict is finally
    resolved, it is automatically dismissed instead of applying a stale decision."""
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])
    apply(client, project["id"], proposal)
    (conflict,) = client.get(f"/api/v1/projects/{project['id']}/conflicts?status=unresolved").json()

    # The active decision changes by direct edit, out from under the deferred conflict.
    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (decision,) = context["content"]["decisions"]
    edit = client.post(
        f"/api/v1/projects/{project['id']}/context/ops",
        json={
            "base_version": context["meta"]["version"],
            "ops": [
                {
                    "op": "update_item_fields",
                    "section": "decisions",
                    "id": decision["id"],
                    "fields": {"value_norm": "sqlite"},
                }
            ],
        },
        headers={"Origin": WEB},
    )
    assert edit.status_code == 200, edit.text

    response = client.post(
        f"/api/v1/projects/{project['id']}/conflicts/{conflict['id']}/resolve",
        json={"choice": "accept_incoming"},
        headers={"Origin": WEB},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "dismissed"
    assert response.json()["resolution_note"] == "OBSOLETE"

    final_context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (final_decision,) = final_context["content"]["decisions"]
    assert final_decision["value_norm"] == "sqlite"  # the direct edit was not overwritten


# ------------------------------------------------------------------ acceptance (3): rebase


def test_3_rebase_reapplies_a_stable_conflict_after_an_unrelated_commit(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])

    # The head moves for an unrelated reason before the review gets around to applying.
    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    client.post(
        f"/api/v1/projects/{project['id']}/context/ops",
        json={
            "base_version": context["meta"]["version"],
            "ops": [
                {
                    "op": "add_item",
                    "section": "tasks",
                    "fields": {"title": "Unrelated", "status": "pending"},
                }
            ],
        },
        headers={"Origin": WEB},
    )  # fmt: skip

    response = apply(client, project["id"], proposal)
    assert response.status_code == 200, response.text
    conflicts = client.get(f"/api/v1/projects/{project['id']}/conflicts?status=unresolved").json()
    assert len(conflicts) == 1


def test_3_rebase_returns_proposal_stale_when_the_conflict_no_longer_matches(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)
    seed_active_decision(client, project["id"])
    proposal = import_conflicting_decision(client, project["id"])

    # The active decision is directly edited to the *same* value the incoming candidate proposes:
    # a fresh merge() now classifies the stored candidate as SKIP `DECISION_DUPLICATE`, not
    # CONFLICT — the class changed, so re-applying the old (now-wrong) classification is refused.
    context = client.get(f"/api/v1/projects/{project['id']}/context").json()
    (decision,) = context["content"]["decisions"]
    client.post(
        f"/api/v1/projects/{project['id']}/context/ops",
        json={
            "base_version": context["meta"]["version"],
            "ops": [
                {
                    "op": "update_item_fields", "section": "decisions", "id": decision["id"],
                    "fields": {"value_norm": "mongodb"},
                }
            ],
        },
        headers={"Origin": WEB},
    )  # fmt: skip

    (conflict_change,) = [c for c in proposal["changes"] if c["cls"] == "CONFLICT"]
    response = apply(
        client, project["id"], proposal,
        conflict_choices={conflict_change["id"]: {"choice": "accept_incoming"}},
    )  # fmt: skip
    assert response.status_code == 409, response.text
    assert envelope(response)["code"] == "PROPOSAL_STALE"

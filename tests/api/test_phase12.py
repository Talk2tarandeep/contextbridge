"""Phase 12 acceptance (PLAN §19): budget packing, the quality endpoint, and validation checks
that now reflect real conflicts and Git state, through the real HTTP stack.
"""

import json
import subprocess
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.package import ContextPackage
from tests.api.conftest import WEB, sign_in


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


# ------------------------------------------------------------------ acceptance (1) + (2): budgets


def _seed_many_pending_tasks(client: TestClient, project_id: str, n: int) -> dict[str, Any]:
    ops: list[dict[str, Any]] = [
        {
            "op": "add_item",
            "section": "tasks",
            "fields": {"title": "The mandatory active task", "status": "active"},
        }
    ]
    ops += [
        {
            "op": "add_item",
            "section": "tasks",
            "fields": {
                "title": f"Pending task {i} with a moderately long descriptive title",
                "status": "pending",
            },
        }
        for i in range(n)
    ]
    response = commit_ops(client, project_id, 1, ops)
    assert response.status_code == 200, response.text
    context = client.get(f"/api/v1/projects/{project_id}/context").json()
    (active_task,) = [t for t in context["content"]["tasks"] if t["status"] == "active"]
    return active_task


def test_1_budgets_of_2k_4k_8k_keep_mandatory_items_and_fit_within_tolerance(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, goal="Ship a secure MVP of SentinelPay.")
    pid = project["id"]
    active_task = _seed_many_pending_tasks(client, pid, 180)

    for budget in (2000, 4000, 8000):
        created = client.post(
            f"/api/v1/projects/{pid}/handoffs",
            json={"target": "claude", "budget_tokens": budget, "override_warnings": True},
            headers={"Origin": WEB},
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["output_token_estimate"]["value"] <= budget * 1.05

        downloaded = client.get(
            f"/api/v1/projects/{pid}/handoffs/{body['id']}/download?format=json"
        )
        package = ContextPackage.model_validate(json.loads(downloaded.text))
        assert package.handoff is not None
        assert active_task["id"] in package.handoff.included_item_ids
        assert sum(package.handoff.omitted.values()) >= 0  # always counted, even when zero


def test_2_a_budget_below_the_mandatory_size_reports_the_required_size(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, goal="Ship a secure MVP of SentinelPay.")
    pid = project["id"]
    _seed_many_pending_tasks(client, pid, 5)

    result = client.post(
        f"/api/v1/projects/{pid}/handoffs/validate",
        json={"target": "claude", "budget_tokens": 1},
        headers={"Origin": WEB},
    ).json()
    check = next(c for c in result["checks"] if c["id"] == "BUDGET_FITS_MANDATORY")
    assert not check["passed"]
    assert result["minimum_budget_tokens"] is not None
    assert str(result["minimum_budget_tokens"]) in check["message"]

    response = client.post(
        f"/api/v1/projects/{pid}/handoffs",
        json={"target": "claude", "budget_tokens": 1, "override_warnings": True},
        headers={"Origin": WEB},
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "HANDOFF_BUDGET_TOO_SMALL"


# ------------------------------------------------------------------ acceptance (3): quality score


def test_3_quality_endpoint_returns_a_live_report_with_reasons(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client)  # no goal, no tasks: guaranteed low scores
    pid = project["id"]

    report = client.get(f"/api/v1/projects/{pid}/quality").json()
    assert 0 <= report["score"] <= 100
    assert report["score"] == report["content_score"]  # no repo linked
    goal_dim = next(d for d in report["dimensions"] if d["name"] == "goal_clarity")
    assert goal_dim["score"] == 0
    assert "No goal is set." in goal_dim["reasons"]


def test_3_quality_improves_as_the_project_fills_in(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, goal="Ship a secure MVP of SentinelPay for our customers.")
    pid = project["id"]
    before = client.get(f"/api/v1/projects/{pid}/quality").json()["score"]

    commit_ops(
        client,
        pid,
        1,
        [
            {
                "op": "add_item",
                "section": "decisions",
                "fields": {
                    "key": "database.primary",
                    "decision": "Use PostgreSQL",
                    "reason": "ACID",
                    "alternatives": ["MongoDB"],
                },
            },
            {
                "op": "add_item",
                "section": "tasks",
                "fields": {
                    "title": "Implement JWT auth",
                    "status": "active",
                    "related_files": ["apps/api/auth.py"],
                },
            },
        ],
    )
    after = client.get(f"/api/v1/projects/{pid}/quality").json()["score"]
    assert after > before


# ------------------------------------------------------------------ acceptance: conflicts + Git
# feed real validation checks (GIT_SYNCED, GIT_FINDINGS, NO_UNRESOLVED_CONFLICTS)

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


def wait_for_job(client: TestClient, job_id: str, *, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    job: dict[str, Any] = client.get(f"/api/v1/jobs/{job_id}").json()
    while job["status"] in ("queued", "running") and time.monotonic() < deadline:
        time.sleep(0.05)
        job = client.get(f"/api/v1/jobs/{job_id}").json()
    return job


def import_and_apply(client: TestClient, project_id: str, raw_text: str, **body: Any) -> Any:
    started = client.post(
        f"/api/v1/projects/{project_id}/imports", json={"raw_text": raw_text},
        headers={"Origin": WEB},
    )  # fmt: skip
    assert started.status_code == 201, started.text
    job = wait_for_job(client, started.json()["job_id"])
    assert job["status"] == "succeeded", job
    proposal = client.get(f"/api/v1/projects/{project_id}/proposals/{job['result_ref']}").json()
    auto_ids = [c["id"] for c in proposal["changes"] if c["cls"] == "AUTO"]
    return client.post(
        f"/api/v1/projects/{project_id}/proposals/{proposal['id']}/apply",
        json={"selected_change_ids": auto_ids, **body},
        headers={"Origin": WEB},
    )


def test_validate_reports_a_real_unresolved_conflict(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    project = create_project(client, goal="Ship a secure MVP of SentinelPay.")
    pid = project["id"]
    applied = import_and_apply(client, pid, DECISION_TEXT)
    assert applied.status_code == 200, applied.text

    proposal = client.post(
        f"/api/v1/projects/{pid}/imports", json={"raw_text": CONFLICTING_TEXT},
        headers={"Origin": WEB},
    ).json()  # fmt: skip
    job = wait_for_job(client, proposal["job_id"])
    conflicting_proposal = client.get(
        f"/api/v1/projects/{pid}/proposals/{job['result_ref']}"
    ).json()
    applied2 = client.post(
        f"/api/v1/projects/{pid}/proposals/{conflicting_proposal['id']}/apply",
        json={"selected_change_ids": []},
        headers={"Origin": WEB},
    )
    assert applied2.status_code == 200, applied2.text

    result = client.post(
        f"/api/v1/projects/{pid}/handoffs/validate",
        json={"target": "claude"},
        headers={"Origin": WEB},
    ).json()
    check = next(c for c in result["checks"] if c["id"] == "NO_UNRESOLVED_CONFLICTS")
    assert not check["passed"]
    assert "1" in check["message"]


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo)
    _git("config", "user.email", "t@t.com", cwd=repo)
    _git("config", "user.name", "t", cwd=repo)
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "init", cwd=repo)
    return repo


def test_validate_reports_git_sync_and_finding_checks(
    client: TestClient, bridge: LocalContextBridge, tmp_path: Path
) -> None:
    sign_in(client, bridge)
    repo = _init_repo(tmp_path)
    project = create_project(client, goal="Ship a secure MVP.", repo_path=str(repo))
    pid = project["id"]

    unsynced = client.post(
        f"/api/v1/projects/{pid}/handoffs/validate",
        json={"target": "claude"},
        headers={"Origin": WEB},
    ).json()
    synced_check = next(c for c in unsynced["checks"] if c["id"] == "GIT_SYNCED")
    assert not synced_check["passed"]
    assert all(c["id"] != "GIT_FINDINGS" for c in unsynced["checks"])

    synced = client.post(f"/api/v1/projects/{pid}/git/sync", headers={"Origin": WEB})
    assert synced.status_code == 200, synced.text

    result = client.post(
        f"/api/v1/projects/{pid}/handoffs/validate",
        json={"target": "claude"},
        headers={"Origin": WEB},
    ).json()
    synced_check = next(c for c in result["checks"] if c["id"] == "GIT_SYNCED")
    assert synced_check["passed"]
    assert any(c["id"] == "GIT_FINDINGS" for c in result["checks"])

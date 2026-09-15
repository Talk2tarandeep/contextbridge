"""PLAN §19 Phase 19 acceptance (1): the same test body, run once against ``LocalContextBridge``
and once against ``RemoteContextBridge`` (``contract_bridge`` in ``conftest.py`` parametrizes
over both) — a real behavioral difference between the two fails whichever assertion depends on it,
for whichever backend produced the wrong answer, rather than only ever being exercised on one.
"""

import subprocess
from pathlib import Path

from contextbridge_core.schema.imports import ApplyProposalRequest
from contextbridge_core.schema.ops import AddItem
from contextbridge_core.schema.primitives import AgentKind
from contextbridge_core.schema.project import ProjectCreateRequest
from contextbridge_core.schema.sessions import SessionCreateRequest, SessionUpdateRequest
from tests.contract.conftest import ContractBridge


def _create_project(cb: ContractBridge, **overrides: object) -> str:
    body: dict[str, object] = {"name": "Contract Co", "slug": "contract-co", **overrides}
    project = cb.port.create_project(cb.actor, ProjectCreateRequest.model_validate(body))
    return project.id


def test_health(contract_bridge: ContractBridge) -> None:
    status = contract_bridge.port.health()
    assert status.status == "ok"
    assert status.mode in ("local", "cloud")


def test_create_get_list_and_resolve_project(contract_bridge: ContractBridge) -> None:
    cb = contract_bridge
    project_id = _create_project(cb)

    fetched = cb.port.get_project(cb.actor, project_id)
    assert fetched.id == project_id
    assert fetched.name == "Contract Co"
    assert fetched.slug == "contract-co"
    assert fetched.head_number == 1

    listed = cb.port.list_projects(cb.actor)
    assert any(p.id == project_id for p in listed)

    assert cb.port.resolve_project_by_slug("contract-co") == project_id
    assert cb.port.resolve_project_by_slug("no-such-slug") is None


def test_commit_read_diff_and_restore(contract_bridge: ContractBridge) -> None:
    cb = contract_bridge
    project_id = _create_project(cb)

    result = cb.port.commit_context(
        cb.actor, project_id, base_version=1,
        ops=[AddItem(section="tasks", fields={"title": "Ship it", "status": "pending"})],
    )  # fmt: skip
    assert result.version == 2

    context = cb.port.get_context(cb.actor, project_id)
    assert context.meta.version == 2
    (task,) = context.content.tasks
    assert task.title == "Ship it"

    versions = cb.port.list_versions(cb.actor, project_id)
    assert [v.version for v in versions] == [1, 2]

    snapshot = cb.port.get_version(cb.actor, project_id, 2)
    assert snapshot.meta.version == 2

    diff = cb.port.diff_versions(cb.actor, project_id, 1, 2)
    assert diff.from_version == 1
    assert diff.to_version == 2

    changes = cb.port.changes_since(cb.actor, project_id, since_version=1)
    assert changes.to_version == 2

    restored = cb.port.restore(cb.actor, project_id, 1)
    assert restored.version == 3
    restored_context = cb.port.get_context(cb.actor, project_id)
    assert restored_context.content.tasks == []


def test_sessions(contract_bridge: ContractBridge) -> None:
    cb = contract_bridge
    project_id = _create_project(cb)

    agent: AgentKind = "claude"
    session = cb.port.create_session(
        cb.actor, project_id, SessionCreateRequest(agent=agent, label="Architecture")
    )
    assert session.label == "Architecture"
    assert session.agent == "claude"

    updated = cb.port.update_session(
        cb.actor, project_id, session.id, SessionUpdateRequest(label="Architecture v2")
    )
    assert updated.label == "Architecture v2"

    sessions = cb.port.list_sessions(cb.actor, project_id)
    assert [s.id for s in sessions] == [session.id]


def test_import_and_apply_proposal(contract_bridge: ContractBridge) -> None:
    cb = contract_bridge
    project_id = _create_project(cb)

    from contextbridge_core.schema.imports import ImportCreateRequest

    raw_text = "## Tasks\n- [pending] Write the contract tests\n"
    started = cb.port.start_import(
        cb.actor, project_id, ImportCreateRequest(raw_text=raw_text, source_kind="paste")
    )
    cb.port.run_import_job(started.import_id, started.job_id, raw_text)

    imported = cb.port.get_import(cb.actor, project_id, started.import_id)
    assert imported.status == "proposed"
    assert imported.proposal_id is not None

    imports = cb.port.list_imports(cb.actor, project_id)
    assert [i.id for i in imports] == [started.import_id]

    proposal = cb.port.get_proposal(cb.actor, project_id, imported.proposal_id)
    auto_ids = [c.id for c in proposal.changes if c.cls == "AUTO"]
    assert auto_ids

    applied = cb.port.apply_proposal(
        cb.actor, project_id, imported.proposal_id,
        ApplyProposalRequest(selected_change_ids=auto_ids),
    )  # fmt: skip
    assert applied.version == 2

    context = cb.port.get_context(cb.actor, project_id)
    assert any(t.title == "Write the contract tests" for t in context.content.tasks)


def test_handoff_validate_create_list_get_and_export(contract_bridge: ContractBridge) -> None:
    cb = contract_bridge
    project_id = _create_project(cb)
    cb.port.commit_context(
        cb.actor, project_id, base_version=1,
        ops=[AddItem(section="tasks", fields={"title": "Ship it", "status": "pending"})],
    )  # fmt: skip

    from contextbridge_core.schema.handoff import HandoffCreateRequest, HandoffValidateRequest

    validation = cb.port.validate_handoff(
        cb.actor, project_id, HandoffValidateRequest(target="claude")
    )
    assert isinstance(validation.ok, bool)

    detail = cb.port.create_handoff(
        cb.actor, project_id, HandoffCreateRequest(target="claude", override_warnings=True)
    )
    assert "Ship it" in detail.content_markdown

    fetched = cb.port.get_handoff(cb.actor, project_id, detail.id)
    assert fetched.id == detail.id

    listed = cb.port.list_handoffs(cb.actor, project_id)
    assert [h.id for h in listed] == [detail.id]

    package = cb.port.export(cb.actor, project_id)
    assert package.meta.project_id == project_id


def test_import_package_restores_content_into_a_different_project(
    contract_bridge: ContractBridge,
) -> None:
    cb = contract_bridge
    source_id = _create_project(cb, slug="pkg-source")
    cb.port.commit_context(
        cb.actor, source_id, base_version=1,
        ops=[AddItem(section="tasks", fields={"title": "Restore me", "status": "active"})],
    )  # fmt: skip
    package = cb.port.export(cb.actor, source_id)

    dest_id = _create_project(cb, slug="pkg-dest")
    proposal = cb.port.import_package(cb.actor, dest_id, package.model_dump_json())
    assert proposal.status == "pending"
    auto_ids = [c.id for c in proposal.changes if c.cls == "AUTO"]
    assert auto_ids

    applied = cb.port.apply_proposal(
        cb.actor, dest_id, proposal.id, ApplyProposalRequest(selected_change_ids=auto_ids)
    )
    assert applied.version == 2
    dest_context = cb.port.get_context(cb.actor, dest_id)
    assert any(t.title == "Restore me" for t in dest_context.content.tasks)


def test_conflicts_list_is_empty_for_a_fresh_project(contract_bridge: ContractBridge) -> None:
    cb = contract_bridge
    project_id = _create_project(cb)
    assert cb.port.list_conflicts(cb.actor, project_id, status=None) == []


def test_git_sync_reads_the_same_repo_facts(
    contract_bridge: ContractBridge, tmp_path: Path
) -> None:
    """Local mode's server-side ``sync`` and Remote mode's local-collect-then-upload both end up
    running `git` against the *same* directory here (there's no second machine in a test process)
    — so beyond the deliberately different ``origin`` tag (PLAN §11.2), the facts they report
    about one real repo must agree."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "f.txt").write_text("1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    cb = contract_bridge
    project_id = _create_project(cb, repo_path=str(repo))

    state = cb.port.sync_git(cb.actor, project_id)
    assert state.branch == "main"
    assert state.head_sha is not None
    assert state.counts.unstaged == 0
    expected_origin = "server" if cb.label == "local" else "cli_upload"
    assert state.origin == expected_origin

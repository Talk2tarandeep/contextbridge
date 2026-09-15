"""``ImportService.import_package`` (PLAN §7.7): restoring/migrating a project from a
``.contextbridge.json`` export - untrusted input, same candidate scan and §9 merge classifier as
any other import, ending in a proposal rather than a direct write.
"""

import pytest

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.imports import MAX_PACKAGE_BYTES, ApplyProposalRequest
from contextbridge_core.schema.ops import AddItem
from contextbridge_core.schema.project import ProjectCreateRequest


def owner_actor(bridge: LocalContextBridge) -> Actor:
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)


def _add_task(bridge: LocalContextBridge, actor: Actor, project_id: str, title: str) -> None:
    ctx = bridge.get_context(actor, project_id)
    bridge.commit_context(
        actor, project_id, base_version=ctx.meta.version,
        ops=[AddItem(section="tasks", fields={"title": title, "status": "active"})],
    )  # fmt: skip


def test_importing_a_package_into_a_fresh_project_is_all_auto(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    source = bridge.create_project(actor, ProjectCreateRequest(name="Source", slug="source"))
    _add_task(bridge, actor, source.id, "Set up CI")
    package = bridge.export(actor, source.id)

    dest = bridge.create_project(actor, ProjectCreateRequest(name="Dest", slug="dest"))
    proposal = bridge.import_package(actor, dest.id, package.model_dump_json())

    assert proposal.status == "pending"
    assert proposal.counts.auto == 1
    assert proposal.counts.conflict == 0
    auto_ids = [c.id for c in proposal.changes if c.cls == "AUTO"]
    result = bridge.apply_proposal(
        actor, dest.id, proposal.id, ApplyProposalRequest(selected_change_ids=auto_ids)
    )
    assert result.version == 2
    ctx = bridge.get_context(actor, dest.id)
    assert [t.title for t in ctx.content.tasks] == ["Set up CI"]


def test_importing_a_package_back_into_its_own_project_is_all_skip(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj-p"))
    _add_task(bridge, actor, project.id, "Design the schema")
    package = bridge.export(actor, project.id)

    proposal = bridge.import_package(actor, project.id, package.model_dump_json())
    assert proposal.counts.auto == 0
    assert proposal.counts.skipped == 1
    assert proposal.counts.conflict == 0


def test_importing_a_package_with_a_contradicting_decision_is_a_conflict(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    source = bridge.create_project(actor, ProjectCreateRequest(name="Source", slug="source"))
    ctx = bridge.get_context(actor, source.id)
    bridge.commit_context(
        actor,
        source.id,
        base_version=ctx.meta.version,
        ops=[
            AddItem(
                section="decisions",
                fields={
                    "key": "db.primary",
                    "decision": "Use PostgreSQL",
                    "value_norm": "postgresql",
                },
            )
        ],
    )
    package = bridge.export(actor, source.id)

    dest = bridge.create_project(actor, ProjectCreateRequest(name="Dest", slug="dest"))
    dest_ctx = bridge.get_context(actor, dest.id)
    bridge.commit_context(
        actor, dest.id, base_version=dest_ctx.meta.version,
        ops=[
            AddItem(
                section="decisions",
                fields={"key": "db.primary", "decision": "Use SQLite", "value_norm": "sqlite"},
            )
        ],
    )  # fmt: skip

    proposal = bridge.import_package(actor, dest.id, package.model_dump_json())
    assert proposal.counts.conflict == 1
    (change,) = [c for c in proposal.changes if c.cls == "CONFLICT"]
    assert change.section == "decisions"


def test_importing_a_corrupted_package_is_rejected(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj-p"))
    package = bridge.export(actor, project.id)
    raw = package.model_dump_json().replace(package.integrity.content_hash, "0" * 64)

    with pytest.raises(ContextBridgeError) as exc_info:
        bridge.import_package(actor, project.id, raw)
    assert exc_info.value.code == ErrorCode.VALIDATION_ERROR


def test_an_oversize_package_is_rejected_before_parsing(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj-p"))

    with pytest.raises(ContextBridgeError) as exc_info:
        bridge.import_package(actor, project.id, "x" * (MAX_PACKAGE_BYTES + 1))
    assert exc_info.value.code == ErrorCode.VALIDATION_ERROR

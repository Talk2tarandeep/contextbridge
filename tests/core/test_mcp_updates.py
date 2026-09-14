"""Phase 13 acceptance (2) (PLAN §19): the MCP ``update_context``/``save_context`` write path —
typed agent changes classified through the ordinary §9 ``merge``, auto-applying only clean
``AUTO``-class changes, and only when the project has opted into ``mcp_auto_apply``.
"""

import pytest

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.imports import ImportCreateRequest
from contextbridge_core.schema.mcp import AddTask, AgentUpdateRequest, SetTaskStatus
from contextbridge_core.schema.ops import AddItem, SetDocument, SetItemStatus
from contextbridge_core.schema.project import ProjectCreateRequest


def owner_actor(bridge: LocalContextBridge) -> Actor:
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)


def seed_done_task(bridge: LocalContextBridge, actor: Actor, project_id: str, title: str) -> str:
    ctx = bridge.get_context(actor, project_id)
    commit = bridge.commit_context(
        actor,
        project_id,
        base_version=ctx.meta.version,
        ops=[AddItem(section="tasks", fields={"title": title, "status": "active"})],
    )
    added = bridge.get_context(actor, project_id)
    (task,) = [t for t in added.content.tasks if t.title == title]
    bridge.commit_context(
        actor,
        project_id,
        base_version=commit.version,
        ops=[SetItemStatus(section="tasks", id=task.id, status="done", extra={})],
    )
    return task.id


def test_auto_apply_off_by_default_leaves_a_clean_addition_pending(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    ctx = bridge.get_context(actor, project.id)

    result = bridge.update_context_from_agent(
        actor, project.id,
        AgentUpdateRequest(
            base_version=ctx.meta.version,
            changes=[AddTask(title="Implement billing", status="active")],
        ),
    )  # fmt: skip
    assert result.auto_applied == 0
    assert result.new_version is None
    proposal = bridge.get_proposal(actor, project.id, result.proposal_id)
    assert proposal.status == "pending"


def test_a_clean_addition_auto_applies_once_the_project_opts_in(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    bridge.set_mcp_auto_apply(actor, project.id, True)
    ctx = bridge.get_context(actor, project.id)

    result = bridge.update_context_from_agent(
        actor, project.id,
        AgentUpdateRequest(
            base_version=ctx.meta.version,
            changes=[AddTask(title="Implement billing", status="active")],
        ),
    )  # fmt: skip
    assert result.auto_applied == 1
    assert result.pending_review == 0
    assert result.conflicts == 0
    assert result.new_version == ctx.meta.version + 1

    after = bridge.get_context(actor, project.id)
    (task,) = after.content.tasks
    assert task.title == "Implement billing"
    proposal = bridge.get_proposal(actor, project.id, result.proposal_id)
    assert proposal.status in ("applied", "partially_applied")


def test_reopening_a_done_task_never_auto_applies_and_stays_pending(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    bridge.set_mcp_auto_apply(actor, project.id, True)
    seed_done_task(bridge, actor, project.id, "Ship auth")
    ctx = bridge.get_context(actor, project.id)

    result = bridge.update_context_from_agent(
        actor, project.id,
        AgentUpdateRequest(
            base_version=ctx.meta.version,
            changes=[SetTaskStatus(task_title="Ship auth", status="active")],
        ),
    )  # fmt: skip
    assert result.auto_applied == 0
    assert result.new_version is None
    assert result.conflicts + result.pending_review == 1

    proposal = bridge.get_proposal(actor, project.id, result.proposal_id)
    assert proposal.status == "pending"
    after = bridge.get_context(actor, project.id)
    (task,) = after.content.tasks
    assert task.status == "done"  # never silently reopened


def test_reopened_flag_downgrades_to_review_and_still_needs_a_human(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    bridge.set_mcp_auto_apply(actor, project.id, True)
    seed_done_task(bridge, actor, project.id, "Ship auth")
    ctx = bridge.get_context(actor, project.id)

    result = bridge.update_context_from_agent(
        actor, project.id,
        AgentUpdateRequest(
            base_version=ctx.meta.version,
            changes=[SetTaskStatus(task_title="Ship auth", status="active", reopened=True)],
        ),
    )  # fmt: skip
    assert result.auto_applied == 0
    assert result.pending_review == 1
    assert result.conflicts == 0


def test_a_stale_base_version_is_rejected(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    ctx = bridge.get_context(actor, project.id)
    bridge.commit_context(
        actor, project.id, base_version=ctx.meta.version,
        ops=[SetDocument(field="goal", value={"text": "Ship it"})],
    )  # fmt: skip

    with pytest.raises(ContextBridgeError) as error:
        bridge.update_context_from_agent(
            actor, project.id,
            AgentUpdateRequest(
                base_version=ctx.meta.version,  # stale: a commit landed since
                changes=[AddTask(title="Task", status="pending")],
            ),
        )  # fmt: skip
    assert error.value.code is ErrorCode.VERSION_CONFLICT


def test_only_a_project_owner_can_toggle_mcp_auto_apply(bridge: LocalContextBridge) -> None:
    owner = owner_actor(bridge)
    project = bridge.create_project(owner, ProjectCreateRequest(name="P", slug="proj"))
    dev = bridge.create_user(
        email="dev@example.com", password="correct horse battery staple", display_name="Dev"
    )
    bridge.memberships.set_role(project.id, dev.id, "editor")
    editor = Actor(kind="user", user_id=dev.id)

    with pytest.raises(ContextBridgeError) as error:
        bridge.set_mcp_auto_apply(editor, project.id, True)
    assert error.value.code is ErrorCode.PERMISSION_DENIED


# ------------------------------------------------------------------ security: rate limits


def test_update_context_is_rate_limited_to_60_per_hour(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    request = AgentUpdateRequest(
        base_version=999, changes=[AddTask(title="x", status="pending")]
    )  # a stale base_version fails fast, every call still counts against the limit
    for _ in range(60):
        with pytest.raises(ContextBridgeError) as error:
            bridge.update_context_from_agent(actor, project.id, request)
        assert error.value.code is ErrorCode.VERSION_CONFLICT
    with pytest.raises(ContextBridgeError) as error:
        bridge.update_context_from_agent(actor, project.id, request)
    assert error.value.code is ErrorCode.RATE_LIMITED


def test_save_context_import_is_rate_limited_to_20_per_hour(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    request = ImportCreateRequest(raw_text="hello", source_kind="mcp")
    for _ in range(20):
        bridge.start_import(actor, project.id, request)
    with pytest.raises(ContextBridgeError) as error:
        bridge.start_import(actor, project.id, request)
    assert error.value.code is ErrorCode.RATE_LIMITED


def test_rest_imports_are_never_rate_limited_by_the_mcp_policy(bridge: LocalContextBridge) -> None:
    """PLAN §15.4's 20/hour limit is scoped to ``source_kind='mcp'`` — a human using the web UI's
    import page must never be throttled by an MCP agent's own quota."""
    actor = owner_actor(bridge)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="proj"))
    request = ImportCreateRequest(raw_text="hello", source_kind="paste")
    for _ in range(25):
        bridge.start_import(actor, project.id, request)

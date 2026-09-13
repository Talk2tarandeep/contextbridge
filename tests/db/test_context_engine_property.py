"""Phase 5 acceptance (4): a property test for invariant I1 — ``serialize(head rows +
context_heads)`` must always equal ``context_versions[head_number].snapshot``'s content hash —
over 500 random op sequences, run through the real commit path against a real database.
"""

import random
from typing import Any

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.infra.db.content_store import SqlContentStore
from contextbridge_core.infra.db.repositories import ContextHeadRepository, ContextVersionRepository
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import Actor
from contextbridge_core.schema.canonical import content_hash
from contextbridge_core.schema.ops import AddItem, ArchiveItem, ContextOp, SetItemStatus
from contextbridge_core.schema.project import ProjectCreateRequest

ITERATIONS = 500
STATUSES = ("pending", "active", "blocked", "done", "dropped")


def random_op(rng: random.Random, counter: int, live_task_ids: list[str]) -> ContextOp:
    """Always a *valid* op, so every commit either succeeds or is a genuine (rare) NO_CHANGES."""
    choices = ["add_task"]
    if live_task_ids:
        choices += ["set_status", "archive"]
    action = rng.choice(choices)

    if action == "add_task":
        status = rng.choice(STATUSES)
        fields: dict[str, Any] = {"title": f"Task {counter}", "status": status}
        if status == "blocked":
            fields["blocked_reason"] = "waiting on something"
        return AddItem(section="tasks", fields=fields)

    task_id = rng.choice(live_task_ids)
    if action == "archive":
        live_task_ids.remove(task_id)
        return ArchiveItem(section="tasks", id=task_id)

    status = rng.choice(STATUSES)
    extra = {"blocked_reason": "waiting on something"} if status == "blocked" else {}
    return SetItemStatus(section="tasks", id=task_id, status=status, extra=extra)


def assert_head_matches_snapshot(bridge: LocalContextBridge, project_id: str) -> None:
    """Invariant I1: the relational head, serialized, hashes the same as the immutable snapshot
    ``context_versions`` recorded for the current ``head_number``."""
    with bridge.database.transaction() as session:
        head = ContextHeadRepository(session).get(project_id)
        assert head is not None
        live_content = SqlContentStore(session).load(project_id)
        version = ContextVersionRepository(session).get(project_id, head.head_number)
        assert version is not None

    assert content_hash(live_content) == head.content_hash == version.content_hash


def test_head_rows_always_match_the_snapshot_hash(bridge: LocalContextBridge) -> None:
    owner = bridge.ensure_local_owner()
    actor = Actor(kind="user", user_id=owner.id)
    project = bridge.create_project(actor, ProjectCreateRequest(name="Property", slug="property"))
    assert_head_matches_snapshot(bridge, project.id)

    rng = random.Random(20260913)  # fixed seed: reproducible failures
    base_version = project.head_number
    live_task_ids: list[str] = []
    applied = 0

    for counter in range(ITERATIONS):
        op = random_op(rng, counter, live_task_ids)
        try:
            result = bridge.commit_context(actor, project.id, base_version=base_version, ops=[op])
        except ContextBridgeError as error:  # a NO_CHANGES commit is valid and rare
            assert error.code is ErrorCode.NO_CHANGES, error
            continue
        base_version = result.version
        applied += 1
        if isinstance(op, AddItem):
            context = bridge.get_context(actor, project.id)
            live_task_ids[:] = [task.id for task in context.content.tasks]
        assert_head_matches_snapshot(bridge, project.id)

    assert applied > ITERATIONS * 0.9  # the generator should almost never produce a true no-op

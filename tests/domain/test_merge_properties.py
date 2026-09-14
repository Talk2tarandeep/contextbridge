"""Phase 11 acceptance (5): a property test over random (head, extraction) pairs.

``merge`` never removes or archives an item unless the change is REVIEW/CONFLICT and has been
accepted. Two things guarantee this:

1. ``ChangeOp`` (the ``ProposedChange.op`` Literal) has no archive/remove shape at all — Pydantic
   itself refuses to construct a change that tries to delete something, so that half of the
   property holds by construction, not just at runtime.
2. What *is* only checked at runtime, and is exercised here over many random cases: an AUTO
   change (applied without a human ever looking at it) never *loses* information a REVIEW would
   have been needed to approve losing — related_files only grows, a set description is never
   blanked, and `blocked_reason` only clears when the status itself leaves `blocked`.
"""

import random
from datetime import UTC, datetime

from contextbridge_core.domain.merge import MergeContext, merge, to_context_op
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.extraction import (
    CandidateTask,
    Evidence,
    EvidencePosition,
    ExtractionResult,
)
from contextbridge_core.schema.ops import AddItem, ArchiveItem, SupersedeDecision, UpdateItemFields

ITERATIONS = 200
STATUSES = ("pending", "active", "blocked", "done", "dropped")
NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def _ev(rng: random.Random) -> Evidence:
    return Evidence(quote="evidence", position=EvidencePosition(chunk=0, order=rng.randint(0, 9)))


def _grow_random_task_head(rng: random.Random, n_tasks: int) -> ContextContent:
    content = ContextContent()
    version = 2
    for i in range(n_tasks):
        status = rng.choice(STATUSES)
        fields = {"title": f"Task {i}", "status": status}
        if status == "blocked":
            fields["blocked_reason"] = "waiting on something"
        if rng.random() < 0.5:
            fields["related_files"] = [f"file_{i}.py"]
        if rng.random() < 0.5:
            fields["description"] = f"Description for task {i}"
        ctx = OpContext(version=version, now=NOW, source_kind="manual")
        content = apply_ops(content, [AddItem(section="tasks", fields=fields)], ctx)
        version += 1
    return content


def _random_task_extraction(rng: random.Random, head: ContextContent) -> ExtractionResult:
    candidates = []
    for i in range(rng.randint(1, 5)):
        if head.tasks and rng.random() < 0.6:
            # Touch an existing task: same title, a random (possibly identical) status.
            existing = rng.choice(head.tasks)
            title = existing.title
        else:
            title = f"New task {i}-{rng.randint(0, 999)}"
        status = rng.choice(STATUSES)
        related_files = [f"extra_{i}.py"] if rng.random() < 0.5 else []
        candidates.append(
            CandidateTask(
                title=title, status=status, related_files=related_files, evidence=_ev(rng)
            )
        )
    return ExtractionResult(tasks=candidates)


def test_auto_task_changes_never_lose_existing_information() -> None:
    rng = random.Random(20260913)
    for _ in range(ITERATIONS):
        head = _grow_random_task_head(rng, rng.randint(0, 6))
        ext = _random_task_extraction(rng, head)
        changes = merge(head, ext, MergeContext())
        tasks_by_id = {task.id: task for task in head.tasks}

        for change in changes:
            # (1) The type system's own guarantee: no op shape in this vocabulary can remove
            # anything. Belt-and-braces check that conversion never invents one either.
            op = to_context_op(change)
            assert not isinstance(op, ArchiveItem)

            if change.section != "tasks" or change.cls != "AUTO" or change.target_id is None:
                continue
            existing = tasks_by_id[change.target_id]
            after = change.after

            # related_files only grows for an AUTO change.
            assert set(existing.related_files) <= set(after["related_files"])
            # a description that was already set is never blanked out by an AUTO change.
            if existing.description:
                assert after["description"]
            # blocked_reason only clears when the status itself is leaving "blocked" — while
            # staying blocked, the reason is never silently dropped.
            if existing.status == "blocked" and after["status"] == "blocked":
                assert after["blocked_reason"]


def test_no_change_class_ever_produces_an_archive_or_unarchive_op() -> None:
    """The type-system guarantee from this module's docstring, made explicit: every op shape
    ``to_context_op`` can ever return is additive or in-place, for every class, not just AUTO."""
    rng = random.Random(1)
    for _ in range(ITERATIONS):
        head = _grow_random_task_head(rng, rng.randint(0, 6))
        ext = _random_task_extraction(rng, head)
        for change in merge(head, ext, MergeContext()):
            op = to_context_op(change)
            assert isinstance(op, AddItem | UpdateItemFields | SupersedeDecision)
            assert op.op not in ("archive_item", "unarchive_item")

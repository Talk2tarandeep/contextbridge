"""``GitSnapshotRepository``: ordering and the 50-snapshot retention rule (PLAN §6.7)."""

from datetime import UTC, datetime

from contextbridge_core.ids import new_id
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.models import GitSnapshot
from contextbridge_core.infra.db.repositories import GitSnapshotRepository
from tests.db.factories import insert, seed_project

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def _snapshot(project_id: str, **overrides: object) -> GitSnapshot:
    fields: dict[str, object] = dict(
        id=new_id("gsn"),
        project_id=project_id,
        origin="server",
        branch="main",
        is_detached=False,
        head_sha=None,
        head_subject=None,
        upstream=None,
        ahead=None,
        behind=None,
        files=[],
        recent_commits=[],
        diff_stat={"files": 0, "insertions": 0, "deletions": 0},
        findings=[],
        truncated=False,
        context_version_at_sync=1,
        taken_at=NOW,
        created_by_user_id=None,
    )
    fields.update(overrides)
    return GitSnapshot(**fields)  # type: ignore[arg-type]


def test_get_latest_returns_the_most_recently_created_snapshot(database: Database) -> None:
    _, project_id = seed_project(database)
    older = _snapshot(project_id)
    insert(database, older)
    newer = _snapshot(project_id)
    insert(database, newer)

    with database.transaction() as session:
        latest = GitSnapshotRepository(session).get_latest(project_id)

    assert latest is not None
    assert latest.id == newer.id


def test_get_latest_is_none_before_any_sync(database: Database) -> None:
    _, project_id = seed_project(database)

    with database.transaction() as session:
        latest = GitSnapshotRepository(session).get_latest(project_id)

    assert latest is None


def test_prune_old_keeps_only_the_newest_n(database: Database) -> None:
    _, project_id = seed_project(database)
    rows = [_snapshot(project_id) for _ in range(5)]
    insert(database, *rows)

    with database.transaction() as session:
        GitSnapshotRepository(session).prune_old(project_id, keep=2)

    with database.transaction() as session:
        remaining = GitSnapshotRepository(session).list_all(project_id)

    assert {row.id for row in remaining} == {rows[-1].id, rows[-2].id}


def test_prune_old_is_a_no_op_when_under_the_limit(database: Database) -> None:
    _, project_id = seed_project(database)
    rows = [_snapshot(project_id) for _ in range(3)]
    insert(database, *rows)

    with database.transaction() as session:
        GitSnapshotRepository(session).prune_old(project_id, keep=50)

    with database.transaction() as session:
        remaining = GitSnapshotRepository(session).list_all(project_id)

    assert len(remaining) == 3

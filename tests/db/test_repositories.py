"""Phase 4 acceptance (4) and the repository rules: project scoping, append-only history, and state
that is shared by every process using the same database."""

import inspect
from collections.abc import Callable
from typing import Any

import pytest

from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.infra.db import repositories
from contextbridge_core.infra.db.engine import Database
from contextbridge_core.infra.db.repositories import (
    AuditLogRepository,
    ContextVersionRepository,
    MembershipRepository,
    TaskRepository,
)
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.schema.auth import RequestContext
from contextbridge_core.settings import CoreSettings
from tests.db import factories as f
from tests.db.factories import NOW, insert, seed_project

# Users, sign-in links and API tokens belong to a person, not to a project.
GLOBAL_REPOSITORIES = {
    "UserRepository",
    "LoginLinkRepository",
    "ApiTokenRepository",
    "RefreshTokenRepository",
}
# Discovering which projects an owner has cannot be scoped by a project_id — that's the query.
PROJECT_ID_EXEMPT_METHODS = {"ProjectRepository.list_for_owner", "ProjectRepository.get_by_slug"}
PASSWORD = "correct horse battery staple"


def repository_classes() -> list[type[Any]]:
    return [
        cls
        for name, cls in inspect.getmembers(repositories, inspect.isclass)
        if cls.__module__ == repositories.__name__ and name.endswith("Repository")
    ]


def public_methods(cls: type[Any]) -> dict[str, Callable[..., Any]]:
    return {
        name: method
        for name, method in inspect.getmembers(cls, inspect.isfunction)
        if not name.startswith("_")
    }


# ------------------------------------------------------------------ acceptance (4)


def test_every_project_scoped_method_takes_project_id_first() -> None:
    """No repository method can look up a row by id without also being told the project."""
    checked = []
    for cls in repository_classes():
        if cls.__name__ in GLOBAL_REPOSITORIES:
            continue
        for name, method in public_methods(cls).items():
            if f"{cls.__name__}.{name}" in PROJECT_ID_EXEMPT_METHODS:
                continue
            parameters = list(inspect.signature(method).parameters)[1:]  # skip self
            assert parameters[:1] == ["project_id"], (
                f"{cls.__name__}.{name}({', '.join(parameters)}) must take project_id first"
            )
            checked.append(f"{cls.__name__}.{name}")
    assert len(checked) >= 30, checked  # the rule is not vacuous


def test_global_repositories_take_no_project_or_row_ids() -> None:
    for cls in repository_classes():
        if cls.__name__ not in GLOBAL_REPOSITORIES:
            continue
        for name, method in public_methods(cls).items():
            parameters = set(inspect.signature(method).parameters)
            assert not parameters & {"project_id", "row_id"}, f"{cls.__name__}.{name}"


def test_history_and_audit_repositories_are_append_only() -> None:
    """Invariant I6, and context items are archived rather than deleted (§6.1)."""
    assert set(public_methods(ContextVersionRepository)) == {"add", "get", "list_all"}
    assert set(public_methods(AuditLogRepository)) == {"append", "list_for_project"}
    assert not set(public_methods(TaskRepository)) & {"delete", "remove", "update"}


# ------------------------------------------------------------------ scoping in practice


def test_lookups_by_id_never_cross_projects(database: Database) -> None:
    _, project_a = seed_project(database)
    _, project_b = seed_project(database)
    task = f.task(project_a)
    archived = f.task(project_a, archived_at=NOW, archived_in_version=1)
    insert(database, task, archived)

    with database.transaction() as session:
        tasks = TaskRepository(session)
        assert tasks.get(project_b, task.id) is None  # right id, wrong project: nothing
        found = tasks.get(project_a, task.id)
        assert found is not None and found.id == task.id
        assert [row.id for row in tasks.list_active(project_a)] == [task.id]
        assert {row.id for row in tasks.list_all(project_a)} == {task.id, archived.id}
        assert tasks.list_all(project_b) == []


def test_adding_a_row_under_another_project_is_refused(database: Database) -> None:
    _, project_a = seed_project(database)
    _, project_b = seed_project(database)
    with database.transaction() as session:
        with pytest.raises(ValueError, match="different project"):
            TaskRepository(session).add(project_b, f.task(project_a))
        with pytest.raises(ValueError, match="different project"):
            AuditLogRepository(session).append(project_b, f.audit(project_a))


def test_versions_audit_and_memberships_round_trip(database: Database) -> None:
    owner_id, project_id = seed_project(database)
    with database.transaction() as session:
        versions = ContextVersionRepository(session)
        for number in (1, 2, 3):
            versions.add(project_id, f.version(project_id, number))
        AuditLogRepository(session).append(project_id, f.audit(project_id))
        MembershipRepository(session).set_role(project_id, owner_id, "editor", NOW)

    with database.transaction() as session:
        versions = ContextVersionRepository(session)
        assert [row.number for row in versions.list_all(project_id)] == [1, 2, 3]
        second = versions.get(project_id, 2)
        assert second is not None and second.parent_number == 1
        assert len(AuditLogRepository(session).list_for_project(project_id)) == 1
        memberships = MembershipRepository(session)
        assert memberships.role_of(project_id, owner_id) == "editor"
        assert memberships.role_of(project_id, f.user().id) is None


# ------------------------------------------------------------------ shared state


def test_state_is_shared_by_every_process_on_one_database(core_settings: CoreSettings) -> None:
    """What `manage login-link` relies on: one process issues a link, another accepts it, and
    everything survives a restart."""
    ctx = RequestContext(request_id="req_test")
    first, second = LocalContextBridge(core_settings), LocalContextBridge(core_settings)
    try:
        assert first.ensure_local_owner().id == second.ensure_local_owner().id
        code = first.issue_login_link().code
        assert second.exchange_login_code(code, ctx).user.is_local_owner
        with pytest.raises(ContextBridgeError):
            first.exchange_login_code(code, ctx)  # single use, across processes
        first.create_user(email="dev@example.com", password=PASSWORD, display_name="Dev")
    finally:
        first.close()
        second.close()

    restarted = LocalContextBridge(core_settings)
    try:
        session = restarted.login_with_password("dev@example.com", PASSWORD, ctx)
        assert session.user.email == "dev@example.com"
    finally:
        restarted.close()


def test_racing_processes_end_up_with_one_local_owner(
    core_settings: CoreSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    winner, loser = LocalContextBridge(core_settings), LocalContextBridge(core_settings)
    try:
        owner = winner.ensure_local_owner()
        store = loser.auth._users
        real_lookup = store.get_local_owner
        calls = {"count": 0}

        def lookup_that_misses_once() -> Any:
            calls["count"] += 1
            return None if calls["count"] == 1 else real_lookup()

        # The loser looks before the winner has committed, so its own insert then fails...
        monkeypatch.setattr(store, "get_local_owner", lookup_that_misses_once)
        # ...and it adopts the owner the database kept.
        assert loser.ensure_local_owner().id == owner.id
    finally:
        winner.close()
        loser.close()

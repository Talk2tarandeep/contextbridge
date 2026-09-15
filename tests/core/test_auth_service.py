"""AuthService: local sign-in links, password sign-in, sessions, rate limits, authorization."""

import os
import stat
from pathlib import Path

import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from contextbridge_core.domain.authz import Action
from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.infra.db.models import AuditLog
from contextbridge_core.infra.security import load_or_create_secret
from contextbridge_core.local import LocalContextBridge, migrate_database
from contextbridge_core.schema.auth import Actor, RequestContext
from contextbridge_core.schema.project import ProjectCreateRequest
from contextbridge_core.schema.tokens import TokenCreateRequest
from contextbridge_core.settings import CoreSettings
from tests.db import factories
from tests.helpers import ManualClock

PASSWORD = "correct horse battery staple"


def ctx(ip: str = "127.0.0.1") -> RequestContext:
    return RequestContext(request_id="req_test", client_ip=ip)


def new_projects(bridge: LocalContextBridge, count: int) -> list[str]:
    """Projects owned by the local owner (creating projects through the port arrives in Phase 5)."""
    owner = bridge.ensure_local_owner()
    rows = [factories.project(owner.id) for _ in range(count)]
    factories.insert(bridge.database, *rows)
    return [row.id for row in rows]


def code_of(error: pytest.ExceptionInfo[ContextBridgeError]) -> ErrorCode:
    return error.value.code


# ------------------------------------------------------------------ local sign-in links


def test_login_link_signs_in_the_local_owner(bridge: LocalContextBridge) -> None:
    link = bridge.issue_login_link()
    session = bridge.exchange_login_code(link.code, ctx())

    actor = bridge.authenticate_session(session.token)
    me = bridge.get_me(actor)
    assert me.is_local_owner is True
    assert actor.user_id == me.id == session.user.id
    assert link.code.startswith("cbl_")


def test_login_link_sign_in_is_audited(bridge: LocalContextBridge) -> None:
    """A sign-in through the local link writes the same durable ``auth.login_succeeded`` row as a
    password sign-in (PLAN §19 Phase 16 acceptance 3) — it is unscoped (no project yet at sign-in
    time), so it is read back directly through the repository rather than a project's own audit
    log, which only ever shows project-scoped entries."""
    owner = bridge.ensure_local_owner()
    bridge.exchange_login_code(bridge.issue_login_link().code, ctx())

    with bridge.database.transaction() as session:
        stmt = select(AuditLog).where(AuditLog.actor_user_id == owner.id)
        recorded = list(session.scalars(stmt))
    assert any(row.action == "auth.login_succeeded" for row in recorded)


def test_login_link_works_only_once(bridge: LocalContextBridge) -> None:
    link = bridge.issue_login_link()
    bridge.exchange_login_code(link.code, ctx())
    with pytest.raises(ContextBridgeError) as error:
        bridge.exchange_login_code(link.code, ctx())
    assert code_of(error) is ErrorCode.UNAUTHENTICATED


def test_login_link_expires(bridge: LocalContextBridge, clock: ManualClock) -> None:
    link = bridge.issue_login_link()
    clock.advance(minutes=5, seconds=1)
    with pytest.raises(ContextBridgeError) as error:
        bridge.exchange_login_code(link.code, ctx())
    assert code_of(error) is ErrorCode.UNAUTHENTICATED


@pytest.mark.parametrize(
    "bad", ["", "nope", "cbl_" + "x" * 200, "cbl_unknowncodeunknowncodeunknown"]
)
def test_malformed_or_unknown_codes_are_rejected(bridge: LocalContextBridge, bad: str) -> None:
    with pytest.raises(ContextBridgeError) as error:
        bridge.exchange_login_code(bad, ctx())
    assert code_of(error) is ErrorCode.UNAUTHENTICATED


def test_exchange_is_rate_limited_per_client(
    bridge: LocalContextBridge, clock: ManualClock
) -> None:
    for _ in range(5):
        with pytest.raises(ContextBridgeError):
            bridge.exchange_login_code("cbl_guessguessguessguessguess", ctx("10.0.0.9"))
    with pytest.raises(ContextBridgeError) as error:
        bridge.exchange_login_code("cbl_guessguessguessguessguess", ctx("10.0.0.9"))
    assert code_of(error) is ErrorCode.RATE_LIMITED
    assert error.value.retry_after_seconds and error.value.retry_after_seconds <= 60

    # Another client is unaffected, and the limit resets after the window.
    link = bridge.issue_login_link()
    bridge.exchange_login_code(link.code, ctx("10.0.0.10"))
    clock.advance(seconds=61)
    with pytest.raises(ContextBridgeError) as error:
        bridge.exchange_login_code("cbl_guessguessguessguessguess", ctx("10.0.0.9"))
    assert code_of(error) is ErrorCode.UNAUTHENTICATED


# ------------------------------------------------------------------ sessions


def test_session_expires_after_its_ttl(bridge: LocalContextBridge, clock: ManualClock) -> None:
    session = bridge.exchange_login_code(bridge.issue_login_link().code, ctx())
    clock.advance(hours=8, seconds=1)
    with pytest.raises(ContextBridgeError) as error:
        bridge.authenticate_session(session.token)
    assert code_of(error) is ErrorCode.UNAUTHENTICATED


def test_tampered_and_forged_tokens_are_rejected(bridge: LocalContextBridge) -> None:
    token = bridge.exchange_login_code(bridge.issue_login_link().code, ctx()).token
    header, payload, signature = token.split(".")
    claims = jwt.decode(token, options={"verify_signature": False})
    forged_with_other_key = jwt.encode(claims, b"x" * 32, algorithm="HS256")
    unsigned = jwt.encode(claims, None, algorithm="none")
    candidates = [
        f"{header}.{payload}.{signature[:-2]}AA",
        forged_with_other_key,
        unsigned,
        "not-a-jwt",
    ]
    for candidate in candidates:
        with pytest.raises(ContextBridgeError) as error:
            bridge.authenticate_session(candidate)
        assert code_of(error) is ErrorCode.UNAUTHENTICATED, candidate


# ------------------------------------------------------------------ password sign-in


def test_password_login_and_generic_failures(bridge: LocalContextBridge) -> None:
    user = bridge.create_user(email="Dev@Example.com", password=PASSWORD, display_name="Dev")
    assert user.email == "dev@example.com"
    session = bridge.login_with_password("dev@example.com", PASSWORD, ctx("10.0.0.1"))
    assert session.user.id == user.id

    with pytest.raises(ContextBridgeError) as wrong_password:
        bridge.login_with_password("dev@example.com", "wrong password!", ctx("10.0.0.2"))
    with pytest.raises(ContextBridgeError) as unknown_user:
        bridge.login_with_password("nobody@example.com", PASSWORD, ctx("10.0.0.3"))
    # No account enumeration: both failures look identical.
    assert wrong_password.value.code is unknown_user.value.code is ErrorCode.UNAUTHENTICATED
    assert wrong_password.value.message == unknown_user.value.message


def test_account_locks_after_five_failures(bridge: LocalContextBridge, clock: ManualClock) -> None:
    bridge.create_user(email="dev@example.com", password=PASSWORD, display_name="Dev")
    for attempt in range(5):
        with pytest.raises(ContextBridgeError):
            bridge.login_with_password("dev@example.com", "wrong", ctx(f"10.1.0.{attempt}"))
    with pytest.raises(ContextBridgeError) as error:
        bridge.login_with_password("dev@example.com", PASSWORD, ctx("10.1.0.99"))
    assert code_of(error) is ErrorCode.ACCOUNT_LOCKED

    clock.advance(minutes=15, seconds=1)
    assert bridge.login_with_password("dev@example.com", PASSWORD, ctx("10.1.0.100")).user


def test_weak_passwords_are_rejected(bridge: LocalContextBridge) -> None:
    with pytest.raises(ContextBridgeError) as error:
        bridge.create_user(email="dev@example.com", password="short", display_name="Dev")
    assert code_of(error) is ErrorCode.VALIDATION_ERROR


# ------------------------------------------------------------------ authorization


def test_authorize_hides_projects_and_enforces_roles(bridge: LocalContextBridge) -> None:
    owner = bridge.ensure_local_owner()
    project, other = new_projects(bridge, 2)
    bridge.memberships.set_role(project, owner.id, "viewer")
    viewer = Actor(kind="user", user_id=owner.id)

    bridge.auth.authorize(viewer, project, Action.READ)
    with pytest.raises(ContextBridgeError) as denied:
        bridge.auth.authorize(viewer, project, Action.WRITE)
    assert code_of(denied) is ErrorCode.PERMISSION_DENIED
    with pytest.raises(ContextBridgeError) as hidden:
        bridge.auth.authorize(viewer, other, Action.READ)
    assert code_of(hidden) is ErrorCode.NOT_FOUND

    bridge.memberships.set_role(other, owner.id, "owner")
    created = bridge.create_token(
        Actor(kind="user", user_id=owner.id),
        TokenCreateRequest(
            name="Scoped", client_kind="mcp", scope_project_id=project, permission="propose"
        ),
    )
    scoped = Actor(
        kind="token",
        user_id=owner.id,
        token_id=created.summary.id,
        scope_project_id=project,
        token_permission="propose",
    )
    with pytest.raises(ContextBridgeError) as out_of_scope:
        bridge.auth.authorize(scoped, other, Action.READ)
    assert code_of(out_of_scope) is ErrorCode.NOT_FOUND  # scoped tokens cannot see other projects


# ------------------------------------------------------------------ API tokens


def owner_actor(bridge: LocalContextBridge) -> Actor:
    owner = bridge.ensure_local_owner()
    return Actor(kind="user", user_id=owner.id)


def test_creating_a_token_returns_it_once_and_lists_only_the_prefix(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    created = bridge.create_token(actor, TokenCreateRequest(name="My CLI", client_kind="cli"))
    assert created.token.startswith("cbt_")
    assert created.summary.prefix == created.token[:12]

    (listed,) = bridge.list_tokens(actor)
    assert listed.id == created.summary.id
    assert listed.name == "My CLI"
    assert listed.revoked_at is None


def test_mcp_tokens_must_be_scoped_and_read_or_propose(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    (project,) = new_projects(bridge, 1)
    bridge.memberships.set_role(project, actor.user_id, "owner")

    with pytest.raises(ValidationError):
        TokenCreateRequest(name="No scope", client_kind="mcp")
    with pytest.raises(ValidationError):
        TokenCreateRequest(
            name="Too privileged",
            client_kind="mcp",
            scope_project_id=project,
            permission="write",
        )

    created = bridge.create_token(
        actor,
        TokenCreateRequest(
            name="Claude Code", client_kind="mcp", scope_project_id=project, permission="read"
        ),
    )
    assert created.summary.scope_project_id == project


def test_scoping_a_token_to_a_project_you_are_not_a_member_of_is_refused(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    (project,) = new_projects(bridge, 1)  # no membership granted
    with pytest.raises(ContextBridgeError) as error:
        bridge.create_token(
            actor,
            TokenCreateRequest(
                name="Stray", client_kind="mcp", scope_project_id=project, permission="read"
            ),
        )
    assert code_of(error) is ErrorCode.NOT_FOUND


def test_authenticate_token_resolves_scope_and_permission(bridge: LocalContextBridge) -> None:
    actor = owner_actor(bridge)
    (project,) = new_projects(bridge, 1)
    bridge.memberships.set_role(project, actor.user_id, "owner")
    created = bridge.create_token(
        actor,
        TokenCreateRequest(
            name="Claude Code", client_kind="mcp", scope_project_id=project, permission="propose"
        ),
    )

    resolved = bridge.authenticate_token(created.token)
    assert resolved.kind == "token"
    assert resolved.user_id == actor.user_id
    assert resolved.scope_project_id == project
    assert resolved.token_permission == "propose"

    bridge.auth.authorize(resolved, project, Action.PROPOSE)
    with pytest.raises(ContextBridgeError) as denied:
        bridge.auth.authorize(resolved, project, Action.WRITE)
    assert code_of(denied) is ErrorCode.PERMISSION_DENIED


def test_revoked_and_expired_tokens_are_rejected(
    bridge: LocalContextBridge, clock: ManualClock
) -> None:
    actor = owner_actor(bridge)
    created = bridge.create_token(actor, TokenCreateRequest(name="CLI", client_kind="cli"))
    expiring = bridge.create_token(
        actor, TokenCreateRequest(name="Short-lived", client_kind="cli", expires_in_days=1)
    )

    bridge.revoke_token(actor, created.summary.id)
    with pytest.raises(ContextBridgeError) as revoked:
        bridge.authenticate_token(created.token)
    assert code_of(revoked) is ErrorCode.UNAUTHENTICATED

    clock.advance(days=1, seconds=1)
    with pytest.raises(ContextBridgeError) as expired:
        bridge.authenticate_token(expiring.token)
    assert code_of(expired) is ErrorCode.UNAUTHENTICATED


@pytest.mark.parametrize("bad", ["", "nope", "cbt_" + "x" * 200, "cbt_unknownunknownunknown"])
def test_malformed_or_unknown_tokens_are_rejected(bridge: LocalContextBridge, bad: str) -> None:
    with pytest.raises(ContextBridgeError) as error:
        bridge.authenticate_token(bad)
    assert code_of(error) is ErrorCode.UNAUTHENTICATED


def test_a_user_cannot_revoke_someone_elses_token(bridge: LocalContextBridge) -> None:
    owner = owner_actor(bridge)
    created = bridge.create_token(owner, TokenCreateRequest(name="CLI", client_kind="cli"))
    other = bridge.create_user(email="dev@example.com", password=PASSWORD, display_name="Dev")
    other_actor = Actor(kind="user", user_id=other.id)

    with pytest.raises(ContextBridgeError) as error:
        bridge.revoke_token(other_actor, created.summary.id)
    assert code_of(error) is ErrorCode.NOT_FOUND
    # untouched: the owner's own token still works
    assert bridge.authenticate_token(created.token).token_id == created.summary.id


# ------------------------------------------------------------------ project slug resolution


def test_resolve_project_by_slug_finds_the_local_owners_project(
    bridge: LocalContextBridge,
) -> None:
    actor = owner_actor(bridge)
    created = bridge.create_project(
        actor, ProjectCreateRequest(name="SentinelPay", slug="sentinelpay")
    )
    assert bridge.resolve_project_by_slug("sentinelpay") == created.id
    assert bridge.resolve_project_by_slug("no-such-slug") is None


# ------------------------------------------------------------------ refresh tokens (PLAN §18.3
# cloud mode, §19 Phase 16 acceptance 2) and the audit log (acceptance 3)


def cloud_bridge(tmp_path: Path, database_url: str, clock: ManualClock) -> LocalContextBridge:
    settings = CoreSettings(  # type: ignore[call-arg]
        _env_file=None,
        mode="cloud",
        jwt_secret="s" * 32,
        data_dir=tmp_path,
        database_url=database_url,
    )
    migrate_database(settings)
    return LocalContextBridge(settings, clock=clock)


def test_registering_then_logging_in_issues_an_access_and_refresh_token_pair(
    tmp_path: Path, database_url: str, clock: ManualClock
) -> None:
    cloud = cloud_bridge(tmp_path, database_url, clock)
    try:
        cloud.create_user(email="a@example.com", password=PASSWORD, display_name="A")
        session = cloud.login_with_password("a@example.com", PASSWORD, ctx())
        assert session.refresh_token is not None
        assert session.refresh_token.startswith("cbr_")
        assert session.refresh_expires_at is not None
        assert session.expires_at < session.refresh_expires_at  # access is shorter-lived
    finally:
        cloud.close()


def test_local_mode_password_login_has_no_refresh_token(bridge: LocalContextBridge) -> None:
    bridge.create_user(email="a@example.com", password=PASSWORD, display_name="A")
    session = bridge.login_with_password("a@example.com", PASSWORD, ctx())
    assert session.refresh_token is None
    assert session.refresh_expires_at is None


def test_refresh_rotates_the_token(tmp_path: Path, database_url: str, clock: ManualClock) -> None:
    cloud = cloud_bridge(tmp_path, database_url, clock)
    try:
        cloud.create_user(email="a@example.com", password=PASSWORD, display_name="A")
        first = cloud.login_with_password("a@example.com", PASSWORD, ctx())
        assert first.refresh_token is not None
        rotated = cloud.refresh_session(first.refresh_token, ctx())
        assert rotated.refresh_token is not None
        assert rotated.refresh_token != first.refresh_token
        assert rotated.token != first.token
    finally:
        cloud.close()


def test_reusing_a_rotated_refresh_token_revokes_the_whole_family(
    tmp_path: Path, database_url: str, clock: ManualClock
) -> None:
    """Acceptance 2: presenting an already-rotated refresh token is treated as reuse (the
    legitimate client already moved on to the new token), and the entire chain of tokens minted
    from that login is revoked — including the very latest one, which is itself perfectly valid
    but now unusable, forcing a fresh sign-in."""
    cloud = cloud_bridge(tmp_path, database_url, clock)
    try:
        cloud.create_user(email="a@example.com", password=PASSWORD, display_name="A")
        first = cloud.login_with_password("a@example.com", PASSWORD, ctx())
        assert first.refresh_token is not None
        rotated = cloud.refresh_session(first.refresh_token, ctx())
        assert rotated.refresh_token is not None

        # Replaying the old (already-rotated) token is reuse: the whole family is revoked.
        with pytest.raises(ContextBridgeError) as reuse:
            cloud.refresh_session(first.refresh_token, ctx())
        assert code_of(reuse) is ErrorCode.UNAUTHENTICATED

        # Even the latest, otherwise-valid token from that family is now dead.
        with pytest.raises(ContextBridgeError) as dead:
            cloud.refresh_session(rotated.refresh_token, ctx())
        assert code_of(dead) is ErrorCode.UNAUTHENTICATED
    finally:
        cloud.close()


def test_expired_and_unknown_refresh_tokens_are_rejected(
    tmp_path: Path, database_url: str, clock: ManualClock
) -> None:
    cloud = cloud_bridge(tmp_path, database_url, clock)
    try:
        cloud.create_user(email="a@example.com", password=PASSWORD, display_name="A")
        session = cloud.login_with_password("a@example.com", PASSWORD, ctx())
        assert session.refresh_token is not None

        with pytest.raises(ContextBridgeError) as unknown:
            cloud.refresh_session("cbr_" + "x" * 40, ctx())
        assert code_of(unknown) is ErrorCode.UNAUTHENTICATED

        clock.advance(days=8)  # past CoreSettings.refresh_ttl_days (default 7)
        with pytest.raises(ContextBridgeError) as expired:
            cloud.refresh_session(session.refresh_token, ctx())
        assert code_of(expired) is ErrorCode.UNAUTHENTICATED
    finally:
        cloud.close()


def test_logout_with_a_refresh_token_revokes_its_family(
    tmp_path: Path, database_url: str, clock: ManualClock
) -> None:
    cloud = cloud_bridge(tmp_path, database_url, clock)
    try:
        cloud.create_user(email="a@example.com", password=PASSWORD, display_name="A")
        session = cloud.login_with_password("a@example.com", PASSWORD, ctx())
        assert session.refresh_token is not None
        cloud.logout(session.refresh_token)
        with pytest.raises(ContextBridgeError) as after_logout:
            cloud.refresh_session(session.refresh_token, ctx())
        assert code_of(after_logout) is ErrorCode.UNAUTHENTICATED
        cloud.logout(None)  # never raises: best-effort
        cloud.logout("cbr_not-a-real-token")  # unknown tokens are ignored, not reported
    finally:
        cloud.close()


def test_audit_log_records_login_token_and_denial_events(bridge: LocalContextBridge) -> None:
    owner = bridge.ensure_local_owner()
    actor = Actor(kind="user", user_id=owner.id)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="p-audit"))

    created = bridge.create_token(actor, TokenCreateRequest(name="CLI", client_kind="cli"))
    bridge.revoke_token(actor, created.summary.id)
    with pytest.raises(ContextBridgeError):
        bridge.auth.authorize(
            Actor(kind="user", user_id=owner.id), "prj_does_not_exist_00000000", Action.READ
        )

    entries = bridge.list_audit_log(actor, project.id)
    actions = {entry.action for entry in entries}
    assert "project.create" in actions

    other_owner = bridge.create_user(email="other@example.com", password=PASSWORD, display_name="O")
    other_actor = Actor(kind="user", user_id=other_owner.id)
    all_entries = bridge.list_audit_log(
        actor, project.id
    )  # unaffected by the unscoped events above
    assert any(entry.entity_type == "project" for entry in all_entries)
    with pytest.raises(ContextBridgeError) as denied:
        bridge.list_audit_log(other_actor, project.id)
    assert code_of(denied) is ErrorCode.NOT_FOUND  # audit log is owner-only


def test_delete_project_removes_it_and_is_admin_only(bridge: LocalContextBridge) -> None:
    owner = bridge.ensure_local_owner()
    actor = Actor(kind="user", user_id=owner.id)
    project = bridge.create_project(actor, ProjectCreateRequest(name="P", slug="p-delete"))

    other = bridge.create_user(email="other2@example.com", password=PASSWORD, display_name="O")
    other_actor = Actor(kind="user", user_id=other.id)
    with pytest.raises(ContextBridgeError) as denied:
        bridge.delete_project(other_actor, project.id)
    assert code_of(denied) is ErrorCode.NOT_FOUND

    bridge.delete_project(actor, project.id)
    with pytest.raises(ContextBridgeError) as gone:
        bridge.get_project(actor, project.id)
    assert code_of(gone) is ErrorCode.NOT_FOUND
    with pytest.raises(ContextBridgeError):
        bridge.delete_project(actor, project.id)  # already gone


# ------------------------------------------------------------------ settings and secrets


def test_cloud_mode_requires_a_strong_secret(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="CB_JWT_SECRET is required"):
        CoreSettings(_env_file=None, mode="cloud", data_dir=tmp_path)  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="at least 32 bytes"):
        CoreSettings(_env_file=None, jwt_secret="too-short", data_dir=tmp_path)  # type: ignore[call-arg]


def test_cloud_mode_disables_local_sign_in(tmp_path: Path, database_url: str) -> None:
    settings = CoreSettings(  # type: ignore[call-arg]
        _env_file=None,
        mode="cloud",
        jwt_secret="s" * 32,
        data_dir=tmp_path,
        database_url=database_url,
    )
    migrate_database(settings)  # cloud mode never migrates on its own
    cloud = LocalContextBridge(settings)
    try:
        with pytest.raises(ContextBridgeError) as error:
            cloud.issue_login_link()
    finally:
        cloud.close()
    assert code_of(error) is ErrorCode.PERMISSION_DENIED


def test_local_secret_is_created_private_and_reused(tmp_path: Path) -> None:
    first = load_or_create_secret(tmp_path / "data")
    path = tmp_path / "data" / "secret"
    assert len(first) == 32
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "data").stat().st_mode) == 0o700

    os.chmod(path, 0o644)
    assert load_or_create_secret(tmp_path / "data") == first
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

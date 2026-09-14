"""AuthService: local sign-in links, password sign-in, sessions, rate limits, authorization."""

import os
import stat
from pathlib import Path

import jwt
import pytest
from pydantic import ValidationError

from contextbridge_core.domain.authz import Action
from contextbridge_core.errors import ContextBridgeError, ErrorCode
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
    scoped = Actor(
        kind="token",
        user_id=owner.id,
        token_id="tok_01JA0000000000000000000001",
        scope_project_id=project,
        token_permission="admin",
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

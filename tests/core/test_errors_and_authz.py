"""The shared error table and the authorization matrix (PLAN §14.2, §18.4)."""

import pytest

from contextbridge_core.domain.authz import Action, is_allowed
from contextbridge_core.errors import ERROR_SPECS, ContextBridgeError, ErrorCode


def test_every_error_code_has_an_http_status_and_cli_exit() -> None:
    assert set(ERROR_SPECS) == set(ErrorCode)
    for code, spec in ERROR_SPECS.items():
        assert 400 <= spec.http_status <= 599, code
        assert 0 <= spec.cli_exit <= 10, code


def test_contextbridge_error_carries_its_spec() -> None:
    error = ContextBridgeError(ErrorCode.RATE_LIMITED, "slow down", retry_after_seconds=30)
    assert error.spec.http_status == 429
    assert error.retry_after_seconds == 30
    assert str(error) == "slow down"


R, P, W, A = Action.READ, Action.PROPOSE, Action.WRITE, Action.ADMIN

# (role, token permission) -> allowed actions, exactly as in PLAN §18.4
MATRIX = [
    ("viewer", None, {R}),
    ("editor", None, {R, P, W}),
    ("owner", None, {R, P, W, A}),
    ("owner", "read", {R}),
    ("owner", "propose", {R, P}),
    ("owner", "write", {R, P, W}),
    ("owner", "admin", {R, P, W, A}),
    ("editor", "admin", {R, P, W}),  # a token never exceeds the member's role
    ("viewer", "write", {R}),
    (None, None, set()),  # not a member: nothing
    (None, "admin", set()),
]


@pytest.mark.parametrize(("role", "token", "allowed"), MATRIX)
def test_authorization_matrix(role: str | None, token: str | None, allowed: set[Action]) -> None:
    for action in Action:
        assert is_allowed(role, action, token) is (action in allowed), (role, token, action)  # type: ignore[arg-type]

"""Phase 3 acceptance criteria (PLAN §19) through the real HTTP stack.

(1) sign-in link sets the cookie and /auth/me returns the owner, (2) reused or expired code -> 401,
(3) bad Host -> 400, (4) cross-origin POST -> 403, (5) 3 MB body -> 413 with the envelope,
(6) unhandled exception -> 500 with request_id and no stack trace, (7) secrets are redacted in logs.
"""

import io
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import structlog
from fastapi.testclient import TestClient
from sqlalchemy import make_url

from contextbridge_api.main import create_app
from contextbridge_api.manage import banner, check_bind_host, main, sign_in_url
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.observability import configure_logging
from contextbridge_core.schema.auth import RequestContext
from contextbridge_core.settings import CoreSettings
from tests.helpers import ManualClock, fake_secret

BASE = "http://127.0.0.1:8787"
WEB = "http://127.0.0.1:5173"


@pytest.fixture
def logs() -> Iterator[io.StringIO]:
    buffer = io.StringIO()
    configure_logging(level="INFO", fmt="json", stream=buffer)
    yield buffer
    logging.getLogger().handlers = []
    structlog.reset_defaults()


@pytest.fixture
def client(bridge: LocalContextBridge, logs: io.StringIO) -> TestClient:
    api = ApiSettings(_env_file=None)  # type: ignore[call-arg]
    app = create_app(api_settings=api, port=bridge)

    @app.get("/api/v1/test/boom")
    def boom() -> None:
        raise RuntimeError(f"database exploded with key {fake_secret('anthropic_key')}")

    return TestClient(app, base_url=BASE, raise_server_exceptions=False, follow_redirects=False)


def envelope(response: Any) -> dict[str, Any]:
    body: dict[str, Any] = response.json()["error"]
    assert set(body) == {"code", "message", "details", "request_id"}
    assert body["request_id"] == response.headers["X-Request-ID"]
    return body


def sign_in(client: TestClient, bridge: LocalContextBridge) -> None:
    code = bridge.issue_login_link().code
    response = client.get("/api/v1/auth/local/callback", params={"code": code})
    assert response.status_code == 303, response.text


# ------------------------------------------------------------------ (1) and (2)


def test_1_sign_in_link_sets_cookie_and_me_returns_owner(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    code = bridge.issue_login_link().code
    response = client.get("/api/v1/auth/local/callback", params={"code": code})

    assert response.status_code == 303
    assert response.headers["location"] == f"{WEB}/"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("cb_session=")
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/" in cookie
    assert response.headers["Cache-Control"] == "no-store"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["is_local_owner"] is True


def test_2_reused_code_is_401(client: TestClient, bridge: LocalContextBridge) -> None:
    code = bridge.issue_login_link().code
    assert client.get("/api/v1/auth/local/callback", params={"code": code}).status_code == 303
    again = client.get("/api/v1/auth/local/callback", params={"code": code})
    assert again.status_code == 401
    assert envelope(again)["code"] == "UNAUTHENTICATED"


def test_2_expired_code_is_401(
    client: TestClient, bridge: LocalContextBridge, clock: ManualClock
) -> None:
    code = bridge.issue_login_link().code
    clock.advance(minutes=6)
    response = client.get("/api/v1/auth/local/callback", params={"code": code})
    assert response.status_code == 401
    assert envelope(response)["code"] == "UNAUTHENTICATED"


def test_me_without_session_is_401(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert envelope(response)["message"] == "Sign in to continue."


def test_logout_clears_the_cookie(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    response = client.post("/api/v1/auth/logout", headers={"Origin": WEB})
    assert response.status_code == 204
    assert (
        'cb_session=""' in response.headers["set-cookie"]
        or "Max-Age=0" in response.headers["set-cookie"]
    )
    assert client.get("/api/v1/auth/me").status_code == 401


# ------------------------------------------------------------------ (3) Host header


@pytest.mark.parametrize("host", ["evil.com", "evil.com:8787", "127.0.0.1.evil.com", "0.0.0.0"])
def test_3_unexpected_host_is_400(client: TestClient, host: str) -> None:
    response = client.get("/api/v1/health", headers={"Host": host})
    assert response.status_code == 400
    assert envelope(response)["code"] == "HOST_NOT_ALLOWED"


@pytest.mark.parametrize("host", ["127.0.0.1:8787", "localhost:8787", "[::1]:8787"])
def test_3_loopback_hosts_are_allowed(client: TestClient, host: str) -> None:
    assert client.get("/api/v1/health", headers={"Host": host}).status_code == 200


# ------------------------------------------------------------------ (4) Origin checks


def test_4_cross_origin_post_is_403(client: TestClient, bridge: LocalContextBridge) -> None:
    sign_in(client, bridge)
    response = client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert envelope(response)["code"] == "ORIGIN_NOT_ALLOWED"
    assert client.get("/api/v1/auth/me").status_code == 200  # still signed in


def test_4_cookie_post_without_origin_is_403(
    client: TestClient, bridge: LocalContextBridge
) -> None:
    sign_in(client, bridge)
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 403
    assert "Origin header is missing" in envelope(response)["message"]


def test_4_cors_allows_only_the_web_origin(client: TestClient) -> None:
    good = client.options(
        "/api/v1/auth/me",
        headers={"Origin": WEB, "Access-Control-Request-Method": "GET"},
    )
    assert good.headers["access-control-allow-origin"] == WEB
    assert good.headers["access-control-allow-credentials"] == "true"
    evil = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in evil.headers


# ------------------------------------------------------------------ (5) body size


def test_5_large_body_is_413_with_envelope(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        content=b"x" * (3 * 1024 * 1024),
        headers={"Content-Type": "application/json", "Origin": WEB},
    )
    assert response.status_code == 413
    assert envelope(response)["code"] == "PAYLOAD_TOO_LARGE"


def test_5_large_chunked_body_is_413(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(48):
            yield b"x" * 65_536

    response = client.post(
        "/api/v1/auth/login",
        content=chunks(),
        headers={"Content-Type": "application/json", "Origin": WEB},
    )
    assert response.status_code == 413
    assert envelope(response)["code"] == "PAYLOAD_TOO_LARGE"


# ------------------------------------------------------------------ (6) and (7) errors and logs


def test_6_unhandled_exception_is_500_without_details(
    client: TestClient, logs: io.StringIO
) -> None:
    response = client.get("/api/v1/test/boom")

    assert response.status_code == 500
    body = envelope(response)
    assert body["code"] == "INTERNAL_ERROR"
    assert body["request_id"] in body["message"]
    assert "Traceback" not in response.text and "RuntimeError" not in response.text

    output = logs.getvalue()
    assert "Traceback" in output and "RuntimeError" in output  # the server log has the trace
    assert fake_secret("anthropic_key") not in output  # ...with the secret redacted
    assert "[REDACTED:anthropic_key]" in output


def test_7_secrets_in_log_calls_are_redacted(logs: io.StringIO) -> None:
    secret = fake_secret("github_token")
    structlog.get_logger("test").info("calling provider", api_key=secret, note=f"token {secret}")
    logging.getLogger("third.party").warning("connecting with %s", secret)

    output = logs.getvalue()
    assert secret not in output
    assert output.count("[REDACTED:github_token]") == 3


def test_sign_in_code_never_reaches_the_logs(
    client: TestClient, bridge: LocalContextBridge, logs: io.StringIO
) -> None:
    code = bridge.issue_login_link().code
    client.get("/api/v1/auth/local/callback", params={"code": code})
    client.get("/api/v1/auth/local/callback", params={"code": code})  # rejected reuse
    output = logs.getvalue()
    assert code not in output
    assert '"path": "/api/v1/auth/local/callback"' in output


# ------------------------------------------------------------------ envelope and headers


def test_validation_errors_do_not_echo_input(client: TestClient) -> None:
    secret_password = "my-secret-password-value"
    response = client.post(
        "/api/v1/auth/login",
        json={"password": secret_password, "unexpected": 1},
        headers={"Origin": WEB},
    )
    assert response.status_code == 422
    body = envelope(response)
    assert body["code"] == "VALIDATION_ERROR"
    assert any("body.email" in problem for problem in body["details"]["problems"])
    assert secret_password not in response.text


def test_unknown_route_uses_the_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert envelope(response)["code"] == "NOT_FOUND"


def test_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Request-ID"].startswith("req_")
    assert "server" not in response.headers


def test_login_rate_limit_returns_429_with_retry_after(client: TestClient) -> None:
    for _ in range(5):
        client.post(
            "/api/v1/auth/login",
            json={"email": "a@b.co", "password": "nope"},
            headers={"Origin": WEB},
        )
    response = client.post(
        "/api/v1/auth/login", json={"email": "a@b.co", "password": "nope"}, headers={"Origin": WEB}
    )
    assert response.status_code == 429
    assert envelope(response)["code"] == "RATE_LIMITED"
    assert int(response.headers["Retry-After"]) >= 1


# ------------------------------------------------------------------ manage serve


def test_serve_refuses_network_interfaces_in_local_mode() -> None:
    check_bind_host("local", "127.0.0.1")
    check_bind_host("local", "::1")
    check_bind_host("cloud", "0.0.0.0")
    with pytest.raises(SystemExit, match="Refusing to bind"):
        check_bind_host("local", "0.0.0.0")


def test_banner_contains_the_sign_in_link(bridge: LocalContextBridge) -> None:
    link = bridge.issue_login_link()
    url = sign_in_url("http://127.0.0.1:8787", link.code)
    text = banner(url, link.expires_at)
    assert url in text
    assert url.startswith("http://127.0.0.1:8787/api/v1/auth/local/callback?code=cbl_")


# ------------------------------------------------------------------ manage login-link / migrate


def use_settings(monkeypatch: pytest.MonkeyPatch, settings: CoreSettings, workdir: Path) -> None:
    """Point the manage commands at the test database, away from the repository's .env file."""
    assert settings.database_url is not None
    monkeypatch.chdir(workdir)
    for name in ("CB_MODE", "CB_JWT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CB_DATA_DIR", str(settings.data_dir))
    monkeypatch.setenv("CB_DATABASE_URL", settings.database_url.get_secret_value())


def test_login_link_command_prints_a_link_the_running_server_accepts(
    core_settings: CoreSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    logs: io.StringIO,
) -> None:
    """Links are stored in the database, so a link printed by `manage login-link` in a second
    terminal signs in to the server that is already running (no restart needed)."""
    use_settings(monkeypatch, core_settings, tmp_path)
    running_server = LocalContextBridge(core_settings)
    try:
        assert main(["login-link"]) == 0
        output = capsys.readouterr().out
        code = output.split("code=", 1)[1].split()[0]
        session = running_server.exchange_login_code(code, RequestContext(request_id="req_test"))
        assert session.user.is_local_owner
    finally:
        running_server.close()


def test_migrate_command_reports_the_revision_without_the_password(
    core_settings: CoreSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    logs: io.StringIO,
) -> None:
    use_settings(monkeypatch, core_settings, tmp_path)
    assert main(["migrate"]) == 0
    output = capsys.readouterr().out
    assert "schema revision 0001" in output
    assert core_settings.database_url is not None
    password = make_url(core_settings.database_url.get_secret_value()).password
    if password:
        assert str(password) not in output

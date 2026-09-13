"""Secret redaction (PLAN §18.5): coverage, precision, idempotence, and ReDoS resistance."""

import time

import pytest

from contextbridge_core.domain.redact import redact
from tests.helpers import fake_secret

KEY_KINDS = {
    "anthropic_key": "anthropic_key",
    "openai_key": "openai_key",
    "github_token": "github_token",
    "github_pat": "github_token",
    "aws_access_key": "aws_access_key",
    "slack_token": "slack_token",
    "stripe_key": "stripe_key",
    "google_api_key": "google_api_key",
    "jwt": "jwt",
    "contextbridge_token": "contextbridge_token",
    "contextbridge_login_code": "contextbridge_login_code",
}


@pytest.mark.parametrize(("kind", "label"), KEY_KINDS.items())
def test_known_secret_formats_are_redacted(kind: str, label: str) -> None:
    secret = fake_secret(kind)
    result = redact(f"here is my credential {secret} please use it")
    assert secret not in result.text
    assert f"[REDACTED:{label}]" in result.text
    assert result.counts == {label: 1}


def test_private_key_block_is_redacted_across_lines() -> None:
    block = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow\nAAAA\n-----END RSA PRIVATE KEY-----"
    result = redact(f"before\n{block}\nafter")
    assert result.text == "before\n[REDACTED:private_key]\nafter"


def test_unterminated_private_key_is_redacted_to_the_end() -> None:
    result = redact("ok\n-----BEGIN " + "PRIVATE KEY-----\nMIIE and more")
    assert result.text == "ok\n[REDACTED:private_key]"


def test_url_credentials_are_redacted_but_host_is_kept() -> None:
    result = redact("DATABASE_URL=postgresql://app:hunter2hunter2@db.internal:5432/app")
    assert "hunter2" not in result.text
    assert "@db.internal:5432/app" in result.text


@pytest.mark.parametrize(
    "text",
    [
        "pass" + "word=" + "correct-horse-battery",
        "api" + '_key: "' + "abcdef1234567890" + '"',
        '"sec' + 'ret": "' + "sssshhhh-very-secret" + '"',
        "export TOK" + "EN=" + "abcdefgh12345678",
    ],
)
def test_generic_assignments_keep_the_name_and_hide_the_value(text: str) -> None:
    result = redact(text)
    assert "[REDACTED:generic_secret]" in result.text
    name = text.split("=")[0].split(":")[0].strip(' "')
    assert name.split()[-1] in result.text


@pytest.mark.parametrize(
    "text",
    [
        "The WebSocket task is done.",
        "token_count=5",
        "password: ",
        "use sk-short here",
        "https://example.com/path?q=1",
        "see docs at https://github.com/org/repo",
    ],
)
def test_ordinary_text_is_left_alone(text: str) -> None:
    result = redact(text)
    assert result.text == text
    assert result.total == 0


def test_redaction_is_idempotent() -> None:
    text = f"key {fake_secret('anthropic_key')} and pass" + "word=" + "abcdefgh1234"
    once = redact(text).text
    assert redact(once).text == once


@pytest.mark.parametrize(
    "adversarial",
    [
        "a" * 2_000_000,
        "sk-ant-" * 200_000,
        ("-----BEGIN " + "PRIVATE KEY-----") * 60_000,
        "password=" * 200_000,
        "eyJ" + "a." * 600_000,
        "://" + "a:" * 600_000,
        ("x" * 9_999 + "\n") * 150,
    ],
)
def test_redaction_is_fast_on_adversarial_input(adversarial: str) -> None:
    started = time.perf_counter()
    redact(adversarial)
    assert time.perf_counter() - started < 2.0

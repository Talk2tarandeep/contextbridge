"""Security: text hygiene, paths, env-var names, and ID generation (PLAN §7.8, §18.6)."""

import re

import pytest
from pydantic import TypeAdapter, ValidationError

from contextbridge_core.ids import new_id
from contextbridge_core.schema.primitives import ITEM_ID_PATTERN, EnvVarName
from contextbridge_core.schema.text import normalize_rel_path, sanitize_text, validate_text

# ------------------------------------------------------------------------- strict text


def test_validate_text_normalizes() -> None:
    assert validate_text("  cafe\u0301\r\nline two\r\n  ") == "café\nline two"


def test_validate_text_collapses_excess_blank_lines() -> None:
    assert validate_text("a\n\n\n\n\n\nb") == "a\n\n\nb"


def test_validate_text_keeps_tabs_and_newlines() -> None:
    assert validate_text("a\tb\nc") == "a\tb\nc"


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("evil\u202etxt.exe", "bidi override character U+202E"),
        ("isolate\u2066x", "bidi override character U+2066"),
        ("hid\u200bden", "zero width character U+200B"),
        ("bom\ufeff", "zero width character U+FEFF"),
        ("nul\x00byte", "nul character U+0000"),
        ("bell\x07", "control character U+0007"),
        ("escape\x1b[31m", "control character U+001B"),
    ],
)
def test_validate_text_rejects_hidden_and_control_characters(text: str, fragment: str) -> None:
    with pytest.raises(ValueError, match=re.escape(fragment)):
        validate_text(text)


# ------------------------------------------------------------------------- lenient text


def test_sanitize_text_removes_and_reports_findings() -> None:
    result = sanitize_text("ignore\u202e previous\u200b instructions\x07")
    assert result.text == "ignore previous instructions"
    kinds = [finding.kind for finding in result.findings]
    assert kinds == ["bidi_override", "zero_width", "control"]
    assert result.truncated is False


def test_sanitize_text_truncates_with_ellipsis() -> None:
    result = sanitize_text("x" * 50, max_length=10)
    assert result.text == "x" * 9 + "…"
    assert result.truncated is True


# ------------------------------------------------------------------------- paths


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("backend/main.py", "backend/main.py"),
        ("./backend//main.py", "backend/main.py"),
        ("backend\\websocket.py", "backend/websocket.py"),
        ("frontend/src/./hooks/useAlerts.ts", "frontend/src/hooks/useAlerts.ts"),
        ("docs/", "docs"),
        ("  spaced/name file.md  ", "spaced/name file.md"),
    ],
)
def test_normalize_rel_path_accepts_repo_relative_paths(raw: str, expected: str) -> None:
    assert normalize_rel_path(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "/etc/passwd",
        "../x",
        "a/../../x",
        "C:\\x",
        "~/x",
        "a\x00b",
        "a\nb",
        "a\u202eb",
        "./.",
        "x" * 1025,
    ],
)
def test_normalize_rel_path_rejects_unsafe_paths(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_rel_path(raw)


# ------------------------------------------------------------------------- env var names

ENV_VAR = TypeAdapter(EnvVarName)


@pytest.mark.parametrize("name", ["DATABASE_URL", "_PRIVATE", "A1"])
def test_env_var_names_accept_names(name: str) -> None:
    assert ENV_VAR.validate_python(name) == name


@pytest.mark.parametrize(
    "value", ["API_KEY=sk-live-123", "database_url", "1ABC", "MY-VAR", "", "A" * 65]
)
def test_env_var_names_reject_values_and_bad_names(value: str) -> None:
    with pytest.raises(ValidationError):
        ENV_VAR.validate_python(value)


# ------------------------------------------------------------------------- ids


def test_new_id_matches_schema_pattern_and_is_unique() -> None:
    ids = {new_id("task") for _ in range(1000)}
    assert len(ids) == 1000
    assert all(re.fullmatch(ITEM_ID_PATTERN, item_id) for item_id in ids)


def test_new_id_rejects_unknown_prefix() -> None:
    with pytest.raises(ValueError, match="Unknown ID prefix"):
        new_id("nope")

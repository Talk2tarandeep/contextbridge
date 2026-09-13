"""Acceptance (2): invalid context content is rejected with precise, located errors.

Each case mutates a fresh copy of the valid SentinelPay fixture in exactly one way and asserts
that validation fails with an error at the expected location containing the expected message.
"""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from contextbridge_core.schema import ContextContent
from contextbridge_core.schema.io import describe_validation_error

Data = dict[str, Any]


def fid(prefix: str, n: int) -> str:
    return f"{prefix}_01JA{n:022d}"


def find(items: list[Data], **match: Any) -> Data:
    for item in items:
        if all(item.get(key) == value for key, value in match.items()):
            return item
    raise AssertionError(f"no item matching {match}")


def ws_task(d: Data) -> Data:
    return find(d["tasks"], title="Implement WebSocket alerts")


def done_task(d: Data) -> Data:
    return find(d["tasks"], title="Implement JWT authentication")


def decision(d: Data, key: str, status: str) -> Data:
    return find(d["decisions"], key=key, status=status)


def set_(target: Callable[[Data], Data], field: str, value: Any) -> Callable[[Data], None]:
    def mutate(d: Data) -> None:
        target(d)[field] = value

    return mutate


def _two_active_same_key(d: Data) -> None:
    decision(d, "realtime.transport", "superseded")["status"] = "active"


def _duplicate_ids(d: Data) -> None:
    d["requirements"][1]["id"] = d["requirements"][0]["id"]


def _goal_without_provenance(d: Data) -> None:
    d["project"]["goal"]["provenance"] = None


def _duplicate_file_path(d: Data) -> None:
    d["important_files"][1]["path"] = d["important_files"][0]["path"]


def _duplicate_tech_names(d: Data) -> None:
    find(d["tech_stack"], name="Redis")["name"] = "postgresql"


def _provenance_versions(d: Data) -> None:
    provenance = ws_task(d)["provenance"]
    provenance["created_in_version"], provenance["updated_in_version"] = 3, 2


def _session_wrong_prefix(d: Data) -> None:
    ws_task(d)["provenance"]["session_id"] = fid("prj", 1)


def _too_many_files(d: Data) -> None:
    ws_task(d)["related_files"] = [f"src/file_{n}.py" for n in range(51)]


def _env_var_value(d: Data) -> None:
    d["environment"]["env_var_names"].append("API_KEY=sk-live-123")


def _env_var_lowercase(d: Data) -> None:
    d["environment"]["env_var_names"].append("database_url")


def _component_prefix(d: Data) -> None:
    d["architecture"]["components"][0]["id"] = fid("cmp", 1).replace("cmp_", "cpn_")


def _supersedes_different_key(d: Data) -> None:
    decision(d, "realtime.transport", "active")["key"] = "realtime.channel"


def _superseded_by_inconsistent(d: Data) -> None:
    decision(d, "database.primary", "active")["superseded_by"] = fid("dec", 3)


CASES: list[tuple[str, Callable[[Data], None], str, str]] = [
    # (case id, mutation, expected location prefix, expected message fragment)
    ("title_too_long", set_(ws_task, "title", "x" * 201), "tasks.", "at most 200 characters"),
    ("whitespace_title", set_(ws_task, "title", "   "), "tasks.", "must not be empty"),
    (
        "wrong_id_prefix",
        set_(ws_task, "id", fid("bug", 77)),
        "tasks.",
        "Task id must start with 'task_'",
    ),
    ("bad_id_pattern", set_(ws_task, "id", "task_123"), "tasks.", "should match pattern"),
    (
        "done_without_completed_at",
        set_(done_task, "completed_at", None),
        "tasks.",
        "completed_at must be set if and only if status is 'done'",
    ),
    (
        "active_with_completed_at",
        set_(ws_task, "completed_at", "2026-09-03T14:00:00Z"),
        "tasks.",
        "completed_at must be set if and only if status is 'done'",
    ),
    (
        "blocked_without_reason",
        set_(lambda d: find(d["tasks"], status="blocked"), "blocked_reason", None),
        "tasks.",
        "blocked_reason must be set if and only if status is 'blocked'",
    ),
    ("invalid_status", set_(ws_task, "status", "finished"), "tasks.", "Input should be"),
    ("invalid_priority", set_(ws_task, "priority", "urgent"), "tasks.", "Input should be"),
    (
        "unknown_field",
        set_(ws_task, "secret", "exfiltrate"),
        "tasks.",
        "Extra inputs are not permitted",
    ),
    (
        "naive_datetime",
        set_(ws_task, "status_changed_at", "2026-09-03T14:00:00"),
        "tasks.",
        "timezone",
    ),
    ("absolute_path", set_(ws_task, "related_files", ["/etc/passwd"]), "tasks.", "not absolute"),
    (
        "path_traversal",
        set_(ws_task, "related_files", ["../secrets.txt"]),
        "tasks.",
        "'..' segments",
    ),
    (
        "windows_drive",
        set_(ws_task, "related_files", ["C:\\Windows\\x.ini"]),
        "tasks.",
        "drive letter",
    ),
    ("home_path", set_(ws_task, "related_files", ["~/.ssh/id_rsa"]), "tasks.", "'~'"),
    (
        "nul_in_path",
        set_(ws_task, "related_files", ["backend/\x00main.py"]),
        "tasks.",
        "control, NUL, bidi, or zero-width",
    ),
    ("too_many_related_files", _too_many_files, "tasks.", "at most 50 items"),
    (
        "bidi_override_in_title",
        set_(ws_task, "title", "Implement \u202eWebSocket alerts"),
        "tasks.",
        "bidi override character U+202E",
    ),
    (
        "zero_width_in_decision",
        set_(
            lambda d: decision(d, "database.primary", "active"), "decision", "Use Postgre\u200bSQL"
        ),
        "decisions.",
        "zero width character U+200B",
    ),
    (
        "control_char_in_description",
        set_(ws_task, "description", "Stream alerts\x07 now"),
        "tasks.",
        "control character U+0007",
    ),
    (
        "provenance_version_order",
        _provenance_versions,
        "tasks.",
        "updated_in_version must be >= created_in_version",
    ),
    ("session_id_wrong_prefix", _session_wrong_prefix, "tasks.", "session_id must be a 'ses_' id"),
    ("env_var_with_value", _env_var_value, "environment.env_var_names", "should match pattern"),
    ("env_var_lowercase", _env_var_lowercase, "environment.env_var_names", "should match pattern"),
    (
        "invalid_decision_key",
        set_(lambda d: decision(d, "database.primary", "active"), "key", "Database Primary"),
        "decisions.",
        "should match pattern",
    ),
    (
        "value_norm_not_normalized",
        set_(lambda d: decision(d, "database.primary", "active"), "value_norm", "PostgreSQL"),
        "decisions.",
        "value_norm must be normalized",
    ),
    (
        "component_id_prefix",
        _component_prefix,
        "architecture.components.",
        "ArchitectureComponent id must start with 'cmp_'",
    ),
    (
        "goal_without_provenance",
        _goal_without_provenance,
        "project.goal",
        "provenance is required when text is set",
    ),
    (
        "bug_resolved_without_date",
        set_(lambda d: d["bugs"][0], "status", "resolved"),
        "bugs.",
        "resolved_at must be set if and only if status is not 'open'",
    ),
    # cross-item invariants (reported at the root of ContextContent)
    (
        "two_active_decisions_same_key",
        _two_active_same_key,
        "(root)",
        "more than one active decision for key 'realtime.transport'",
    ),
    (
        "supersedes_unknown",
        set_(lambda d: decision(d, "realtime.transport", "active"), "supersedes", fid("dec", 999)),
        "(root)",
        "supersedes unknown decision",
    ),
    ("supersedes_different_key", _supersedes_different_key, "(root)", "which has a different key"),
    ("superseded_by_inconsistent", _superseded_by_inconsistent, "(root)", "has superseded_by="),
    ("duplicate_ids", _duplicate_ids, "(root)", "duplicate item id"),
    (
        "failure_unknown_task",
        set_(lambda d: d["failed_attempts"][0], "related_task_id", fid("task", 999)),
        "(root)",
        "refers to unknown task",
    ),
    ("duplicate_file_path", _duplicate_file_path, "(root)", "important file paths must be unique"),
    ("duplicate_tech_names", _duplicate_tech_names, "(root)", "tech stack names must be unique"),
]


def test_there_are_at_least_25_invalid_cases() -> None:
    assert len(CASES) >= 25


@pytest.mark.parametrize(
    ("mutate", "location", "message"), [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_invalid_content_is_rejected(
    content_data: Data, mutate: Callable[[Data], None], location: str, message: str
) -> None:
    mutate(content_data)

    with pytest.raises(ValidationError) as info:
        ContextContent.model_validate(content_data)

    problems = describe_validation_error(info.value)
    matching = [p for p in problems if p.startswith(location) and message in p]
    assert matching, f"expected '{location}…: …{message}…' in:\n" + "\n".join(problems)

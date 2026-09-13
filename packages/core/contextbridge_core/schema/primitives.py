"""Primitive types shared by every ContextBridge schema model (PLAN §7.1, ADR-003, ADR-013)."""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Annotated, Final, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
)

from contextbridge_core.schema.text import (
    lenient_text,
    normalize_rel_path,
    require_content,
    validate_text,
)

SCHEMA_VERSION: Final = "1.0"

# ---------------------------------------------------------------------------- enumerations
Priority = Literal["critical", "high", "medium", "low"]
PRIORITY_RANK: Final[dict[str, int]] = {"low": 0, "medium": 1, "high": 2, "critical": 3}
AgentKind = Literal["claude", "chatgpt", "codex", "gemini", "cursor", "copilot", "other", "human"]
SourceKind = Literal[
    "manual", "import", "mcp", "restore", "file_import", "conflict_resolution", "system"
]
TaskStatus = Literal["pending", "active", "blocked", "done", "dropped"]
SectionName = Literal[
    "tech_stack",
    "requirements",
    "constraints",
    "current_state",
    "next_actions",
    "preferences",
    "tasks",
    "decisions",
    "failed_attempts",
    "bugs",
    "important_files",
]
ConflictKind = Literal[
    "decision_value",
    "task_status",
    "bug_status",
    "goal",
    "description",
    "architecture",
    "environment",
    "tech_vs_decision",
    "failure_repeat",
]
TokenMethod = Literal["heuristic_v1", "tiktoken_cl100k", "anthropic_count_tokens"]
HandoffTarget = Literal["claude", "chatgpt", "gemini", "cursor", "generic"]

# ---------------------------------------------------------------------------- identifiers
ID_PREFIXES: Final[frozenset[str]] = frozenset(
    {
        # context items
        "task", "dec", "fail", "bug", "req", "con", "st", "nxt", "pref", "tech", "file", "cmp",
        # system entities
        "ses", "prj", "ver", "usr", "tok", "cfl", "prp", "imp", "hof", "gsn", "job", "llm",
        "aud", "lnk", "rft",
    }
)  # fmt: skip
ITEM_ID_PATTERN: Final = r"^[a-z]{2,4}_[0-9A-HJKMNP-TV-Z]{26}$"
ItemId = Annotated[str, StringConstraints(pattern=ITEM_ID_PATTERN)]

EnvVarName = Annotated[str, StringConstraints(pattern=r"^[A-Z_][A-Z0-9_]{0,63}$")]
DecisionKey = Annotated[
    str, StringConstraints(max_length=64, pattern=r"^[a-z0-9]+(\.[a-z0-9_]+){0,2}$")
]
ProjectSlug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
GitSha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,64}$")]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


# ---------------------------------------------------------------------------- timestamps
def _as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _format_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


UTCDateTime = Annotated[
    AwareDatetime,
    AfterValidator(_as_utc),
    PlainSerializer(_format_utc, return_type=str, when_used="json"),
]

# ---------------------------------------------------------------------------- strict text
# Strict text: NFC, trimmed, hidden/control characters rejected, must not be empty.
_STRICT = AfterValidator(validate_text)
_CONTENT = AfterValidator(require_content)

Text40 = Annotated[str, Field(min_length=1, max_length=40), _STRICT, _CONTENT]
Text80 = Annotated[str, Field(min_length=1, max_length=80), _STRICT, _CONTENT]
Text100 = Annotated[str, Field(min_length=1, max_length=100), _STRICT, _CONTENT]
Text120 = Annotated[str, Field(min_length=1, max_length=120), _STRICT, _CONTENT]
Text200 = Annotated[str, Field(min_length=1, max_length=200), _STRICT, _CONTENT]
Text280 = Annotated[str, Field(min_length=1, max_length=280), _STRICT, _CONTENT]
Text300 = Annotated[str, Field(min_length=1, max_length=300), _STRICT, _CONTENT]
Text500 = Annotated[str, Field(min_length=1, max_length=500), _STRICT, _CONTENT]
Text1000 = Annotated[str, Field(min_length=1, max_length=1000), _STRICT, _CONTENT]
Text2000 = Annotated[str, Field(min_length=1, max_length=2000), _STRICT, _CONTENT]
Text4000 = Annotated[str, Field(min_length=1, max_length=4000), _STRICT, _CONTENT]

# Strict text that may be empty (single-valued documents such as the goal).
BlankText2000 = Annotated[str, Field(max_length=2000), _STRICT]
BlankText3000 = Annotated[str, Field(max_length=3000), _STRICT]

# ---------------------------------------------------------------------------- lenient text
# Lenient candidate text (ExtractionResult only): sanitized and truncated, never rejected for
# hidden characters. Findings are reported separately by the ingestion pipeline (ADR-013).
CandText40 = Annotated[str, BeforeValidator(lenient_text(40)), Field(min_length=1, max_length=40)]
CandText64 = Annotated[str, BeforeValidator(lenient_text(64)), Field(min_length=1, max_length=64)]
CandText80 = Annotated[str, BeforeValidator(lenient_text(80)), Field(min_length=1, max_length=80)]
CandText200 = Annotated[
    str, BeforeValidator(lenient_text(200)), Field(min_length=1, max_length=200)
]
CandText280 = Annotated[
    str, BeforeValidator(lenient_text(280)), Field(min_length=1, max_length=280)
]
CandText500 = Annotated[
    str, BeforeValidator(lenient_text(500)), Field(min_length=1, max_length=500)
]
CandText1000 = Annotated[
    str, BeforeValidator(lenient_text(1000)), Field(min_length=1, max_length=1000)
]
CandText1024 = Annotated[
    str, BeforeValidator(lenient_text(1024)), Field(min_length=1, max_length=1024)
]
CandText2000 = Annotated[
    str, BeforeValidator(lenient_text(2000)), Field(min_length=1, max_length=2000)
]
CandText4000 = Annotated[
    str, BeforeValidator(lenient_text(4000)), Field(min_length=1, max_length=4000)
]

# ---------------------------------------------------------------------------- paths
RelPath = Annotated[str, Field(min_length=1, max_length=1024), AfterValidator(normalize_rel_path)]


# ---------------------------------------------------------------------------- base models
class CBModel(BaseModel):
    """Base for strict models: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", validate_default=True)


class CandidateModel(BaseModel):
    """Base for LLM candidate models: unknown fields are ignored (dropped), not trusted."""

    model_config = ConfigDict(extra="ignore", validate_default=True)


def expect_prefix(value: str | None, prefix: str, field_name: str) -> None:
    """Raise if an ID reference does not point at the expected entity type."""
    if value is not None and not value.startswith(f"{prefix}_"):
        raise ValueError(f"{field_name} must be a '{prefix}_' id, got {value!r}")


def sorted_unique(values: Iterable[str]) -> list[str]:
    """Deduplicate and sort values that are semantically a set (canonical form, ADR-004)."""
    return sorted(set(values))

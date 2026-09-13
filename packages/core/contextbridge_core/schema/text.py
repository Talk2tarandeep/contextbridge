"""Text hygiene for every string in the schema (PLAN §7.8, ADR-013).

Two policies:

* ``validate_text`` is **strict**. Stored content, API input, and portable packages must already be
  clean, so hidden or control characters are rejected rather than silently removed. That keeps
  tampering (for example a bidi override inside a package) visible.
* ``sanitize_text`` is **lenient**. It is used at the ingestion boundary and for LLM candidate
  output: it removes the characters, truncates, and reports what it found so the injection
  scanner can flag the content.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

# Bidirectional embedding/override/isolate controls used in "Trojan Source" style attacks.
BIDI_CHARS: frozenset[str] = frozenset(
    chr(code) for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))
)
# Zero-width characters that can hide text from human reviewers.
ZERO_WIDTH_CHARS: frozenset[str] = frozenset("\u200b\u200c\u200d\u2060\ufeff")

_ALLOWED_CONTROL = frozenset("\n\t")
_EXCESS_BLANK_LINES = re.compile(r"\n{4,}")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")
ELLIPSIS = "…"
MAX_PATH_LENGTH = 1024


def char_problem(ch: str) -> str | None:
    """Return why a character is not allowed in stored text, or None if it is fine."""
    if ch in BIDI_CHARS:
        return "bidi_override"
    if ch in ZERO_WIDTH_CHARS:
        return "zero_width"
    if ch == "\x00":
        return "nul"
    if ch in _ALLOWED_CONTROL:
        return None
    if unicodedata.category(ch) == "Cc":
        return "control"
    return None


def _normalize(value: str) -> str:
    unified = value.replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", unified)


def _tidy(value: str) -> str:
    return _EXCESS_BLANK_LINES.sub("\n\n\n", value.strip())


def validate_text(value: str) -> str:
    """Strictly validate and normalize a string (NFC, LF line endings, trimmed)."""
    text = _normalize(value)
    for position, ch in enumerate(text):
        problem = char_problem(ch)
        if problem is not None:
            label = problem.replace("_", " ")
            raise ValueError(
                f"contains a disallowed {label} character U+{ord(ch):04X} at position {position}"
            )
    return _tidy(text)


def require_content(value: str) -> str:
    """Reject strings that are empty after normalization."""
    if not value:
        raise ValueError("must not be empty or whitespace only")
    return value


@dataclass(frozen=True)
class TextFinding:
    """A hidden or control character removed by ``sanitize_text``."""

    kind: str
    codepoint: str
    position: int


@dataclass(frozen=True)
class SanitizedText:
    text: str
    findings: tuple[TextFinding, ...] = field(default=())
    truncated: bool = False


def sanitize_text(value: str, *, max_length: int | None = None) -> SanitizedText:
    """Remove disallowed characters, tidy whitespace, and truncate with an ellipsis."""
    text = _normalize(value)
    kept: list[str] = []
    findings: list[TextFinding] = []
    for position, ch in enumerate(text):
        problem = char_problem(ch)
        if problem is None:
            kept.append(ch)
        else:
            findings.append(TextFinding(problem, f"U+{ord(ch):04X}", position))
    cleaned = _tidy("".join(kept))
    truncated = False
    if max_length is not None and len(cleaned) > max_length:
        cleaned = cleaned[: max_length - 1].rstrip() + ELLIPSIS
        truncated = True
    return SanitizedText(cleaned, tuple(findings), truncated)


def lenient_text(max_length: int) -> Callable[[object], object]:
    """Build a before-validator that sanitizes and truncates candidate text."""

    def _clean(value: object) -> object:
        if isinstance(value, str):
            return sanitize_text(value, max_length=max_length).text
        return value

    return _clean


def normalize_rel_path(value: str) -> str:
    """Normalize a repository-relative POSIX path, rejecting anything that could escape the repo.

    ContextBridge never reads file contents (PLAN §18.6); this keeps stored paths safe to display
    and to use for existence checks inside the repository root.
    """
    if any(char_problem(ch) or ch in _ALLOWED_CONTROL for ch in value):
        raise ValueError("path contains control, NUL, bidi, or zero-width characters")
    raw = value.strip().replace("\\", "/")
    if not raw:
        raise ValueError("path must not be empty")
    if raw.startswith("/"):
        raise ValueError("path must be relative to the repository root, not absolute")
    if _WINDOWS_DRIVE.match(raw):
        raise ValueError("path must not start with a drive letter")
    if raw.startswith("~"):
        raise ValueError("path must not start with '~'")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if ".." in parts:
        raise ValueError("path must not contain '..' segments")
    if not parts:
        raise ValueError("path must not be empty")
    normalized = unicodedata.normalize("NFC", "/".join(parts))
    if len(normalized) > MAX_PATH_LENGTH:
        raise ValueError(f"path must be at most {MAX_PATH_LENGTH} characters")
    return normalized

"""Bounded JSON loading and human-readable validation errors (PLAN §7.8, T9)."""

import json
from typing import Any, Final

from pydantic import ValidationError

MAX_PACKAGE_BYTES: Final = 5 * 1024 * 1024
MAX_JSON_DEPTH: Final = 20


class PayloadError(ValueError):
    """The payload is too large, too deeply nested, or not valid JSON."""


def _depth(value: Any) -> int:
    """Maximum nesting depth of a decoded JSON value (iterative, so it cannot overflow)."""
    deepest = 0
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        if isinstance(current, dict):
            deepest = max(deepest, depth)
            stack.extend((child, depth + 1) for child in current.values())
        elif isinstance(current, list):
            deepest = max(deepest, depth)
            stack.extend((child, depth + 1) for child in current)
    return deepest


def load_json_limited(
    data: bytes | str,
    *,
    max_bytes: int = MAX_PACKAGE_BYTES,
    max_depth: int = MAX_JSON_DEPTH,
) -> Any:
    """Decode JSON only if it is within the size and nesting limits."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    if len(raw) > max_bytes:
        raise PayloadError(f"payload is {len(raw):,} bytes; the limit is {max_bytes:,} bytes")
    try:
        value = json.loads(raw)
    except RecursionError as exc:
        raise PayloadError(f"JSON nesting is deeper than the limit of {max_depth}") from exc
    except UnicodeDecodeError as exc:
        raise PayloadError("payload is not valid UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise PayloadError(
            f"invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})"
        ) from exc
    depth = _depth(value)
    if depth > max_depth:
        raise PayloadError(f"JSON nesting depth is {depth}; the limit is {max_depth}")
    return value


def describe_validation_error(exc: ValidationError) -> list[str]:
    """One line per problem, as '<location>: <message>', for CLI output and API envelopes."""
    lines: list[str] = []
    for error in exc.errors(include_url=False):
        location = ".".join(str(part) for part in error["loc"]) or "(root)"
        lines.append(f"{location}: {error['msg']}")
    return lines

"""The priority system (PLAN §8)."""

import pytest

from contextbridge_core.domain.priority import cap_hint, compute_priority


@pytest.mark.parametrize(
    ("hint", "capped"),
    [("low", "low"), ("medium", "medium"), ("high", "high"), ("critical", "high")],
)
def test_hints_are_capped_at_high(hint: str, capped: str) -> None:
    """Acceptance (5): an LLM priority hint of critical is capped at high."""
    assert cap_hint(hint) == capped  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("floor", "hint", "expected"),
    [
        ("low", None, "low"),
        ("medium", None, "medium"),
        ("low", "high", "high"),
        ("low", "critical", "high"),  # the hint is capped, then combined with the floor
        ("critical", "low", "critical"),  # the floor always wins if it is already higher
        ("high", "medium", "high"),
    ],
)
def test_compute_priority_is_the_higher_of_floor_and_capped_hint(
    floor: str, hint: str | None, expected: str
) -> None:
    assert compute_priority(floor, hint) == expected  # type: ignore[arg-type]

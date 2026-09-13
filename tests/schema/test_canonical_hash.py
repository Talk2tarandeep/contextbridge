"""Acceptance (3): the canonical content hash is stable across runs, key orders and list orders."""

import json
import os
import random
import subprocess
import sys
from typing import Any

from contextbridge_core.schema import ITEM_SECTIONS, ContextContent, content_hash
from tests.conftest import CONTENT_FIXTURE


def _hash(data: dict[str, Any]) -> str:
    return content_hash(ContextContent.model_validate(data))


def _reverse_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _reverse_keys(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [_reverse_keys(item) for item in value]
    return value


def test_hash_ignores_key_order(content_data: dict[str, Any]) -> None:
    assert _hash(_reverse_keys(content_data)) == _hash(content_data)


def test_hash_ignores_item_order(content_data: dict[str, Any]) -> None:
    original = _hash(content_data)
    rng = random.Random(1234)
    for section in ITEM_SECTIONS:
        rng.shuffle(content_data[section])
    rng.shuffle(content_data["architecture"]["components"])
    assert _hash(content_data) == original


def test_hash_ignores_order_of_set_like_lists(content_data: dict[str, Any]) -> None:
    original = _hash(content_data)
    content_data["environment"]["env_var_names"].reverse()
    content_data["environment"]["services"].reverse()
    for task in content_data["tasks"]:
        task["related_files"].reverse()
    assert _hash(content_data) == original


def test_hash_ignores_unicode_normalization_form(content_data: dict[str, Any]) -> None:
    content_data["preferences"][0]["text"] = "Prefer small, typed pull requests — café style."
    composed = _hash(content_data)
    content_data["preferences"][0]["text"] = (
        "Prefer small, typed pull requests \u2014 cafe\u0301 style."
    )
    assert _hash(content_data) == composed


def test_hash_changes_when_meaning_changes(content_data: dict[str, Any]) -> None:
    original = _hash(content_data)
    content_data["tasks"][0]["title"] = "Design the system architecture (v2)"
    assert _hash(content_data) != original


def test_hash_respects_order_of_ordered_lists(content_data: dict[str, Any]) -> None:
    original = _hash(content_data)
    decision = next(d for d in content_data["decisions"] if d["key"] == "database.primary")
    decision["alternatives"].reverse()
    assert _hash(content_data) != original


def test_hash_is_stable_across_interpreter_runs(content_data: dict[str, Any]) -> None:
    expected = _hash(content_data)
    for seed in ("0", "1", "random"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "contextbridge_core.schema",
                "validate",
                "content",
                str(CONTENT_FIXTURE),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        line = next(ln for ln in result.stdout.splitlines() if "content_hash:" in ln)
        assert line.split("content_hash:")[1].strip() == expected


def test_fixture_meta_hash_matches_recomputed_hash(snapshot_data: dict[str, Any]) -> None:
    content = ContextContent.model_validate(snapshot_data["content"])
    assert snapshot_data["meta"]["content_hash"] == content_hash(content)
    assert json.loads(CONTENT_FIXTURE.read_text(encoding="utf-8")) == snapshot_data["content"]

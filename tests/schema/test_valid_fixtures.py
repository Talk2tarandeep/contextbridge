"""Acceptance (1): the SentinelPay content, snapshot, package and ExtractionResult validate."""

from typing import Any

from contextbridge_core.schema import (
    ContextContent,
    ContextPackage,
    ContextSnapshot,
    ExtractionResult,
    content_hash,
)

EXPECTED_SECTION_SIZES = {
    "tech_stack": 6,
    "requirements": 3,
    "constraints": 2,
    "current_state": 2,
    "next_actions": 1,
    "preferences": 1,
    "tasks": 6,
    "decisions": 5,
    "failed_attempts": 1,
    "bugs": 1,
    "important_files": 5,
}


def test_content_fixture_validates(content_data: dict[str, Any]) -> None:
    content = ContextContent.model_validate(content_data)

    assert content.item_count() == sum(EXPECTED_SECTION_SIZES.values())
    for section, size in EXPECTED_SECTION_SIZES.items():
        assert len(content.section(section)) == size, section  # type: ignore[arg-type]
    assert content.project.goal.text.startswith("Detect fraudulent card transactions")


def test_superseded_by_is_derived(content_data: dict[str, Any]) -> None:
    content = ContextContent.model_validate(content_data)
    by_key = {(d.key, d.status): d for d in content.decisions}

    polling = by_key[("realtime.transport", "superseded")]
    websocket = by_key[("realtime.transport", "active")]
    assert websocket.supersedes == polling.id
    assert polling.superseded_by == websocket.id


def test_items_are_in_canonical_order(content_data: dict[str, Any]) -> None:
    content_data["tasks"].reverse()
    content = ContextContent.model_validate(content_data)
    keys = [(t.provenance.created_in_version, t.id) for t in content.tasks]
    assert keys == sorted(keys)


def test_round_trip_is_lossless(content_data: dict[str, Any]) -> None:
    content = ContextContent.model_validate(content_data)
    again = ContextContent.model_validate(content.model_dump(mode="json"))
    assert again == content
    assert content_hash(again) == content_hash(content)


def test_datetimes_serialize_as_utc_z(content_data: dict[str, Any]) -> None:
    dumped = ContextContent.model_validate(content_data).model_dump(mode="json")
    assert dumped["tasks"][0]["status_changed_at"].endswith("Z")


def test_non_utc_offsets_are_normalized_to_utc(content_data: dict[str, Any]) -> None:
    content_data["tasks"][0]["status_changed_at"] = "2026-09-01T16:30:00+05:30"
    content = ContextContent.model_validate(content_data)
    dumped = content.model_dump(mode="json")
    changed = next(t for t in dumped["tasks"] if t["id"] == content_data["tasks"][0]["id"])
    assert changed["status_changed_at"] == "2026-09-01T11:00:00Z"


def test_snapshot_fixture_validates(snapshot_data: dict[str, Any]) -> None:
    snapshot = ContextSnapshot.model_validate(snapshot_data)
    assert snapshot.meta.version == 4
    assert snapshot.meta.content_hash == content_hash(snapshot.content)
    assert snapshot.meta.token_estimate.is_estimate is True


def test_package_fixture_validates(package_data: dict[str, Any]) -> None:
    package = ContextPackage.model_validate(package_data)
    assert package.integrity.content_hash == content_hash(package.content)
    assert package.live.git is not None
    assert package.live.git.findings[0].code == "DONE_TASK_UNCOMMITTED"
    assert package.handoff is not None and package.handoff.target == "chatgpt"


def test_extraction_fixture_validates(extraction_data: dict[str, Any]) -> None:
    result = ExtractionResult.model_validate(extraction_data)
    assert result.candidate_count() == 5
    assert result.decisions[0].change_type == "reaffirm"
    assert result.tasks[0].evidence.position.chunk == 0

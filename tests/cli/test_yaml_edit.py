"""``cb edit``'s pure YAML <-> ``ContextOp`` round-trip (PLAN §16.3), independent of the
database."""

from typing import Any

import pytest

from contextbridge_cli.yaml_edit import dump_content_for_edit, ops_from_edit, parse_edited_content
from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.ops import AddItem, ArchiveItem, SetDocument, UpdateItemFields


@pytest.fixture
def content(content_data: dict[str, Any]) -> ContextContent:
    return ContextContent.model_validate(content_data)


def test_no_edits_produce_no_ops(content: ContextContent) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    assert ops_from_edit(content, edited) == []


def test_editing_the_goal_produces_a_set_document_op(content: ContextContent) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    edited["goal"] = "A brand new goal."

    ops = ops_from_edit(content, edited)

    assert len(ops) == 1
    (op,) = ops
    assert isinstance(op, SetDocument)
    assert op.field == "goal"
    assert op.value == {"text": "A brand new goal."}


def test_adding_a_task_with_no_id_produces_an_add_item_op(content: ContextContent) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    edited["tasks"].append({"title": "A brand new task", "status": "pending"})

    ops = ops_from_edit(content, edited)

    add_ops = [op for op in ops if isinstance(op, AddItem)]
    assert len(add_ops) == 1
    assert add_ops[0].section == "tasks"
    assert add_ops[0].fields["title"] == "A brand new task"


def test_removing_a_task_produces_an_archive_item_op(content: ContextContent) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    removed_id = edited["tasks"][0]["id"]
    edited["tasks"] = edited["tasks"][1:]

    ops = ops_from_edit(content, edited)

    assert len(ops) == 1
    (op,) = ops
    assert isinstance(op, ArchiveItem)
    assert op.section == "tasks"
    assert op.id == removed_id


def test_changing_one_field_produces_an_update_item_fields_op_with_only_that_field(
    content: ContextContent,
) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    target = edited["tasks"][1]
    target["title"] = "A retitled task"

    ops = ops_from_edit(content, edited)

    assert len(ops) == 1
    (op,) = ops
    assert isinstance(op, UpdateItemFields)
    assert op.section == "tasks"
    assert op.id == target["id"]
    assert op.fields == {"title": "A retitled task"}


def test_adding_a_new_architecture_component_without_an_id_is_refused(
    content: ContextContent,
) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    edited["architecture"]["components"].append(
        {"name": "new-service", "description": "A new component with no id."}
    )

    with pytest.raises(ContextBridgeError, match="new architecture component"):
        ops_from_edit(content, edited)


def test_editing_an_existing_architecture_component_is_allowed(content: ContextContent) -> None:
    text = dump_content_for_edit(content)
    edited = parse_edited_content(text)
    edited["architecture"]["components"][0]["description"] = "An updated description."

    ops = ops_from_edit(content, edited)

    assert len(ops) == 1
    (op,) = ops
    assert isinstance(op, SetDocument)
    assert op.field == "architecture"

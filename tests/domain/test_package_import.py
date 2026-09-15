"""``domain.package_import`` (PLAN §7.7): a package's content turned into an ``ExtractionResult``
the ordinary §9 ``merge`` classifier can read, exactly like ``agent_changes_to_extraction`` does
for MCP. Secrets in any text field are redacted here, same as stage 2 of the ordinary import
pipeline (PLAN §7.7: "every text field is re-scanned for injection and secrets").
"""

from datetime import UTC, datetime

from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.domain.package_import import package_content_to_extraction
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.ops import AddItem, SetDocument, SupersedeDecision
from tests.helpers import fake_secret

NOW = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)


def ctx(version: int) -> OpContext:
    return OpContext(version=version, now=NOW, source_kind="manual")


def test_tasks_and_goal_convert_with_evidence_from_their_own_text() -> None:
    content = apply_ops(
        ContextContent(),
        [
            SetDocument(field="goal", value={"text": "Ship the MVP"}),
            AddItem(section="tasks", fields={"title": "Implement billing", "status": "active"}),
        ],
        ctx(2),
    )
    extraction = package_content_to_extraction(content)
    assert extraction.goal is not None
    assert extraction.goal.text == "Ship the MVP"
    (task,) = extraction.tasks
    assert task.title == "Implement billing"
    assert task.status == "active"


def test_only_active_decisions_convert_not_the_superseded_chain() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={
                    "key": "db.primary", "decision": "Use SQLite", "value_norm": "sqlite",
                },
            )
        ],
        ctx(2),
    )  # fmt: skip
    (old,) = content.decisions
    content = apply_ops(
        content,
        [
            SupersedeDecision(
                old_id=old.id,
                new_fields={
                    "key": "db.primary", "decision": "Use PostgreSQL", "value_norm": "postgresql",
                },
            )
        ],
        ctx(3),
    )  # fmt: skip
    assert {d.status for d in content.decisions} == {"active", "superseded"}

    extraction = package_content_to_extraction(content)
    (decision,) = extraction.decisions
    assert decision.value == "postgresql"


def test_a_secret_in_a_task_title_is_redacted() -> None:
    secret = fake_secret("aws_access_key")
    content = apply_ops(
        ContextContent(),
        [AddItem(section="tasks", fields={"title": f"Rotate key {secret}", "status": "active"})],
        ctx(2),
    )
    extraction = package_content_to_extraction(content)
    (task,) = extraction.tasks
    assert secret not in task.title
    assert "REDACTED" in task.title


def test_a_secret_in_a_decision_reason_is_redacted() -> None:
    secret = fake_secret("github_pat")
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="decisions",
                fields={
                    "key": "ci.token", "decision": "Use a PAT for CI", "value_norm": "pat",
                    "reason": f"Generated {secret} for the pipeline",
                },
            )
        ],
        ctx(2),
    )  # fmt: skip
    extraction = package_content_to_extraction(content)
    (decision,) = extraction.decisions
    assert decision.reason is not None
    assert secret not in decision.reason
    assert "REDACTED" in decision.reason


def test_important_files_and_tech_stack_convert() -> None:
    content = apply_ops(
        ContextContent(),
        [
            AddItem(
                section="important_files",
                fields={"path": "backend/main.py", "purpose": "Entry point"},
            ),
            AddItem(
                section="tech_stack",
                fields={"name": "FastAPI", "category": "framework"},
            ),
        ],
        ctx(2),
    )
    extraction = package_content_to_extraction(content)
    assert extraction.important_files[0].path == "backend/main.py"
    assert extraction.tech_stack[0].name == "FastAPI"


def test_an_empty_project_converts_to_an_empty_extraction() -> None:
    extraction = package_content_to_extraction(ContextContent())
    assert extraction.candidate_count() == 0

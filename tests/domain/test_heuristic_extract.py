"""PLAN §9.1's ``HeuristicProvider`` parser: the session-summary template and the line-marker
fallback for free-form text."""

from pathlib import Path

from contextbridge_core.domain.heuristic_extract import heuristic_extract

FIXTURE = Path(__file__).parent.parent / "fixtures" / "conversations" / "sentinelpay_session1.md"


def test_the_sentinelpay_fixture_produces_every_expected_section() -> None:
    result = heuristic_extract(FIXTURE.read_text(encoding="utf-8"))
    assert result.goal is not None and "SentinelPay" in result.goal.text
    assert len(result.requirements) == 2
    assert len(result.decisions) == 2
    assert {d.key for d in result.decisions} == {"database.primary", "auth.method"}
    assert len(result.tasks) == 4
    statuses = {t.title: t.status for t in result.tasks}
    assert statuses["Deploy to staging"] == "blocked"
    blocked = next(t for t in result.tasks if t.title == "Deploy to staging")
    assert blocked.blocked_reason is not None and "infra team" in blocked.blocked_reason
    assert len(result.failed_attempts) == 1
    assert len(result.bugs) == 1
    assert len(result.next_actions) == 1
    assert result.next_actions[0].related_task_title == "Implement JWT auth middleware"
    assert len(result.tech_stack) == 2
    assert len(result.important_files) == 1


def test_evidence_order_is_stable_and_increasing() -> None:
    result = heuristic_extract(FIXTURE.read_text(encoding="utf-8"))
    orders = [candidate.evidence.position.order for candidate in result.tasks]
    assert orders == sorted(orders)
    assert len(set(orders)) == len(orders)


def test_ordinary_free_form_chat_captures_little() -> None:
    chat = "User: hey how's it going\nAssistant: pretty good, working on the API today."
    result = heuristic_extract(chat)
    assert result.candidate_count() == 0


def test_line_markers_are_recognized_in_free_form_text() -> None:
    chat = (
        "Some free-form notes.\n"
        "Decision: use PostgreSQL for the ledger\n"
        "TODO: write the auth middleware\n"
        "Done: set up the project skeleton\n"
        "Bug: login crashes on empty password\n"
        "Tried: polling every 5 seconds\n"
        "Failed: rate limiting broke under load\n"
    )
    result = heuristic_extract(chat)
    assert len(result.decisions) == 1
    assert len(result.tasks) == 2
    assert {t.status for t in result.tasks} == {"pending", "done"}
    assert len(result.bugs) == 1
    assert len(result.failed_attempts) == 2


def test_a_decision_bullet_without_a_key_leaves_it_for_merge_to_infer() -> None:
    text = "## Decisions\n- Use Redis for caching sessions\n"
    (decision,) = heuristic_extract(text).decisions
    assert decision.key is None
    assert "Redis" in decision.decision


def test_requirement_category_prefix_is_parsed() -> None:
    text = "## Requirements\n- [non_functional] Must respond within 300ms\n- Must support SSO\n"
    reqs = heuristic_extract(text).requirements
    assert reqs[0].category == "non_functional"
    assert reqs[1].category is None

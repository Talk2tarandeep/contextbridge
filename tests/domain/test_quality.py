"""``domain.quality`` (PLAN §13, PLAN §19 Phase 12 acceptance (3)): every dimension's scoring rule,
hand-computed against small fixtures, plus the weighted-average roll-up and the two penalties.
"""

from datetime import UTC, datetime, timedelta

from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.domain.quality import (
    compute_content_dimensions,
    compute_content_score,
    compute_quality,
)
from contextbridge_core.ids import new_id
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.live import GitFinding, GitStateSummary
from contextbridge_core.schema.ops import AddItem, SetDocument

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)


def ctx(version: int, when: datetime = NOW) -> OpContext:
    return OpContext(version=version, now=when, source_kind="manual")


def _dims(content: ContextContent, session_count: int = 5) -> dict[str, tuple[int, list[str]]]:
    return {
        d.name: (d.score, d.reasons)
        for d in compute_content_dimensions(content, NOW, session_count)
    }


# ------------------------------------------------------------------ empty content, young project


def test_empty_content_each_dimension_hand_computed() -> None:
    dims = _dims(ContextContent(), session_count=0)
    assert dims["goal_clarity"] == (0, ["No goal is set.", "No project description is set."])
    assert dims["current_state"][0] == 0
    assert dims["tasks"][0] == 50  # vacuously: no active task violates neither sub-rule
    assert dims["next_action"][0] == 0
    assert dims["decisions"] == (40, ["No active decisions."])
    # No failures recorded, but the project is young (< 3 sessions) -> neutral, not 0.
    assert dims["failure_memory"] == (70, ["No failed attempts yet, but the project is young."])


def test_empty_content_score_matches_the_weighted_average() -> None:
    # (15*0 + 15*0 + 15*50 + 15*0 + 15*40 + 10*70) / 85 = 2050 / 85 = 24.117... -> 24
    assert compute_content_score(ContextContent(), NOW, session_count=0) == 24


def test_no_failures_and_a_mature_project_scores_zero_not_neutral() -> None:
    dims = _dims(ContextContent(), session_count=5)
    assert dims["failure_memory"] == (
        0,
        ["No failed attempts recorded despite several sessions."],
    )


# ------------------------------------------------------------------ a perfect, well-formed project


def _well_formed_content() -> ContextContent:
    content = ContextContent()
    content = apply_ops(
        content,
        [
            SetDocument(
                field="goal",
                value={"text": "Ship a secure MVP of SentinelPay for enterprise customers."},
            ),
            SetDocument(field="description", value={"text": "A payments platform."}),
            SetDocument(
                field="architecture", value={"summary": "A modular monolith.", "components": []}
            ),
            SetDocument(
                field="environment",
                value={"services": ["postgres"], "runtimes": {"python": "3.12"}},
            ),
        ],
        ctx(2),
    )
    content = apply_ops(
        content,
        [
            AddItem(section="current_state", fields={"text": "Auth is done; billing is next."}),
            AddItem(
                section="tasks",
                fields={
                    "title": "Implement billing",
                    "status": "active",
                    "related_files": ["apps/api/billing.py"],
                },
            ),
        ],
        ctx(3),
    )
    (task,) = [t for t in content.tasks if t.status == "active"]
    content = apply_ops(
        content,
        [
            AddItem(
                section="next_actions",
                fields={"text": "Write the billing webhook handler", "related_task_id": task.id},
            ),
            AddItem(
                section="decisions",
                fields={
                    "key": "database.primary",
                    "decision": "Use PostgreSQL",
                    "reason": "Strong consistency",
                    "alternatives": ["MongoDB"],
                },
            ),
            AddItem(
                section="failed_attempts",
                fields={
                    "attempt": "Polling every 5s",
                    "outcome": "rejected",
                    "reason": "Too slow",
                    "recommendation": "Use webhooks",
                },
            ),
        ],
        ctx(4),
    )
    return content


def test_a_well_formed_project_scores_100_on_every_dimension() -> None:
    dims = _dims(_well_formed_content())
    assert dims["goal_clarity"][0] == 100
    assert dims["current_state"][0] == 100
    assert dims["tasks"][0] == 100
    assert dims["next_action"][0] == 100
    assert dims["decisions"][0] == 100
    assert dims["failure_memory"][0] == 100
    assert compute_content_score(_well_formed_content(), NOW, session_count=5) == 100


def test_compute_quality_without_a_repo_makes_score_equal_content_score() -> None:
    report = compute_quality(
        _well_formed_content(),
        git=None,
        unresolved_conflicts=0,
        has_stale_pending_proposal=False,
        session_count=5,
        now=NOW,
    )
    assert report.score == report.content_score == 100
    assert report.penalty == 0
    assert {d.name for d in report.dimensions} == {
        "goal_clarity",
        "current_state",
        "tasks",
        "next_action",
        "decisions",
        "failure_memory",
    }


# ------------------------------------------------------------------ a degraded project


def _degraded_content() -> ContextContent:
    content = ContextContent()
    content = apply_ops(content, [SetDocument(field="goal", value={"text": "Fix bugs"})], ctx(2))
    content = apply_ops(
        content,
        [
            AddItem(
                section="tasks",
                fields={"title": "Old task", "status": "active"},
            )
        ],
        ctx(3, when=NOW - timedelta(days=20)),  # stale: untouched for 20 > 14 days
    )
    content = apply_ops(
        content,
        [
            AddItem(section="next_actions", fields={"text": "Ping the API"}),  # 3 words, unlinked
            AddItem(
                section="decisions",
                fields={
                    "key": "cache.provider",
                    "decision": "Use Redis",
                    "reason": "Fast",
                },
            ),
            AddItem(
                section="decisions",
                fields={"key": "queue.provider", "decision": "Use SQS"},
            ),
            AddItem(
                section="failed_attempts",
                fields={
                    "attempt": "Long polling",
                    "outcome": "rejected",
                    "reason": "Too slow",
                    "recommendation": "Use webhooks",
                },
            ),
            AddItem(
                section="failed_attempts",
                fields={"attempt": "Retried forever", "outcome": "abandoned"},
            ),
        ],
        ctx(4),
    )
    return content


def test_a_degraded_project_reports_partial_credit_and_reasons() -> None:
    dims = _dims(_degraded_content())
    assert dims["goal_clarity"] == (
        60,
        ["Goal is only 2 word(s); 8+ earns a clarity bonus.", "No project description is set."],
    )
    assert dims["current_state"][0] == 0
    tasks_score, tasks_reasons = dims["tasks"]
    assert tasks_score == 50  # active exists (50), stale (+0), no related_files (+0)
    assert any("untouched for over 14 days" in r for r in tasks_reasons)
    assert any("Only 0 of 1" in r for r in tasks_reasons)
    assert dims["next_action"] == (
        60,
        ["No active next action is linked to a task or has 6+ words."],
    )
    decisions_score, decisions_reasons = dims["decisions"]
    assert decisions_score == 35  # 70*0.5 (1/2 has a reason) + 30*0 (0/2 has alternatives)
    assert any("1 of 2 active decision(s) have no reason" in r for r in decisions_reasons)
    assert any("2 of 2 active decision(s) list no alternatives" in r for r in decisions_reasons)
    failure_score, failure_reasons = dims["failure_memory"]
    assert failure_score == 75  # 50 + 50*0.5 (1/2 has both a reason and a recommendation)
    assert any("1 of 2 failed attempt(s)" in r for r in failure_reasons)


def test_degraded_content_score_is_45() -> None:
    # (15*60 + 15*0 + 15*50 + 15*60 + 15*35 + 10*75) / 85 = 3825 / 85 = 45.0
    assert compute_content_score(_degraded_content(), NOW, session_count=5) == 45


def test_git_consistency_and_penalties_hand_computed() -> None:
    git = GitStateSummary(
        snapshot_id=new_id("gsn"),
        taken_at=NOW,
        origin="server",
        findings=[
            GitFinding(
                code="DONE_TASK_UNCOMMITTED",
                severity="warning",
                message="w",
                paths=[],
                related_item_ids=[],
            ),
            GitFinding(
                code="REPO_UNAVAILABLE",
                severity="error",
                message="e",
                paths=[],
                related_item_ids=[],
            ),
        ],
    )
    report = compute_quality(
        _degraded_content(),
        git=git,
        unresolved_conflicts=3,
        has_stale_pending_proposal=True,
        session_count=5,
        now=NOW,
    )
    git_dim = next(d for d in report.dimensions if d.name == "git_consistency")
    assert git_dim.score == 45  # 100 - 15*1 warning - 40*1 error
    assert report.content_score == 45  # unaffected by Git or penalties
    # weighted avg over all 7 dims is 45.0 too (content avg 45 == git dim's own score 45).
    assert report.penalty == 20  # min(3*5, 20) conflicts + 5 stale-proposal flat
    assert report.score == 25  # 45 - 20


def test_conflict_penalty_is_capped_at_20() -> None:
    report = compute_quality(
        ContextContent(),
        git=None,
        unresolved_conflicts=100,
        has_stale_pending_proposal=False,
        session_count=5,
        now=NOW,
    )
    assert report.penalty == 20

"""``domain.git_findings`` (PLAN §11.3): pure findings from (git facts, context content)."""

from datetime import UTC, datetime

from contextbridge_core.domain.git_findings import (
    compute_counts,
    compute_findings,
    is_ignored_path,
)
from contextbridge_core.domain.ops import OpContext, apply_ops
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.live import CommitSummary, GitFileState
from contextbridge_core.schema.ops import AddItem, SetItemStatus

NOW = datetime(2026, 9, 13, 12, 0, tzinfo=UTC)
SHA_NEW = "c" * 40
SHA_BASELINE = "b" * 40


def _ctx(version: int) -> OpContext:
    return OpContext(version=version, now=NOW, source_kind="manual")


def _add_task(
    content: ContextContent,
    title: str,
    status: str = "pending",
    related_files: list[str] | None = None,
) -> ContextContent:
    fields: dict[str, object] = {"title": title, "status": status}
    if related_files is not None:
        fields["related_files"] = related_files
    if status == "blocked":
        fields["blocked_reason"] = "waiting"
    return apply_ops(content, [AddItem(section="tasks", fields=fields)], _ctx(2))


def _mark_done(content: ContextContent, task_id: str) -> ContextContent:
    return apply_ops(
        content,
        [SetItemStatus(section="tasks", id=task_id, status="done", extra={})],
        _ctx(3),
    )


def _add_bug(content: ContextContent, title: str, status: str = "open") -> ContextContent:
    fields = {"title": title, "severity": "high", "status": status}
    return apply_ops(content, [AddItem(section="bugs", fields=fields)], _ctx(2))


def _add_important_file(content: ContextContent, path: str) -> ContextContent:
    return apply_ops(content, [AddItem(section="important_files", fields={"path": path})], _ctx(2))


def _file(path: str, index: str = ".", worktree: str = "M") -> GitFileState:
    return GitFileState(path=path, index=index, worktree=worktree)


def _commit(sha: str, subject: str) -> CommitSummary:
    return CommitSummary(sha=sha, subject=subject, author_date=NOW)


def _findings(**overrides: object) -> list:
    base = dict(
        content=ContextContent(),
        files=[],
        recent_commits=[],
        commit_files={},
        commits_since_count=None,
        git_head_at_commit=None,
        branch="main",
        previous_branch=None,
        missing_important_file_paths=frozenset(),
    )
    base.update(overrides)
    return compute_findings(**base)  # type: ignore[arg-type]


class TestDoneTaskUncommitted:
    def test_fires_when_a_done_tasks_file_changed(self) -> None:
        content = _add_task(ContextContent(), "Ship auth", related_files=["backend/auth.py"])
        (task,) = content.tasks
        content = _mark_done(content, task.id)

        findings = _findings(content=content, files=[_file("backend/auth.py")])

        codes = [f.code for f in findings]
        assert "DONE_TASK_UNCOMMITTED" in codes
        finding = next(f for f in findings if f.code == "DONE_TASK_UNCOMMITTED")
        assert finding.related_item_ids == [task.id]
        assert "backend/auth.py" in finding.message

    def test_does_not_fire_for_a_pending_task(self) -> None:
        content = _add_task(ContextContent(), "Ship auth", related_files=["backend/auth.py"])

        findings = _findings(content=content, files=[_file("backend/auth.py")])

        assert "DONE_TASK_UNCOMMITTED" not in [f.code for f in findings]

    def test_does_not_fire_when_the_related_file_is_untouched(self) -> None:
        content = _add_task(ContextContent(), "Ship auth", related_files=["backend/auth.py"])
        (task,) = content.tasks
        content = _mark_done(content, task.id)

        findings = _findings(content=content, files=[_file("backend/other.py")])

        assert "DONE_TASK_UNCOMMITTED" not in [f.code for f in findings]


class TestUntrackedChangesNotInContext:
    def test_fires_for_an_unreferenced_file(self) -> None:
        findings = _findings(files=[_file("backend/ws.py")])

        finding = next(f for f in findings if f.code == "UNTRACKED_CHANGES_NOT_IN_CONTEXT")
        assert finding.paths == ["backend/ws.py"]

    def test_does_not_fire_for_a_referenced_file(self) -> None:
        content = _add_task(ContextContent(), "Ship auth", related_files=["backend/auth.py"])

        findings = _findings(content=content, files=[_file("backend/auth.py")])

        assert "UNTRACKED_CHANGES_NOT_IN_CONTEXT" not in [f.code for f in findings]

    def test_ignores_lockfiles_and_vendored_directories(self) -> None:
        findings = _findings(
            files=[
                _file("package-lock.json"),
                _file("apps/web/package-lock.json"),
                _file("node_modules/foo/index.js"),
            ]
        )

        assert "UNTRACKED_CHANGES_NOT_IN_CONTEXT" not in [f.code for f in findings]


class TestIsIgnoredPath:
    def test_lockfile_basenames_are_ignored(self) -> None:
        assert is_ignored_path("poetry.lock")
        assert is_ignored_path("services/api/poetry.lock")

    def test_vendored_prefixes_are_ignored(self) -> None:
        assert is_ignored_path("node_modules/x/y.js")
        assert is_ignored_path(".venv/lib/site-packages/x.py")

    def test_ordinary_source_paths_are_not_ignored(self) -> None:
        assert not is_ignored_path("backend/auth.py")


class TestBranchChanged:
    def test_fires_when_branch_differs_from_previous(self) -> None:
        findings = _findings(branch="feature/x", previous_branch="main")

        finding = next(f for f in findings if f.code == "BRANCH_CHANGED")
        assert "main" in finding.message
        assert "feature/x" in finding.message

    def test_does_not_fire_on_first_sync(self) -> None:
        findings = _findings(branch="main", previous_branch=None)

        assert "BRANCH_CHANGED" not in [f.code for f in findings]

    def test_does_not_fire_when_branch_is_unchanged(self) -> None:
        findings = _findings(branch="main", previous_branch="main")

        assert "BRANCH_CHANGED" not in [f.code for f in findings]


class TestCommitsSinceContext:
    def test_fires_when_a_new_commit_touches_an_important_file(self) -> None:
        content = _add_important_file(ContextContent(), "backend/ws.py")
        commits = [_commit(SHA_NEW, "Rework the ws handler"), _commit(SHA_BASELINE, "Old baseline")]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={commits[0].sha: ["backend/ws.py"]},
            commits_since_count=1,
            git_head_at_commit=commits[1].sha,
        )

        finding = next(f for f in findings if f.code == "COMMITS_SINCE_CONTEXT")
        assert "1 commit" in finding.message

    def test_does_not_fire_when_new_commits_do_not_touch_important_files(self) -> None:
        content = _add_important_file(ContextContent(), "backend/ws.py")
        commits = [_commit(SHA_NEW, "Tweak the README"), _commit(SHA_BASELINE, "Old baseline")]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={commits[0].sha: ["README.md"]},
            git_head_at_commit=commits[1].sha,
        )

        assert "COMMITS_SINCE_CONTEXT" not in [f.code for f in findings]

    def test_does_not_fire_without_a_known_baseline(self) -> None:
        content = _add_important_file(ContextContent(), "backend/ws.py")
        commits = [_commit(SHA_NEW, "Rework the ws handler")]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={commits[0].sha: ["backend/ws.py"]},
            git_head_at_commit=None,
        )

        assert "COMMITS_SINCE_CONTEXT" not in [f.code for f in findings]


class TestCommitReferencesTask:
    def test_fires_on_a_close_title_match(self) -> None:
        content = _add_task(ContextContent(), "Fix reconnect loop")
        (task,) = content.tasks
        commits = [_commit(SHA_NEW, "Fix reconnect loop"), _commit(SHA_BASELINE, "baseline")]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={},
            git_head_at_commit=commits[1].sha,
        )

        matches = [f for f in findings if f.code == "COMMIT_REFERENCES_TASK"]
        assert any(task.id in f.related_item_ids for f in matches)

    def test_fires_on_a_keyword_plus_partial_title_match(self) -> None:
        content = _add_bug(ContextContent(), "Frontend reconnect loop")
        (bug,) = content.bugs
        commits = [
            _commit(SHA_NEW, "Fix the frontend reconnect loop bug"),
            _commit(SHA_BASELINE, "baseline"),
        ]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={},
            git_head_at_commit=commits[1].sha,
        )

        matches = [f for f in findings if f.code == "COMMIT_REFERENCES_TASK"]
        assert any(bug.id in f.related_item_ids for f in matches)

    def test_does_not_fire_for_an_unrelated_commit(self) -> None:
        content = _add_task(ContextContent(), "Fix reconnect loop")
        commits = [_commit(SHA_NEW, "Bump dependency versions"), _commit(SHA_BASELINE, "baseline")]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={},
            git_head_at_commit=commits[1].sha,
        )

        assert "COMMIT_REFERENCES_TASK" not in [f.code for f in findings]

    def test_does_not_fire_for_a_done_task(self) -> None:
        content = _add_task(ContextContent(), "Fix reconnect loop")
        (task,) = content.tasks
        content = _mark_done(content, task.id)
        commits = [_commit(SHA_NEW, "Fix reconnect loop"), _commit(SHA_BASELINE, "baseline")]

        findings = _findings(
            content=content,
            recent_commits=commits,
            commit_files={},
            git_head_at_commit=commits[1].sha,
        )

        assert "COMMIT_REFERENCES_TASK" not in [f.code for f in findings]


class TestRelatedFileMissing:
    def test_fires_for_a_missing_path(self) -> None:
        content = _add_important_file(ContextContent(), "backend/ws.py")
        (important_file,) = content.important_files

        findings = _findings(
            content=content, missing_important_file_paths=frozenset({"backend/ws.py"})
        )

        finding = next(f for f in findings if f.code == "RELATED_FILE_MISSING")
        assert finding.related_item_ids == [important_file.id]

    def test_does_not_fire_when_the_path_exists(self) -> None:
        content = _add_important_file(ContextContent(), "backend/ws.py")

        findings = _findings(content=content, missing_important_file_paths=frozenset())

        assert "RELATED_FILE_MISSING" not in [f.code for f in findings]


class TestComputeCounts:
    def test_categorizes_staged_unstaged_untracked_and_conflicted(self) -> None:
        files = [
            _file("staged.py", index="M", worktree="."),
            _file("unstaged.py", index=".", worktree="M"),
            _file("both.py", index="M", worktree="M"),
            _file("new.py", index="?", worktree="?"),
            _file("conflict.py", index="U", worktree="U"),
        ]

        counts = compute_counts(files)

        assert counts.staged == 2  # staged.py, both.py
        assert counts.unstaged == 2  # unstaged.py, both.py
        assert counts.untracked == 1
        assert counts.conflicted == 1

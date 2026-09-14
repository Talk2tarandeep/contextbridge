"""Git findings (PLAN §11.3): pure functions from (git facts, context content) to `GitFinding`s.

Findings are deterministic and recomputed from the latest snapshot's facts plus the *current* head
content — not frozen at sync time — so a finding like ``DONE_TASK_UNCOMMITTED`` stays accurate even
if a task's status changes between syncs without a new one being taken.
"""

from datetime import datetime
from typing import Any, Literal

from rapidfuzz import fuzz

from contextbridge_core.domain.normalize import simple_norm
from contextbridge_core.schema.content import ContextContent
from contextbridge_core.schema.live import (
    CommitSummary,
    GitCounts,
    GitFileState,
    GitFinding,
    GitStateSummary,
)

STALE_AFTER_SECONDS = 10 * 60

DIRECT_TITLE_MATCH_THRESHOLD = 88
KEYWORD_TITLE_MATCH_THRESHOLD = 70
_RESOLUTION_KEYWORDS = ("fix", "close", "resolve")

# Paths under these prefixes, or with these exact basenames, never trigger
# UNTRACKED_CHANGES_NOT_IN_CONTEXT — they're generated/vendored, not something a task would list.
_IGNORED_PREFIXES = (
    "node_modules/",
    ".venv/",
    "venv/",
    "dist/",
    "build/",
    "__pycache__/",
    ".git/",
    ".next/",
    "target/",
    ".pytest_cache/",
    ".mypy_cache/",
    ".ruff_cache/",
    ".vite/",
)
_IGNORED_BASENAMES = frozenset(
    {
        "package-lock.json",
        "poetry.lock",
        "Pipfile.lock",
        "yarn.lock",
        "pnpm-lock.yaml",
        "Cargo.lock",
        "composer.lock",
        "uv.lock",
    }
)


def is_ignored_path(path: str) -> bool:
    if path.rsplit("/", 1)[-1] in _IGNORED_BASENAMES:
        return True
    return any(path.startswith(prefix) for prefix in _IGNORED_PREFIXES)


def compute_counts(files: list[GitFileState]) -> GitCounts:
    counts = GitCounts()
    for file in files:
        if file.index == "?":
            counts.untracked += 1
            continue
        if file.index == "U" or file.worktree == "U":
            counts.conflicted += 1
            continue
        if file.index != ".":
            counts.staged += 1
        if file.worktree != ".":
            counts.unstaged += 1
    return counts


def _title_matches(subject: str, title: str) -> bool:
    norm_subject = simple_norm(subject)
    norm_title = simple_norm(title)
    if not norm_title:
        return False
    score = fuzz.token_set_ratio(norm_subject, norm_title)
    if score >= DIRECT_TITLE_MATCH_THRESHOLD:
        return True
    has_keyword = any(keyword in norm_subject for keyword in _RESOLUTION_KEYWORDS)
    return has_keyword and score >= KEYWORD_TITLE_MATCH_THRESHOLD


def _commits_since(
    recent_commits: list[CommitSummary],
    commit_files: dict[str, list[str]],
    git_head_at_commit: str | None,
) -> list[CommitSummary]:
    """``recent_commits`` is newest-first, capped at 20 (the system-wide cap on what a snapshot
    stores). If the previously recorded HEAD is still within that window we know exactly which
    commits are new; if it scrolled out of the window (more than 20 commits happened) we can only
    report on the ones we kept — still correct, just capped, like every other list in a snapshot."""
    if git_head_at_commit is None:
        return []
    for index, commit in enumerate(recent_commits):
        if commit.sha == git_head_at_commit:
            return recent_commits[:index]
    return list(recent_commits)


def compute_findings(
    *,
    content: ContextContent,
    files: list[GitFileState],
    recent_commits: list[CommitSummary],
    commit_files: dict[str, list[str]],
    commits_since_count: int | None,
    git_head_at_commit: str | None,
    branch: str | None,
    previous_branch: str | None,
    missing_important_file_paths: frozenset[str],
) -> list[GitFinding]:
    findings: list[GitFinding] = []
    changed_paths = {file.path for file in files if file.index != "?" or file.worktree != "?"}

    # DONE_TASK_UNCOMMITTED
    for task in content.tasks:
        if task.status != "done":
            continue
        touched = sorted(set(task.related_files) & changed_paths)
        if touched:
            findings.append(
                GitFinding(
                    code="DONE_TASK_UNCOMMITTED",
                    severity="warning",
                    message=(
                        f"Saved context says **{task.title}** is complete, but the repository has "
                        f"uncommitted changes in {', '.join(f'`{p}`' for p in touched)}. Verify "
                        "before continuing."
                    ),
                    paths=touched,
                    related_item_ids=[task.id],
                )
            )

    # UNTRACKED_CHANGES_NOT_IN_CONTEXT
    referenced_paths: set[str] = set()
    for task in content.tasks:
        referenced_paths.update(task.related_files)
    for bug in content.bugs:
        referenced_paths.update(bug.related_files)
    for important_file in content.important_files:
        referenced_paths.add(important_file.path)
    unreferenced = sorted(
        path
        for path in {file.path for file in files}
        if path not in referenced_paths and not is_ignored_path(path)
    )
    if unreferenced:
        noun = "file is" if len(unreferenced) == 1 else "files are"
        findings.append(
            GitFinding(
                code="UNTRACKED_CHANGES_NOT_IN_CONTEXT",
                severity="warning",
                message=(
                    f"{len(unreferenced)} modified {noun} not reflected in context: "
                    f"{', '.join(f'`{p}`' for p in unreferenced)}."
                ),
                paths=unreferenced,
                related_item_ids=[],
            )
        )

    # BRANCH_CHANGED
    if previous_branch is not None and branch != previous_branch:
        findings.append(
            GitFinding(
                code="BRANCH_CHANGED",
                severity="info",
                message=f"Branch changed: `{previous_branch}` → `{branch or '(detached)'}`.",
                paths=[],
                related_item_ids=[],
            )
        )

    # COMMITS_SINCE_CONTEXT and COMMIT_REFERENCES_TASK
    since = _commits_since(recent_commits, commit_files, git_head_at_commit)
    if since:
        important_paths = {f.path for f in content.important_files}
        touches_important = any(
            important_paths & set(commit_files.get(commit.sha, [])) for commit in since
        )
        if touches_important:
            count = commits_since_count if commits_since_count is not None else len(since)
            noun = "commit" if count == 1 else "commits"
            findings.append(
                GitFinding(
                    code="COMMITS_SINCE_CONTEXT",
                    severity="warning",
                    message=(
                        f"{count} {noun} since the last saved context touch important files. "
                        "Context may be stale."
                    ),
                    paths=[],
                    related_item_ids=[],
                )
            )

        open_tasks = [task for task in content.tasks if task.status not in ("done", "dropped")]
        open_bugs = [bug for bug in content.bugs if bug.status == "open"]
        for commit in since:
            for task in open_tasks:
                if _title_matches(commit.subject, task.title):
                    findings.append(
                        GitFinding(
                            code="COMMIT_REFERENCES_TASK",
                            severity="info",
                            message=(
                                f"Commit `{commit.sha[:7]}` '{commit.subject}' may resolve task "
                                f"**{task.title}**."
                            ),
                            paths=[],
                            related_item_ids=[task.id],
                        )
                    )
            for bug in open_bugs:
                if _title_matches(commit.subject, bug.title):
                    findings.append(
                        GitFinding(
                            code="COMMIT_REFERENCES_TASK",
                            severity="info",
                            message=(
                                f"Commit `{commit.sha[:7]}` '{commit.subject}' may resolve bug "
                                f"**{bug.title}**."
                            ),
                            paths=[],
                            related_item_ids=[bug.id],
                        )
                    )

    # RELATED_FILE_MISSING
    for important_file in content.important_files:
        if important_file.path in missing_important_file_paths:
            findings.append(
                GitFinding(
                    code="RELATED_FILE_MISSING",
                    severity="warning",
                    message=f"`{important_file.path}` is listed in context but does not exist.",
                    paths=[important_file.path],
                    related_item_ids=[important_file.id],
                )
            )

    return findings


def build_state_summary(
    *,
    snapshot_id: str,
    taken_at: datetime,
    origin: Literal["server", "cli_upload"],
    branch: str | None,
    is_detached: bool,
    head_sha: str | None,
    head_subject: str | None,
    ahead: int | None,
    behind: int | None,
    files_json: list[dict[str, Any]],
    recent_commits_json: list[dict[str, Any]],
    context_version_at_sync: int,
    now: datetime,
    current_head_version: int,
    content: ContextContent,
    missing_important_file_paths: frozenset[str],
    previous_branch: str | None,
    commits_since_count: int | None,
    git_head_at_commit: str | None,
) -> GitStateSummary:
    """The one place a stored ``GitSnapshot`` row (or a freshly-synced one) turns into the
    ``GitStateSummary`` an API response or ``live.git`` embeds — findings are recomputed here
    against ``content`` every time, per this module's docstring, rather than trusting whatever was
    stored in the row at sync time."""
    files = [GitFileState.model_validate(entry) for entry in files_json]
    recent_commits = [
        CommitSummary(sha=c["sha"], subject=c["subject"], author_date=c["author_date"])
        for c in recent_commits_json
    ]
    commit_files = {c["sha"]: c.get("files", []) for c in recent_commits_json}

    findings = compute_findings(
        content=content,
        files=files,
        recent_commits=recent_commits,
        commit_files=commit_files,
        commits_since_count=commits_since_count,
        git_head_at_commit=git_head_at_commit,
        branch=branch,
        previous_branch=previous_branch,
        missing_important_file_paths=missing_important_file_paths,
    )
    is_stale = (
        now - taken_at
    ).total_seconds() > STALE_AFTER_SECONDS or current_head_version != context_version_at_sync
    return GitStateSummary(
        snapshot_id=snapshot_id,
        taken_at=taken_at,
        origin=origin,
        branch=branch,
        is_detached=is_detached,
        head_sha=head_sha,
        head_subject=head_subject,
        ahead=ahead,
        behind=behind,
        counts=compute_counts(files),
        changed_files=files[:200],
        recent_commits=recent_commits[:10],
        findings=findings[:200],
        is_stale=is_stale,
    )

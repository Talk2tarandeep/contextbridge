"""Collects a local Git snapshot for upload in cloud mode (PLAN §19 Phase 19, §11.2, R3).

In cloud mode the server has no access to a developer's laptop filesystem, so ``cb git sync``
must run `git` locally and upload the resulting facts instead of asking the server to run it.
This module is the one place that logic lives: a thin wrapper around ``infra.git.GitRunner`` — the
same safety-audited runner local mode's ``GitService`` already uses (allowlisted commands, a
neutralized repo config, a validated SHA, size and timeout limits, PLAN §11.1) — so cloud mode
gets those guarantees for free rather than a second, divergent implementation of "run git safely."

Like ``credentials.py``, this lives at the top of ``contextbridge_core`` (not under ``infra/``)
specifically so the CLI can import it: adapters may not import ``contextbridge_core.infra``
directly, but they may import this module, which imports ``infra.git`` internally (an *indirect*
import import-linter's independence contract allows) — the alternative, duplicating
``GitRunner``'s safety-sensitive logic inside the CLI package, would risk the two copies drifting
apart, the same reasoning ``credentials.py`` documents for its own file-permission handling.
"""

from contextbridge_core.infra.git import GitRunner
from contextbridge_core.schema.live import GitCommitUpload, GitFileState, GitSnapshotUpload


def collect_snapshot(repo_path: str, *, since_sha: str | None = None) -> GitSnapshotUpload:
    """Runs `git` on ``repo_path`` (the caller's own machine) and returns the facts as a
    ``GitSnapshotUpload``, ready to POST to ``/projects/{pid}/git/snapshots``. Raises the same
    ``ContextBridgeError``s ``GitRunner.sync`` raises (``REPO_NOT_FOUND``, ``NOT_A_GIT_REPO``,
    ``GIT_NOT_INSTALLED``, ``GIT_TIMEOUT``, ``GIT_ERROR``) — the CLI's own error handler already
    renders those the same way it renders every other core error."""
    raw = GitRunner().sync(repo_path, since_sha=since_sha)
    return GitSnapshotUpload(
        branch=raw.branch,
        is_detached=raw.is_detached,
        head_sha=raw.head_sha,
        head_subject=raw.head_subject,
        upstream=raw.upstream,
        ahead=raw.ahead,
        behind=raw.behind,
        # `.model_validate` (runtime validation, matching `git_findings.build_state_summary`'s own
        # conversion of the same raw shapes) rather than keyword construction: `GitFileEntry`'s
        # `index`/`worktree` are plain `str` from parsing `git`'s output, not the narrower
        # `GitStatusCode` literal these schema fields declare — real git only ever emits the
        # documented codes, but that fact isn't visible to the type checker.
        files=[
            GitFileState.model_validate({"path": f.path, "index": f.index, "worktree": f.worktree})
            for f in raw.files
        ],
        recent_commits=[
            GitCommitUpload.model_validate(
                {
                    "sha": c.sha,
                    "subject": c.subject[:300],
                    "author_date": c.author_date,
                    "files": c.files,
                }
            )
            for c in raw.recent_commits
        ],
        commits_since_count=raw.commits_since_count,
        truncated=raw.truncated,
    )

"""``GitRunner``: the only code in ContextBridge that shells out to ``git`` (PLAN §11.1).

Every rule below is load-bearing, not stylistic — a repository's own ``.git/config`` can make git
**execute programs** (``core.fsmonitor``, ``core.hooksPath``, ``diff.external``, textconv drivers)
unless every call neutralizes them:

- No shell (``subprocess.run(argv, shell=False)``); the ``git`` binary is resolved once via
  ``shutil.which`` to an absolute path.
- Every call is prefixed with ``--no-optional-locks`` (also set via ``GIT_OPTIONAL_LOCKS=0``, so
  ``status`` never writes the index) and ``-c core.hooksPath=/dev/null -c core.fsmonitor=false
  -c diff.external= -c core.pager=cat -c log.showSignature=false``; diff/log additionally pass
  ``--no-ext-diff --no-textconv``.
- Only the fixed command templates in this module ever run; there is no way to pass an arbitrary
  argv in. The one user-derived argument (a commit SHA) is validated against ``^[0-9a-f]{7,40}$``
  before it reaches git at all.
- The repo path must resolve (``strict=True``), be a directory, and have ``rev-parse
  --show-toplevel`` equal to it — no inspecting a subdirectory or a path that turns out not to be a
  git repo at all. Paths inside ``~/.contextbridge`` (ContextBridge's own data directory) are
  refused so a project can never be pointed at ContextBridge's own database and secret file.
- 10 s timeout; stdout capped at 1 MB (the caller is told ``truncated=True``); at most 2000 files
  and 20 commits are kept, wherever the count might be pathologically large.

Residual risk (documented, not fixed here): a repo's clean/smudge filter driver (e.g. Git LFS) can
still run during ``status``. Mitigation is out of scope for the runner — SECURITY.md tells users
not to register untrusted repositories.
"""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from contextbridge_core.errors import ContextBridgeError, ErrorCode

_TIMEOUT_SECONDS: Final = 10.0
_MAX_OUTPUT_BYTES: Final = 1_000_000
_MAX_FILES: Final = 2000
_MAX_COMMITS: Final = 20
_MAX_COMMIT_FILES: Final = 50

_SHA_RE: Final = re.compile(r"^[0-9a-f]{7,40}$")

# Order matters: --no-optional-locks must precede the subcommand to take effect.
_CONFIG_ARGS: Final[tuple[str, ...]] = (
    "--no-optional-locks",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "diff.external=",
    "-c",
    "core.pager=cat",
    "-c",
    "log.showSignature=false",
)

_REJECTED_ROOT: Final = Path.home() / ".contextbridge"


def is_valid_sha(value: str) -> bool:
    return bool(_SHA_RE.match(value))


@dataclass(frozen=True)
class GitFileEntry:
    path: str
    index: str
    worktree: str


@dataclass(frozen=True)
class GitCommitEntry:
    sha: str
    subject: str
    author_date: str  # ISO 8601, from %aI
    files: list[str]


@dataclass(frozen=True)
class RawGitSnapshot:
    toplevel: str
    branch: str | None
    is_detached: bool
    head_sha: str | None
    head_subject: str | None
    upstream: str | None
    ahead: int | None
    behind: int | None
    files: list[GitFileEntry]
    recent_commits: list[GitCommitEntry]
    diff_stat: tuple[int, int, int]  # (files, insertions, deletions)
    commits_since_count: int | None  # None if no baseline SHA was given, or it has no commits
    truncated: bool


class GitRunner:
    def __init__(self) -> None:
        self._git_bin = shutil.which("git")

    def sync(self, repo_path: str, *, since_sha: str | None = None) -> RawGitSnapshot:
        if since_sha is not None and not is_valid_sha(since_sha):
            raise ContextBridgeError(ErrorCode.VALIDATION_ERROR, "since must be a commit SHA.")

        resolved = self._resolve_repo(repo_path)
        toplevel_raw = self._toplevel(resolved, repo_path)
        if toplevel_raw != str(resolved):
            raise ContextBridgeError(
                ErrorCode.NOT_A_GIT_REPO,
                f"{repo_path} is not the top level of a git repository.",
            )

        status_raw, status_truncated = self._run(
            resolved, ["status", "--porcelain=v2", "--branch", "-z", "--untracked-files=normal"]
        )
        branch, is_detached, head_sha, upstream, ahead, behind, files, files_truncated = (
            _parse_status(status_raw)
        )

        recent_commits: list[GitCommitEntry] = []
        log_truncated = False
        head_subject: str | None = None
        diff_stat = (0, 0, 0)
        commits_since_count: int | None = None

        if head_sha is not None:
            log_raw, log_truncated = self._run(
                resolved,
                ["log", f"--max-count={_MAX_COMMITS}", "--format=%H%n%s%n%aI", "-z", "--name-only"],
            )
            recent_commits = _parse_log(log_raw)
            if recent_commits and recent_commits[0].sha == head_sha:
                head_subject = recent_commits[0].subject

            diff_raw, _ = self._run(
                resolved, ["diff", "--numstat", "--no-ext-diff", "--no-textconv", "HEAD"]
            )
            diff_stat = _parse_numstat(diff_raw)

            if since_sha is not None:
                count_raw, _ = self._run(resolved, ["rev-list", "--count", f"{since_sha}..HEAD"])
                stripped = count_raw.strip()
                commits_since_count = int(stripped) if stripped.isdigit() else None

        truncated = status_truncated or log_truncated or files_truncated
        return RawGitSnapshot(
            toplevel=toplevel_raw,
            branch=branch,
            is_detached=is_detached,
            head_sha=head_sha,
            head_subject=head_subject,
            upstream=upstream,
            ahead=ahead,
            behind=behind,
            files=files[:_MAX_FILES],
            recent_commits=recent_commits[:_MAX_COMMITS],
            diff_stat=diff_stat,
            commits_since_count=commits_since_count,
            truncated=truncated,
        )

    # ------------------------------------------------------------------ internals

    def _resolve_repo(self, repo_path: str) -> Path:
        try:
            resolved = Path(repo_path).expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ContextBridgeError(
                ErrorCode.REPO_NOT_FOUND, f"Repository path not found: {repo_path}"
            ) from exc
        if not resolved.is_dir():
            raise ContextBridgeError(
                ErrorCode.REPO_NOT_FOUND, f"Repository path is not a directory: {repo_path}"
            )
        try:
            resolved.relative_to(_REJECTED_ROOT)
        except ValueError:
            pass
        else:
            raise ContextBridgeError(
                ErrorCode.VALIDATION_ERROR,
                "Refusing to inspect ContextBridge's own data directory.",
            )
        return resolved

    def _toplevel(self, resolved: Path, original_repo_path: str) -> str:
        try:
            raw, _ = self._run(resolved, ["rev-parse", "--show-toplevel"])
        except ContextBridgeError as exc:
            if exc.code is ErrorCode.GIT_ERROR:
                raise ContextBridgeError(
                    ErrorCode.NOT_A_GIT_REPO, f"{original_repo_path} is not a git repository."
                ) from exc
            raise
        return raw.strip()

    def _run(self, repo_path: Path, args: list[str]) -> tuple[str, bool]:
        if self._git_bin is None:
            raise ContextBridgeError(
                ErrorCode.GIT_NOT_INSTALLED, "git is not installed, or not on PATH."
            )
        argv = [self._git_bin, *_CONFIG_ARGS, *args]
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ.get("HOME", ""),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_OPTIONAL_LOCKS": "0",
            "LC_ALL": "C",
        }
        try:
            result = subprocess.run(
                argv,
                shell=False,
                cwd=repo_path,
                env=env,
                capture_output=True,
                timeout=_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ContextBridgeError(ErrorCode.GIT_TIMEOUT, "git timed out.") from exc
        except OSError as exc:
            raise ContextBridgeError(ErrorCode.GIT_ERROR, f"Could not run git: {exc}") from exc
        if result.returncode != 0:
            raise ContextBridgeError(ErrorCode.GIT_ERROR, _clean_stderr(result.stderr, repo_path))
        raw = result.stdout
        truncated = len(raw) > _MAX_OUTPUT_BYTES
        if truncated:
            raw = raw[:_MAX_OUTPUT_BYTES]
        return raw.decode("utf-8", "replace"), truncated


def _clean_stderr(stderr: bytes, repo_path: Path) -> str:
    text = stderr.decode("utf-8", "replace").strip()
    first_line = text.splitlines()[0] if text else "git exited with an error."
    return first_line.replace(str(repo_path), ".")


def _parse_status(
    raw: str,
) -> tuple[
    str | None, bool, str | None, str | None, int | None, int | None, list[GitFileEntry], bool
]:
    """``status --porcelain=v2 --branch -z``: every record (including headers) is NUL-terminated,
    so filenames containing spaces or literal newlines still parse correctly — we only ever split
    on ``\\0``, never ``\\n``, within a record."""
    tokens = raw.split("\0")
    branch: str | None = None
    is_detached = False
    head_sha: str | None = None
    upstream: str | None = None
    ahead: int | None = None
    behind: int | None = None
    files: list[GitFileEntry] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok == "":
            i += 1
            continue
        if tok.startswith("# branch.oid "):
            value = tok[len("# branch.oid ") :]
            head_sha = None if value == "(initial)" else value
        elif tok.startswith("# branch.head "):
            value = tok[len("# branch.head ") :]
            if value == "(detached)":
                is_detached = True
            else:
                branch = value
        elif tok.startswith("# branch.upstream "):
            upstream = tok[len("# branch.upstream ") :]
        elif tok.startswith("# branch.ab "):
            parts = tok[len("# branch.ab ") :].split()
            if len(parts) == 2:
                ahead = int(parts[0].lstrip("+") or 0)
                behind = int(parts[1].lstrip("-") or 0)
        elif tok.startswith("1 "):
            parts = tok.split(" ", 8)
            if len(parts) == 9:
                xy = parts[1]
                files.append(GitFileEntry(path=parts[8], index=xy[0], worktree=xy[1]))
        elif tok.startswith("2 "):
            # Rename/copy: the origPath is a SEPARATE NUL-terminated token right after this one.
            parts = tok.split(" ", 9)
            if len(parts) == 10:
                xy = parts[1]
                files.append(GitFileEntry(path=parts[9], index=xy[0], worktree=xy[1]))
            i += 1  # consume the origPath continuation token (not surfaced)
        elif tok.startswith("u "):
            parts = tok.split(" ", 10)
            if len(parts) == 11:
                xy = parts[1]
                files.append(GitFileEntry(path=parts[10], index=xy[0], worktree=xy[1]))
        elif tok.startswith("? "):
            files.append(GitFileEntry(path=tok[2:], index="?", worktree="?"))
        elif tok.startswith("! "):
            files.append(GitFileEntry(path=tok[2:], index="!", worktree="!"))
        i += 1
    truncated = len(files) > _MAX_FILES
    return branch, is_detached, head_sha, upstream, ahead, behind, files, truncated


def _parse_log(raw: str) -> list[GitCommitEntry]:
    """``log --format=%H%n%s%n%aI -z --name-only``.

    With ``-z``, a commit with changed files produces TWO NUL-terminated tokens (the format block,
    then a token starting with ``\\n`` holding the newline-joined file list); a commit with no
    changed files (an empty commit) produces only the first. So a following token is only consumed
    as that commit's file list when it actually starts with ``\\n`` — otherwise it's the next
    commit's header. (Verified against real git output, including the empty-commit case; unlike
    ``status``, git does not NUL-terminate individual filenames here, so a filename containing a
    literal newline can still split this specific list incorrectly — a known git limitation.)
    """
    tokens = raw.split("\0")
    if tokens and tokens[-1] == "":
        tokens = tokens[:-1]
    commits: list[GitCommitEntry] = []
    i = 0
    n = len(tokens)
    while i < n:
        header = tokens[i]
        parts = header.split("\n")
        i += 1
        if len(parts) < 3:
            continue
        sha, subject, date = parts[0], parts[1], parts[2]
        files: list[str] = []
        if i < n and tokens[i].startswith("\n"):
            files = [f for f in tokens[i].split("\n") if f][:_MAX_COMMIT_FILES]
            i += 1
        commits.append(GitCommitEntry(sha=sha, subject=subject, author_date=date, files=files))
    return commits


def _parse_numstat(raw: str) -> tuple[int, int, int]:
    files = 0
    insertions = 0
    deletions = 0
    for line in raw.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        files += 1
        if parts[0] != "-":
            insertions += int(parts[0])
        if parts[1] != "-":
            deletions += int(parts[1])
    return files, insertions, deletions

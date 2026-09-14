"""GitRunner (PLAN §11.1): the safety rules and the porcelain parsing they depend on."""

import subprocess
from pathlib import Path

import pytest

from contextbridge_core.errors import ContextBridgeError, ErrorCode
from contextbridge_core.infra import git as git_module
from contextbridge_core.infra.git import GitRunner


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _git("init", "-q", "-b", "main", cwd=repo_dir)
    _git("config", "user.email", "t@t.com", cwd=repo_dir)
    _git("config", "user.name", "t", cwd=repo_dir)
    return repo_dir


def _commit(repo: Path, name: str, content: str, message: str) -> None:
    (repo / name).write_text(content, encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", message, cwd=repo)


class TestSyncBasics:
    def test_reads_branch_head_and_files(self, repo: Path) -> None:
        _commit(repo, "a.txt", "hello\n", "init commit")
        (repo / "a.txt").write_text("changed\n", encoding="utf-8")
        (repo / "untracked.txt").write_text("new\n", encoding="utf-8")

        snapshot = GitRunner().sync(str(repo))

        assert snapshot.branch == "main"
        assert snapshot.is_detached is False
        assert snapshot.head_subject == "init commit"
        assert {f.path for f in snapshot.files} == {"a.txt", "untracked.txt"}
        modified = next(f for f in snapshot.files if f.path == "a.txt")
        assert modified.index == "."
        assert modified.worktree == "M"
        untracked = next(f for f in snapshot.files if f.path == "untracked.txt")
        assert untracked.index == "?"
        assert untracked.worktree == "?"
        assert snapshot.recent_commits[0].subject == "init commit"
        assert snapshot.diff_stat == (1, 1, 1)
        assert snapshot.truncated is False

    def test_empty_repo_has_no_head(self, repo: Path) -> None:
        snapshot = GitRunner().sync(str(repo))

        assert snapshot.head_sha is None
        assert snapshot.head_subject is None
        assert snapshot.recent_commits == []
        assert snapshot.files == []

    def test_detached_head(self, repo: Path) -> None:
        _commit(repo, "a.txt", "hello\n", "c1")
        _git("checkout", "-q", "--detach", "HEAD", cwd=repo)

        snapshot = GitRunner().sync(str(repo))

        assert snapshot.is_detached is True
        assert snapshot.branch is None

    def test_filenames_with_spaces_and_newlines_parse_correctly(self, repo: Path) -> None:
        """Acceptance (5): the -z porcelain stream is split only on NUL, never newline, so an
        embedded literal newline in a filename does not corrupt parsing."""
        _commit(repo, "base.txt", "x\n", "init")
        weird_name = "weird\nname, with space.txt"
        (repo / weird_name).write_text("y\n", encoding="utf-8")

        snapshot = GitRunner().sync(str(repo))

        paths = {f.path for f in snapshot.files}
        assert weird_name in paths

    def test_rename_is_detected_and_does_not_corrupt_the_next_entry(self, repo: Path) -> None:
        _commit(repo, "orig name.txt", "hello world\nline two\nline three\n", "init")
        _git("mv", "orig name.txt", "new name with space.txt", cwd=repo)
        (repo / "new name with space.txt").write_text(
            "hello world edited\nline two\nline three\n", encoding="utf-8"
        )
        (repo / "also_new.txt").write_text("z\n", encoding="utf-8")

        snapshot = GitRunner().sync(str(repo))

        paths = {f.path for f in snapshot.files}
        assert "new name with space.txt" in paths
        assert "also_new.txt" in paths
        assert "orig name.txt" not in paths


class TestSinceSha:
    def test_valid_since_sha_counts_commits(self, repo: Path) -> None:
        _commit(repo, "f.txt", "1\n", "c1")
        first_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
        ).stdout.strip()
        _commit(repo, "f.txt", "2\n", "c2")
        _commit(repo, "f.txt", "3\n", "c3")

        snapshot = GitRunner().sync(str(repo), since_sha=first_sha)

        assert snapshot.commits_since_count == 2

    def test_invalid_since_sha_is_rejected_without_running_git(self, repo: Path) -> None:
        _commit(repo, "f.txt", "1\n", "c1")

        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync(str(repo), since_sha="not-a-sha; rm -rf /")

        assert exc_info.value.code is ErrorCode.VALIDATION_ERROR


class TestRepoPathValidation:
    def test_missing_path_is_repo_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync(str(tmp_path / "does-not-exist"))

        assert exc_info.value.code is ErrorCode.REPO_NOT_FOUND

    def test_non_git_directory_is_not_a_git_repo(self, tmp_path: Path) -> None:
        plain_dir = tmp_path / "plain"
        plain_dir.mkdir()

        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync(str(plain_dir))

        assert exc_info.value.code is ErrorCode.NOT_A_GIT_REPO

    def test_subdirectory_of_a_repo_is_rejected(self, repo: Path) -> None:
        _commit(repo, "f.txt", "1\n", "c1")
        sub = repo / "sub"
        sub.mkdir()

        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync(str(sub))

        assert exc_info.value.code is ErrorCode.NOT_A_GIT_REPO

    def test_path_inside_contextbridge_data_dir_is_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        rejected_root = tmp_path / "fake-home" / ".contextbridge"
        inside = rejected_root / "some-project"
        inside.mkdir(parents=True)
        _git("init", "-q", cwd=inside)
        monkeypatch.setattr(git_module, "_REJECTED_ROOT", rejected_root)

        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync(str(inside))

        assert exc_info.value.code is ErrorCode.VALIDATION_ERROR


class TestGitAvailability:
    def test_git_not_installed_raises_a_clear_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(git_module.shutil, "which", lambda _name: None)

        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync("/tmp")

        assert exc_info.value.code is ErrorCode.GIT_NOT_INSTALLED

    def test_timeout_is_mapped_to_git_timeout(
        self, repo: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _commit(repo, "f.txt", "1\n", "c1")

        def _raise_timeout(*_args: object, **_kwargs: object) -> None:
            raise subprocess.TimeoutExpired(cmd=["git"], timeout=10)

        monkeypatch.setattr(git_module.subprocess, "run", _raise_timeout)

        with pytest.raises(ContextBridgeError) as exc_info:
            GitRunner().sync(str(repo))

        assert exc_info.value.code is ErrorCode.GIT_TIMEOUT


class TestMaliciousRepo:
    def test_hooks_fsmonitor_and_external_diff_never_run(self, repo: Path) -> None:
        """Security acceptance: a repo whose own .git/config tries to make git execute a program
        (a pre-commit hook, core.fsmonitor, diff.external) must not be able to — the canary file
        these would create must never appear."""
        _commit(repo, "f.txt", "1\n", "c1")
        canary = repo.parent / "canary"

        hooks_dir = repo / ".git" / "hooks"
        (hooks_dir / "pre-commit").write_text(f"#!/bin/sh\ntouch {canary}.hook\n", encoding="utf-8")
        (hooks_dir / "pre-commit").chmod(0o755)

        evil = repo.parent / "evil.sh"
        evil.write_text(f"#!/bin/sh\ntouch {canary}.diff\n", encoding="utf-8")
        evil.chmod(0o755)
        _git("config", "diff.external", str(evil), cwd=repo)
        _git("config", "core.fsmonitor", f"touch {canary}.fsmonitor; true", cwd=repo)

        (repo / "f.txt").write_text("2\n", encoding="utf-8")

        GitRunner().sync(str(repo))

        canary_files = list(repo.parent.glob("canary*"))
        assert canary_files == [], f"neutralization failed, canary files created: {canary_files}"

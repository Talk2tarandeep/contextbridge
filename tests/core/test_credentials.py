"""``contextbridge_core.credentials`` (PLAN §15.4, §16.2): the local credentials.toml format
shared by the MCP and CLI adapters.
"""

import stat
from pathlib import Path

from contextbridge_core import credentials


def test_read_token_is_none_when_the_file_does_not_exist(tmp_path: Path) -> None:
    assert credentials.read_token(tmp_path, "prj_x") is None


def test_write_then_read_round_trips(tmp_path: Path) -> None:
    path = credentials.write_token(tmp_path, "prj_a", "cbt_secretsecretsecret")
    assert credentials.read_token(tmp_path, "prj_a") == "cbt_secretsecretsecret"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_writing_a_second_project_keeps_the_first(tmp_path: Path) -> None:
    credentials.write_token(tmp_path, "prj_a", "cbt_a")
    credentials.write_token(tmp_path, "prj_b", "cbt_b")
    assert credentials.read_token(tmp_path, "prj_a") == "cbt_a"
    assert credentials.read_token(tmp_path, "prj_b") == "cbt_b"


def test_rewriting_a_project_replaces_its_token(tmp_path: Path) -> None:
    credentials.write_token(tmp_path, "prj_a", "cbt_old")
    credentials.write_token(tmp_path, "prj_a", "cbt_new")
    assert credentials.read_token(tmp_path, "prj_a") == "cbt_new"


def test_permissions_are_tightened_if_the_file_already_existed_looser(tmp_path: Path) -> None:
    path = credentials.write_token(tmp_path, "prj_a", "cbt_a")
    path.chmod(0o644)
    credentials.write_token(tmp_path, "prj_a", "cbt_b")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_unknown_project_returns_none(tmp_path: Path) -> None:
    credentials.write_token(tmp_path, "prj_a", "cbt_a")
    assert credentials.read_token(tmp_path, "prj_zzz") is None

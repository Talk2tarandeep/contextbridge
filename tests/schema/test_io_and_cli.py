"""Bounded JSON loading (T9) and the runnable schema CLI (export + validate)."""

import json
from pathlib import Path

import pytest

from contextbridge_core.schema.__main__ import main
from contextbridge_core.schema.export import SCHEMA_MODELS
from contextbridge_core.schema.io import PayloadError, load_json_limited
from tests.conftest import CONTENT_FIXTURE, EXTRACTION_FIXTURE, PACKAGE_FIXTURE

# ------------------------------------------------------------------------- limits


def test_oversized_payload_is_rejected() -> None:
    with pytest.raises(PayloadError, match="the limit is 1,000 bytes"):
        load_json_limited(b"[" + b"1," * 600 + b"1]", max_bytes=1000)


def test_deeply_nested_payload_is_rejected() -> None:
    with pytest.raises(PayloadError, match="nesting depth is 25; the limit is 20"):
        load_json_limited("[" * 25 + "]" * 25)


def test_extremely_deep_payload_does_not_crash() -> None:
    with pytest.raises(PayloadError):
        load_json_limited("[" * 200_000 + "]" * 200_000, max_bytes=10_000_000)


def test_invalid_json_reports_position() -> None:
    with pytest.raises(PayloadError, match=r"invalid JSON: .*line 1, column"):
        load_json_limited('{"a": }')


def test_invalid_utf8_is_rejected() -> None:
    with pytest.raises(PayloadError, match="not valid UTF-8"):
        load_json_limited(b'{"a": "\xff"}')


# ------------------------------------------------------------------------- CLI


def test_cli_validate_content(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", "content", str(CONTENT_FIXTURE)]) == 0
    out = capsys.readouterr().out
    assert "is a valid ContextContent" in out
    assert "items: 33" in out
    assert "content_hash:" in out


def test_cli_validate_package_and_extraction(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", "package", str(PACKAGE_FIXTURE)]) == 0
    assert main(["validate", "extraction", str(EXTRACTION_FIXTURE)]) == 0
    assert "candidates: 5" in capsys.readouterr().out


def test_cli_reports_every_problem(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = json.loads(CONTENT_FIXTURE.read_text(encoding="utf-8"))
    data["tasks"][0]["status"] = "finished"
    data["tasks"][1]["related_files"] = ["../../etc/passwd"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(data), encoding="utf-8")

    assert main(["validate", "content", str(bad)]) == 1
    err = capsys.readouterr().err
    assert "is not a valid ContextContent (2 problems)" in err
    assert "tasks.0.status" in err
    assert "'..' segments" in err


def test_cli_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["validate", "content", str(tmp_path / "nope.json")]) == 1
    assert "File not found" in capsys.readouterr().err


def test_cli_export_writes_json_schemas(tmp_path: Path) -> None:
    assert main(["export", "--out", str(tmp_path)]) == 0
    written = sorted(path.name for path in tmp_path.iterdir())
    assert written == sorted(f"{name}.schema.json" for name in SCHEMA_MODELS)
    for path in tmp_path.iterdir():
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["type"] == "object"


def test_extraction_schema_is_llm_friendly(tmp_path: Path) -> None:
    """AM8: no tuple-style prefixItems in the schema the LLM must follow."""
    main(["export", "--out", str(tmp_path)])
    text = (tmp_path / "extraction-result.schema.json").read_text(encoding="utf-8")
    assert "prefixItems" not in text

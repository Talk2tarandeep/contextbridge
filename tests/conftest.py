import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "contexts"
CONTENT_FIXTURE = FIXTURES / "sentinelpay_content.json"
SNAPSHOT_FIXTURE = FIXTURES / "sentinelpay_snapshot.json"
PACKAGE_FIXTURE = FIXTURES / "sentinelpay_package.contextbridge.json"
EXTRACTION_FIXTURE = FIXTURES / "sentinelpay_extraction.json"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def content_data() -> dict[str, Any]:
    """A fresh, mutable copy of the SentinelPay ContextContent fixture."""
    data: dict[str, Any] = load(CONTENT_FIXTURE)
    return data


@pytest.fixture
def snapshot_data() -> dict[str, Any]:
    data: dict[str, Any] = load(SNAPSHOT_FIXTURE)
    return data


@pytest.fixture
def package_data() -> dict[str, Any]:
    data: dict[str, Any] = load(PACKAGE_FIXTURE)
    return data


@pytest.fixture
def extraction_data() -> dict[str, Any]:
    data: dict[str, Any] = load(EXTRACTION_FIXTURE)
    return data

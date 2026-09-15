"""``ApiSettings.public_url`` defaulting: local-dev fallback, explicit override, and the Render
auto-detection added while verifying render.yaml (a `fromService: property: host` there would have
given only a private-network hostname with no https:// scheme - confirmed against Render's own
docs - which would have failed cloud mode's own "must be https" startup check on the very first
deploy).
"""

import pytest

from contextbridge_api.settings import ApiSettings


def test_public_url_defaults_to_the_local_host_and_port() -> None:
    settings = ApiSettings(_env_file=None, host="127.0.0.1", port=8787)
    assert settings.public_url == "http://127.0.0.1:8787"


def test_an_explicit_public_url_wins_over_everything() -> None:
    settings = ApiSettings(
        _env_file=None, public_url="https://api.example.com/", host="127.0.0.1", port=8787
    )
    assert settings.public_url == "https://api.example.com"


def test_render_external_url_is_used_when_public_url_is_not_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://contextbridge-api.onrender.com")
    settings = ApiSettings(_env_file=None, host="0.0.0.0", port=8787)
    assert settings.public_url == "https://contextbridge-api.onrender.com"


def test_an_explicit_public_url_wins_over_render_external_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://contextbridge-api.onrender.com")
    settings = ApiSettings(_env_file=None, public_url="https://api.example.com", host="0.0.0.0")
    assert settings.public_url == "https://api.example.com"

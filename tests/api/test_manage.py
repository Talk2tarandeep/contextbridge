"""``contextbridge_api.manage``'s startup guards (PLAN §19 Phase 19 acceptance 4): a cloud
deployment refuses to start with debug mode on, insecure cookies, or a non-HTTPS public URL.
"""

import pytest

from contextbridge_api.manage import check_bind_host, validate_production_settings
from contextbridge_api.settings import ApiSettings
from contextbridge_core.settings import CoreSettings


def _cloud_settings(**overrides: object) -> CoreSettings:
    return CoreSettings(  # type: ignore[call-arg]
        _env_file=None, mode="cloud", jwt_secret="s" * 32, **overrides
    )


def test_local_mode_is_exempt_from_every_production_check() -> None:
    core = CoreSettings(_env_file=None, mode="local")  # type: ignore[call-arg]
    api = ApiSettings(  # type: ignore[call-arg]
        _env_file=None, debug=True, cookie_secure=False, public_url="http://127.0.0.1:8787"
    )
    validate_production_settings(core, api)  # does not raise


def test_cloud_mode_refuses_debug() -> None:
    api = ApiSettings(  # type: ignore[call-arg]
        _env_file=None, debug=True, cookie_secure=True, public_url="https://api.example.com"
    )
    with pytest.raises(SystemExit, match="CB_API_DEBUG"):
        validate_production_settings(_cloud_settings(), api)


def test_cloud_mode_refuses_insecure_cookies() -> None:
    api = ApiSettings(  # type: ignore[call-arg]
        _env_file=None, debug=False, cookie_secure=False, public_url="https://api.example.com"
    )
    with pytest.raises(SystemExit, match="CB_API_COOKIE_SECURE"):
        validate_production_settings(_cloud_settings(), api)


def test_cloud_mode_refuses_a_non_https_public_url() -> None:
    api = ApiSettings(  # type: ignore[call-arg]
        _env_file=None, debug=False, cookie_secure=True, public_url="http://api.example.com"
    )
    with pytest.raises(SystemExit, match="CB_API_PUBLIC_URL"):
        validate_production_settings(_cloud_settings(), api)


def test_cloud_mode_accepts_a_properly_hardened_configuration() -> None:
    api = ApiSettings(  # type: ignore[call-arg]
        _env_file=None, debug=False, cookie_secure=True, public_url="https://api.example.com"
    )
    validate_production_settings(_cloud_settings(), api)  # does not raise


def test_local_mode_refuses_a_non_loopback_bind_host() -> None:
    with pytest.raises(SystemExit, match="Refusing to bind"):
        check_bind_host("local", "0.0.0.0")


def test_cloud_mode_may_bind_any_host() -> None:
    check_bind_host("cloud", "0.0.0.0")  # does not raise

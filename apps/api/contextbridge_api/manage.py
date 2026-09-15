"""Server management commands.

    python -m contextbridge_api.manage serve [--port 8787]   run the API and print a sign-in link
    python -m contextbridge_api.manage login-link            print a new one-time sign-in link
    python -m contextbridge_api.manage migrate               upgrade the database schema
    python -m contextbridge_api.manage export-openapi <path> write the OpenAPI schema as JSON

In local mode `serve` creates the SQLite database and the local owner on first run and prints a
one-time sign-in link. Links are stored in the database, so `login-link` works from another
terminal while the server keeps running. Links are printed to the terminal only, never logged.
"""

import argparse
import ipaddress
import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from pydantic import SecretStr

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_api.ws import ConnectionHub
from contextbridge_core.errors import ContextBridgeError
from contextbridge_core.local import LocalContextBridge, migrate_database
from contextbridge_core.observability import configure_logging
from contextbridge_core.settings import CoreSettings

LOOPBACK_NAMES = frozenset({"localhost"})
RUNNING = "ContextBridge is running (local mode)."


def is_loopback(host: str) -> bool:
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def check_bind_host(mode: str, host: str) -> None:
    """Local mode serves one user's private data: refuse to listen on a network interface."""
    if mode == "local" and not is_loopback(host):
        raise SystemExit(
            f"Refusing to bind to {host!r} in local mode. Local mode only listens on 127.0.0.1 "
            "so other machines cannot reach your project data."
        )


def validate_production_settings(core: CoreSettings, api: ApiSettings) -> None:
    """PLAN §19 Phase 19 acceptance (4): "the app refuses to start with a default secret or with
    debug on" (and, from §4.5's cloud row, HTTPS only with secure cookies). Local mode is exempt —
    it is deliberately loopback-only and cookie-over-plain-HTTP by design (§18.8) — so this only
    ever fires for a real cloud deployment, the same "only in cloud mode" scope
    ``check_bind_host`` uses for its own local-mode-only check just above.

    ``CoreSettings`` already refuses a missing or too-short ``CB_JWT_SECRET`` in cloud mode on its
    own (``_check_secret``, Phase 3/16) — and there is no default secret value anywhere in this
    codebase to accidentally reuse, so that half of "no default secret" is structural, not just a
    runtime check. What is left to verify here at startup is everything settings-combination
    shaped: debug mode, and HTTPS plus secure cookies together.
    """
    if core.mode != "cloud":
        return
    problems = []
    if api.debug:
        problems.append("CB_API_DEBUG must not be enabled in cloud mode.")
    if not api.cookie_secure:
        problems.append("CB_API_COOKIE_SECURE must be true in cloud mode (cookies need HTTPS).")
    scheme = urlsplit(api.public_url or "").scheme
    if scheme != "https":
        problems.append(
            f"CB_API_PUBLIC_URL must use https:// in cloud mode (got {scheme or '(none)'!r})."
        )
    if problems:
        raise SystemExit(
            "Refusing to start in cloud mode:\n" + "\n".join(f"  - {p}" for p in problems)
        )


def sign_in_url(public_url: str, code: str) -> str:
    return f"{public_url}/api/v1/auth/local/callback?code={code}"


def banner(url: str, expires_at: datetime, *, title: str = RUNNING) -> str:
    return "\n".join(
        [
            "",
            f"  {title}",
            "",
            "  Open this one-time sign-in link in your browser:",
            f"    {url}",
            "",
            f"  It works once and expires at {expires_at.astimezone():%H:%M:%S}. Do not share it.",
            "",
        ]
    )


def serve(port_override: int | None) -> int:
    core = CoreSettings()
    api = ApiSettings() if port_override is None else ApiSettings(port=port_override)
    check_bind_host(core.mode, api.host)
    validate_production_settings(core, api)
    configure_logging(level=core.log_level, fmt=core.log_format)

    hub = ConnectionHub()
    bridge = LocalContextBridge(core, events=hub)
    try:
        app = create_app(core_settings=core, api_settings=api, port=bridge, ws_hub=hub)
        if core.mode == "local":
            link = bridge.issue_login_link()
            print(banner(sign_in_url(api.public_url or "", link.code), link.expires_at), flush=True)
        uvicorn.run(
            app,
            host=api.host,
            port=api.port,
            access_log=False,  # uvicorn logs full URLs including one-time codes; we log paths only
            log_config=None,  # keep our redacting logging configuration
            server_header=False,
        )
    finally:
        bridge.close()
    return 0


def login_link() -> int:
    core = CoreSettings()
    if core.mode != "local":
        print("Sign-in links exist only in local mode.", file=sys.stderr)
        return 4
    configure_logging(level="WARNING", fmt=core.log_format)
    api = ApiSettings()
    bridge = LocalContextBridge(core)
    try:
        link = bridge.issue_login_link()
    finally:
        bridge.close()
    url = sign_in_url(api.public_url or "", link.code)
    print(banner(url, link.expires_at, title="New sign-in link for ContextBridge."), flush=True)
    return 0


def migrate() -> int:
    core = CoreSettings()
    configure_logging(level="WARNING", fmt=core.log_format)
    print(migrate_database(core), flush=True)
    return 0


def export_openapi(out_path: Path) -> int:
    """Writes the OpenAPI schema to ``out_path``, the source ``npm run generate:api`` types from
    (PLAN §14.1: "the OpenAPI schema is exported in CI to generate the frontend's TypeScript
    client"). Builds a throwaway local bridge in a temp dir so this never touches real data.
    """
    tmp_dir = Path(tempfile.mkdtemp(prefix="contextbridge-openapi-"))
    try:
        core = CoreSettings(
            _env_file=None,
            mode="local",
            data_dir=tmp_dir,
            database_url=SecretStr(f"sqlite+pysqlite:///{tmp_dir / 'openapi.db'}"),
        )
        bridge = LocalContextBridge(core)
        try:
            api_settings = ApiSettings(_env_file=None)
            app = create_app(core_settings=core, api_settings=api_settings, port=bridge)
            schema = app.openapi()
        finally:
            bridge.close()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote the OpenAPI schema to {out_path}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contextbridge_api.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    serve_parser = commands.add_parser("serve", help="run the API and print a sign-in link")
    serve_parser.add_argument("--port", type=int, default=None)
    commands.add_parser("login-link", help="print a new one-time sign-in link (local mode)")
    commands.add_parser("migrate", help="upgrade the database schema to the newest version")
    openapi_parser = commands.add_parser("export-openapi", help="write the OpenAPI schema as JSON")
    openapi_parser.add_argument("out_path", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "serve":
            return serve(args.port)
        if args.command == "login-link":
            return login_link()
        if args.command == "migrate":
            return migrate()
        if args.command == "export-openapi":
            return export_openapi(args.out_path)
    except ContextBridgeError as error:
        print(f"Error: {error.message}", file=sys.stderr)
        return error.spec.cli_exit
    return 1


if __name__ == "__main__":
    sys.exit(main())

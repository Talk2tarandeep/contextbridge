"""Server management commands.

    python -m contextbridge_api.manage serve [--port 8787]

In local mode `serve` creates the local owner (first run) and prints a one-time sign-in link.
The link is printed to the terminal only, never logged. Phase 4 moves the stores to the
database; until then a new link requires restarting the server.
"""

import argparse
import ipaddress
import sys
from datetime import datetime

import uvicorn

from contextbridge_api.main import create_app
from contextbridge_api.settings import ApiSettings
from contextbridge_core.local import LocalContextBridge
from contextbridge_core.observability import configure_logging
from contextbridge_core.settings import CoreSettings

LOOPBACK_NAMES = frozenset({"localhost"})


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


def sign_in_url(public_url: str, code: str) -> str:
    return f"{public_url}/api/v1/auth/local/callback?code={code}"


def banner(url: str, expires_at: datetime) -> str:
    return "\n".join(
        [
            "",
            "  ContextBridge is running (local mode).",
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
    configure_logging(level=core.log_level, fmt=core.log_format)

    bridge = LocalContextBridge(core)
    app = create_app(core_settings=core, api_settings=api, port=bridge)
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
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contextbridge_api.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    serve_parser = commands.add_parser("serve", help="run the API and print a sign-in link")
    serve_parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve(args.port)
    return 1


if __name__ == "__main__":
    sys.exit(main())

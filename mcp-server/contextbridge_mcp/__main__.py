"""``contextbridge-mcp``: the stdio entry point (PLAN §15.2-15.3).

stdout carries protocol messages only — nothing here may ``print()`` to it. Logging is configured
to stderr before anything else runs; a binding failure is also written straight to stderr (the
logger may not even be usable yet at that point) and the process exits non-zero, per PLAN §15.3's
"the server refuses to start" rule.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from contextbridge_core.local import LocalContextBridge
from contextbridge_core.observability import configure_logging
from contextbridge_core.settings import CoreSettings
from contextbridge_mcp.binding import BindingError, bind
from contextbridge_mcp.server import build_server


def main() -> None:
    settings = CoreSettings()
    configure_logging(level=settings.log_level, fmt=settings.log_format, stream=sys.stderr)

    bridge = LocalContextBridge(settings)
    try:
        binding = bind(
            bridge,
            argv=sys.argv[1:],
            env=dict(os.environ),
            cwd=Path.cwd(),
            data_dir=settings.data_dir,
        )
    except BindingError as exc:
        print(str(exc), file=sys.stderr)
        bridge.close()
        raise SystemExit(1) from exc

    server = build_server(bridge, binding)
    try:
        server.run(transport="stdio")
    finally:
        bridge.close()


if __name__ == "__main__":
    main()

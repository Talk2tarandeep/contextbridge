"""One error-to-exit-code mapping for every ``cb`` command (PLAN §14.2, §16.3).

``ContextBridgeError.spec.cli_exit`` already carries the right exit code for every core error;
this decorator is the one place that turns it into ``typer.Exit`` and prints a clean message, so no
command needs its own ``try/except``. Set ``CB_DEBUG=1`` to see the full traceback for anything
unexpected instead of the sanitized one-line message (PLAN §18.1 S9: errors are useful but
sanitized by default).
"""

from __future__ import annotations

import functools
import os
import traceback
from collections.abc import Callable
from typing import Any

import typer
from pydantic import ValidationError

from contextbridge_cli.rendering import err_console
from contextbridge_core.errors import ContextBridgeError

INTERNAL_ERROR_EXIT = 10


def handle_errors[F: Callable[..., Any]](fn: F) -> F:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except ContextBridgeError as exc:
            err_console.print(f"[bold red]Error:[/bold red] {exc.message}")
            raise typer.Exit(code=exc.spec.cli_exit) from None
        except ValidationError as exc:
            err_console.print(f"[bold red]Error:[/bold red] the stored data is invalid: {exc}")
            raise typer.Exit(code=INTERNAL_ERROR_EXIT) from None
        except typer.Exit:
            raise
        except Exception as exc:
            if os.environ.get("CB_DEBUG"):
                traceback.print_exc()
            err_console.print(f"[bold red]Internal error:[/bold red] {exc}")
            raise typer.Exit(code=INTERNAL_ERROR_EXIT) from None

    return wrapper  # type: ignore[return-value]

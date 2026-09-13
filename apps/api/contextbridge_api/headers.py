"""HTTP header and cookie constants shared by the middleware, routes and error handlers."""

from typing import Final

SESSION_COOKIE: Final = "cb_session"
REQUEST_ID_HEADER: Final = "X-Request-ID"
SECURITY_HEADERS: Final = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-site"),
)

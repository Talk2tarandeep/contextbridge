"""HTTP header and cookie constants shared by the middleware, routes and error handlers."""

from typing import Final

SESSION_COOKIE: Final = "cb_session"
# Cloud password sign-in only (PLAN §18.3, §19 Phase 16). Scoped to /api/v1/auth so it is never
# sent to (or readable via a bug in) any other route — only the refresh/logout endpoints need it.
REFRESH_COOKIE: Final = "cb_refresh"
REFRESH_COOKIE_PATH: Final = "/api/v1/auth"
REQUEST_ID_HEADER: Final = "X-Request-ID"
SECURITY_HEADERS: Final = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-site"),
)
# PLAN §18.8 "a full CSP in [P]": this is a JSON API, so the strictest policy applies to every
# response. default-src/frame-ancestors 'none' means even an XSS that got a script tag into some
# future HTML error page could load nothing and be framed nowhere. Applied separately from
# SECURITY_HEADERS (not merged in) because the Swagger docs page is the one deliberate exception —
# it needs a relaxed policy to load its CDN script, so the middleware skips this header there.
CONTENT_SECURITY_POLICY: Final = (
    "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
# The only route this CSP does not apply to (see CONTENT_SECURITY_POLICY above).
DOCS_PATH: Final = "/api/v1/docs"

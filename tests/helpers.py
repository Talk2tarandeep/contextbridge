"""Shared test helpers."""

from datetime import UTC, datetime, timedelta


class ManualClock:
    """A clock tests can move forward to exercise expiry and rate-limit windows.

    Defaults to the real current time, not a fixed calendar date: this clock backs real JWTs and
    session cookies in API tests (``tests/conftest.py``'s ``clock``/``bridge`` fixtures), and an
    HTTP cookie jar (httpx's, inside ``TestClient``) silently refuses to store a cookie whose
    ``Expires`` has already passed by the *real* wall clock. A hardcoded past-trending date here
    would (and once did) start failing every sign-in test the day real time caught up to it.
    """

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime.now(UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, **delta: float) -> None:
        self._now += timedelta(**delta)


def fake_secret(kind: str) -> str:
    """Build fake credentials at runtime so the repository itself never contains a string that
    secret scanners (gitleaks) would flag. Shapes match real formats; values are meaningless."""
    filler = "Ab1" * 40
    shapes = {
        "anthropic_key": "sk-" + "ant-api03-" + filler[:93] + "AA",
        "openai_key": "sk-" + "proj-" + filler[:48],
        "github_token": "gh" + "p_" + filler[:36],
        "github_pat": "github" + "_pat_" + filler[:60],
        "aws_access_key": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
        "slack_token": "xo" + "xb-" + "1234567890-" + filler[:24],
        "stripe_key": "sk" + "_live_" + filler[:24],
        "google_api_key": "AI" + "za" + filler[:35],
        "jwt": "ey" + "J" + filler[:20] + ".ey" + "J" + filler[:30] + "." + filler[:25],
        "contextbridge_token": "cb" + "t_" + filler[:43],
        "contextbridge_login_code": "cb" + "l_" + filler[:43],
    }
    return shapes[kind]

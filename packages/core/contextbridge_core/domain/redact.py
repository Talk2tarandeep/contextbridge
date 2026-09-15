"""Secret redaction (PLAN §18.5). Pure and linear-time.

Used for logs from Phase 3, and later for imported conversations, candidates, MCP input,
packages, and rendered handoffs. Every pattern is anchored on a literal prefix and uses bounded
quantifiers, and long lines are processed in slices, so adversarial input cannot cause
catastrophic backtracking (ReDoS).
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Final

MAX_SEGMENT: Final = 10_000
MARK: Final = "[REDACTED:{}]"

# Order matters: more specific prefixes first (sk-ant- before sk-).
_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("contextbridge_token", re.compile(r"\bcbt_[A-Za-z0-9_-]{20,100}")),
    ("contextbridge_refresh_token", re.compile(r"\bcbr_[A-Za-z0-9_-]{20,100}")),
    ("contextbridge_login_code", re.compile(r"\bcbl_[A-Za-z0-9_-]{20,100}")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,300}")),
    ("openai_key", re.compile(r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{20,300}")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}"
                                r"|github_pat_[A-Za-z0-9_]{22,255})")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,250}")),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,250}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{5,4000}"
                       r"\.eyJ[A-Za-z0-9_-]{5,8000}\.[A-Za-z0-9_-]{5,4000}")),
)  # fmt: skip

# scheme://user:password@host  ->  scheme://[REDACTED:url_credentials]@host
_URL_CREDENTIALS: Final = re.compile(r"(?<=://)[^/\s:@]{1,200}:[^/\s@]{1,200}(?=@)")

# api_key = value, "password": "value", SECRET=value ... keeps the name, hides the value.
_ASSIGNMENT: Final = re.compile(
    r"(?i)\b((?:api|access|secret|private)[_-]?key|secret|token|passw(?:or)?d|pwd|credentials?)"
    r"(\"?\s{0,3}[:=]\s{0,3}[\"']?)"
    r"(?!\[REDACTED)([^\s\"',;]{8,300})"
)

_PEM_BEGIN: Final = re.compile(r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----")
_PEM_END: Final = re.compile(r"-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----")


@dataclass(frozen=True)
class Redaction:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _redact_private_keys(text: str, counts: Counter[str]) -> str:
    """Linear scan for PEM private-key blocks. An unterminated block is redacted to the end."""
    pieces: list[str] = []
    position = 0
    while True:
        begin = _PEM_BEGIN.search(text, position)
        if begin is None:
            break
        end = _PEM_END.search(text, begin.end())
        pieces.append(text[position : begin.start()])
        pieces.append(MARK.format("private_key"))
        counts["private_key"] += 1
        if end is None:
            position = len(text)
            break
        position = end.end()
    pieces.append(text[position:])
    return "".join(pieces)


def _redact_segment(segment: str, counts: Counter[str]) -> str:
    for name, pattern in _PATTERNS:
        segment, found = pattern.subn(MARK.format(name), segment)
        counts[name] += found
    segment, found = _URL_CREDENTIALS.subn(MARK.format("url_credentials"), segment)
    counts["url_credentials"] += found

    def _keep_name(match: re.Match[str]) -> str:
        counts["generic_secret"] += 1
        return f"{match.group(1)}{match.group(2)}{MARK.format('generic_secret')}"

    return _ASSIGNMENT.sub(_keep_name, segment)


def redact(text: str) -> Redaction:
    """Replace secrets in ``text`` with ``[REDACTED:<type>]`` and count what was found."""
    counts: Counter[str] = Counter()
    text = _redact_private_keys(text, counts)
    lines: list[str] = []
    for line in text.split("\n"):
        if len(line) <= MAX_SEGMENT:
            lines.append(_redact_segment(line, counts))
        else:
            slices = (line[i : i + MAX_SEGMENT] for i in range(0, len(line), MAX_SEGMENT))
            lines.append("".join(_redact_segment(piece, counts) for piece in slices))
    return Redaction("\n".join(lines), {name: n for name, n in counts.items() if n})

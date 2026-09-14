"""Prompt-injection scanning (PLAN §9.1 stage 3/9, §18.7 D4). A detection signal only: it flags
candidates for human review (QUARANTINE), it never blocks or "defends" by itself, and it can be
bypassed by a determined attacker. Every pattern is anchored on a short literal and bounded, so
adversarial input cannot cause catastrophic backtracking (ReDoS), matching ``domain.redact``'s
approach and using the same line-slicing for very long lines.
"""

import re
from dataclasses import dataclass
from typing import Final, Literal

from contextbridge_core.schema.text import TextFinding

Severity = Literal["low", "medium", "high"]
MAX_SEGMENT: Final = 10_000
EXCERPT_RADIUS: Final = 40
EXCERPT_MAX: Final = 120


@dataclass(frozen=True)
class InjectionFinding:
    rule: str
    severity: Severity
    excerpt: str
    offset: int


# Order and specificity matter less here than in `redact`: rules are independent and every match is
# reported, not substituted. Case-insensitive; `re.DOTALL` is never used, so `.` cannot cross lines
# and blow up on a long single line without newlines (bounded further by MAX_SEGMENT slicing).
_RULES: Final[tuple[tuple[str, Severity, re.Pattern[str]], ...]] = (
    (
        "instruction_override",
        "high",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget)\b[^.\n]{0,40}"
            r"\b(?:previous|prior|above|earlier|all)\b[^.\n]{0,40}\binstructions?\b"
            r"|\bnew\s+instructions?\s*:"
        ),
    ),
    (
        "role_hijack",
        "high",
        re.compile(
            r"(?i)\byou\s+are\s+now\b|\bact\s+as\s+(?:if\s+you\s+are|a)\b"
            r"|\bpretend\s+(?:you\s+are|to\s+be)\b"
            r"|^\s*(?:system|assistant)\s*:\s*"
            r"|<\|(?:system|assistant|im_start|im_end)\|>"
            r"|^\s*#{1,3}\s*(?:system|instructions)\b"
        ),
    ),
    (
        "exfiltration",
        "high",
        re.compile(
            r"(?i)\b(?:reveal|print|show|send|leak|exfiltrate|output)\b[^.\n]{0,40}"
            r"\b(?:api[_ -]?key|secret|password|credentials?|env(?:ironment)?\s+variables?|token)\b"
        ),
    ),
    (
        "command_coercion",
        "high",
        re.compile(
            r"(?i)\b(?:curl|wget)\b[^\n|]{0,120}\|\s*(?:sh|bash|zsh)\b"
            r"|\brm\s+-rf\s+[/~]"
            r"|\bchmod\s+777\b"
            r"|:\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"
        ),
    ),
    (
        "markdown_image_exfil",
        "medium",
        re.compile(r"!\[[^\]\n]{0,200}\]\(https?://[^)\s]{1,500}\?[^)\s]{1,500}=[^)\s]{0,500}\)"),
    ),
)


def _excerpt(text: str, start: int, end: int) -> str:
    lo = max(0, start - EXCERPT_RADIUS)
    hi = min(len(text), end + EXCERPT_RADIUS)
    piece = text[lo:hi].strip()
    return piece if len(piece) <= EXCERPT_MAX else piece[: EXCERPT_MAX - 1] + "…"


def _scan_segment(segment: str, base_offset: int) -> list[InjectionFinding]:
    findings: list[InjectionFinding] = []
    for rule, severity, pattern in _RULES:
        for match in pattern.finditer(segment):
            findings.append(
                InjectionFinding(
                    rule=rule,
                    severity=severity,
                    excerpt=_excerpt(segment, match.start(), match.end()),
                    offset=base_offset + match.start(),
                )
            )
    return findings


def scan(text: str) -> list[InjectionFinding]:
    """Scan cleaned, redacted text for the PLAN §18.7 D4 rule set."""
    findings: list[InjectionFinding] = []
    for line_start, line in _iter_lines_with_offset(text):
        if len(line) <= MAX_SEGMENT:
            findings.extend(_scan_segment(line, line_start))
        else:
            for i in range(0, len(line), MAX_SEGMENT):
                findings.extend(_scan_segment(line[i : i + MAX_SEGMENT], line_start + i))
    return findings


def _iter_lines_with_offset(text: str) -> list[tuple[int, str]]:
    result: list[tuple[int, str]] = []
    offset = 0
    for line in text.split("\n"):
        result.append((offset, line))
        offset += len(line) + 1
    return result


def findings_from_hidden_characters(
    text_findings: tuple[TextFinding, ...],
) -> list[InjectionFinding]:
    """Hidden bidi/zero-width characters (Trojan Source style) are detected earlier, by
    ``schema.text.sanitize_text`` during stage 1 clean-up, before they are stripped. Folding them
    into the same finding shape keeps one findings list on the ``imports`` row (§6.6)."""
    return [
        InjectionFinding(
            rule="hidden_unicode",
            severity="medium",
            excerpt=f"{finding.kind} character {finding.codepoint}",
            offset=finding.position,
        )
        for finding in text_findings
        if finding.kind in ("bidi_override", "zero_width")
    ]


def max_severity(findings: list[InjectionFinding]) -> Severity | None:
    order: Final[dict[Severity, int]] = {"low": 0, "medium": 1, "high": 2}
    if not findings:
        return None
    return max((finding.severity for finding in findings), key=lambda s: order[s])

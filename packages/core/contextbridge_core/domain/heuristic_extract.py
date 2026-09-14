"""``HeuristicProvider``'s parser (PLAN §9.1): no network call, deterministic, and honest about its
limits. It recognizes two formats:

1. **The ContextBridge session-summary template** — a Markdown document with one heading per
   ``ExtractionResult`` section (``## Goal``, ``## Decisions``, ``## Tasks``, ``## Failed
   attempts``, ``## Bugs``, ``## Next actions``, ``## Requirements``, ``## Constraints``,
   ``## Current state``, ``## Preferences``, ``## Tech stack``, ``## Important files``) and a small
   bullet grammar per section, documented above each ``_parse_*`` function below. This is the
   format the MCP prompt ``end_of_session_save`` (Phase 15) asks agents to produce.
2. **Explicit line markers** in otherwise free-form text (``Decision:``, ``TODO:``, ``Done:``,
   ``Bug:``, ``Tried:`` / ``Failed:``), used only when no template heading is found at all.

On an ordinary free-form chat transcript that uses neither, this captures little — by design; full
extraction from arbitrary prose needs an LLM provider.
"""

import re
from typing import Final

from contextbridge_core.schema.extraction import (
    CandidateBug,
    CandidateConstraint,
    CandidateDecision,
    CandidateFailure,
    CandidateFile,
    CandidateNextAction,
    CandidateNote,
    CandidateRequirement,
    CandidateTask,
    CandidateTech,
    CandidateText,
    Evidence,
    EvidencePosition,
    ExtractionResult,
)

_SECTION_ALIASES: Final[dict[str, str]] = {
    "goal": "goal",
    "decisions": "decisions",
    "decision": "decisions",
    "tasks": "tasks",
    "task": "tasks",
    "failed attempts": "failed_attempts",
    "failed attempt": "failed_attempts",
    "failures": "failed_attempts",
    "bugs": "bugs",
    "bug": "bugs",
    "next actions": "next_actions",
    "next action": "next_actions",
    "requirements": "requirements",
    "requirement": "requirements",
    "constraints": "constraints",
    "constraint": "constraints",
    "current state": "current_state",
    "state": "current_state",
    "preferences": "preferences",
    "preference": "preferences",
    "tech stack": "tech_stack",
    "technology": "tech_stack",
    "important files": "important_files",
    "files": "important_files",
}
_HEADING = re.compile(r"(?m)^#{1,3}[ \t]*(.+?)[ \t]*$")
_BULLET = re.compile(r"^[-*][ \t]+")
_TASK_LINE = re.compile(r"(?i)^\[(pending|active|blocked|done|dropped)\][ \t]*(.+)$")
_BUG_LINE = re.compile(r"(?i)^\[(critical|high|medium|low)\][ \t]*(.+)$")
_CATEGORY_LINE = re.compile(r"(?i)^\[([a-z_]+)\][ \t]*(.+)$")
_NEXT_ACTION_TASK_REF = re.compile(r"(?i)^(.*?)[ \t]*\(task:[ \t]*(.+)\)[ \t]*$")
_TECH_LINE = re.compile(r"^(.+?)[ \t]*\(([A-Za-z_]+)\)[ \t]*$")
_TECH_VERSION = re.compile(r"^(.*?)[ \t]+([0-9][\w.\-]*)$")
_FAILURE_INLINE = re.compile(
    r"(?i)^(.*?)[ \t]*[—-][ \t]*(rejected|failed|abandoned)[ \t]*:[ \t]*(.+)$"
)
_KV_LINE = re.compile(r"(?i)^(key|decision|reason|alternatives|subject|value)[ \t]*:[ \t]*(.*)$")
_LINE_MARKERS: Final[tuple[tuple[str, str], ...]] = (
    ("decision", "Decision"),
    ("todo", "TODO"),
    ("done", "Done"),
    ("bug", "Bug"),
    ("tried", "Tried"),
    ("failed", "Failed"),
)


class _Counter:
    """Assigns each candidate a stable, increasing evidence order within one document."""

    def __init__(self) -> None:
        self._n = 0

    def evidence(self, quote: str) -> Evidence:
        self._n += 1
        return Evidence(
            quote=quote[:280] or "(no quote)", position=EvidencePosition(chunk=0, order=self._n)
        )


def _split_sections(text: str) -> dict[str, str]:
    headings = list(_HEADING.finditer(text))
    sections: dict[str, str] = {}
    for index, heading in enumerate(headings):
        key = _SECTION_ALIASES.get(heading.group(1).strip().casefold())
        if key is None:
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        body = text[heading.end() : end]
        sections[key] = sections.get(key, "") + ("\n" if key in sections else "") + body
    return sections


def _bullets(body: str) -> list[list[str]]:
    """Group a section's lines into bullets: a ``- `` line starts a new block, and an indented
    line that follows is a continuation (a ``field: value`` sub-line) of the current block."""
    blocks: list[list[str]] = []
    for raw_line in body.splitlines():
        if not raw_line.strip():
            continue
        if _BULLET.match(raw_line):
            blocks.append([_BULLET.sub("", raw_line).strip()])
        elif blocks and raw_line[:1].isspace():
            blocks[-1].append(raw_line.strip())
    return blocks


def _kv(block: list[str]) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    free_text: list[str] = []
    for line in block:
        match = _KV_LINE.match(line)
        if match:
            fields[match.group(1).casefold()] = match.group(2).strip()
        else:
            free_text.append(line)
    return fields, free_text


# ------------------------------------------------------------------ per-section parsers


def _parse_goal(body: str, counter: _Counter) -> CandidateText | None:
    text = body.strip()
    return CandidateText(text=text[:2000], evidence=counter.evidence(text)) if text else None


def _parse_decisions(body: str, counter: _Counter) -> list[CandidateDecision]:
    """``- key: <key>`` / ``decision: <text>`` / ``reason: <text>`` / ``alternatives: a, b`` (each
    on its own indented line), or a plain ``- <decision text>`` bullet with the key left for
    ``merge`` to infer."""
    result = []
    for block in _bullets(body):
        fields, free_text = _kv(block)
        decision_text = fields.get("decision") or (free_text[0] if free_text else block[0])
        alternatives = [
            item.strip() for item in fields.get("alternatives", "").split(",") if item.strip()
        ][:10]
        reason = fields.get("reason")
        result.append(
            CandidateDecision(
                key=fields.get("key"),
                subject=(fields.get("subject") or fields.get("key") or decision_text)[:200],
                decision=decision_text[:500],
                value=(fields.get("value") or decision_text)[:200],
                reason=reason[:2000] if reason else None,
                alternatives=alternatives,
                evidence=counter.evidence(decision_text),
            )
        )
    return result


def _parse_tasks(body: str) -> list[CandidateTask]:
    """``- [status] title``, with optional indented ``description:``, ``blocked_reason:``, and
    ``related_files:`` (comma-separated) continuation lines."""
    counter = _Counter()
    result = []
    for block in _bullets(body):
        match = _TASK_LINE.match(block[0])
        status, title = (
            (match.group(1).casefold(), match.group(2)) if match else ("pending", block[0])
        )
        fields, _ = _kv_task_like(block[1:])
        files = [
            item.strip() for item in fields.get("related_files", "").split(",") if item.strip()
        ]
        description = fields.get("description")
        blocked_reason = fields.get("blocked_reason")
        result.append(
            CandidateTask(
                title=title.strip()[:200],
                description=description[:4000] if description else None,
                status=status,  # type: ignore[arg-type]
                blocked_reason=blocked_reason[:500] if blocked_reason else None,
                related_files=files[:50],
                evidence=counter.evidence(title),
            )
        )
    return result


def _kv_task_like(lines: list[str]) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    free_text: list[str] = []
    pattern = re.compile(r"(?i)^([a-z_]+)[ \t]*:[ \t]*(.*)$")
    for line in lines:
        match = pattern.match(line)
        if match:
            fields[match.group(1).casefold()] = match.group(2).strip()
        else:
            free_text.append(line)
    return fields, free_text


def _parse_bugs(body: str) -> list[CandidateBug]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        match = _BUG_LINE.match(block[0])
        severity, title = (
            (match.group(1).casefold(), match.group(2)) if match else ("medium", block[0])
        )
        fields, _ = _kv_task_like(block[1:])
        description = fields.get("description")
        result.append(
            CandidateBug(
                title=title.strip()[:200],
                description=description[:4000] if description else None,
                severity=severity,  # type: ignore[arg-type]
                status=fields.get("status", "open"),  # type: ignore[arg-type]
                evidence=counter.evidence(title),
            )
        )
    return result


def _parse_failures(body: str) -> list[CandidateFailure]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        inline = _FAILURE_INLINE.match(block[0])
        fields, _ = _kv_task_like(block[1:])
        if inline:
            attempt, outcome, reason = inline.group(1), inline.group(2).casefold(), inline.group(3)
        else:
            attempt, outcome, reason = block[0], "rejected", fields.get("reason", "")
        recommendation = fields.get("recommendation")
        result.append(
            CandidateFailure(
                attempt=attempt.strip()[:500],
                outcome=outcome,  # type: ignore[arg-type]
                reason=(fields.get("reason") or reason)[:2000] or None,
                recommendation=recommendation[:500] if recommendation else None,
                related_decision_key=fields.get("related_decision_key"),
                evidence=counter.evidence(attempt),
            )
        )
    return result


def _parse_notes(body: str) -> list[CandidateNote]:
    counter = _Counter()
    return [
        CandidateNote(text=block[0][:1000], evidence=counter.evidence(block[0]))
        for block in _bullets(body)
    ]


def _parse_requirements(body: str) -> list[CandidateRequirement]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        match = _CATEGORY_LINE.match(block[0])
        category, text = (match.group(1).casefold(), match.group(2)) if match else (None, block[0])
        if category not in ("functional", "non_functional"):
            category = None
        result.append(
            CandidateRequirement(
                text=text.strip()[:1000],
                category=category,  # type: ignore[arg-type]
                evidence=counter.evidence(text),
            )
        )
    return result


_CONSTRAINT_CATEGORIES: Final = frozenset(
    {"security", "performance", "compliance", "technical", "business", "other"}
)


def _parse_constraints(body: str) -> list[CandidateConstraint]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        match = _CATEGORY_LINE.match(block[0])
        category, text = (match.group(1).casefold(), match.group(2)) if match else (None, block[0])
        if category not in _CONSTRAINT_CATEGORIES:
            category, text = "other", block[0]
        result.append(
            CandidateConstraint(
                text=text.strip()[:1000],
                category=category,  # type: ignore[arg-type]
                evidence=counter.evidence(text),
            )
        )
    return result


def _parse_next_actions(body: str) -> list[CandidateNextAction]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        match = _NEXT_ACTION_TASK_REF.match(block[0])
        text, task_title = (match.group(1), match.group(2)) if match else (block[0], None)
        result.append(
            CandidateNextAction(
                text=text.strip()[:1000],
                related_task_title=task_title[:200] if task_title else None,
                evidence=counter.evidence(text),
            )
        )
    return result


def _parse_tech_stack(body: str) -> list[CandidateTech]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        match = _TECH_LINE.match(block[0])
        name, category = (
            (match.group(1), match.group(2).casefold()) if match else (block[0], "other")
        )
        if category not in (
            "language", "framework", "database", "infrastructure", "library", "tool",
            "service", "other",
        ):  # fmt: skip
            category = "other"
        version_match = _TECH_VERSION.match(name)
        version = version_match.group(2) if version_match else None
        name = version_match.group(1) if version_match else name
        result.append(
            CandidateTech(
                name=name.strip()[:80],
                category=category,  # type: ignore[arg-type]
                version=version[:40] if version else None,
                evidence=counter.evidence(block[0]),
            )
        )
    return result


def _parse_files(body: str) -> list[CandidateFile]:
    counter = _Counter()
    result = []
    for block in _bullets(body):
        path, _, purpose = block[0].partition(":")
        result.append(
            CandidateFile(
                path=path.strip()[:1024],
                purpose=purpose.strip()[:500] or None,
                evidence=counter.evidence(block[0]),
            )
        )
    return result


def _parse_template(sections: dict[str, str]) -> ExtractionResult:
    counter = _Counter()
    return ExtractionResult(
        goal=_parse_goal(sections["goal"], counter) if "goal" in sections else None,
        decisions=_parse_decisions(sections.get("decisions", ""), counter),
        tasks=_parse_tasks(sections.get("tasks", "")),
        failed_attempts=_parse_failures(sections.get("failed_attempts", "")),
        bugs=_parse_bugs(sections.get("bugs", "")),
        next_actions=_parse_next_actions(sections.get("next_actions", "")),
        requirements=_parse_requirements(sections.get("requirements", "")),
        constraints=_parse_constraints(sections.get("constraints", "")),
        current_state=_parse_notes(sections.get("current_state", "")),
        preferences=_parse_notes(sections.get("preferences", "")),
        tech_stack=_parse_tech_stack(sections.get("tech_stack", "")),
        important_files=_parse_files(sections.get("important_files", "")),
    )


# ------------------------------------------------------------------ line-marker fallback

_MARKER_LINE = re.compile(
    r"(?im)^[ \t>*-]*(" + "|".join(name for name, _ in _LINE_MARKERS) + r")[ \t]*:[ \t]*(.+)$"
)


def _parse_line_markers(text: str) -> ExtractionResult:
    counter = _Counter()
    decisions, tasks, failures, bugs = [], [], [], []
    for match in _MARKER_LINE.finditer(text):
        marker, value = match.group(1).casefold(), match.group(2).strip()
        if not value:
            continue
        if marker == "decision":
            decisions.append(
                CandidateDecision(
                    key=None, subject=value[:200], decision=value[:500], value=value[:200],
                    evidence=counter.evidence(value),
                )
            )  # fmt: skip
        elif marker == "todo":
            tasks.append(
                CandidateTask(title=value[:200], status="pending", evidence=counter.evidence(value))
            )
        elif marker == "done":
            tasks.append(
                CandidateTask(title=value[:200], status="done", evidence=counter.evidence(value))
            )
        elif marker == "bug":
            bugs.append(
                CandidateBug(title=value[:200], severity="medium", evidence=counter.evidence(value))
            )
        elif marker in ("tried", "failed"):
            failures.append(
                CandidateFailure(
                    attempt=value[:500], outcome="failed", evidence=counter.evidence(value)
                )
            )
    return ExtractionResult(decisions=decisions, tasks=tasks, failed_attempts=failures, bugs=bugs)


def heuristic_extract(text: str) -> ExtractionResult:
    """Parse cleaned conversation text with no network call (PLAN §9.1's ``HeuristicProvider``)."""
    sections = _split_sections(text)
    if sections:
        return _parse_template(sections)
    return _parse_line_markers(text)

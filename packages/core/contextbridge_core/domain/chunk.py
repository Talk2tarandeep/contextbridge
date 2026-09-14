"""Turn parsing, noise removal, and chunking (PLAN §9.1 stages 4-6).

This is honestly heuristic, like the rest of merge (PLAN §9.4): transcripts come from many tools in
many formats, and a handful of regexes cannot recognize all of them. When no turn markers are found
at all, the whole document becomes one "unknown" turn, which is exactly right for the ContextBridge
session-summary template (``domain.heuristic_extract``) and for the heuristic provider generally,
neither of which needs turn boundaries. Only the LLM providers chunk; see ``services.imports``.
"""

import re
from dataclasses import dataclass
from typing import Final, Literal

from contextbridge_core.domain.normalize import simple_norm
from contextbridge_core.domain.tokens import estimate_tokens

TurnRole = Literal["user", "assistant", "unknown"]

_USER_WORDS: Final = r"user|human|you"
_ASSISTANT_WORDS: Final = r"assistant|claude|chatgpt|gpt-?4o?|gemini|copilot|codex|cursor|ai"
_TURN_START = re.compile(
    rf"(?im)^[ \t]*#{{0,3}}[ \t]*\*{{0,2}}({_USER_WORDS}|{_ASSISTANT_WORDS})\*{{0,2}}[ \t]*:[ \t]*"
)
_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_FILLER: Final = frozenset(
    {
        "hi", "hello", "hey", "thanks", "thank you", "ok", "okay", "sure",
        "sounds good", "got it", "cool", "great", "perfect", "yes", "no", "np",
    }
)  # fmt: skip
_CODE_BLOCK_LINE_LIMIT: Final = 40
_DEFAULT_TARGET_TOKENS: Final = 6_000
_DEFAULT_OVERLAP_RATIO: Final = 0.10


@dataclass(frozen=True)
class Turn:
    role: TurnRole
    text: str


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    turn_count: int


def _normalize_role(label: str) -> TurnRole:
    return "user" if re.fullmatch(_USER_WORDS, label, re.IGNORECASE) else "assistant"


def parse_turns(text: str) -> list[Turn]:
    """Split cleaned transcript text into turns by role marker (``User:``, ``**Claude:**``, a
    Markdown ``### Assistant`` heading, ...). Text with no recognizable markers is one turn."""
    matches = list(_TURN_START.finditer(text))
    if not matches:
        stripped = text.strip()
        return [Turn("unknown", stripped)] if stripped else []
    turns: list[Turn] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end() : end].strip()
        if body:
            turns.append(Turn(_normalize_role(match.group(1)), body))
    return turns


def _collapse_code_blocks(text: str) -> str:
    def _stub(match: re.Match[str]) -> str:
        line_count = match.group(1).count("\n") + 1
        if line_count <= _CODE_BLOCK_LINE_LIMIT:
            return match.group(0)
        return f"[code block omitted: {line_count} lines]"

    return _FENCE.sub(_stub, text)


def clean_turns(turns: list[Turn]) -> list[Turn]:
    """Stage 5: drop greeting/filler-only turns and stub out long repeated code dumps, so they
    don't waste chunk budget the extractor would otherwise spend on conversational noise."""
    cleaned: list[Turn] = []
    for turn in turns:
        if simple_norm(turn.text).rstrip(".!") in _FILLER:
            continue
        cleaned.append(Turn(turn.role, _collapse_code_blocks(turn.text)))
    return cleaned


def _render(turns: list[Turn]) -> str:
    label = {"user": "User", "assistant": "Assistant", "unknown": "Message"}
    return "\n\n".join(f"{label[turn.role]}: {turn.text}" for turn in turns)


def chunk_turns(
    turns: list[Turn],
    *,
    target_tokens: int = _DEFAULT_TARGET_TOKENS,
    overlap_ratio: float = _DEFAULT_OVERLAP_RATIO,
) -> list[Chunk]:
    """Stage 6: group turns into ~``target_tokens``-token, turn-aligned chunks with a trailing
    overlap carried into the next chunk, so a fact mentioned right at a chunk boundary is not lost
    to either extraction call."""
    if not turns:
        return []
    sizes = [estimate_tokens(turn.text) for turn in turns]
    overlap_budget = max(0, round(target_tokens * overlap_ratio))

    chunks: list[Chunk] = []
    current: list[Turn] = []
    current_tokens = 0
    start = 0
    while start < len(turns):
        current = [turns[start]]
        current_tokens = sizes[start]
        end = start + 1
        while end < len(turns) and current_tokens + sizes[end] <= target_tokens:
            current.append(turns[end])
            current_tokens += sizes[end]
            end += 1
        chunks.append(Chunk(index=len(chunks), text=_render(current), turn_count=len(current)))
        if end >= len(turns):
            break
        # Walk back from `end` while staying within the overlap budget, turn-aligned.
        overlap_tokens = 0
        next_start = end
        while next_start > start and overlap_tokens + sizes[next_start - 1] <= overlap_budget:
            next_start -= 1
            overlap_tokens += sizes[next_start]
        start = next_start if next_start > start else end
    return chunks

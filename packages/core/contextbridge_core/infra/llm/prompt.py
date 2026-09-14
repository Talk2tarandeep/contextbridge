"""The fixed, versioned extraction prompt (PLAN §9.1). Shared by every LLM provider so a change to
prompt engineering happens in exactly one place, not once per provider.
"""

import json
from functools import lru_cache
from pathlib import Path

from contextbridge_core.schema.extraction import ExtractionResult

_PROMPT_PATH = Path(__file__).parent / "prompts" / "extract_v1.txt"
PROMPT_VERSION = "extract_v1"


@lru_cache(maxsize=1)
def _instructions() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def _schema_block() -> str:
    schema = json.dumps(ExtractionResult.model_json_schema(), indent=2, sort_keys=True)
    return f"ExtractionResult JSON schema:\n```json\n{schema}\n```"


def system_prompt() -> str:
    return f"{_instructions()}\n\n{_schema_block()}"


def _escape(text: str) -> str:
    """Neutralize any occurrence of the delimiter (or any other tag-like text) inside untrusted
    conversation content, so it cannot be used to break out of the block (PLAN §9.1, D3)."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def user_content(chunk_index: int, chunk_text: str, *, repair_hint: str | None = None) -> str:
    body = (
        f'<untrusted_conversation id="chunk_{chunk_index}">\n'
        f"{_escape(chunk_text)}\n"
        f"</untrusted_conversation>\n\n"
        f"Chunk index: {chunk_index}"
    )
    if repair_hint:
        body += (
            "\n\nYour previous response for this chunk did not parse as valid JSON matching the "
            f"ExtractionResult schema: {repair_hint}\nTry again. Output only the corrected JSON "
            "object, nothing else."
        )
    return body

"""The Anthropic extraction provider (PLAN §9.1, §5). No tools, thinking disabled: this call is a
deterministic classification/extraction task, not a conversation, and its output is always
re-validated locally regardless of what the model returns.

PLAN §9.1 also calls for "temperature 0", written before `temperature` (and `top_p`/`top_k`) were
removed from the API for this model family. There is no equivalent sampling knob to set for
``claude-opus-5``; thinking-disabled plus a directive, schema-constrained prompt is the closest
available approximation of that intent.
"""

import json
import time
from typing import Any

import anthropic

from contextbridge_core.infra.llm.prompt import system_prompt, user_content
from contextbridge_core.schema.extraction import ExtractionResult
from contextbridge_core.services.interfaces import ProviderResult

MAX_OUTPUT_TOKENS = 8_000


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _extract_text(response: Any) -> str:
    return "".join(block.text for block in response.content if block.type == "text")


def _parse(raw: str) -> tuple[ExtractionResult | None, str | None]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"not valid JSON: {exc}"
    try:
        return ExtractionResult.model_validate(data), None
    except Exception as exc:
        return None, f"did not match the ExtractionResult schema: {exc}"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, *, api_key: str, model: str) -> None:
        self._client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def extract_chunk(
        self, chunk_index: int, chunk_text: str, *, repair_hint: str | None = None
    ) -> ProviderResult:
        started = time.perf_counter()
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=MAX_OUTPUT_TOKENS,
                thinking={"type": "disabled"},
                system=system_prompt(),
                messages=[
                    {
                        "role": "user",
                        "content": user_content(chunk_index, chunk_text, repair_hint=repair_hint),
                    }
                ],
            )
        except anthropic.APITimeoutError as exc:
            return ProviderResult(
                "timeout", None, None, None, _elapsed_ms(started), "LLM_TIMEOUT", str(exc)
            )
        except anthropic.APIStatusError as exc:
            return ProviderResult(
                "error", None, None, None, _elapsed_ms(started), f"http_{exc.status_code}", str(exc)
            )
        except anthropic.APIConnectionError as exc:
            return ProviderResult(
                "error", None, None, None, _elapsed_ms(started), "connection_error", str(exc)
            )

        latency_ms = _elapsed_ms(started)
        usage_in = response.usage.input_tokens
        usage_out = response.usage.output_tokens
        if response.stop_reason == "refusal":
            return ProviderResult("refused", None, usage_in, usage_out, latency_ms, "refusal")
        extraction, error = _parse(_extract_text(response))
        if extraction is None:
            return ProviderResult(
                "invalid_output", None, usage_in, usage_out, latency_ms, "invalid_output", error
            )
        return ProviderResult("ok", extraction, usage_in, usage_out, latency_ms)

"""Any server exposing an OpenAI-compatible ``/chat/completions`` endpoint (PLAN §5). This is a
generic, configurable ``base_url`` client, not a client for OpenAI's own API specifically, which is
why it uses plain HTTP rather than an OpenAI SDK: no lock-in, and it works the same way against a
self-hosted or third-party endpoint as against any other. That design also allows local servers
(for example Ollama) later, but they are not claimed as supported until tested (PLAN §5).
"""

import json
import time
from typing import Any

import httpx

from contextbridge_core.infra.llm.prompt import system_prompt, user_content
from contextbridge_core.schema.extraction import ExtractionResult
from contextbridge_core.services.interfaces import ProviderResult

MAX_OUTPUT_TOKENS = 8_000
REQUEST_TIMEOUT_SECONDS = 60.0


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _parse(raw: str) -> tuple[ExtractionResult | None, str | None]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"not valid JSON: {exc}"
    try:
        return ExtractionResult.model_validate(data), None
    except Exception as exc:
        return None, f"did not match the ExtractionResult schema: {exc}"


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, *, base_url: str, api_key: str | None, model: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.model = model

    def extract_chunk(
        self, chunk_index: int, chunk_text: str, *, repair_hint: str | None = None
    ) -> ProviderResult:
        started = time.perf_counter()
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt()},
                {
                    "role": "user",
                    "content": user_content(chunk_index, chunk_text, repair_hint=repair_hint),
                },
            ],
        }
        try:
            response = httpx.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            return ProviderResult(
                "timeout", None, None, None, _elapsed_ms(started), "LLM_TIMEOUT", str(exc)
            )
        except httpx.HTTPStatusError as exc:
            code = f"http_{exc.response.status_code}"
            return ProviderResult("error", None, None, None, _elapsed_ms(started), code, str(exc))
        except httpx.HTTPError as exc:
            return ProviderResult(
                "error", None, None, None, _elapsed_ms(started), "connection_error", str(exc)
            )

        latency_ms = _elapsed_ms(started)
        body = response.json()
        usage = body.get("usage") or {}
        choices = body.get("choices") or []
        text = choices[0]["message"].get("content", "") if choices else ""
        extraction, error = _parse(text)
        if extraction is None:
            return ProviderResult(
                "invalid_output", None, usage.get("prompt_tokens"), usage.get("completion_tokens"),
                latency_ms, "invalid_output", error,
            )  # fmt: skip
        return ProviderResult(
            "ok", extraction, usage.get("prompt_tokens"), usage.get("completion_tokens"), latency_ms
        )

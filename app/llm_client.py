"""
Thin abstraction over the three supported LLM providers.

Each provider implementation exposes a single method, `complete_json`,
which sends the system + user prompt and returns the raw text response
plus token usage. JSON parsing/validation is deliberately NOT done here -
that lives in `qualification_service.py` so retry logic can differ from
transport logic.
"""
from __future__ import annotations

import abc
import logging
import time
from dataclasses import dataclass

from app.config import Settings

logger = logging.getLogger("lead_qualifier.llm_client")


class LLMError(Exception):
    """Raised when the LLM provider call fails outright (network, auth, timeout)."""


@dataclass
class LLMResult:
    raw_text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    provider: str
    model: str


class BaseLLMClient(abc.ABC):
    provider_name: str = "base"

    def __init__(self, settings: Settings):
        self.settings = settings

    @abc.abstractmethod
    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        """Call the provider and return raw text output + usage."""
        raise NotImplementedError


class OpenAIClient(BaseLLMClient):
    provider_name = "openai"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        if not settings.openai_api_key:
            raise LLMError("OPENAI_API_KEY is not configured")
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise LLMError("openai package is not installed") from exc
        self._client = OpenAI(api_key=settings.openai_api_key, timeout=settings.llm_timeout_seconds)

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        start = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=self.settings.openai_model,
                temperature=self.settings.llm_temperature,
                max_tokens=self.settings.llm_max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
        except Exception as exc:  # noqa: BLE001 - surface as domain error
            raise LLMError(f"OpenAI request failed: {exc}") from exc

        latency_ms = int((time.perf_counter() - start) * 1000)
        choice = response.choices[0]
        usage = response.usage

        return LLMResult(
            raw_text=choice.message.content or "",
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            latency_ms=latency_ms,
            provider=self.provider_name,
            model=self.settings.openai_model,
        )


class AnthropicClient(BaseLLMClient):
    provider_name = "anthropic"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        if not settings.anthropic_api_key:
            raise LLMError("ANTHROPIC_API_KEY is not configured")
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise LLMError("anthropic package is not installed") from exc
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key, timeout=settings.llm_timeout_seconds
        )

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        start = time.perf_counter()
        try:
            response = self._client.messages.create(
                model=self.settings.anthropic_model,
                max_tokens=self.settings.llm_max_tokens,
                temperature=self.settings.llm_temperature,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Anthropic request failed: {exc}") from exc

        latency_ms = int((time.perf_counter() - start) * 1000)
        text_blocks = [block.text for block in response.content if getattr(block, "type", "") == "text"]
        raw_text = "".join(text_blocks)

        return LLMResult(
            raw_text=raw_text,
            input_tokens=getattr(response.usage, "input_tokens", 0) or 0,
            output_tokens=getattr(response.usage, "output_tokens", 0) or 0,
            latency_ms=latency_ms,
            provider=self.provider_name,
            model=self.settings.anthropic_model,
        )


class GeminiClient(BaseLLMClient):
    provider_name = "gemini"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        if not settings.gemini_api_key:
            raise LLMError("GEMINI_API_KEY is not configured")
        try:
            import google.generativeai as genai
        except ImportError as exc:  # pragma: no cover
            raise LLMError("google-generativeai package is not installed") from exc
        genai.configure(api_key=settings.gemini_api_key)
        self._genai = genai
        self._model = genai.GenerativeModel(
            model_name=settings.gemini_model,
            system_instruction=system_prompt_placeholder(),
        )

    def complete_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        start = time.perf_counter()
        try:
            # Gemini's system_instruction is fixed at model-construction time in
            # older SDK versions; safest cross-version approach is to prepend it.
            full_prompt = f"{system_prompt}\n\n{user_prompt}"
            response = self._model.generate_content(
                full_prompt,
                generation_config={
                    "temperature": self.settings.llm_temperature,
                    "max_output_tokens": self.settings.llm_max_tokens,
                    "response_mime_type": "application/json",
                },
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Gemini request failed: {exc}") from exc

        latency_ms = int((time.perf_counter() - start) * 1000)
        raw_text = response.text or ""
        usage_meta = getattr(response, "usage_metadata", None)
        input_tokens = getattr(usage_meta, "prompt_token_count", 0) or 0
        output_tokens = getattr(usage_meta, "candidates_token_count", 0) or 0

        return LLMResult(
            raw_text=raw_text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            provider=self.provider_name,
            model=self.settings.gemini_model,
        )


def system_prompt_placeholder() -> str:
    # Gemini client needs *something* at construction time; the real system
    # prompt is prepended to the user prompt in complete_json for portability
    # across google-generativeai SDK versions.
    return "You are a helpful assistant that only outputs valid JSON."


_PROVIDER_MAP: dict[str, type[BaseLLMClient]] = {
    "openai": OpenAIClient,
    "anthropic": AnthropicClient,
    "gemini": GeminiClient,
}


def get_llm_client(settings: Settings) -> BaseLLMClient:
    provider_cls = _PROVIDER_MAP.get(settings.llm_provider)
    if provider_cls is None:
        raise LLMError(f"Unknown LLM provider: {settings.llm_provider}")
    logger.info("Initializing LLM client for provider=%s", settings.llm_provider)
    return provider_cls(settings)

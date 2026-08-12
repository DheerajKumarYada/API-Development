"""
Core orchestration for turning a validated lead into a LeadQualification.

Flow:
    1. Check cache (keyed on lead payload + prompt version + model).
    2. If miss: call the configured LLM provider.
    3. Parse + validate the JSON the model returned.
    4. On parse/validation failure, retry once with a stricter repair prompt.
    5. If the LLM is unavailable or still unusable after retries, fall back
       to the deterministic heuristic scorer so the API never hard-fails.
    6. Cache and return the result along with usage/cost metadata.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass

from pydantic import ValidationError

from app.cache import TTLCache, make_cache_key
from app.config import Settings
from app.heuristics import heuristic_qualify
from app.llm_client import BaseLLMClient, LLMError
from app.prompts import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt
from app.schemas import LeadQualification, LeadQualifyRequest, UsageInfo

logger = logging.getLogger("lead_qualifier.service")

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)

_PRICE_TABLE = {
    "openai": ("openai_price_input_per_1k", "openai_price_output_per_1k"),
    "anthropic": ("anthropic_price_input_per_1k", "anthropic_price_output_per_1k"),
    "gemini": ("gemini_price_input_per_1k", "gemini_price_output_per_1k"),
}


class QualificationError(Exception):
    """Raised when qualification fails even after fallback (should be rare)."""


@dataclass
class QualificationOutcome:
    qualification: LeadQualification
    usage: UsageInfo


def _extract_json(raw_text: str) -> dict:
    """Best-effort extraction of a JSON object from model output.

    Models with response_format=json_object should return clean JSON, but
    we defensively strip markdown fences / leading-trailing prose in case a
    provider/model doesn't fully respect that setting.
    """
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        # drop a leading "json" language tag if present
        text = re.sub(r"^json\s*", "", text, flags=re.IGNORECASE)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = _JSON_BLOCK_RE.search(text)
    if match:
        return json.loads(match.group(0))

    raise ValueError("No JSON object could be extracted from model output")


def _estimate_cost(settings: Settings, provider: str, input_tokens: int, output_tokens: int) -> float:
    keys = _PRICE_TABLE.get(provider)
    if not keys:
        return 0.0
    input_key, output_key = keys
    input_price = getattr(settings, input_key, 0.0)
    output_price = getattr(settings, output_key, 0.0)
    return round((input_tokens / 1000) * input_price + (output_tokens / 1000) * output_price, 6)


def _call_llm_with_retries(
    client: BaseLLMClient, settings: Settings, system_prompt: str, user_prompt: str
):
    """Calls the LLM and retries on transient errors or unparsable JSON.

    Returns (parsed_dict, llm_result). Raises LLMError/ValueError if all
    attempts are exhausted.
    """
    last_exc: Exception | None = None
    attempt_prompt = user_prompt

    for attempt in range(1, settings.llm_max_retries + 2):  # +1 initial +1 retry minimum
        try:
            result = client.complete_json(system_prompt, attempt_prompt)
            parsed = _extract_json(result.raw_text)
            return parsed, result
        except (LLMError, ValueError, json.JSONDecodeError) as exc:
            last_exc = exc
            logger.warning(
                "LLM attempt %d/%d failed: %s",
                attempt,
                settings.llm_max_retries + 1,
                exc,
            )
            # On a parse failure (not a transport failure), sharpen the ask
            # for the retry so we don't just repeat the same mistake.
            if isinstance(exc, (ValueError, json.JSONDecodeError)):
                attempt_prompt = (
                    user_prompt
                    + "\n\nIMPORTANT: Your previous response was not valid JSON. "
                    "Respond with ONLY the JSON object, no markdown, no commentary."
                )
            time.sleep(min(0.5 * attempt, 2.0))

    assert last_exc is not None
    raise last_exc


def qualify_lead(
    lead: LeadQualifyRequest,
    client: BaseLLMClient,
    settings: Settings,
    cache: TTLCache,
) -> QualificationOutcome:
    payload = lead.model_dump(mode="json")
    model_name = getattr(settings, f"{settings.llm_provider}_model")
    cache_key = make_cache_key(payload, PROMPT_VERSION, model_name)

    if settings.cache_enabled:
        cached = cache.get(cache_key)
        if cached is not None:
            logger.info("Cache hit for lead=%s company=%s", lead.email, lead.company)
            qualification, usage = cached
            usage = usage.model_copy(update={"cached": True, "latency_ms": 0})
            return QualificationOutcome(qualification=qualification, usage=usage)

    user_prompt = build_user_prompt(payload)

    try:
        parsed, llm_result = _call_llm_with_retries(client, settings, SYSTEM_PROMPT, user_prompt)
        qualification = LeadQualification.model_validate(parsed)

        cost = _estimate_cost(
            settings, llm_result.provider, llm_result.input_tokens, llm_result.output_tokens
        )
        usage = UsageInfo(
            input_tokens=llm_result.input_tokens,
            output_tokens=llm_result.output_tokens,
            total_tokens=llm_result.input_tokens + llm_result.output_tokens,
            estimated_cost_usd=cost,
            llm_provider=llm_result.provider,
            llm_model=llm_result.model,
            cached=False,
            latency_ms=llm_result.latency_ms,
        )

    except ValidationError as exc:
        logger.error("LLM output failed schema validation, falling back to heuristic: %s", exc)
        qualification = heuristic_qualify(lead)
        usage = UsageInfo(llm_provider="heuristic_fallback", llm_model="rule_based_v1", cached=False)

    except (LLMError, ValueError, json.JSONDecodeError) as exc:
        logger.error("LLM call failed after retries, falling back to heuristic: %s", exc)
        qualification = heuristic_qualify(lead)
        usage = UsageInfo(llm_provider="heuristic_fallback", llm_model="rule_based_v1", cached=False)

    if settings.cache_enabled and usage.llm_provider != "heuristic_fallback":
        cache.set(cache_key, (qualification, usage))

    return QualificationOutcome(qualification=qualification, usage=usage)

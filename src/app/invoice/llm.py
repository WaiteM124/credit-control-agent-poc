"""Model adapters. The offline adapter is labelled and is not a real model."""

from __future__ import annotations

import json
import math
import re
from typing import Any

import httpx

from app.invoice.models import Invoice, ModelSuggestion, RetrievalHit
from app.model_config import get_runtime_model
from app.settings import Settings

OFFLINE_MODEL_ID = "offline-deterministic-invoice-coder"
OFFLINE_LABEL = (
    "OFFLINE DETERMINISTIC MODEL: outputs are for tests and CI only, not real model quality."
)

# Azure Retail Prices API, currency GBP, UK South, retrieved 29 December 2026.
# Figures are list prices per 1,000 tokens as returned by the API (rounded).
_AZURE_GPT4O_MINI_GBP_PER_1K_INPUT = 0.0001
_AZURE_GPT4O_MINI_GBP_PER_1K_OUTPUT = 0.0005
# Microsoft published USD list prices converted only when a sourced rate is supplied.
_USD_PER_GBP_ENV = "USD_PER_GBP"


class InvalidConfidenceError(ValueError):
    """Model returned a confidence value outside [0, 1] or non-numeric."""

    pass


def _validate_confidence(raw_value: object) -> float:
    """Return confidence in [0, 1] or raise InvalidConfidenceError.

    Valid values are real numbers between 0 and 1 inclusive. Invalid values
    include: values outside [0, 1], booleans, NaN, infinity, and non-numeric
    types. Missing confidence defaults to 0.0.
    """
    if raw_value is None:
        return 0.0
    if isinstance(raw_value, bool):
        raise InvalidConfidenceError(f"Confidence must be numeric, not boolean: {raw_value!r}")
    try:
        value = float(raw_value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise InvalidConfidenceError(f"Confidence must be numeric: {raw_value!r}") from exc
    if not math.isfinite(value):
        raise InvalidConfidenceError(f"Confidence must be finite: {raw_value!r}")
    if not (0.0 <= value <= 1.0):
        raise InvalidConfidenceError(f"Confidence must be between 0 and 1, got {value!r}")
    return value


def _parse_suggestion(raw: str) -> tuple[str | None, float, str, str | None]:
    """Parse model output. Returns (cost_code, confidence, rationale, error).

    When parsing fails or confidence is invalid, the error string is set and
    confidence defaults to 0.0 so the caller can fail closed to review.
    """
    text = raw.strip()
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    payload: dict[str, Any]
    if match:
        payload = json.loads(match.group(0))
    else:
        payload = json.loads(text)
    cost_code = payload.get("cost_code")
    if cost_code is not None:
        cost_code = str(cost_code)
    rationale = str(payload.get("rationale", ""))
    try:
        confidence = _validate_confidence(payload.get("confidence"))
        return cost_code, confidence, rationale, None
    except InvalidConfidenceError as exc:
        return cost_code, 0.0, rationale, str(exc)


def _offline_suggest(invoice: Invoice, hits: list[RetrievalHit]) -> ModelSuggestion:
    """Keyword stand-in used only when LLM_PROVIDER=offline."""
    description = invoice.description.lower()
    chosen: RetrievalHit | None = None
    for hit in hits:
        if hit.cost_code and any(
            token in description for token in hit.title.lower().split() if len(token) > 3
        ):
            chosen = hit
            break
    if chosen is None and hits:
        chosen = hits[0]
    if chosen is None:
        return ModelSuggestion(
            cost_code=None,
            confidence=0.0,
            rationale=f"{OFFLINE_LABEL} No policy was retrieved.",
            raw_output="{}",
            model_id=OFFLINE_MODEL_ID,
            prompt_name="invoice_cost_code",
            prompt_version="local",
            prompt_label="local-fallback",
            used_fallback_prompt=True,
            labelled_offline=True,
        )
    confidence = 0.92 if chosen.score >= 0.15 and not chosen.stale else 0.55
    if "maybe" in description or "various" in description:
        confidence = 0.4
    payload = {
        "cost_code": chosen.cost_code,
        "confidence": confidence,
        "rationale": f"{OFFLINE_LABEL} Matched {chosen.policy_id}.",
    }
    raw = json.dumps(payload)
    return ModelSuggestion(
        cost_code=chosen.cost_code,
        confidence=confidence,
        rationale=payload["rationale"],
        raw_output=raw,
        model_id=OFFLINE_MODEL_ID,
        prompt_name="invoice_cost_code",
        prompt_version="local",
        prompt_label="local-fallback",
        used_fallback_prompt=True,
        input_tokens=None,
        output_tokens=None,
        cost_usd=None,
        cost_gbp=None,
        labelled_offline=True,
    )


def _cost_from_usage(
    *,
    model_id: str,
    input_tokens: int | None,
    output_tokens: int | None,
    provider: str,
    settings: Settings,
) -> tuple[float | None, float | None, str | None]:
    if input_tokens is None or output_tokens is None:
        return None, None, None
    if provider == "azure_openai" and "gpt-4o-mini" in model_id:
        gbp = (input_tokens / 1000.0) * _AZURE_GPT4O_MINI_GBP_PER_1K_INPUT + (
            output_tokens / 1000.0
        ) * _AZURE_GPT4O_MINI_GBP_PER_1K_OUTPUT
        return None, round(gbp, 8), "azure-retail-gbp-uksouth-gpt-4o-mini"
    if (
        provider == "local"
        and settings.local_example_price_gbp_per_1k_input is not None
        and settings.local_example_price_gbp_per_1k_output is not None
    ):
        gbp = (input_tokens / 1000.0) * settings.local_example_price_gbp_per_1k_input + (
            output_tokens / 1000.0
        ) * settings.local_example_price_gbp_per_1k_output
        return (
            None,
            round(gbp, 8),
            "labelled-example-price-not-a-vendor-tariff",
        )
    return None, None, None


def _chat_completions(
    *,
    settings: Settings,
    model_id: str,
    temperature: float,
    max_tokens: int,
    prompt: str,
) -> tuple[str, int | None, int | None]:
    if settings.llm_provider == "azure_openai":
        if not settings.azure_openai_endpoint or not settings.azure_openai_deployment:
            raise RuntimeError("Azure OpenAI endpoint and deployment must be set")
        if settings.llm_api_key is None:
            raise RuntimeError("LLM_API_KEY is required for Azure OpenAI")
        url = (
            f"{settings.azure_openai_endpoint.rstrip('/')}/openai/deployments/"
            f"{settings.azure_openai_deployment}/chat/completions"
            f"?api-version={settings.azure_openai_api_version}"
        )
        headers = {"api-key": settings.llm_api_key.get_secret_value()}
        body = {
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
    else:
        if settings.llm_api_key is None and settings.llm_provider != "local":
            raise RuntimeError("LLM_API_KEY is required for the configured provider")
        if settings.llm_provider == "local":
            if not (settings.llm_base_url or "").strip():
                raise RuntimeError(
                    "LLM_BASE_URL is required when LLM_PROVIDER=local. "
                    "Refusing to fall back to a cloud provider."
                )
            local_base = settings.llm_base_url
            if local_base is None:
                raise RuntimeError(
                    "LLM_BASE_URL is required when LLM_PROVIDER=local. "
                    "Refusing to fall back to a cloud provider."
                )
            base = local_base.rstrip("/")
        else:
            base = (settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        url = f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if settings.llm_api_key is not None:
            headers["Authorization"] = f"Bearer {settings.llm_api_key.get_secret_value()}"
        body = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
    with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
        response = client.post(url, headers=headers, json=body)
        response.raise_for_status()
        payload = response.json()
    content = payload["choices"][0]["message"]["content"]
    usage = payload.get("usage") or {}
    input_tokens = usage.get("prompt_tokens")
    output_tokens = usage.get("completion_tokens")
    return str(content), input_tokens, output_tokens


def suggest_cost_code(
    invoice: Invoice,
    hits: list[RetrievalHit],
    *,
    settings: Settings,
    prompt_text: str,
    prompt_name: str,
    prompt_version: str,
    prompt_label: str,
    used_fallback_prompt: bool,
) -> ModelSuggestion:
    params = get_runtime_model(
        "chat",
        provider=settings.llm_provider,
        environment=settings.app_env,
        override=settings.llm_model,
    )
    if settings.llm_provider == "offline":
        suggestion = _offline_suggest(invoice, hits)
        suggestion.prompt_name = prompt_name
        suggestion.prompt_version = prompt_version
        suggestion.prompt_label = prompt_label
        suggestion.used_fallback_prompt = used_fallback_prompt
        return suggestion
    try:
        raw, input_tokens, output_tokens = _chat_completions(
            settings=settings,
            model_id=params.id,
            temperature=params.temperature,
            max_tokens=params.max_tokens,
            prompt=prompt_text,
        )
        cost_code, confidence, rationale, confidence_error = _parse_suggestion(raw)
        cost_usd, cost_gbp, cost_label = _cost_from_usage(
            model_id=params.id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            provider=settings.llm_provider,
            settings=settings,
        )
        return ModelSuggestion(
            cost_code=cost_code,
            confidence=confidence,
            rationale=rationale,
            raw_output=raw,
            model_id=params.id,
            prompt_name=prompt_name,
            prompt_version=prompt_version,
            prompt_label=prompt_label,
            used_fallback_prompt=used_fallback_prompt,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            cost_gbp=cost_gbp,
            cost_label=cost_label,
            error=confidence_error,
        )
    except Exception as exc:
        return ModelSuggestion(
            cost_code=None,
            confidence=0.0,
            rationale="Model call failed; routing to a person.",
            raw_output="",
            model_id=params.id,
            prompt_name=prompt_name,
            prompt_version=prompt_version,
            prompt_label=prompt_label,
            used_fallback_prompt=used_fallback_prompt,
            error=f"{type(exc).__name__}: {exc}",
        )

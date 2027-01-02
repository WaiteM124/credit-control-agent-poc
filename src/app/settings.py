"""Typed process settings. Fail closed if a required variable is missing.

`.env.example` lists every field in this module, with placeholders only.
Call `Settings(_env_file=None)` in tests to ignore a local `.env` file.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "staging", "production"]
LlmProvider = Literal["offline", "openai", "azure_openai", "local"]


class Settings(BaseSettings):
    """Runtime settings loaded from the environment (and optional `.env`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Environment = "local"
    log_level: str = "INFO"
    app_release: str = "0.2.0"
    llm_provider: LlmProvider = "offline"
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_api_version: str = "2024-10-21"
    azure_openai_deployment: str | None = None
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str | None = None
    langfuse_base_url: str | None = None
    prompt_label: str = "production"
    retrieval_mode: Literal["normal", "wrong_policy"] = "normal"
    retrieval_min_score: float = Field(default=0.1, ge=0.0, le=1.0)
    # Auto-approve needs a stronger retrieval match than the WARNING floor.
    # 0.3 sits above RETRIEVAL_MIN_SCORE (0.1) and below the lowest approve-case
    # top score on the 21-case set (0.3333, travel-small-approve).
    retrieval_auto_approve_min_score: float = Field(default=0.3, ge=0.0, le=1.0)
    # Approve cases on that set have margin at least 0.3333. Conflict cases have 0.0.
    retrieval_auto_approve_margin: float = Field(default=0.15, ge=0.0, le=1.0)
    min_description_content_words: int = Field(default=2, ge=1)
    confidence_threshold: float = Field(default=0.7, ge=0.0, le=1.0)
    self_consistency_enabled: bool = False
    auto_approve_limit_gbp: float = Field(default=500.0, gt=0)
    review_queue_path: str = "var/review_queue.jsonl"
    mask_before_model: bool = True
    llm_timeout_seconds: float = Field(default=30.0, gt=0)
    local_example_price_gbp_per_1k_input: float | None = Field(default=None, ge=0)
    local_example_price_gbp_per_1k_output: float | None = Field(default=None, ge=0)

    @field_validator(
        "llm_api_key",
        "langfuse_public_key",
        "langfuse_secret_key",
        "langfuse_host",
        "langfuse_base_url",
        "llm_base_url",
        "llm_model",
        "azure_openai_endpoint",
        "azure_openai_deployment",
        "local_example_price_gbp_per_1k_input",
        "local_example_price_gbp_per_1k_output",
        mode="before",
    )
    @classmethod
    def empty_to_none(cls, value: object) -> object:
        if value == "":
            return None
        return value

    @model_validator(mode="after")
    def warn_when_model_payload_is_unmasked(self) -> Self:
        if not self.mask_before_model:
            logging.getLogger("app").warning(
                "MASK_BEFORE_MODEL is off. The model provider receives unmasked fields. "
                "Traces are still masked."
            )
        return self

    @model_validator(mode="after")
    def reject_bare_azure_deployment_outside_local(self) -> Self:
        if self.app_env == "local" or self.llm_provider != "azure_openai":
            return self
        deployment = (self.azure_openai_deployment or "").strip()
        if not deployment:
            raise ValueError(
                "AZURE_OPENAI_DEPLOYMENT is required when APP_ENV is staging or production"
            )
        if deployment in {
            "gpt-4o-mini",
            "gpt-4o",
            "gpt-4",
            "gpt-4.1",
            "gpt-4.1-mini",
            "gpt-35-turbo",
        }:
            raise ValueError(
                "AZURE_OPENAI_DEPLOYMENT must be a pinned deployment version, not a bare alias"
            )
        return self

    @model_validator(mode="after")
    def require_local_base_url(self) -> Self:
        if self.llm_provider == "local" and not (self.llm_base_url or "").strip():
            raise ValueError(
                "LLM_BASE_URL is required when LLM_PROVIDER=local. "
                "Point it at the local OpenAI-compatible server, for example "
                "http://127.0.0.1:11434/v1 for Ollama. The process will not "
                "fall back to a cloud provider."
            )
        return self

    @model_validator(mode="after")
    def require_llm_key_outside_local(self) -> Self:
        if self.app_env != "local" and self.llm_provider != "offline" and self.llm_api_key is None:
            raise ValueError("LLM_API_KEY is required when APP_ENV is staging or production")
        if self.app_env != "local" and self.llm_api_key is None and self.llm_provider == "offline":
            raise ValueError("LLM_API_KEY is required when APP_ENV is staging or production")
        return self

    @model_validator(mode="after")
    def auto_approve_score_above_retrieval_floor(self) -> Self:
        if self.retrieval_auto_approve_min_score <= self.retrieval_min_score:
            raise ValueError(
                "RETRIEVAL_AUTO_APPROVE_MIN_SCORE must be higher than RETRIEVAL_MIN_SCORE"
            )
        return self

    @model_validator(mode="after")
    def reject_unresolved_pass_references(self) -> Self:
        secrets = (
            ("LLM_API_KEY", self.llm_api_key),
            ("LANGFUSE_PUBLIC_KEY", self.langfuse_public_key),
            ("LANGFUSE_SECRET_KEY", self.langfuse_secret_key),
        )
        unresolved = [
            name
            for name, value in secrets
            if value is not None and "pass://" in value.get_secret_value()
        ]
        if unresolved:
            raise ValueError(
                "Unresolved Proton Pass reference in "
                + ", ".join(unresolved)
                + ". Run the command through pass-cli; see docs/secrets.md."
            )
        return self

    def secret_values(self) -> list[str]:
        """Plain secret strings, for redaction only. Never log these."""
        values: list[str] = []
        secrets = (
            self.llm_api_key,
            self.langfuse_public_key,
            self.langfuse_secret_key,
        )
        for item in secrets:
            if item is not None:
                plain = item.get_secret_value()
                if plain:
                    values.append(plain)
        return values

    def langfuse_url(self) -> str | None:
        """Return the Langfuse server URL, normalising any trailing slash.

        LANGFUSE_BASE_URL takes precedence over LANGFUSE_HOST when both are
        set. To let an exported LANGFUSE_HOST from the shell take effect,
        leave LANGFUSE_BASE_URL unset (blank or commented out in .env).
        """
        url = self.langfuse_base_url or self.langfuse_host
        if url:
            return url.rstrip("/")
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    from app.secrets import require_new_secrets

    require_new_secrets()
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()

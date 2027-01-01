from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.model_config import get_model, load_models
from app.settings import Settings


def test_staging_and_production_model_ids_are_dated() -> None:
    config = load_models()
    for environment in ("staging", "production"):
        for name in ("chat", "judge"):
            model_id = config.environments[environment][name].id
            assert model_id == "gpt-4o-mini-2024-07-18"


def test_bare_alias_is_rejected_outside_local(tmp_path: Path) -> None:
    path = tmp_path / "models.yaml"
    path.write_text(
        "\n".join(
            [
                "default_environment: local",
                "environments:",
                "  local:",
                "    chat:",
                "      id: offline-deterministic-credit-control-agent",
                "      temperature: 0.0",
                "      max_tokens: 400",
                "  staging:",
                "    chat:",
                "      id: gpt-4o-mini",
                "      temperature: 0.0",
                "      max_tokens: 400",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="not a dated version"):
        load_models(path)


def test_local_offline_id_is_allowed() -> None:
    assert get_model("chat", "local").id == "offline-deterministic-credit-control-agent"


def test_azure_bare_deployment_rejected_in_staging(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("LLM_PROVIDER", "azure_openai")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")
    with pytest.raises(ValidationError, match="pinned deployment"):
        Settings(_env_file=None)

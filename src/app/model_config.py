"""Load model ids and generation parameters from config/models.yaml."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.paths import repo_root

_DATED_MODEL = re.compile(r"20\d{2}-\d{2}-\d{2}")
_BARE_ALIASES = frozenset(
    {
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4",
        "gpt-4.1",
        "gpt-4.1-mini",
        "gpt-35-turbo",
    }
)


class ModelParams(BaseModel):
    id: str
    temperature: float = 0.2
    max_tokens: int = Field(gt=0)


class ModelsFile(BaseModel):
    default_environment: str
    environments: dict[str, dict[str, ModelParams]]


@lru_cache(maxsize=1)
def load_models(path: Path | None = None) -> ModelsFile:
    models_path = path or (repo_root() / "config" / "models.yaml")
    raw: Any = yaml.safe_load(models_path.read_text(encoding="utf-8"))
    config = ModelsFile.model_validate(raw)
    _reject_bare_aliases(config)
    return config


def _reject_bare_aliases(config: ModelsFile) -> None:
    """Staging and production must pin a dated model id, not a moving alias."""
    for environment, models in config.environments.items():
        if environment == "local":
            continue
        for name, params in models.items():
            if params.id in _BARE_ALIASES or _DATED_MODEL.search(params.id) is None:
                raise ValueError(
                    f"{environment}.{name} model id {params.id!r} is not a dated version"
                )


def clear_models_cache() -> None:
    load_models.cache_clear()


def get_model(
    name: str = "chat",
    environment: str | None = None,
    *,
    path: Path | None = None,
) -> ModelParams:
    config = load_models(path)
    env = environment or config.default_environment
    try:
        models = config.environments[env]
    except KeyError as exc:
        raise KeyError(f"unknown model environment {env!r}") from exc
    try:
        return models[name]
    except KeyError as exc:
        raise KeyError(f"unknown model {name!r} in environment {env!r}") from exc


def _reject_undated_override(model_id: str, environment: str) -> None:
    if environment == "local":
        return
    if model_id in _BARE_ALIASES or _DATED_MODEL.search(model_id) is None:
        raise ValueError(f"{environment} model id {model_id!r} is not a dated version")


def runtime_model_override() -> str | None:
    """Per-run model id from LLM_MODEL, if set."""
    value = os.environ.get("LLM_MODEL", "").strip()
    return value or None


def get_runtime_model(
    name: str,
    *,
    provider: str,
    environment: str,
    override: str | None = None,
) -> ModelParams:
    """Return the chat or judge model for the active provider.

    ``LLM_MODEL`` or ``override`` replaces the id from ``config/models.yaml``
    for this process. Staging and production overrides must still be dated
    versions.
    """
    if provider == "local":
        local_name = "chat_local" if name == "chat" else "judge_local"
        params = get_model(local_name, environment)
    else:
        params = get_model(name, environment)
    chosen = (override or "").strip() or runtime_model_override()
    if chosen is None or name != "chat":
        return params
    if provider == "offline":
        raise ValueError(
            "LLM_MODEL cannot override the labelled offline stand-in. "
            "Set LLM_PROVIDER to local, openai or azure_openai to choose a model."
        )
    _reject_undated_override(chosen, environment)
    return params.model_copy(update={"id": chosen})

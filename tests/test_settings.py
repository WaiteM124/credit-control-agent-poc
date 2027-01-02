from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.paths import repo_root
from app.settings import Settings


def _example_env_keys(path: Path) -> set[str]:
    keys: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        keys.add(line.split("=", 1)[0])
    return keys


def test_settings_defaults_to_local_when_app_env_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """app_env defaults to 'local' when APP_ENV is not set.

    This allows langfuse_setup and dashboards to run without requiring
    APP_ENV, matching cash-application-poc's behaviour.
    """
    monkeypatch.delenv("APP_ENV", raising=False)
    settings = Settings(_env_file=None)
    assert settings.app_env == "local"


def test_settings_fail_closed_without_llm_key_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_load_when_app_env_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    settings = Settings(_env_file=None)
    assert settings.app_env == "local"


def test_env_example_matches_settings_fields() -> None:
    example_keys = _example_env_keys(repo_root() / ".env.example")
    field_keys = {name.upper() for name in Settings.model_fields}
    assert example_keys == field_keys


def test_langfuse_url_normalises_trailing_slash(monkeypatch: pytest.MonkeyPatch) -> None:
    """Trailing slashes should be stripped so URLs don't double up."""
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LANGFUSE_HOST", "http://localhost:3000/")
    settings = Settings(_env_file=None)
    assert settings.langfuse_url() == "http://localhost:3000"


def test_langfuse_base_url_takes_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    """LANGFUSE_BASE_URL overrides LANGFUSE_HOST when both are set."""
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LANGFUSE_HOST", "http://host.example/")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://base.example/")
    settings = Settings(_env_file=None)
    assert settings.langfuse_url() == "http://base.example"


def test_langfuse_host_used_when_base_url_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty LANGFUSE_BASE_URL lets LANGFUSE_HOST take effect."""
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LANGFUSE_HOST", "http://host.example/")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "")
    settings = Settings(_env_file=None)
    assert settings.langfuse_url() == "http://host.example"


def test_env_example_does_not_set_langfuse_base_url() -> None:
    """.env.example should not set LANGFUSE_BASE_URL to avoid overriding shell exports."""
    example_path = repo_root() / ".env.example"
    for raw in example_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key == "LANGFUSE_BASE_URL":
            assert value == "", (
                ".env.example sets LANGFUSE_BASE_URL; leave it blank so "
                "an exported LANGFUSE_HOST is not overridden"
            )

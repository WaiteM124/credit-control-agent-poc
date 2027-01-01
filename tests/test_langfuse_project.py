from __future__ import annotations

import pytest

from app.langfuse_project import (
    LangfuseProjectError,
    intended_project_name,
    require_intended_project,
)
from app.load_langfuse_keys import (
    apply_langfuse_host,
    load_langfuse_keys,
    login_item_references,
    resolve_langfuse_host,
)
from app.settings import Settings


class _Settings:
    langfuse_public_key = None
    langfuse_secret_key = None


def test_intended_project_name_comes_from_domain() -> None:
    assert intended_project_name() == "credit-control-agent-poc"


def test_login_item_references_use_username_and_password() -> None:
    refs = login_item_references(item="credit-control-agent-poc")
    assert refs["LANGFUSE_PUBLIC_KEY"] == "pass://Personal/credit-control-agent-poc/username"
    assert refs["LANGFUSE_SECRET_KEY"] == "pass://Personal/credit-control-agent-poc/password"


def test_key_loader_sets_host_default_and_override() -> None:
    environ: dict[str, str] = {}
    loaded = load_langfuse_keys(
        item="demo",
        fetch=lambda reference: "public" if reference.endswith("/username") else "secret",
        environ=environ,
    )
    assert loaded["LANGFUSE_PUBLIC_KEY"] == "public"
    assert loaded["LANGFUSE_SECRET_KEY"] == "secret"
    assert environ["LANGFUSE_HOST"] == "http://localhost:3000"
    assert resolve_langfuse_host(override="http://langfuse.example:3000") == (
        "http://langfuse.example:3000"
    )
    apply_langfuse_host("http://langfuse.example:3000", environ=environ)
    assert environ["LANGFUSE_HOST"] == "http://langfuse.example:3000"


def test_require_intended_project_rejects_foreign_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.langfuse_project.connected_projects",
        lambda _settings: [{"name": "some-other-poc"}],
    )
    settings = Settings(
        _env_file=None,
        app_env="local",
        llm_provider="offline",
        langfuse_public_key="pk",
        langfuse_secret_key="sk",
    )
    with pytest.raises(LangfuseProjectError, match="dedicated"):
        require_intended_project(settings)

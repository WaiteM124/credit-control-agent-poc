"""Load versioned prompt files and, when configured, Langfuse prompt versions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.paths import repo_root
from app.settings import Settings
from app.tracing.client import Tracer


@dataclass(frozen=True)
class LoadedPrompt:
    name: str
    version: str
    label: str
    text: str
    used_fallback: bool
    langfuse_prompt: object | None = None


def load_prompt(name: str, version: int, *, directory: Path | None = None) -> str:
    """Return the text of `prompts/{name}.v{version}.txt`."""
    root = directory or (repo_root() / "prompts")
    path = root / f"{name}.v{version}.txt"
    if not path.is_file():
        raise FileNotFoundError(f"prompt not found: {path}")
    return path.read_text(encoding="utf-8")


def compile_prompt(template: str, **variables: str) -> str:
    compiled = template
    for key, value in variables.items():
        compiled = compiled.replace("{{" + key + "}}", value)
    return compiled


def load_runtime_prompt(
    name: str,
    *,
    settings: Settings,
    tracer: Tracer,
    fallback_version: int = 1,
    version: int | None = None,
) -> LoadedPrompt:
    """Fetch a labelled Langfuse prompt, or the local file if that is unavailable."""
    local_version = version if version is not None else fallback_version
    fallback = load_prompt(name, local_version)
    client = tracer.client
    if client is None:
        return LoadedPrompt(
            name=name,
            version=str(local_version),
            label="local-fallback",
            text=fallback,
            used_fallback=True,
        )
    try:
        if version is not None:
            prompt = client.get_prompt(
                name,
                version=version,
                fallback=fallback,
            )
        else:
            prompt = client.get_prompt(
                name,
                label=settings.prompt_label,
                fallback=fallback,
            )
        text = getattr(prompt, "prompt", fallback)
        if not isinstance(text, str):
            text = fallback
        resolved_version = str(getattr(prompt, "version", local_version))
        used_fallback = bool(getattr(prompt, "is_fallback", False))
        return LoadedPrompt(
            name=name,
            version=resolved_version,
            label="local-fallback" if used_fallback else settings.prompt_label,
            text=text,
            used_fallback=used_fallback,
            langfuse_prompt=None if used_fallback else prompt,
        )
    except Exception:
        return LoadedPrompt(
            name=name,
            version=str(local_version),
            label="local-fallback",
            text=fallback,
            used_fallback=True,
        )

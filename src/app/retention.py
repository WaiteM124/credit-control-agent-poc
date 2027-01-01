"""Retention periods and deletion of annotation and eval exports."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.paths import repo_root

EXPORT_DIRS = (
    Path("evals") / "reports",
    Path("var"),
)


class EnvironmentRetention(BaseModel):
    langfuse_days: int = Field(ge=3)
    export_days: int = Field(ge=1)


class RetentionFile(BaseModel):
    environments: dict[str, EnvironmentRetention]


def load_retention(path: Path | None = None) -> RetentionFile:
    target = path or (repo_root() / "config" / "retention.yaml")
    raw: Any = yaml.safe_load(target.read_text(encoding="utf-8"))
    return RetentionFile.model_validate(raw)


def retention_for(environment: str) -> EnvironmentRetention:
    config = load_retention()
    try:
        return config.environments[environment]
    except KeyError as exc:
        raise KeyError(f"no retention configured for {environment}") from exc


def export_paths(root: Path | None = None) -> list[Path]:
    base = root or repo_root()
    found: list[Path] = []
    for relative in EXPORT_DIRS:
        directory = base / relative
        if not directory.is_dir():
            continue
        for path in directory.rglob("*"):
            if path.is_file():
                found.append(path)
    return found


def purge_exports(*, days: int, root: Path | None = None, now: float | None = None) -> list[Path]:
    """Delete export files older than ``days``. Returns the deleted paths."""
    if days < 1:
        raise ValueError("days must be at least 1")
    cutoff = (now if now is not None else time.time()) - (days * 86400)
    deleted: list[Path] = []
    for path in export_paths(root):
        if path.stat().st_mtime < cutoff:
            path.unlink()
            deleted.append(path)
    return deleted

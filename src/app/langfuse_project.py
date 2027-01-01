"""Confirm Langfuse keys belong to this POC's dedicated project."""

from __future__ import annotations

from typing import Any

from app.domain_config import load_domain


class LangfuseProjectError(SystemExit):
    """Raised when the connected Langfuse project is not the intended one."""


def poc_marker() -> str:
    """Marker written onto dashboards, widgets and score configs this POC creates."""
    return f"[poc:{load_domain().name}]"


def intended_project_name() -> str:
    name = load_domain().langfuse_project_name.strip()
    if not name:
        raise LangfuseProjectError(
            "config/domain.yaml is missing langfuse_project_name. "
            "Each POC needs its own dedicated Langfuse project."
        )
    return name


def connected_projects(settings: Any) -> list[dict[str, Any]]:
    from app.langfuse_setup import _get

    response = _get(settings, "/api/public/projects")
    if response.status_code == 403:
        raise LangfuseProjectError(
            "Langfuse rejected the project lookup. Use a project-scoped API key "
            "for this POC's dedicated project, not an organisation key."
        )
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise LangfuseProjectError("Langfuse project lookup did not return a data list")
    return [item for item in data if isinstance(item, dict)]


def require_intended_project(settings: Any) -> dict[str, Any]:
    """Fail unless the keys resolve to the project named in domain config."""
    expected = intended_project_name()
    projects = connected_projects(settings)
    names = [str(item.get("name") or "") for item in projects]
    if len(projects) != 1:
        raise LangfuseProjectError(
            "Langfuse keys must resolve to exactly one project. "
            f"Expected {expected!r}, got {names!r}."
        )
    actual = names[0]
    if actual != expected:
        raise LangfuseProjectError(
            f"Langfuse keys resolve to project {actual!r}, but this POC expects "
            f"{expected!r}. Create a dedicated project and store that project's "
            "keys in Proton Pass. Do not reuse another POC's project."
        )
    return projects[0]

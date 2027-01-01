"""Provision versioned Langfuse dashboards through the unstable public API.

Langfuse 4.107 accepts classic widgets on POST/PATCH
`/api/public/unstable/dashboard-widgets`. Create and update by name so a
re-run does not duplicate tiles. Multi-query formula widgets cannot be
authored through this REST contract.

Prune mode (--prune) removes widgets owned by this POC's marker that are
not in the current spec. Dry-run by default; use --confirm to delete.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import httpx

from app.domain_config import load_domain
from app.langfuse_setup import _auth, _base, _get
from app.settings import get_settings

DEFINITION_PATH = load_domain().dashboard_path()
SHARED_DASHBOARDS = (
    "POC - Client overview",
    "POC - Engineering",
    "POC - Sign-off",
)
ALLOWED_VIEWS = frozenset(
    {
        "observations",
        "scores-numeric",
        "scores-boolean",
        "scores-categorical",
        "billable-units",
    }
)
ALLOWED_CHART_TYPES = frozenset(
    {
        "LINE_TIME_SERIES",
        "AREA_TIME_SERIES",
        "BAR_TIME_SERIES",
        "HORIZONTAL_BAR",
        "VERTICAL_BAR",
        "PIE",
        "NUMBER",
        "HISTOGRAM",
        "PIVOT_TABLE",
    }
)


def required_dashboards() -> tuple[str, ...]:
    return (load_domain().overview_dashboard, *SHARED_DASHBOARDS)


WIDGET_FIELDS = (
    "name",
    "description",
    "view",
    "dimensions",
    "metrics",
    "filters",
    "chartType",
    "hideRowTotals",
    "hideColumnTotals",
)


class DashboardProvisionError(SystemExit):
    """Raised when Langfuse rejects a dashboard write."""


def load_definitions(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the versioned dashboard definition."""
    target = path or DEFINITION_PATH
    payload = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("dashboard definition must be a JSON object")
    if payload.get("version") != 1:
        raise ValueError("dashboard definition version must be 1")
    dashboards = payload.get("dashboards")
    if not isinstance(dashboards, list) or not dashboards:
        raise ValueError("dashboard definition must list dashboards")
    names = [str(item.get("name") or "") for item in dashboards if isinstance(item, dict)]
    missing = [name for name in required_dashboards() if name not in names]
    if missing:
        raise ValueError("dashboard definition missing: " + ", ".join(missing))
    for dashboard in dashboards:
        _validate_dashboard(dashboard)
    return payload


def _validate_dashboard(dashboard: Any) -> None:
    if not isinstance(dashboard, dict):
        raise ValueError("each dashboard must be an object")
    if not str(dashboard.get("name") or "").strip():
        raise ValueError("dashboard name is required")
    widgets = dashboard.get("widgets")
    if not isinstance(widgets, list) or not widgets:
        raise ValueError(f"dashboard {dashboard.get('name')} must list widgets")
    seen: set[str] = set()
    for widget in widgets:
        if not isinstance(widget, dict):
            raise ValueError("each widget must be an object")
        name = str(widget.get("name") or "").strip()
        if not name:
            raise ValueError("widget name is required")
        if name in seen:
            raise ValueError(f"duplicate widget name: {name}")
        seen.add(name)
        view = widget.get("view")
        if view not in ALLOWED_VIEWS:
            raise ValueError(f"widget {name} uses unsupported view {view}")
        chart = widget.get("chartType")
        if chart not in ALLOWED_CHART_TYPES:
            raise ValueError(f"widget {name} uses unsupported chartType {chart}")
        for field in ("dimensions", "metrics", "filters"):
            if not isinstance(widget.get(field), list):
                raise ValueError(f"widget {name} field {field} must be a list")
        placement = widget.get("placement")
        if not isinstance(placement, dict):
            raise ValueError(f"widget {name} needs a placement")


def widget_payload(widget: dict[str, Any]) -> dict[str, Any]:
    """Return the classic REST body for one widget."""
    return {field: widget[field] for field in WIDGET_FIELDS if field in widget}


def _patch(settings: Any, path: str, payload: dict[str, Any]) -> httpx.Response:
    public, secret = _auth(settings)
    return httpx.patch(
        f"{_base(settings)}{path}",
        json=payload,
        auth=(public, secret),
        timeout=30.0,
    )


def _post(settings: Any, path: str, payload: dict[str, Any]) -> httpx.Response:
    public, secret = _auth(settings)
    return httpx.post(
        f"{_base(settings)}{path}",
        json=payload,
        auth=(public, secret),
        timeout=30.0,
    )


def _delete(settings: Any, path: str) -> httpx.Response:
    public, secret = _auth(settings)
    return httpx.delete(
        f"{_base(settings)}{path}",
        auth=(public, secret),
        timeout=30.0,
    )


def _raise_for_write(response: httpx.Response, action: str) -> None:
    if response.status_code < 400:
        return
    detail = response.text[:400]
    if response.status_code == 409:
        raise DashboardProvisionError(
            f"{action} returned 409. A widget saved in the Langfuse UI may have "
            "been upgraded past the classic REST contract. "
            f"Response: {detail}"
        )
    raise DashboardProvisionError(f"{action} failed ({response.status_code}): {detail}")


def _list_all(settings: Any, path: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        response = _get(settings, f"{path}?limit=100&page={page}")
        response.raise_for_status()
        payload = response.json()
        batch = payload.get("data") or []
        if not isinstance(batch, list):
            raise DashboardProvisionError(f"{path} did not return a data list")
        items.extend(item for item in batch if isinstance(item, dict))
        meta = payload.get("meta") or {}
        total_pages = int(meta.get("totalPages") or 1)
        if page >= total_pages:
            break
        page += 1
    return items


def _index_by_name(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for item in items:
        name = item.get("name")
        if isinstance(name, str) and name and name not in indexed:
            indexed[name] = item
    return indexed


def _placed_widget_ids(dashboard: dict[str, Any]) -> set[str]:
    definition = dashboard.get("definition") or {}
    widgets = definition.get("widgets") if isinstance(definition, dict) else None
    placed: set[str] = set()
    if not isinstance(widgets, list):
        return placed
    for item in widgets:
        if isinstance(item, dict) and item.get("widgetId"):
            placed.add(str(item["widgetId"]))
    return placed


def _owned_by_this_poc(item: dict[str, Any], marker: str) -> bool:
    description = str(item.get("description") or "")
    return marker in description


def _warn_not_owned(item: dict[str, Any], *, kind: str, name: str, marker: str) -> bool:
    """Return True if item is owned by this POC, False with a warning if not.

    Idempotent provisioning: when an item exists without the POC marker, skip
    updating it but adopt it for placement purposes. Never abort the whole setup.
    """
    if _owned_by_this_poc(item, marker):
        return True
    print(
        f"WARNING: {kind} {name!r} already exists without this POC's marker "
        f"({marker}). Skipping update but adopting for placements. "
        "To fully manage this item, use a dedicated Langfuse project."
    )
    return False


def provision_dashboards(
    settings: Any,
    *,
    definition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create or update every dashboard and widget named in the definition."""
    from app.langfuse_project import poc_marker

    marker = poc_marker()
    spec = definition or load_definitions()
    widgets_by_name = _index_by_name(_list_all(settings, "/api/public/unstable/dashboard-widgets"))
    dashboards_by_name = _index_by_name(_list_all(settings, "/api/public/unstable/dashboards"))
    report: dict[str, Any] = {"version": spec["version"], "dashboards": []}

    for dashboard in spec["dashboards"]:
        dash_name = str(dashboard["name"])
        widget_ids: dict[str, str] = {}
        widget_actions: list[dict[str, str]] = []
        for widget in dashboard["widgets"]:
            name = str(widget["name"])
            payload = widget_payload(widget)
            description = str(payload.get("description") or "")
            if marker not in description:
                payload["description"] = f"{marker} {description}".strip()
            existing = widgets_by_name.get(name)
            if existing and existing.get("id"):
                widget_id = str(existing["id"])
                is_owned = _warn_not_owned(existing, kind="Widget", name=name, marker=marker)
                if is_owned:
                    response = _patch(
                        settings,
                        f"/api/public/unstable/dashboard-widgets/{widget_id}",
                        payload,
                    )
                    _raise_for_write(response, f"update widget {name}")
                    action = "updated"
                else:
                    action = "skipped"
            else:
                response = _post(settings, "/api/public/unstable/dashboard-widgets", payload)
                _raise_for_write(response, f"create widget {name}")
                widget_id = str(response.json()["id"])
                widgets_by_name[name] = {
                    "id": widget_id,
                    "name": name,
                    "description": payload.get("description") or "",
                }
                action = "created"
            widget_ids[name] = widget_id
            widget_actions.append({"name": name, "id": widget_id, "action": action})

        existing_dash = dashboards_by_name.get(dash_name)
        dash_description = str(dashboard.get("description") or "")
        if marker not in dash_description:
            dash_description = f"{marker} {dash_description}".strip()
        dash_payload = {
            "name": dash_name,
            "description": dash_description,
            "defaultDateRange": dashboard.get("defaultDateRange"),
        }
        if existing_dash and existing_dash.get("id"):
            dash_id = str(existing_dash["id"])
            is_owned = _warn_not_owned(
                existing_dash, kind="Dashboard", name=dash_name, marker=marker
            )
            if is_owned:
                response = _patch(
                    settings,
                    f"/api/public/unstable/dashboards/{dash_id}",
                    {
                        "description": dash_payload["description"],
                        "defaultDateRange": dash_payload["defaultDateRange"],
                    },
                )
                _raise_for_write(response, f"update dashboard {dash_name}")
                dash_action = "updated"
            else:
                dash_action = "skipped"
        else:
            response = _post(settings, "/api/public/unstable/dashboards", dash_payload)
            _raise_for_write(response, f"create dashboard {dash_name}")
            dash_id = str(response.json()["id"])
            dashboards_by_name[dash_name] = {
                "id": dash_id,
                "name": dash_name,
                "description": dash_payload["description"],
            }
            dash_action = "created"

        detail = _get(settings, f"/api/public/unstable/dashboards/{dash_id}")
        detail.raise_for_status()
        placed = _placed_widget_ids(detail.json())
        placements: list[dict[str, str]] = []
        for widget in dashboard["widgets"]:
            name = str(widget["name"])
            widget_id = widget_ids[name]
            if widget_id in placed:
                placements.append({"name": name, "action": "reused"})
                continue
            placement = widget["placement"]
            response = _post(
                settings,
                f"/api/public/unstable/dashboards/{dash_id}/placements",
                {
                    "type": "widget",
                    "widgetId": widget_id,
                    "x": placement.get("x"),
                    "y": placement.get("y"),
                    "width": placement.get("width"),
                    "height": placement.get("height"),
                },
            )
            _raise_for_write(response, f"place widget {name} on {dash_name}")
            placed.add(widget_id)
            placements.append({"name": name, "action": "placed"})

        report["dashboards"].append(
            {
                "name": dash_name,
                "id": dash_id,
                "action": dash_action,
                "widgets": widget_actions,
                "placements": placements,
            }
        )
    return report


def prune_dashboards(
    settings: Any,
    *,
    definition: dict[str, Any] | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Remove provisioner-owned widgets not in the current spec.

    Only deletes widgets that have this POC's marker in their description
    but are not in the current dashboard definition. Dry-run by default;
    pass confirm=True to actually delete.

    Returns a report of widgets that would be or were deleted.
    """
    from app.langfuse_project import poc_marker

    marker = poc_marker()
    spec = definition or load_definitions()
    spec_widget_names: set[str] = set()
    for dashboard in spec["dashboards"]:
        for widget in dashboard["widgets"]:
            spec_widget_names.add(str(widget["name"]))

    widgets = _list_all(settings, "/api/public/unstable/dashboard-widgets")
    to_prune: list[dict[str, Any]] = []
    for widget in widgets:
        name = widget.get("name")
        widget_id = widget.get("id")
        if not name or not widget_id:
            continue
        if name in spec_widget_names:
            continue
        if not _owned_by_this_poc(widget, marker):
            continue
        to_prune.append({"name": name, "id": widget_id})

    report: dict[str, Any] = {
        "mode": "prune",
        "dry_run": not confirm,
        "marker": marker,
        "widgets": [],
    }
    for widget in to_prune:
        name = widget["name"]
        widget_id = widget["id"]
        if confirm:
            response = _delete(settings, f"/api/public/unstable/dashboard-widgets/{widget_id}")
            if response.status_code < 400:
                action = "deleted"
            else:
                action = f"failed ({response.status_code})"
        else:
            action = "would delete"
        report["widgets"].append({"name": name, "id": widget_id, "action": action})

    return report


def main() -> int:
    from app.langfuse_project import require_intended_project

    parser = argparse.ArgumentParser(description="Provision or prune Langfuse dashboards.")
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Remove provisioner-owned widgets not in the current spec (dry-run by default).",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="With --prune, actually delete widgets instead of dry-run.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if settings.langfuse_public_key is None or settings.langfuse_secret_key is None:
        raise SystemExit("Langfuse keys are required")
    require_intended_project(settings)

    if args.prune:
        report = prune_dashboards(settings, confirm=args.confirm)
    else:
        report = provision_dashboards(settings)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from tests.test_trace_flags import RecordingTracer, _invoice, _settings

from app.dashboards import (
    DEFINITION_PATH,
    DashboardProvisionError,
    load_definitions,
    provision_dashboards,
    prune_dashboards,
    widget_payload,
)
from app.invoice.pipeline import process_invoice, process_invoice_payload, prompt_trace_tags
from app.settings import Settings


class _FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "error",
                request=httpx.Request("GET", "http://langfuse.test"),
                response=httpx.Response(self.status_code),
            )

    def json(self) -> Any:
        return self._payload


class FakeLangfuse:
    """In-memory stand-in for the unstable dashboard endpoints."""

    def __init__(self) -> None:
        self.widgets: dict[str, dict[str, Any]] = {}
        self.dashboards: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self._seq = 0

    def _id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq}"

    def get(self, settings: Any, path: str) -> _FakeResponse:
        del settings
        self.calls.append(("GET", path))
        route = path.split("?", 1)[0]
        if route == "/api/public/unstable/dashboard-widgets":
            data = list(self.widgets.values())
            return _FakeResponse(
                {"data": data, "meta": {"page": 1, "totalPages": 1, "totalItems": len(data)}}
            )
        if route == "/api/public/unstable/dashboards":
            data = [
                {key: value for key, value in item.items() if key != "definition"}
                for item in self.dashboards.values()
            ]
            return _FakeResponse(
                {"data": data, "meta": {"page": 1, "totalPages": 1, "totalItems": len(data)}}
            )
        if route.startswith("/api/public/unstable/dashboards/"):
            dash_id = route.rsplit("/", 1)[-1]
            for item in self.dashboards.values():
                if item["id"] == dash_id:
                    return _FakeResponse(item)
            return _FakeResponse({"message": "missing"}, status_code=404)
        return _FakeResponse({"message": "unknown"}, status_code=404)

    def post(self, settings: Any, path: str, payload: dict[str, Any]) -> _FakeResponse:
        del settings
        self.calls.append(("POST", path))
        if path == "/api/public/unstable/dashboard-widgets":
            widget_id = self._id("widget")
            stored = {"id": widget_id, **payload}
            self.widgets[str(payload["name"])] = stored
            return _FakeResponse(stored)
        if path == "/api/public/unstable/dashboards":
            dash_id = self._id("dash")
            stored = {
                "id": dash_id,
                "name": payload["name"],
                "description": payload.get("description") or "",
                "definition": {"widgets": []},
            }
            self.dashboards[str(payload["name"])] = stored
            return _FakeResponse(stored)
        if path.endswith("/placements"):
            dash_id = path.split("/")[-2]
            for item in self.dashboards.values():
                if item["id"] == dash_id:
                    placement = {
                        "type": "widget",
                        "id": self._id("place"),
                        "widgetId": payload["widgetId"],
                    }
                    item["definition"]["widgets"].append(placement)
                    return _FakeResponse(placement)
            return _FakeResponse({"message": "missing"}, status_code=404)
        return _FakeResponse({"message": "unknown"}, status_code=404)

    def patch(self, settings: Any, path: str, payload: dict[str, Any]) -> _FakeResponse:
        del settings
        self.calls.append(("PATCH", path))
        if "/dashboard-widgets/" in path:
            widget_id = path.rsplit("/", 1)[-1]
            for name, item in self.widgets.items():
                if item["id"] == widget_id:
                    item.update(payload)
                    self.widgets[name] = item
                    return _FakeResponse(item)
            return _FakeResponse({"message": "missing"}, status_code=404)
        if path.startswith("/api/public/unstable/dashboards/"):
            dash_id = path.rsplit("/", 1)[-1]
            for item in self.dashboards.values():
                if item["id"] == dash_id:
                    item.update(payload)
                    return _FakeResponse(item)
            return _FakeResponse({"message": "missing"}, status_code=404)
        return _FakeResponse({"message": "unknown"}, status_code=404)

    def delete(self, settings: Any, path: str) -> _FakeResponse:
        del settings
        self.calls.append(("DELETE", path))
        if "/dashboard-widgets/" in path:
            widget_id = path.rsplit("/", 1)[-1]
            for name, item in list(self.widgets.items()):
                if item["id"] == widget_id:
                    del self.widgets[name]
                    return _FakeResponse({"success": True})
            return _FakeResponse({"message": "missing"}, status_code=404)
        return _FakeResponse({"message": "unknown"}, status_code=404)


def _langfuse_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="local",
        llm_provider="offline",
        langfuse_public_key="pk-lf-test",
        langfuse_secret_key="sk-lf-test",
        langfuse_base_url="http://langfuse.test",
    )


def test_definition_lists_required_dashboards_and_real_score_names() -> None:
    spec = load_definitions()
    names = [item["name"] for item in spec["dashboards"]]
    assert names == [
        "Invoice quality cost speed errors",
        "POC - Client overview",
        "POC - Engineering",
        "POC - Sign-off",
    ]
    blob = DEFINITION_PATH.read_text(encoding="utf-8")
    for score_name in (
        "decision",
        "approval_basis",
        "human_decision_correct",
        "human_cost_code_correct",
        "retrieval_top_score",
        "model_confidence",
        "decision_exact",
        "cost_code_exact",
    ):
        assert score_name in blob
    for dashboard in spec["dashboards"]:
        for widget in dashboard["widgets"]:
            assert widget["view"] != "traces"
            payload = widget_payload(widget)
            assert "placement" not in payload


def test_definition_rejects_traces_view(tmp_path: Any) -> None:
    spec = load_definitions()
    spec["dashboards"][0]["widgets"][0]["view"] = "traces"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported view"):
        load_definitions(path)


def test_provision_creates_then_updates_without_duplicate_placements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeLangfuse()
    monkeypatch.setattr("app.dashboards._get", fake.get)
    monkeypatch.setattr("app.dashboards._post", fake.post)
    monkeypatch.setattr("app.dashboards._patch", fake.patch)
    settings = _langfuse_settings()

    first = provision_dashboards(settings)
    assert [item["action"] for item in first["dashboards"]] == [
        "created",
        "created",
        "created",
        "created",
    ]
    expected_widgets = sum(len(item["widgets"]) for item in load_definitions()["dashboards"])
    widget_posts = [
        call for call in fake.calls if call == ("POST", "/api/public/unstable/dashboard-widgets")
    ]
    placement_posts = [
        call for call in fake.calls if call[0] == "POST" and call[1].endswith("/placements")
    ]
    assert len(widget_posts) == expected_widgets
    assert len(placement_posts) == expected_widgets

    fake.calls.clear()
    second = provision_dashboards(settings)
    assert [item["action"] for item in second["dashboards"]] == [
        "updated",
        "updated",
        "updated",
        "updated",
    ]
    assert all(
        widget["action"] == "updated" for dash in second["dashboards"] for widget in dash["widgets"]
    )
    assert all(
        placement["action"] == "reused"
        for dash in second["dashboards"]
        for placement in dash["placements"]
    )
    assert not any(call[0] == "POST" for call in fake.calls)
    expected_widgets = sum(len(item["widgets"]) for item in load_definitions()["dashboards"])
    assert sum(len(item["definition"]["widgets"]) for item in fake.dashboards.values()) == (
        expected_widgets
    )


def test_provision_reports_classic_widget_conflict(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeLangfuse()
    monkeypatch.setattr("app.dashboards._get", fake.get)
    monkeypatch.setattr("app.dashboards._post", fake.post)

    def conflict(settings: Any, path: str, payload: dict[str, Any]) -> _FakeResponse:
        del settings, payload
        fake.calls.append(("PATCH", path))
        return _FakeResponse({"message": "upgraded widget"}, status_code=409)

    monkeypatch.setattr("app.dashboards._patch", conflict)
    settings = _langfuse_settings()
    provision_dashboards(settings)
    with pytest.raises(DashboardProvisionError, match="409"):
        provision_dashboards(settings)


def test_run_scores_attach_to_generation_and_prompt_tags() -> None:
    tracer = RecordingTracer()
    result = process_invoice(_invoice(), settings=_settings(), tracer=tracer)
    scores = tracer.score_map()
    assert scores["model_confidence"]["observation_id"] == "cost_code.suggest"
    assert scores["decision"]["trace_id"] == result.trace_id
    assert tracer.prompt_tags == prompt_trace_tags(
        document_type="invoice",
        environment="local",
        prompt_version=result.suggestion.prompt_version,
        prompt_label=result.suggestion.prompt_label,
    )


def test_schema_failure_scores_attach_to_root() -> None:
    tracer = RecordingTracer()
    process_invoice_payload({"invoice_id": "bad"}, settings=_settings(), tracer=tracer)
    scores = tracer.score_map()
    assert scores["approval_basis"]["observation_id"] == "invoice.process"
    assert scores["approval_basis"]["value"] == "blocked_schema"


def test_signoff_dashboard_has_accuracy_and_gate_scores() -> None:
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    widget_names = [w["name"] for w in signoff["widgets"]]
    assert "Sign-off cost code accuracy" in widget_names
    assert "Sign-off overall gate verdict" in widget_names
    blob = json.dumps(signoff)
    assert "cost_code_exact" in blob
    assert "cost_code_exact_ci" in blob
    assert "gate_overall" in blob
    assert "gate_cost-code-exact" in blob
    assert "gate_decision-hard" in blob


def test_signoff_dashboard_widgets_reference_docs() -> None:
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    for widget in signoff["widgets"]:
        description = widget.get("description", "")
        assert "docs/eval-stats.md" in description or "config/acceptance.yaml" in description


def test_signoff_dashboard_has_subset_and_comparison_widgets() -> None:
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    widget_names = [w["name"] for w in signoff["widgets"]]
    assert "Sign-off subset accuracy by tag" in widget_names
    assert "Sign-off comparison verdicts" in widget_names
    blob = json.dumps(signoff)
    assert "subset_edge_cost_code_exact" in blob
    assert "compare_cost_code_exact" in blob


def test_multidimension_widgets_use_pivot_table() -> None:
    """Widgets with multiple dimensions must use PIVOT_TABLE chart type.

    Langfuse 4.107 rejects non-PIVOT_TABLE widgets with multiple dimensions with
    HTTP 400 'Only pivot table widgets can have multiple dimensions'.
    """
    spec = load_definitions()
    for dashboard in spec["dashboards"]:
        for widget in dashboard["widgets"]:
            dimensions = widget.get("dimensions", [])
            chart_type = widget.get("chartType", "")
            if len(dimensions) > 1:
                assert chart_type == "PIVOT_TABLE", (
                    f"Widget {widget['name']!r} has {len(dimensions)} dimensions "
                    f"but uses {chart_type!r}. Use PIVOT_TABLE for multiple dimensions."
                )


def test_signoff_verdict_widgets_use_pivot_table() -> None:
    """The sign-off verdict widgets should use PIVOT_TABLE to show verdicts clearly."""
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    verdict_widgets = [
        w
        for w in signoff["widgets"]
        if "verdicts" in w["name"].lower() and "overall" not in w["name"].lower()
    ]
    assert len(verdict_widgets) == 2, "Expected 2 verdict widgets (gate + comparison)"
    for widget in verdict_widgets:
        assert widget["chartType"] == "PIVOT_TABLE", (
            f"Widget {widget['name']!r} should use PIVOT_TABLE to show verdict values"
        )
        dimensions = widget.get("dimensions", [])
        assert len(dimensions) == 2, (
            f"Widget {widget['name']!r} should have 2 dimensions (name and stringValue)"
        )


def test_signoff_dashboard_avoids_time_series_for_sparse_eval_metrics() -> None:
    """Sign-off widgets must not use LINE_TIME_SERIES for eval metrics.

    LINE_TIME_SERIES plots periods with no evaluation runs as 0, producing
    misleading spikes that look like accuracy dropping to zero. Use NUMBER,
    HORIZONTAL_BAR, or PIVOT_TABLE instead.
    """
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    for widget in signoff["widgets"]:
        chart_type = widget.get("chartType", "")
        assert chart_type != "LINE_TIME_SERIES", (
            f"Widget {widget['name']!r} uses LINE_TIME_SERIES which invents zeros "
            "for periods without data. Use NUMBER, HORIZONTAL_BAR, or PIVOT_TABLE."
        )


def test_signoff_dashboard_has_consolidated_ci_pivot_table() -> None:
    """Sign-off should have a single pivot table showing accuracy with Wilson CI lower bound."""
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    ci_widget = next(
        (w for w in signoff["widgets"] if "CI" in w["name"]),
        None,
    )
    assert ci_widget is not None, "Expected a widget with 'CI' in name"
    assert ci_widget["chartType"] == "PIVOT_TABLE", (
        "CI widget should be PIVOT_TABLE for clean display without zero spikes"
    )
    blob = json.dumps(ci_widget)
    for score in ("cost_code_exact", "cost_code_exact_ci", "decision_exact_ci"):
        assert score in blob, f"CI pivot table should include {score}"


def test_dashboard_widget_score_names_match_publish_contract() -> None:
    """Every dashboard widget must reference score/observation names the publish code emits.

    This contract test prevents dashboards from referencing scores that no longer exist
    after score reduction or rename. It checks that:
    1. Score-based widgets reference scores from the canonical list
    2. Observation-based widgets reference observations from the known list
    """
    spec = load_definitions()

    canonical_scores = {
        "review-decision",
        "rationale-quality",
        "retrieval_top_score",
        "retrieval_relevant",
        "policy_checks_passed",
        "model_confidence",
        "decision",
        "approval_basis",
        "human_decision_correct",
        "human_cost_code_correct",
        "human_review_note_quality",
        "cost_code_exact",
        "cost_code_exact_ci",
        "decision_exact",
        "decision_exact_ci",
        "retrieval_exact",
        "retrieval_exact_ci",
        "gate_overall",
        "gate_cost-code-exact",
        "gate_decision-exact",
        "gate_retrieval-exact",
        "gate_decision-hard",
    }

    def _subset_pattern(tag: str, metric: str) -> str:
        return f"subset_{tag}_{metric}"

    def _compare_pattern(metric: str) -> str:
        return f"compare_{metric}"

    for tag in ("edge", "adversarial"):
        for metric in ("cost_code_exact", "decision_exact", "retrieval_exact"):
            canonical_scores.add(_subset_pattern(tag, metric))

    for metric in ("cost_code_exact", "decision_exact", "retrieval_exact"):
        canonical_scores.add(_compare_pattern(metric))

    for metric in ("cost_code_exact", "decision_exact", "retrieval_exact"):
        canonical_scores.add(f"samples_needed_{metric}")

    canonical_observations = {
        "invoice.process",
        "policy.retrieve",
        "cost_code.suggest",
        "cost_code.suggest_repeat",
        "invoice.totals",
        "policy.checks",
    }

    for dashboard in spec["dashboards"]:
        for widget in dashboard["widgets"]:
            view = widget.get("view", "")
            filters = widget.get("filters", [])

            if view.startswith("scores-"):
                for f in filters:
                    if f.get("column") == "name":
                        if f.get("operator") == "=":
                            name = f.get("value", "")
                            assert name in canonical_scores, (
                                f"Widget {widget['name']!r} references unknown score {name!r}. "
                                f"Add it to canonical_scores or fix the dashboard."
                            )
                        elif f.get("operator") == "any of":
                            for name in f.get("value", []):
                                assert name in canonical_scores, (
                                    f"Widget {widget['name']!r} references unknown score {name!r}. "
                                    f"Add it to canonical_scores or fix the dashboard."
                                )

            elif view == "observations":
                for f in filters:
                    if f.get("column") == "name":
                        if f.get("operator") == "=":
                            name = f.get("value", "")
                            assert name in canonical_observations, (
                                f"Widget {widget['name']!r} references unknown "
                                f"observation {name!r}. Fix it."
                            )
                        elif f.get("operator") == "any of":
                            for name in f.get("value", []):
                                assert name in canonical_observations, (
                                    f"Widget {widget['name']!r} references unknown "
                                    f"observation {name!r}. Fix it."
                                )


def test_prune_dashboards_dry_run_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prune mode lists widgets to delete without actually deleting them."""
    from app.langfuse_project import poc_marker

    marker = poc_marker()
    fake = FakeLangfuse()
    fake.widgets["stale-widget"] = {
        "id": "widget-stale",
        "name": "stale-widget",
        "description": f"{marker} This widget is not in the spec",
    }
    fake.widgets["not-owned"] = {
        "id": "widget-not-owned",
        "name": "not-owned",
        "description": "No marker, should not be pruned",
    }

    monkeypatch.setattr("app.dashboards._get", fake.get)
    monkeypatch.setattr("app.dashboards._delete", fake.delete)

    settings = _langfuse_settings()
    report = prune_dashboards(settings, confirm=False)

    assert report["dry_run"] is True
    assert len(report["widgets"]) == 1
    assert report["widgets"][0]["name"] == "stale-widget"
    assert report["widgets"][0]["action"] == "would delete"
    assert "stale-widget" in fake.widgets


def test_prune_dashboards_confirm_deletes(monkeypatch: pytest.MonkeyPatch) -> None:
    """With confirm=True, prune actually deletes stale widgets."""
    from app.langfuse_project import poc_marker

    marker = poc_marker()
    fake = FakeLangfuse()
    fake.widgets["stale-widget"] = {
        "id": "widget-stale",
        "name": "stale-widget",
        "description": f"{marker} This widget is not in the spec",
    }

    monkeypatch.setattr("app.dashboards._get", fake.get)
    monkeypatch.setattr("app.dashboards._delete", fake.delete)

    settings = _langfuse_settings()
    report = prune_dashboards(settings, confirm=True)

    assert report["dry_run"] is False
    assert len(report["widgets"]) == 1
    assert report["widgets"][0]["name"] == "stale-widget"
    assert report["widgets"][0]["action"] == "deleted"
    assert "stale-widget" not in fake.widgets


def test_prune_does_not_delete_spec_widgets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Widgets in the current spec are not pruned even if owned."""
    from app.langfuse_project import poc_marker

    marker = poc_marker()
    spec = load_definitions()
    first_widget_name = spec["dashboards"][0]["widgets"][0]["name"]

    fake = FakeLangfuse()
    fake.widgets[first_widget_name] = {
        "id": "widget-in-spec",
        "name": first_widget_name,
        "description": f"{marker} This widget is in the spec",
    }

    monkeypatch.setattr("app.dashboards._get", fake.get)
    monkeypatch.setattr("app.dashboards._delete", fake.delete)

    settings = _langfuse_settings()
    report = prune_dashboards(settings, confirm=True)

    assert len(report["widgets"]) == 0
    assert first_widget_name in fake.widgets


def test_wilson_ci_table_hides_row_totals() -> None:
    """The Wilson CI table widget should hide the meaningless Total row."""
    spec = load_definitions()
    signoff = next(d for d in spec["dashboards"] if d["name"] == "POC - Sign-off")
    wilson_widget = next(
        w for w in signoff["widgets"] if w["name"] == "Accuracy with Wilson CI lower bound"
    )
    assert wilson_widget.get("hideRowTotals") is True

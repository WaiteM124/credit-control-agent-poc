"""Tests for langfuse_setup summary and exit code behaviour."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.langfuse_setup import (
    _approval_basis_categories,
    _decision_categories,
    _summarise_dashboard_report,
    try_dashboards,
)


def test_summarise_dashboard_report_counts_actions() -> None:
    report = {
        "dashboards": [
            {
                "action": "created",
                "widgets": [
                    {"action": "created"},
                    {"action": "created"},
                ],
            },
            {
                "action": "updated",
                "widgets": [
                    {"action": "updated"},
                    {"action": "skipped"},
                ],
            },
        ]
    }
    counts = _summarise_dashboard_report(report)
    assert counts["created"] == 3
    assert counts["updated"] == 2
    assert counts["skipped"] == 1


def test_summarise_dashboard_report_handles_empty() -> None:
    counts = _summarise_dashboard_report({})
    assert counts["created"] == 0
    assert counts["updated"] == 0
    assert counts["skipped"] == 0


def test_summarise_dashboard_report_handles_missing_widgets() -> None:
    report = {"dashboards": [{"action": "created"}]}
    counts = _summarise_dashboard_report(report)
    assert counts["created"] == 1
    assert counts["updated"] == 0
    assert counts["skipped"] == 0


class _MockSettings:
    """Minimal settings for try_dashboards tests."""

    langfuse_public_key = None
    langfuse_secret_key = None


def test_try_dashboards_returns_failed_on_error(monkeypatch: Any) -> None:
    """try_dashboards sets failed=True when provisioning raises."""
    from app.dashboards import DashboardProvisionError

    def fail(_settings: Any, *, definition: Any = None) -> None:
        del definition
        raise DashboardProvisionError("test error")

    monkeypatch.setattr("app.dashboards.provision_dashboards", fail)
    result = try_dashboards(_MockSettings())
    assert result["failed"] is True
    assert result["automated"] is False
    assert "test error" in result["detail"]


def test_try_dashboards_returns_success_with_report(monkeypatch: Any) -> None:
    """try_dashboards sets failed=False and includes report on success."""
    report = {"dashboards": [{"action": "created", "widgets": []}]}

    def succeed(_settings: Any, *, definition: Any = None) -> dict[str, Any]:
        del definition
        return report

    monkeypatch.setattr("app.dashboards.provision_dashboards", succeed)
    result = try_dashboards(_MockSettings())
    assert result["failed"] is False
    assert result["automated"] is True
    assert result["report"] == report


def test_try_dashboards_catches_generic_exception(monkeypatch: Any) -> None:
    """try_dashboards sets failed=True for non-DashboardProvisionError exceptions."""

    def fail(_settings: Any, *, definition: Any = None) -> None:
        del definition
        raise RuntimeError("unexpected failure")

    monkeypatch.setattr("app.dashboards.provision_dashboards", fail)
    result = try_dashboards(_MockSettings())
    assert result["failed"] is True
    assert result["automated"] is False
    assert "unexpected failure" in result["detail"]


def test_decision_categories_have_unique_labels_and_values() -> None:
    """Every category in the decision score config must have unique labels and values.

    Langfuse rejects POST /api/public/score-configs with duplicate category values.
    """
    categories = _decision_categories()
    labels = [c["label"] for c in categories]
    values = [c["value"] for c in categories]

    dup_labels = [label for label, count in Counter(labels).items() if count > 1]
    dup_values = [value for value, count in Counter(values).items() if count > 1]

    assert not dup_labels, f"Duplicate labels in decision categories: {dup_labels}"
    assert not dup_values, f"Duplicate values in decision categories: {dup_values}"


def test_approval_basis_categories_have_unique_labels_and_values() -> None:
    """Every category in the approval_basis score config must have unique labels and values.

    Langfuse rejects POST /api/public/score-configs with duplicate category values.
    """
    categories = _approval_basis_categories()
    labels = [c["label"] for c in categories]
    values = [c["value"] for c in categories]

    dup_labels = [label for label, count in Counter(labels).items() if count > 1]
    dup_values = [value for value, count in Counter(values).items() if count > 1]

    assert not dup_labels, f"Duplicate labels in approval_basis categories: {dup_labels}"
    assert not dup_values, f"Duplicate values in approval_basis categories: {dup_values}"

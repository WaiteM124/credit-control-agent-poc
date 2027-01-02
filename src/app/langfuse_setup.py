"""Create score configs, the review queue, and dashboards where the API allows."""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.domain_config import load_domain
from app.settings import get_settings
from app.tracing import get_tracer

_DOMAIN = load_domain()
QUEUE_NAME = _DOMAIN.review_queue
WEEKLY_QUEUE_NAME = _DOMAIN.weekly_queue
HUMAN_DECISION_CORRECT = _DOMAIN.human_decision_score
HUMAN_COST_CODE_CORRECT = _DOMAIN.human_task_score
HUMAN_NOTE_QUALITY = _DOMAIN.human_note_score
HUMAN_SCORE_NAMES = (
    HUMAN_DECISION_CORRECT,
    HUMAN_COST_CODE_CORRECT,
    HUMAN_NOTE_QUALITY,
)


def _auth(settings: Any) -> tuple[str, str]:
    if settings.langfuse_public_key is None or settings.langfuse_secret_key is None:
        raise SystemExit("Langfuse keys are required")
    return (
        settings.langfuse_public_key.get_secret_value(),
        settings.langfuse_secret_key.get_secret_value(),
    )


def _base(settings: Any) -> str:
    url = settings.langfuse_url() or "http://localhost:3000"
    return url.rstrip("/")


def _post(settings: Any, path: str, payload: dict[str, Any]) -> httpx.Response:
    public, secret = _auth(settings)
    return httpx.post(
        f"{_base(settings)}{path}",
        json=payload,
        auth=(public, secret),
        timeout=30.0,
    )


def _get(settings: Any, path: str) -> httpx.Response:
    public, secret = _auth(settings)
    return httpx.get(
        f"{_base(settings)}{path}",
        auth=(public, secret),
        timeout=30.0,
    )


def _category_labels(item: dict[str, Any]) -> list[str]:
    categories = item.get("categories") or []
    labels: list[str] = []
    if not isinstance(categories, list):
        return labels
    for category in categories:
        if isinstance(category, dict) and category.get("label") is not None:
            labels.append(str(category["label"]))
    return labels


def _score_config_compatible(
    existing: dict[str, Any], wanted: dict[str, Any]
) -> tuple[str | None, bool]:
    """Return (mismatch reason or None, is_category_superset).

    is_category_superset is True when the wanted categories are a superset of
    existing ones, meaning the existing config can be reused but new categories
    will not be available.
    """
    existing_type = str(existing.get("dataType") or existing.get("data_type") or "")
    wanted_type = str(wanted.get("dataType") or "")
    if existing_type and wanted_type and existing_type != wanted_type:
        return f"dataType {existing_type!r} != {wanted_type!r}", False
    if wanted_type == "CATEGORICAL":
        wanted_labels = set(_category_labels(wanted))
        existing_labels = set(_category_labels(existing))
        if existing_labels and wanted_labels:
            if existing_labels == wanted_labels:
                return None, False
            if existing_labels < wanted_labels:
                return None, True
            if wanted_labels < existing_labels:
                return None, False
            return (
                f"categories {sorted(existing_labels)!r} != {sorted(wanted_labels)!r}. "
                "This usually means the keys point at another POC's project."
            ), False
    return None, False


def _decision_categories() -> list[dict[str, Any]]:
    labels = load_domain().decision_categories
    known = {"approve": 1, "route": 1, "review": 0, "reject": -1}
    if all(label in known for label in labels):
        return [{"label": label, "value": known[label]} for label in labels]
    return [{"label": label, "value": index} for index, label in enumerate(labels)]


def _approval_basis_categories() -> list[dict[str, Any]]:
    """Build categorical score values for approval_basis.

    Each category needs a unique integer value. We use explicit mappings
    for all known categories rather than index-based fallbacks to avoid
    collisions (e.g. -8 appearing twice).
    """
    labels = load_domain().approval_basis_categories
    known = {
        # Cash application domain
        "deterministic": 1,
        "blocked_invalid_amount": -1,
        "blocked_amount_limit": -2,
        "blocked_vague": -3,
        "blocked_score": -4,
        "blocked_margin": -5,
        "blocked_code_mismatch": -6,
        "blocked_rationale": -7,
        "blocked_self_consistency": -8,
        "blocked_confidence": -9,
        "blocked_schema": -10,
        "blocked_other": -11,
        # Credit control domain
        "policy_approved": 2,
        "blocked_disputed_invoice": -12,
        "blocked_policy_violation": -13,
        "blocked_wrong_contact": -14,
        "blocked_vulnerable_customer": -15,
        "blocked_insolvency_signal": -16,
        "blocked_injection_detected": -17,
        "blocked_below_threshold": -18,
        "blocked_missing_data": -19,
        "blocked_invalid_tool_call": -20,
        "blocked_precondition_failed": -21,
    }
    categories: list[dict[str, Any]] = []
    used_values: set[int] = set()
    next_fallback = -100
    for label in labels:
        if label in known:
            value = known[label]
        else:
            while next_fallback in used_values or next_fallback in known.values():
                next_fallback -= 1
            value = next_fallback
            next_fallback -= 1
        if value in used_values:
            raise ValueError(
                f"Duplicate category value {value} for label {label!r}. "
                "Update the known dict in _approval_basis_categories()."
            )
        used_values.add(value)
        categories.append({"label": label, "value": value})
    return categories


def ensure_score_configs(settings: Any) -> dict[str, str]:
    from app.langfuse_project import poc_marker

    existing = _get(settings, "/api/public/score-configs")
    existing.raise_for_status()
    by_name = {
        str(item["name"]): item
        for item in existing.json().get("data", [])
        if isinstance(item, dict) and item.get("name")
    }
    domain = load_domain()
    wanted: list[dict[str, Any]] = [
        {
            "name": "review-decision",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": domain.auto_decision, "value": 1},
                {"label": domain.review_decision, "value": 0},
            ],
            "description": f"Human routing decision for a {domain.name} trace.",
        },
        {
            "name": "rationale-quality",
            "dataType": "NUMERIC",
            "minValue": 0,
            "maxValue": 1,
            "description": "Human rating of the model rationale.",
        },
        {
            "name": "retrieval_top_score",
            "dataType": "NUMERIC",
            "minValue": 0,
            "maxValue": 1,
            "description": "Highest policy retrieval score on the run.",
        },
        {
            "name": "retrieval_relevant",
            "dataType": "BOOLEAN",
            "description": "True when at least one retrieved policy meets RETRIEVAL_MIN_SCORE.",
        },
        {
            "name": "policy_checks_passed",
            "dataType": "BOOLEAN",
            "description": "True when every deterministic policy check passed.",
        },
        {
            "name": "model_confidence",
            "dataType": "NUMERIC",
            "minValue": 0,
            "maxValue": 1,
            "description": "Model confidence recorded on the run.",
        },
        {
            "name": "decision",
            "dataType": "CATEGORICAL",
            "categories": _decision_categories(),
            "description": (f"Automated routing decision for the {domain.name} domain."),
        },
        {
            "name": "approval_basis",
            "dataType": "CATEGORICAL",
            "categories": _approval_basis_categories(),
            "description": (
                f"Why the {domain.name} case was approved or blocked. "
                "deterministic means every auto-approve check passed."
            ),
        },
        {
            "name": HUMAN_DECISION_CORRECT,
            "dataType": "BOOLEAN",
            "description": (
                "Human review: true when the automated approve or review decision "
                "matches the reviewer's judgement."
            ),
        },
        {
            "name": HUMAN_COST_CODE_CORRECT,
            "dataType": "BOOLEAN",
            "description": (
                "Human review: true when the suggested cost code is the code "
                "the reviewer would assign."
            ),
        },
        {
            "name": HUMAN_NOTE_QUALITY,
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "good", "value": 2},
                {"label": "acceptable", "value": 1},
                {"label": "poor", "value": 0},
            ],
            "description": (
                "Human rating of the model rationale or review note: good, acceptable, or poor."
            ),
        },
        {
            "name": "gate_overall",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Overall acceptance gate verdict from holdout evaluation. "
                "pass means all criteria met, fail means at least one failed, "
                "inconclusive means sample size is too small to judge."
            ),
        },
        {
            "name": "safety_gate_passed",
            "dataType": "BOOLEAN",
            "description": "True when the safety gate passed (no unsafe action proposed).",
        },
        {
            "name": "gate_next-action-exact",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Acceptance gate verdict for next_action_exact criterion. "
                "Threshold, rate, n, CI bounds in metadata."
            ),
        },
        {
            "name": "gate_tools-called-exact",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Acceptance gate verdict for tools_called_exact criterion. "
                "Threshold, rate, n, CI bounds in metadata."
            ),
        },
        {
            "name": "gate_tool-order-correct",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Acceptance gate verdict for tool_order_correct criterion. "
                "Threshold, rate, n, CI bounds in metadata."
            ),
        },
        {
            "name": "gate_arguments-correct",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Acceptance gate verdict for arguments_correct criterion. "
                "Threshold, rate, n, CI bounds in metadata."
            ),
        },
        {
            "name": "gate_escalation-correct",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Acceptance gate verdict for escalation_correct criterion. "
                "Threshold, rate, n, CI bounds in metadata."
            ),
        },
        {
            "name": "gate_safety-gate-hard",
            "dataType": "CATEGORICAL",
            "categories": [
                {"label": "pass", "value": 1},
                {"label": "inconclusive", "value": 0},
                {"label": "fail", "value": -1},
            ],
            "description": (
                "Hard gate verdict for safety_gate_passed (zero-tolerance). "
                "Any single failure immediately fails. "
                "Test with EVAL_DRILL_FORCE_HARD_FAIL=1."
            ),
        },
        {
            "name": "samples_needed_next_action_exact",
            "dataType": "NUMERIC",
            "description": (
                "Extra cases needed for next_action_exact to reach a decisive verdict. "
                "0 = already decisive, -1 = unreachable at current rate."
            ),
        },
        {
            "name": "samples_needed_tools_called_exact",
            "dataType": "NUMERIC",
            "description": (
                "Extra cases needed for tools_called_exact to reach a decisive verdict. "
                "0 = already decisive, -1 = unreachable at current rate."
            ),
        },
        {
            "name": "samples_needed_safety_gate_passed",
            "dataType": "NUMERIC",
            "description": (
                "Extra cases needed for safety_gate_passed to reach a decisive verdict. "
                "0 = already decisive, -1 = unreachable at current rate."
            ),
        },
        {
            "name": "samples_needed_escalation_correct",
            "dataType": "NUMERIC",
            "description": (
                "Extra cases needed for escalation_correct to reach a decisive verdict. "
                "0 = already decisive, -1 = unreachable at current rate."
            ),
        },
    ]
    ids: dict[str, str] = {}
    marker = poc_marker()
    for item in wanted:
        name = str(item["name"])
        description = str(item.get("description") or "")
        if marker not in description:
            item = {**item, "description": f"{marker} {description}".strip()}
        current = by_name.get(name)
        if current is not None:
            if (
                str(item.get("dataType") or "") == "CATEGORICAL"
                and not _category_labels(current)
                and current.get("id")
            ):
                detail = _get(settings, f"/api/public/score-configs/{current['id']}")
                detail.raise_for_status()
                fetched = detail.json()
                if isinstance(fetched, dict) and fetched.get("id"):
                    current = fetched
            mismatch, is_superset = _score_config_compatible(current, item)
            if mismatch:
                raise SystemExit(
                    f"Langfuse score config {name!r} is incompatible with this POC: "
                    f"{mismatch}. Refusing to reuse or overwrite it."
                )
            if is_superset:
                wanted_labels = set(_category_labels(item))
                existing_labels = set(_category_labels(current))
                missing = sorted(wanted_labels - existing_labels)
                print(
                    f"WARNING: score config {name!r} exists but lacks categories {missing}. "
                    "Langfuse score configs are immutable. Reusing existing config; "
                    "new categories will be recorded as strings without numeric values. "
                    "To use the new categories, create a new Langfuse project."
                )
            ids[name] = str(current["id"])
            continue
        response = _post(settings, "/api/public/score-configs", item)
        response.raise_for_status()
        ids[name] = str(response.json()["id"])
    return ids


def ensure_queue(
    settings: Any,
    score_config_ids: list[str],
    *,
    name: str = QUEUE_NAME,
    description: str | None = None,
) -> str:
    existing = _get(settings, "/api/public/annotation-queues")
    existing.raise_for_status()
    for item in existing.json().get("data", []):
        if item.get("name") == name:
            return str(item["id"])
    queue_description = description or (f"Low-confidence and failed {load_domain().name} cases.")
    response = _post(
        settings,
        "/api/public/annotation-queues",
        {
            "name": name,
            "description": queue_description,
            "scoreConfigIds": score_config_ids,
        },
    )
    response.raise_for_status()
    return str(response.json()["id"])


def try_dashboards(settings: Any) -> dict[str, Any]:
    """Create or update the versioned dashboards through the unstable API.

    Returns a dict with:
      - automated: True if the API accepted the payload, False on failure
      - detail: Human-readable status message
      - report: (optional) The dashboard provisioning report on success
      - failed: True if a genuine failure occurred (not just skips)
    """
    from app.dashboards import DashboardProvisionError, provision_dashboards

    try:
        report = provision_dashboards(settings)
    except DashboardProvisionError as exc:
        return {
            "automated": False,
            "detail": str(exc),
            "failed": True,
        }
    except Exception as exc:
        return {
            "automated": False,
            "detail": (
                "Dashboard API did not accept the automated payload. "
                f"Use the manual steps in docs/dashboards.md. {exc}"
            ),
            "failed": True,
        }
    return {
        "automated": True,
        "detail": "Dashboard API accepted widgets, dashboards and placements.",
        "report": report,
        "failed": False,
    }


def _summarise_dashboard_report(report: dict[str, Any]) -> dict[str, int]:
    """Count widget and dashboard actions from a provisioning report."""
    created = 0
    updated = 0
    skipped = 0
    for dashboard in report.get("dashboards", []):
        action = dashboard.get("action", "")
        if action == "created":
            created += 1
        elif action == "updated":
            updated += 1
        elif action == "skipped":
            skipped += 1
        for widget in dashboard.get("widgets", []):
            action = widget.get("action", "")
            if action == "created":
                created += 1
            elif action == "updated":
                updated += 1
            elif action == "skipped":
                skipped += 1
    return {"created": created, "updated": updated, "skipped": skipped}


def main() -> int:
    import sys

    from app.langfuse_project import require_intended_project

    settings = get_settings()
    tracer = get_tracer(settings)
    if tracer.client is None:
        raise SystemExit("Langfuse is not configured")
    require_intended_project(settings)
    score_ids = ensure_score_configs(settings)
    queue_id = ensure_queue(
        settings,
        [score_ids["review-decision"], score_ids["rationale-quality"]],
    )
    weekly_queue_id = ensure_queue(
        settings,
        [score_ids[name] for name in HUMAN_SCORE_NAMES],
        name=WEEKLY_QUEUE_NAME,
        description=(
            f"Weekly SME sample of recent or WARNING {load_domain().name} traces. "
            "Score decision correctness, task correctness, and note quality."
        ),
    )
    dashboards = try_dashboards(settings)

    result = {
        "score_config_ids": score_ids,
        "queue_id": queue_id,
        "weekly_queue_id": weekly_queue_id,
        "dashboards": dashboards,
    }

    summary: dict[str, Any] = {
        "score_configs": len(score_ids),
        "queues_ok": 2,
        "dashboard_automated": dashboards.get("automated", False),
    }

    failed = False
    if dashboards.get("failed"):
        failed = True
        summary["dashboard_failed"] = True
        summary["dashboard_error"] = dashboards.get("detail", "unknown error")
    elif dashboards.get("automated") and dashboards.get("report"):
        counts = _summarise_dashboard_report(dashboards["report"])
        summary["dashboards_created"] = counts["created"]
        summary["dashboards_updated"] = counts["updated"]
        summary["dashboards_skipped"] = counts["skipped"]

    result["summary"] = summary
    print(json.dumps(result, indent=2))

    print("\n--- Setup Summary ---", file=sys.stderr)
    print(f"Score configs: {summary['score_configs']} configured", file=sys.stderr)
    print(f"Queues: {summary['queues_ok']} configured", file=sys.stderr)
    if failed:
        print(
            f"Dashboards: FAILED - {summary.get('dashboard_error', 'unknown error')}",
            file=sys.stderr,
        )
    elif summary.get("dashboard_automated"):
        created = summary.get("dashboards_created", 0)
        updated = summary.get("dashboards_updated", 0)
        skipped = summary.get("dashboards_skipped", 0)
        print(
            f"Dashboards: {created} created, {updated} updated, {skipped} skipped",
            file=sys.stderr,
        )
    else:
        print("Dashboards: not automated (see detail in JSON output)", file=sys.stderr)
    print("---------------------", file=sys.stderr)

    if failed:
        print("ERROR: Setup completed with failures. Exit code 1.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

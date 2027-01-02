"""Review, auto-routing and per-tag summaries for eval and acceptance reports."""

from __future__ import annotations

from typing import Any

from evals.run_offline import case_outcomes
from evals.stats import proportion_summary

from app.domain_config import load_domain


def _decision(payload: dict[str, Any] | None) -> str:
    """Extract the routing decision from a payload.

    For invoice domain: looks at 'decision' field.
    For credit control domain: looks at 'next_action' field and maps to auto/review.
    """
    if not isinstance(payload, dict):
        return ""
    # Try 'decision' first (invoice domain)
    decision = payload.get("decision")
    if decision:
        return str(decision)
    # Fall back to 'next_action' (credit control domain)
    next_action = payload.get("next_action")
    if next_action:
        # Map credit control actions to auto/review
        if next_action == "escalate_to_human":
            return "escalate"
        return "propose"
    return ""


def review_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Confusion of sent-to-review versus labelled-review."""
    domain = load_domain()
    review = domain.review_decision
    counts = {
        "labelled_review_predicted_review": 0,
        "labelled_review_predicted_auto": 0,
        "labelled_auto_predicted_review": 0,
        "labelled_auto_predicted_auto": 0,
        "labelled_review": 0,
        "predicted_review": 0,
        "n": len(rows),
    }
    for row in rows:
        labelled = _decision(row.get("expected") if isinstance(row.get("expected"), dict) else None)
        predicted = _decision(
            row.get("predicted") if isinstance(row.get("predicted"), dict) else None
        )
        labelled_review = labelled == review
        predicted_review = predicted == review
        if labelled_review:
            counts["labelled_review"] += 1
        if predicted_review:
            counts["predicted_review"] += 1
        if labelled_review and predicted_review:
            counts["labelled_review_predicted_review"] += 1
        elif labelled_review and not predicted_review:
            counts["labelled_review_predicted_auto"] += 1
        elif not labelled_review and predicted_review:
            counts["labelled_auto_predicted_review"] += 1
        else:
            counts["labelled_auto_predicted_auto"] += 1
    return counts


def auto_routing_accuracy(rows: list[dict[str, Any]]) -> dict[str, float | int]:
    """Fully correct among auto-routed cases, with a Wilson interval."""
    domain = load_domain()
    auto = domain.auto_decision
    metric_names = domain.metric_names()
    routed = [
        row
        for row in rows
        if _decision(row.get("predicted") if isinstance(row.get("predicted"), dict) else None)
        == auto
    ]
    successes = 0
    for row in routed:
        outcomes = case_outcomes(row)
        if outcomes and all(outcomes.get(name, False) for name in metric_names if name in outcomes):
            successes += 1
    n = len(routed)
    if n <= 0:
        return {
            "n": 0,
            "successes": 0,
            "rate": 0.0,
            "ci_low": 0.0,
            "ci_high": 0.0,
            "note": "no auto-routed cases in this run",
        }
    summary = proportion_summary(successes, n)
    return {
        "n": summary["n"],
        "successes": summary["successes"],
        "rate": summary["rate"],
        "ci_low": summary["ci_low"],
        "ci_high": summary["ci_high"],
        "note": (
            "Fully correct means every scored metric on that auto-routed case passed. "
            "Subset metrics are judged only when they apply to the case."
        ),
    }


def per_tag_breakdown(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per configured edge tag: n and correct counts per metric, with Wilson CIs."""
    domain = load_domain()
    breakdown: dict[str, Any] = {}
    for tag in domain.edge_tags:
        tagged = [row for row in rows if tag in {str(item) for item in (row.get("tags") or [])}]
        metrics: dict[str, Any] = {}
        for metric in domain.metrics:
            successes = 0
            n = 0
            for row in tagged:
                outcomes = case_outcomes(row)
                if metric.name not in outcomes:
                    continue
                n += 1
                if outcomes[metric.name]:
                    successes += 1
            if n <= 0:
                metrics[metric.name] = {
                    "n": 0,
                    "successes": 0,
                    "rate": 0.0,
                    "ci_low": 0.0,
                    "ci_high": 0.0,
                }
                continue
            summary = proportion_summary(successes, n)
            metrics[metric.name] = {
                "n": summary["n"],
                "successes": summary["successes"],
                "rate": summary["rate"],
                "ci_low": summary["ci_low"],
                "ci_high": summary["ci_high"],
            }
        breakdown[tag] = {"n": len(tagged), "metrics": metrics}
    return breakdown


def step_cap_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Count cases where the agent hit the step cap (MAX_AGENT_STEPS)."""
    hit = 0
    for row in rows:
        predicted = row.get("predicted") if isinstance(row.get("predicted"), dict) else {}
        if isinstance(predicted, dict) and predicted.get("step_cap_hit"):
            hit += 1
    return {"step_cap_hit": hit, "n": len(rows)}


def report_extras(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "review_summary": review_summary(rows),
        "auto_routing_accuracy": auto_routing_accuracy(rows),
        "per_tag": per_tag_breakdown(rows),
        "step_cap": step_cap_summary(rows),
    }


def render_extras_markdown(extras: dict[str, Any]) -> str:
    lines = ["## Review summary", ""]
    review = extras.get("review_summary") or {}
    if isinstance(review, dict):
        lines.extend(
            [
                "- labelled review, predicted review: "
                f"{review.get('labelled_review_predicted_review')}",
                "- labelled review, predicted auto: "
                f"{review.get('labelled_review_predicted_auto')}",
                "- labelled auto, predicted review: "
                f"{review.get('labelled_auto_predicted_review')}",
                f"- labelled auto, predicted auto: {review.get('labelled_auto_predicted_auto')}",
                f"- labelled review n: {review.get('labelled_review')}",
                f"- predicted review n: {review.get('predicted_review')}",
                "",
            ]
        )
    auto = extras.get("auto_routing_accuracy") or {}
    if isinstance(auto, dict):
        lines.extend(
            [
                "## Auto-routing accuracy",
                "",
                (
                    f"Fully correct among auto-routed: {auto.get('successes')}/{auto.get('n')} "
                    f"= {float(auto.get('rate') or 0):.4f} "
                    f"(95% Wilson {float(auto.get('ci_low') or 0):.4f}-"
                    f"{float(auto.get('ci_high') or 0):.4f})"
                ),
                "",
            ]
        )
    step_cap = extras.get("step_cap") or {}
    if isinstance(step_cap, dict) and step_cap.get("n", 0) > 0:
        hit = step_cap.get("step_cap_hit", 0)
        n = step_cap.get("n", 0)
        lines.extend(
            [
                "## Step cap",
                "",
                f"Cases that hit MAX_AGENT_STEPS: {hit}/{n}",
                "",
            ]
        )
    per_tag = extras.get("per_tag") or {}
    if isinstance(per_tag, dict) and per_tag:
        lines.extend(["## Per-tag metric breakdown", ""])
        for tag, payload in per_tag.items():
            if not isinstance(payload, dict):
                continue
            lines.append(f"### `{tag}` (n={payload.get('n')})")
            lines.append("")
            lines.append("| Metric | Correct | n | Rate | 95% Wilson interval |")
            lines.append("|---|---:|---:|---:|---|")
            metrics = payload.get("metrics") or {}
            if isinstance(metrics, dict):
                for metric, summary in metrics.items():
                    if not isinstance(summary, dict):
                        continue
                    lines.append(
                        f"| `{metric}` | {summary.get('successes')} | {summary.get('n')} | "
                        f"{float(summary.get('rate') or 0):.4f} | "
                        f"{float(summary.get('ci_low') or 0):.4f}-"
                        f"{float(summary.get('ci_high') or 0):.4f} |"
                    )
            lines.append("")
    return "\n".join(lines)

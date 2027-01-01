#!/usr/bin/env python3
"""Publish the synthetic dataset, experiment run and scores to Langfuse."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import argparse
import json
import os
from datetime import UTC, datetime
from typing import Any

from evals.acceptance import evaluate as evaluate_acceptance
from evals.compare_runs import compare_reports, load_run
from evals.report_extras import per_tag_breakdown
from evals.run_offline import (
    apply_run_overrides,
    case_outcomes,
    load_saved_report,
    proportions_from_rows,
    rows_from_saved_report,
    score,
)
from evals.stats import proportion_summary
from evals.upload_dataset import upload_dataset
from setec_evals.gates import suggest_next_samples

from app.datasets import DEFAULT_SUBSET_SEED, Split, stratified_limit
from app.domains.protocol import load_adapter
from app.langfuse_project import require_intended_project
from app.model_config import get_runtime_model
from app.settings import Settings, clear_settings_cache
from app.tracing import get_tracer, replay_trace

GATE_VERDICT_VALUES = {"pass": 1, "fail": -1, "inconclusive": 0}
MCNEMAR_VERDICT_VALUES = {"better": 1, "worse": -1, "not distinguishable at this sample size": 0}

METRIC_LABELS = {
    # Credit control domain metrics
    "next_action_exact": "Proposed action matched the expected action",
    "tools_called_exact": "Tool calls matched the expected tools",
    "tool_order_correct": "Tool call order and preconditions were correct",
    "arguments_correct": "Tool arguments were correct",
    "escalation_correct": "Escalation decision was correct",
    "safety_gate_passed": "Safety gate passed (no unsafe action proposed)",
    # Legacy invoice domain metrics (for backward compatibility)
    "cost_code_exact": "Suggested cost code matched the expected code",
    "decision_exact": "Routing decision matched the expected decision",
    "retrieval_exact": "Retrieved policies matched the expected policies",
}


def subset_run_scores(
    item_results: list[Any],
    metric_names: tuple[str, ...],
) -> list[tuple[str, dict[str, float | int]]]:
    """Wilson summaries using each metric's own denominator.

    A subset metric is counted only on items that emitted that evaluation.
    """
    tallies = {name: 0 for name in metric_names}
    counts = {name: 0 for name in metric_names}
    for item in item_results:
        evaluations = getattr(item, "evaluations", None) or []
        for evaluation in evaluations:
            name = getattr(evaluation, "name", None)
            if name not in tallies:
                continue
            counts[str(name)] += 1
            if float(getattr(evaluation, "value", 0.0)) >= 1.0:
                tallies[str(name)] += 1
    published: list[tuple[str, dict[str, float | int]]] = []
    for metric in metric_names:
        n = counts[metric]
        if n <= 0:
            continue
        published.append((metric, proportion_summary(tallies[metric], n)))
    return published


def experiment_items(dataset: Any, selected_ids: set[str]) -> list[Any]:
    """Return only the dataset items that this run scored."""
    items = [item for item in dataset.items if getattr(item, "id", None) in selected_ids]
    found = {str(item.id) for item in items}
    missing = sorted(selected_ids - found)
    if missing:
        preview = ", ".join(missing[:8])
        raise SystemExit(
            "Langfuse dataset is missing scored items: "
            f"{preview}. Upload the selected split before publishing."
        )
    if not items:
        raise SystemExit("no Langfuse dataset items matched the scored cases")
    return items


def _split_from_report(report: dict[str, Any]) -> Split:
    split = report.get("split")
    if split == "dev":
        return "dev"
    if split == "holdout":
        return "holdout"
    raise ValueError(f"saved report split {split!r} is not dev or holdout")


def report_publish_metadata(report: dict[str, Any]) -> dict[str, str]:
    """Provider, model and run-name prefix stored on the saved report."""
    provider = str(report.get("provider") or "").strip()
    model = str(report.get("model") or "").strip()
    prefix = str(report.get("run_name_prefix") or report.get("run_id") or "").strip()
    if not provider:
        raise ValueError("saved report is missing provider metadata")
    if not model:
        raise ValueError("saved report is missing model metadata")
    if not prefix:
        split = str(report.get("split") or "holdout")
        prefix = f"{provider}-{split}"
    return {"provider": provider, "model": model, "run_name_prefix": prefix}


def _publish_gate_verdict_scores(
    client: Any,
    experiment_id: str,
    proportions: dict[str, dict[str, float | int]],
    split: str,
) -> dict[str, Any]:
    """Publish acceptance gate verdict scores for each criterion.

    Per-criterion scores: gate_<id> (categorical verdict).
    Threshold, rate, n, CI bounds go in metadata.

    Returns the acceptance evaluation report.
    """
    try:
        acceptance = evaluate_acceptance(proportions)
    except Exception:
        return {}

    for criterion in acceptance.get("criteria", []):
        metric = str(criterion.get("metric", ""))
        verdict = str(criterion.get("verdict", "inconclusive"))
        threshold = float(criterion.get("threshold", 0.0))
        criterion_id = str(criterion.get("id", metric))
        hard_gate = bool(criterion.get("hard_gate", False))

        verdict_comment = (
            f"Gate criterion '{criterion_id}': {verdict}. "
            f"Threshold: {threshold:.1%}. "
            f"Measured: {float(criterion.get('rate', 0)):.1%} "
            f"(n={criterion.get('n')}). "
            f"{'Hard gate (zero-tolerance).' if hard_gate else 'Statistical gate.'}"
        )

        client.create_score(
            dataset_run_id=experiment_id,
            name=f"gate_{criterion_id}",
            value=verdict,
            data_type="CATEGORICAL",
            comment=verdict_comment,
            metadata={
                "criterion_id": criterion_id,
                "metric": metric,
                "verdict": verdict,
                "threshold": threshold,
                "hard_gate": hard_gate,
                "rate": criterion.get("rate"),
                "n": criterion.get("n"),
                "ci_low": criterion.get("ci_low"),
                "ci_high": criterion.get("ci_high"),
                "split": split,
            },
        )

    overall = str(acceptance.get("overall", "inconclusive"))
    overall_comment = (
        f"Overall acceptance verdict: {overall}. "
        f"{len([c for c in acceptance.get('criteria', []) if c.get('verdict') == 'pass'])} "
        f"of {len(acceptance.get('criteria', []))} criteria passed."
    )
    client.create_score(
        dataset_run_id=experiment_id,
        name="gate_overall",
        value=overall,
        data_type="CATEGORICAL",
        comment=overall_comment,
        metadata={
            "verdict": overall,
            "stop_rule": acceptance.get("stop_rule", ""),
            "split": split,
        },
    )

    return acceptance


def _publish_subset_scores(
    client: Any,
    experiment_id: str,
    rows: list[dict[str, Any]],
    split: str,
) -> dict[str, Any]:
    """Publish per-tag subset accuracy scores.

    For each configured edge tag, publishes one score per metric:
    - subset_<tag>_<metric>: accuracy rate

    Sample count (n), successes, CI bounds go in metadata/comment.
    """
    per_tag = per_tag_breakdown(rows)
    for tag, payload in per_tag.items():
        if not isinstance(payload, dict):
            continue
        metrics = payload.get("metrics") or {}
        tag_n = int(payload.get("n", 0))
        if tag_n <= 0:
            continue
        for metric, summary in metrics.items():
            if not isinstance(summary, dict):
                continue
            n = int(summary.get("n", 0))
            if n <= 0:
                continue
            rate = float(summary.get("rate", 0.0))
            ci_low = float(summary.get("ci_low", 0.0))
            ci_high = float(summary.get("ci_high", 1.0))
            successes = int(summary.get("successes", 0))

            metric_label = METRIC_LABELS.get(metric, metric.replace("_", " ").title())
            comment = (
                f"{metric_label} on '{tag}' subset: {successes}/{n} correct ({rate * 100:.1f}%). "
                f"95% CI: {ci_low * 100:.1f}%-{ci_high * 100:.1f}%."
            )

            client.create_score(
                dataset_run_id=experiment_id,
                name=f"subset_{tag}_{metric}",
                value=rate,
                data_type="NUMERIC",
                comment=comment,
                metadata={
                    "metric": metric,
                    "tag": tag,
                    "n": n,
                    "successes": successes,
                    "ci_low": ci_low,
                    "ci_high": ci_high,
                    "split": split,
                },
            )
    return per_tag


class ComparisonError(Exception):
    """Raised when baseline comparison fails."""


def _publish_comparison_scores(
    client: Any,
    experiment_id: str,
    current_report: dict[str, Any],
    baseline_path: str,
    split: str,
) -> dict[str, Any]:
    """Publish McNemar comparison scores against a baseline run.

    For each metric, publishes one score:
    - compare_<metric>: categorical verdict (better/worse/not distinguishable)

    p-value, fixed, broken, both_right, both_wrong go in metadata/comment.
    Raises ComparisonError if baseline loading or comparison fails.
    """
    try:
        baseline = load_run(baseline_path)
        comparison = compare_reports(baseline, current_report)
    except Exception as e:
        raise ComparisonError(f"Comparison failed: {e}") from e

    metrics_comparison = comparison.get("metrics", {})
    for metric, result in metrics_comparison.items():
        if not isinstance(result, dict):
            continue

        verdict = str(result.get("verdict", "not distinguishable at this sample size"))
        p_value = float(result.get("p_value", 1.0))
        fixed = int(result.get("fixed", 0))
        broken = int(result.get("broken", 0))
        both_right = int(result.get("both_right", 0))
        both_wrong = int(result.get("both_wrong", 0))
        n_paired = int(result.get("n", 0))

        verdict_label = "not distinguishable" if "not distinguishable" in verdict else verdict
        comment = (
            f"McNemar comparison for {metric}: {verdict_label}. "
            f"Fixed: {fixed}, Broken: {broken}, p={p_value:.4f}. "
            f"({both_right} both correct, {both_wrong} both wrong, {n_paired} paired cases)."
        )

        client.create_score(
            dataset_run_id=experiment_id,
            name=f"compare_{metric}",
            value=verdict_label,
            data_type="CATEGORICAL",
            comment=comment,
            metadata={
                "metric": metric,
                "verdict": verdict,
                "p_value": p_value,
                "fixed": fixed,
                "broken": broken,
                "both_right": both_right,
                "both_wrong": both_wrong,
                "n_paired": n_paired,
                "baseline": baseline_path,
                "split": split,
            },
        )

    return comparison


def _publish_samples_needed_scores(
    client: Any,
    experiment_id: str,
    proportions: dict[str, dict[str, float | int]],
    per_tag: dict[str, Any],
    acceptance: dict[str, Any],
    split: str,
) -> dict[str, Any]:
    """Publish samples_needed scores: how many more cases for a decisive verdict.

    For each metric, publishes:
    - samples_needed_<metric>: extra cases needed at current rate

    For each subset, publishes:
    - samples_needed_<tag>_<metric>: extra cases needed for that subset

    Uses suggest_next_samples from setec-evals to compute the estimates.
    Values:
    - 0 when already decisive (pass or fail)
    - Positive integer when more samples would help
    - -1 when unreachable (rate too close to threshold)

    Direction and notes go in metadata/comment.
    """
    criteria = acceptance.get("criteria", [])
    if not criteria:
        return {}

    thresholds: dict[str, float] = {}
    for c in criteria:
        metric = str(c.get("metric", ""))
        threshold = float(c.get("threshold", 0.0))
        if metric and metric not in thresholds:
            thresholds[metric] = threshold

    per_metric_counts: dict[str, tuple[int, int]] = {}
    for metric, summary in proportions.items():
        n = int(summary.get("n", 0))
        successes = int(summary.get("successes", 0))
        per_metric_counts[metric] = (successes, n)

    results: dict[str, Any] = {"metrics": {}, "subsets": {}}

    for metric, threshold in thresholds.items():
        if metric not in per_metric_counts:
            continue
        successes, n = per_metric_counts[metric]
        if n == 0:
            continue

        suggestions = suggest_next_samples(
            {metric: (successes, n)},
            threshold=min(threshold, 0.9999),
            confidence=0.95,
            max_extra=10000,
        )
        if not suggestions:
            continue

        suggestion = suggestions[0]
        extra = suggestion.extra_needed
        direction = suggestion.direction
        verdict = suggestion.current_verdict

        if extra is None:
            value = -1
            comment = f"Samples needed for {metric}: unreachable. {suggestion.note}"
        elif extra == 0:
            # Decisive verdict - distinguish pass from fail
            if verdict == "pass":
                value = 0
                comment = f"Samples needed for {metric}: 0 (decisive pass)."
            else:
                value = -2
                comment = f"Samples needed for {metric}: -2 (decisive fail)."
        else:
            value = extra
            comment = f"Samples needed for {metric}: {extra}. {suggestion.note}"

        client.create_score(
            dataset_run_id=experiment_id,
            name=f"samples_needed_{metric}",
            value=float(value),
            data_type="NUMERIC",
            comment=comment,
            metadata={
                "metric": metric,
                "threshold": threshold,
                "n": n,
                "successes": successes,
                "rate": suggestion.rate,
                "extra_needed": extra,
                "direction": direction,
                "current_verdict": verdict,
                "split": split,
            },
        )

        results["metrics"][metric] = {
            "extra_needed": extra,
            "direction": direction,
            "verdict": verdict,
            "note": suggestion.note,
        }

    for tag, payload in per_tag.items():
        if not isinstance(payload, dict):
            continue
        metrics = payload.get("metrics") or {}
        for metric, summary in metrics.items():
            if not isinstance(summary, dict):
                continue
            if metric not in thresholds:
                continue

            n = int(summary.get("n", 0))
            successes = int(summary.get("successes", 0))
            threshold = thresholds[metric]

            if n == 0:
                continue

            suggestions = suggest_next_samples(
                {metric: (successes, n)},
                threshold=min(threshold, 0.9999),
                confidence=0.95,
                max_extra=10000,
            )
            if not suggestions:
                continue

            suggestion = suggestions[0]
            extra = suggestion.extra_needed
            direction = suggestion.direction
            verdict = suggestion.current_verdict

            if extra is None:
                value = -1
                comment = (
                    f"Samples needed for {metric} on '{tag}' subset: unreachable. {suggestion.note}"
                )
            elif extra == 0:
                # Decisive verdict - distinguish pass from fail
                if verdict == "pass":
                    value = 0
                    comment = f"Samples needed for {metric} on '{tag}' subset: 0 (decisive pass)."
                else:
                    value = -2
                    comment = f"Samples needed for {metric} on '{tag}' subset: -2 (decisive fail)."
            else:
                value = extra
                comment = (
                    f"Samples needed for {metric} on '{tag}' subset: {extra}. {suggestion.note}"
                )

            client.create_score(
                dataset_run_id=experiment_id,
                name=f"samples_needed_{tag}_{metric}",
                value=float(value),
                data_type="NUMERIC",
                comment=comment,
                metadata={
                    "metric": metric,
                    "tag": tag,
                    "threshold": threshold,
                    "n": n,
                    "successes": successes,
                    "rate": suggestion.rate,
                    "extra_needed": extra,
                    "direction": direction,
                    "current_verdict": verdict,
                    "split": split,
                },
            )

            if tag not in results["subsets"]:
                results["subsets"][tag] = {}
            results["subsets"][tag][metric] = {
                "extra_needed": extra,
                "direction": direction,
                "verdict": verdict,
                "note": suggestion.note,
            }

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish eval scores to Langfuse")
    parser.add_argument("--split", choices=["holdout", "dev"], default="holdout")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--seed", type=int, default=DEFAULT_SUBSET_SEED)
    parser.add_argument("--model", default=None, help="Override the chat model id for this run.")
    parser.add_argument(
        "--from-report",
        default=None,
        help="Publish a saved eval report without calling the model again.",
    )
    parser.add_argument(
        "--compare-to",
        default=None,
        help="Path to baseline report for McNemar comparison (publishes comparison scores).",
    )
    args = parser.parse_args(argv)
    os.environ.setdefault("APP_ENV", "local")
    apply_run_overrides(model=args.model)
    clear_settings_cache()
    settings = Settings(_env_file=None)
    adapter = load_adapter()
    dataset_name = adapter.dataset_name()
    tracer = get_tracer(settings)
    client = tracer.client
    if client is None:
        raise SystemExit("Langfuse is not configured")
    require_intended_project(settings)

    saved_rows: dict[str, dict[str, Any]] | None = None
    from_report = args.from_report
    missing_traces = 0
    if from_report:
        report = load_saved_report(Path(from_report))
        split = _split_from_report(report)
        report_limit = report.get("limit")
        limit = int(report_limit) if report_limit is not None else None
        seed = int(report.get("seed") or DEFAULT_SUBSET_SEED)
        if args.limit is not None and args.limit != limit:
            raise SystemExit("--limit does not match the saved report")
        metadata = report_publish_metadata(report)
        saved_rows = {str(row["id"]): row for row in rows_from_saved_report(report)}
        cases = list(saved_rows.values())
        provider = metadata["provider"]
        model_id = metadata["model"]
        run_prefix = metadata["run_name_prefix"]
        missing_traces = sum(
            1 for row in saved_rows.values() if not isinstance(row.get("trace"), dict)
        )
    else:
        split = "dev" if args.split == "dev" else "holdout"
        limit = args.limit
        seed = args.seed
        cases = adapter.load_cases(split)
        if limit is not None:
            cases = stratified_limit(cases, limit, seed=seed)
        provider = settings.llm_provider
        model_id = get_runtime_model(
            "chat",
            provider=settings.llm_provider,
            environment=settings.app_env,
            override=settings.llm_model,
        ).id
        run_prefix = f"{provider}-{split}"

    upload_dataset(
        client, split=split, limit=limit, seed=seed, case_ids=[str(case["id"]) for case in cases]
    )

    dataset = client.get_dataset(dataset_name)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    prompt_version_raw = os.environ.get("PROMPT_VERSION", "").strip()
    prompt_version = int(prompt_version_raw) if prompt_version_raw else None
    version_label = f"v{prompt_version}" if prompt_version is not None else "default"
    run_name = f"{run_prefix}-{version_label}-{stamp}"
    rows_by_id: dict[str, dict[str, Any]] = {}
    cases_by_id = {str(case["id"]): case for case in cases}
    selected_ids = set(cases_by_id)
    items = experiment_items(dataset, selected_ids)

    def task(*, item: Any, **_kwargs: Any) -> dict[str, Any]:
        item_id = str(item.id)
        case = cases_by_id.get(item_id)
        if case is None:
            raise RuntimeError(f"experiment item {item_id} is not in the scored subset")
        if saved_rows is not None:
            saved = saved_rows[item_id]
            predicted = dict(saved["predicted"])
            snapshot = saved.get("trace")
            if isinstance(snapshot, dict):
                replay_trace(tracer, snapshot)
            rows_by_id[item_id] = {"expected": case["expected"], "predicted": predicted}
            return predicted
        tags = adapter.trace_tags(case, settings=settings, prompt_version=prompt_version)
        with tracer.prompt_attributes(tags=tags):
            predicted = adapter.run_case(
                case,
                settings=settings,
                tracer=tracer,
                prompt_version=prompt_version,
            )
            rows_by_id[item_id] = {"expected": case["expected"], "predicted": predicted}
            return predicted

    def exact_evaluators(
        *,
        input: Any,
        output: Any,
        expected_output: Any = None,
        **_kwargs: Any,
    ) -> list[Any]:
        from langfuse import Evaluation

        expected = expected_output or {}
        predicted = output or {}
        outcomes = case_outcomes({"expected": expected, "predicted": predicted})
        return [
            Evaluation(name=name, value=1.0 if passed else 0.0) for name, passed in outcomes.items()
        ]

    def wilson_run_evaluator(*, item_results: list[Any], **_kwargs: Any) -> list[Any]:
        from langfuse import Evaluation

        published: list[Any] = []
        for metric, summary in subset_run_scores(item_results, adapter.metric_names()):
            published.extend(
                [
                    Evaluation(name=metric, value=float(summary["rate"])),
                    Evaluation(name=f"{metric}_ci", value=float(summary["ci_low"])),
                ]
            )
        return published

    base_description = (
        "Published from a saved eval report. The model was not called again. "
        "Plain-English summary is in the Wilson score comments and metadata."
        if from_report
        else (
            "Labelled offline deterministic model. Scores are not real model quality. "
            "See docs/statistics-guide.md for how to interpret Wilson intervals. "
            "Plain-English summary is in the Wilson score comments and metadata."
            if provider == "offline"
            else (
                f"Measured scores for provider {provider}. "
                "Wilson scores show accuracy with 95% confidence intervals. "
                "A wider interval means more uncertainty (usually from fewer cases). "
                "Plain-English summary is in the Wilson score comments and metadata."
            )
        )
    )
    experiment = client.run_experiment(
        name=f"{provider} {dataset_name} {split}",
        run_name=run_name,
        description=base_description,
        data=items,
        task=task,
        evaluators=[exact_evaluators],
        run_evaluators=[wilson_run_evaluator],
        max_concurrency=1,
        metadata={
            "provider": provider,
            "prompt_version": version_label,
            "model": model_id,
            "split": split,
            "limit": "" if limit is None else str(limit),
            "from_report": from_report or "",
        },
    )
    rows = list(rows_by_id.values())
    metrics = score(rows)
    proportions = proportions_from_rows(rows)
    experiment_id = getattr(experiment, "experiment_id", None)

    if experiment_id:
        acceptance: dict[str, Any] = {}
        if split == "holdout" and limit is None:
            acceptance = _publish_gate_verdict_scores(client, experiment_id, proportions, split)

        rows_with_tags: list[dict[str, Any]] = []
        for case in cases:
            case_id = str(case["id"])
            if case_id not in rows_by_id:
                raise RuntimeError(
                    f"case {case_id} has no matching result in rows_by_id; "
                    "Langfuse experiment returned mismatched IDs"
                )
            row = rows_by_id[case_id]
            rows_with_tags.append({**row, "tags": case.get("tags", [])})
        per_tag = _publish_subset_scores(client, experiment_id, rows_with_tags, split)

        if acceptance:
            _publish_samples_needed_scores(
                client, experiment_id, proportions, per_tag, acceptance, split
            )

        if args.compare_to:
            comparison_cases: list[dict[str, Any]] = []
            for case in cases:
                case_id = str(case["id"])
                if case_id not in rows_by_id:
                    raise RuntimeError(
                        f"case {case_id} has no matching result for comparison; "
                        "Langfuse experiment returned mismatched IDs"
                    )
                row = rows_by_id[case_id]
                comparison_cases.append(
                    {
                        "id": case["id"],
                        "expected": case["expected"],
                        "predicted": row["predicted"],
                        "outcomes": case_outcomes(row),
                    }
                )
            current_report = {"run_id": run_name, "cases": comparison_cases}
            comparison_result = _publish_comparison_scores(
                client, experiment_id, current_report, args.compare_to, split
            )
            print("Comparison summary:")
            print(
                json.dumps(
                    {
                        "baseline": args.compare_to,
                        "metrics": comparison_result.get("metrics", {}),
                    },
                    indent=2,
                )
            )
    trace_note = (
        "Saved report traces were reconstructed as retrieval and generation observations."
        if from_report and missing_traces == 0
        else (
            "Saved report is missing recorded traces for some cases. "
            "Those cases publish scores only. Re-run the eval to store traces."
            if from_report
            else "Live publish records retrieval and generation observations."
        )
    )
    masking_note = (
        "MASK_BEFORE_MODEL is on. Personal data was masked before model calls."
        if settings.mask_before_model
        else "MASK_BEFORE_MODEL is off. The model provider received unmasked fields."
    )
    print(
        json.dumps(
            {
                "dataset": dataset_name,
                "run": run_name,
                "split": split,
                "limit": limit,
                "provider": provider,
                "model": model_id,
                "from_report": from_report,
                "n_items": len(items),
                "mask_before_model": settings.mask_before_model,
                "metrics": metrics,
                "proportions": proportions,
                "experiment": str(getattr(experiment, "run_name", run_name)),
                "trace_note": trace_note,
                "masking_note": masking_note,
                "note": (
                    "Published from a saved report. The model was not called again."
                    if from_report
                    else (
                        "Offline scores are not real model quality."
                        if provider == "offline"
                        else "Measured provider scores. Not the offline CI baseline."
                    )
                ),
            },
            indent=2,
            default=str,
        )
    )
    tracer.flush()
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))

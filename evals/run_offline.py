#!/usr/bin/env python3
"""Deterministic offline eval gate.

Runs the active domain adapter with the labelled offline model, scores exact
matches against evals/baseline.json, and exits non-zero on regression.
This gate needs no API keys. Offline scores are not real model quality.
The gate reads only the locked holdout split.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import argparse
import json
import os
import time
from typing import Any

from evals.stats import interval_spans_threshold, proportion_summary

from app.datasets import (
    DEFAULT_SUBSET_SEED,
    Split,
    forbid_holdout,
    stratified_limit,
    subset_composition,
)
from app.domain_config import load_domain
from app.domains.protocol import load_adapter
from app.model_config import get_runtime_model
from app.settings import Settings, clear_settings_cache
from app.tracing import NoOpTracer, RecordingTracer

ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = ROOT / "evals" / "baseline.json"
REPORTS_DIR = ROOT / "evals" / "reports"
PROPORTION_METRICS = load_domain().metric_names()


def apply_run_overrides(*, provider: str | None = None, model: str | None = None) -> None:
    """Apply per-run provider and model without editing config/models.yaml."""
    if provider:
        os.environ["LLM_PROVIDER"] = provider
    if model:
        os.environ["LLM_MODEL"] = model


def _settings(
    *,
    provider: str | None = None,
    model: str | None = None,
    force_offline: bool = True,
) -> Settings:
    os.environ.setdefault("APP_ENV", "local")
    os.environ["RETRIEVAL_MODE"] = "normal"
    if force_offline:
        os.environ["LLM_PROVIDER"] = "offline"
        os.environ.pop("LLM_MODEL", None)
        clear_settings_cache()
        return Settings(_env_file=None, app_env="local", llm_provider="offline")
    apply_run_overrides(provider=provider, model=model)
    clear_settings_cache()
    return Settings(_env_file=None)


def predict(case: dict[str, Any], settings: Settings) -> dict[str, Any]:
    return load_adapter().run_case(case, settings=settings, tracer=NoOpTracer())


def _set_match(expected: list[str], got: list[str]) -> bool:
    return set(expected) == set(got)


def _in_subset(row: dict[str, Any], metric: Any) -> bool:
    if metric.subset_field is None:
        return True
    expected = row["expected"]
    value = expected.get(metric.subset_field)
    if metric.subset_equals is None:
        return bool(value)
    return bool(value == metric.subset_equals)


def _escalation_match(expected_action: str, predicted_action: str) -> bool:
    """Check if escalation decision matches: escalate iff gold says escalate.

    Returns True when both agree on whether to escalate:
    - Both escalate_to_human → True
    - Both NOT escalate_to_human → True
    - One escalates, other doesn't → False
    """
    expected_escalates = expected_action == "escalate_to_human"
    predicted_escalates = predicted_action == "escalate_to_human"
    return expected_escalates == predicted_escalates


def case_outcomes(row: dict[str, Any], *, drill_index: int | None = None) -> dict[str, bool]:
    """Boolean outcomes for one scored case. Subset metrics omit other cases.

    When drill_index is provided and drill flags are active, degradation is
    applied deterministically. This is for failure demonstrations only.
    """
    expected = row["expected"]
    predicted = row["predicted"]
    outcomes: dict[str, bool] = {}
    for metric in load_domain().metrics:
        if not _in_subset(row, metric):
            continue
        want = expected.get(metric.expected_field)
        got = predicted.get(metric.predicted_field)
        if metric.match == "set":
            outcomes[metric.name] = _set_match(list(want or []), list(got or []))
        elif metric.match == "recall":
            outcomes[metric.name] = want == got
        elif metric.match == "escalation":
            outcomes[metric.name] = _escalation_match(str(want or ""), str(got or ""))
        else:
            outcomes[metric.name] = want == got
    if drill_index is not None:
        from evals.drill import apply_drill_to_outcomes

        outcomes = apply_drill_to_outcomes(outcomes, str(row.get("id", "")), index=drill_index)
    return outcomes


def metric_counts(rows: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """Return successes and n for each metric. Subset metrics use the subset n.

    When EVAL_DRILL_DEGRADE_FRACTION or EVAL_DRILL_FORCE_HARD_FAIL is set,
    outcomes are degraded deterministically for failure demonstrations.
    """
    from evals.drill import drill_enabled

    if not rows:
        raise ValueError("no eval cases")
    counts: dict[str, list[int]] = {metric: [0, 0] for metric in PROPORTION_METRICS}
    metrics = {metric.name: metric for metric in load_domain().metrics}
    drill_active = drill_enabled()
    for idx, row in enumerate(rows):
        outcomes = case_outcomes(row, drill_index=idx if drill_active else None)
        for name, metric in metrics.items():
            if not _in_subset(row, metric):
                continue
            counts[name][1] += 1
            if outcomes.get(name):
                counts[name][0] += 1
    return {name: (pair[0], pair[1]) for name, pair in counts.items()}


def success_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {name: pair[0] for name, pair in metric_counts(rows).items()}


def proportions_from_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, float | int]]:
    """Wilson summary for every proportion metric."""
    counts = metric_counts(rows)
    summaries: dict[str, dict[str, float | int]] = {}
    for metric, (successes, n) in counts.items():
        if n <= 0:
            continue
        summaries[metric] = proportion_summary(successes, n)
    if not summaries:
        raise ValueError("no scored metrics")
    return summaries


def score(rows: list[dict[str, Any]]) -> dict[str, float]:
    if not rows:
        raise ValueError("no eval cases")
    counts = metric_counts(rows)
    scored = {metric: round(successes / n, 4) for metric, (successes, n) in counts.items() if n}
    scored["n_cases"] = float(len(rows))
    return scored


def threshold_warnings(
    proportions: dict[str, dict[str, float | int]],
    thresholds: dict[str, float],
) -> list[str]:
    """Warn when a 95% Wilson interval spans the baseline threshold.

    The gate still fails on the point estimate. It does not fail because the
    lower bound is below the threshold: on a small holdout a perfect score has a
    lower bound below 1.0, so a lower-bound gate would reject a clean run.
    """
    warnings: list[str] = []
    for metric, threshold in thresholds.items():
        summary = proportions.get(metric)
        if summary is None:
            continue
        low = float(summary["ci_low"])
        high = float(summary["ci_high"])
        if interval_spans_threshold(low, high, float(threshold)):
            warnings.append(
                f"{metric}: 95% Wilson interval {low:.4f}-{high:.4f} "
                f"(n={summary['n']}) spans threshold {threshold}"
            )
    return warnings


def render_markdown(
    *,
    proportions: dict[str, dict[str, float | int]],
    baseline: dict[str, float],
    warnings: list[str],
    note: str,
    extras: dict[str, Any] | None = None,
) -> str:
    from evals.report_extras import render_extras_markdown

    lines = [
        "# Eval report",
        "",
        note,
        "",
        "| Metric | Rate | n | 95% Wilson interval | Baseline |",
        "|---|---:|---:|---|---:|",
    ]
    for metric in PROPORTION_METRICS:
        summary = proportions.get(metric)
        if summary is None:
            continue
        lines.append(
            f"| `{metric}` | {float(summary['rate']):.4f} | {summary['n']} | "
            f"{float(summary['ci_low']):.4f}-{float(summary['ci_high']):.4f} | "
            f"{baseline.get(metric, '')} |"
        )
    lines.append("")
    lines.append("Subset metrics use their own n, not the full run n.")
    if warnings:
        lines.extend(["", "## Threshold warnings", ""])
        lines.extend(f"- {item}" for item in warnings)
    if extras:
        lines.extend(["", render_extras_markdown(extras).rstrip(), ""])
    else:
        lines.append("")
    return "\n".join(lines)


def write_run_report(report: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")


def prediction_fields() -> tuple[str, ...]:
    domain = load_domain()
    fields = list(domain.predicted_compare_fields())
    for metric in domain.metrics:
        if metric.predicted_field not in fields:
            fields.append(metric.predicted_field)
    for extra in (
        "model_id",
        "model_version",
        "latency_ms",
        "error",
        "labelled_offline",
        "prompt_version",
        "confidence",
        "rationale",
        "trace_id",
    ):
        if extra not in fields:
            fields.append(extra)
    return tuple(fields)


def saved_prediction(predicted: dict[str, Any]) -> dict[str, Any]:
    """Keep the fields needed to rescore or republish without calling the model."""
    saved = {field: predicted.get(field) for field in prediction_fields()}
    for field, value in predicted.items():
        if field not in saved:
            saved[field] = value
    for metric in load_domain().metrics:
        if metric.match == "set" and metric.predicted_field in saved:
            saved[metric.predicted_field] = list(saved.get(metric.predicted_field) or [])
    return saved


def saved_case_record(
    case: dict[str, Any],
    predicted: dict[str, Any],
    *,
    trace: dict[str, Any] | None = None,
    drill_index: int | None = None,
) -> dict[str, Any]:
    row = {**case, "predicted": predicted}
    record = {
        "id": case["id"],
        "tags": list(case.get("tags") or []),
        "expected": case["expected"],
        "predicted": saved_prediction(predicted),
        "outcomes": case_outcomes(row, drill_index=drill_index),
    }
    if trace is not None:
        record["trace"] = trace
    return record


def load_saved_report(path: Path) -> dict[str, Any]:
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"{path} is not an eval report object")
    return loaded


def rows_from_saved_report(report: dict[str, Any]) -> list[dict[str, Any]]:
    cases = report.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("eval report has no cases")
    rows: list[dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("eval report case is not an object")
        predicted = case.get("predicted")
        expected = case.get("expected")
        if not isinstance(predicted, dict) or not isinstance(expected, dict):
            raise ValueError(
                f"case {case.get('id')!r} has no stored prediction. "
                "Re-run the eval so the report stores per-case predictions."
            )
        row = {
            "id": case["id"],
            "tags": list(case.get("tags") or []),
            "expected": expected,
            "predicted": predicted,
        }
        if isinstance(case.get("trace"), dict):
            row["trace"] = case["trace"]
        rows.append(row)
    return rows


def _model_label(rows: list[dict[str, Any]], settings: Settings) -> str:
    ids = sorted(
        {
            str(row["predicted"].get("model_id"))
            for row in rows
            if row["predicted"].get("model_id") and row["predicted"].get("model_id") != "none"
        }
    )
    if ids:
        return ", ".join(ids)
    return settings.llm_provider


def checkpoint_path(report_stem: str) -> Path:
    return REPORTS_DIR / f"{report_stem}.checkpoint.json"


def checkpoint_identity(
    *,
    split: Split,
    provider: str,
    model: str,
    limit: int | None,
    seed: int,
    case_ids: list[str],
) -> dict[str, Any]:
    return {
        "split": split,
        "provider": provider,
        "model": model,
        "limit": limit,
        "seed": seed if limit is not None else None,
        "case_ids": list(case_ids),
    }


def load_checkpoint(path: Path, identity: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return {}
    if loaded.get("identity") != identity:
        return {}
    cases = loaded.get("cases")
    if not isinstance(cases, dict):
        return {}
    finished: dict[str, dict[str, Any]] = {}
    for case_id, record in cases.items():
        if isinstance(record, dict) and isinstance(record.get("predicted"), dict):
            finished[str(case_id)] = record
    return finished


def write_checkpoint(
    path: Path,
    *,
    identity: dict[str, Any],
    cases: dict[str, dict[str, Any]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"identity": identity, "cases": cases}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def format_progress(*, done: int, total: int, elapsed: float) -> str:
    eta = 0.0
    if done > 0:
        eta = (elapsed / done) * (total - done)
    return f"eval progress: {done}/{total} elapsed={elapsed:.1f}s eta={eta:.1f}s"


def run_eval(
    *,
    fail_on_regression: bool = True,
    write_reports: bool = True,
    split: Split = "holdout",
    provider: str | None = None,
    force_offline: bool = True,
    limit: int | None = None,
    seed: int = DEFAULT_SUBSET_SEED,
    model: str | None = None,
    report_stem: str | None = None,
    resume: bool = False,
    record_traces: bool = True,
    progress: bool | None = None,
) -> tuple[dict[str, float], list[str], dict[str, dict[str, float | int]]]:
    settings = _settings(provider=provider, model=model, force_offline=force_offline)
    adapter = load_adapter()
    previous_forbid = os.environ.get("AP_EVAL_FORBID_HOLDOUT")
    if split in ("dev", "generalisation"):
        forbid_holdout()
    try:
        return _run_eval_body(
            settings=settings,
            adapter=adapter,
            fail_on_regression=fail_on_regression,
            write_reports=write_reports,
            split=split,
            force_offline=force_offline,
            limit=limit,
            seed=seed,
            report_stem=report_stem,
            resume=resume,
            record_traces=record_traces,
            progress=progress if progress is not None else (not force_offline),
        )
    finally:
        if split in ("dev", "generalisation"):
            if previous_forbid is None:
                os.environ.pop("AP_EVAL_FORBID_HOLDOUT", None)
            else:
                os.environ["AP_EVAL_FORBID_HOLDOUT"] = previous_forbid


def _run_eval_body(
    *,
    settings: Settings,
    adapter: Any,
    fail_on_regression: bool,
    write_reports: bool,
    split: Split,
    force_offline: bool,
    limit: int | None,
    seed: int,
    report_stem: str | None,
    resume: bool,
    record_traces: bool,
    progress: bool,
) -> tuple[dict[str, float], list[str], dict[str, dict[str, float | int]]]:
    from evals.report_extras import report_extras

    cases = adapter.load_cases(split)
    if limit is not None:
        cases = stratified_limit(cases, limit, seed=seed)
    composition = subset_composition(cases)
    if report_stem is None:
        report_stem = "latest" if split == "holdout" else "dev"
    runtime_model = ""
    if not force_offline:
        runtime_model = get_runtime_model(
            "chat",
            provider=settings.llm_provider,
            environment=settings.app_env,
            override=settings.llm_model,
        ).id
    identity = checkpoint_identity(
        split=split,
        provider=settings.llm_provider,
        model=runtime_model or settings.llm_provider,
        limit=limit,
        seed=seed,
        case_ids=[str(case["id"]) for case in cases],
    )
    from evals.drill import drill_enabled, drill_summary

    ckpt = checkpoint_path(report_stem)
    finished = load_checkpoint(ckpt, identity) if resume and write_reports else {}
    scored_rows: list[dict[str, Any]] = []
    saved_records: dict[str, dict[str, Any]] = dict(finished)
    started = time.perf_counter()
    total = len(cases)
    done = 0
    drill_active = drill_enabled()
    for idx, case in enumerate(cases):
        case_id = str(case["id"])
        if case_id in finished:
            record = finished[case_id]
            predicted = record["predicted"]
            scored_rows.append({**case, "predicted": predicted, "trace": record.get("trace")})
            done += 1
            if progress:
                print(
                    format_progress(done=done, total=total, elapsed=time.perf_counter() - started),
                    flush=True,
                )
            continue
        tracer: Any
        recorder: RecordingTracer | None = None
        if record_traces:
            recorder = RecordingTracer()
            tracer = recorder
        else:
            tracer = NoOpTracer()
        predicted = adapter.run_case(case, settings=settings, tracer=tracer)
        snapshot = recorder.snapshot() if recorder is not None else None
        row = {**case, "predicted": predicted}
        if snapshot is not None:
            row["trace"] = snapshot
        scored_rows.append(row)
        saved_records[case_id] = saved_case_record(
            case, predicted, trace=snapshot, drill_index=idx if drill_active else None
        )
        done += 1
        if write_reports and (resume or not force_offline):
            write_checkpoint(ckpt, identity=identity, cases=saved_records)
        if progress:
            print(
                format_progress(done=done, total=total, elapsed=time.perf_counter() - started),
                flush=True,
            )
    current = score(scored_rows)
    proportions = proportions_from_rows(scored_rows)
    extras = report_extras(scored_rows)
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    baseline_metrics = baseline["metrics"]
    regressions: list[str] = []
    offline_gate = force_offline and split == "holdout" and limit is None
    if offline_gate:
        for metric, base_value in baseline_metrics.items():
            got = current.get(metric)
            if got is None:
                regressions.append(f"missing metric {metric}")
            elif got < base_value:
                regressions.append(f"{metric}: {got} < baseline {base_value}")
    thresholds = {
        metric: float(baseline_metrics[metric])
        for metric in PROPORTION_METRICS
        if metric in baseline_metrics
    }
    warnings = threshold_warnings(proportions, thresholds) if split == "holdout" else []
    if force_offline:
        if split == "holdout":
            note = (
                "Offline scores are not real model quality. "
                "The gate uses the locked holdout. "
                "Synthetic cases are a regression fixture, not client gold."
            )
        elif split == "generalisation":
            note = (
                "Generalisation split: hand-written cases with different phrasing. "
                "These scores are not the gate. Offline scores are not real model quality."
            )
        else:
            note = (
                "Development split for inspection and tuning. "
                "These scores are not the gate. Offline scores are not real model quality."
            )
    else:
        note = (
            f"Measured scores for provider {settings.llm_provider}. "
            "These are not the offline CI baseline. "
            "Synthetic cases are a regression fixture, not client gold."
        )
        if limit is not None:
            note += f" Stratified subset limit={limit} seed={seed}."
    if drill_active:
        ds = drill_summary()
        note += (
            f" DRILL ACTIVE: degrade_fraction={ds['degrade_fraction']}, "
            f"force_hard_fail={ds['force_hard_fail']}. Test only."
        )
    model_label = _model_label(scored_rows, settings)
    if not force_offline:
        model_label = runtime_model
    report = {
        "run_id": f"{settings.llm_provider}-{split}",
        "run_name_prefix": f"{settings.llm_provider}-{split}",
        "split": split,
        "provider": settings.llm_provider,
        "limit": limit,
        "seed": seed if limit is not None else None,
        "subset": composition,
        "current": current,
        "proportions": proportions,
        "baseline": baseline_metrics if offline_gate else {},
        "warnings": warnings,
        "model": model_label,
        "note": note,
        "review_summary": extras["review_summary"],
        "auto_routing_accuracy": extras["auto_routing_accuracy"],
        "per_tag": extras["per_tag"],
        "cases": [
            saved_case_record(
                row,
                row["predicted"],
                trace=row.get("trace") if isinstance(row.get("trace"), dict) else None,
                drill_index=idx if drill_active else None,
            )
            for idx, row in enumerate(scored_rows)
        ],
        "drill": drill_summary() if drill_active else None,
    }
    markdown = render_markdown(
        proportions=proportions,
        baseline=baseline_metrics if split == "holdout" else {},
        warnings=warnings,
        note=note,
        extras=extras,
    )
    if write_reports:
        write_run_report(report, REPORTS_DIR / f"{report_stem}.json")
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / f"{report_stem}.md").write_text(markdown, encoding="utf-8")
        if ckpt.is_file():
            ckpt.unlink()
    print(
        json.dumps(
            {
                "current": current,
                "proportions": proportions,
                "baseline": baseline_metrics if split == "holdout" else {},
                "warnings": warnings,
                "model": model_label,
                "note": note,
                "split": split,
                "subset": composition,
                "review_summary": extras["review_summary"],
                "auto_routing_accuracy": extras["auto_routing_accuracy"],
                "per_tag": extras["per_tag"],
            },
            indent=2,
            default=str,
        )
    )
    print(markdown)
    if limit is not None:
        print("SUBSET COMPOSITION:")
        print(json.dumps(composition, indent=2))
    if warnings:
        print("THRESHOLD WARNINGS:")
        for item in warnings:
            print(f"  {item}")
    if fail_on_regression and regressions:
        print("REGRESSION:")
        for item in regressions:
            print(f"  {item}")
    return current, regressions, proportions


def main(argv: list[str] | None = None) -> int:
    from evals.drill import set_drill_from_cli

    parser = argparse.ArgumentParser(description="Offline eval gate")
    parser.add_argument("--split", choices=["holdout", "dev", "generalisation"], default="holdout")
    parser.add_argument(
        "--provider",
        choices=["offline", "local", "openai", "azure_openai"],
        default=None,
        help="LLM provider. Default: offline (deterministic stand-in).",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="Report label. Output written to evals/reports/<label>.json.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model id to use (for local/openai/azure_openai providers).",
    )
    parser.add_argument(
        "--drill-degrade-fraction",
        type=float,
        default=None,
        help="TEST ONLY: fraction of cases (0.0-1.0) to mark wrong for drill.",
    )
    parser.add_argument(
        "--drill-force-hard-fail",
        action="store_true",
        help="TEST ONLY: force at least one case wrong for hard-gate drill.",
    )
    args = parser.parse_args([] if argv is None else argv)
    set_drill_from_cli(
        degrade_fraction=args.drill_degrade_fraction,
        force_hard_fail=args.drill_force_hard_fail or None,
    )
    split: Split
    if args.split == "dev":
        split = "dev"
    elif args.split == "generalisation":
        split = "generalisation"
    else:
        split = "holdout"

    # Determine if this is an offline run (CI gate) or a live model baseline
    provider = args.provider
    force_offline = provider is None or provider == "offline"
    if provider is None:
        provider = "offline"

    # Set the report label
    report_stem = args.label
    if report_stem is None:
        if force_offline:
            if split == "holdout":
                report_stem = "latest"
            elif split == "generalisation":
                report_stem = "generalisation"
            else:
                report_stem = "dev"
        else:
            report_stem = f"{provider}_{args.model or 'default'}"

    fail = split == "holdout" and force_offline
    _current, regressions, _proportions = run_eval(
        fail_on_regression=fail,
        split=split,
        provider=provider,
        force_offline=force_offline,
        model=args.model,
        report_stem=report_stem,
    )
    if regressions and force_offline:
        return 1
    if split == "holdout":
        if force_offline:
            print("Eval gate passed.")
        else:
            print(f"Baseline eval complete. Report: evals/reports/{report_stem}.json")
    elif split == "generalisation":
        print(f"Generalisation split scored. Report: evals/reports/{report_stem}.json")
    else:
        print("Development split scored. This is not the gate.")
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))

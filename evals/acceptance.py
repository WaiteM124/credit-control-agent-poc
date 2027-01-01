#!/usr/bin/env python3
"""Evaluate holdout results against config/acceptance.yaml."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import argparse
import json
from typing import Any, Literal

import yaml
from evals.report_extras import render_extras_markdown, report_extras
from evals.run_offline import (
    load_saved_report,
    proportions_from_rows,
    rows_from_saved_report,
    run_eval,
)
from evals.stats import interval_spans_threshold

from app.domain_config import load_domain
from app.paths import repo_root

Verdict = Literal["pass", "fail", "inconclusive"]
ROOT = repo_root()


def load_acceptance(path: Path | None = None) -> dict[str, Any]:
    target = path or load_domain().acceptance_path()
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("acceptance config must be a mapping")
    return raw


def judge_criterion(
    *,
    rate: float,
    n: int,
    ci_low: float,
    ci_high: float,
    threshold: float,
    minimum_n: int,
    hard_gate: bool = False,
) -> Verdict:
    """Pass only when n is large enough and the interval sits at or above the threshold.

    A hard gate fails when the point estimate is below the threshold, even if
    the Wilson interval would otherwise be inconclusive. A perfect finite
    sample still cannot prove a true rate of 1.0.
    """
    if hard_gate and rate < threshold:
        return "fail"
    if hard_gate and n >= minimum_n and rate >= threshold:
        return "pass"
    if n < minimum_n or interval_spans_threshold(ci_low, ci_high, threshold):
        return "inconclusive"
    if rate < threshold or ci_high < threshold:
        return "fail"
    if ci_low >= threshold:
        return "pass"
    return "fail"


def evaluate(
    report_proportions: dict[str, dict[str, float | int]],
    *,
    rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    config = load_acceptance()
    results: list[dict[str, Any]] = []
    for criterion in config["criteria"]:
        metric = str(criterion["metric"])
        summary = report_proportions[metric]
        verdict = judge_criterion(
            rate=float(summary["rate"]),
            n=int(summary["n"]),
            ci_low=float(summary["ci_low"]),
            ci_high=float(summary["ci_high"]),
            threshold=float(criterion["threshold"]),
            minimum_n=int(criterion["minimum_n"]),
            hard_gate=bool(criterion.get("hard_gate", False)),
        )
        result_item: dict[str, Any] = {
            "id": criterion["id"],
            "metric": metric,
            "threshold": criterion["threshold"],
            "minimum_n": criterion["minimum_n"],
            "holdout": criterion["holdout"],
            "n": summary["n"],
            "rate": summary["rate"],
            "ci_low": summary["ci_low"],
            "ci_high": summary["ci_high"],
            "verdict": verdict,
        }
        if criterion.get("hard_gate"):
            result_item["hard_gate"] = True
        results.append(result_item)
    verdicts = {item["verdict"] for item in results}
    if "fail" in verdicts:
        overall: Verdict = "fail"
    elif "inconclusive" in verdicts:
        overall = "inconclusive"
    else:
        overall = "pass"
    report: dict[str, Any] = {
        "holdout": config["holdout"],
        "stop_rule": config["stop_rule"],
        "overall": overall,
        "criteria": results,
        "note": (
            "Synthetic holdout results are a regression fixture, not client gold. "
            "Inconclusive means n is below the minimum or the Wilson interval spans the threshold."
        ),
    }
    if rows:
        extras = report_extras(rows)
        report.update(extras)
    return report


def _rows_and_proportions_from_saved_report(
    path: Path,
) -> tuple[list[dict[str, Any]] | None, dict[str, dict[str, float | int]]]:
    loaded = load_saved_report(path)
    split = loaded.get("split")
    if split != "holdout":
        raise ValueError(f"{path} is split {split!r}. Acceptance judges the locked holdout only.")
    if loaded.get("limit") is not None:
        raise ValueError(
            f"{path} is a limited subset. Acceptance judges the full locked holdout only."
        )
    cases = loaded.get("cases")
    if isinstance(cases, list) and cases and isinstance(cases[0], dict) and "predicted" in cases[0]:
        rows = rows_from_saved_report(loaded)
        return rows, proportions_from_rows(rows)
    proportions = loaded.get("proportions")
    if not isinstance(proportions, dict) or not proportions:
        raise ValueError(f"{path} has no proportions block")
    typed: dict[str, dict[str, float | int]] = {}
    for metric, summary in proportions.items():
        if not isinstance(summary, dict):
            raise ValueError(f"{path} proportion {metric} is not an object")
        typed[str(metric)] = summary
    return None, typed


def main(argv: list[str] | None = None) -> int:
    from evals.drill import set_drill_from_cli

    parser = argparse.ArgumentParser(description="Holdout acceptance verdict")
    default_report = str(ROOT / "evals" / "reports" / "latest.json")
    parser.add_argument(
        "--report",
        default=default_report,
        help=(
            f"Saved eval report JSON to score. Default: {default_report}. "
            "Pass an empty string to run a fresh eval with the labelled offline model."
        ),
    )
    parser.add_argument(
        "--rescore",
        action="store_true",
        help="Rescore predictions from the saved report without running the model.",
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
    args = parser.parse_args(argv)
    set_drill_from_cli(
        degrade_fraction=args.drill_degrade_fraction,
        force_hard_fail=args.drill_force_hard_fail or None,
    )
    rows: list[dict[str, Any]] | None
    report_path = Path(args.report) if args.report else None
    if report_path and report_path.is_file():
        rows, proportions = _rows_and_proportions_from_saved_report(report_path)
    elif args.rescore and report_path:
        # --rescore without a valid report file is an error
        print(f"Error: report file not found: {report_path}", file=sys.stderr)
        return 1
    else:
        _current, _regressions, proportions = run_eval(fail_on_regression=False, split="holdout")
        latest = ROOT / "evals" / "reports" / "latest.json"
        rows = rows_from_saved_report(load_saved_report(latest)) if latest.is_file() else None
    report = evaluate(proportions, rows=rows)
    out = ROOT / "evals" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    (out / "acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if rows:
        print(render_extras_markdown(report))
    if report["overall"] == "pass":
        return 0
    if report["overall"] == "inconclusive":
        return 2
    return 1


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))

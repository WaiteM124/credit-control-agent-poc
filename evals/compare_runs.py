#!/usr/bin/env python3
"""Paired comparison of two eval runs on the same cases.

RUN_A and RUN_B may be paths to eval report JSON files, or prompt version
numbers. A prompt version is executed and written under evals/reports/.
When the two runs cover different case sets, comparison uses the intersection
of shared case ids and reports how many cases were shared and excluded.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import argparse
import json
from typing import Any

from evals.compare import _run
from evals.run_offline import (
    PROPORTION_METRICS,
    case_outcomes,
    proportions_from_rows,
    write_run_report,
)
from evals.stats import compare_metric

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "evals" / "reports"


def _outcomes_from_report(report: dict[str, Any]) -> dict[str, dict[str, bool]]:
    cases = report.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("eval report has no cases")
    outcomes: dict[str, dict[str, bool]] = {}
    for case in cases:
        case_id = str(case["id"])
        if "predicted" in case and "expected" in case:
            outcomes[case_id] = case_outcomes(case)
        elif "outcomes" in case:
            raw = case["outcomes"]
            if not isinstance(raw, dict):
                raise ValueError(f"case {case_id} outcomes must be an object")
            outcomes[case_id] = {str(metric): bool(value) for metric, value in raw.items()}
        else:
            raise ValueError(f"case {case_id} has neither predictions nor outcomes")
    return outcomes


def load_run(spec: str) -> dict[str, Any]:
    """Load a report path, or run a prompt version and save its report."""
    path = Path(spec)
    if path.is_file():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"{spec} is not an eval report object")
        return loaded
    if spec.isdigit():
        version = int(spec)
        result = _run(version)
        cases = result["cases"]
        assert isinstance(cases, list)
        rows = [
            {
                "id": case["id"],
                "expected": case["expected"],
                "predicted": case["predicted"],
            }
            for case in cases
        ]
        report = {
            "run_id": f"prompt-v{version}",
            "prompt_version": version,
            "model": result["model"],
            "provider": result["provider"],
            "note": result["note"],
            "proportions": proportions_from_rows(rows),
            "cases": [
                {
                    "id": row["id"],
                    "expected": row["expected"],
                    "predicted": row["predicted"],
                    "outcomes": case_outcomes(row),
                }
                for row in rows
            ],
        }
        REPORTS.mkdir(parents=True, exist_ok=True)
        out = REPORTS / f"prompt-v{version}.json"
        write_run_report(report, out)
        return report
    raise FileNotFoundError(f"{spec} is neither an eval report file nor a prompt version number")


def compare_reports(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Compare two loaded runs on shared case ids. Verdict is B versus A."""
    left_cases = _outcomes_from_report(left)
    right_cases = _outcomes_from_report(right)
    shared = sorted(set(left_cases) & set(right_cases))
    excluded_from_b = sorted(set(left_cases) - set(right_cases))
    excluded_from_a = sorted(set(right_cases) - set(left_cases))
    if not shared:
        raise ValueError(
            f"runs share no cases: only in A {excluded_from_b}; only in B {excluded_from_a}"
        )
    metrics: dict[str, Any] = {}
    for metric in PROPORTION_METRICS:
        paired_ids = [
            case_id
            for case_id in shared
            if metric in left_cases[case_id] and metric in right_cases[case_id]
        ]
        if not paired_ids:
            metrics[metric] = {
                "fixed": 0,
                "broken": 0,
                "both_right": 0,
                "both_wrong": 0,
                "n": 0,
                "p_value": 1.0,
                "alpha": 0.05,
                "verdict": "not distinguishable at this sample size",
                "note": "metric absent from both runs",
            }
            continue
        first = [left_cases[case_id][metric] for case_id in paired_ids]
        second = [right_cases[case_id][metric] for case_id in paired_ids]
        metrics[metric] = compare_metric(first, second)
    return {
        "run_a": left.get("run_id") or left.get("prompt_version"),
        "run_b": right.get("run_id") or right.get("prompt_version"),
        "n_cases": len(shared),
        "n_shared": len(shared),
        "n_excluded_from_a": len(excluded_from_a),
        "n_excluded_from_b": len(excluded_from_b),
        "excluded_from_a": excluded_from_a,
        "excluded_from_b": excluded_from_b,
        "metrics": metrics,
        "note": (
            "Verdicts use a two-sided exact McNemar test at alpha 0.05. "
            "better and worse describe run B relative to run A. "
            f"Compared {len(shared)} shared cases; "
            f"excluded {len(excluded_from_b)} cases only in A and "
            f"{len(excluded_from_a)} cases only in B."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Paired comparison of two eval runs")
    parser.add_argument("--run-a", required=True)
    parser.add_argument("--run-b", required=True)
    args = parser.parse_args(argv)
    report = compare_reports(load_run(args.run_a), load_run(args.run_b))
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / "paired-compare.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(
        f"shared={report['n_shared']} "
        f"excluded_from_a={report['n_excluded_from_a']} "
        f"excluded_from_b={report['n_excluded_from_b']}"
    )
    for metric, result in report["metrics"].items():
        print(
            f"{metric}: fixed={result['fixed']} broken={result['broken']} "
            f"both_right={result['both_right']} both_wrong={result['both_wrong']} "
            f"p={result['p_value']:.6f} verdict={result['verdict']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Score the active domain with the configured provider.

Unlike ``evals/run_offline.py``, this path does not force the labelled offline
stand-in. Use it to judge a real or local model. Offline scores remain the CI
gate and are not real model quality.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import argparse

from evals.run_offline import run_eval

from app.datasets import DEFAULT_SUBSET_SEED, Split


def main(argv: list[str] | None = None) -> int:
    from evals.drill import set_drill_from_cli

    parser = argparse.ArgumentParser(description="Provider-agnostic eval")
    parser.add_argument(
        "--provider",
        choices=["offline", "openai", "azure_openai", "local"],
        default=None,
        help="Override LLM_PROVIDER. Default: the process environment.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override the chat model id for this run. Also reads LLM_MODEL.",
    )
    parser.add_argument("--split", choices=["holdout", "dev"], default="holdout")
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Score a seeded stratified subset of this size.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SUBSET_SEED,
        help="Seed for the stratified --limit draw.",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ignore any checkpoint and re-score every selected case.",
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
    split: Split = "dev" if args.split == "dev" else "holdout"
    stem = f"model-{split}"
    if args.limit is not None:
        stem = f"{stem}-limit{args.limit}"
    _current, _regressions, _proportions = run_eval(
        fail_on_regression=False,
        write_reports=True,
        split=split,
        provider=args.provider,
        force_offline=False,
        limit=args.limit,
        seed=args.seed,
        model=args.model,
        report_stem=stem,
        resume=not args.no_resume,
        record_traces=True,
        progress=True,
    )
    print(f"Wrote evals/reports/{stem}.json. This is not the offline CI gate.")
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))

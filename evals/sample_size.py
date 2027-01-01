#!/usr/bin/env python3
"""Print the planning sample size for a proportion near 0.9.

These figures are calculated from the Wald half-width formula. They are not
measured eval results.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import argparse

from evals.stats import sample_size_table, wilson_interval


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Planning sample size and Wilson width")
    parser.add_argument(
        "--n",
        type=int,
        default=None,
        help="Also print the 95%% Wilson width for this holdout n at p=0.9.",
    )
    args = parser.parse_args(argv)
    print("Planning n for a 95% Wald half-width at p=0.9")
    print("margin_points  n")
    for row in sample_size_table():
        points = int(round(float(row["margin"]) * 100))
        print(f"±{points:<13} {row['n']}")
    if args.n is not None:
        successes = int(round(0.9 * args.n))
        low, high = wilson_interval(successes, args.n)
        print(
            f"Wilson interval at n={args.n}, successes={successes} "
            f"(planning p=0.9, not a measured eval): {low:.4f}-{high:.4f} "
            f"width={high - low:.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Prove the eval gate fails on a deliberately worsened workflow.

The worsened behaviour is applied only in this process. It is not committed
as the application default.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from evals.run_offline import run_eval

from app.domains.protocol import load_adapter


def main() -> int:
    with load_adapter().worsened():
        _current, regressions, _proportions = run_eval(
            fail_on_regression=False, write_reports=False
        )
    if not regressions:
        print("Expected the worsened version to regress, but the gate still passed.")
        return 1
    print("Worsened version failed the gate as expected:")
    for item in regressions:
        print(f"  {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

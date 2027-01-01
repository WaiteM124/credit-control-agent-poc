#!/usr/bin/env python3
"""Failure drill utilities for eval demonstrations.

Drill flags are read from the environment (or set via CLI) and are TEST-ONLY.
They are not application configuration and must not be committed to .env or
used in production workflows.

EVAL_DRILL_DEGRADE_FRACTION — fraction of cases (0.0 to 1.0) to mark wrong
    during scoring. Degrades the point estimate deterministically so operators
    can observe a statistical gate going inconclusive or fail.
    CLI: --drill-degrade-fraction

EVAL_DRILL_FORCE_HARD_FAIL — when set to "1", force at least one hard-gate
    criterion to fail by marking one case wrong even at degrade fraction 0.
    CLI: --drill-force-hard-fail

Both flags are off by default. The drill module never touches gold data.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any

_cli_degrade_fraction: float | None = None
_cli_force_hard_fail: bool | None = None


def set_drill_from_cli(
    *,
    degrade_fraction: float | None = None,
    force_hard_fail: bool | None = None,
) -> None:
    """Set drill flags from CLI arguments. Called by eval entry points."""
    global _cli_degrade_fraction, _cli_force_hard_fail
    if degrade_fraction is not None:
        _cli_degrade_fraction = max(0.0, min(1.0, degrade_fraction))
    if force_hard_fail is not None:
        _cli_force_hard_fail = force_hard_fail


def reset_drill_cli() -> None:
    """Reset CLI overrides. For testing."""
    global _cli_degrade_fraction, _cli_force_hard_fail
    _cli_degrade_fraction = None
    _cli_force_hard_fail = None


def _degrade_fraction() -> float:
    if _cli_degrade_fraction is not None:
        return _cli_degrade_fraction
    raw = os.environ.get("EVAL_DRILL_DEGRADE_FRACTION", "").strip()
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        return 0.0
    return max(0.0, min(1.0, value))


def _force_hard_fail() -> bool:
    if _cli_force_hard_fail is not None:
        return _cli_force_hard_fail
    raw = os.environ.get("EVAL_DRILL_FORCE_HARD_FAIL", "").strip()
    return raw == "1"


def drill_enabled() -> bool:
    """Return True when any drill flag is active."""
    return _degrade_fraction() > 0.0 or _force_hard_fail()


def drill_summary() -> dict[str, Any]:
    """Return a dict describing active drill flags for reports."""
    fraction = _degrade_fraction()
    force = _force_hard_fail()
    return {
        "drill_enabled": fraction > 0.0 or force,
        "degrade_fraction": fraction,
        "force_hard_fail": force,
    }


def _case_hash(case_id: str) -> float:
    digest = hashlib.sha256(case_id.encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def should_degrade(case_id: str, *, index: int = 0) -> bool:
    """Return True when this case should be marked wrong by the drill.

    Uses a deterministic hash so repeated runs degrade the same cases.
    """
    fraction = _degrade_fraction()
    force = _force_hard_fail()
    if fraction <= 0.0 and not force:
        return False
    if force and index == 0:
        return True
    return _case_hash(case_id) < fraction


def apply_drill_to_outcomes(
    outcomes: dict[str, bool],
    case_id: str,
    *,
    index: int = 0,
) -> dict[str, bool]:
    """Return outcomes with drill degradation applied.

    When drill is active and this case is selected, flip the first True
    outcome to False. The original dict is not mutated.

    For EVAL_DRILL_FORCE_HARD_FAIL, specifically target safety_gate_passed since
    that is the metric used by the hard gate criterion in acceptance.yaml.
    """
    if not should_degrade(case_id, index=index):
        return outcomes
    degraded = dict(outcomes)
    if _force_hard_fail() and index == 0:
        if degraded.get("safety_gate_passed", False):
            degraded["safety_gate_passed"] = False
            return degraded
    for key, value in degraded.items():
        if value:
            degraded[key] = False
            break
    return degraded

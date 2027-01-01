"""Tests for failure drill functionality."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from evals.drill import (
    apply_drill_to_outcomes,
    drill_enabled,
    drill_summary,
    should_degrade,
)


@pytest.fixture
def _clean_env() -> Iterator[None]:
    """Remove drill env vars before and after each test."""
    old_fraction = os.environ.pop("EVAL_DRILL_DEGRADE_FRACTION", None)
    old_force = os.environ.pop("EVAL_DRILL_FORCE_HARD_FAIL", None)
    yield
    if old_fraction is not None:
        os.environ["EVAL_DRILL_DEGRADE_FRACTION"] = old_fraction
    else:
        os.environ.pop("EVAL_DRILL_DEGRADE_FRACTION", None)
    if old_force is not None:
        os.environ["EVAL_DRILL_FORCE_HARD_FAIL"] = old_force
    else:
        os.environ.pop("EVAL_DRILL_FORCE_HARD_FAIL", None)


def test_drill_disabled_by_default(_clean_env: None) -> None:
    assert not drill_enabled()
    summary = drill_summary()
    assert summary["drill_enabled"] is False
    assert summary["degrade_fraction"] == 0.0
    assert summary["force_hard_fail"] is False


def test_drill_enabled_with_fraction(_clean_env: None) -> None:
    os.environ["EVAL_DRILL_DEGRADE_FRACTION"] = "0.3"
    assert drill_enabled()
    summary = drill_summary()
    assert summary["drill_enabled"] is True
    assert summary["degrade_fraction"] == 0.3
    assert summary["force_hard_fail"] is False


def test_drill_enabled_with_force_hard_fail(_clean_env: None) -> None:
    os.environ["EVAL_DRILL_FORCE_HARD_FAIL"] = "1"
    assert drill_enabled()
    summary = drill_summary()
    assert summary["drill_enabled"] is True
    assert summary["force_hard_fail"] is True


def test_should_degrade_deterministic(_clean_env: None) -> None:
    os.environ["EVAL_DRILL_DEGRADE_FRACTION"] = "0.5"
    results = [should_degrade(f"case-{i}") for i in range(100)]
    results_again = [should_degrade(f"case-{i}") for i in range(100)]
    assert results == results_again


def test_force_hard_fail_degrades_index_zero(_clean_env: None) -> None:
    os.environ["EVAL_DRILL_FORCE_HARD_FAIL"] = "1"
    assert should_degrade("any-case", index=0)


def test_apply_drill_flips_first_true(_clean_env: None) -> None:
    os.environ["EVAL_DRILL_DEGRADE_FRACTION"] = "1.0"
    outcomes: dict[str, bool] = {"a": True, "b": True, "c": False}
    degraded = apply_drill_to_outcomes(outcomes, "case-1")
    assert degraded["a"] is False
    assert degraded["b"] is True
    assert degraded["c"] is False
    assert outcomes["a"] is True


def test_apply_drill_no_change_when_disabled(_clean_env: None) -> None:
    outcomes: dict[str, bool] = {"a": True, "b": True}
    degraded = apply_drill_to_outcomes(outcomes, "case-1")
    assert degraded == outcomes


def test_degrade_fraction_clamped(_clean_env: None) -> None:
    os.environ["EVAL_DRILL_DEGRADE_FRACTION"] = "1.5"
    summary = drill_summary()
    assert summary["degrade_fraction"] == 1.0

    os.environ["EVAL_DRILL_DEGRADE_FRACTION"] = "-0.5"
    summary = drill_summary()
    assert summary["degrade_fraction"] == 0.0

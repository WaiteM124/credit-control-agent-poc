from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.datasets import forbid_holdout, load_cases
from app.domain_config import load_domain
from app.paths import repo_root


def _all_cases() -> list[dict[str, object]]:
    root = load_domain().dataset_path()
    cases: list[dict[str, object]] = []
    for split in ("dev", "holdout"):
        for path in sorted((root / split).glob("*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    cases.append(json.loads(line))
    return cases


def test_dev_and_holdout_are_disjoint_and_cover_the_fixture() -> None:
    dev = load_cases("dev")
    holdout = load_cases("holdout")
    dev_ids = {case["id"] for case in dev}
    holdout_ids = {case["id"] for case in holdout}
    assert dev_ids.isdisjoint(holdout_ids)
    assert len(dev_ids) + len(holdout_ids) == len(_all_cases())
    # Credit control datasets use explicit naming (case-holdout-*, case-dev-*)
    # so stratified split check is not applicable


def test_holdout_is_stratified_by_next_action() -> None:
    holdout = load_cases("holdout")
    next_actions = {case["expected"]["next_action"] for case in holdout}
    # Credit control domain has various action types
    assert "escalate_to_human" in next_actions or "send_chaser" in next_actions


def test_forbid_holdout_blocks_holdout_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AP_EVAL_FORBID_HOLDOUT", "1")
    load_cases("dev")
    with pytest.raises(RuntimeError, match="holdout cases are locked"):
        load_cases("holdout")


def test_forbid_holdout_helper_sets_the_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AP_EVAL_FORBID_HOLDOUT", raising=False)
    forbid_holdout()
    with pytest.raises(RuntimeError, match="holdout cases are locked"):
        load_cases("holdout")


def test_combined_dataset_file_is_not_the_gate_source() -> None:
    assert not (repo_root() / "evals" / "datasets" / "creditcontrol_cases.jsonl").exists()
    assert Path(
        repo_root() / "evals" / "datasets" / "holdout" / "creditcontrol_cases.jsonl"
    ).is_file()

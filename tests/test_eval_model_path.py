from __future__ import annotations

import json
from pathlib import Path

import pytest
from evals.publish_langfuse import report_publish_metadata, subset_run_scores
from evals.run_offline import (
    checkpoint_identity,
    format_progress,
    load_checkpoint,
    run_eval,
    write_checkpoint,
)
from evals.stats import proportion_summary

from app.datasets import load_cases, stratified_limit, subset_composition
from app.settings import Settings


def test_local_provider_requires_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("LLM_PROVIDER", "local")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    with pytest.raises(Exception, match="LLM_BASE_URL"):
        Settings(_env_file=None)


def test_stratified_limit_keeps_edge_tags_and_is_seeded() -> None:
    cases = load_cases("dev")
    first = stratified_limit(cases, 6, seed=0)
    second = stratified_limit(cases, 6, seed=0)
    assert [case["id"] for case in first] == [case["id"] for case in second]
    composition = subset_composition(first)
    assert composition["n"] == 6
    tagged = [
        case for case in first if set(case.get("tags") or []) & {"edge", "injection", "masking"}
    ]
    assert tagged


def test_progress_line_includes_counts_elapsed_and_eta() -> None:
    line = format_progress(done=2, total=10, elapsed=4.0)
    assert "2/10" in line
    assert "elapsed=4.0s" in line
    assert "eta=16.0s" in line


def test_model_eval_resume_does_not_rescore_finished_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("evals.run_offline.REPORTS_DIR", tmp_path)
    calls: list[str] = []
    from app.domains.creditcontrol import CreditControlAdapter

    original = CreditControlAdapter.run_case

    def tracking(
        self: CreditControlAdapter,
        case: dict[str, object],
        **kwargs: object,
    ) -> dict[str, object]:
        calls.append(str(case["id"]))
        return original(self, case, **kwargs)

    monkeypatch.setattr(
        "app.domains.creditcontrol.CreditControlAdapter.run_case",
        tracking,
    )
    cases = load_cases("dev")[:2]
    monkeypatch.setattr(
        "app.domains.creditcontrol.CreditControlAdapter.load_cases",
        lambda self, split: cases,
    )
    identity = checkpoint_identity(
        split="dev",
        provider="offline",
        model="offline-deterministic-credit-control-agent",
        limit=None,
        seed=0,
        case_ids=[str(case["id"]) for case in cases],
    )
    write_checkpoint(
        tmp_path / "model-dev.checkpoint.json",
        identity=identity,
        cases={
            str(cases[0]["id"]): {
                "predicted": {
                    "next_action": cases[0]["expected"]["next_action"],
                    "tools_called": cases[0]["expected"]["tools_called"],
                    "model_id": "offline-deterministic-credit-control-agent",
                }
            }
        },
    )
    run_eval(
        fail_on_regression=False,
        write_reports=True,
        split="dev",
        force_offline=False,
        provider="offline",
        report_stem="model-dev",
        resume=True,
        progress=False,
    )
    assert str(cases[0]["id"]) not in calls
    assert str(cases[1]["id"]) in calls


def test_checkpoint_resume_skips_finished_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("evals.run_offline.REPORTS_DIR", tmp_path)
    identity = checkpoint_identity(
        split="dev",
        provider="offline",
        model="offline",
        limit=None,
        seed=0,
        case_ids=["a", "b"],
    )
    path = tmp_path / "model-dev.checkpoint.json"
    write_checkpoint(
        path,
        identity=identity,
        cases={"a": {"predicted": {"decision": "review"}}},
    )
    loaded = load_checkpoint(path, identity)
    assert "a" in loaded
    mismatched = load_checkpoint(path, {**identity, "model": "other"})
    assert mismatched == {}


def test_offline_eval_saves_predictions_and_traces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("evals.run_offline.REPORTS_DIR", tmp_path)
    run_eval(fail_on_regression=False, write_reports=True, split="dev")
    report = json.loads((tmp_path / "dev.json").read_text(encoding="utf-8"))
    assert report["cases"]
    first = report["cases"][0]
    assert "predicted" in first
    assert "next_action" in first["predicted"]
    assert isinstance(first.get("trace"), dict)
    assert first["trace"]["root"]["name"] == "creditcontrol.process"
    child_names = [child["name"] for child in first["trace"]["root"]["children"]]
    assert "agent.reason" in child_names
    assert "review_summary" in report
    assert "auto_routing_accuracy" in report
    assert "per_tag" in report


def test_subset_run_scores_use_metric_denominators() -> None:
    class Evaluation:
        def __init__(self, name: str, value: float) -> None:
            self.name = name
            self.value = value

    class Item:
        def __init__(self, evaluations: list[Evaluation]) -> None:
            self.evaluations = evaluations

    items = [
        Item([Evaluation("decision_exact", 1.0), Evaluation("subset_recall", 1.0)]),
        Item([Evaluation("decision_exact", 0.0)]),
    ]
    published = dict(subset_run_scores(items, ("decision_exact", "subset_recall")))
    assert published["decision_exact"]["n"] == 2
    assert published["subset_recall"]["n"] == 1
    assert published["subset_recall"]["rate"] == pytest.approx(1.0)
    expected = proportion_summary(1, 1)
    assert published["subset_recall"]["ci_high"] == expected["ci_high"]


def test_publish_metadata_comes_from_saved_report() -> None:
    metadata = report_publish_metadata(
        {
            "provider": "local",
            "model": "llama3.1",
            "run_id": "local-holdout",
            "run_name_prefix": "local-holdout",
            "split": "holdout",
        }
    )
    assert metadata["provider"] == "local"
    assert metadata["model"] == "llama3.1"
    assert metadata["run_name_prefix"] == "local-holdout"

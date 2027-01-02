"""Load the active domain names used by evals, review, dashboards and acceptance."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from app.paths import repo_root

MatchKind = Literal["exact", "set", "recall", "escalation"]


class MetricSpec(BaseModel):
    name: str
    expected_field: str
    predicted_field: str
    match: MatchKind = "exact"
    subset_field: str | None = None
    subset_equals: str | int | float | bool | None = None


class DomainConfig(BaseModel):
    name: str
    adapter: str
    prompt_name: str
    dataset_name: str
    dataset_dir: str
    dashboard: str
    acceptance: str
    root_observation: str
    generation_observation: str
    review_queue: str
    weekly_queue: str
    human_decision_score: str
    human_task_score: str
    human_note_score: str
    langfuse_project_name: str
    overview_dashboard: str = "POC - Client overview"
    sample_case: str | None = None
    auto_decision: str = "approve"
    review_decision: str = "review"
    compare_fields: list[str] = Field(default_factory=list)
    edge_tags: list[str] = Field(default_factory=list)
    decision_categories: list[str] = Field(default_factory=lambda: ["approve", "review", "reject"])
    approval_basis_categories: list[str] = Field(
        default_factory=lambda: [
            "deterministic",
            "blocked_vague",
            "blocked_score",
            "blocked_margin",
            "blocked_code_mismatch",
            "blocked_rationale",
            "blocked_self_consistency",
            "blocked_confidence",
            "blocked_schema",
            "blocked_other",
        ]
    )
    metrics: list[MetricSpec] = Field(min_length=1)

    def metric_names(self) -> tuple[str, ...]:
        return tuple(metric.name for metric in self.metrics)

    def predicted_compare_fields(self) -> tuple[str, ...]:
        if self.compare_fields:
            return tuple(self.compare_fields)
        return tuple(dict.fromkeys(metric.predicted_field for metric in self.metrics))

    def dataset_path(self) -> Path:
        path = Path(self.dataset_dir)
        if not path.is_absolute():
            path = repo_root() / path
        return path

    def dashboard_path(self) -> Path:
        path = Path(self.dashboard)
        if not path.is_absolute():
            path = repo_root() / path
        return path

    def acceptance_path(self) -> Path:
        path = Path(self.acceptance)
        if not path.is_absolute():
            path = repo_root() / path
        return path

    def sample_case_path(self) -> Path | None:
        if not self.sample_case:
            return None
        path = Path(self.sample_case)
        if not path.is_absolute():
            path = repo_root() / path
        return path


@lru_cache(maxsize=1)
def load_domain(path: Path | None = None) -> DomainConfig:
    config_path = path or (repo_root() / "config" / "domain.yaml")
    raw: Any = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return DomainConfig.model_validate(raw)


def clear_domain_cache() -> None:
    load_domain.cache_clear()

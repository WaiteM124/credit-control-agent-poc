"""Domain-adapter interface for a swappable proof-of-concept workflow."""

from __future__ import annotations

import importlib
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol, cast

from app.datasets import Split
from app.domain_config import DomainConfig, load_domain
from app.settings import Settings
from app.tracing.client import Tracer


class DomainAdapter(Protocol):
    """One workflow behind the reusable eval, review and publish commands."""

    def load_cases(self, split: Split) -> list[dict[str, Any]]:
        """Load labelled cases for the development or holdout split."""

    def metric_names(self) -> tuple[str, ...]:
        """Proportion metric names scored by the eval gate."""

    def observation_names(self) -> tuple[str, str]:
        """Root observation name and generation observation name."""

    def prompt_name(self) -> str:
        """Prompt file stem used by this domain."""

    def dataset_name(self) -> str:
        """Langfuse dataset name used by publish."""

    def trace_tags(
        self,
        case: dict[str, Any],
        *,
        settings: Settings,
        prompt_version: int | None,
    ) -> list[str]:
        """Tags recorded on the case trace."""

    def run_case(
        self,
        case: dict[str, Any],
        *,
        settings: Settings,
        tracer: Tracer,
        prompt_version: int | None = None,
        session_id: str = "eval_session",
    ) -> dict[str, Any]:
        """Run one labelled case and return predicted fields."""

    @contextmanager
    def worsened(self) -> Iterator[None]:
        """Temporarily worsen the workflow so the eval gate can be proved."""


def load_adapter(config: DomainConfig | None = None) -> DomainAdapter:
    domain = config or load_domain()
    module_name, _, attr = domain.adapter.partition(":")
    if not module_name or not attr:
        raise ValueError("domain adapter must be module:attribute")
    module = importlib.import_module(module_name)
    adapter_cls = getattr(module, attr)
    adapter = adapter_cls()
    return cast(DomainAdapter, adapter)

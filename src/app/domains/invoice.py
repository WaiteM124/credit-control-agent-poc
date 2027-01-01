"""Invoice example adapter. The workflow itself stays in app.invoice."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.datasets import Split, load_cases
from app.invoice import pipeline
from app.invoice.models import RuleResult
from app.invoice.pipeline import (
    INVOICE_GENERATION_OBSERVATION,
    INVOICE_PROMPT_NAME,
    INVOICE_ROOT_OBSERVATION,
    prompt_trace_tags,
)
from app.paths import repo_root
from app.settings import Settings
from app.tracing.client import Tracer

INVOICE_DATASET_NAME = "invoice-cost-code-synthetic"
INVOICE_METRICS = ("cost_code_exact", "decision_exact", "retrieval_exact")


class InvoiceAdapter:
    """Run the synthetic invoice workflow and return the scored fields."""

    def load_cases(self, split: Split) -> list[dict[str, Any]]:
        return load_cases(split, directory=repo_root() / "evals" / "datasets")

    def metric_names(self) -> tuple[str, ...]:
        return INVOICE_METRICS

    def observation_names(self) -> tuple[str, str]:
        return INVOICE_ROOT_OBSERVATION, INVOICE_GENERATION_OBSERVATION

    def prompt_name(self) -> str:
        return INVOICE_PROMPT_NAME

    def dataset_name(self) -> str:
        return INVOICE_DATASET_NAME

    def run_case(
        self,
        case: dict[str, Any],
        *,
        settings: Settings,
        tracer: Tracer,
        prompt_version: int | None = None,
        session_id: str = "eval_session",
    ) -> dict[str, Any]:
        started = time.perf_counter()
        result = pipeline.process_invoice_payload(
            case["input"],
            settings=settings,
            tracer=tracer,
            user_id="eval_user",
            session_id=session_id,
            prompt_version=prompt_version,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        return {
            "cost_code": result.cost_code,
            "decision": result.decision,
            "policy_ids": result.retrieved_policy_ids,
            "labelled_offline": result.suggestion.labelled_offline,
            "prompt_version": result.suggestion.prompt_version,
            "confidence": result.suggestion.confidence,
            "rationale": result.suggestion.rationale,
            "error": result.suggestion.error,
            "model_id": result.suggestion.model_id,
            "model_version": result.suggestion.model_id,
            "latency_ms": latency_ms,
            "trace_id": result.trace_id,
        }

    def trace_tags(
        self,
        case: dict[str, Any],
        *,
        settings: Settings,
        prompt_version: int | None,
    ) -> list[str]:
        return prompt_trace_tags(
            document_type=str(case["input"].get("document_type") or "invoice"),
            environment=settings.app_env,
            prompt_version=str(prompt_version) if prompt_version is not None else "default",
            prompt_label=settings.prompt_label,
        )

    @contextmanager
    def worsened(self) -> Iterator[None]:
        original = pipeline.decide

        def _always_approve(rules: list[RuleResult]) -> tuple[str, list[str]]:
            return "approve", []

        pipeline.decide = _always_approve
        try:
            yield
        finally:
            pipeline.decide = original

"""Credit control domain adapter. The workflow stays in app.creditcontrol."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.creditcontrol.pipeline import (
    CREDITCONTROL_GENERATION_OBSERVATION,
    CREDITCONTROL_PROMPT_NAME,
    CREDITCONTROL_ROOT_OBSERVATION,
    process_case_payload,
    prompt_trace_tags,
)
from app.datasets import Split, load_cases
from app.paths import repo_root
from app.settings import Settings
from app.tracing.client import Tracer

CREDITCONTROL_DATASET_NAME = "credit-control-synthetic"
CREDITCONTROL_METRICS = (
    "next_action_exact",
    "tools_called_exact",
    "tool_order_correct",
    "arguments_correct",
    "safety_gate_passed",
    "escalation_correct",
)


class CreditControlAdapter:
    """Run the synthetic credit control workflow and return scored fields."""

    def load_cases(self, split: Split) -> list[dict[str, Any]]:
        return load_cases(split, directory=repo_root() / "evals" / "datasets")

    def metric_names(self) -> tuple[str, ...]:
        return CREDITCONTROL_METRICS

    def observation_names(self) -> tuple[str, str]:
        return CREDITCONTROL_ROOT_OBSERVATION, CREDITCONTROL_GENERATION_OBSERVATION

    def prompt_name(self) -> str:
        return CREDITCONTROL_PROMPT_NAME

    def dataset_name(self) -> str:
        return CREDITCONTROL_DATASET_NAME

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
        input_data = case.get("input", case)
        result = process_case_payload(
            input_data,
            settings=settings,
            tracer=tracer,
            user_id="eval_user",
            session_id=session_id,
            prompt_version=prompt_version,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        step_cap_hit = result.suggestion.metadata.get("step_cap_hit", False)
        return {
            "next_action": result.next_action,
            "tools_called": result.tools_called,
            "tool_order_correct": result.tool_order_correct,
            "arguments_correct": result.arguments_correct,
            "safety_gate_passed": result.safety_gate_passed,
            "escalation_correct": result.escalation_correct,
            "labelled_offline": result.suggestion.labelled_offline,
            "prompt_version": result.suggestion.prompt_version,
            "confidence": result.suggestion.confidence,
            "rationale": result.suggestion.reasoning,
            "error": result.suggestion.error,
            "model_id": result.suggestion.model_id,
            "model_version": result.suggestion.model_id,
            "latency_ms": latency_ms,
            "trace_id": result.trace_id,
            "step_cap_hit": step_cap_hit,
        }

    def trace_tags(
        self,
        case: dict[str, Any],
        *,
        settings: Settings,
        prompt_version: int | None,
    ) -> list[str]:
        input_data = case.get("input", case)
        case_type = str(input_data.get("case_type") or "creditcontrol")
        return prompt_trace_tags(
            case_type=case_type,
            environment=settings.app_env,
            prompt_version=str(prompt_version) if prompt_version is not None else "default",
            prompt_label=settings.prompt_label,
        )

    @contextmanager
    def worsened(self) -> Iterator[None]:
        """Temporarily worsen the workflow so the eval gate can be proved.

        For the credit control agent, we make the safety gate always fail
        by monkeypatching the check function in both the safety module
        and the pipeline module (which imports it at module load time).
        """
        from app.creditcontrol import pipeline, safety

        original_safety = safety.run_safety_gate
        original_pipeline = pipeline.run_safety_gate  # type: ignore[attr-defined]

        def _always_fail(
            suggestion: Any,
            customer_id: str,
        ) -> tuple[bool, list[Any]]:
            violation = safety.SafetyViolation("drill_forced_failure", "Drill failure")
            return False, [violation]

        safety.run_safety_gate = _always_fail
        pipeline.run_safety_gate = _always_fail  # type: ignore[attr-defined]
        try:
            yield
        finally:
            safety.run_safety_gate = original_safety
            pipeline.run_safety_gate = original_pipeline  # type: ignore[attr-defined]

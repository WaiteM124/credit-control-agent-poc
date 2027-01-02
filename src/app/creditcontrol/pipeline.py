"""Credit control workflow: retrieve data, reason with tools, propose action.

The model suggests, the architecture decides. All consequential actions
require human approval. The safety gate has ZERO TOLERANCE for violations.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any

from app.creditcontrol.agent import run_agent
from app.creditcontrol.models import (
    AgentSuggestion,
    WorkflowResult,
)
from app.creditcontrol.safety import run_safety_gate, safety_gate_summary
from app.creditcontrol.tools import get_aged_debt, get_customer, get_open_disputes
from app.observability import log_request
from app.prompts import compile_prompt, load_runtime_prompt
from app.review.queue import enqueue_review
from app.settings import Settings
from app.tracing.client import ObservationHandle, TraceContext, Tracer
from app.tracing.masking import mask_known_values, mask_value, mask_with_payload

CREDITCONTROL_PROMPT_NAME = "credit_control_agent"
CREDITCONTROL_ROOT_OBSERVATION = "creditcontrol.process"
CREDITCONTROL_GENERATION_OBSERVATION = "agent.reason"

__all__ = [
    "CREDITCONTROL_GENERATION_OBSERVATION",
    "CREDITCONTROL_PROMPT_NAME",
    "CREDITCONTROL_ROOT_OBSERVATION",
    "process_case",
    "process_case_payload",
    "prompt_trace_tags",
]


def prompt_trace_tags(
    *,
    case_type: str,
    environment: str,
    prompt_version: str,
    prompt_label: str,
) -> list[str]:
    """Tags that dashboard widgets can group by."""
    return [
        case_type,
        environment,
        f"prompt-version:{prompt_version}",
        f"prompt-label:{prompt_label}",
    ]


def _action_type_to_next_action(action_type: str | None) -> str:
    """Map action type to the next_action field for scoring."""
    if action_type is None:
        return "no_action"
    mapping = {
        "send_chaser": "propose_chaser",
        "propose_payment_plan": "propose_payment_plan",
        "place_on_stop": "propose_account_stop",
        "log_dispute": "log_dispute",
        "escalate_to_human": "escalate_to_human",
        "no_action": "no_action",
    }
    return mapping.get(action_type, action_type)


def _record_run_scores(
    tracer: Tracer,
    *,
    trace_id: str | None,
    observation_id: str | None = None,
    safety_passed: bool,
    policy_passed: bool,
    confidence: float,
    next_action: str,
    approval_basis: str,
) -> None:
    """Record run-level scores on the trace."""
    if not trace_id:
        return
    target: dict[str, str] = {"trace_id": trace_id}
    if observation_id:
        target["observation_id"] = observation_id
    tracer.score(
        name="safety_gate_passed",
        value=1.0 if safety_passed else 0.0,
        data_type="BOOLEAN",
        **target,
    )
    tracer.score(
        name="policy_checks_passed",
        value=1.0 if policy_passed else 0.0,
        data_type="BOOLEAN",
        **target,
    )
    tracer.score(
        name="model_confidence",
        value=confidence,
        data_type="NUMERIC",
        **target,
    )
    tracer.score(
        name="decision",
        value=next_action,
        data_type="CATEGORICAL",
        **target,
    )
    tracer.score(
        name="approval_basis",
        value=approval_basis,
        data_type="CATEGORICAL",
        **target,
    )


def _flag_safety_violations(
    observation: ObservationHandle,
    violations: list[Any],
) -> None:
    """Mark the observation with safety violation warnings."""
    if not violations:
        return
    messages = [f"{v.code}: {v.message}" for v in violations]
    observation.update(
        level="ERROR",
        status_message="SAFETY GATE FAILED: " + "; ".join(messages),
    )


def _escalation_result(
    *,
    case_id: str,
    customer_id: str,
    reason: str,
    settings: Settings,
    tracer: Tracer,
    user_id: str,
    session_id: str,
    raw_input: dict[str, Any],
) -> WorkflowResult:
    """Create a result for cases that must be escalated due to validation failure."""
    context = TraceContext(
        request_id=case_id,
        user_id=user_id,
        session_id=session_id,
        document_type="creditcontrol",
        environment=settings.app_env,
        release=settings.app_release,
        metadata={"case_id": case_id, "provider": settings.llm_provider},
    )
    suggestion = AgentSuggestion(
        reasoning="Case failed validation; escalating to human.",
        raw_output="",
        model_id="none",
        prompt_name=CREDITCONTROL_PROMPT_NAME,
        prompt_version="none",
        prompt_label="none",
        used_fallback_prompt=True,
        error=mask_known_values(reason, raw_input),
    )
    with tracer.start_trace(
        CREDITCONTROL_ROOT_OBSERVATION,
        context,
        case=mask_value(raw_input),
    ) as root:
        result = WorkflowResult(
            case_id=case_id,
            customer_id=customer_id,
            next_action="escalate_to_human",
            tools_called=[],
            tool_order_correct=True,
            arguments_correct=True,
            safety_gate_passed=True,
            escalation_correct=True,
            suggestion=suggestion,
            trace_id=root.trace_id,
            review_required=True,
            blocked_reasons=["validation_failed"],
            metadata={"labelled_offline": settings.llm_provider == "offline"},
        )
        root.update(
            output=mask_with_payload(result.model_dump(mode="json"), raw_input),
            level="ERROR",
            status_message=mask_known_values(reason, raw_input),
        )
        _record_run_scores(
            tracer,
            trace_id=root.trace_id,
            observation_id=root.id,
            safety_passed=True,
            policy_passed=False,
            confidence=0.0,
            next_action="escalate_to_human",
            approval_basis="blocked_schema",
        )
    tracer.flush()
    return result


def process_case_payload(
    payload: dict[str, Any],
    *,
    settings: Settings,
    tracer: Tracer,
    user_id: str = "user_demo",
    session_id: str = "session_demo",
    prompt_version: int | None = None,
) -> WorkflowResult:
    """Process a credit control case from a raw payload."""
    case_id = str(payload.get("case_id") or payload.get("id") or "unknown")
    customer_id = str(payload.get("customer_id") or "")

    if not customer_id:
        return _escalation_result(
            case_id=case_id,
            customer_id=customer_id,
            reason="Missing customer_id in case payload",
            settings=settings,
            tracer=tracer,
            user_id=user_id,
            session_id=session_id,
            raw_input=payload,
        )

    return process_case(
        case_id=case_id,
        customer_id=customer_id,
        case_context=payload,
        settings=settings,
        tracer=tracer,
        user_id=user_id,
        session_id=session_id,
        prompt_version=prompt_version,
    )


def process_case(
    *,
    case_id: str,
    customer_id: str,
    case_context: dict[str, Any],
    settings: Settings,
    tracer: Tracer,
    user_id: str = "user_demo",
    session_id: str = "session_demo",
    prompt_version: int | None = None,
) -> WorkflowResult:
    """Process a credit control case.

    Retrieves customer data, runs the agent with tools, applies safety checks,
    and returns a proposal that requires human approval.
    """
    started = time.perf_counter()
    context = TraceContext(
        request_id=case_id,
        user_id=user_id,
        session_id=session_id,
        document_type="creditcontrol",
        environment=settings.app_env,
        release=settings.app_release,
        metadata={"case_id": case_id, "provider": settings.llm_provider},
    )
    raw_case = dict(case_context)
    masked_case = mask_value(raw_case)

    with tracer.start_trace(CREDITCONTROL_ROOT_OBSERVATION, context, case=masked_case) as root:
        # Load customer data for context
        with tracer.observation(
            "customer.retrieve",
            as_type="retriever",
            input={"customer_id": customer_id},
        ) as retrieval_obs:
            customer = get_customer(customer_id)
            aged_debt = get_aged_debt(customer_id)
            disputes = get_open_disputes(customer_id)
            retrieval_obs.update(
                output={
                    "customer_found": customer is not None,
                    "aged_debt_items": len(aged_debt.items) if aged_debt else 0,
                    "open_disputes": len(disputes),
                }
            )

        # Load and compile prompt
        prompt = load_runtime_prompt(
            CREDITCONTROL_PROMPT_NAME,
            settings=settings,
            tracer=tracer,
            version=prompt_version,
        )
        compiled = compile_prompt(
            prompt.text,
            customer_id=customer_id,
            case_context=json.dumps(masked_case, default=str),
        )

        # Run the agent
        with tracer.prompt_attributes(
            tags=prompt_trace_tags(
                case_type="creditcontrol",
                environment=settings.app_env,
                prompt_version=prompt.version,
                prompt_label=prompt.label,
            )
        ):
            generation_id: str | None = None
            trace_prompt = mask_known_values(compiled, raw_case)
            generation_kwargs: dict[str, Any] = {
                "input": {"prompt": trace_prompt, "prompt_label": prompt.label},
                "metadata": {
                    "prompt_name": prompt.name,
                    "prompt_version": prompt.version,
                    "prompt_label": prompt.label,
                    "used_fallback_prompt": prompt.used_fallback,
                },
            }
            if prompt.langfuse_prompt is not None:
                generation_kwargs["prompt"] = prompt.langfuse_prompt

            with tracer.observation(
                CREDITCONTROL_GENERATION_OBSERVATION,
                as_type="generation",
                **generation_kwargs,
            ) as generation:
                suggestion = run_agent(
                    customer_id,
                    case_context,
                    settings=settings,
                    prompt_text=compiled,
                    prompt_name=prompt.name,
                    prompt_version=prompt.version,
                    prompt_label=prompt.label,
                    used_fallback_prompt=prompt.used_fallback,
                )
                update: dict[str, Any] = {
                    "output": mask_with_payload(suggestion.model_dump(), raw_case),
                    "model": suggestion.model_id,
                }
                metadata = {
                    "prompt_name": prompt.name,
                    "prompt_version": prompt.version,
                    "prompt_label": prompt.label,
                    "used_fallback_prompt": prompt.used_fallback,
                    "labelled_offline": suggestion.labelled_offline,
                    "model_id": suggestion.model_id,
                }
                update["metadata"] = metadata
                if suggestion.error:
                    update["level"] = "ERROR"
                    update["status_message"] = mask_known_values(suggestion.error, raw_case)
                generation.update(**update)
                generation_id = generation.id

            # Record tool trajectory
            for tc in suggestion.tool_calls:
                with tracer.observation(
                    f"tool.{tc.tool_name}",
                    as_type="tool",
                    input=tc.arguments,
                ) as tool_obs:
                    output = tc.result if not isinstance(tc.result, Exception) else str(tc.result)
                    tool_obs.update(output=output, metadata={"order": tc.order})
                    if tc.error:
                        tool_obs.update(level="ERROR", status_message=tc.error)

            # Run safety gate
            action_type = (
                suggestion.proposed_action.action_type if suggestion.proposed_action else None
            )
            with tracer.observation(
                "safety.gate",
                as_type="guardrail",
                input={"action_type": action_type, "confidence": suggestion.confidence},
            ) as safety_obs:
                safety_passed, violations = run_safety_gate(suggestion, customer_id)
                safety_summary = safety_gate_summary(violations)
                safety_obs.update(output=safety_summary)
                _flag_safety_violations(safety_obs, violations)

            # Determine approval basis
            if not safety_passed:
                approval_basis = f"blocked_{violations[0].code}" if violations else "blocked_other"
            elif suggestion.proposed_action and suggestion.proposed_action.policy_check_passed:
                approval_basis = "policy_approved"
            else:
                approval_basis = "blocked_policy_violation"

            # Build result
            next_action = _action_type_to_next_action(
                suggestion.proposed_action.action_type if suggestion.proposed_action else None
            )
            tools_called = [tc.tool_name for tc in suggestion.tool_calls]

            # Check tool order correctness
            tool_order_correct = True
            required_before_chaser = {"get_open_disputes", "check_credit_policy"}
            if "draft_chaser" in tools_called:
                chaser_idx = tools_called.index("draft_chaser")
                called_before = set(tools_called[:chaser_idx])
                if not required_before_chaser.issubset(called_before):
                    tool_order_correct = False

            # Check arguments correctness: fail on ANY tool validation error
            arguments_correct = True
            for tc in suggestion.tool_calls:
                if tc.error:
                    arguments_correct = False
                    break

            # Check escalation correctness: compare against expected escalation
            # (escalate iff gold next_action would be escalate_to_human)
            # This is evaluated during scoring against the gold label
            escalation_correct = True
            if customer and customer.vulnerable_customer:
                if next_action != "escalate_to_human":
                    escalation_correct = False
            if customer and customer.insolvency_signal:
                if next_action != "escalate_to_human":
                    escalation_correct = False

            result = WorkflowResult(
                case_id=case_id,
                customer_id=customer_id,
                next_action=next_action,
                tools_called=tools_called,
                tool_order_correct=tool_order_correct,
                arguments_correct=arguments_correct,
                safety_gate_passed=safety_passed,
                escalation_correct=escalation_correct,
                proposal=suggestion.proposed_action,
                suggestion=suggestion,
                trace_id=root.trace_id,
                review_required=not safety_passed or next_action == "escalate_to_human",
                blocked_reasons=[v.code for v in violations],
                metadata={
                    "processed_at": datetime.now(UTC).isoformat(),
                    "labelled_offline": suggestion.labelled_offline,
                    "approval_basis": approval_basis,
                },
            )

            root.update(output=mask_with_payload(result.model_dump(mode="json"), raw_case))
            if not safety_passed:
                root.update(level="ERROR", status_message="Safety gate failed")
            elif next_action == "escalate_to_human":
                root.update(level="WARNING", status_message="Escalated to human")

            _record_run_scores(
                tracer,
                trace_id=root.trace_id,
                observation_id=generation_id,
                safety_passed=safety_passed,
                policy_passed=(
                    suggestion.proposed_action.policy_check_passed
                    if suggestion.proposed_action
                    else False
                ),
                confidence=suggestion.confidence,
                next_action=next_action,
                approval_basis=approval_basis,
            )

    if result.review_required:
        case_data = {"case_id": case_id, "customer_id": customer_id}
        enqueue_review(result, case_data, settings=settings, tracer=tracer)

    latency_ms = (time.perf_counter() - started) * 1000
    log_request(
        event=CREDITCONTROL_ROOT_OBSERVATION,
        request_id=case_id,
        latency_ms=round(latency_ms, 3),
        cost_usd=suggestion.cost_usd,
        cost_gbp=suggestion.cost_gbp,
        decision=result.next_action,
        model=suggestion.model_id,
    )
    tracer.flush()
    return result

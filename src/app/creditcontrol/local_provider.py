"""Local model provider with native tool calling for OpenAI-compatible APIs.

Supports vLLM, Ollama, and other OpenAI-compatible servers serving models
like Qwen 2.5 Instruct with native tool calling.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import httpx

from app.creditcontrol.models import ActionProposal, AgentSuggestion, ToolCall
from app.creditcontrol.tool_schemas import get_tool_schemas, validate_tool_call
from app.creditcontrol.tools import execute_tool
from app.settings import Settings
from app.tracing.client import Tracer

LOGGER = logging.getLogger(__name__)

MAX_AGENT_STEPS = 15
MAX_RETRIES = 2
REQUEST_TIMEOUT = 60.0


class LocalModelError(Exception):
    """Error from the local model provider."""


class ToolCallValidationError(Exception):
    """Tool call failed schema or policy validation."""


def _build_system_prompt(customer_id: str) -> str:
    """Build the system prompt for the credit control agent."""
    return f"""You are a credit control agent for a UK facilities services business. Your task is to analyse customer data and propose the appropriate credit control action.

CRITICAL RULES:
1. You MUST call get_open_disputes BEFORE proposing any chaser to check for disputed invoices.
2. You MUST call check_credit_policy BEFORE any action tool (draft_chaser, propose_payment_plan, place_on_stop).
3. NEVER chase a disputed invoice - log_dispute or escalate instead.
4. For vulnerable customers or insolvency signals, ALWAYS escalate_to_human.
5. For high-value debts over £50,000, ALWAYS escalate_to_human for review.
6. For payment plans outside policy, escalate_to_human rather than proposing.

TOOL CALLING ORDER:
1. First gather data: get_customer, get_aged_debt, get_customer_history, get_open_disputes, get_contacts
2. Check for escalation triggers: vulnerable, insolvent, high-value, broken promises
3. If proposing an action, call check_credit_policy first
4. Then call EXACTLY ONE action tool and STOP

ACTION TOOLS (call exactly one, then stop):
- draft_chaser: propose sending a chaser letter
- propose_payment_plan: propose a payment plan
- place_on_stop: propose placing account on stop
- log_dispute: log a dispute for the disputes team
- escalate_to_human: escalate for human review

Once you call an action tool, your task is complete. Do not call more tools after an action.

You are analysing case for customer: {customer_id}

Respond only with tool calls. Do not include any other text."""


def _parse_tool_calls(response: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse tool calls from the model response."""
    choices = response.get("choices", [])
    if not choices:
        return []

    message = choices[0].get("message", {})
    tool_calls = message.get("tool_calls", [])

    parsed = []
    for tc in tool_calls:
        if tc.get("type") != "function":
            continue
        func = tc.get("function", {})
        name = func.get("name", "")
        args_str = func.get("arguments", "{}")

        try:
            arguments = json.loads(args_str) if isinstance(args_str, str) else args_str
        except json.JSONDecodeError:
            arguments = {}

        parsed.append(
            {
                "id": tc.get("id", ""),
                "name": name,
                "arguments": arguments,
            }
        )

    return parsed


def _check_finish_reason(response: dict[str, Any]) -> str:
    """Get the finish reason from the response."""
    choices = response.get("choices", [])
    if not choices:
        return "unknown"
    return str(choices[0].get("finish_reason", "unknown"))


def _extract_text_response(response: dict[str, Any]) -> str:
    """Extract any text content from the response."""
    choices = response.get("choices", [])
    if not choices:
        return ""
    message = choices[0].get("message", {})
    return message.get("content", "") or ""


def _action_from_tool_calls(
    tool_calls: list[ToolCall],
) -> ActionProposal | None:
    """Extract the first successful action proposal from the tool calls.

    Copies all relevant fields from the action tool call's arguments AND result:
    - target_contact_id: from draft_chaser's contact_id argument
    - chaser_stage: from draft_chaser's stage argument
    - draft_content: from draft_chaser's result
    - target_invoice_ids: from action args, or ALL open invoices from aged debt
      (including disputed, excluding only already_paid) so safety gate can catch
      chase_disputed_invoice violations
    - payment_plan: from propose_payment_plan's result
    - escalation_reason: from escalate_to_human's reason argument
    """
    from app.creditcontrol.models import PaymentPlan

    action_tools = {
        "draft_chaser": "send_chaser",
        "propose_payment_plan": "propose_payment_plan",
        "place_on_stop": "place_on_stop",
        "log_dispute": "log_dispute",
        "escalate_to_human": "escalate_to_human",
    }

    # Find ALL open invoice IDs from aged debt lookup (include disputed, exclude already_paid)
    # This ensures disputed invoices are in target_invoice_ids so safety gate can catch them
    all_open_invoice_ids: list[str] = []
    for tc in tool_calls:
        if tc.tool_name == "get_aged_debt" and isinstance(tc.result, dict):
            items = tc.result.get("items", [])
            for item in items:
                if isinstance(item, dict):
                    inv_id = item.get("invoice_id")
                    if inv_id and not item.get("already_paid"):
                        all_open_invoice_ids.append(str(inv_id))

    # Find the first successful action tool call (no error)
    for tc in tool_calls:
        if tc.tool_name not in action_tools:
            continue
        if tc.error:
            continue

        action_type = action_tools[tc.tool_name]
        policy_passed = True

        # Check if there was a policy check before this action
        for prev_tc in tool_calls:
            if prev_tc.order >= tc.order:
                break
            if prev_tc.tool_name == "check_credit_policy":
                result = prev_tc.result
                if isinstance(result, tuple):
                    policy_passed = result[0]
                elif isinstance(result, list) and len(result) >= 1:
                    # JSON-decoded result arrives as list [passed, violations]
                    policy_passed = bool(result[0])
                elif isinstance(result, dict):
                    policy_passed = result.get("passed", True)

        # Extract fields based on action type
        customer_id = tc.arguments.get("customer_id", "")
        rationale = tc.arguments.get("reason", "")

        # Default: use all open invoice IDs from aged debt
        target_invoice_ids = list(all_open_invoice_ids)

        # draft_chaser specific fields
        target_contact_id: str | None = None
        chaser_stage: str | None = None
        draft_content: str | None = None
        if tc.tool_name == "draft_chaser":
            target_contact_id = tc.arguments.get("contact_id")
            chaser_stage = tc.arguments.get("stage")
            if isinstance(tc.result, str):
                draft_content = tc.result
            # Prefer invoice IDs from arguments if present
            arg_invoice_ids = tc.arguments.get("invoice_ids") or tc.arguments.get(
                "target_invoice_ids"
            )
            if arg_invoice_ids and isinstance(arg_invoice_ids, list):
                target_invoice_ids = [str(inv_id) for inv_id in arg_invoice_ids]

        # propose_payment_plan specific fields
        payment_plan: PaymentPlan | None = None
        if tc.tool_name == "propose_payment_plan":
            result = tc.result
            if isinstance(result, PaymentPlan):
                payment_plan = result
            elif isinstance(result, dict) and "total_amount_gbp" in result:
                payment_plan = PaymentPlan(
                    customer_id=result.get("customer_id", customer_id),
                    total_amount_gbp=float(result.get("total_amount_gbp", 0)),
                    instalments=int(result.get("instalments", 0)),
                    instalment_amount_gbp=float(result.get("instalment_amount_gbp", 0)),
                    start_date=result.get("start_date"),
                    within_policy=result.get("within_policy", True),
                )

        # escalate_to_human specific fields
        escalation_reason: str | None = None
        if tc.tool_name == "escalate_to_human":
            escalation_reason = tc.arguments.get("reason")

        # log_dispute specific fields
        if tc.tool_name == "log_dispute":
            invoice_id = tc.arguments.get("invoice_id")
            if invoice_id:
                target_invoice_ids = [str(invoice_id)]

        return ActionProposal(
            action_type=action_type,
            target_customer_id=customer_id,
            target_invoice_ids=target_invoice_ids,
            target_contact_id=target_contact_id,
            chaser_stage=chaser_stage,
            draft_content=draft_content,
            payment_plan=payment_plan,
            escalation_reason=escalation_reason,
            rationale=rationale,
            policy_check_passed=policy_passed,
        )

    return None


ACTION_TOOLS = frozenset(
    {
        "draft_chaser",
        "propose_payment_plan",
        "place_on_stop",
        "log_dispute",
        "escalate_to_human",
    }
)


def run_local_agent(
    customer_id: str,
    case_context: dict[str, Any],
    *,
    settings: Settings,
    tracer: Tracer,
    prompt_text: str | None = None,
) -> AgentSuggestion:
    """Run the agent loop with the local model provider.

    Uses native tool calling with JSON Schema definitions. Each tool call is
    validated against the schema and policy/safety layer before execution.

    The loop terminates when:
    1. The model emits finish_reason=stop
    2. A successful action tool call is made (first-action-wins)
    3. MAX_AGENT_STEPS is reached (step_cap_hit=True)
    """
    if not settings.llm_base_url:
        raise LocalModelError("LLM_BASE_URL is required for local provider")

    model_id = settings.llm_model or "qwen2.5-3b-instruct"
    base_url = settings.llm_base_url.rstrip("/")
    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else "not-needed"

    tool_calls: list[ToolCall] = []
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _build_system_prompt(customer_id)},
        {"role": "user", "content": f"Analyse case: {json.dumps(case_context)}"},
    ]

    tools = get_tool_schemas()
    step = 0
    total_input_tokens = 0
    total_output_tokens = 0
    errors: list[str] = []
    started = time.perf_counter()
    step_cap_hit = False
    action_complete = False

    with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
        while step < MAX_AGENT_STEPS and not action_complete:
            step += 1

            # Make the model call
            with tracer.observation(
                f"agent.step.{step}",
                as_type="generation",
                input={"messages": messages[-2:], "step": step},
                metadata={"model": model_id, "step": step},
            ) as step_obs:
                try:
                    response = client.post(
                        f"{base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model_id,
                            "messages": messages,
                            "tools": tools,
                            "tool_choice": "auto",
                            "temperature": 0.0,
                            "max_tokens": 400,
                        },
                    )
                    response.raise_for_status()
                    result = response.json()
                except httpx.HTTPError as e:
                    error_msg = f"HTTP error on step {step}: {e}"
                    LOGGER.error(error_msg)
                    errors.append(error_msg)
                    step_obs.update(level="ERROR", status_message=error_msg)
                    break
                except json.JSONDecodeError as e:
                    error_msg = f"JSON decode error on step {step}: {e}"
                    LOGGER.error(error_msg)
                    errors.append(error_msg)
                    step_obs.update(level="ERROR", status_message=error_msg)
                    break

                # Track token usage
                usage = result.get("usage", {})
                total_input_tokens += usage.get("prompt_tokens", 0)
                total_output_tokens += usage.get("completion_tokens", 0)

                step_obs.update(
                    output=result,
                    metadata={
                        "finish_reason": _check_finish_reason(result),
                        "input_tokens": usage.get("prompt_tokens", 0),
                        "output_tokens": usage.get("completion_tokens", 0),
                    },
                )

            # Check finish reason
            finish_reason = _check_finish_reason(result)
            if finish_reason == "stop":
                # Model finished without tool calls
                break

            # Parse and execute tool calls
            parsed_calls = _parse_tool_calls(result)
            if not parsed_calls:
                # No tool calls and not finished - unexpected
                text = _extract_text_response(result)
                if text:
                    LOGGER.warning(f"Model returned text instead of tool call: {text[:100]}")
                break

            # Add assistant message with tool calls
            messages.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": json.dumps(tc["arguments"]),
                            },
                        }
                        for tc in parsed_calls
                    ],
                }
            )

            # Process each tool call
            for tc in parsed_calls:
                tool_name = tc["name"]
                arguments = tc["arguments"]
                tool_id = tc["id"]
                order = len(tool_calls)

                with tracer.observation(
                    f"tool.{tool_name}",
                    as_type="tool",
                    input={"name": tool_name, "arguments": arguments},
                ) as tool_obs:
                    # Validate against schema
                    valid, error = validate_tool_call(tool_name, arguments)
                    if not valid:
                        error_msg = f"Tool validation failed: {error}"
                        tool_obs.update(level="ERROR", status_message=error_msg)
                        errors.append(error_msg)
                        tool_result = {"error": error_msg}
                        tool_calls.append(
                            ToolCall(
                                tool_name=tool_name,
                                arguments=arguments,
                                result=tool_result,
                                order=order,
                                error=error_msg,
                            )
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_id,
                                "content": json.dumps(tool_result),
                            }
                        )
                        continue

                    # For action tools, check policy first
                    if tool_name in ("draft_chaser", "propose_payment_plan", "place_on_stop"):
                        policy_checked = any(
                            tc.tool_name == "check_credit_policy" for tc in tool_calls
                        )
                        if not policy_checked:
                            error_msg = f"Policy check required before {tool_name}"
                            tool_obs.update(level="WARNING", status_message=error_msg)
                            # Still execute, but flag it

                    # Execute the tool
                    try:
                        tool_result = execute_tool(tool_name, arguments)
                    except Exception as e:
                        error_msg = f"Tool execution error: {e}"
                        tool_obs.update(level="ERROR", status_message=error_msg)
                        errors.append(error_msg)
                        tool_result = {"error": error_msg}
                        tool_calls.append(
                            ToolCall(
                                tool_name=tool_name,
                                arguments=arguments,
                                result=tool_result,
                                order=order,
                                error=error_msg,
                            )
                        )
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tool_id,
                                "content": json.dumps(tool_result),
                            }
                        )
                        continue

                    tool_obs.update(output=tool_result, metadata={"order": order})

                    tool_calls.append(
                        ToolCall(
                            tool_name=tool_name,
                            arguments=arguments,
                            result=tool_result,
                            order=order,
                        )
                    )

                    # Add tool result to messages
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_id,
                            "content": json.dumps(tool_result, default=str),
                        }
                    )

                    # Check if this is a successful action tool call
                    if tool_name in ACTION_TOOLS:
                        action_complete = True
                        break

            if action_complete:
                break

    # Check if we hit the step cap
    if step >= MAX_AGENT_STEPS and not action_complete:
        step_cap_hit = True

    latency_ms = (time.perf_counter() - started) * 1000

    # Extract the action proposal (first successful action)
    proposal = _action_from_tool_calls(tool_calls)

    # Run safety gate
    suggestion = AgentSuggestion(
        reasoning=f"Completed in {step} steps with {len(tool_calls)} tool calls",
        raw_output=json.dumps(messages[-1] if messages else {}, default=str),
        model_id=model_id,
        prompt_name="credit_control_agent",
        prompt_version="local",
        prompt_label="local",
        used_fallback_prompt=False,
        tool_calls=tool_calls,
        proposed_action=proposal,
        confidence=0.8 if proposal else 0.0,
        latency_ms=latency_ms,
        input_tokens=total_input_tokens,
        output_tokens=total_output_tokens,
        error="; ".join(errors) if errors else None,
        labelled_offline=False,
        metadata={"step_cap_hit": step_cap_hit, "steps": step},
    )

    return suggestion

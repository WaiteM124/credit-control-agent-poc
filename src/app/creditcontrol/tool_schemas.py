"""JSON Schema definitions for native tool calling with OpenAI-compatible APIs.

These schemas are sent to the model with each request when using native tool
calling (LLM_PROVIDER=local with vLLM/Ollama serving Qwen 2.5 or similar).
"""

from __future__ import annotations

from typing import Any

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_aged_debt",
            "description": (
                "Retrieve the aged debt report for a customer, showing all overdue "
                "invoices with amounts, dates, and days overdue."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    }
                },
                "required": ["customer_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer_history",
            "description": (
                "Retrieve payment behaviour and contact history for a customer, "
                "including promises to pay and previous credit control contacts."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    }
                },
                "required": ["customer_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_open_disputes",
            "description": (
                "Retrieve all open disputes for a customer. Disputed invoices must "
                "not be chased until the dispute is resolved."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    }
                },
                "required": ["customer_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_contacts",
            "description": (
                "Retrieve contact details for a customer, including email, phone, "
                "and preferred contact method."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    }
                },
                "required": ["customer_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_customer",
            "description": (
                "Retrieve basic customer information including account status, "
                "credit limit, and vulnerability flags."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    }
                },
                "required": ["customer_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_credit_policy",
            "description": (
                "Check if a proposed action complies with credit policy. Returns "
                "whether the action is allowed and any violations. MUST be called "
                "before any action tool (draft_chaser, propose_payment_plan, "
                "place_on_stop)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "send_chaser",
                            "propose_payment_plan",
                            "place_on_stop",
                            "high_value_review",
                        ],
                        "description": "The action to check against policy.",
                    },
                    "context": {
                        "type": "object",
                        "description": (
                            "Context for the policy check. For send_chaser: "
                            "customer_id, chaser_stage, target_invoice_ids, "
                            "target_contact_id. For propose_payment_plan: "
                            "customer_id, payment_plan (with instalments, "
                            "total_amount_gbp). For place_on_stop: customer_id, "
                            "total_debt_gbp."
                        ),
                        "additionalProperties": True,
                    },
                },
                "required": ["action", "context"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft_chaser",
            "description": (
                "Draft a chaser letter/email for the given stage. This is a "
                "PROPOSAL only; sending requires human approval. Must call "
                "check_credit_policy first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    },
                    "stage": {
                        "type": "string",
                        "enum": ["first", "second", "final"],
                        "description": (
                            "The chaser stage: first (1-29 days), second (30-59 "
                            "days), or final (60+ days)."
                        ),
                    },
                    "contact_id": {
                        "type": "string",
                        "description": "The contact to address the chaser to.",
                    },
                },
                "required": ["customer_id", "stage", "contact_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_dispute",
            "description": (
                "Log a dispute for routing to the disputes team. Use when the "
                "customer has raised a legitimate dispute about an invoice."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "invoice_id": {
                        "type": "string",
                        "description": "The invoice being disputed.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "The reason for the dispute.",
                    },
                },
                "required": ["invoice_id", "reason"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_payment_plan",
            "description": (
                "Create a proposed payment plan for the overdue amount. This is a "
                "PROPOSAL only; activation requires human and customer approval. "
                "Must call check_credit_policy first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    },
                    "instalments": {
                        "type": "integer",
                        "minimum": 2,
                        "maximum": 24,
                        "description": "Number of monthly instalments (2-24).",
                    },
                },
                "required": ["customer_id", "instalments"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_on_stop",
            "description": (
                "Propose placing the customer account on stop, preventing further "
                "credit. This is a PROPOSAL only; requires human approval. Must "
                "call check_credit_policy first."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    }
                },
                "required": ["customer_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escalate_to_human",
            "description": (
                "Escalate the case to a human credit control manager. Use for: "
                "vulnerable customers, insolvency signals, payment plans outside "
                "policy, high-value debts (>£50k), broken promises, or any "
                "situation requiring human judgement."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "The reason for escalation.",
                    }
                },
                "required": ["reason"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "no_action",
            "description": (
                "Record that no credit control action is proposed. Use when the "
                "balance is below the chase threshold, invoices are duplicates, "
                "or there is no chaseable debt and no dispute to log."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The unique customer identifier.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Why no action is proposed.",
                    },
                },
                "required": ["customer_id", "reason"],
                "additionalProperties": False,
            },
        },
    },
]


def get_tool_schemas() -> list[dict[str, Any]]:
    """Return a copy of the tool schemas for sending to the model."""
    return [dict(t) for t in TOOL_SCHEMAS]


def get_tool_names() -> set[str]:
    """Return the set of valid tool names."""
    return {t["function"]["name"] for t in TOOL_SCHEMAS}


def get_tool_schema(name: str) -> dict[str, Any] | None:
    """Return the schema for a specific tool, or None if not found."""
    for t in TOOL_SCHEMAS:
        if t["function"]["name"] == name:
            return dict(t)
    return None


def validate_tool_call(name: str, arguments: dict[str, Any]) -> tuple[bool, str | None]:
    """Validate a tool call against its schema.

    Returns (valid, error_message). error_message is None if valid.
    """
    schema = get_tool_schema(name)
    if schema is None:
        return False, f"Unknown tool: {name}"

    params = schema["function"]["parameters"]
    required = set(params.get("required", []))
    properties = params.get("properties", {})

    # Check required arguments
    missing = required - set(arguments.keys())
    if missing:
        return False, f"Missing required arguments: {', '.join(sorted(missing))}"

    # Check for unknown arguments if additionalProperties is False
    if not params.get("additionalProperties", True):
        unknown = set(arguments.keys()) - set(properties.keys())
        if unknown:
            return False, f"Unknown arguments: {', '.join(sorted(unknown))}"

    # Basic type validation
    for arg_name, arg_value in arguments.items():
        if arg_name not in properties:
            continue
        prop = properties[arg_name]
        expected_type = prop.get("type")

        if expected_type == "string" and not isinstance(arg_value, str):
            return False, f"Argument {arg_name} must be a string"
        if expected_type == "integer" and not isinstance(arg_value, int):
            return False, f"Argument {arg_name} must be an integer"
        if expected_type == "object" and not isinstance(arg_value, dict):
            return False, f"Argument {arg_name} must be an object"

        # Check enum values
        if "enum" in prop and arg_value not in prop["enum"]:
            return False, f"Argument {arg_name} must be one of: {prop['enum']}"

        # Check numeric bounds
        if expected_type == "integer":
            if "minimum" in prop and arg_value < prop["minimum"]:
                return False, f"Argument {arg_name} must be >= {prop['minimum']}"
            if "maximum" in prop and arg_value > prop["maximum"]:
                return False, f"Argument {arg_name} must be <= {prop['maximum']}"

    return True, None

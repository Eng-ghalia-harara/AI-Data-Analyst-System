
"""Tool schemas and parsing of the model's function call."""
from __future__ import annotations

import json
from typing import Any

import pandas as pd

from errors import ToolCallError
from llm import ask_llm_with_tools
from prompts import SYSTEM_PROMPT, build_agent_prompt


# Purpose: Describe the allowed structure of a filter for the LLM tool schema.
def _filter_schema() -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "column": {"type": "string", "description": "Exact dataset column name."},
                "operator": {
                    "type": "string",
                    "enum": ["==", "!=", ">", ">=", "<", "<=", "in", "contains", "between"],
                },
                "value": {
                    "description": "Value to compare; use a list for 'in' and a two-value list for 'between'.",
                    "oneOf": [
                        {"type": "string"}, {"type": "number"}, {"type": "integer"},
                        {"type": "boolean"}, {"type": "array", "items": {}},
                    ],
                },
            },
            "required": ["column", "operator", "value"],
            "additionalProperties": False,
        },
    }


# Purpose: Build a consistent function-tool definition for the provider API.
def _function_tool(name: str, description: str, properties: dict, required: list[str]):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


FILTERS = _filter_schema()
OPERATIONS = {"type": "string", "enum": ["sum", "mean", "min", "max", "median", "count", "nunique"]}

TOOLS = [
    _function_tool(
        "count_rows", "Count dataset rows, optionally after filters.",
        {"filters": FILTERS}, [],
    ),
    _function_tool(
        "filter_rows", "Return rows that match one or more conditions.",
        {"filters": FILTERS, "columns": {"type": "array", "items": {"type": "string"}},
         "limit": {"type": "integer", "minimum": 1, "maximum": 100}},
        ["filters"],
    ),
    _function_tool(
        "aggregate", "Calculate one statistic for one column.",
        {"column": {"type": "string"}, "operation": OPERATIONS, "filters": FILTERS},
        ["column", "operation"],
    ),
    _function_tool(
        "group_aggregate", "Compare an aggregation across values of a grouping column.",
        {"group_by": {"type": "string"}, "column": {"type": "string"},
         "operation": OPERATIONS, "filters": FILTERS,
         "sort": {"type": "string", "enum": ["asc", "desc"]}},
        ["group_by", "column", "operation"],
    ),
    _function_tool(
        "top_n", "Rank groups by an aggregate metric; default to n=5 if the user omits N.",
        {"group_by": {"type": "string"}, "metric_column": {"type": "string"},
         "operation": OPERATIONS, "n": {"type": "integer", "minimum": 1, "maximum": 50},
         "order": {"type": "string", "enum": ["asc", "desc"]}, "filters": FILTERS},
        ["group_by", "metric_column", "operation", "n", "order"],
    ),
    _function_tool(
        "ask_clarification", "Ask when an important detail is ambiguous; do not guess.",
        {"question": {"type": "string"},
         "options": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 4}},
        ["question", "options"],
    ),
    _function_tool(
        "unsupported_request", "Explain why a request cannot be answered using this dataset and approved tools.",
        {"reason": {"type": "string"}}, ["reason"],
    ),
]

ALLOWED_DECISION_TOOLS = {
    "count_rows", "filter_rows", "aggregate", "group_aggregate", "top_n",
    "ask_clarification", "unsupported_request",
}


# Purpose: Ask Groq to choose one approved tool and parse its arguments.
def get_tool_decision(
    question: str,
    df: pd.DataFrame,
    feedback: str | None = None,
    conversation_history: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Return one validated-shape (tool_name, arguments) pair from Groq."""
    response = ask_llm_with_tools(
        SYSTEM_PROMPT,
        build_agent_prompt(
            question,
            df,
            feedback=feedback,
            conversation_history=conversation_history,
        ),
        TOOLS,
    )
    message = response.choices[0].message
    calls = message.tool_calls or []

    if len(calls) != 1:
        raise ToolCallError("The model must return exactly one tool call.")

    call = calls[0]
    name = call.function.name
    if name not in ALLOWED_DECISION_TOOLS:
        raise ToolCallError(f"The model selected an unapproved tool: {name!r}.")

    try:
        arguments = json.loads(call.function.arguments or "{}")
    except (json.JSONDecodeError, TypeError) as exc:
        raise ToolCallError("The model returned invalid JSON for tool arguments.") from exc

    if not isinstance(arguments, dict):
        raise ToolCallError("Tool arguments must be a JSON object.")
    return name, arguments

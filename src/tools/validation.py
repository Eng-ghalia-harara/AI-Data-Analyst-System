
"""Validate every LLM-proposed action before any Pandas operation runs."""
from __future__ import annotations

from typing import Any

import pandas as pd

from src.common.errors import ToolValidationError
from src.common.helpers import (
    AGGREGATION_OPERATIONS,
    FILTER_OPERATORS,
    MAX_FILTERS,
    MAX_QUESTION_LENGTH,
    MAX_ROWS_TO_DISPLAY,
    MAX_TOP_N,
)
from src.tools.analysis_tools import NUMERIC_OPERATIONS, TOOL_REGISTRY

TOOL_ARGUMENTS = {
    "count_rows": (set(), {"filters"}),
    "filter_rows": ({"filters"}, {"columns", "limit"}),
    "aggregate": ({"column", "operation"}, {"filters"}),
    "group_aggregate": ({"group_by", "column", "operation"}, {"filters", "sort"}),
    "top_n": ({"group_by", "metric_column", "operation", "n", "order"}, {"filters"}),
}


# Purpose: Check that the user supplied a non-empty question within the length limit.
def validate_question(question: str) -> str:
    if not isinstance(question, str) or not question.strip():
        raise ToolValidationError("Please enter a question.")
    question = question.strip()
    if len(question) > MAX_QUESTION_LENGTH:
        raise ToolValidationError(f"The question must be {MAX_QUESTION_LENGTH} characters or fewer.")
    return question


# Purpose: Resolve a column name safely, allowing a unique case-insensitive match.
def _normalise_column(df: pd.DataFrame, value: Any, label: str = "column") -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolValidationError(f"'{label}' must be a column name.")
    value = value.strip()
    if value in df.columns:
        return value
    matches = [str(col) for col in df.columns if str(col).casefold() == value.casefold()]
    if len(matches) == 1:
        return matches[0]
    available = ", ".join(map(str, df.columns))
    raise ToolValidationError(f"Unknown {label} '{value}'. Available columns: {available}.")


# Purpose: Convert a filter value to a type compatible with its column.
def _cast_filter_value(series: pd.Series, operator: str, value: Any, column: str):
    values = value if operator in {"in", "between"} else [value]

    if operator == "in" and (not isinstance(value, list) or not value or len(value) > 100):
        raise ToolValidationError("The 'in' operator needs a list containing 1 to 100 values.")
    if operator == "between" and (not isinstance(value, list) or len(value) != 2):
        raise ToolValidationError("The 'between' operator needs exactly two values.")
    if operator == "contains" and not isinstance(value, str):
        raise ToolValidationError("The 'contains' operator requires a text value.")

    if operator in {">", ">=", "<", "<=", "between"} and not (
        pd.api.types.is_numeric_dtype(series) or pd.api.types.is_datetime64_any_dtype(series)
    ):
        raise ToolValidationError(
            f"Operator '{operator}' can only be used with numeric or date column '{column}'."
        )
    if operator == "contains" and not (
        pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series)
        or isinstance(series.dtype, pd.CategoricalDtype)
    ):
        raise ToolValidationError(f"The 'contains' operator requires a text column; '{column}' is not text.")

    # Purpose: Convert one filter value and return a clear error if conversion fails.
    def cast_one(item):
        try:
            if pd.api.types.is_bool_dtype(series):
                if isinstance(item, bool):
                    return item
                if isinstance(item, str) and item.casefold() in {"true", "false"}:
                    return item.casefold() == "true"
                raise ValueError
            if pd.api.types.is_numeric_dtype(series):
                number = float(item)
                if pd.api.types.is_integer_dtype(series) and number.is_integer():
                    return int(number)
                return number
            if pd.api.types.is_datetime64_any_dtype(series):
                return pd.to_datetime(item, errors="raise")
            if item is None:
                return None
            return str(item)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ToolValidationError(
                f"Filter value {item!r} cannot be converted for column '{column}'."
            ) from exc

    if operator == "in":
        return [cast_one(item) for item in values]
    if operator == "between":
        return [cast_one(item) for item in values]
    return cast_one(value)


# Purpose: Validate every filter and normalize its column name and value.
def _validate_filters(df: pd.DataFrame, filters: Any) -> list[dict[str, Any]]:
    if filters is None:
        return []
    if not isinstance(filters, list):
        raise ToolValidationError("'filters' must be a list.")
    if len(filters) > MAX_FILTERS:
        raise ToolValidationError(f"Use no more than {MAX_FILTERS} filters per question.")

    cleaned = []
    for item in filters:
        if not isinstance(item, dict):
            raise ToolValidationError("Each filter must be an object.")
        if set(item) != {"column", "operator", "value"}:
            raise ToolValidationError("Each filter must contain exactly: column, operator, value.")
        column = _normalise_column(df, item["column"])
        operator = item["operator"]
        if not isinstance(operator, str) or operator not in FILTER_OPERATORS:
            raise ToolValidationError(f"Unsupported filter operator {operator!r}.")
        value = _cast_filter_value(df[column], operator, item["value"], column)
        cleaned.append({"column": column, "operator": operator, "value": value})
    return cleaned


# Purpose: Check tool names, required arguments, columns, operations, and limits before execution.
def validate_tool_arguments(df: pd.DataFrame, tool_name: str, arguments: Any) -> dict[str, Any]:
    """Check the tool name, argument keys, columns, dtypes, and limits."""
    if not isinstance(tool_name, str) or tool_name not in TOOL_REGISTRY or tool_name not in TOOL_ARGUMENTS:
        raise ToolValidationError(f"Tool '{tool_name}' is not approved.")
    if not isinstance(arguments, dict):
        raise ToolValidationError("Tool arguments must be a JSON object.")

    required, optional = TOOL_ARGUMENTS[tool_name]
    supplied = set(arguments)
    missing = required - supplied
    extra = supplied - required - optional
    if missing:
        raise ToolValidationError(f"Missing required arguments: {', '.join(sorted(missing))}.")
    if extra:
        raise ToolValidationError(f"Unexpected arguments: {', '.join(sorted(extra))}.")

    args = dict(arguments)
    if "filters" in args:
        args["filters"] = _validate_filters(df, args["filters"])

    if tool_name == "count_rows":
        args.setdefault("filters", [])

    if tool_name == "filter_rows":
        if not args["filters"]:
            raise ToolValidationError("'filter_rows' needs at least one filter condition.")
        columns = args.get("columns")
        if columns is not None:
            if not isinstance(columns, list) or not columns:
                raise ToolValidationError("'columns' must be a non-empty list when provided.")
            args["columns"] = [_normalise_column(df, col) for col in columns]
            if len(set(args["columns"])) != len(args["columns"]):
                raise ToolValidationError("'columns' must not contain duplicates.")
        limit = args.get("limit", MAX_ROWS_TO_DISPLAY)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_ROWS_TO_DISPLAY:
            raise ToolValidationError(f"'limit' must be an integer from 1 to {MAX_ROWS_TO_DISPLAY}.")
        args["limit"] = limit

    if tool_name == "aggregate":
        args["column"] = _normalise_column(df, args["column"])
        _validate_operation(df, args["column"], args["operation"])
        args.setdefault("filters", [])

    if tool_name == "group_aggregate":
        args["group_by"] = _normalise_column(df, args["group_by"], "group_by")
        args["column"] = _normalise_column(df, args["column"])
        _validate_operation(df, args["column"], args["operation"])
        args.setdefault("filters", [])
        args.setdefault("sort", "desc")
        if not isinstance(args["sort"], str) or args["sort"] not in {"asc", "desc"}:
            raise ToolValidationError("'sort' must be 'asc' or 'desc'.")

    if tool_name == "top_n":
        args["group_by"] = _normalise_column(df, args["group_by"], "group_by")
        args["metric_column"] = _normalise_column(df, args["metric_column"], "metric_column")
        _validate_operation(df, args["metric_column"], args["operation"])
        if isinstance(args["n"], bool) or not isinstance(args["n"], int) or not 1 <= args["n"] <= MAX_TOP_N:
            raise ToolValidationError(f"'n' must be an integer from 1 to {MAX_TOP_N}.")
        if not isinstance(args["order"], str) or args["order"] not in {"asc", "desc"}:
            raise ToolValidationError("'order' must be 'asc' or 'desc'.")
        args.setdefault("filters", [])

    return args


# Purpose: Ensure an aggregation operation is allowed for the selected column type.
def _validate_operation(df: pd.DataFrame, column: str, operation: Any) -> None:
    if not isinstance(operation, str) or operation not in AGGREGATION_OPERATIONS:
        raise ToolValidationError(
            f"Unsupported operation {operation!r}. Allowed operations: {', '.join(sorted(AGGREGATION_OPERATIONS))}."
        )
    if operation in NUMERIC_OPERATIONS and not pd.api.types.is_numeric_dtype(df[column]):
        raise ToolValidationError(f"Operation '{operation}' requires a numeric column; '{column}' is not numeric.")

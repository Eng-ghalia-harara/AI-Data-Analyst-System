
"""Approved Pandas analysis tools. The LLM never supplies executable code."""
from __future__ import annotations

from typing import Any

import pandas as pd

from src.common.errors import ToolValidationError
from src.common.helpers import AGGREGATION_OPERATIONS, FILTER_OPERATORS

NUMERIC_OPERATIONS = {"sum", "mean", "min", "max", "median"}


# Purpose: Reject a column name that does not exist in the current DataFrame.
def _check_column(df: pd.DataFrame, column: str) -> None:
    if not isinstance(column, str) or column not in df.columns:
        raise ToolValidationError(
            f"Unknown column '{column}'. Available columns: {', '.join(map(str, df.columns))}."
        )


# Purpose: Apply approved filter conditions without evaluating generated code.
def _apply_filters(df: pd.DataFrame, filters: list[dict[str, Any]] | None) -> pd.DataFrame:
    """Apply only the supported filter operators. No eval or query strings."""
    result = df
    for condition in filters or []:
        if not isinstance(condition, dict):
            raise ToolValidationError("Each filter must be an object.")

        column = condition.get("column")
        operator = condition.get("operator")
        value = condition.get("value")
        _check_column(df, column)

        if not isinstance(operator, str) or operator not in FILTER_OPERATORS:
            raise ToolValidationError(f"Unsupported filter operator: {operator!r}.")

        series = result[column]
        try:
            if operator == "==":
                mask = series.eq(value)
            elif operator == "!=":
                mask = series.ne(value)
            elif operator == ">":
                mask = series.gt(value)
            elif operator == ">=":
                mask = series.ge(value)
            elif operator == "<":
                mask = series.lt(value)
            elif operator == "<=":
                mask = series.le(value)
            elif operator == "in":
                if not isinstance(value, list):
                    raise ToolValidationError("The 'in' operator requires a list of values.")
                mask = series.isin(value)
            elif operator == "contains":
                if not isinstance(value, str):
                    raise ToolValidationError("The 'contains' operator requires text.")
                mask = series.astype("string").str.contains(
                    value, case=False, regex=False, na=False
                )
            else:  # between
                if not isinstance(value, list) or len(value) != 2:
                    raise ToolValidationError("The 'between' operator requires two values.")
                mask = series.between(value[0], value[1], inclusive="both")
        except ToolValidationError:
            raise
        except (TypeError, ValueError) as exc:
            raise ToolValidationError(
                f"Filter for column '{column}' is incompatible with its data type."
            ) from exc

        result = result.loc[mask.fillna(False)]

    return result


# Purpose: Calculate one approved statistic on a Pandas Series.
def _aggregate_series(series: pd.Series, operation: str):
    if not isinstance(operation, str) or operation not in AGGREGATION_OPERATIONS:
        raise ToolValidationError(f"Unsupported aggregation operation: {operation!r}.")
    if operation in NUMERIC_OPERATIONS and not pd.api.types.is_numeric_dtype(series):
        raise ToolValidationError(
            f"Operation '{operation}' requires a numeric column; '{series.name}' is not numeric."
        )
    if operation == "sum":
        value = series.sum() if not series.empty else None
    elif operation == "mean":
        value = series.mean() if not series.empty else None
    elif operation == "min":
        value = series.min() if not series.empty else None
    elif operation == "max":
        value = series.max() if not series.empty else None
    elif operation == "median":
        value = series.median() if not series.empty else None
    elif operation == "count":
        value = series.count()
    else:  # nunique
        value = series.nunique(dropna=True)

    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


# Purpose: Count the rows that remain after optional filters.
def count_rows(df: pd.DataFrame, filters: list[dict[str, Any]] | None = None) -> int:
    """Count rows, optionally after applying filters."""
    return int(len(_apply_filters(df, filters)))


# Purpose: Return matching rows and the total number of matches.
def filter_rows(
    df: pd.DataFrame,
    filters: list[dict[str, Any]],
    columns: list[str] | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Return matching rows and the total match count (even when preview is limited)."""
    matched = _apply_filters(df, filters)
    selected_columns = columns if columns else list(df.columns)
    for column in selected_columns:
        _check_column(df, column)
    preview = matched.loc[:, selected_columns].head(limit).copy()
    return {"total_matches": int(len(matched)), "table": preview}


# Purpose: Calculate one statistic for a selected column.
def aggregate(
    df: pd.DataFrame,
    column: str,
    operation: str,
    filters: list[dict[str, Any]] | None = None,
):
    """Calculate one statistic for a column, optionally after filtering."""
    _check_column(df, column)
    filtered = _apply_filters(df, filters)
    return _aggregate_series(filtered[column], operation)


# Purpose: Calculate a statistic separately for each category.
def group_aggregate(
    df: pd.DataFrame,
    group_by: str,
    column: str,
    operation: str,
    filters: list[dict[str, Any]] | None = None,
    sort: str = "desc",
) -> pd.DataFrame:
    """Aggregate a column within each category and sort the result."""
    _check_column(df, group_by)
    _check_column(df, column)
    if not isinstance(sort, str) or sort not in {"asc", "desc"}:
        raise ToolValidationError("'sort' must be 'asc' or 'desc'.")

    filtered = _apply_filters(df, filters)
    if filtered.empty:
        return pd.DataFrame(columns=[group_by, "value"])

    if not isinstance(operation, str) or operation not in AGGREGATION_OPERATIONS:
        raise ToolValidationError(f"Unsupported aggregation operation: {operation!r}.")
    if operation in NUMERIC_OPERATIONS and not pd.api.types.is_numeric_dtype(filtered[column]):
        raise ToolValidationError(f"Operation '{operation}' requires numeric column '{column}'.")

    result = (
        filtered.groupby(group_by, dropna=False, observed=False)[column]
        .agg(operation)
        .reset_index(name="value")
    )
    return result.sort_values("value", ascending=(sort == "asc"), na_position="last").reset_index(drop=True)


# Purpose: Rank categories by a chosen statistic and return the top or bottom N.
def top_n(
    df: pd.DataFrame,
    group_by: str,
    metric_column: str,
    operation: str,
    n: int = 5,
    order: str = "desc",
    filters: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """Rank groups by a calculated metric and return the top or bottom N."""
    _check_column(df, group_by)
    _check_column(df, metric_column)
    if not isinstance(operation, str) or operation not in AGGREGATION_OPERATIONS:
        raise ToolValidationError(f"Unsupported aggregation operation: {operation!r}.")
    if operation in NUMERIC_OPERATIONS and not pd.api.types.is_numeric_dtype(df[metric_column]):
        raise ToolValidationError(f"Operation '{operation}' requires numeric column '{metric_column}'.")
    if not isinstance(order, str) or order not in {"asc", "desc"}:
        raise ToolValidationError("'order' must be 'asc' or 'desc'.")
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 50:
        raise ToolValidationError("'n' must be an integer from 1 to 50.")

    filtered = _apply_filters(df, filters)
    if filtered.empty:
        return pd.DataFrame(columns=[group_by, "value"])

    result = (
        filtered.groupby(group_by, dropna=False, observed=False)[metric_column]
        .agg(operation)
        .reset_index(name="value")
    )
    return result.sort_values("value", ascending=(order == "asc"), na_position="last").head(n).reset_index(drop=True)


TOOL_REGISTRY = {
    "count_rows": count_rows,
    "filter_rows": filter_rows,
    "aggregate": aggregate,
    "group_aggregate": group_aggregate,
    "top_n": top_n,
}


# Purpose: Run only a function that exists in the approved tool registry.
def execute_tool(df: pd.DataFrame, tool_name: str, arguments: dict[str, Any]):
    """Execute one registered function. Call validation.py before this function."""
    function = TOOL_REGISTRY.get(tool_name) if isinstance(tool_name, str) else None
    if function is None:
        raise ToolValidationError(f"Tool '{tool_name}' is not approved.")
    return function(df, **arguments)

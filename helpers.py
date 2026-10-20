"""Shared helper functions. No Streamlit code belongs here."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

FILTER_OPERATORS = {"==", "!=", ">", ">=", "<", "<=", "in", "contains", "between"}
AGGREGATION_OPERATIONS = {"sum", "mean", "min", "max", "median", "count", "nunique"}
MAX_QUESTION_LENGTH = 500
MAX_FILTERS = 10
MAX_ROWS_TO_DISPLAY = 100
MAX_TOP_N = 50


# Purpose: Classify a column as numeric, date, text/category, boolean, or another type.
def semantic_type(series: pd.Series) -> str:
    """Return a simple description of the column's data type."""
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    if isinstance(series.dtype, pd.CategoricalDtype):
        return "categorical"
    if pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series):
        return "text/categorical"
    return "other"


# Purpose: Convert Pandas and NumPy values into values that JSON can serialize.
def json_safe(value: Any) -> Any:
    """Convert common Pandas / NumPy values into JSON-safe Python values."""
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, np.generic):
        value = value.item()
    if not isinstance(value, (dict, list, tuple)):
        try:
            missing = pd.isna(value)
            if isinstance(missing, (bool, np.bool_)) and missing:
                return None
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


# Purpose: Build compact schema metadata for the LLM without sending the full dataset.
def build_dataset_schema(df: pd.DataFrame, sample_size: int = 3) -> dict[str, Any]:
    """Build compact schema metadata; never sends the full dataset to the LLM."""
    columns = []
    for name in df.columns:
        series = df[name]
        samples = [json_safe(value) for value in series.dropna().head(sample_size).tolist()]
        columns.append(
            {
                "name": str(name),
                "dtype": str(series.dtype),
                "semantic_type": semantic_type(series),
                "missing_count": int(series.isna().sum()),
                "sample_values": samples,
            }
        )

    return {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": columns,
    }


# Purpose: Serialize prompt data as readable JSON while handling Pandas values safely.
def json_dumps(value: Any) -> str:
    """Serialize data used in prompts or logs without NumPy type errors."""
    return json.dumps(json_safe(value), ensure_ascii=False, indent=2)


# Purpose: Convert the applied filters into a short human-readable description.
def describe_filters(filters: list[dict[str, Any]] | None) -> str:
    """Create a short, readable description of applied filters."""
    if not filters:
        return "No filters"
    return " AND ".join(
        f"{item['column']} {item['operator']} {item['value']}" for item in filters
    )

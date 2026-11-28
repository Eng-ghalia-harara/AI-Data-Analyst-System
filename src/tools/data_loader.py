
"""Data layer: CSV loading, validation, type inference and schema info.

No Streamlit code here, so everything can be unit-tested with pytest.
"""
from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO, TextIOWrapper

import numpy as np
import pandas as pd

MAX_FILE_SIZE = 100 * 1024 * 1024      # 100 MiB
Max_Missing_Ratio = 0.40             # reject if overall missing > 40%
MIN_ROWS_REJECT = 30
MIN_MEANINGFUL_COLUMNS = 4
MEANINGFUL_COLUMN_MIN_NON_MISSING_RATIO = 0.80
NUMERIC_THRESHOLD = 0.95             # >= 95% of non-null values look numeric
DATE_THRESHOLD = 0.95                # >= 95% of non-null values look like dates

# Text values that mean "missing"
MISSING_TOKENS = ["", " ", "N/A", "n/a", "NA", "NaN", "nan", "null", "NULL", "None", "-"]


@dataclass
class LoadResult:
    df: pd.DataFrame | None = None
    error: str | None = None                      # set => file rejected
    warnings: list[str] = field(default_factory=list)
    conversions: list[str] = field(default_factory=list)   # what we changed

    @property
    def ok(self) -> bool:
        return self.error is None and self.df is not None


# ---------------------------------------------------------------- type inference
def _try_numeric(series: pd.Series) -> pd.Series | None:
    """Return a float Series if >= 95% of non-null values are numeric."""
    non_null = series.dropna()
    if non_null.empty:
        return None
    # remove thousands separators and currency/percent symbols
    cleaned = (
        series.astype("string")
        .str.strip()
        .str.replace(",", "", regex=False)
        .str.replace(r"^[\$€£]|%$", "", regex=True)
    )
    converted = pd.to_numeric(cleaned, errors="coerce")
    ratio = converted.notna().sum() / len(non_null)
    return converted.astype("float64") if ratio >= NUMERIC_THRESHOLD else None


def _try_datetime(series: pd.Series) -> pd.Series | None:
    """Return a datetime Series if >= 95% of non-null values parse as dates."""
    non_null = series.dropna()
    if non_null.empty:
        return None
    sample = non_null.astype(str).str.strip()
    # Avoid treating short plain numbers like "12" as dates:
    # a date string should contain a date separator.
    if not sample.str.contains(r"[-/.]|\s[A-Za-z]{3,}|[A-Za-z]{3,}\s", regex=True).mean() >= DATE_THRESHOLD:
        return None
    converted = pd.to_datetime(series, errors="coerce")
    ratio = converted.notna().sum() / len(non_null)
    return converted if ratio >= DATE_THRESHOLD else None


def infer_and_convert_types(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Convert text columns to float / datetime when safe. Returns (df, log)."""
    df = df.copy()
    log: list[str] = []
    for col in df.columns:
        if not (pd.api.types.is_object_dtype(df[col]) or pd.api.types.is_string_dtype(df[col])):
            continue
        numeric = _try_numeric(df[col])
        if numeric is not None:
            df[col] = numeric
            log.append(f"'{col}': text -> float")
            continue
        dates = _try_datetime(df[col])
        if dates is not None:
            df[col] = dates
            log.append(f"'{col}': text -> datetime")
    return df, log


# ---------------------------------------------------------------- schema
def build_schema(df: pd.DataFrame) -> pd.DataFrame:
    """Schema table with missing count and missing percentage."""
    missing = df.isna().sum()
    return pd.DataFrame(
        {
            "Column": df.columns.astype(str),
            "Data type": [str(t) for t in df.dtypes],
            "Missing values": missing.astype(int).values,
            "Missing %": (missing / len(df) * 100).round(1).values,
        }
    )


def quality_summary(df: pd.DataFrame) -> dict:
    return {
        "missing_cells": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()),
    }


def _meaningful_columns(df: pd.DataFrame) -> list[str]:
    """Return columns with >=80% present values and at least two distinct values."""
    return [
        str(column)
        for column in df.columns
        if df[column].notna().mean() >= MEANINGFUL_COLUMN_MIN_NON_MISSING_RATIO
        and df[column].nunique(dropna=True) >= 2
    ]


# ---------------------------------------------------------------- main entry
def load_csv(file_bytes: bytes) -> LoadResult:
    """Validate and load CSV bytes. Never raises; errors go in result.error."""
    result = LoadResult()

    if len(file_bytes) == 0:
        result.error = "The uploaded file is empty."
        return result
    if len(file_bytes) > MAX_FILE_SIZE:
        result.error = "This file exceeds the 100 MB upload limit."
        return result

    try:
        with TextIOWrapper(BytesIO(file_bytes), encoding="utf-8-sig", newline="") as header_stream:
            raw_header = next(csv.reader(header_stream))
    except UnicodeDecodeError:
        result.error = "Could not read the encoding. Save the file as UTF-8 CSV."
        return result
    except (csv.Error, StopIteration):
        result.error = "No readable CSV data was found in this file."
        return result

    raw_header = [name.strip() for name in raw_header]
    if not raw_header or any(not name for name in raw_header):
        result.error = "One or more column names are blank. Please review the header."
        return result

    duplicate_headers = sorted(
        name for name, count in Counter(raw_header).items() if count > 1
    )
    if duplicate_headers:
        result.error = "Duplicate column names detected: " + ", ".join(duplicate_headers)
        return result

    try:
        # utf-8-sig removes the BOM that Excel adds (it caused '\ufeffOrder_ID')
        df = pd.read_csv(
            BytesIO(file_bytes),
            encoding="utf-8-sig",
            na_values=MISSING_TOKENS,
            keep_default_na=True,
        )
    except pd.errors.EmptyDataError:
        result.error = "No readable CSV data was found in this file."
        return result
    except pd.errors.ParserError:
        result.error = "The CSV structure appears malformed. Check separators and quotes."
        return result
    except UnicodeDecodeError:
        result.error = "Could not read the encoding. Save the file as UTF-8 CSV."
        return result

    if len(df.columns) == 0:
        result.error = "No columns were found in the uploaded file."
        return result
    if any(str(c).strip() == "" for c in df.columns):
        result.error = "One or more column names are blank. Please review the header."
        return result

    df.columns = [str(c).strip() for c in df.columns]
    if df.columns.duplicated().any():
        duplicate_columns = df.columns[df.columns.duplicated()].astype(str).tolist()
        result.error = "Duplicate column names detected: " + ", ".join(duplicate_columns)
        return result

    if df.empty or len(df) < MIN_ROWS_REJECT:
        result.error = f"The file needs at least {MIN_ROWS_REJECT} data rows."
        return result

    meaningful_columns = _meaningful_columns(df)
    if len(meaningful_columns) < MIN_MEANINGFUL_COLUMNS:
        result.error = (
            f"The file needs at least {MIN_MEANINGFUL_COLUMNS} meaningful columns. "
            "A meaningful column must have a name, at least 80% non-missing values, "
            "and at least 2 distinct non-missing values."
        )
        return result

    excluded_columns = [str(column) for column in df.columns if str(column) not in meaningful_columns]
    if excluded_columns:
        result.warnings.append(
            "These columns do not count toward the 4 meaningful-column minimum: "
            + ", ".join(excluded_columns)
        )

    overall_missing = df.isna().sum().sum() / df.size
    if overall_missing > Max_Missing_Ratio:
        result.error = (
            f"{overall_missing:.0%} of the cells are missing "
            f"(limit is {Max_Missing_Ratio:.0%}). Please upload a valid data file."
        )
        return result

    for col, ratio in (df.isna().mean()).items():
        if ratio > Max_Missing_Ratio:
            result.warnings.append(f"Column '{col}' has {ratio:.0%} missing values.")

    df, result.conversions = infer_and_convert_types(df)
    result.df = df
    return result
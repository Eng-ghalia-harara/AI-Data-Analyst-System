"""Run the evaluation questions through the AI Data Analyst agent."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.table import Table, TableStyleInfo

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.agent import AgentResponse, analyze_question
from src.common.helpers import json_safe
from src.tools.data_loader import load_csv

EVALUATION_DIR = PROJECT_ROOT / "data" / "evaluation"
REPORT_DIR = EVALUATION_DIR / "results"
DEFAULT_QUESTIONS = EVALUATION_DIR / "eval_questions.json"
DEFAULT_DATASET = EVALUATION_DIR / "gulf_ecommerce_orders_demo.csv"


def _tool_name(response: AgentResponse) -> str | None:
    if response.tool_name:
        return response.tool_name
    status_tools = {
        "clarification": "ask_clarification",
        "unsupported": "unsupported_request",
    }
    return status_tools.get(response.status)


def _table_records(response: AgentResponse) -> list[dict[str, Any]]:
    if isinstance(response.table, pd.DataFrame):
        return json_safe(response.table.to_dict(orient="records"))
    return []


def _actual_grouped_values(
    response: AgentResponse,
) -> dict[str, Any] | None:
    if isinstance(response.value, pd.DataFrame):
        table = response.value
    elif isinstance(response.table, pd.DataFrame):
        table = response.table
    else:
        return None

    group_column = response.arguments.get("group_by")
    if not isinstance(group_column, str) or group_column not in table.columns:
        candidates = [column for column in table.columns if column != "value"]
        if len(candidates) != 1:
            return None
        group_column = candidates[0]
    if "value" not in table.columns:
        return None
    return {
        str(key): value
        for key, value in zip(table[group_column].tolist(), table["value"].tolist())
    }


def _numeric_match(
    actual: Any,
    expected: Any,
    *,
    exact: bool,
) -> bool:
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual == expected
    try:
        actual_number = float(actual)
        expected_number = float(expected)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(actual_number) or not math.isfinite(expected_number):
        return False
    if exact:
        return actual_number == expected_number

    expected_decimal = Decimal(str(expected))
    decimal_places = max(0, -expected_decimal.as_tuple().exponent)
    tolerance = 0.5 * (10 ** -decimal_places)
    return abs(actual_number - expected_number) <= tolerance + 1e-12


def compare_result(
    question_record: dict[str, Any],
    response: AgentResponse,
) -> str:
    """Compare structured results; reserve free-form policy answers for review."""
    if response.status == "error":
        return "Error"

    expected = question_record.get("answer")
    if isinstance(expected, dict):
        actual = _actual_grouped_values(response)
        if actual is None:
            return "Mismatch"
        exact = (
            response.tool_name == "count_rows"
            or response.arguments.get("operation") == "count"
        )
        if response.tool_name == "top_n":
            order = response.arguments.get("order", "desc")
            ranked_expected = sorted(
                expected.items(),
                key=lambda item: float(item[1]),
                reverse=order == "desc",
            )
            result_count = min(
                int(response.arguments.get("n", len(expected))),
                len(expected),
            )
            expected_values = dict(ranked_expected[:result_count])
            actual_table = response.value
            if not isinstance(actual_table, pd.DataFrame):
                actual_table = response.table
            group_column = response.arguments.get("group_by")
            if (
                not isinstance(actual_table, pd.DataFrame)
                or group_column not in actual_table.columns
                or "value" not in actual_table.columns
            ):
                return "Mismatch"
            actual_top = {
                str(key): value
                for key, value in zip(
                    actual_table[group_column].head(result_count).tolist(),
                    actual_table["value"].head(result_count).tolist(),
                )
            }
            if list(actual_top) != list(expected_values):
                return "Mismatch"
            actual = actual_top
            expected = expected_values
        elif not set(map(str, expected)).issubset(actual):
            return "Mismatch"
        matches = all(
            _numeric_match(actual[key], expected[key], exact=exact)
            for key in expected
        )
        return "Match" if matches else "Mismatch"

    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        exact = response.tool_name == "count_rows"
        actual = response.value
        if actual is None and isinstance(response.table, pd.DataFrame):
            if "row_count" in response.table.columns and len(response.table) == 1:
                actual = response.table.iloc[0]["row_count"]
        return (
            "Match"
            if _numeric_match(actual, expected, exact=exact)
            else "Mismatch"
        )

    expected_options = question_record.get("expected_options")
    if expected_options is not None:
        if response.status != "clarification":
            return "Mismatch"
        return (
            "Match"
            if response.clarification_options == expected_options
            else "Mismatch"
        )

    if isinstance(expected, str):
        expected_count = re.search(r"-?\d[\d,]*(?:\.\d+)?", expected)
        if expected_count:
            expected_number = float(expected_count.group(0).replace(",", ""))
            return (
                "Match"
                if _numeric_match(response.value, expected_number, exact=True)
                else "Mismatch"
            )

    if response.status in {"clarification", "unsupported"}:
        return "Manual review"
    return "Manual review"


def _result_records(response: AgentResponse) -> list[dict[str, Any]]:
    records = _table_records(response)
    if records:
        return records
    if response.value is not None:
        value = response.value
        if isinstance(value, pd.DataFrame):
            return json_safe(value.to_dict(orient="records"))
        return [{"value": json_safe(value)}]
    if response.clarification_options:
        return [{"clarification_options": response.clarification_options}]
    return [{"response": response.answer}]


def _result_summary(response: AgentResponse) -> str:
    if response.tool_name == "filter_rows":
        return f"{response.value} matching rows; full preview is in Actual Results."
    records = _result_records(response)
    return json.dumps(records, ensure_ascii=False, default=str)


def _tool_matches(question_record: dict[str, Any], actual_tool: str | None) -> str:
    if actual_tool is None:
        return "Not evaluated"
    accepted_tools = {question_record["tool"]}
    accepted_tools.update(question_record.get("accepted_tools", []))
    return "Match" if actual_tool in accepted_tools else "Mismatch"


def run_questions(
    questions: list[dict[str, Any]],
    dataframe: pd.DataFrame,
    *,
    analyzer: Callable[..., AgentResponse] = analyze_question,
    delay_seconds: float = 1.0,
) -> list[dict[str, Any]]:
    """Run each question without sharing chat history and keep per-case failures."""
    rows: list[dict[str, Any]] = []
    for index, question_record in enumerate(questions):
        question = str(question_record["question"])
        started = time.perf_counter()
        response: AgentResponse | None = None
        error = None
        try:
            response = analyzer(question, dataframe, conversation_history=[])
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        elapsed = time.perf_counter() - started

        if response is None:
            actual_tool = None
            actual_status = "error"
            actual_answer = ""
            actual_arguments: dict[str, Any] = {}
            actual_rows = [{"error": error}]
            tool_match = "Not evaluated"
            result_match = "Error"
            result_summary = error or "No response was returned."
        else:
            actual_tool = _tool_name(response)
            actual_status = response.status
            actual_answer = response.answer
            if response.status == "error":
                error = response.answer
            actual_arguments = json_safe(response.arguments)
            actual_rows = _result_records(response)
            tool_match = _tool_matches(question_record, actual_tool)
            result_match = compare_result(question_record, response)
            result_summary = _result_summary(response)

        rows.append(
            {
                "id": question_record.get("id", index + 1),
                "question": question,
                "expected_tool": ", ".join(
                    [question_record["tool"], *question_record.get("accepted_tools", [])]
                ),
                "actual_tool": actual_tool,
                "tool_match": tool_match,
                "expected_answer": question_record.get("answer"),
                "actual_answer": actual_answer,
                "actual_arguments": actual_arguments,
                "actual_status": actual_status,
                "result_match": result_match,
                "result_summary": result_summary,
                "actual_rows": actual_rows,
                "response_time_seconds": round(elapsed, 3),
                "error": error,
            }
        )
        print(
            f"[{index + 1}/{len(questions)}] "
            f"Question {question_record.get('id', index + 1)}: "
            f"tool={actual_tool or 'N/A'}, result={result_match}, "
            f"time={elapsed:.2f}s"
        )
        if delay_seconds > 0 and index + 1 < len(questions):
            time.sleep(delay_seconds)
    return rows


def _write_report(rows: list[dict[str, Any]], output_path: Path) -> None:
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    results = workbook.create_sheet("Results")
    actual_results = workbook.create_sheet("Actual Results")
    green = "166534"
    light_green = "DCFCE7"
    navy = "1E293B"
    white = "FFFFFF"
    gray = "CBD5E1"
    header_fill = PatternFill("solid", fgColor=green)
    thin_gray = Side(style="thin", color=gray)

    evaluated_tools = [row for row in rows if row["tool_match"] in {"Match", "Mismatch"}]
    scored_results = [row for row in rows if row["result_match"] in {"Match", "Mismatch"}]
    metrics = [
        ("Questions", len(rows)),
        ("Tool evaluations", len(evaluated_tools)),
        (
            "Tool accuracy",
            sum(row["tool_match"] == "Match" for row in evaluated_tools)
            / len(evaluated_tools) if evaluated_tools else None,
        ),
        ("Automated result evaluations", len(scored_results)),
        (
            "Automated result accuracy",
            sum(row["result_match"] == "Match" for row in scored_results)
            / len(scored_results) if scored_results else None,
        ),
        ("Manual review required", sum(row["result_match"] == "Manual review" for row in rows)),
        ("Errors", sum(row["result_match"] == "Error" for row in rows)),
        (
            "Average response time (seconds)",
            sum(row["response_time_seconds"] for row in rows) / len(rows) if rows else None,
        ),
    ]
    summary.append(["Evaluation Report", "Value"])
    for cell in summary[1]:
        cell.fill = header_fill
        cell.font = Font(color=white, bold=True, size=12)
    for label, value in metrics:
        summary.append([label, value])
    summary["B4"].number_format = "0.0%"
    summary["B6"].number_format = "0.0%"
    summary["B9"].number_format = "0.00"
    summary["A11"] = "Notes"
    summary["A11"].font = Font(bold=True, color=green)
    summary.merge_cells("A12:D14")
    summary["A12"] = (
        "Result accuracy is computed only for structured numeric or grouped results. "
        "Clarifications and unsupported requests are marked for manual review. "
        "Review expected/actual tools and arguments separately."
    )
    summary["A12"].alignment = Alignment(wrap_text=True, vertical="top")
    summary.column_dimensions["A"].width = 38
    summary.column_dimensions["B"].width = 24
    summary.sheet_view.showGridLines = False

    result_headers = [
        "Question ID",
        "Question",
        "Expected Tool",
        "Actual Tool",
        "Tool Match",
        "Expected Answer",
        "Actual Answer",
        "Actual Arguments",
        "Agent Status",
        "Result Match",
        "Actual Result Summary",
        "Response Time (s)",
        "Error",
    ]
    results.append(result_headers)
    for cell in results[1]:
        cell.fill = header_fill
        cell.font = Font(color=white, bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in rows:
        results.append(
            [
                row["id"],
                row["question"],
                row["expected_tool"],
                row["actual_tool"],
                row["tool_match"],
                json.dumps(row["expected_answer"], ensure_ascii=False),
                row["actual_answer"],
                json.dumps(row["actual_arguments"], ensure_ascii=False, default=str),
                row["actual_status"],
                row["result_match"],
                row["result_summary"],
                row["response_time_seconds"],
                row["error"],
            ]
        )
    widths = [12, 56, 22, 22, 16, 48, 48, 52, 18, 18, 64, 18, 48]
    for index, width in enumerate(widths, start=1):
        results.column_dimensions[results.cell(1, index).column_letter].width = width
    results.freeze_panes = "A2"
    results.sheet_view.showGridLines = False
    for row in results.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=Side(style="hair", color="E2E8F0"))
        row[11].number_format = "0.00"
    results.auto_filter.ref = results.dimensions

    actual_headers = ["Question ID", "Result Row", "Result JSON"]
    actual_results.append(actual_headers)
    for cell in actual_results[1]:
        cell.fill = header_fill
        cell.font = Font(color=white, bold=True)
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for row in rows:
        for result_index, result_row in enumerate(row["actual_rows"], start=1):
            actual_results.append(
                [
                    row["id"],
                    result_index,
                    json.dumps(result_row, ensure_ascii=False, default=str),
                ]
            )
    actual_results.column_dimensions["A"].width = 14
    actual_results.column_dimensions["B"].width = 14
    actual_results.column_dimensions["C"].width = 120
    actual_results.freeze_panes = "A2"
    actual_results.sheet_view.showGridLines = False
    for row in actual_results.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=Side(style="hair", color="E2E8F0"))

    if len(rows):
        table = Table(displayName="EvaluationResults", ref=f"A1:M{len(rows) + 1}")
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium4",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        results.add_table(table)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)


def _json_payloads(
    rows: list[dict[str, Any]],
    *,
    dataset_name: str,
    questions_name: str,
    generated_at: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    metadata = {
        "generated_at": generated_at,
        "dataset": dataset_name,
        "questions_file": questions_name,
        "question_count": len(rows),
    }
    evaluated_tools = [
        row for row in rows if row["tool_match"] in {"Match", "Mismatch"}
    ]
    scored_results = [
        row for row in rows if row["result_match"] in {"Match", "Mismatch"}
    ]
    result_counts = {
        status: sum(row["result_match"] == status for row in rows)
        for status in ("Match", "Mismatch", "Manual review", "Error")
    }
    tool_accuracy = (
        sum(row["tool_match"] == "Match" for row in evaluated_tools)
        / len(evaluated_tools)
        if evaluated_tools
        else None
    )
    result_accuracy = (
        sum(row["result_match"] == "Match" for row in scored_results)
        / len(scored_results)
        if scored_results
        else None
    )
    average_response_time = (
        sum(row["response_time_seconds"] for row in rows) / len(rows)
        if rows
        else None
    )
    summary = {
        "metadata": metadata,
        "metrics": {
            "tool_evaluations": len(evaluated_tools),
            "tool_matches": sum(
                row["tool_match"] == "Match" for row in evaluated_tools
            ),
            "tool_accuracy": tool_accuracy,
            "automated_result_evaluations": len(scored_results),
            "automated_result_matches": sum(
                row["result_match"] == "Match" for row in scored_results
            ),
            "automated_result_accuracy": result_accuracy,
            "manual_review_required": result_counts["Manual review"],
            "errors": result_counts["Error"],
            "recovered_after_error": sum(
                bool(row.get("recovered_after_error")) for row in rows
            ),
            "average_response_time_seconds": (
                round(average_response_time, 3)
                if average_response_time is not None
                else None
            ),
        },
        "result_counts": result_counts,
        "questions": [
            {
                "id": row["id"],
                "question": row["question"],
                "expected_tool": row["expected_tool"],
                "actual_tool": row["actual_tool"],
                "tool_match": row["tool_match"],
                "result_match": row["result_match"],
                "response_time_seconds": row["response_time_seconds"],
                "error": row["error"],
                "retry_count": row.get("retry_count", 0),
                "recovered_after_error": row.get(
                    "recovered_after_error",
                    False,
                ),
            }
            for row in rows
        ],
    }
    results = {
        "metadata": metadata,
        "results": rows,
    }
    return json_safe(results), json_safe(summary)


def _write_json(payload: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")


def _load_questions(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        questions = json.load(file)
    if not isinstance(questions, list) or not questions:
        raise ValueError("The question file must contain a non-empty JSON list.")
    for index, record in enumerate(questions, start=1):
        if not isinstance(record, dict) or not isinstance(record.get("question"), str):
            raise ValueError(f"Question record {index} must include question text.")
        if not isinstance(record.get("tool"), str) or "answer" not in record:
            raise ValueError(
                f"Question record {index} must include expected tool and answer."
            )
        if not isinstance(record.get("accepted_tools", []), list) or any(
            not isinstance(tool, str) for tool in record.get("accepted_tools", [])
        ):
            raise ValueError(f"Question record {index} has invalid accepted_tools.")
    return questions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run evaluation questions through the AI Data Analyst and create "
            "Excel and JSON reports."
        )
    )
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument(
        "--output",
        type=Path,
        help="Output .xlsx path. Defaults to a timestamped report in data/evaluation/results/.",
    )
    parser.add_argument(
        "--results-json",
        type=Path,
        help="Detailed results JSON path. Defaults to a timestamped file in data/evaluation/results/.",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        help="Summary report JSON path. Defaults to a timestamped file in data/evaluation/results/.",
    )
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=1.0,
        help="Pause between model requests to reduce rate-limit pressure (default: 1).",
    )
    args = parser.parse_args(argv)
    if args.delay_seconds < 0:
        parser.error("--delay-seconds must be zero or greater.")

    questions = _load_questions(args.questions)
    loaded = load_csv(args.dataset.read_bytes())
    if not loaded.ok:
        raise RuntimeError(f"Could not load evaluation dataset: {loaded.error}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    def resolve_output(path: Path | None, default_name: str) -> Path:
        if path is None:
            return REPORT_DIR / default_name
        return path if path.is_absolute() else PROJECT_ROOT / path

    output_path = resolve_output(
        args.output,
        f"evaluation_results_{timestamp}.xlsx",
    )
    results_json_path = resolve_output(
        args.results_json,
        f"evaluation_results_{timestamp}.json",
    )
    report_json_path = resolve_output(
        args.report_json,
        f"evaluation_report_{timestamp}.json",
    )

    print(f"Running {len(questions)} questions against {args.dataset.name}.")
    rows = run_questions(
        questions,
        loaded.df,
        delay_seconds=args.delay_seconds,
    )
    _write_report(rows, output_path)
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    results_payload, summary_payload = _json_payloads(
        rows,
        dataset_name=args.dataset.name,
        questions_name=args.questions.name,
        generated_at=generated_at,
    )
    _write_json(results_payload, results_json_path)
    _write_json(summary_payload, report_json_path)

    tool_rows = [row for row in rows if row["tool_match"] in {"Match", "Mismatch"}]
    result_rows = [row for row in rows if row["result_match"] in {"Match", "Mismatch"}]
    tool_accuracy = (
        sum(row["tool_match"] == "Match" for row in tool_rows) / len(tool_rows)
        if tool_rows else None
    )
    result_accuracy = (
        sum(row["result_match"] == "Match" for row in result_rows) / len(result_rows)
        if result_rows else None
    )
    print(f"Report saved to: {output_path.resolve()}")
    print(f"Detailed JSON results saved to: {results_json_path.resolve()}")
    print(f"JSON summary report saved to: {report_json_path.resolve()}")
    print(
        "Tool accuracy: "
        f"{tool_accuracy:.1%}" if tool_accuracy is not None
        else "Tool accuracy: not available"
    )
    print(
        "Automated result accuracy: "
        f"{result_accuracy:.1%}" if result_accuracy is not None
        else "Automated result accuracy: not available"
    )
    return 1 if any(row["result_match"] == "Error" for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())

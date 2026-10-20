
"""Agent orchestration: ask LLM -> validate -> execute Pandas -> explain real output."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

import pandas as pd

from analysis_tools import execute_tool
from errors import LLMConfigurationError, LLMRequestError, ToolCallError, ToolValidationError
from helpers import MAX_QUESTION_LENGTH, describe_filters
from tool_calling import get_tool_decision
from validation import validate_question, validate_tool_arguments


@dataclass
# Purpose: Hold the status, answer, table, and details returned to the app.
class AgentResponse:
    """A predictable response object that the UI can render."""
    status: str
    answer: str
    tool_name: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    table: pd.DataFrame | None = None
    value: Any = None
    clarification_options: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


# Purpose: Validate and format a clarification request for the user.
def _clarification_response(arguments: dict[str, Any]) -> AgentResponse:
    question = arguments.get("question")
    options = arguments.get("options")
    if set(arguments) != {"question", "options"}:
        raise ToolValidationError("Clarification must contain only 'question' and 'options'.")
    if not isinstance(question, str) or not question.strip():
        raise ToolValidationError("The clarification question cannot be empty.")
    if not isinstance(options, list) or not 2 <= len(options) <= 4:
        raise ToolValidationError("A clarification must contain 2 to 4 options.")
    if any(not isinstance(option, str) or not option.strip() for option in options):
        raise ToolValidationError("Every clarification option must be non-empty text.")
    return AgentResponse(
        status="clarification",
        answer=question.strip(),
        clarification_options=[option.strip() for option in options],
    )


# Purpose: Validate and format a safe explanation for unsupported questions.
def _unsupported_response(arguments: dict[str, Any]) -> AgentResponse:
    if set(arguments) != {"reason"}:
        raise ToolValidationError("Unsupported response must contain only 'reason'.")
    reason = arguments.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ToolValidationError("The unsupported reason cannot be empty.")
    return AgentResponse(status="unsupported", answer=reason.strip())

# Purpose: Turn real Pandas results into a clear answer and display table.
def _result_response(
    tool_name: str,
    arguments: dict[str, Any],
    result: Any,
    question: str,
) -> AgentResponse:
    """Build user-facing text from Python results, never from LLM-generated numbers."""
    latest_question = question.rsplit("User clarification:", 1)[-1]
    is_arabic = re.search(r"[\u0600-\u06ff]", latest_question) is not None
    filters = arguments.get("filters", [])
    details = {
        "tool": tool_name,
        "arguments": arguments,
        "filters_description": describe_filters(filters),
    }
    operation_names = {
        "sum": "مجموع",
        "average": "متوسط",
        "min": "أقل قيمة",
        "max": "أعلى قيمة",
        "median": "الوسيط",
        "count": "عدد القيم",
        "nunique": "عدد القيم الفريدة",
    }

    if tool_name == "count_rows":
        count = int(result)
        table = pd.DataFrame([{"row_count": count}])
        answer = (
            f"عدد الصفوف في مجموعة البيانات بعد تطبيق عوامل التصفية هو {count:,}."
            if is_arabic
            else f"The dataset contains {count:,} rows after applying the requested filters."
        )
        return AgentResponse(
            status="result",
            answer=answer,
            tool_name=tool_name,
            arguments=arguments,
            table=table,
            value=count,
            details=details,
        )

    if tool_name == "filter_rows":
        count = int(result["total_matches"])
        table = result["table"]
        shown = len(table)
        answer = (
            f"تم العثور على {count:,} صف مطابق. يعرض الجدول {shown:,} صفًا."
            if is_arabic
            else f"Found {count:,} matching rows. Showing {shown:,} row(s) in the result table."
        )
        return AgentResponse(
            status="result",
            answer=answer,
            tool_name=tool_name,
            arguments=arguments,
            table=table,
            value=count,
            details=details,
        )

    if tool_name == "aggregate":
        value = result
        if value is None:
            answer = (
                f"لا توجد قيمة متاحة في العمود '{arguments['column']}' بعد تطبيق عوامل التصفية."
                if is_arabic
                else f"No non-missing result is available for '{arguments['column']}' after applying the filters."
            )
        elif is_arabic:
            operation = operation_names.get(arguments["operation"], arguments["operation"])
            answer = (
                f"{operation} العمود '{arguments['column']}' هو {value:,}."
                if isinstance(value, (int, float))
                else f"{operation} العمود '{arguments['column']}' هو {value}."
            )
        else:
            answer = (
                f"The {arguments['operation']} of '{arguments['column']}' is {value:,} "
                f"after applying the filters."
                if isinstance(value, (int, float))
                else f"The {arguments['operation']} of '{arguments['column']}' is {value}."
            )
        table = pd.DataFrame(
            [{"column": arguments["column"], "operation": arguments["operation"], "result": value}]
        )
        return AgentResponse(
            status="result", answer=answer, tool_name=tool_name, arguments=arguments,
            table=table, value=value, details=details,
        )

    if tool_name in {"group_aggregate", "top_n"}:
        table = result
        if table.empty:
            answer = (
                "لم يتم العثور على صفوف تطابق التحليل وعوامل التصفية."
                if is_arabic
                else "No rows matched the requested analysis and filters."
            )
        elif tool_name == "group_aggregate":
            if is_arabic:
                operation = operation_names.get(
                    arguments["operation"], arguments["operation"]
                )
                answer = (
                    f"تم حساب {operation} العمود '{arguments['column']}' "
                    f"لكل مجموعة حسب '{arguments['group_by']}' "
                    f"(عدد المجموعات: {len(table):,})."
                )
            else:
                answer = (
                    f"Calculated {arguments['operation']} of '{arguments['column']}' "
                    f"grouped by '{arguments['group_by']}' for {len(table):,} group(s)."
                )
        else:
            direction = "highest" if arguments["order"] == "desc" else "lowest"
            if is_arabic:
                direction_ar = "الأعلى" if arguments["order"] == "desc" else "الأقل"
                operation = operation_names.get(
                    arguments["operation"], arguments["operation"]
                )
                answer = (
                    f"يعرض الجدول {len(table):,} من المجموعات {direction_ar} "
                    f"حسب {operation} العمود '{arguments['metric_column']}'."
                )
            else:
                answer = (
                    f"Showing the {len(table):,} {direction}-ranked group(s) by "
                    f"{arguments['operation']} of '{arguments['metric_column']}'."
                )
        return AgentResponse(
            status="result", answer=answer, tool_name=tool_name, arguments=arguments,
            table=table, value=table, details=details,
        )

    # This should not occur because the registry and validation are explicit.
    raise ToolValidationError(f"No result formatter exists for tool '{tool_name}'.")


# Purpose: Coordinate tool selection, validation, execution, one retry, and error handling.
def analyze_question(
    question: str,
    df: pd.DataFrame,
    conversation_history: list[dict[str, Any]] | None = None,
) -> AgentResponse:
    """Process one question with one validation retry and no generated-code execution."""
    try:
        question = validate_question(question)
    except ToolValidationError as exc:
        return AgentResponse(status="error", answer=str(exc))

    if not isinstance(df, pd.DataFrame) or df.empty or len(df.columns) == 0:
        return AgentResponse(status="error", answer="Load a valid dataset before asking a question.")

    feedback = None
    for attempt in range(2):
        try:
            tool_name, arguments = get_tool_decision(
                question,
                df,
                feedback=feedback,
                conversation_history=conversation_history,
            )

            if tool_name == "ask_clarification":
                return _clarification_response(arguments)
            if tool_name == "unsupported_request":
                return _unsupported_response(arguments)

            validated_arguments = validate_tool_arguments(df, tool_name, arguments)
            result = execute_tool(df, tool_name, validated_arguments)
            return _result_response(
                tool_name, validated_arguments, result, question
            )

        except (ToolCallError, ToolValidationError) as exc:
            if attempt == 0:
                feedback = str(exc)
                continue
            available = ", ".join(map(str, df.columns))
            return AgentResponse(
                status="unsupported",
                answer=(
                    "I could not safely map the question to a valid analysis after one retry. "
                    f"Reason: {exc} Available columns: {available}."
                ),
            )
        except (LLMConfigurationError, LLMRequestError) as exc:
            return AgentResponse(status="error", answer=str(exc))
        except Exception:
            # Keep unexpected implementation details out of the UI; diagnose in logs/tests.
            return AgentResponse(
                status="error",
                answer="The analysis failed unexpectedly. Check the dataset and application logs, then try again.",
            )

    return AgentResponse(status="error", answer="The question could not be processed safely.")

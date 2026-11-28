
"""Agent orchestration: ask LLM -> validate -> execute Pandas -> explain real output."""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re
from typing import Any
import unicodedata

import pandas as pd

from src.common.errors import (
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRequestError,
    LLMRequestRejected,
    ToolCallError,
    ToolValidationError,
)
from src.common.helpers import MAX_QUESTION_LENGTH, describe_filters, format_number
from src.tools.analysis_tools import execute_tool
from src.tools.tool_calling import get_tool_decision
from src.tools.validation import validate_question, validate_tool_arguments

logger = logging.getLogger(__name__)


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


def _normalize_question_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).casefold()
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character) and character != "\u0640"
    )


def _is_arabic_text(text: str) -> bool:
    return any(
        unicodedata.category(character).startswith("L")
        and unicodedata.name(character, "").startswith("ARABIC LETTER ")
        for character in text
    )


def _contains_word(text: str, words: tuple[str, ...]) -> bool:
    return any(
        re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None
        for word in words
    )


def _future_prediction_response(question: str) -> AgentResponse | None:
    normalized = _normalize_question_text(question)
    if not any(
        term in normalized
        for term in (
            "توقع",
            "تنبؤ",
            "الشهر الجاي",
            "الشهر القادم",
            "الشهر المقبل",
            "الفترة القادمة",
            "الاسبوع القادم",
            "السنة القادمة",
            "السنة الجاية",
            "مستقبل",
            "forecast",
            "predict",
            "prediction",
            "upcoming",
            "next month",
            "next week",
            "next year",
            "in the future",
        )
    ):
        return None

    is_arabic = _is_arabic_text(question)
    answer = (
        "النظام يحلل القيم المسجّلة في الملف ولا يتنبأ بنتائج مستقبلية. "
        "يمكنني حساب النتائج للفترات الموجودة في البيانات."
        if is_arabic
        else "The system analyzes values recorded in the file and does not forecast "
        "future results. I can calculate results for periods present in the data."
    )
    return AgentResponse(status="unsupported", answer=answer)


def _sales_clarification(question: str) -> AgentResponse | None:
    normalized = _normalize_question_text(question)
    if not (
        "مبيعات" in normalized
        or "بعنا" in normalized
        or _contains_word(normalized, ("sales", "sell", "sold"))
    ):
        return None

    if (
        _contains_word(normalized, ("sales channel", "sales channels"))
        and _contains_word(normalized, ("discount", "discount_pct"))
    ):
        return None

    has_measure = (
        any(
            term in normalized
            for term in (
                "revenue",
                "ايراد",
                "كمية",
                "كميات",
                "عدد الوحدات",
                "unit",
                "units",
                "profit",
                "ربح",
                "خصم",
                "discount",
                "cost",
                "تكلفة",
                "price",
                "سعر",
            )
        )
    )
    has_order_scope = (
        any(
            term in normalized
            for term in (
                "كل الطلبات",
                "جميع الطلبات",
                "كافة الطلبات",
                "كل الحالات",
                "الملف كله",
                "البيانات كلها",
                "مسلمه",
                "المسلمة",
                "تسليم",
                "وصلت",
                "انسلّمت",
                "الملغ",
                "مرتجع",
                "قيد المعالجة",
            )
        )
        or _contains_word(
            normalized,
            (
                "all orders",
                "all statuses",
                "entire dataset",
                "whole dataset",
                "delivered",
                "cancelled",
                "canceled",
                "returned",
                "processing",
            ),
        )
    )
    needs_measure = not has_measure
    needs_order_scope = not has_order_scope
    if not needs_measure and not needs_order_scope:
        return None

    latest_question = question.rsplit("User clarification:", 1)[-1]
    is_arabic = _is_arabic_text(latest_question)

    if is_arabic:
        if needs_measure and needs_order_scope:
            answer = (
                "لما تقول «المبيعات»، هل تقصد إجمالي الإيرادات أم إجمالي الكمية؟ "
                "وهل تريد كل الطلبات أم الطلبات المُسلَّمة فقط؟"
            )
            options = [
                "الإيرادات — كل الطلبات",
                "الإيرادات — الطلبات المُسلَّمة فقط",
                "الكمية — كل الطلبات",
                "الكمية — الطلبات المُسلَّمة فقط",
            ]
        elif needs_measure:
            answer = "هل تقصد إجمالي الإيرادات أم إجمالي الكمية؟"
            options = ["الإيرادات", "الكمية"]
        else:
            answer = "هل تريد كل الطلبات أم الطلبات المُسلَّمة فقط؟"
            options = ["كل الطلبات", "الطلبات المُسلَّمة فقط"]
    else:
        if needs_measure and needs_order_scope:
            answer = (
                "By “sales,” do you mean total revenue or units sold, "
                "and should I include all orders or only delivered orders?"
            )
            options = [
                "Revenue — all orders",
                "Revenue — delivered orders only",
                "Quantity — all orders",
                "Quantity — delivered orders only",
            ]
        elif needs_measure:
            answer = "Do you mean total revenue or units sold?"
            options = ["Revenue", "Quantity"]
        else:
            answer = "Should I include all orders or only delivered orders?"
            options = ["All orders", "Delivered orders only"]

    return AgentResponse(
        status="clarification",
        answer=answer,
        tool_name="ask_clarification",
        clarification_options=options,
    )


# Purpose: Validate and format a safe explanation for unsupported questions.
def _unsupported_response(
    arguments: dict[str, Any],
    question: str,
) -> AgentResponse:
    if set(arguments) != {"reason"}:
        raise ToolValidationError("Unsupported response must contain only 'reason'.")
    reason = arguments.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ToolValidationError("The unsupported reason cannot be empty.")
    reason = reason.strip()
    question_is_arabic = _is_arabic_text(question)
    reason_is_arabic = _is_arabic_text(reason)
    if question_is_arabic != reason_is_arabic:
        logger.warning(
            "The unsupported response language did not match the user's language."
        )
        if question_is_arabic:
            is_future_request = re.search(
                r"الشهر الجاي|الشهر القادم|الفترة القادمة|المستقبل|"
                r"توقع|تنبؤ|future|forecast|predict|upcoming|next month",
                f"{question} {reason}",
                flags=re.IGNORECASE,
            )
            reason = (
                "لا أستطيع التنبؤ بالأرباح للفترة القادمة اعتماداً على سجلات "
                "تاريخية فقط؛ أستطيع تحليل الأرباح المسجّلة في الفترات الموجودة "
                "في الملف."
                if is_future_request
                else "لا أستطيع الإجابة عن هذا الطلب من البيانات المتاحة أو "
                "العمليات التي يدعمها النظام."
            )
        else:
            reason = (
                "I can't answer this request using the available data or "
                "supported analysis operations."
            )
    return AgentResponse(status="unsupported", answer=reason)

# Purpose: Turn real Pandas results into a clear answer and display table.
def _result_response(
    tool_name: str,
    arguments: dict[str, Any],
    result: Any,
    question: str,
) -> AgentResponse:
    """Build user-facing text from Python results, never from LLM-generated numbers."""
    latest_question = question.rsplit("User clarification:", 1)[-1]
    is_arabic = _is_arabic_text(latest_question)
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
        formatted_count = format_number(count, compact=True)
        table = pd.DataFrame([{"row_count": count}])
        answer = (
            f"عدد الصفوف في مجموعة البيانات بعد تطبيق عوامل التصفية هو {formatted_count}."
            if is_arabic
            else f"The dataset contains {formatted_count} rows after applying the requested filters."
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
        formatted_count = format_number(count, compact=True)
        answer = (
            f"تم العثور على {formatted_count} صف مطابق. يعرض الجدول {shown:,} صفًا."
            if is_arabic
            else f"Found {formatted_count} matching rows. Showing {shown:,} row(s) in the result table."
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
        formatted_value = format_number(
            value,
            compact=True,
            column_name=arguments["column"],
        )
        if value is None:
            answer = (
                f"لا توجد قيمة متاحة في العمود '{arguments['column']}' بعد تطبيق عوامل التصفية."
                if is_arabic
                else f"No non-missing result is available for '{arguments['column']}' after applying the filters."
            )
        elif is_arabic:
            operation = operation_names.get(arguments["operation"], arguments["operation"])
            answer = f"{operation} العمود '{arguments['column']}' هو {formatted_value}."
        else:
            answer = (
                f"The {arguments['operation']} of '{arguments['column']}' is "
                f"{formatted_value} after applying the filters."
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

    future_response = _future_prediction_response(question)
    if future_response is not None:
        return future_response

    clarification = _sales_clarification(question)
    if clarification is not None:
        return clarification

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
                return _unsupported_response(arguments, question)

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
        except LLMRequestRejected as exc:
            logger.warning("Groq rejected an analysis request: %s", exc)
            is_arabic = _is_arabic_text(question)
            answer = (
                "ما قدرت أعالج السؤال. جرّب صياغة الفلتر بوضوح وكتابة الأرقام "
                "كأرقام، مثل 50000. إذا استمرت المشكلة، جرّب لاحقًا."
                if is_arabic
                else "I couldn't process that question. Try stating the filter clearly "
                "and writing numbers explicitly, for example 50000. If it persists, "
                "please try again later."
            )
            return AgentResponse(status="error", answer=answer)
        except LLMRateLimitError as exc:
            logger.warning("Groq rate limit or usage quota reached: %s", exc)
            is_arabic = _is_arabic_text(question)
            answer = (
                "تعذر تنفيذ طلبك حالياً بسبب ضغط الاستخدام أو بلوغ الحد المسموح. "
                "يرجى المحاولة بعد قليل."
                if is_arabic
                else "We couldn't process your request right now because the service "
                "is busy or its usage limit was reached. Please try again shortly."
            )
            return AgentResponse(status="error", answer=answer)
        except (LLMConfigurationError, LLMRequestError) as exc:
            logger.warning("LLM request failed: %s", exc)
            return AgentResponse(status="error", answer=str(exc))
        except Exception:
            # Keep unexpected implementation details out of the UI; diagnose in logs/tests.
            return AgentResponse(
                status="error",
                answer="The analysis failed unexpectedly. Check the dataset and application logs, then try again.",
            )

    return AgentResponse(status="error", answer="The question could not be processed safely.")

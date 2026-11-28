from __future__ import annotations

import re
import unicodedata
from typing import Any


_QUESTION_STARTERS = {
    "كم", "ما", "ماذا", "من", "متى", "اين", "كيف", "هل", "شو", "وين",
    "قديش", "بكم", "what", "when", "where", "why", "who", "whom", "which",
    "how", "can", "could", "would", "should", "do", "does", "did", "is", "are",
}
_REQUEST_STARTERS = {
    "اعرض", "اظهر", "احسب", "اجمع", "قارن", "حلل", "استخرج", "اعطني", "اعطيني",
    "اوجد", "احكيلي", "حكيلي", "ورجيني", "رتب", "مجموع", "اجمالي", "متوسط",
    "عدد", "اعلى", "اقل", "توقع", "توقعات", "تنبؤ", "تنبأ",
    "show", "list", "find", "calculate", "count", "sum", "average", "compare",
    "analyze", "display", "give", "tell", "forecast", "predict", "prediction",
}
_GROUPING_TERMS = {"حسب", "لكل", "by", "per", "grouped", "top", "highest", "lowest"}
_REQUEST_PHRASES = {
    "بدي اعرف", "بدي احسب", "بدي اشوف", "اريد اعرف", "اريد معرفه",
    "اريد ان اعرف", "احتاج معرفه", "ممكن اعرف", "ممكن تعطيني", "ممكن تخبرني",
    "i want to know", "please tell", "please show",
}


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text).casefold()
    return "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character) and character != "\u0640"
    )


def is_standalone_question(text: str) -> bool:
    normalized = _normalize(text.strip())
    if "?" in normalized or "؟" in normalized:
        return True
    if any(normalized.startswith(f"{phrase} ") for phrase in _REQUEST_PHRASES):
        return True

    words = re.findall(r"[\w']+", normalized, flags=re.UNICODE)
    if not words:
        return False

    if words[:2] == ["لو", "سمحت"] or words[:2] == ["من", "فضلك"]:
        words = words[2:]
    elif words[0] in {"ممكن", "please"}:
        words = words[1:]
    if not words:
        return False

    first_word = words[0].split("'", maxsplit=1)[0]
    return (
        first_word in _QUESTION_STARTERS
        or first_word in _REQUEST_STARTERS
        or bool(_GROUPING_TERMS.intersection(words))
    )


def prepare_question_with_clarification(
    question: str,
    pending_context: str | None,
    *,
    selected_option: bool = False,
) -> tuple[str, bool]:
    if not pending_context:
        return question, False
    if not selected_option and is_standalone_question(question):
        return question, False
    return f"{pending_context}\n\nUser clarification: {question}", True


def without_pending_clarification(
    messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    filtered_messages = list(messages)
    for assistant_index in range(len(filtered_messages) - 1, -1, -1):
        message = filtered_messages[assistant_index]
        if (
            message.get("role") != "assistant"
            or message.get("status") != "clarification"
            or message.get("clarification_answer")
        ):
            continue

        user_index = assistant_index - 1
        while user_index >= 0 and filtered_messages[user_index].get("role") != "user":
            user_index -= 1
        if user_index >= 0:
            del filtered_messages[user_index : assistant_index + 1]
        else:
            del filtered_messages[assistant_index]
        break

    return filtered_messages

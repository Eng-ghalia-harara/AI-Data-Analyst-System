import unittest
from unittest.mock import patch

import pandas as pd

from src.agents.agent import analyze_question
from src.agents.llm import _request_error
from src.common.errors import LLMRateLimitError


class RateLimitError(Exception):
    pass


class LLMRateLimitHandlingTests(unittest.TestCase):
    def test_provider_rate_limit_is_classified_separately(self):
        error = _request_error(RateLimitError("quota exceeded"))

        self.assertIsInstance(error, LLMRateLimitError)
        self.assertIn("usage quota", str(error))

    def test_arabic_user_gets_friendly_message_and_terminal_gets_detail(self):
        dataframe = pd.DataFrame({"Revenue_AED": [10]})
        provider_error = LLMRateLimitError(
            "Groq rate limit or usage quota reached. Check your Groq account and try again later."
        )

        with patch("src.agents.agent.get_tool_decision", side_effect=provider_error):
            with self.assertLogs("src.agents.agent", level="WARNING") as captured:
                response = analyze_question("كم إجمالي Revenue_AED؟", dataframe)

        self.assertEqual(response.status, "error")
        self.assertIn("يرجى المحاولة بعد قليل", response.answer)
        self.assertNotIn("Groq rate limit", response.answer)
        self.assertIn("usage quota", "\n".join(captured.output))

    def test_english_user_gets_friendly_message(self):
        dataframe = pd.DataFrame({"Revenue_AED": [10]})

        with patch(
            "src.agents.agent.get_tool_decision",
            side_effect=LLMRateLimitError("Groq rate limit or usage quota reached."),
        ):
            response = analyze_question(
                "What is the total Revenue_AED?",
                dataframe,
            )

        self.assertIn("Please try again shortly", response.answer)
        self.assertNotIn("Groq rate limit", response.answer)


class UnsupportedResponseLanguageTests(unittest.TestCase):
    def setUp(self):
        self.dataframe = pd.DataFrame({"Profit": [100, 150]})

    @patch("src.agents.agent.get_tool_decision")
    def test_unsupported_response_language_mismatch_uses_arabic_fallback(
        self,
        get_tool_decision,
    ):
        get_tool_decision.return_value = (
            "unsupported_request",
            {
                "reason": "The dataset does not contain the information required for this request."
            },
        )

        response = analyze_question("هل يستطيع النظام تعديل الطلبات؟", self.dataframe)

        self.assertEqual(response.status, "unsupported")
        self.assertIn("لا أستطيع الإجابة", response.answer)
        self.assertNotIn("information required", response.answer)

    @patch("src.agents.agent.get_tool_decision")
    def test_unsupported_response_in_the_users_language_is_preserved(
        self,
        get_tool_decision,
    ):
        reason = "لا يمكن الإجابة من البيانات المتاحة."
        get_tool_decision.return_value = (
            "unsupported_request",
            {"reason": reason},
        )

        response = analyze_question("هل يستطيع النظام تعديل الطلبات؟", self.dataframe)

        self.assertEqual(response.answer, reason)

    @patch("src.agents.agent.get_tool_decision")
    def test_english_question_does_not_show_an_arabic_unsupported_reason(
        self,
        get_tool_decision,
    ):
        get_tool_decision.return_value = (
            "unsupported_request",
            {"reason": "لا يمكن الإجابة من البيانات المتاحة."},
        )

        response = analyze_question(
            "Can the system update orders?",
            self.dataframe,
        )

        self.assertEqual(response.status, "unsupported")
        self.assertIn("available data", response.answer)
        self.assertNotIn("البيانات", response.answer)


class ResultResponseLanguageTests(unittest.TestCase):
    @patch("src.agents.agent.get_tool_decision")
    def test_english_group_result_with_arabic_question_mark_stays_english(
        self,
        get_tool_decision,
    ):
        dataframe = pd.DataFrame(
            {
                "Country": ["UAE", "KSA"],
                "Profit_AED": [100, 150],
                "Order_Status": ["Delivered", "Delivered"],
            }
        )
        get_tool_decision.return_value = (
            "group_aggregate",
            {
                "group_by": "Country",
                "column": "Profit_AED",
                "operation": "sum",
                "filters": [
                    {
                        "column": "Order_Status",
                        "operator": "==",
                        "value": "Delivered",
                    }
                ],
            },
        )

        response = analyze_question(
            "What is the total Profit_AED for each Country for Delivered orders\u061f",
            dataframe,
        )

        self.assertIn("Calculated sum", response.answer)
        self.assertNotIn("تم حساب", response.answer)


if __name__ == "__main__":
    unittest.main()

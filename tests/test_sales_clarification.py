import unittest
from unittest.mock import patch

import pandas as pd

from src.agents.agent import analyze_question


class SalesClarificationTests(unittest.TestCase):
    def setUp(self):
        self.dataframe = pd.DataFrame(
            {
                "Revenue_AED": [100.0, 40.0],
                "Quantity": [2, 1],
                "Order_Status": ["Delivered", "Cancelled"],
                "Sales_Channel": ["Website", "Retail Store"],
                "Discount_Pct": [10, 5],
            }
        )

    @patch("src.agents.agent.get_tool_decision")
    def test_ambiguous_arabic_sales_returns_clickable_choices_without_llm(
        self,
        get_tool_decision,
    ):
        response = analyze_question("كم مبيعاتنا؟", self.dataframe)

        self.assertEqual(response.status, "clarification")
        self.assertEqual(response.tool_name, "ask_clarification")
        self.assertEqual(
            response.clarification_options,
            [
                "الإيرادات — كل الطلبات",
                "الإيرادات — الطلبات المُسلَّمة فقط",
                "الكمية — كل الطلبات",
                "الكمية — الطلبات المُسلَّمة فقط",
            ],
        )
        get_tool_decision.assert_not_called()

    @patch("src.agents.agent.get_tool_decision")
    def test_future_sales_forecast_is_unsupported_not_sales_clarification(
        self,
        get_tool_decision,
    ):
        response = analyze_question("توقع مبيعات الشهر القادم", self.dataframe)

        self.assertEqual(response.status, "unsupported")
        self.assertIn("لا يتنبأ بنتائج مستقبلية", response.answer)
        self.assertEqual(response.clarification_options, [])
        get_tool_decision.assert_not_called()

    @patch("src.agents.agent.get_tool_decision")
    def test_english_future_sales_forecast_is_unsupported(self, get_tool_decision):
        response = analyze_question("Forecast sales for next month", self.dataframe)

        self.assertEqual(response.status, "unsupported")
        self.assertIn("does not forecast future results", response.answer)
        get_tool_decision.assert_not_called()

    @patch("src.agents.agent.get_tool_decision")
    def test_partial_clarification_asks_only_for_missing_order_scope(
        self,
        get_tool_decision,
    ):
        response = analyze_question(
            "كم مبيعاتنا؟\n\nUser clarification: الإيرادات",
            self.dataframe,
        )

        self.assertEqual(response.status, "clarification")
        self.assertEqual(
            response.clarification_options,
            ["كل الطلبات", "الطلبات المُسلَّمة فقط"],
        )
        get_tool_decision.assert_not_called()

    @patch("src.agents.agent.get_tool_decision")
    def test_fully_clarified_sales_question_continues_to_analysis(
        self,
        get_tool_decision,
    ):
        get_tool_decision.return_value = (
            "aggregate",
            {
                "column": "Revenue_AED",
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
            "كم مبيعاتنا؟\n\n"
            "User clarification: الإيرادات — الطلبات المُسلَّمة فقط",
            self.dataframe,
        )

        self.assertEqual(response.status, "result")
        self.assertEqual(response.value, 100.0)
        get_tool_decision.assert_called_once()

    @patch("src.agents.agent.get_tool_decision")
    def test_explicit_discount_by_sales_channel_is_not_intercepted(
        self,
        get_tool_decision,
    ):
        get_tool_decision.return_value = (
            "group_aggregate",
            {
                "group_by": "Sales_Channel",
                "column": "Discount_Pct",
                "operation": "mean",
            },
        )

        response = analyze_question(
            "What is the average discount by sales channel?",
            self.dataframe,
        )

        self.assertEqual(response.status, "result")
        self.assertEqual(response.tool_name, "group_aggregate")
        get_tool_decision.assert_called_once()


if __name__ == "__main__":
    unittest.main()

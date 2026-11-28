import unittest
from unittest.mock import patch

import pandas as pd

from src.agents.agent import analyze_question
from src.app.clarification import (
    is_standalone_question,
    prepare_question_with_clarification,
    without_pending_clarification,
)


class ClarificationContextTests(unittest.TestCase):
    def test_standalone_question_is_not_attached_to_pending_clarification(self):
        question, is_reply = prepare_question_with_clarification(
            "كم عدد الطلبات؟",
            "كم مبيعاتنا؟",
        )

        self.assertEqual(question, "كم عدد الطلبات؟")
        self.assertFalse(is_reply)

    def test_short_answer_remains_linked_to_pending_question(self):
        question, is_reply = prepare_question_with_clarification(
            "الإيرادات",
            "كم مبيعاتنا؟",
        )

        self.assertEqual(
            question,
            "كم مبيعاتنا؟\n\nUser clarification: الإيرادات",
        )
        self.assertTrue(is_reply)

    def test_button_selection_is_always_treated_as_clarification(self):
        question, is_reply = prepare_question_with_clarification(
            "Revenue by month",
            "What were our sales?",
            selected_option=True,
        )

        self.assertEqual(
            question,
            "What were our sales?\n\nUser clarification: Revenue by month",
        )
        self.assertTrue(is_reply)

    def test_question_markers_and_analysis_commands_are_detected(self):
        self.assertTrue(is_standalone_question("How many orders"))
        self.assertTrue(is_standalone_question("Show orders by status"))
        self.assertTrue(is_standalone_question("اعرض الطلبات حسب الحالة"))
        self.assertTrue(is_standalone_question("توقع مبيعات الشهر القادم"))
        self.assertTrue(is_standalone_question("ممكن تعطيني عدد الطلبات"))
        self.assertTrue(is_standalone_question("بدي اعرف كم عدد الطلبات"))
        self.assertFalse(is_standalone_question("الطلبات المُسلَّمة فقط"))

    def test_new_question_drops_only_the_unanswered_clarification_turn(self):
        previous_turn = [
            {"role": "user", "content": "كم عدد الطلبات؟"},
            {"role": "assistant", "content": "12", "status": "result"},
        ]
        pending_turn = [
            {"role": "user", "content": "كم مبيعاتنا؟"},
            {
                "role": "assistant",
                "content": "هل تقصد الإيرادات أم الكمية؟",
                "status": "clarification",
            },
        ]

        self.assertEqual(
            without_pending_clarification(previous_turn + pending_turn),
            previous_turn,
        )

    @patch("src.agents.agent.get_tool_decision")
    def test_new_question_is_analyzed_without_the_previous_sales_question(
        self,
        get_tool_decision,
    ):
        question, is_reply = prepare_question_with_clarification(
            "كم عدد الطلبات؟",
            "كم مبيعاتنا؟",
        )
        history = without_pending_clarification(
            [
                {"role": "user", "content": "كم مبيعاتنا؟"},
                {
                    "role": "assistant",
                    "content": "هل تقصد الإيرادات أم الكمية؟",
                    "status": "clarification",
                },
            ]
        )
        dataframe = pd.DataFrame({"Order_ID": [1, 2]})
        get_tool_decision.return_value = ("count_rows", {})

        response = analyze_question(
            question,
            dataframe,
            conversation_history=history,
        )

        self.assertFalse(is_reply)
        self.assertEqual(response.status, "result")
        self.assertEqual(response.value, 2)
        get_tool_decision.assert_called_once()
        self.assertEqual(get_tool_decision.call_args.args[0], "كم عدد الطلبات؟")
        self.assertEqual(get_tool_decision.call_args.kwargs["conversation_history"], [])


if __name__ == "__main__":
    unittest.main()

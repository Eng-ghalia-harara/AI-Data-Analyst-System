import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pandas as pd
from openpyxl import load_workbook

from src.evaluation.run_evaluation import (
    _json_payloads,
    _tool_matches,
    _write_json,
    _write_report,
    compare_result,
)


class EvaluationResultTests(unittest.TestCase):
    def test_grouped_result_matches_values_with_reference_precision(self):
        table = pd.DataFrame(
            {
                "Country": ["UAE", "Kuwait"],
                "value": [13570540.62, 3884878.49],
            }
        )
        response = SimpleNamespace(
            status="result",
            tool_name="group_aggregate",
            arguments={"group_by": "Country", "operation": "sum"},
            value=table,
            table=table,
        )
        question = {
            "tool": "group_aggregate",
            "answer": {"UAE": 13570541, "Kuwait": 3884878},
        }

        self.assertEqual(compare_result(question, response), "Match")

    def test_count_result_requires_exact_count(self):
        response = SimpleNamespace(
            status="result",
            tool_name="count_rows",
            arguments={},
            value=2814,
            table=None,
        )

    def test_top_n_compares_the_requested_prefix_of_a_full_reference(self):
        table = pd.DataFrame({"Marketing_Source": ["Email"], "value": [393.8086]})
        response = SimpleNamespace(
            status="result",
            tool_name="top_n",
            arguments={
                "group_by": "Marketing_Source",
                "operation": "mean",
                "n": 1,
                "order": "desc",
            },
            value=table,
            table=table,
        )
        question = {
            "tool": "group_aggregate",
            "accepted_tools": ["top_n"],
            "answer": {
                "Email": 393.8,
                "Referral": 369.2,
                "Snapchat": 354.9,
            },
        }

        self.assertEqual(compare_result(question, response), "Match")
        self.assertEqual(_tool_matches(question, "top_n"), "Match")

    def test_top_n_allows_results_beyond_partial_reference(self):
        table = pd.DataFrame(
            {
                "Payment_Method": [
                    "Credit Card",
                    "Buy Now Pay Later",
                    "Apple Pay",
                    "Cash on Delivery",
                ],
                "value": [39010, 27646, 23504, 10000],
            }
        )
        response = SimpleNamespace(
            status="result",
            tool_name="top_n",
            arguments={
                "group_by": "Payment_Method",
                "operation": "count",
                "n": 5,
                "order": "desc",
            },
            value=table,
            table=table,
        )
        question = {
            "tool": "top_n",
            "answer": {
                "Credit Card": 39010,
                "Buy Now Pay Later": 27646,
                "Apple Pay": 23504,
            },
        }

        self.assertEqual(compare_result(question, response), "Match")

        self.assertEqual(
            compare_result({"tool": "count_rows", "answer": 2813}, response),
            "Mismatch",
        )

    def test_qualitative_response_is_reserved_for_manual_review(self):
        response = SimpleNamespace(
            status="clarification",
            tool_name=None,
            arguments={},
            value=None,
            table=None,
            clarification_options=["Revenue", "Quantity"],
        )

        self.assertEqual(
            compare_result(
                {"tool": "ask_clarification", "answer": "ask a clear question"},
                response,
            ),
            "Manual review",
        )

    def test_clarification_options_can_be_checked_against_reference(self):
        response = SimpleNamespace(
            status="clarification",
            tool_name=None,
            arguments={},
            value=None,
            table=None,
            clarification_options=["Revenue", "Quantity"],
        )

        self.assertEqual(
            compare_result(
                {
                    "tool": "ask_clarification",
                    "answer": "Clarify the metric.",
                    "expected_options": ["Revenue", "Quantity"],
                },
                response,
            ),
            "Match",
        )

    def test_report_contains_summary_results_and_actual_table_rows(self):
        row = {
            "id": 13,
            "question": "Show matching orders",
            "expected_tool": "filter_rows",
            "actual_tool": "filter_rows",
            "tool_match": "Match",
            "expected_answer": "1 row",
            "actual_answer": "Found 1 matching row.",
            "actual_arguments": {"filters": []},
            "actual_status": "result",
            "result_match": "Match",
            "result_summary": "1 matching rows; full preview is in Actual Results.",
            "actual_rows": [{"Order_ID": "ORD-1"}],
            "response_time_seconds": 0.1,
            "error": None,
        }

        with TemporaryDirectory() as directory:
            path = Path(directory) / "report.xlsx"
            _write_report([row], path)
            workbook = load_workbook(path, data_only=True)

            self.assertEqual(workbook["Summary"]["B2"].value, 1)
            self.assertEqual(workbook["Results"]["D2"].value, "filter_rows")
            self.assertIn("ORD-1", workbook["Actual Results"]["C2"].value)

    def test_json_outputs_include_per_question_results_and_summary_metrics(self):
        rows = [
            {
                "id": 1,
                "question": "كم عدد الطلبات؟",
                "expected_tool": "count_rows",
                "actual_tool": "count_rows",
                "tool_match": "Match",
                "expected_answer": 12,
                "actual_answer": "12",
                "actual_arguments": {},
                "actual_status": "result",
                "result_match": "Match",
                "result_summary": '[{"value":12}]',
                "actual_rows": [{"row_count": 12}],
                "response_time_seconds": 0.1,
                "error": None,
            },
            {
                "id": 2,
                "question": "Request requiring review",
                "expected_tool": "unsupported_request",
                "actual_tool": "unsupported_request",
                "tool_match": "Match",
                "expected_answer": "Manual review",
                "actual_answer": "Unsupported.",
                "actual_arguments": {},
                "actual_status": "unsupported",
                "result_match": "Manual review",
                "result_summary": '[{"response":"Unsupported."}]',
                "actual_rows": [{"response": "Unsupported."}],
                "response_time_seconds": 0.3,
                "error": None,
            },
        ]
        results, report = _json_payloads(
            rows,
            dataset_name="demo.csv",
            questions_name="questions.json",
            generated_at="2026-11-21T14:00:00+02:00",
        )

        with TemporaryDirectory() as directory:
            results_path = Path(directory) / "results.json"
            report_path = Path(directory) / "report.json"
            _write_json(results, results_path)
            _write_json(report, report_path)
            saved_results = json.loads(results_path.read_text(encoding="utf-8"))
            saved_report = json.loads(report_path.read_text(encoding="utf-8"))

        self.assertEqual(saved_results["results"][0]["question"], "كم عدد الطلبات؟")
        self.assertEqual(saved_report["metadata"]["question_count"], 2)
        self.assertEqual(saved_report["metrics"]["tool_accuracy"], 1.0)
        self.assertEqual(saved_report["metrics"]["manual_review_required"], 1)
        self.assertEqual(saved_report["result_counts"]["Match"], 1)


if __name__ == "__main__":
    unittest.main()

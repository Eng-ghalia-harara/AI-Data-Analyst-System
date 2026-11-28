import unittest

import numpy as np
import pandas as pd

from src.common.helpers import format_dataframe_for_display, format_number


class FormatNumberTests(unittest.TestCase):
    def test_compact_millions_include_currency_suffix(self):
        self.assertEqual(
            format_number(13_570_541, compact=True, column_name="Revenue_AED"),
            "13.57M AED",
        )

    def test_compact_thousands_and_unabbreviated_small_values(self):
        self.assertEqual(format_number(25_000, compact=True), "25K")
        self.assertEqual(format_number(2_813, compact=True), "2,813")

    def test_negative_values_keep_their_sign(self):
        self.assertEqual(format_number(-1_250_000, compact=True), "-1.25M")
        self.assertEqual(format_number(-12.345), "-12.35")

    def test_non_numeric_and_nan_values_are_safe(self):
        self.assertEqual(format_number("not numeric", compact=True), "not numeric")
        self.assertEqual(format_number(np.nan, compact=True), "NaN")

    def test_table_formatting_and_styling_do_not_change_source_data(self):
        data = pd.DataFrame(
            {
                "Revenue_AED": [73_295_423.85, 123.456, np.nan],
                "Discount_Pct": [12.34, 5.55, np.nan],
            }
        )
        original = data.copy(deep=True)

        self.assertEqual(format_number(73_295_423.85), "73,295,424")
        self.assertEqual(format_number(123.456), "123.46")
        self.assertEqual(format_number(12.34, percentage=True), "12.3%")

        rendered = format_dataframe_for_display(data).to_html()

        self.assertIn("73,295,424", rendered)
        self.assertIn("123.46", rendered)
        self.assertIn("12.3%", rendered)
        self.assertIn("NaN", rendered)
        pd.testing.assert_frame_equal(data, original)


if __name__ == "__main__":
    unittest.main()

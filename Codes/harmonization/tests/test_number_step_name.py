"""The name of the number step of a text weight column in the do-file.

Added (2026-11-14, text weight). The do-file reads a text weight column
into a number column with the name <raw name>_str_<k>. k starts at 0, and
a name that is taken moves k up by one. The rule cuts the raw part, so
that the name has at most 32 characters, as Stata allows. All column
names are INVENTED.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import template_adapter  # noqa: E402

number_step_name = template_adapter.number_step_name
_NAME = template_adapter._NAME


class NumberStepNameTests(unittest.TestCase):
    LONG = "household_weight_in_thousands_tx"  # INVENTED, 32 characters

    def test_short_name(self):
        self.assertEqual("wgt_str_0", number_step_name("wgt", set()))

    def test_renamed_raw_column(self):
        self.assertEqual("__weight_raw_0_str_0",
                         number_step_name("__weight_raw_0", set()))

    def test_cut_to_32(self):
        name = number_step_name(self.LONG, set())
        self.assertEqual("household_weight_in_thousa_str_0", name)
        self.assertEqual(32, len(name))

    def test_26_characters_are_not_cut(self):
        raw = "a" * 26
        self.assertEqual(raw + "_str_0", number_step_name(raw, set()))

    def test_cut_that_clashes_takes_the_next_integer(self):
        first = number_step_name(self.LONG, set())
        other = "household_weight_in_thousands_fl"  # INVENTED, same first 26
        self.assertEqual("household_weight_in_thousa_str_1",
                         number_step_name(other, {self.LONG, other, first}))

    def test_a_data_column_with_the_name_clashes(self):
        self.assertEqual("wgt_str_1",
                         number_step_name("wgt", {"wgt", "wgt_str_0"}))

    def test_case_is_kept(self):
        self.assertEqual("Weight_str_0",
                         number_step_name("Weight", {"weight_str_0"}))

    def test_more_than_9_clashes_cut_one_more_character(self):
        taken = {self.LONG[:26] + f"_str_{k}" for k in range(10)}
        name = number_step_name(self.LONG, taken)
        self.assertEqual("household_weight_in_thous_str_10", name)
        self.assertEqual(32, len(name))

    def test_every_name_is_a_stata_name(self):
        for raw in ("x", "_x", self.LONG, "A" * 32, "__weight_raw_0",
                    "household_weight_in_thou_27"):
            for k in (0, 9, 10, 100):
                taken = {raw[:32 - len(f"_str_{j}")] + f"_str_{j}"
                         for j in range(k)}
                name = number_step_name(raw, taken)
                self.assertRegex(name, _NAME)
                self.assertLessEqual(len(name), 32)
                self.assertNotIn(name, taken)

    def test_a_bad_raw_name_is_refused(self):
        for raw in ("", "1abc", "a-b", "a" * 33, None):
            with self.assertRaises(ValueError):
                number_step_name(raw, set())


if __name__ == "__main__":
    unittest.main()

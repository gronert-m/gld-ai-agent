"""raw_name gives the new name of a raw column that has a GLD name.

Added (2026-11-14, plain do-file). The export renames each raw column that
has a GLD name to __<name>_raw_<k>, with the first free k from 0. A Stata
name holds at most 32 characters, so a long GLD part loses its end. The
count goes on past 9. The found name goes into the taken set, so a second
call does not give it again.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import export_do  # noqa: E402


class RawNameTests(unittest.TestCase):

    def test_the_first_free_number_starts_at_zero_and_goes_past_nine(self):
        self.assertEqual("__age_raw_0", export_do.raw_name("age", {"age", "hhid"}))
        self.assertEqual("__age_raw_1", export_do.raw_name("age", {"age", "__age_raw_0"}))
        taken = {f"__age_raw_{number}" for number in range(10)}
        self.assertEqual("__age_raw_10", export_do.raw_name("age", taken))

    def test_the_found_name_goes_into_the_taken_set(self):
        taken = {"age"}
        first = export_do.raw_name("age", taken)
        second = export_do.raw_name("age", taken)
        self.assertEqual(("__age_raw_0", "__age_raw_1"), (first, second))
        self.assertEqual({"age", "__age_raw_0", "__age_raw_1"}, taken)

    def test_a_long_name_keeps_32_characters(self):
        cases = {"t_wage_nocompen_total_year": "__t_wage_nocompen_total_ye_raw_0",
                 "t_wage_nocompen_others_year": "__t_wage_nocompen_others_y_raw_0"}
        for name, expected in cases.items():
            with self.subTest(name=name):
                found = export_do.raw_name(name, set())
                self.assertEqual(expected, found)
                self.assertEqual(32, len(found))
        taken = {f"__t_wage_nocompen_total_ye_raw_{number}" for number in range(10)}
        found = export_do.raw_name("t_wage_nocompen_total_year", taken)
        self.assertEqual("__t_wage_nocompen_total_y_raw_10", found)
        self.assertEqual(32, len(found))


if __name__ == "__main__":
    unittest.main()

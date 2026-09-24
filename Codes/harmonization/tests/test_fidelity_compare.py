"""The comparison: agree, disagree with the ordered diff list, and
the none-of-those catch. Every number here is invented by hand."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness",
                CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fidelity  # noqa: E402

ENGINE = {"statistics_version": 2, "kind": "numeric", "rows": 10, "n": 8, "missing": 2, "by_category": {"0": 6, "1": 2},
          "missing_codes": {".": 1, ".a": 1}}

AGREEING = {"rows": 10.0, "n": 8.0, "missing": 2.0, "miss_dot": 1.0,
            "miss_a": 1.0, "miss_other": 0.0, "cat1": 6.0, "cat2": 2.0,
            "cat_other": 0.0}

NUMERIC = {"statistics_version": 2, "kind": "numeric", "rows": 8, "n": 8, "missing": 0, "by_category": {}, "min": 100.0,
           "max": 1000.0}


class TestTheComparison(unittest.TestCase):

    def test_equal_numbers_agree_with_no_diff(self):
        found = fidelity.compare(ENGINE, dict(AGREEING))
        self.assertTrue(found["agrees"])
        self.assertEqual([], found["diffs"])

    def test_disagreements_list_biggest_difference_first(self):
        stata = dict(AGREEING)
        stata["cat1"] = 5.0     # off by 1
        stata["n"] = 3.0        # off by 5
        stata["missing"] = 4.0  # off by 2
        found = fidelity.compare(ENGINE, stata)
        self.assertFalse(found["agrees"])
        self.assertEqual(
            [{"statistic": "n", "engine": 8, "stata": 3},
             {"statistic": "missing", "engine": 2, "stata": 4},
             {"statistic": "category 0", "engine": 6, "stata": 5}],
            found["diffs"])

    def test_a_code_the_engine_never_saw_reads_as_a_disagreement(self):
        stata = dict(AGREEING)
        stata["cat1"] = 4.0
        stata["cat_other"] = 2.0
        found = fidelity.compare(ENGINE, stata)
        self.assertFalse(found["agrees"])
        self.assertIn({"statistic": "rows in none of the observed "
                                    "categories",
                       "engine": 0, "stata": 2}, found["diffs"])

    def test_an_extended_code_stata_made_alone_is_caught(self):
        # The engine saw one .a; Stata produced a .b as well. The
        # total still differs, and miss_other names the stray count.
        stata = dict(AGREEING)
        stata["missing"] = 3.0
        stata["rows"] = 11.0
        stata["miss_other"] = 1.0
        found = fidelity.compare(ENGINE, stata)
        self.assertFalse(found["agrees"])
        self.assertIn({"statistic": "missing codes the engine never saw",
                       "engine": 0, "stata": 1}, found["diffs"])

    def test_a_real_compares_within_the_tolerance_and_not_exactly(self):
        stata = {"rows": 8.0, "n": 8.0, "missing": 0.0, "miss_dot": 0.0,
                 "miss_other": 0.0, "min": 100.00000000000001,
                 "max": 1000.0}
        self.assertTrue(fidelity.compare(NUMERIC, stata)["agrees"])
        stata["min"] = 100.1
        found = fidelity.compare(NUMERIC, stata)
        self.assertEqual([{"statistic": "min", "engine": 100.0,
                           "stata": 100.1}], found["diffs"])

    def test_a_dot_from_stata_never_reads_as_zero(self):
        stata = {"rows": 8.0, "n": 8.0, "missing": 0.0, "miss_dot": 0.0,
                 "miss_other": 0.0, "min": None, "max": 1000.0}
        found = fidelity.compare(NUMERIC, stata)
        self.assertFalse(found["agrees"])
        self.assertEqual({"statistic": "min", "engine": 100.0,
                          "stata": None}, found["diffs"][0])


if __name__ == "__main__":
    unittest.main()

"""The fidelity do-file writer: the golden file, the order, the
markers, and the refusals.

The golden text pins the whole do-file for the three-card fixture,
letter for letter: the use line, the dependency order (child depends
on age, so age runs first although child comes first in the input),
the marker lines, the missing split with the extended code, the
none-of-those counts, the weighted forms, and the absence of any
save. Every number the markers expect is the engine's own number from
``fidelity_fixtures.card_numbers``.
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fidelity  # noqa: E402
import fidelity_fixtures as fx  # noqa: E402
import stata_exec  # noqa: E402

GOLDEN = """\
* The fidelity run of harmonization step 4. Written by fidelity.py.
* This file verifies and saves nothing. Only prep-2's assembly saves datasets.
use "/fixture/assembled.dta", clear

display "GLD_FIDELITY age BEGIN"
gen age = age_raw
replace age = .a if age_raw == 99
quietly count
display "GLD_FIDELITY age rows " r(N)
quietly count if !mi(age)
display "GLD_FIDELITY age n " r(N)
quietly count if mi(age)
display "GLD_FIDELITY age missing " r(N)
quietly count if age == .
display "GLD_FIDELITY age miss_dot " r(N)
quietly count if age == .a
display "GLD_FIDELITY age miss_a " r(N)
quietly count if mi(age) & age != . & age != .a
display "GLD_FIDELITY age miss_other " r(N)
quietly summarize age
display "GLD_FIDELITY age min " %20.0g r(min)
display "GLD_FIDELITY age max " %20.0g r(max)
quietly summarize age
display "GLD_FIDELITY age mean " %20.0g r(mean)

display "GLD_FIDELITY wage BEGIN"
gen wage = wage_raw
quietly count
display "GLD_FIDELITY wage rows " r(N)
quietly count if !mi(wage)
display "GLD_FIDELITY wage n " r(N)
quietly count if mi(wage)
display "GLD_FIDELITY wage missing " r(N)
quietly count if wage == .
display "GLD_FIDELITY wage miss_dot " r(N)
quietly count if mi(wage) & wage != .
display "GLD_FIDELITY wage miss_other " r(N)
quietly summarize wage
display "GLD_FIDELITY wage min " %20.0g r(min)
display "GLD_FIDELITY wage max " %20.0g r(max)
quietly summarize wage
display "GLD_FIDELITY wage mean " %20.0g r(mean)
quietly summarize wage [aw=w]
display "GLD_FIDELITY wage wrows " r(N)
display "GLD_FIDELITY wage wmean " %20.0g r(mean)
quietly summarize w if !mi(wage) & !mi(w) & w > 0
display "GLD_FIDELITY wage sum_weights " %20.0g r(sum)

display "GLD_FIDELITY child BEGIN"
gen child = age < 15
label define childlab 0 "no" 1 "yes"
label values child childlab
quietly count
display "GLD_FIDELITY child rows " r(N)
quietly count if !mi(child)
display "GLD_FIDELITY child n " r(N)
quietly count if mi(child)
display "GLD_FIDELITY child missing " r(N)
quietly count if child == .
display "GLD_FIDELITY child miss_dot " r(N)
quietly count if mi(child) & child != .
display "GLD_FIDELITY child miss_other " r(N)
quietly count if child == 0
display "GLD_FIDELITY child cat1 " r(N)
quietly count if child == 1
display "GLD_FIDELITY child cat2 " r(N)
quietly count if !mi(child) & child != 0 & child != 1
display "GLD_FIDELITY child cat_other " r(N)
"""


class TestTheDoFileWriter(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.cards = fx.three_cards()
        cls.text = fidelity.fidelity_do_text(cls.cards,
                                             "/fixture/assembled.dta")

    def test_the_golden_do_file(self):
        self.assertEqual(GOLDEN, self.text)

    def test_age_runs_before_child_whatever_the_input_order(self):
        for order in ((0, 1, 2), (2, 1, 0), (1, 2, 0)):
            with self.subTest(order=order):
                cards = [self.cards[at] for at in order]
                text = fidelity.fidelity_do_text(cards, "/f/a.dta")
                self.assertLess(text.index('"GLD_FIDELITY age BEGIN"'),
                                text.index('"GLD_FIDELITY child BEGIN"'))

    def test_the_none_of_those_counts_are_measured(self):
        self.assertIn("quietly count if !mi(child) & child != 0 "
                      "& child != 1", self.text)
        self.assertIn("quietly count if mi(age) & age != . & age != .a",
                      self.text)

    def test_an_upstream_block_runs_first_and_is_not_measured(self):
        upstream = fx.approved_upstream()
        text = fidelity.fidelity_do_text(self.cards, "/f/a.dta",
                                         upstream=[upstream])
        self.assertLess(text.index('"GLD_FIDELITY one BEGIN"'),
                        text.index('"GLD_FIDELITY age BEGIN"'))
        self.assertNotIn("GLD_FIDELITY one rows", text)

    def test_an_unapproved_upstream_refuses(self):
        upstream = fx.approved_upstream()
        upstream["review"]["state"] = "pending"
        with self.assertRaises(ValueError) as caught:
            fidelity.fidelity_do_text(self.cards, "/f/a.dta",
                                      upstream=[upstream])
        self.assertIn("one is not approved", str(caught.exception))

    def test_a_missing_dependency_refuses_with_the_names(self):
        cards = copy.deepcopy(self.cards)
        child = next(c for c in cards if c["variable"] == "child")
        child["logic"]["depends_on"] = ["lstatus"]
        with self.assertRaises(ValueError) as caught:
            fidelity.fidelity_do_text(cards, "/f/a.dta")
        said = str(caught.exception)
        self.assertIn("child depends on lstatus", said)
        self.assertIn("no card in the run provides lstatus", said)

    def test_a_cycle_refuses_with_the_names(self):
        cards = copy.deepcopy(self.cards[:2])
        cards[0]["logic"]["depends_on"] = ["age"]
        cards[1]["logic"]["depends_on"] = ["child"]
        with self.assertRaises(ValueError) as caught:
            fidelity.fidelity_do_text(cards, "/f/a.dta")
        said = str(caught.exception)
        self.assertIn("cycle", said)
        self.assertIn("age", said)
        self.assertIn("child", said)

    def test_the_writer_never_emits_save(self):
        for word in ("save", "saveold", "export", "outfile", "outsheet"):
            for line in self.text.splitlines():
                self.assertFalse(
                    line.strip().lower().startswith(word),
                    f"the writer emitted a {word} line: {line}")
        self.assertEqual([], stata_exec.lint(self.text))

    def test_the_lint_refuses_an_injected_save(self):
        cards = copy.deepcopy(self.cards)
        cards[1]["logic"]["stata_block"] += '\nsave "evil.dta", replace'
        with self.assertRaises(ValueError) as caught:
            fidelity.fidelity_do_text(cards, "/f/a.dta")
        self.assertIn("lint refuses the fidelity do-file",
                      str(caught.exception))
        self.assertIn("save", str(caught.exception))
        flagged = stata_exec.lint(GOLDEN + 'save "evil.dta", replace\n')
        self.assertEqual(1, len(flagged))


if __name__ == "__main__":
    unittest.main()

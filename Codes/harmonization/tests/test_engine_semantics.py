"""The interpreter's Stata semantics and its subset boundary.

Every golden here is computed by hand in a comment next to its
assertion. The same traps also run against real Stata in
test_engine_stata_agreement.py; this file holds the hand numbers, the
refusals and the merge behavior, with no Stata needed.

One Stata fact the goldens document, measured in the agreement test:
missing is nonzero, so a missing condition is TRUE to if, to & and |,
to ! and to cond. The trap cuts both ways: "age > 98" catches a
missing age, and "1 if flag" also catches a missing flag.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import engine  # noqa: E402

N = np.nan
DOT = engine.DOT


def tokens(frame_column) -> list:
    """Numbers as numbers, missing as its literal, for easy goldens."""
    out = []
    for value in frame_column:
        if isinstance(value, str):
            out.append(value)
        elif engine._is_missing(np.float64(value)):
            out.append(engine.missing_token(float(value)))
        else:
            out.append(float(value))
    return out


def run(frame: pd.DataFrame, block, **kwargs) -> dict:
    return engine.execute(frame, block, **kwargs)


class TestTheMissingSortsHighTrap(unittest.TestCase):
    def test_the_trap_and_the_guarded_form(self):
        # age: 10, 99, . -> "age > 98" is true for 99 AND for the
        # missing age, because missing sorts high. The guarded form
        # adds "& age != ." and catches only 99.
        frame = pd.DataFrame({"age": [10, 99, N]})
        ran = run(frame, ["gen top = 1 if age > 98",
                          "gen top2 = 1 if age > 98 & age != ."])
        self.assertEqual([".", 1.0, 1.0], tokens(ran["frame"]["top"]))
        self.assertEqual([".", 1.0, "."], tokens(ran["frame"]["top2"]))

    def test_the_extended_codes_sort_above_the_dot(self):
        # x becomes .a on row 2 and stays . on row 3. Order: number
        # < . < .a, so "x > ." is 1 only for .a, and "x >= ." for both.
        frame = pd.DataFrame({"id": [1, 2, 3], "x": [5, 7, N]})
        ran = run(frame, ["replace x = .a if id == 2",
                          "gen above = x > .",
                          "gen at_least = x >= .",
                          "gen is_a = x == .a",
                          "gen m = mi(x)"])
        self.assertEqual([5.0, ".a", "."], tokens(ran["frame"]["x"]))
        self.assertEqual([0.0, 1.0, 0.0], tokens(ran["frame"]["above"]))
        self.assertEqual([0.0, 1.0, 1.0], tokens(ran["frame"]["at_least"]))
        self.assertEqual([0.0, 1.0, 0.0], tokens(ran["frame"]["is_a"]))
        self.assertEqual([0.0, 1.0, 1.0], tokens(ran["frame"]["m"]))


class TestArithmeticWithMissing(unittest.TestCase):
    def test_any_missing_operand_yields_the_dot(self):
        # x: 1, ., .a (made by the block); y: 2, 5, 4.
        # x + y: 3, ., .  (even .a collapses to the dot)
        # -x:   -1, ., .
        # y / z with z: 2, 0, 4: 1, ., 1  (division by zero is the dot)
        frame = pd.DataFrame({"id": [1, 2, 3], "x": [1, N, 7],
                              "y": [2, 5, 4], "z": [2, 0, 4]})
        ran = run(frame, ["replace x = .a if id == 3",
                          "gen s = x + y",
                          "gen neg = -x",
                          "gen q = y / z"])
        self.assertEqual([3.0, ".", "."], tokens(ran["frame"]["s"]))
        self.assertEqual([-1.0, ".", "."], tokens(ran["frame"]["neg"]))
        self.assertEqual([1.0, ".", 1.0], tokens(ran["frame"]["q"]))

    def test_power_follows_stata(self):
        # -2^2 is -(2^2) = -4: the power binds tighter than the minus.
        # (-8)^(1/3) is missing: a negative base with a fraction.
        # 0^-1 is missing.
        frame = pd.DataFrame({"a": [-8.0], "b": [0.0]})
        ran = run(frame, ["gen p = -2^2",
                          "gen frac = a^0.5",
                          "gen zneg = b^-1"])
        self.assertEqual([-4.0], tokens(ran["frame"]["p"]))
        self.assertEqual(["."], tokens(ran["frame"]["frac"]))
        self.assertEqual(["."], tokens(ran["frame"]["zneg"]))


class TestMissingIsTrue(unittest.TestCase):
    def test_if_and_the_logical_operators(self):
        # flag: 0, 1, . -> "if flag" takes rows 2 and 3, because
        # missing is nonzero and nonzero is true.
        # flag & 1: 0, 1, 1.  flag | 0: 0, 1, 1.  !flag: 1, 0, 0.
        frame = pd.DataFrame({"flag": [0, 1, N], "one": [1, 1, 1],
                              "zero": [0, 0, 0]})
        ran = run(frame, ["gen t = 1 if flag",
                          "gen a = flag & one",
                          "gen o = flag | zero",
                          "gen n = !flag"])
        self.assertEqual([".", 1.0, 1.0], tokens(ran["frame"]["t"]))
        self.assertEqual([0.0, 1.0, 1.0], tokens(ran["frame"]["a"]))
        self.assertEqual([0.0, 1.0, 1.0], tokens(ran["frame"]["o"]))
        self.assertEqual([1.0, 0.0, 0.0], tokens(ran["frame"]["n"]))

    def test_cond_with_a_missing_condition(self):
        # cond(flag, 1, 0): missing flag is true, so the first branch.
        # cond(flag, 1, 0, 9): the fourth argument takes the missing.
        frame = pd.DataFrame({"flag": [0, 1, N]})
        ran = run(frame, ["gen c3 = cond(flag, 1, 0)",
                          "gen c4 = cond(flag, 1, 0, 9)"])
        self.assertEqual([0.0, 1.0, 1.0], tokens(ran["frame"]["c3"]))
        self.assertEqual([0.0, 1.0, 9.0], tokens(ran["frame"]["c4"]))


class TestInlistAndInrange(unittest.TestCase):
    def test_inlist_matches_by_plain_equality_missing_included(self):
        # x: 1, 5, ., .a. inlist(x, 1, .) matches 1 and the dot, not
        # .a. inlist(x, .a) matches only .a.
        frame = pd.DataFrame({"id": [1, 2, 3, 4], "x": [1, 5, N, N]})
        ran = run(frame, ["replace x = .a if id == 4",
                          "gen a = inlist(x, 1, .)",
                          "gen b = inlist(x, .a)"])
        self.assertEqual([1.0, 0.0, 1.0, 0.0], tokens(ran["frame"]["a"]))
        self.assertEqual([0.0, 0.0, 0.0, 1.0], tokens(ran["frame"]["b"]))

    def test_inrange_with_missing(self):
        # age: 10, 25, 40, . and Stata's ordered rules:
        # inrange(age, 20, 30): 0, 1, 0, 0  (a missing value is never
        #   in a closed range)
        # inrange(age, ., 30):  1, 1, 0, 0  (a missing low bound means
        #   "at most 30")
        # inrange(age, 20, .):  0, 1, 1, 0  (a missing high bound means
        #   "at least 20", and the missing age still fails)
        # note the trap: "age >= 20" would be TRUE for the missing age.
        frame = pd.DataFrame({"age": [10, 25, 40, N]})
        ran = run(frame, ["gen band = inrange(age, 20, 30)",
                          "gen low = inrange(age, ., 30)",
                          "gen high = inrange(age, 20, .)",
                          "gen trap = age >= 20"])
        self.assertEqual([0.0, 1.0, 0.0, 0.0], tokens(ran["frame"]["band"]))
        self.assertEqual([1.0, 1.0, 0.0, 0.0], tokens(ran["frame"]["low"]))
        self.assertEqual([0.0, 1.0, 1.0, 0.0], tokens(ran["frame"]["high"]))
        self.assertEqual([0.0, 1.0, 1.0, 1.0], tokens(ran["frame"]["trap"]))


class TestStringsAndStorage(unittest.TestCase):
    def test_string_equality_and_the_empty_missing(self):
        # name: "ann", "", "bob". "" is the string missing: mi() sees
        # it, and == compares it as a plain value.
        frame = pd.DataFrame({"name": ["ann", "", "bob"]})
        ran = run(frame, ['gen isann = name == "ann"',
                          "gen m = mi(name)",
                          'gen who = cond(name == "ann", "her", "other")'])
        self.assertEqual([1.0, 0.0, 0.0], tokens(ran["frame"]["isann"]))
        self.assertEqual([0.0, 1.0, 0.0], tokens(ran["frame"]["m"]))
        self.assertEqual(["her", "other", "other"],
                         list(ran["frame"]["who"]))

    def test_the_default_gen_stores_float(self):
        # gen f = 0.1 stores single precision, as Stata's default gen
        # does, so a later "f == 0.1" against the double literal is 0.
        # gen double d = 0.1 keeps the double and compares equal.
        frame = pd.DataFrame({"one": [1.0]})
        ran = run(frame, ["gen f = 0.1",
                          "gen double d = 0.1",
                          "gen feq = f == 0.1",
                          "gen deq = d == 0.1"])
        self.assertEqual([0.0], tokens(ran["frame"]["feq"]))
        self.assertEqual([1.0], tokens(ran["frame"]["deq"]))

    def test_the_rounding_functions(self):
        # v: 2.5, -2.5, -2.51, 7. By hand, as real Stata measured:
        # round(v):    3, -2, -3, 7   (a half rounds up)
        # int(v):      2, -2, -2, 7   (truncation toward zero)
        # floor(v):    2, -3, -3, 7
        # ceil(v):     3, -2, -2, 7
        # abs(v):    2.5, 2.5, 2.51, 7 -- stored float by the default
        #   gen, so 2.51 lands as float32(2.51), as Stata stores it
        # round(v, 10): 0, -0, -0, 10
        frame = pd.DataFrame({"v": [2.5, -2.5, -2.51, 7]})
        ran = run(frame, ["gen r = round(v)", "gen i = int(v)",
                          "gen f = floor(v)", "gen c = ceil(v)",
                          "gen a = abs(v)", "gen r10 = round(v, 10)"])
        self.assertEqual([3.0, -2.0, -3.0, 7.0], tokens(ran["frame"]["r"]))
        self.assertEqual([2.0, -2.0, -2.0, 7.0], tokens(ran["frame"]["i"]))
        self.assertEqual([2.0, -3.0, -3.0, 7.0], tokens(ran["frame"]["f"]))
        self.assertEqual([3.0, -2.0, -2.0, 7.0], tokens(ran["frame"]["c"]))
        self.assertEqual([2.5, 2.5, float(np.float32(2.51)), 7.0],
                         tokens(ran["frame"]["a"]))
        self.assertEqual([0.0, 0.0, 0.0, 10.0],
                         [abs(value) for value in
                          tokens(ran["frame"]["r10"])])

    def test_int_passes_an_extended_missing_through(self):
        # Real Stata measured: int(.a) is .a, but .a + 1 is the dot.
        # 3.7 lands as float32(3.7): the default gen stores float.
        frame = pd.DataFrame({"id": [1, 2], "x": [2.7, N]})
        ran = run(frame, ["replace x = .a if id == 2",
                          "gen i = int(x)",
                          "gen p = x + 1"])
        self.assertEqual([2.0, ".a"], tokens(ran["frame"]["i"]))
        self.assertEqual([float(np.float32(3.7)), "."],
                         tokens(ran["frame"]["p"]))


class TestReplaceAndIfQualifiers(unittest.TestCase):
    def test_replace_touches_only_the_qualified_rows(self):
        # wage: 100, 200, 300; replace to 0 where wage > 150 leaves
        # row 1 alone.
        frame = pd.DataFrame({"wage": [100, 200, 300]})
        ran = run(frame, ["replace wage = 0 if wage > 150"])
        self.assertEqual([100.0, 0.0, 0.0], tokens(ran["frame"]["wage"]))
        self.assertEqual(["wage"], ran["columns_changed"])
        self.assertEqual([], ran["columns_created"])

    def test_gen_with_if_leaves_the_other_rows_missing(self):
        frame = pd.DataFrame({"x": [1, 2, 3]})
        ran = run(frame, ["gen y = x * 10 if x >= 2"])
        self.assertEqual([".", 20.0, 30.0], tokens(ran["frame"]["y"]))


class TestTheSubsetBoundary(unittest.TestCase):
    """Every refused construct refuses with its line named. The
    engine never skips a line silently."""

    FRAME = pd.DataFrame({"age": [1, 2], "wage": [3, 4]})

    def refusal(self, block) -> str:
        with self.assertRaises(engine.Refusal) as caught:
            run(self.FRAME.copy(), block)
        return caught.exception.sentence

    def test_row_droppers_are_refused(self):
        for line in ("drop if age > 1", "keep if age > 1",
                     "duplicates drop"):
            with self.subTest(line=line):
                sentence = self.refusal(["gen x = 1", line])
                self.assertIn("line 2", sentence)
                self.assertIn("row set", sentence)

    def test_commands_outside_the_subset_are_refused(self):
        for line in ("bysort age: gen n = _n",
                     "egen total = sum(wage)",
                     "sort age",
                     "summarize wage",
                     "recode age (1 = 2)"):
            with self.subTest(line=line):
                sentence = self.refusal([line])
                self.assertIn("line 1", sentence)
                self.assertIn("subset", sentence)

    def test_gen_of_an_existing_column_is_refused(self):
        sentence = self.refusal(["gen age = 1"])
        self.assertIn("line 1", sentence)
        self.assertIn("already defined", sentence)

    def test_replace_of_an_absent_column_is_refused(self):
        sentence = self.refusal(["replace height = 1"])
        self.assertIn("line 1", sentence)
        self.assertIn("does not exist", sentence)

    def test_string_against_number_is_refused(self):
        sentence = self.refusal(['gen bad = age == "old"'])
        self.assertIn("line 1", sentence)
        self.assertIn("string", sentence)

    def test_an_unknown_function_is_refused(self):
        # This test used strlen() before the engine learned the
        # string tools. regexm() stays outside the subset.
        sentence = self.refusal(['gen bad = regexm(age, "1")'])
        self.assertIn("line 1", sentence)
        self.assertIn("regexm()", sentence)

    def test_strlen_of_a_number_is_refused(self):
        sentence = self.refusal(["gen bad = strlen(age)"])
        self.assertIn("line 1", sentence)
        self.assertIn("strlen()", sentence)
        self.assertIn("string", sentence)

    def test_an_unknown_variable_is_refused(self):
        sentence = self.refusal(["gen bad = height + 1"])
        self.assertIn("line 1", sentence)
        self.assertIn("height", sentence)

    def test_a_block_comment_is_refused(self):
        sentence = self.refusal(["gen x = 1 /* why */"])
        self.assertIn("line 1", sentence)

    def test_drop_of_a_data_column_is_refused(self):
        sentence = self.refusal(["drop age"])
        self.assertIn("line 1", sentence)
        self.assertIn("helper", sentence)

    def test_keep_that_removes_data_columns_is_refused(self):
        sentence = self.refusal(["gen x = 1", "keep x"])
        self.assertIn("line 2", sentence)
        self.assertIn("age", sentence)

    def test_drop_of_a_helper_the_block_created_is_allowed(self):
        ran = run(self.FRAME.copy(),
                  ["gen helper = age * 2",
                   "gen final = helper + 1",
                   "drop helper"])
        self.assertEqual(["final"], ran["columns_created"])
        self.assertNotIn("helper", ran["frame"].columns)

    def test_an_unknown_merge_option_is_refused(self):
        sentence = self.refusal(
            ['merge m:1 age using "cw.dta", update'])
        self.assertIn("line 1", sentence)
        self.assertIn("update", sentence)


class TestMerge(unittest.TestCase):
    MASTER = pd.DataFrame({"code": [1, 2, 2, 4], "wage": [10, 20, 30, 40]})
    USING = pd.DataFrame({"code": [1, 2, 3], "grp": [10, 20, 30]})

    def test_bare_merge_refuses_instead_of_silently_dropping_using_rows(self):
        for options in ("", ", nogen"):
            with self.subTest(options=options), self.assertRaises(engine.Refusal) as caught:
                run(self.MASTER, 'merge m:1 code using "cw.dta"' + options,
                    using={"cw.dta": self.USING})
            self.assertIn("keep(master match)", caught.exception.sentence)
            self.assertIn("using-only", caught.exception.sentence)

    def test_the_merge_brings_the_using_columns(self):
        # code 4 has no using row: grp stays missing and _merge is 1.
        # The row set never changes; using-only code 3 adds no row.
        ran = run(self.MASTER.copy(),
                  ['merge m:1 code using "cw.dta", keep(master match)'],
                  using={"cw.dta": self.USING})
        self.assertEqual(4, len(ran["frame"]))
        self.assertEqual([10.0, 20.0, 20.0, "."],
                         tokens(ran["frame"]["grp"]))
        self.assertEqual([3.0, 3.0, 3.0, 1.0],
                         tokens(ran["frame"]["_merge"]))
        self.assertEqual(["grp", "_merge"], ran["columns_created"])

    def test_nogen_leaves_the_merge_column_out(self):
        ran = run(self.MASTER.copy(),
                  ['merge m:1 code using "cw.dta", '
                   "keep(master match) nogen"],
                  using={"cw.dta": self.USING})
        self.assertNotIn("_merge", ran["frame"].columns)

    def test_a_non_unique_using_side_is_refused_with_counts(self):
        doubled = pd.DataFrame({"code": [1, 1, 2], "grp": [10, 11, 20]})
        with self.assertRaises(engine.Refusal) as caught:
            run(self.MASTER.copy(),
                ['merge m:1 code using "cw.dta", keep(master match)'],
                using={"cw.dta": doubled})
        sentence = caught.exception.sentence
        self.assertIn("line 1", sentence)
        self.assertIn("not unique", sentence)
        self.assertIn("2 of 3 rows", sentence)

    def test_the_inventory_is_an_allow_list(self):
        with self.assertRaises(engine.Refusal) as caught:
            run(self.MASTER.copy(),
                ['merge m:1 code using "`path_in_stata\'/other.dta", keep(master match)'],
                using={"cw.dta": self.USING}, inventory=["cw.dta"])
        self.assertIn("not in the crosswalk inventory",
                      caught.exception.sentence)
        ran = run(self.MASTER.copy(),
                  ['merge m:1 code using "`path_in_stata\'/cw.dta", keep(master match)'],
                  using={"cw.dta": self.USING}, inventory=["cw.dta"])
        self.assertIn("grp", ran["frame"].columns)


class TestLabelsAndLines(unittest.TestCase):
    def test_labels_are_recorded_with_no_data_effect(self):
        frame = pd.DataFrame({"sex": [1, 2, 1]})
        ran = run(frame, ["gen female = sex == 2",
                          'label define yn 0 "no" 1 "yes"',
                          "label values female yn",
                          'label var female "Female"'])
        self.assertEqual({"0": "no", "1": "yes"},
                         ran["labels"]["definitions"]["yn"])
        self.assertEqual("yn", ran["labels"]["values"]["female"])
        self.assertEqual("Female", ran["labels"]["variables"]["female"])
        self.assertEqual([0.0, 1.0, 0.0], tokens(ran["frame"]["female"]))

    def test_a_label_redefined_without_replace_is_refused(self):
        frame = pd.DataFrame({"x": [1]})
        with self.assertRaises(engine.Refusal) as caught:
            run(frame, ['label define yn 1 "yes"',
                        'label define yn 1 "aye"'])
        self.assertIn("line 2", caught.exception.sentence)

    def test_comments_and_markers_carry_no_code(self):
        frame = pd.DataFrame({"age": [97, 99]})
        block = ("*<_age_>\n"
                 "* a comment line\n"
                 "// another\n"
                 "gen top = 1 if age > 98   // the trap on purpose\n"
                 "gen doubled = ///\n"
                 "    age * 2\n"
                 "*</_age_>\n")
        ran = run(frame, block)
        self.assertEqual([".", 1.0], tokens(ran["frame"]["top"]))
        self.assertEqual([194.0, 198.0], tokens(ran["frame"]["doubled"]))

    def test_a_refusal_names_the_line_of_the_block_as_given(self):
        # The bad line is physical line 4 of the block.
        block = ("* header\n"
                 "gen x = 1\n"
                 "\n"
                 "drop if x == 1\n")
        with self.assertRaises(engine.Refusal) as caught:
            run(pd.DataFrame({"age": [1]}), block)
        self.assertIn("line 4", caught.exception.sentence)


if __name__ == "__main__":
    unittest.main()

"""The engine's Stata string tools, corner by corner.

Every golden here is a value real Stata printed in a guarded scratch
run on 2026-09-24 (string(), substr(), strlen(), + concatenation and
tostring, on /Applications/Stata StataMP). The same tools also run
against real Stata in test_engine_stata_agreement.py; this file holds
the hand-checked goldens and the refusals, with no Stata needed.

The measured facts the goldens lock:

* string(.) is "." and string(.a) is ".a", under every format;
* string(1234567) is "1234567" but string(12345678) is "1.23e+07":
  the default format holds seven significant digits;
* string(0.1) is ".1": the default format drops the leading zero,
  but "%9.2f" keeps it, so string(1/3, "%9.2f") is "0.33";
* string(2.5, "%9.0f") is "2": the f formats round a half to even;
* string(5, "%03.0f") is "005" and string(-5, "%03.0f") is "-05";
* substr is 1-based; a negative start counts from the end; start 0,
  a start past either end and a zero or negative length give "";
* the missing string is "", and "" + "a" is "a";
* real() trims finite numeric text and maps invalid text to numeric missing;
* tostring renders "5", "-5", "2.5" and "." and refuses a value it
  cannot convert reversibly, as Stata refuses without force.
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


def run(frame: pd.DataFrame, block, **kwargs) -> dict:
    return engine.execute(frame, block, **kwargs)


class TestStringOfANumber(unittest.TestCase):
    def test_the_default_format(self):
        # Measured: 5 -> "5", -5 -> "-5", 2.5 -> "2.5", . -> ".",
        # 1234567 -> "1234567", 12345678 -> "1.23e+07", 0.1 -> ".1",
        # 1/3 -> ".3333333", -1/3 -> "-.3333333", 0 -> "0".
        frame = pd.DataFrame({"x": [5, -5, 2.5, N, 1234567, 12345678,
                                    0.1, 0]})
        ran = run(frame, ["gen s = string(x)"])
        self.assertEqual(["5", "-5", "2.5", ".", "1234567", "1.23e+07",
                          ".1", "0"], list(ran["frame"]["s"]))

    def test_the_default_format_on_a_fraction(self):
        # x is a double column, so 1/3 keeps double precision.
        frame = pd.DataFrame({"one": [1.0, 1.0]})
        ran = run(frame, ["gen double t = 1/3",
                          "gen s = string(t)",
                          "gen sneg = string(-t)"])
        self.assertEqual([".3333333", ".3333333"],
                         list(ran["frame"]["s"]))
        self.assertEqual(["-.3333333", "-.3333333"],
                         list(ran["frame"]["sneg"]))

    def test_the_extended_missing_keeps_its_token(self):
        frame = pd.DataFrame({"id": [1, 2], "x": [7.0, N]})
        ran = run(frame, ["replace x = .a if id == 2",
                          "gen s = string(x)",
                          "gen sf = string(x, \"%03.0f\")"])
        self.assertEqual(["7", ".a"], list(ran["frame"]["s"]))
        self.assertEqual(["007", ".a"], list(ran["frame"]["sf"]))

    def test_the_zero_padded_format(self):
        # Measured: 5 -> "005", -5 -> "-05" (the sign takes one of
        # the padded places), 12345 -> "12345" (width never cuts),
        # . -> ".".
        frame = pd.DataFrame({"x": [5, -5, 12345, N]})
        ran = run(frame, ['gen s = string(x, "%03.0f")'])
        self.assertEqual(["005", "-05", "12345", "."],
                         list(ran["frame"]["s"]))

    def test_the_f_format_rounds_a_half_to_even_and_trims(self):
        # Measured: string(2.5, "%9.0f") is "2", string(3.5, "%9.0f")
        # is "4", and the blank padding of the width is stripped.
        frame = pd.DataFrame({"x": [2.5, 3.5, -2.5, 0.5, 1.5]})
        ran = run(frame, ['gen s = string(x, "%9.0f")'])
        self.assertEqual(["2", "4", "-2", "0", "2"],
                         list(ran["frame"]["s"]))

    def test_the_two_decimal_format_keeps_the_leading_zero(self):
        # Measured: string(1/3, "%9.2f") is "0.33", unlike the
        # default format's ".3333333"; "%09.2f" of 2.5 is
        # "000002.50".
        frame = pd.DataFrame({"one": [1.0]})
        ran = run(frame, ["gen double t = 1/3",
                          'gen s = string(t, "%9.2f")',
                          'gen z = string(2.5, "%09.2f")'])
        self.assertEqual(["0.33"], list(ran["frame"]["s"]))
        self.assertEqual(["000002.50"], list(ran["frame"]["z"]))


class TestConcatenationAndSubstr(unittest.TestCase):
    def test_the_missing_string_concatenates_as_empty(self):
        # Measured: "" + "a" is "a". name row 2 is the missing "".
        frame = pd.DataFrame({"name": ["ann", "", "bob"]})
        ran = run(frame, ['gen tagged = name + "-x"',
                          'gen lead = "" + name'])
        self.assertEqual(["ann-x", "-x", "bob-x"],
                         list(ran["frame"]["tagged"]))
        self.assertEqual(["ann", "", "bob"], list(ran["frame"]["lead"]))

    def test_substr_measured_corner_by_corner(self):
        # Measured on "abcde": (2,2) "bc"; (-2,2) "de"; (4,10) "de";
        # (0,2) ""; (2,0) ""; (2,-1) ""; (-3,2) "cd"; (-3,10) "cde";
        # (7,2) ""; a missing start ""; a missing length reads to the
        # end, "bcde". On "ab": (-5,2) "". On "": (1,1) "".
        frame = pd.DataFrame({"s": ["abcde", "ab", ""]})
        cases = [
            ("a", "substr(s, 2, 2)", ["bc", "b", ""]),
            ("b", "substr(s, -2, 2)", ["de", "ab", ""]),
            ("c", "substr(s, 4, 10)", ["de", "", ""]),
            ("d", "substr(s, 0, 2)", ["", "", ""]),
            ("e", "substr(s, 2, 0)", ["", "", ""]),
            ("f", "substr(s, 2, -1)", ["", "", ""]),
            ("g", "substr(s, -3, 2)", ["cd", "", ""]),
            ("h", "substr(s, -5, 2)", ["ab", "", ""]),
            ("i", "substr(s, 7, 2)", ["", "", ""]),
            ("j", "substr(s, ., 2)", ["", "", ""]),
            ("k", "substr(s, 2, .)", ["bcde", "b", ""]),
        ]
        block = [f"gen {name} = {expr}" for name, expr, _ in cases]
        ran = run(frame, block)
        for name, expr, want in cases:
            with self.subTest(expr=expr):
                self.assertEqual(want, list(ran["frame"][name]))

    def test_strlen(self):
        # Measured: strlen("abc") is 3 and strlen("") is 0.
        frame = pd.DataFrame({"s": ["abc", "", "abcde"]})
        ran = run(frame, ["gen n = strlen(s)"])
        self.assertEqual([3.0, 0.0, 5.0], list(ran["frame"]["n"]))


class TestGenStrAndTostring(unittest.TestCase):
    def test_gen_str_stores_a_declared_string(self):
        frame = pd.DataFrame({"digit": ["1", "2"]})
        ran = run(frame, ["gen str2 copy = digit",
                          'gen str tag = digit + "x"'])
        self.assertEqual(["1", "2"], list(ran["frame"]["copy"]))
        self.assertEqual(["1x", "2x"], list(ran["frame"]["tag"]))

    def test_tostring_replace_on_integers_and_missing(self):
        # Measured: 5 -> "5", -5 -> "-5", 2.5 -> "2.5", . -> ".",
        # .b -> ".b".
        frame = pd.DataFrame({"id": [1, 2, 3, 4, 5],
                              "x": [5.0, -5.0, 2.5, N, N]})
        ran = run(frame, ["replace x = .b if id == 5",
                          "tostring x, replace"])
        self.assertEqual(["5", "-5", "2.5", ".", ".b"],
                         list(ran["frame"]["x"]))
        self.assertEqual(["x"], ran["columns_changed"])

    def test_tostring_then_string_comparison_works(self):
        frame = pd.DataFrame({"w": [1.0, 2.0, 1.0]})
        ran = run(frame, ["tostring w, replace",
                          'gen one = w == "1"'])
        self.assertEqual([1.0, 0.0, 1.0], list(ran["frame"]["one"]))


class TestRealOfAString(unittest.TestCase):
    def test_finite_numeric_text_is_converted_and_invalid_text_is_missing(self):
        frame = pd.DataFrame({
            "raw": ["42", " 17 ", "+3", "1e2", ".5", "", "DK",
                    "1,000", "1e999"],
        })
        ran = run(frame, ["gen double parsed = real(raw)"])
        values = ran["frame"]["parsed"].to_numpy()
        np.testing.assert_array_equal(values[:5],
                                      [42.0, 17.0, 3.0, 100.0, 0.5])
        self.assertTrue(np.all(values[5:] == engine.DOT))

    def test_real_requires_one_string_argument(self):
        frame = pd.DataFrame({"number": [42.0], "raw": ["42"]})
        for line, expected in (
                ("gen bad = real(number)", "needs a string"),
                ("gen bad = real()", "takes one argument"),
                ("gen bad = real(raw, raw)", "takes one argument")):
            with self.subTest(line=line):
                with self.assertRaises(engine.Refusal) as caught:
                    run(frame, [line])
                self.assertIn(expected, caught.exception.sentence)


class TestDestringInPlace(unittest.TestCase):
    def test_bare_replace_converts_numeric_text_and_empty_strings(self):
        frame = pd.DataFrame({
            "raw": ["42", " 17 ", "+3", "1e2", ".5", ""],
        })
        ran = run(frame, ["destring raw, replace"])
        values = ran["frame"]["raw"].to_numpy()
        np.testing.assert_array_equal(values[:5],
                                      [42.0, 17.0, 3.0, 100.0, 0.5])
        self.assertEqual(values[5], engine.DOT)
        self.assertEqual(ran["columns_changed"], ["raw"])
        self.assertEqual(ran["columns_created"], [])

    def test_a_placeholder_can_be_cleared_before_destring(self):
        frame = pd.DataFrame({"age": ["42", "DK", ""]})
        ran = run(frame, [
            'replace age = "" if age == "DK"',
            "destring age, replace",
        ])
        np.testing.assert_array_equal(
            ran["frame"]["age"].to_numpy(),
            [42.0, engine.DOT, engine.DOT])
        self.assertEqual(ran["columns_changed"], ["age"])

    def test_nonempty_invalid_text_refuses_the_whole_conversion(self):
        frame = pd.DataFrame({"age": ["42", "DK", "17"]})
        with self.assertRaises(engine.Refusal) as caught:
            run(frame, ["destring age, replace"])
        self.assertIn("line 1", caught.exception.sentence)
        self.assertIn("1 nonempty value", caught.exception.sentence)
        self.assertIn("not finite numeric text", caught.exception.sentence)

    def test_other_forms_and_options_are_refused(self):
        frame = pd.DataFrame({"age": ["42"]})
        cases = (
            ("destring age", "form is destring NAME, replace"),
            ("destring age, force", "only the bare replace option"),
            ("destring age, replace force", "only the bare replace option"),
            ('destring age, replace ignore(",")',
             "only the bare replace option"),
        )
        for line, expected in cases:
            with self.subTest(line=line):
                with self.assertRaises(engine.Refusal) as caught:
                    run(frame, [line])
                self.assertIn(expected, caught.exception.sentence)

    def test_numeric_input_and_missing_variable_are_refused(self):
        for frame, line, expected in (
                (pd.DataFrame({"age": [42.0]}),
                 "destring age, replace", "already numeric"),
                (pd.DataFrame({"other": ["42"]}),
                 "destring age, replace", "does not exist")):
            with self.subTest(line=line, expected=expected):
                with self.assertRaises(engine.Refusal) as caught:
                    run(frame, [line])
                self.assertIn(expected, caught.exception.sentence)


class TestTheMotivatingBlock(unittest.TestCase):
    """The GEO 2024 case the owner ruled on: a text hhid and pid."""

    def test_hhid_and_pid_build_from_the_ids(self):
        frame = pd.DataFrame({"UID": [101, 102, 103],
                              "MemberNo": [1, 2, 12]})
        ran = run(frame, [
            "gen hhid = string(UID)",
            'gen pid = string(UID) + "-" + string(MemberNo, "%02.0f")',
        ])
        self.assertEqual(["101", "102", "103"],
                         list(ran["frame"]["hhid"]))
        self.assertEqual(["101-01", "102-02", "103-12"],
                         list(ran["frame"]["pid"]))
        made = engine.stats(ran["frame"], "pid")
        self.assertEqual("string", made["kind"])
        self.assertEqual(3, made["n"])
        self.assertEqual(0, made["missing"])


class TestTheStringRefusals(unittest.TestCase):
    """The untaught stays refused, with the line named."""

    FRAME = pd.DataFrame({"age": [1, 2], "name": ["a", "b"]})

    def refusal(self, block) -> str:
        with self.assertRaises(engine.Refusal) as caught:
            run(self.FRAME.copy(), block)
        return caught.exception.sentence

    def test_a_string_to_number_comparison_still_refuses(self):
        # This refusal caught a real fault on GEO and must stay.
        sentence = self.refusal(['gen bad = age == "old"'])
        self.assertIn("line 1", sentence)
        self.assertIn("string", sentence)

    def test_a_string_plus_a_number_refuses(self):
        for line in ('gen bad = name + 1', 'gen bad = 1 + name'):
            with self.subTest(line=line):
                sentence = self.refusal([line])
                self.assertIn("line 1", sentence)
                self.assertIn("string", sentence)

    def test_an_unknown_format_refuses(self):
        sentence = self.refusal(['gen bad = string(age, "%tdCCYY")'])
        self.assertIn("line 1", sentence)
        self.assertIn("%tdCCYY", sentence)

    def test_a_computed_format_refuses(self):
        sentence = self.refusal(['gen bad = string(age, name)'])
        self.assertIn("line 1", sentence)
        self.assertIn("quoted literal", sentence)

    def test_string_of_a_string_refuses(self):
        sentence = self.refusal(['gen bad = string(name)'])
        self.assertIn("line 1", sentence)
        self.assertIn("string()", sentence)

    def test_substr_of_a_number_refuses(self):
        sentence = self.refusal(["gen bad = substr(age, 1, 1)"])
        self.assertIn("line 1", sentence)
        self.assertIn("substr()", sentence)

    def test_tostring_force_refuses(self):
        sentence = self.refusal(["tostring age, replace force"])
        self.assertIn("line 1", sentence)
        self.assertIn("force", sentence)

    def test_tostring_without_replace_refuses(self):
        sentence = self.refusal(["tostring age"])
        self.assertIn("line 1", sentence)
        self.assertIn("tostring", sentence)

    def test_tostring_of_an_irreversible_value_refuses(self):
        # gen f = 0.1 stores float, and real(".1") is not that float,
        # so real Stata says "cannot be converted reversibly; no
        # replace". The engine refuses instead of running a no-op.
        with self.assertRaises(engine.Refusal) as caught:
            run(pd.DataFrame({"x": [0.1]}),
                ["gen f = x", "tostring f, replace"])
        self.assertIn("line 2", caught.exception.sentence)
        self.assertIn("reversibly", caught.exception.sentence)

    def test_tostring_of_a_string_column_refuses(self):
        sentence = self.refusal(["tostring name, replace"])
        self.assertIn("line 1", sentence)
        self.assertIn("already", sentence)

    def test_an_untaught_string_function_refuses(self):
        for line in ('gen bad = upper(name)',
                     'gen bad = subinstr(name, "a", "b", 1)',
                     'gen bad = trim(name)'):
            with self.subTest(line=line):
                sentence = self.refusal([line])
                self.assertIn("line 1", sentence)
                self.assertIn("subset", sentence)


if __name__ == "__main__":
    unittest.main()

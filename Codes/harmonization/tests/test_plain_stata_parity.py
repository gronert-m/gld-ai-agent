"""Stata runs the plain block and the compiled block of each kind on the same rows.

Added (2026-10-28, readable code). Owner, 2026-10-26: "why we cannot
automatically create readable version of the code". Set GLD_STATA_EXE to a
Stata console executable. For each case, one do-file makes the invented
rows, runs the plain block and asserts each row, then makes the rows again,
runs the compiled block (_plain_lines patched to None) and asserts each row.
The reference rows come from the Python executor, which never reads a block.
The executor does not run a crosswalk, a band imputation or the expression
form, so those cases give their reference rows by hand, from the rule of the
case. Each case also changes one expected value in each form, and Stata must
refuse it (r(9), "assertion is false"), so the check can fail.

Three cases hold the value change of the plain form. A universe test on ""
now reads as a blank, as the approved route forms read it:

- On rows of "" the plain rows equal the executor rows. The compiled form
  never matched the test, so it gives no value to any row.
- On a row of spaces only, Stata reads the spaces as a value, and the
  executor reads them as a blank. So the plain form and the compiled form
  give the row no value, and the executor gives it a value. The test holds
  that known gap.
- A universe test on a text of three spaces reads as a blank too. The plain
  form gives a value to the rows of "", and the compiled form gives a value
  to the rows of three spaces. The executor gives a value to both.

The fixture of each kind is in plain_writer_fixtures.py. Every column, code
and value is invented. No model call and no network call happen.
"""
from __future__ import annotations

import copy
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, NamedTuple
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plain_writer_fixtures as fx  # noqa: E402
import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
from test_plain_writer import compiled_marks  # noqa: E402
from test_template_adapter import render  # noqa: E402

PASSED = "PLAIN_PARITY_PASSED"
ROWS = 60
NAN = float("nan")


def blank(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) \
        or value == ""


def column(seed: int, options: list) -> list:
    pick = random.Random(seed)
    return [pick.choice(options) for _ in range(ROWS)]


class Case(NamedTuple):
    """One case. ``expected`` gives the reference rows by hand (None: the
    executor). ``compiled_expected`` gives the rows of the compiled form
    when they differ from the plain rows. ``render_types`` gives the column
    types of the render (None: ``types``)."""
    name: str
    proposal: Callable[[], dict]
    columns: Callable[[], dict]
    types: dict
    render_types: dict | None = None
    extra: dict = {}
    expected: Callable[[dict], list] | None = None
    compiled_expected: Callable[[dict], list] | None = None


def lstatus_rows(seed: int) -> list:
    return column(seed, [1.0, 1.0, 1.0, 2.0, NAN])


def hours_rows(seed: int = 1, *, extra: dict | None = None) -> dict:
    columns = {"hours": column(seed, [0.0, 12.0, 40.0, 99.0, NAN, 37.5]),
               "worked": column(seed + 1, [1.0, 2.0, NAN]),
               "seek": column(seed + 2, [1.0, 2.0, NAN]),
               "lstatus": lstatus_rows(seed + 3)}
    columns.update(extra or {})
    return columns


def text_universe_rows(spaces: bool) -> dict:
    """The rows of the "" case: form is "" or "a", and with ``spaces`` one
    row in five holds three spaces."""
    forms = ["", "a", "   "] if spaces else ["", "a"]
    return {"hours": column(31, [40.0, 12.0, NAN]), "form": column(32, forms),
            "lstatus": [1.0] * ROWS}


def crosswalk_rule(scoped: bool):
    table = {"health": "8610", "farm": "0111", "crops": "0111"}

    def rule(columns):
        return ["" if blank(raw) or columns["lstatus"][row] != 1
                or (scoped and columns["worked"][row] != 1)
                else table.get(raw, "")
                for row, raw in enumerate(columns["raw_value"])]
    return rule


def crosswalk_rows(seed: int) -> dict:
    return {"raw_value": column(seed, ["health", "farm", "crops", "other", ""]),
            "worked": column(seed + 1, [1.0, 2.0, NAN]),
            "lstatus": lstatus_rows(seed + 2)}


def band_rule(columns):
    bands = {"0-4": 2, "85+": 85}
    return [bands.get(raw, NAN) for raw in columns["raw_value"]]


def bracket_rule(columns):
    return [150.0 if raw == 1 and columns["lstatus"][row] == 1 else NAN
            for row, raw in enumerate(columns["raw_value"])]


def join_rule(scoped: bool, declared: bool):
    def rule(columns):
        result = []
        for row, (left, right) in enumerate(zip(columns["left"], columns["right"])):
            empty = (blank(left) or blank(right) or (declared and left == "NA")
                     or (scoped and columns["worked"][row] != 1))
            result.append("" if empty else f"{left}-{right}")
        return result
    return rule


def join_rows(seed: int) -> dict:
    return {"left": column(seed, ["a", "b", "NA", "", "17"]),
            "right": column(seed + 1, ["x", "", "y"]),
            "worked": column(seed + 2, [1.0, 2.0, NAN])}


def none_in_universe(columns):
    """The rows of the compiled form of the "" case: the test never holds."""
    return [NAN] * ROWS


def spaces_value_plain(columns):
    """The plain rows of a universe test on three spaces: it reads as a
    blank, so a row of "" is in the universe, and a row of spaces is not."""
    return [value if columns["form"][row] == "" else NAN
            for row, value in enumerate(columns["hours"])]


def spaces_value_compiled(columns):
    """The compiled rows of the same test: the rows that hold the spaces."""
    return [value if columns["form"][row] == "   " else NAN
            for row, value in enumerate(columns["hours"])]


FORM_SPACES = {"input": {"source_id": "form"}, "operator": "eq", "value": "   "}


def spaces_gap(columns):
    """The rows of the plain form of the spaces case: the executor rows, but
    no value on a row of spaces only (Stata reads spaces as a value)."""
    values = executor_values(CASES_BY_NAME["copy with a universe on a blank text, "
                                           "with rows of spaces"], columns)
    return [NAN if columns["form"][row] == "   " else value
            for row, value in enumerate(values)]


NUMBER = fx.NUMBER
TEXT_UNIVERSE = {"hours": "numeric", "form": "string", "lstatus": "numeric"}

CASES = [
    Case("fixed text value", lambda: fx.fixed_value("survname", "LFS"),
         lambda: {"filler": column(1, [1.0, NAN])}, {"filler": "numeric"},
         render_types={}),
    Case("fixed number value with a universe",
         lambda: fx.fixed_value("year", 2024, scope=fx.WORKED, extra=("worked",)),
         lambda: {"worked": column(2, [1.0, 2.0, NAN])}, NUMBER),
    Case("copy with a declared missing code and a universe",
         lambda: fx.copy_of("whours", "hours", codes=[99], scope=fx.WORKED,
                            extra=("worked",)), lambda: hours_rows(3), NUMBER),
    Case("copy with a universe of two tests",
         lambda: fx.copy_of("whours", "hours", scope=fx.WORKED_OR_SEEK,
                            extra=("worked", "seek")), lambda: hours_rows(7), NUMBER),
    Case("copy with no trusted column type", lambda: fx.copy_of("whours", "hours"),
         lambda: hours_rows(11), NUMBER, render_types={}),
    Case("copy of a text column to a number", fx.age_exact_numeric,
         lambda: {"raw_value": column(13, ["18", "045", "", "7", "0"])},
         {"raw_value": "string"}),
    Case("copy of a number column to a text",
         lambda: fx.copy_of("hhid", "raw_value", conversion="lossless_string",
                            scope=fx.WORKED, extra=("worked",)),
         lambda: {"raw_value": column(15, [1.0, 1234.0, 250.0, NAN, -3.0]),
                  "worked": column(16, [1.0, 2.0, NAN])}, NUMBER),
    Case("copy to a text with no trusted column type",
         lambda: fx.copy_of("hhid", "raw_value", conversion="lossless_string"),
         lambda: {"raw_value": column(17, [1.0, 1234.0, NAN, 42.0])}, NUMBER,
         render_types={}),
    Case("retained column with a declared missing code",
         lambda: fx.retained("age", codes=[99]),
         lambda: {"age": column(19, [0.0, 15.0, 42.0, 99.0, NAN])}, NUMBER),
    Case("retained column with a universe and a preserved name",
         lambda: fx.retained("age", codes=[99], scope=fx.WORKED, extra=("worked",),
                             preserve="age_orig"),
         lambda: {"age": column(21, [0.0, 15.0, 42.0, 99.0, NAN]),
                  "worked": column(22, [1.0, 2.0, NAN])}, NUMBER),
    Case("copy of the assembled column with the GLD name",
         lambda: fx.copy_over("age", "age_orig", codes=[99]),
         lambda: {"age": column(23, [3.0, 30.0, 99.0, NAN])}, NUMBER),
    Case("recode with a declared missing code and a universe",
         lambda: fx.recode_of("male", "raw_value", [((1,), 1), ((2, 9), 0)],
                              codes=[9], scope=fx.FORM_ONE_TWO, extra=("form",)),
         lambda: {"raw_value": column(25, [1.0, 2.0, 9.0, 5.0, NAN]),
                  "form": column(26, [1.0, 2.0, 3.0, NAN])}, NUMBER),
    Case("recode of the mockup (educat7 from EduLevel)", fx.mockup_education,
         lambda: {"EduLevel": column(27, [1.0, 3.0, 5.0, 7.0, 4.0, NAN])}, NUMBER),
    Case("recode with an inlist row", fx.many_codes,
         lambda: {"lev": column(29, [1.0, 7.0, 14.0, 15.0, 20.0, NAN])}, NUMBER),
    Case("recode to a text that keeps the other codes", fx.text_recode_keep,
         lambda: {"raw_value": column(33, [1.0, 1234.0, 99.0, NAN, 45.0]),
                  "lstatus": lstatus_rows(34)}, NUMBER),
    Case("crosswalk of text codes", fx.crosswalk_case, lambda: crosswalk_rows(35),
         {"raw_value": "string", "worked": "numeric", "lstatus": "numeric"},
         extra={"crosswalks": fx.CROSSWALKS}, expected=crosswalk_rule(False)),
    Case("crosswalk with a universe",
         lambda: fx.crosswalk_case(scope=fx.WORKED, extra=("worked",)),
         lambda: crosswalk_rows(38),
         {"raw_value": "string", "worked": "numeric", "lstatus": "numeric"},
         extra={"crosswalks": fx.CROSSWALKS}, expected=crosswalk_rule(True)),
    Case("band imputation of text bands", fx._age_bands,
         lambda: {"raw_value": column(41, ["0-4", "85+", "other", ""])},
         {"raw_value": "string"}, expected=band_rule),
    Case("band imputation of number bands", fx._wage_brackets,
         lambda: {"raw_value": column(43, [1.0, 2.0, NAN]),
                  "lstatus": lstatus_rows(44)}, NUMBER, expected=bracket_rule),
    Case("expression that joins two text columns", fx.joined_key,
         lambda: join_rows(45), {"left": "string", "right": "string",
                                 "worked": "numeric"},
         expected=join_rule(False, False)),
    Case("expression with a declared missing code and a universe",
         lambda: fx.joined_key(codes=["NA"], scope=fx.WORKED, extra=("worked",)),
         lambda: join_rows(48), {"left": "string", "right": "string",
                                 "worked": "numeric"},
         expected=join_rule(True, True)),
    Case("copy with a universe on a blank text",
         lambda: fx.copy_of("whours", "hours", scope=fx.FORM_BLANK, extra=("form",)),
         lambda: text_universe_rows(False), TEXT_UNIVERSE,
         compiled_expected=none_in_universe),
    Case("copy with a universe on a blank text, with rows of spaces",
         lambda: fx.copy_of("whours", "hours", scope=fx.FORM_BLANK, extra=("form",)),
         lambda: text_universe_rows(True), TEXT_UNIVERSE,
         expected=spaces_gap, compiled_expected=none_in_universe),
    Case("copy with a universe on a text of spaces only",
         lambda: fx.copy_of("whours", "hours", scope=FORM_SPACES, extra=("form",)),
         lambda: text_universe_rows(True), TEXT_UNIVERSE,
         expected=spaces_value_plain, compiled_expected=spaces_value_compiled),
    Case("a universe with too many numbers (the flag)", fx.too_many_numbers,
         lambda: {"hours": column(51, [40.0, 12.0, 99.0, NAN]),
                  "form": column(52, [1.0, 2.0, 255.0, 261.0, NAN]),
                  "lstatus": lstatus_rows(53)}, NUMBER),
]
CASES_BY_NAME = {case.name: case for case in CASES}


def executor_columns(case: Case, columns: dict) -> tuple[dict, dict | None]:
    """The inputs of the executor: the rows without lstatus, and the
    approved lstatus when the variable is not lstatus."""
    if "lstatus" in columns:
        rest = {name: values for name, values in columns.items() if name != "lstatus"}
        return rest, {"lstatus": columns["lstatus"]}
    return dict(columns), None


def executor_after(case: Case, columns: dict) -> dict:
    inputs, approved = executor_columns(case, columns)
    proposal = case.proposal()
    return executor.execute_variable(
        proposal, copy.deepcopy(inputs),
        column_types={name: kind for name, kind in case.types.items() if name in inputs},
        approved_columns=approved).result.after


def executor_values(case: Case, columns: dict) -> list:
    return list(executor_after(case, columns)[case.proposal()["variable"]])


def aliases(proposal: dict) -> list[str]:
    return [entry["name"] for entry in
            proposal["preserve_and_compare"]["preserved_names"]]


def literal(value: Any) -> str:
    if isinstance(value, str):
        return '"' + value + '"'
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def setup_lines(columns: dict, types: dict) -> list[str]:
    lines = ["clear", f"set obs {ROWS}"]
    for name, values in columns.items():
        text = types.get(name) == "string"
        lines.append(f'gen strL {name} = ""' if text else f"gen double {name} = .")
        for row, value in enumerate(values, start=1):
            if not blank(value):
                lines.append(f"replace {name} = {literal(value)} in {row}")
    return lines


def assertion_lines(variable: str, values: list, text: bool) -> list[str]:
    lines = [f"confirm {'string' if text else 'numeric'} variable {variable}"]
    for row, value in enumerate(values, start=1):
        if blank(value):
            lines.append(f'assert {variable} == "" in {row}' if text
                         else f"assert {variable} == . in {row}")
        else:
            lines.append(f"assert {variable} == {literal(value)} in {row}")
    return lines


def wrong_lines(variable: str, values: list, text: bool) -> list[str]:
    """One changed expected value: Stata must refuse it with r(9)."""
    value = values[0]
    if text:
        wrong = '"x"' if blank(value) else literal(str(value) + "x")
    else:
        wrong = "1" if blank(value) else literal(float(value) + 1)
    return [f"capture assert {variable} == {wrong} in 1", "assert _rc == 9"]


def case_values(case: Case, columns: dict) -> tuple[dict, dict]:
    """The rows that each form must give: {name: values} of the plain form
    and of the compiled form."""
    proposal = case.proposal()
    variable = proposal["variable"]
    if case.expected is None:
        after = executor_after(case, columns)
        plain = {name: list(after[name]) for name in [variable, *aliases(proposal)]}
    else:
        plain = {variable: case.expected(columns)}
    compiled = dict(plain)
    if case.compiled_expected is not None:
        compiled[variable] = case.compiled_expected(columns)
    return plain, compiled


def blocks(case: Case) -> tuple[str, str]:
    """The plain block and the compiled block of one case."""
    types = case.types if case.render_types is None else case.render_types
    plain = render(case.proposal(), column_types=types or None, **case.extra)
    with mock.patch.object(template_adapter, "_plain_lines", return_value=None):
        compiled = render(case.proposal(), column_types=types or None, **case.extra)
    return plain, compiled


def parity_do_file() -> tuple[str, int]:
    """The do-file of every case and the count of its CASE_OK lines."""
    text = ["clear all", "set more off"]
    count = 0
    for number, case in enumerate(CASES, start=1):
        proposal = case.proposal()
        variable = proposal["variable"]
        string = template_adapter._value_kind(variable) == "string"
        columns = case.columns()
        plain, compiled = blocks(case)
        expected = case_values(case, columns)
        # A preserved name holds the column of its source.
        kinds = {variable: string, **{
            entry["name"]: case.types.get(entry["source_id"]) == "string"
            for entry in proposal["preserve_and_compare"]["preserved_names"]}}
        for form, block, values in (("plain", plain, expected[0]),
                                    ("compiled", compiled, expected[1])):
            text += [f"* ==== case {number}: {case.name}, the {form} form",
                     *setup_lines(columns, case.types), block.rstrip("\n")]
            for name, rows in values.items():
                text += assertion_lines(name, rows, kinds[name])
            text += wrong_lines(variable, values[variable], string)
            if form == "plain":
                for helper in ("_new_age", "_new_whours"):
                    text += [f"capture confirm variable {helper}", "assert _rc != 0"]
            text.append(f'display "CASE_OK {form} {number}"')
            count += 1
    text.append(f'display "{PASSED}"')
    return "\n".join(text) + "\n", count


def run_stata(text: str, folder: Path) -> str:
    dofile = folder / "plain-parity.do"
    dofile.write_text(text, encoding="utf-8")
    subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                   cwd=folder, check=True, timeout=300, capture_output=True)
    log = folder / "plain-parity.log"
    deadline = time.monotonic() + 60
    output = ""
    while time.monotonic() < deadline:
        if log.exists():
            output = log.read_text(errors="replace")
            if f"\n{PASSED}\n" in output or "end of do-file" in output:
                break
        time.sleep(.1)
    return output


class ThePlainCaseTests(unittest.TestCase):
    """The checks of the cases that need no Stata."""

    def test_each_case_has_a_plain_block_and_a_compiled_block(self):
        for case in CASES:
            with self.subTest(case=case.name):
                plain, compiled = blocks(case)
                self.assertTrue(compiled_marks(compiled))
                flagged = template_adapter._FLAG_HEAD in plain
                self.assertEqual("(the flag)" in case.name, flagged)
                if not flagged:
                    self.assertEqual([], compiled_marks(plain), plain)

    def test_the_blank_text_cases_hold_the_value_change_and_the_gap(self):
        case = CASES_BY_NAME["copy with a universe on a blank text"]
        columns = case.columns()
        plain, compiled = case_values(case, columns)
        values = executor_values(case, columns)
        self.assertEqual(values, plain["whours"])
        self.assertTrue(any(not blank(value) for value in values))
        self.assertTrue(all(blank(value) for value in compiled["whours"]))
        case = CASES_BY_NAME["copy with a universe on a blank text, with rows of spaces"]
        columns = case.columns()
        plain, _compiled = case_values(case, columns)
        values = executor_values(case, columns)
        gaps = [row for row, (left, right) in enumerate(zip(values, plain["whours"]))
                if blank(left) != blank(right)]
        self.assertTrue(gaps)
        self.assertTrue(all(columns["form"][row] == "   " for row in gaps))
        # A test on three spaces: the executor reads the test value and both
        # kinds of row as a blank. The plain form misses the rows of spaces,
        # and the compiled form misses the rows of "".
        case = CASES_BY_NAME["copy with a universe on a text of spaces only"]
        columns = case.columns()
        plain, compiled = case_values(case, columns)
        values = executor_values(case, columns)
        for form, rows, kind in (("plain", plain["whours"], "   "),
                                 ("compiled", compiled["whours"], "")):
            gaps = [row for row, (left, right) in enumerate(zip(values, rows))
                    if blank(left) != blank(right)]
            self.assertTrue(gaps, form)
            self.assertTrue(all(columns["form"][row] == kind for row in gaps), form)

    def test_each_case_meets_a_value_and_a_blank(self):
        for case in CASES:
            with self.subTest(case=case.name):
                plain, _compiled = case_values(case, case.columns())
                values = plain[case.proposal()["variable"]]
                self.assertTrue(any(not blank(value) for value in values))
                if case.name != "fixed text value":
                    self.assertTrue(any(blank(value) for value in values))


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class PlainStataParityTests(unittest.TestCase):
    def test_both_forms_give_the_reference_rows_and_a_changed_value_fails(self):
        text, count = parity_do_file()
        with tempfile.TemporaryDirectory(prefix="gld-plain-parity-") as directory:
            output = run_stata(text, Path(directory))
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        self.assertEqual(count, sum(1 for line in output.splitlines()
                                    if line.startswith("CASE_OK ")))
        self.assertEqual(2 * len(CASES), count)

    def test_a_changed_expected_value_stops_the_run(self):
        # The other direction, with no capture: Stata refuses the row.
        case = CASES_BY_NAME["copy with a declared missing code and a universe"]
        columns = case.columns()
        plain, _compiled = blocks(case)
        values = case_values(case, columns)[0]["whours"]
        row = next(index for index, value in enumerate(values) if not blank(value))
        values[row] = values[row] + 1
        text = "\n".join(["clear all", *setup_lines(columns, case.types),
                          plain.rstrip("\n"), *assertion_lines("whours", values, False),
                          f'display "{PASSED}"']) + "\n"
        with tempfile.TemporaryDirectory(prefix="gld-plain-parity-") as directory:
            output = run_stata(text, Path(directory))
        self.assertIn("assertion is false", output, output[-3000:])
        self.assertNotIn(f"\n{PASSED}\n", output)


if __name__ == "__main__":
    unittest.main()

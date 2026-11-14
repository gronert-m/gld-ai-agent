"""The Python form and the Stata form of each operation give the same rows.

Added (2026-10-01, B2 new constructions). Spec S3: "Each operation has a
Python-Stata parity test on invented data." Set GLD_STATA_EXE to a Stata
console executable. For each case the Python executor gives the values,
and the do-file asserts each row from those values after it runs the
rendered block. The test fails when Stata and Python differ in one row.

The data holds a Stata daily date (%td) and a datetime (%tc) column,
3-digit codes with a lost leading zero, a fraction, a letter, a code wider
than the width, a declared missing code, a blank, a text key part with a
letter, every ISIC section of each version and the ISCO major groups. The
derived blocks read the GLD column of the detailed variable. One case runs
the industrycat_isic block and then the industrycat10 block in one do-file,
in template order (B2 plan, R1). Every value is invented.

CHANGED (2026-10-05, the minimum ages from the data): the cases of the
operation data_minimum (MINIMUM_CASES) read the approved age.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import constructions  # noqa: E402
import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
from test_constructions import (  # noqa: E402
    date_proposal, days, derived_proposal, join_proposal, millis, pad_proposal)
from test_geo_stata_parity import assertion_lines  # noqa: E402
from test_band_midpoint import band_proposal  # noqa: E402
from test_crosswalk import crosswalk_proposal  # noqa: E402
from test_hsize_count import count_proposal  # noqa: E402
from test_minimum_ages import from_data  # noqa: E402
from test_pad_full import full_proposal  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402
from test_weight_rule import period_proposal  # noqa: E402
from test_arithmetic import ARITHMETIC_CASES  # noqa: E402

NAN = float("nan")
PASSED = "RUN_PARITY_PASSED"


def setup_lines(columns: dict, types: dict, formats: dict | None = None) -> list[str]:
    """Stata lines that make the columns exactly, row by row: a text column
    is strL, a number is a double, and a column may get a display format."""
    rows = len(next(iter(columns.values())))
    lines = ["clear", f"set obs {rows}"]
    for name, values in columns.items():
        text = types.get(name) == "string"
        lines.append(f'gen strL {name} = ""' if text else f"gen double {name} = .")
        for row, value in enumerate(values, start=1):
            if text and value != "":
                lines.append(f"replace {name} = {template_adapter._literal(value)} in {row}")
            elif not text and not math.isnan(value):
                lines.append(f"replace {name} = {template_adapter._literal(value)} in {row}")
        if (formats or {}).get(name):
            lines.append(f"format {name} {formats[name]}")
    return lines


def with_missing_code(proposal: dict, code) -> dict:
    proposal["sources"][0]["missing_codes"] = [code]
    return proposal


def isic_rows(version: str) -> list[str]:
    """Every section letter of the version, the lowest and the highest
    division of each letter, and codes that give no group."""
    rows = [""]
    if version == "isic_2":
        rows += ["1000", "1110", "2900", "3999", "4100", "5000", "6310", "7200",
                 "8300", "9100", "9200", "9600", "0000", "9000", "9700", "0500", "A"]
        return rows
    for letter, (low, high) in constructions.ISIC_SECTIONS[version].items():
        rows += [letter, f"{low:02d}10", f"{high:02d}99"]
    rows += ["0400", "R" if version != "isic_4" else "V", "011", "a"]
    return rows


# CHANGED (2026-10-05, the minimum ages from the data): two cases of the
# code-only operation data_minimum. A number has a declared missing code and
# a blank. A text has a declared text code, a text of spaces and a blank. The
# approved age has a blank. Owner, 2026-10-05: "Use the data minimum". The
# cases are added to CASES; no assertion changes. test_minimum_ages runs
# them alone too.
MINIMUM_CASES = [
    ("minlaborage from the data of a number",
     lambda: from_data("minlaborage", "q1", missing=[9]),
     {"q1": [9.0, NAN, 1.0, 2.0, 1.0, 1.0, 2.0, 1.0]},
     {"q1": "numeric"}, {},
     {"age": [2.0, 3.0, 6.0, 6.0, 7.0, 9.0, 40.0, NAN]}),
    ("ed_mod_age from the data of a text",
     lambda: from_data("ed_mod_age", "t1", missing=["X"]),
     {"t1": ["X", "  ", "", "yes", "no", "yes"]},
     {"t1": "string"}, {},
     {"age": [3.0, 4.0, 5.0, 7.0, 8.0, NAN]}),
]

# (name, proposal, columns, column types, display formats, approved columns)
CASES = [
    ("int_year of a daily date",
     lambda: with_missing_code(date_proposal(), 99),
     {"IntDate": [days(2024, 3, 15), days(1959, 12, 31), NAN, days(2024, 1, 1) + 0.5,
                  float(constructions.STATA_DAY_MAX + 1), 99.0,
                  float(constructions.STATA_DAY_MIN), float(constructions.STATA_DAY_MAX)]},
     {"IntDate": "numeric"}, {"IntDate": "%td"}, {}),
    ("int_month of a datetime",
     lambda: date_proposal("int_month", "date_month", "IntTime"),
     {"IntTime": [millis(2024, 12, 31, 23), -1.0, NAN, millis(2023, 2, 28, 12) + 0.5,
                  millis(1600, 6, 1)]},
     {"IntTime": "numeric"}, {"IntTime": "%tcDD/NN/CCYY_HH:MM"}, {}),
    ("int_year of a left-aligned daily date",
     date_proposal,
     {"IntDate": [days(2001, 7, 4), days(1999, 1, 1)]},
     {"IntDate": "numeric"}, {"IntDate": "%-tdDD/NN/CCYY"}, {}),
    ("industrycat_isic two digits of a number",
     lambda: with_missing_code(pad_proposal(), 99),
     {"raw_value": [111.0, 4510.0, 1.5, 12345.0, NAN, 99.0, 9811.0, -5.0, 0.0]},
     {"raw_value": "numeric"}, {}, {"lstatus": [1, 1, 1, 1, 1, 1, 2, 1, 1]}),
    ("occup_isco two digits of a text",
     lambda: with_missing_code(pad_proposal("occup_isco"), "99"),
     {"raw_value": ["111", " 0111 ", "A1", "12345", "", "99", "5112", "  ", "0110"]},
     {"raw_value": "string"}, {}, {"lstatus": [1] * 9}),
    # CHANGED (2026-10-01, B3, R1): two cases of pad_full, the full-detail
    # rule, on the data of the two-digit cases. Spec: "a Python-Stata parity
    # test for pad_full". Owner: "Yes, they should keep to 4 digits, if only
    # the 0 is missing in the beginning, and everything matches then lets
    # keep it to four digits." The cases are added; no assertion changes.
    ("industrycat_isic full detail of a number",
     lambda: with_missing_code(full_proposal(), 99),
     {"raw_value": [111.0, 4510.0, 1.5, 12345.0, NAN, 99.0, 9811.0, -5.0, 0.0]},
     {"raw_value": "numeric"}, {}, {"lstatus": [1, 1, 1, 1, 1, 1, 2, 1, 1]}),
    ("occup_isco full detail of a text",
     lambda: with_missing_code(full_proposal("occup_isco"), "99"),
     {"raw_value": ["111", " 0111 ", "A1", "12345", "", "99", "5112", "  ", "0110"]},
     {"raw_value": "string"}, {}, {"lstatus": [1] * 9}),
    ("industrycat_isic two digits of width 3",
     lambda: pad_proposal(width=3),
     {"raw_value": [11.0, 111.0, 1111.0, 9.0]},
     {"raw_value": "numeric"}, {}, {"lstatus": [1] * 4}),
    # Added (2026-11-14, flag and do not block): the text join that the
    # person directs on educat_orig, with the override of the contract.
    ("educat_orig joins a number part and a text part",
     lambda: __import__("test_flag_not_block").directed_join()[0],
     {"EduA": [3.0, 12.0, NAN, 7.0, 4.0], "EduB": ["B1", "", "C", " x ", "2"]},
     {"EduA": "numeric", "EduB": "string"}, {}, {}),
    ("hhid of a number and a text part",
     join_proposal,
     {"DiaryID": [12.0, 12.0, 345.0, NAN, 7.0], "QuarterNo": ["1", "Q2", "1", "1", ""]},
     {"DiaryID": "numeric", "QuarterNo": "string"}, {}, {}),
    ("pid of three parts",
     lambda: join_proposal("pid", (("DiaryID", "household", 4),
                                   ("QuarterNo", "period", 1),
                                   ("MemberNo", "person line", 2))),
     {"DiaryID": [12.0, 12.0, 345.0], "QuarterNo": [1.0, 2.0, 1.0],
      "MemberNo": [1.0, 10.0, 3.0]},
     {"DiaryID": "numeric", "QuarterNo": "numeric", "MemberNo": "numeric"}, {}, {}),
    ("occup of the ISCO major groups",
     lambda: derived_proposal("occup", "isco_2008"),
     {"occup_isco": ["5112", "0110", "9999", "51", "", "X100", "1000", "8350"]},
     {"occup_isco": "string"}, {},
     {"lstatus": [1, 1, 1, 1, 1, 1, 1, 2]}),
    # CHANGED (2026-10-01, B4b items 16 and 17): two cases of the two new
    # operations. The spec: "a Python-Stata parity test for each new
    # operation". Owner, 2026-10-01: "a period weight gives weight_q = source
    # and weight = source / k" and "Ok if no exact amount then lets impute the
    # wage_no_compen using the midpoint, for the top band, just use the
    # minimum". The cases are added; no assertion changes. The period column
    # has a blank row and a value of spaces (CHECKER K3), so k is 3.
    ("weight divided by the periods",
     lambda: with_missing_code(period_proposal(), -99),
     {"wgt": [1234.5, 987.25, NAN, -99.0, 1000.0 / 3.0, 456.0, 0.1],
      "quarter": ["Q1", "Q2", "Q3", "", "  ", "Q1", "Q2"]},
     {"wgt": "numeric", "quarter": "string"}, {}, {}),
    ("wage from earnings bands",
     lambda: with_missing_code(band_proposal(), 9),
     {"wband": [1.0, 2.0, 3.0, NAN, 9.0, 7.0, 2.0, NAN, 1.0]},
     {"wband": "numeric"}, {},
     {"lstatus": [1, 1, 1, 1, 1, 1, 2, 1, 1],
      "empstat": [1, 1, 1, 2, 1, 1, 1, 1, 2]}),
    # CHANGED (2026-10-04, build D2b): three cases of the new operation
    # crosswalk, one for each bundled table. The brief: "The Stata block of
    # a crosswalk (a merge or a recode list) and Python-Stata parity". Owner,
    # 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
    # The cases are added; no assertion changes. The data holds NACE classes
    # with a dot and with spaces, a class with a lost zero, a code of the
    # table form, a split code (0111 of ISIC Rev. 3.1), codes that are not
    # in a table, a fraction, a negative number, a code that is too wide,
    # two dots, a text of spaces, a blank and a declared missing code.
    ("industrycat_isic through NACE Rev. 2 of a text",
     lambda: crosswalk_proposal(table="nace2_isic4", missing=["99.99"]),
     {"raw_value": ["01.11", " 47.11 ", "0111", "86.21", "99.99", "", "1.11", "A1",
                    "01.1", "12345", "1.2.3", "  ", "10.11"]},
     {"raw_value": "string"}, {}, {"lstatus": [1] * 12 + [2]}),
    ("industrycat_isic through ISIC Rev. 3.1 of a number",
     lambda: crosswalk_proposal(table="isic31_isic4", missing=[9998]),
     {"raw_value": [130.0, 111.0, 9999.0, NAN, 1511.0, 9998.0, 1.5, -5.0, 12345.0, 0.0]},
     {"raw_value": "numeric"}, {}, {"lstatus": [1] * 10}),
    ("occup_isco through ISCO-88 of a text",
     lambda: crosswalk_proposal("occup_isco", "isco88_isco08"),
     {"raw_value": ["1110", "110", "1141", "5120", "9999", "", "0110", "1210"]},
     {"raw_value": "string"}, {}, {"lstatus": [1] * 8}),
    # CHANGED (2026-10-04, build D2a): one case of the new operation
    # household_count, with the approved hhid in an order that is not sorted
    # and a missing key (hsize by hand: 3, 2, 3, 2, 3, blank, 2, 2). The case
    # is added; no assertion changes. Owner, 2026-10-04: "1 2 6 7" (build D,
    # item 2: "hsize: a count per household").
    ("hsize, the people of each approved hhid",
     count_proposal,
     {"x": [1.0] * 8},
     {"x": "numeric"}, {},
     {"hhid": [3.0, 1.0, 3.0, 2.0, 3.0, NAN, 1.0, 2.0]}),
] + [
    (f"industrycat10 of {version}",
     (lambda version=version: derived_proposal("industrycat10", version)),
     {"industrycat_isic": isic_rows(version)},
     {"industrycat_isic": "string"}, {},
     {"lstatus": [1] * (len(isic_rows(version)) - 1) + [2]})
    for version in ("isic_2", "isic_3", "isic_3.1", "isic_4")
] + MINIMUM_CASES + ARITHMETIC_CASES
# CHANGED (2026-10-08, the arithmetic operation): the cases of the operation
# arithmetic (tests/test_arithmetic.py ARITHMETIC_CASES) are added: the
# named cases of the owner (12 x years + months for both bounds, weeks to
# months, hours per day x days, the seven days, a wage in thousands, a wage
# and an allowance, revenue minus costs), the limit with both signs, two
# batteries of 3,000 random rows (one of them with every form and a column
# divisor with zero rows), round of halves and to 0.5 and 0.01, floor,
# minimum and maximum with a blank term, six levels of minimum and maximum,
# and a division by a sum of columns. Owner, 2026-10-08: "We should expouse
# artihmetic operations for the variables involving numbers", and the
# choice "Ten parts". The first value of each case changes when 1 is added,
# so the other direction can refuse it. No assertion changes.


def python_values(proposal, columns, types, formats, approved):
    """The executor values. A derived proposal reads its detailed column as
    an approved column, as the run gives it."""
    detail = proposal["construction"].get("detail_variable")
    before = {name: values for name, values in columns.items() if name != detail}
    given = dict(approved)
    if detail:
        given[detail] = columns[detail]
    execution = executor.execute_variable(
        proposal, before, column_types={k: v for k, v in types.items() if k in before},
        column_formats=formats, approved_columns=given)
    return execution.result.after[proposal["variable"]], execution.display["unmapped_rows"]


def case_text(cases=CASES, *, wrong: bool = False) -> tuple[list[str], int]:
    """The do-file lines of the cases and the count of counted rows.
    ``wrong`` changes the first nonmissing Python value of each case, so
    Stata must refuse it."""
    text = ["clear all", "set more off"]
    counted = 0
    for name, build, columns, types, formats, approved in cases:
        proposal = build()
        variable = proposal["variable"]
        values, unmapped = python_values(proposal, columns, types, formats, approved)
        counted += unmapped
        detail = proposal["construction"].get("detail_variable")
        available = {key for key in columns if key != detail}
        block = render(proposal, column_types={k: v for k, v in types.items()
                                               if k in available},
                       available_columns=available)
        if wrong:
            index = next(row for row, value in enumerate(values) if value is not None)
            values = list(values)
            values[index] = (values[index] + "X" if isinstance(values[index], str)
                             else values[index] + 1)
        data_types = {**types, **{key: "numeric" for key in approved}}
        text += [f"* case: {name}",
                 *setup_lines({**columns, **approved}, data_types, formats),
                 block.rstrip("\n"), *assertion_lines(variable, values)]
    return text, counted


def chained_text() -> tuple[list[str], list, list]:
    """The industrycat_isic block and then the industrycat10 block, in
    template order. Python gives the approved industrycat_isic to the
    industrycat10 executor as an approved column."""
    raw = [111.0, 4510.0, 8530.0, 1.5, 9811.0, 4100.0]
    status = [1, 1, 1, 1, 2, 1]
    detailed = pad_proposal()
    first = executor.execute_variable(
        detailed, {"raw_value": raw}, column_types={"raw_value": "numeric"},
        approved_columns={"lstatus": status}).result.after["industrycat_isic"]
    derived = derived_proposal("industrycat10", "isic_4")
    second = executor.execute_variable(
        derived, {}, approved_columns={"industrycat_isic": first,
                                       "lstatus": status}).result.after["industrycat10"]
    blocks = template_adapter.Template.from_path().blocks
    assert blocks["industrycat_isic"].start < blocks["industrycat10"].start
    text = ["clear all", "set more off",
            *setup_lines({"raw_value": raw, "lstatus": [float(v) for v in status]},
                         {"raw_value": "numeric", "lstatus": "numeric"}),
            render(detailed, column_types={"raw_value": "numeric"},
                   available_columns={"raw_value", "lstatus"}).rstrip("\n"),
            *assertion_lines("industrycat_isic", first),
            render(derived, column_types={}, available_columns={"raw_value", "lstatus"}
                   ).rstrip("\n"),
            *assertion_lines("industrycat10", second)]
    return text, first, second


# CHANGED (2026-10-28, readable code): each Stata test runs the plain form of
# the blocks and then the compiled form (_plain_lines patched to None), when
# the two texts differ (both_forms, form_texts). An operation has two forms
# since the second step of the plain form, so both forms run.


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class ConstructionStataParityTests(unittest.TestCase):
    def test_python_and_stata_give_the_same_rows(self):
        _text, counted = case_text()
        # The data holds codes and dates that the operations cannot format.
        self.assertGreaterEqual(counted, 10)
        operations = {case[1]()["construction"]["operation"] for case in CASES}
        self.assertEqual(set(executor.schema_catalog.OPERATIONS), operations)
        text = both_forms(lambda: case_text()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_python_row_that_differs_fails_in_stata(self):
        for case in CASES:
            for form, text in form_texts(lambda: case_text([case], wrong=True)[0]):
                with self.subTest(case=case[0], form=form):
                    text.append(f'display "{PASSED}"')
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)

    def test_the_derived_block_reads_the_detailed_block_of_the_same_do_file(self):
        _text, first, second = chained_text()
        self.assertEqual(["0100", "4500", "8500", None, None, "4100"], first)
        # Under ISIC Rev. 4: 01 is A (1), 45 is G (6), 85 is P (10); the
        # fraction is blank, the fixed line clears the person who is not
        # employed, and 41 is F (5).
        self.assertEqual([1, 6, 10, None, None, 5], second)
        text = both_forms(lambda: chained_text()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_text_date_column_stops_the_do_file(self):
        # The other direction of the date form: a number column without a
        # date format stops the block with exit 459.
        proposal = date_proposal()
        block = render(proposal, column_types={"IntDate": "numeric"})
        text = ["clear all", "set more off",
                *setup_lines({"IntDate": [days(2024, 3, 15)]}, {"IntDate": "numeric"},
                             {"IntDate": "%9.0g"}),
                block.rstrip("\n"), f'display "{PASSED}"']
        output = run_stata("\n".join(text) + "\n")
        self.assertNotIn(f"\n{PASSED}\n", output)
        self.assertIn("IntDate is not a Stata date column", output)


if __name__ == "__main__":
    unittest.main()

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

CHANGED (2026-10-28, readable code): the cases of the second step (CASES_2)
run in the same do-file: each of the 13 operations, a household fill with a
universe, a fill of two keys, a fill with a helper name in the assembly and
the head rule after a recode and after the routes of relationharm. The
Python executor gives the reference rows of each case. The rows of the fill
hold a household with one value, with two values, with a value outside the
universe and with a blank key part. The rows of the head rule hold a
household with one head, with no head, with two and three heads and with a
spouse who becomes head. Each form must also refuse a changed value.
"""
from __future__ import annotations

import copy
import math
import os
from pathlib import Path
import random
import re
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


# ---------------------------------------------------------------------------
# the cases of the second step (2026-10-28, readable code)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, readable code). The second step gives the plain form to
# the 13 operations, to a household fill outside the GEO blocks and to the
# head rule of relationharm. Each case of CASES_2 holds its own rows. The
# Python executor gives the reference rows of every case, with the approved
# GLD columns (for example hhid, age or lstatus) as approved columns, as the
# run gives them. The do-file also checks that the rows keep their order
# (rowid) and that the plain block drops its helpers.


class Case2(NamedTuple):
    """One case of the second step. ``data`` gives every column of the data
    (the source columns and the approved columns). ``approved`` names the
    approved GLD columns, which are no columns of the assembly."""
    name: str
    proposal: Callable[[], dict]
    data: Callable[[], dict]
    types: dict
    approved: tuple = ()
    formats: dict = {}


def isic_rows(version: str) -> list:
    from test_construction_stata_parity import isic_rows as rows  # noqa: PLC0415
    return rows(version)


def rows_of(seed: int, options: list, count: int) -> list:
    """``count`` invented values picked from ``options``."""
    pick = random.Random(seed)
    return [pick.choice(options) for _ in range(count)]


def isic_data(version: str, seed: int) -> dict:
    codes = isic_rows(version)
    return {"industrycat_isic": codes,
            "worked": rows_of(seed, [1.0, 1.0, 2.0, NAN], len(codes)),
            "lstatus": [1.0] * (len(codes) - 1) + [2.0]}


def fill_rows() -> dict:
    """The invented rows of the fill cases. Households of hhid (Age >= 15 is
    the universe):

    1: two adults with one value and an adult with no value (it fills).
    2: two adults with two values and an adult with no value (no fill).
    3: an adult with no value and a child with a value: the child is outside
    the universe, so the household has no value (no fill).
    4: an adult with a value, a child with another value and an adult with no
    value: only the adult value counts (it fills).
    5: one adult with no value (no fill).
    A row with a blank hhid and no value (no fill).
    6: an adult with no value and a blank hhtext, and an adult with a value.
    The fill on hhid fills the first adult. The fill on hhid and hhtext does
    not, because a key part is blank.
    7: a child with no value and an adult with a value: the child stays blank,
    because the fill writes the rows of the universe only.
    """
    return {
        "hhid": [1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5, NAN, 6, 6, 7, 7],
        "hhtext": ["a", "a", "a", "b", "b", "b", "c", "c", "d", "d", "d", "e", "f",
                   "", "h", "g", "g"],
        "Urban_Rural": [1.0, 1.0, NAN, 1.0, 2.0, NAN, NAN, 2.0, 1.0, 2.0, NAN, NAN,
                        NAN, NAN, 2.0, NAN, 2.0],
        "Region_name": ["Alpha", "Alpha", "", "Alpha", "Beta", "", "", "Beta", "Alpha",
                        "Beta", "", "", "", "", "Beta", "", "Beta"],
        "Age": [30, 40, 50, 35, 36, 50, 20, 10, 60, 12, 45, 33, 70, 25, 44, 9, 41],
    }


def fill_collision_rows() -> dict:
    """The fill rows with no universe, and a column _hh_row of the assembly
    that holds invented numbers."""
    rows = fill_rows()
    return {"hhid": rows["hhid"], "Urban_Rural": rows["Urban_Rural"],
            "_hh_row": [float(100 - row) for row in range(len(rows["hhid"]))]}


def head_rows(scope: bool = False) -> dict:
    """The invented households of test_household_head (one head, no head, a
    spouse who becomes head, two spouses, two and three heads, a missing sex
    or age, a tie, no relationharm value and no hhid). With ``scope``, inhh
    leaves out some members."""
    from test_household_head import people_columns  # noqa: PLC0415
    source, approved = people_columns(numbers=True)
    rows = {**source, **approved}
    if scope:
        rows["inhh"] = rows_of(61, [1.0, 1.0, 1.0, 2.0], len(source["rel"]))
    return rows


HEAD_DATA_TYPES = {"rel": "numeric", "inhh": "numeric", "hhid": "string",
                   "pid": "string", "male": "numeric", "age": "numeric"}
HEAD_APPROVED = ("hhid", "pid", "male", "age")


def days(*parts):
    from test_constructions import days as stata_day  # noqa: PLC0415
    return stata_day(*parts)


def millis(*parts):
    from test_constructions import millis as stata_time  # noqa: PLC0415
    return stata_time(*parts)


def date_rows() -> dict:
    import constructions  # noqa: PLC0415
    return {"IntDate": [days(2024, 3, 15), days(1959, 12, 31), NAN,
                        days(2024, 1, 1) + 0.5, float(constructions.STATA_DAY_MAX + 1),
                        99.0, float(constructions.STATA_DAY_MIN),
                        float(constructions.STATA_DAY_MAX), days(2001, 7, 4),
                        days(1999, 1, 1)],
            "worked": [1.0, 1.0, 2.0, 1.0, 1.0, 1.0, NAN, 1.0, 1.0, 2.0]}


def time_rows() -> dict:
    return {"IntTime": [millis(2024, 12, 31, 23), -1.0, NAN,
                        millis(2023, 2, 28, 12) + 0.5, millis(1600, 6, 1)]}


def hours_formula_rows(seed: int) -> dict:
    return {"h1": column(seed, [8.0, 4.5, NAN, 0.0, 75.0]),
            "h2": column(seed + 1, [5.0, 99.0, NAN, 2.0]),
            "h3": column(seed + 2, [1.0, NAN, 3.5]),
            "worked": column(seed + 3, [1.0, 2.0, NAN]),
            "lstatus": column(seed + 4, [1.0, 1.0, 2.0])}


CODE_DATA = {"raw_value": "numeric", "worked": "numeric", "lstatus": "numeric"}
TEXT_DATA = {"raw_value": "string", "worked": "numeric", "lstatus": "numeric"}

CASES_2 = [
    Case2("the year of a date with a declared missing code and a universe",
          fx.date_year, date_rows, {"IntDate": "numeric", "worked": "numeric"},
          formats={"IntDate": "%td"}),
    Case2("the month of a date", fx.date_month, time_rows, {"IntTime": "numeric"},
          formats={"IntTime": "%tcDD/NN/CCYY_HH:MM"}),
    Case2("two digits of a number code with a declared missing code", fx.two_digits,
          lambda: {"raw_value": [111.0, 4510.0, 1.5, 12345.0, NAN, 99.0, 9811.0, -5.0,
                                 0.0],
                   "lstatus": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 2.0, 1.0, 1.0]},
          CODE_DATA, ("lstatus",)),
    Case2("the full code of a text with a declared missing code and a universe",
          fx.full_detail,
          lambda: {"raw_value": ["111", " 0111 ", "A1", "12345", "", "99", "5112", "  ",
                                 "0110"],
                   "worked": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 2.0, NAN, 1.0],
                   "lstatus": [1.0] * 9}, TEXT_DATA, ("lstatus",)),
    Case2("hhid joins a number part and a text part", fx.joined_parts,
          lambda: {"DiaryID": [12.0, 12.0, 345.0, NAN, 7.0],
                   "QuarterNo": ["1", "Q2", "1", "1", ""]},
          {"DiaryID": "numeric", "QuarterNo": "string"}),
    Case2("pid joins two number parts with a universe", fx.joined_with_scope,
          lambda: {"DiaryID": [12.0, 12.0, 345.0, 7.0, 8.0],
                   "MemberNo": [1.0, 10.0, 3.0, NAN, 2.0],
                   "worked": [1.0, 2.0, 1.0, 1.0, NAN]},
          {"DiaryID": "numeric", "MemberNo": "numeric", "worked": "numeric"}),
    Case2("industrycat10 of ISIC Rev. 4", fx.isic_group,
          lambda: isic_data("isic_4", 62),
          {"industrycat_isic": "string", "worked": "numeric", "lstatus": "numeric"},
          ("industrycat_isic", "lstatus")),
    Case2("industrycat10 of ISIC Rev. 3.1 with a universe",
          lambda: fx.isic_group("isic_3.1", fx.WORKED), lambda: isic_data("isic_3.1", 63),
          {"industrycat_isic": "string", "worked": "numeric", "lstatus": "numeric"},
          ("industrycat_isic", "lstatus")),
    Case2("industrycat10 of ISIC Rev. 2", lambda: fx.isic_group("isic_2"),
          lambda: isic_data("isic_2", 64),
          {"industrycat_isic": "string", "worked": "numeric", "lstatus": "numeric"},
          ("industrycat_isic", "lstatus")),
    Case2("occup of the ISCO major groups", fx.isco_group,
          lambda: {"occup_isco": ["5112", "0110", "9999", "51", "", "X100", "1000",
                                  "8350"],
                   "lstatus": [1.0] * 7 + [2.0]},
          {"occup_isco": "string", "lstatus": "numeric"}, ("occup_isco", "lstatus")),
    Case2("weight divided by the periods", fx.periods,
          lambda: {"wgt": [1234.5, 987.25, NAN, -99.0, 1000.0 / 3.0, 456.0, 0.1],
                   "quarter": ["Q1", "Q2", "Q3", "", "  ", "Q1", "Q2"]},
          {"wgt": "numeric", "quarter": "string"}),
    Case2("wage from earnings bands", fx.bands,
          lambda: {"wband": [1.0, 2.0, 3.0, NAN, 9.0, 7.0, 2.0, NAN, 1.0],
                   "lstatus": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 2.0, 1.0, 1.0],
                   "empstat": [1.0, 1.0, 1.0, 2.0, 1.0, 1.0, 1.0, 1.0, 2.0]},
          {"wband": "numeric", "lstatus": "numeric", "empstat": "numeric"},
          ("lstatus", "empstat")),
    Case2("occup_isco through a bundled table", fx.table_crosswalk,
          lambda: {"raw_value": ["1110", "110", "1141", "5120", "9999", "", "0110",
                                 "1210", " 1110 ", "12.10"],
                   "lstatus": [1.0] * 9 + [2.0]},
          {"raw_value": "string", "lstatus": "numeric"}, ("lstatus",)),
    Case2("hsize, the people of each approved hhid", fx.household_count,
          lambda: {"x": [1.0] * 8, "hhid": [3.0, 1.0, 3.0, 2.0, 3.0, NAN, 1.0, 2.0]},
          {"x": "numeric", "hhid": "numeric"}, ("hhid",)),
    Case2("hsize with a universe", fx.household_count_with_scope,
          lambda: {"worked": [1.0, 1.0, 2.0, 1.0, NAN, 1.0, 1.0, 1.0],
                   "hhid": ["h3", "h1", "h3", "h2", "h3", "", "h1", "h2"]},
          {"worked": "numeric", "hhid": "string"}, ("hhid",)),
    Case2("minlaborage from the data of a number", fx.youngest_number,
          lambda: {"q1": [9.0, NAN, 1.0, 2.0, 1.0, 1.0, 2.0, 1.0],
                   "age": [2.0, 3.0, 6.0, 6.0, 7.0, 9.0, 40.0, NAN]},
          {"q1": "numeric", "age": "numeric"}, ("age",)),
    Case2("ed_mod_age from the data of a text", fx.youngest_text,
          lambda: {"t1": ["X", "  ", "", "yes", "no", "yes"],
                   "age": [3.0, 4.0, 5.0, 7.0, 8.0, NAN]},
          {"t1": "string", "age": "numeric"}, ("age",)),
    Case2("whours from a formula with a declared missing code", fx.arithmetic,
          lambda: hours_formula_rows(65), {**fx.HOURS_TYPES, "lstatus": "numeric"},
          ("lstatus",)),
    Case2("whours from a minimum with a universe",
          lambda: fx.arithmetic(fx.SMALLER, fx.WORKED), lambda: hours_formula_rows(70),
          {**fx.HOURS_TYPES, "lstatus": "numeric"}, ("lstatus",)),
    Case2("urban with a household fill and a universe", fx.scoped_fill,
          lambda: {key: fill_rows()[key] for key in ("hhid", "Urban_Rural", "Age")},
          {"hhid": "numeric", "Urban_Rural": "numeric", "Age": "numeric"}),
    Case2("subnatid1 copy of a text with a fill of two keys and a universe",
          fx.text_fill,
          lambda: {key: fill_rows()[key] for key in ("hhid", "hhtext", "Region_name",
                                                     "Age")},
          {"hhid": "numeric", "hhtext": "string", "Region_name": "string",
           "Age": "numeric"}),
    Case2("urban with a household fill and a helper name in the assembly",
          fx.plain_fill, fill_collision_rows,
          {"hhid": "numeric", "Urban_Rural": "numeric", "_hh_row": "numeric"}),
    Case2("relationharm recode with the head rule", fx.relationharm_recode, head_rows,
          HEAD_DATA_TYPES, HEAD_APPROVED),
    Case2("relationharm recode with a universe and the head rule",
          fx.relationharm_scoped, lambda: head_rows(True), HEAD_DATA_TYPES,
          HEAD_APPROVED),
    Case2("relationharm routes with the head rule", fx.relationharm_routes, head_rows,
          HEAD_DATA_TYPES, HEAD_APPROVED),
    Case2("relationharm routes with a universe and the head rule",
          lambda: fx.relationharm_routes(fx.INHH), lambda: head_rows(True),
          HEAD_DATA_TYPES, HEAD_APPROVED),
]
CASES_2_BY_NAME = {case.name: case for case in CASES_2}


def split_data(case: Case2, data: dict) -> tuple[dict, dict]:
    """The source columns (the assembly) and the approved columns."""
    before = {name: values for name, values in data.items() if name not in case.approved}
    approved = {name: values for name, values in data.items() if name in case.approved}
    return before, approved


def executor_rows_2(case: Case2, data: dict) -> list:
    """The reference rows of one case of the second step."""
    before, approved = split_data(case, data)
    proposal = case.proposal()
    execution = executor.execute_variable(
        proposal, copy.deepcopy(before),
        column_types={name: case.types[name] for name in before},
        column_formats=case.formats or None, approved_columns=approved or None)
    return list(execution.result.after[proposal["variable"]])


def blocks_2(case: Case2) -> tuple[str, str]:
    """The plain block and the compiled block of one case of the second step.
    The assembly holds the source columns only."""
    before, _approved = split_data(case, case.data())
    types = {name: case.types[name] for name in before}
    plain = render(case.proposal(), column_types=types or None,
                   available_columns=set(before))
    with mock.patch.object(template_adapter, "_plain_lines", return_value=None):
        compiled = render(case.proposal(), column_types=types or None,
                          available_columns=set(before))
    return plain, compiled


HELPER = re.compile(r"^\s*(?:by(?:sort)? [^:]*:\s*)?(?:gen|egen)\s+(?:[a-zA-Z]+\d*\s+)?"
                    r"(_[A-Za-z0-9_]+)\s*=", re.M)


def helpers_of(block: str, data: dict) -> list[str]:
    """The helper columns that the plain block makes: a gen or egen name
    that starts with "_" and is not a column of the data."""
    return sorted({name for name in HELPER.findall(block) if name not in data})


def data_lines(data: dict, types: dict, formats: dict) -> list[str]:
    rows = len(next(iter(data.values())))
    lines = ["clear", f"set obs {rows}"]
    for name, values in data.items():
        text = types.get(name) == "string"
        lines.append(f'gen strL {name} = ""' if text else f"gen double {name} = .")
        for row, value in enumerate(values, start=1):
            if not blank(value):
                lines.append(f"replace {name} = {literal(value)} in {row}")
        if formats.get(name):
            lines.append(f"format {name} {formats[name]}")
    return lines + ["gen long rowid = _n"]


def case_2_lines(number: int, case: Case2, *, wrong: bool = True) -> list[list[str]]:
    """The do-file lines of both forms of one case: [plain lines, compiled
    lines]."""
    proposal = case.proposal()
    variable = proposal["variable"]
    string = template_adapter._value_kind(variable) == "string"
    data = case.data()
    values = executor_rows_2(case, data)
    plain, compiled = blocks_2(case)
    parts = []
    for form, block in (("plain", plain), ("compiled", compiled)):
        text = [f"* ==== case 2.{number}: {case.name}, the {form} form",
                *data_lines(data, case.types, case.formats), block.rstrip("\n"),
                *assertion_lines(variable, values, string), "assert rowid == _n"]
        if wrong:
            text += wrong_lines(variable, values, string)
        if form == "plain":
            for helper in helpers_of(block, data):
                text += [f"capture confirm variable {helper}", "assert _rc != 0"]
        text.append(f'display "CASE_OK {form} 2.{number}"')
        parts.append(text)
    return parts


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
    # CHANGED (2026-10-28, readable code): the cases of the second step run
    # in the same do-file, after the cases of the first step.
    for number, case in enumerate(CASES_2, start=1):
        for part in case_2_lines(number, case):
            text += part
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


class TheSecondStepCaseTests(unittest.TestCase):
    """Added (2026-10-28, readable code): the checks of the cases of the
    second step that need no Stata."""

    def test_each_kind_of_the_second_step_has_a_case(self):
        import schema_catalog  # noqa: PLC0415
        operations = {case.proposal()["construction"].get("operation")
                      for case in CASES_2}
        # CHANGED (2026-11-14, flag and do not block): join_text has no case
        # here, because each case needs a block of the golden of 24da5783, and
        # join_text is newer. test_construction_stata_parity runs both forms of
        # join_text in Stata.
        self.assertEqual(set(schema_catalog.OPERATIONS) - {"join_text"},
                         operations - {None})
        names = [case.proposal() for case in CASES_2]
        self.assertTrue(any(p["construction"].get("household_fill") for p in names))
        routes = [p for p in names if p["variable"] == "relationharm"
                  and p["construction"]["strategy"] == "multi_question_construction"]
        self.assertTrue(routes)
        self.assertEqual({case.name for case in CASES_2}, {name for name, *_ in fx.PLAIN_2})

    def test_each_case_has_a_plain_block_and_a_compiled_block(self):
        for case in CASES_2:
            with self.subTest(case=case.name):
                plain, compiled = blocks_2(case)
                self.assertTrue(compiled_marks(compiled), compiled)
                self.assertNotIn(template_adapter._FLAG_HEAD, plain)
                self.assertEqual([], compiled_marks(plain), plain)
                self.assertNotIn(template_adapter._FLAG_HEAD, compiled)

    def test_each_case_meets_a_value_and_a_blank(self):
        for case in CASES_2:
            with self.subTest(case=case.name):
                values = executor_rows_2(case, case.data())
                self.assertTrue(any(not blank(value) for value in values))
                if not case.name.startswith(("minlaborage", "ed_mod_age")):
                    self.assertTrue(any(blank(value) for value in values))

    def test_the_fill_and_head_rows_meet_each_household_form(self):
        # The fill: one value fills, two values do not, a value outside the
        # universe does not count, and a blank key part does not fill.
        case = CASES_2_BY_NAME["urban with a household fill and a universe"]
        values = executor_rows_2(case, case.data())
        self.assertEqual(1.0, values[2])       # household 1 fills
        self.assertTrue(blank(values[5]))      # household 2 has two values
        self.assertTrue(blank(values[6]))      # household 3: the child is outside
        self.assertTrue(blank(values[7]))      # the child keeps no value
        self.assertEqual(1.0, values[10])      # household 4: the adult value
        self.assertTrue(blank(values[12]))     # a blank hhid
        self.assertEqual(0.0, values[13])      # household 6 fills on hhid
        self.assertTrue(blank(values[15]))     # household 7: the child stays blank
        case = CASES_2_BY_NAME["subnatid1 copy of a text with a fill of two keys and "
                               "a universe"]
        values = executor_rows_2(case, case.data())
        self.assertEqual("Alpha", values[2])
        self.assertTrue(blank(values[13]))     # a blank key part: no fill
        # The head rule: a spouse becomes head (b), two heads keep one (e),
        # no spouse gives the rank-1 member (d).
        case = CASES_2_BY_NAME["relationharm recode with the head rule"]
        from test_household_head import EXPECTED  # noqa: PLC0415
        self.assertEqual(EXPECTED, executor_rows_2(case, case.data()))
        case = CASES_2_BY_NAME["relationharm routes with the head rule"]
        self.assertEqual(EXPECTED, executor_rows_2(case, case.data()))

    def test_the_plain_block_drops_its_helpers_in_its_last_line(self):
        # One drop line names every helper, and no later line of the block
        # reads a helper.
        for case in CASES_2:
            with self.subTest(case=case.name):
                plain, _compiled = blocks_2(case)
                helpers = set(helpers_of(plain, case.data()))
                if not helpers:
                    continue
                lines = [line.strip() for line in plain.replace(" ///\n", " ")
                         .splitlines()]
                drops = [index for index, line in enumerate(lines)
                         if line.startswith("drop _")]
                self.assertEqual(1, len(drops), plain)
                self.assertEqual(helpers, set(lines[drops[0]].split()[1:]))
                for line in lines[drops[0] + 1:]:
                    self.assertFalse(set(re.findall(r"\b_[A-Za-z0-9_]+\b", line))
                                     & helpers, line)


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class PlainStataParityTests(unittest.TestCase):
    def test_both_forms_give_the_reference_rows_and_a_changed_value_fails(self):
        text, count = parity_do_file()
        with tempfile.TemporaryDirectory(prefix="gld-plain-parity-") as directory:
            output = run_stata(text, Path(directory))
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])
        self.assertEqual(count, sum(1 for line in output.splitlines()
                                    if line.startswith("CASE_OK ")))
        # CHANGED (2026-10-28, readable code): the count holds the cases of
        # the second step too. Before, it was 2 * len(CASES).
        self.assertEqual(2 * (len(CASES) + len(CASES_2)), count)

    def test_a_changed_row_of_the_second_step_stops_the_run(self):
        # The other direction for the head rule and the household fill, with
        # no capture: Stata refuses the changed row in each form.
        for name in ("relationharm routes with a universe and the head rule",
                     "urban with a household fill and a universe",
                     "weight divided by the periods"):
            case = CASES_2_BY_NAME[name]
            data = case.data()
            values = executor_rows_2(case, data)
            row = next(index for index, value in enumerate(values) if not blank(value))
            values[row] = values[row] + 1
            variable = case.proposal()["variable"]
            for form, block in zip(("plain", "compiled"), blocks_2(case)):
                with self.subTest(case=name, form=form):
                    text = "\n".join(["clear all", *data_lines(data, case.types,
                                                               case.formats),
                                      block.rstrip("\n"),
                                      *assertion_lines(variable, values, False),
                                      f'display "{PASSED}"']) + "\n"
                    with tempfile.TemporaryDirectory(prefix="gld-plain-parity-") as directory:
                        output = run_stata(text, Path(directory))
                    self.assertIn("assertion is false", output, output[-3000:])
                    self.assertNotIn(f"\n{PASSED}\n", output)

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


# ---------------------------------------------------------------------------
# three small fixes (2026-10-28, readable export)
# ---------------------------------------------------------------------------
#
# Added (2026-10-28, readable export). The fixes of template_adapter.py: a line
# that fits 80 columns stays one line (_wrap), the plain block of a date part
# has the type check of the compiled block, and it clears the local _format at
# its end. Each one gets a Stata run in both directions.

DATE_CASE = "the year of a date with a declared missing code and a universe"


def without_clear(block: str) -> str:
    """The plain date block of before the fix: no line that clears _format."""
    return block.replace('\tlocal _format ""\n', "")


def without_check(block: str, source: str) -> str:
    """The plain date block of before the fix: no type check."""
    return block.replace(f"\tconfirm numeric variable {source}\n", "")


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheSmallFixStataTests(unittest.TestCase):
    def run_lines(self, lines: list[str]) -> str:
        with tempfile.TemporaryDirectory(prefix="gld-plain-parity-") as directory:
            return run_stata("\n".join(lines) + "\n", Path(directory))

    def test_a_line_of_80_columns_runs_as_one_line(self):
        case = CASES_2_BY_NAME[DATE_CASE]
        plain, _compiled = blocks_2(case)
        widths = [len(line.lstrip("\t")) for line in plain.splitlines()]
        self.assertIn(80, widths)
        self.assertLessEqual(max(widths), 80)
        lines = ["clear all"]
        for part in case_2_lines(1, case):
            lines += part
        output = self.run_lines([*lines, f'display "{PASSED}"'])
        self.assertIn(f"\n{PASSED}\n", output, output[-3000:])
        self.assertIn("CASE_OK plain 2.1", output)
        # The other direction: a changed row of the same block stops the run.
        data = case.data()
        values = executor_rows_2(case, data)
        row = next(index for index, value in enumerate(values) if not blank(value))
        values[row] += 1
        output = self.run_lines(["clear all", *data_lines(data, case.types, case.formats),
                                 plain.rstrip("\n"),
                                 *assertion_lines("int_year", values, False),
                                 f'display "{PASSED}"'])
        self.assertIn("assertion is false", output, output[-3000:])
        self.assertNotIn(f"\n{PASSED}\n", output)

    def test_the_date_block_clears_its_local_and_the_old_block_does_not(self):
        case = CASES_2_BY_NAME[DATE_CASE]
        plain, _compiled = blocks_2(case)
        self.assertIn('\tlocal _format ""\n', plain)
        data = data_lines(case.data(), case.types, case.formats)
        output = self.run_lines(["clear all", *data, plain.rstrip("\n"),
                                 'assert "`_format\'" == ""',
                                 "drop int_year", without_clear(plain).rstrip("\n"),
                                 'assert "`_format\'" == "%td"',
                                 f'display "{PASSED}"'])
        self.assertIn(f"\n{PASSED}\n", output, output[-3000:])

    def test_a_text_date_column_stops_with_the_error_of_the_compiled_block(self):
        case = CASES_2_BY_NAME[DATE_CASE]
        plain, compiled = blocks_2(case)
        data = ["clear all", "set obs 2", 'gen strL IntDate = "2024-03-15"',
                "gen double worked = 1"]
        codes = {}
        for form, block in (("plain", plain), ("compiled", compiled),
                            ("plain of before", without_check(plain, "IntDate"))):
            output = self.run_lines([*data, block.rstrip("\n"), f'display "{PASSED}"'])
            self.assertNotIn(f"\n{PASSED}\n", output, form)
            # The log repeats the code of the stop at the end of the do-file.
            codes[form] = set(re.findall(r"^r\((\d+)\);$", output, re.M))
        # The plain block stops on the type check with r(7), as the compiled
        # block does. The plain block of before reached the error branch,
        # r(459).
        self.assertEqual({"plain": {"7"}, "compiled": {"7"}, "plain of before": {"459"}},
                         codes)


if __name__ == "__main__":
    unittest.main()

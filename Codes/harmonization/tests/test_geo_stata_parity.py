"""The Python executor and the Stata block give the same GEO rows.

Added (2026-09-30, GEO section run). Set GLD_STATA_EXE to a Stata console
executable. Every column, code, name and label in here is invented. For
each case the Python executor gives the values, and the do-file asserts each
row from those values after it runs the rendered block. A readable block
also runs next to its compiled block on the same data. The test fails when
Stata and Python differ in one row.

CHANGED (2026-09-30, household fill): the same Stata run adds the household
fill cases, each with its own invented rows (fill_data): a subnatid1 and an
urban recode, a Region_name copy with "" and " " rows, a key of two columns
with a text part, and an urban recode with the scope Age >= 15. The scoped
case has the compiled form only, so it runs the scope guard of the fill.
"""
from __future__ import annotations

import contextlib
import copy
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_household_fill import with_fill  # noqa: E402
from test_schema_catalog import source  # noqa: E402
from test_variable_executor import (  # noqa: E402
    TYPES, copy_proposal, fixed_proposal, name_recode, profile,
    retained_proposal,
)

NAN = float("nan")
PASSED = "GEO_PARITY_PASSED"


def data(**extra) -> dict:
    """Invented GEO-like columns: codes 1 to 3, the code 99 and a blank."""
    columns = {
        "Region": [1.0, 2.0, 3.0, 99.0, NAN, 2.0],
        "Urban_Rural": [1.0, 2.0, 1.0, NAN, 2.0, 1.0],
        "Region_name": ["Alpha", "", " ", "Beta", "Gämma", "Beta"],
    }
    columns.update(extra)
    return columns


def _literal(value) -> str:
    if isinstance(value, str):
        return '"' + value + '"'
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def setup_lines(columns: dict, types: dict = TYPES) -> list[str]:
    """Stata lines that make the columns exactly, row by row."""
    rows = len(next(iter(columns.values())))
    lines = ["clear", f"set obs {rows}"]
    for name, values in columns.items():
        text = types.get(name) == "string"
        lines.append(f'gen strL {name} = ""' if text else f"gen byte {name} = .")
        for row, value in enumerate(values, start=1):
            if text and value != "":
                lines.append(f"replace {name} = {_literal(value)} in {row}")
            elif not text and not math.isnan(value):
                lines.append(f"replace {name} = {_literal(value)} in {row}")
    return lines


def assertion_lines(variable: str, values: list) -> list[str]:
    text = executor._target_kind(variable) == "string"
    lines = [f"confirm {'string' if text else 'numeric'} variable {variable}"]
    for row, value in enumerate(values, start=1):
        if value is None:
            lines.append(f'assert {variable} == "" in {row}' if text
                         else f"assert missing({variable}) in {row}")
        else:
            lines.append(f"assert {variable} == {_literal(value)} in {row}")
    return lines


def mapped_missing_code():
    proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gämma"))
    proposal["construction"]["mapping"].append(
        {"source_codes": [99], "target": "99 - Other", "evidence_refs": ["e1"]})
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


def declared_missing_copy():
    proposal = copy_proposal()
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


def declared_missing_recode():
    proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gämma"))
    proposal["sources"][0]["missing_codes"] = [99]
    return proposal


# The invented key columns and the age of the household fill cases. Each
# number stays between 0 and 100, so it fits a byte.
FILL_TYPES = {**TYPES, "hhid": "numeric", "hhtext": "string", "Age": "numeric"}


def fill_data() -> dict:
    """Invented rows of the fill cases. The households of hhid:

    1: two members with one value and a blank member (a child). 2: two
    values and a blank member. 3: one blank member. 4: one member with a
    value. 5: a child with a value and a member with the unmapped code 99.
    One row has a blank hhid. The last row shares hhid 1 but not hhtext.
    """
    return {
        "hhid":   [1, 1, 1, 2, 2, 2, 3, 4, 5, 5, NAN, 6, 1],
        "hhtext": ["a", "a", "a", "b", "b", "b", "c", "d", "e", "e", "f",
                   "a", "z"],
        "Region": [1.0, 1.0, NAN, 1.0, 2.0, NAN, NAN, 3.0, 2.0, 99.0, NAN,
                   NAN, NAN],
        "Urban_Rural": [1.0, 1.0, NAN, 1.0, 2.0, NAN, NAN, 2.0, 2.0, NAN,
                        NAN, NAN, NAN],
        "Region_name": ["Alpha", "Alpha", "", "Alpha", " ", "", "", "Gämma",
                        "Beta", "", "", "", ""],
        "Age": [30, 40, 10, 35, 36, 50, 20, 60, 12, 45, 33, 70, 25],
    }


def scoped_urban_fill():
    proposal = with_fill(geo.urban_recode())
    proposal["sources"].append(source("Age"))
    proposal["scope"]["applies_if"] = {
        "input": {"source_id": "Age"}, "operator": "ge", "value": 15}
    return proposal


# (name, proposal, whether the block must be readable)
FILL_CASES = [
    ("subnatid1 recode with a household fill",
     lambda: with_fill(geo.subnatid1_recode(("1 - Alpha", "2 - Beta",
                                             "3 - Gämma"))), True),
    ("urban recode with a household fill",
     lambda: with_fill(geo.urban_recode()), True),
    ("Region_name copy with a household fill",
     lambda: with_fill(copy_proposal(column="Region_name",
                                     conversion="identity")), True),
    ("a household key of two columns with a text part",
     lambda: with_fill(geo.subnatid1_recode(), ("hhid", "hhtext")), True),
    # CHANGED (2026-10-28, readable code): the fill with a scope gets the
    # plain form now, so it is readable, and the case also runs the compiled
    # form. Before, it kept the compiled form, and this line expected False.
    ("urban recode with a household fill and the scope Age >= 15",
     scoped_urban_fill, True),
]

# (name, proposal, extra columns, whether the block must be readable)
CASES = [
    ("subnatid1 recode to text",
     lambda: geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gämma")),
     {}, True),
    ("subnatid1 lossless_string copy", copy_proposal, {}, True),
    ("urban recode 1 to 1 and 2 to 0", geo.urban_recode, {}, True),
    # CHANGED (2026-10-28, readable code): the retained column and the
    # mapped code that is declared missing get the plain form, so they are
    # readable now. Before, both kept the compiled form.
    ("urban retained", retained_proposal,
     {"urban": [1.0, 0.0, NAN, 1.0, 0.0, 1.0]}, True),
    # CHANGED (2026-09-30, household fill): the fixed value is a value of
    # survey, because the owner deferred subnatidsurvey. The test adds survey
    # to the readable variables, so Stata still runs the readable line.
    ("survey fixed value", fixed_proposal, {}, True),
    ("Region 99 declared missing in a copy", declared_missing_copy, {}, True),
    ("Region 99 declared missing in a recode", declared_missing_recode, {}, True),
    ("a mapped code that is declared missing", mapped_missing_code, {}, True),
    ("urban unresolved", lambda: unresolved("urban"), {}, False),
    ("Region_name identity copy",
     lambda: copy_proposal(column="Region_name", conversion="identity"), {}, True),
    ("Region_name lossless_string copy",
     lambda: copy_proposal(column="Region_name"), {}, True),
    ("Region_name recode", name_recode, {}, True),
]


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class GeoStataParityTests(unittest.TestCase):
    def run_stata(self, text: str, extra_files: dict[str, str] | None = None) -> str:
        with tempfile.TemporaryDirectory(prefix="gld-geo-parity-") as directory:
            folder = Path(directory)
            for name, body in (extra_files or {}).items():
                (folder / name).write_text(body, encoding="utf-8")
            dofile = folder / "parity.do"
            dofile.write_text(text, encoding="utf-8")
            subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                           cwd=folder, check=True, timeout=60, capture_output=True)
            log = folder / "parity.log"
            deadline = time.monotonic() + 30
            output = ""
            while time.monotonic() < deadline:
                if log.exists():
                    output = log.read_text(errors="replace")
                    if f"\n{PASSED}\n" in output or "end of do-file" in output:
                        break
                time.sleep(.1)
            return output

    def add_case(self, text, name, proposal, columns, readable, types=TYPES):
        """Add the lines of one case. Return True for a readable block."""
        variable = proposal["variable"]
        values = executor.execute_variable(
            proposal, columns, column_types=types,
            categorical_profiles=profile(),
        ).result.after[variable]
        readable_set = (mock.patch.object(
            template_adapter, "_SECTION_READABLE",
            template_adapter._SECTION_READABLE | {"survey"})
            if variable == "survey" else contextlib.nullcontext())
        with readable_set:
            block = render(proposal, column_types=types,
                           available_columns=set(columns))
        self.assertEqual(readable, "tempvar" not in block
                         and "Unresolved" not in block, name)
        text += [f"* case: {name}", *setup_lines(columns, types),
                 block.rstrip("\n"), *assertion_lines(variable, values)]
        if readable:
            # CHANGED (2026-10-28, readable code): the compiled form is the
            # form with _plain_lines patched to None. With only
            # _section_readable_lines patched, the block takes the plain
            # form now. The data is made again before the compiled block,
            # because a retained block changes its column in place. clear
            # also drops the value label of the template block. Before, the
            # case dropped the variable and the labels.
            with mock.patch.object(template_adapter, "_plain_lines",
                                   return_value=None):
                compiled = render(proposal, column_types=types,
                                  available_columns=set(columns))
            self.assertIn("tempvar", compiled, name)
            text += [f"* case: {name}, the compiled block",
                     *setup_lines(columns, types),
                     compiled.rstrip("\n"),
                     *assertion_lines(variable, values)]
        return readable

    def test_python_and_stata_give_the_same_rows(self):
        text = ["clear all", "set more off"]
        seen_readable = 0
        for name, build, extra, readable in CASES:
            seen_readable += self.add_case(text, name, build(),
                                           data(**copy.deepcopy(extra)), readable)
        self.assertGreaterEqual(seen_readable, 8)
        fills = []
        for name, build, readable in FILL_CASES:
            proposal = build()
            self.add_case(text, name, proposal, fill_data(), readable, FILL_TYPES)
            fills.append(executor.execute_variable(
                proposal, fill_data(), column_types=FILL_TYPES,
            ).display["household_fill"])
        # Each fill case fills a member, and the unscoped cases meet the
        # household with two values.
        self.assertTrue(all(counts["filled_rows"] for counts in fills[:4]))
        self.assertTrue(all(counts["conflict_households"] for counts in fills[:3]))

        # A numeric identity copy into the text subnatid1: Python refuses it,
        # and the compiled Stata block stops at its confirm line.
        refused = copy_proposal(conversion="identity")
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(refused, data(), column_types=TYPES)
        bad = render(refused, column_types=TYPES, available_columns=set(data()))
        self.assertIn("confirm string variable Region", bad)
        text += ["* case: a numeric identity copy into subnatid1",
                 *setup_lines(data()), "capture noisily do bad.do",
                 "assert _rc == 7", "capture confirm variable subnatid1",
                 "assert _rc == 111"]
        text.append(f'display "{PASSED}"')
        output = self.run_stata("\n".join(text) + "\n", {"bad.do": bad})
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])


if __name__ == "__main__":
    unittest.main()

"""A reused card gives the rows of the reference block, in Python and in
Stata, also for missing values.

Added (2026-10-07, harmonize-compare, part B). The skeptic's point 9: "the
translator differs from Stata on missing values". Each case is an invented
reference block in a closed form. The test translates it
(compare_translate), runs the proposal with the executor of the run, and
then runs one do-file that:

1. makes the data row by row, with blanks in the raw input and in each GLD
   input of the scope;
2. runs the original reference block, and keeps its result under
   ``<variable>_ref``;
3. runs the GLD block that the template renders from the translated
   proposal;
4. asserts each row of both results against the Python values.

So the original Stata logic, the Python executor and the rendered block
give the same rows. Set GLD_STATA_EXE to a Stata console executable. Every
name and value here is invented.
"""
from __future__ import annotations

import itertools
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import compare_gate  # noqa: E402
import compare_logic  # noqa: E402
import compare_translate  # noqa: E402
import proposal_executor as executor  # noqa: E402
import schema_catalog  # noqa: E402
import template_adapter  # noqa: E402
from test_construction_stata_parity import setup_lines  # noqa: E402
from test_geo_stata_parity import assertion_lines  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402

NAN = float("nan")
PASSED = "RUN_PARITY_PASSED"
REVISION = "d" * 64
GLD = {"lstatus", "age", "minlaborage", "int_year", "int_month"}


def grid(**columns) -> dict[str, list[float]]:
    """Every combination of the given values, one row each."""
    names = list(columns)
    rows = list(itertools.product(*(columns[name] for name in names)))
    return {name: [float(row[index]) for row in rows]
            for index, name in enumerate(names)}


# (name, variable, the reference block, the raw input, its reference codes,
#  the data)
CASES = [
    ("a recode with missing codes and a scope of three GLD inputs",
     "ocusec",
     "gen byte ocusec=Sector\n"
     "recode ocusec (2 3 4=2) (97 98=.)\n"
     "replace ocusec=. if lstatus!=1|age<minlaborage\n"
     "replace ocusec=. if ( age < minlaborage & !missing(age) )\n",
     "Sector", [1, 2, 3, 4, 97, 98],
     grid(Sector=[1, 2, 4, 97, 98, NAN], lstatus=[1, 2, NAN],
          age=[10, 15, 40, NAN], minlaborage=[15, NAN])),
    ("a recode with > in the scope",
     "marital",
     "gen marital = Marital\n"
     "recode marital (3=2)\n"
     "replace marital = . if age > 64\n",
     "Marital", [1, 2, 3, 4, 5],
     grid(Marital=[1, 3, 5, NAN], age=[10, 64, 65, NAN])),
    ("a recode with >, <= of two GLD inputs and != in the scope",
     "unempldur_l",
     "gen byte unempldur_l = Unemp_dur\n"
     "recode unempldur_l (1=0) (2=3) (4=.)\n"
     "replace unempldur_l = . if age > 64 | age <= minlaborage | lstatus != 2\n",
     "Unemp_dur", [1, 2, 3, 4],
     grid(Unemp_dur=[1, 2, 3, 4, NAN], lstatus=[2, 1, NAN],
          age=[10, 15, 64, 65, NAN], minlaborage=[15, NAN])),
    ("a chain of texts with inrange and a code with no row",
     "subnatid1",
     'gen subnatid1 = ""\n'
     'replace subnatid1 = "1 - North" if inrange(Region, 1, 2)\n'
     'replace subnatid1 = "3 - East" if Region == 3\n'
     'replace subnatid1 = "" if int_year < 2030\n',
     "Region", [1, 2, 3],
     grid(Region=[1, 2, 3, 4, NAN], int_year=[2029, 2030, NAN])),
    ("a chain with inlist and a negated range in the scope",
     "urban",
     "gen urban = .\n"
     "replace urban = 1 if inlist(Urban_Rural, 1, 3)\n"
     "replace urban = 0 if Urban_Rural == 2\n"
     "replace urban = . if !inrange(int_month, 3, 9)\n",
     "Urban_Rural", [1, 2, 3],
     grid(Urban_Rural=[1, 2, 3, NAN], int_month=[2, 3, 9, 10, NAN])),
]


def translated(variable: str, block: str, source: str, codes: list) -> dict:
    lines = compare_logic.logical_lines(block)
    draft = compare_translate.translate(
        variable, lines, [], raw_names={source}, gld_names=GLD | {variable},
        codes_of=lambda _name: codes)
    parts = compare_translate.proposal_parts(
        variable, draft, source_column=source, source_kind="numeric",
        target_kind=executor._target_kind(variable),
        revisions={name: REVISION for name in draft["dependencies"]},
        reference="an invented block",
        unmapped=schema_catalog.recode_unmapped_rule(variable))
    return compare_translate.apply_parts(
        compare_gate.gate_frame(variable, "XYZ_2031_LFS"), parts)


def python_values(proposal: dict, source: str, data: dict) -> list:
    variable = proposal["variable"]
    dependencies = {name: data[name] for name in proposal["dependencies"]}
    approved = {name: data[name] for name in schema_catalog.NEEDS.get(variable, ())
                if name in data and name not in dependencies}
    execution = executor.execute_variable(
        proposal, {source: data[source]}, column_types={source: "numeric"},
        dependency_columns=dependencies,
        dependency_revisions={name: REVISION for name in dependencies},
        approved_columns=approved)
    return list(execution.result.after[variable])


def reference_assertions(variable: str, values: list) -> list[str]:
    """The rows of the original block, kept as <variable>_ref."""
    name = f"{variable}_ref"
    text = executor._target_kind(variable) == "string"
    lines = []
    for row, value in enumerate(values, start=1):
        if value is None:
            lines.append(f'assert {name} == "" in {row}' if text
                         else f"assert missing({name}) in {row}")
        else:
            lines.append(f"assert {name} == {template_adapter._literal(value)} "
                         f"in {row}")
    return lines


def case_lines(case, *, wrong: bool = False) -> tuple[list[str], list]:
    name, variable, block, source, codes, data = case
    proposal = translated(variable, block, source, codes)
    values = python_values(proposal, source, data)
    if wrong:
        index = next(row for row, value in enumerate(values) if value is not None)
        values = list(values)
        values[index] = (values[index] + "X" if isinstance(values[index], str)
                         else values[index] + 1)
    identity = {key: {"survey_id": proposal["survey_id"],
                      "input_revision": proposal["input_revision"],
                      "shared_payload_sha256": proposal["shared_payload_sha256"],
                      "result_revision": REVISION, "approval_scope": "complete"}
                for key in proposal["dependencies"]}
    rendered = render(proposal, column_types={source: "numeric"},
                      available_columns={source}, approved_dependencies=identity)
    types = {key: "numeric" for key in data}
    lines = [f"* case: {name}", *setup_lines(data, types),
             *block.strip().splitlines(),
             f"rename {variable} {variable}_ref",
             rendered.rstrip("\n"),
             *assertion_lines(variable, values),
             *reference_assertions(variable, values),
             "label drop _all"]
    return lines, values


class TranslatedCaseTests(unittest.TestCase):
    """Without Stata: each case translates, and Python gives both a value
    and a blank."""

    def test_each_case_translates_and_runs(self):
        for case in CASES:
            with self.subTest(case=case[0]):
                _lines, values = case_lines(case)
                self.assertIn(None, values)
                self.assertTrue(any(value is not None for value in values))


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class ReuseStataParityTests(unittest.TestCase):
    # CHANGED (2026-10-28, readable code): each case runs the plain form of
    # its block and then the compiled form (_plain_lines patched to None)
    # when the two texts differ. The other direction runs each form alone.

    def test_the_reference_block_python_and_stata_give_the_same_rows(self):
        text = ["clear all", "set more off"]
        for case in CASES:
            text += both_forms(lambda: case_lines(case)[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_python_row_that_differs_fails_in_stata(self):
        for case in CASES:
            for form, lines in form_texts(lambda: case_lines(case, wrong=True)[0]):
                with self.subTest(case=case[0], form=form):
                    text = ["clear all", "set more off", *lines,
                            f'display "{PASSED}"']
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()

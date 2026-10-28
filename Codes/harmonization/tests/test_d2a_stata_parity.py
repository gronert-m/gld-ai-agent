"""Python and Stata give the same rows for the variables of build D2a.

Set GLD_STATA_EXE to a Stata console executable. Owner, 2026-10-04: "1 2 6
7... I think pretty much they are all important". The cases:

- hsize, the count of the approved hhid (household_count), on random
  invented keys: text keys with blanks, and number keys with missing values.
  The block sorts by hhid and sorts back by the row number, so each row
  keeps its place.
- nlfreason, potential_lf and underemployment, the routes of
  labor_fixtures on random invented rows, with the approved lstatus, age and
  minlaborage as columns of the data (as in the do-file, where their blocks
  come first). The block runs the routes, then the fixed template lines.

For each case the Python executor gives the values, and the do-file asserts
each row after the rendered block. The other direction: wrong Python rows,
and an hsize block without the sort back, make Stata stop before the end
marker. Every key, column, code and value is invented.
"""
from __future__ import annotations

import os
from pathlib import Path
import random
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

import constructions  # noqa: E402
import labor_fixtures as lf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_hsize_count import count_proposal  # noqa: E402
from test_template_adapter import (  # noqa: E402
    block_form, both_forms, form_texts, render,
)

PASSED = "D2A_PARITY_PASSED"
ROWS = 300
NAN = float("nan")


def run_stata(text: str) -> str:
    """Run one do-file in a temporary folder and return its log."""
    with tempfile.TemporaryDirectory(prefix="gld-d2a-parity-") as directory:
        folder = Path(directory)
        dofile = folder / "parity.do"
        dofile.write_text(text, encoding="utf-8")
        subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                       cwd=folder, check=True, timeout=120, capture_output=True)
        log = folder / "parity.log"
        deadline = time.monotonic() + 60
        output = ""
        while time.monotonic() < deadline:
            if log.exists():
                output = log.read_text(errors="replace")
                if f"\n{PASSED}\n" in output or "end of do-file" in output:
                    break
            time.sleep(.1)
        return output


def hsize_keys(kind: str, seed: int) -> list:
    """Random invented household keys in random order, with blanks."""
    pick = random.Random(seed)
    if kind == "string":
        return [pick.choice(["h1-1", "h1-2", "h2-1", "h3-1", "h3-1", "h4-1", "",
                             "h5-1", "h5-1", "h6-2"]) for _ in range(ROWS)]
    return [float(pick.choice([1, 2, 2, 3, 3, 3, 4, 7, 7, NAN])) for _ in range(ROWS)]


def hsize_case(kind: str, seed: int, *, wrong: bool = False) -> tuple[list[str], list]:
    """The do-file lines of one hsize case and the Python rows."""
    keys = hsize_keys(kind, seed)
    proposal = count_proposal()
    values = executor.execute_variable(
        proposal, {"x": [1.0] * ROWS}, approved_columns={"hhid": keys},
        column_types={"x": "numeric"}).result.after["hsize"]
    if wrong:
        values = list(values)
        index = next(row for row, value in enumerate(values) if value is not None)
        values[index] += 1
    block = render(proposal, column_types={"x": "numeric"}, available_columns={"x"})
    types = {"x": "numeric", "hhid": kind}
    lines = [f"* case: hsize, {kind} keys", *setup_lines(
        {"hhid": keys, "x": [1.0] * ROWS}, types), block.rstrip("\n"),
        *assertion_lines("hsize", values)]
    return lines, values


LABOR_CASES = [
    ("potential_lf, the owner's rule", lf.potential_lf_routes, None),
    ("potential_lf with the scope lstatus == 3",
     lambda: lf.potential_lf_routes(scope=lf.OUTSIDE), None),
    ("underemployment, the wish alone", lf.underemployment_routes, None),
    ("underemployment, two wish questions",
     lambda: lf.underemployment_routes(other_job=True), None),
    ("nlfreason, the availability reason first", lf.nlfreason_routes, None),
    ("nlfreason with the scope lstatus == 3",
     lambda: lf.nlfreason_routes(scope=lf.OUTSIDE), None),
]


def labor_case(name, build, seed, *, wrong=False) -> tuple[list[str], list]:
    proposal = build()
    variable = proposal["variable"]
    columns, approved = lf.random_rows(variable, ROWS, seed)
    dependencies = {key: approved[key] for key in proposal["dependencies"]}
    wanted = {"potential_lf": ("age", "minlaborage", "lstatus"),
              "underemployment": ("age", "minlaborage", "lstatus"),
              "nlfreason": ("lstatus",)}[variable]
    execution = executor.execute_variable(
        proposal, columns, column_types=lf.TYPES,
        dependency_columns=dependencies,
        dependency_revisions={key: "d" * 64 for key in dependencies},
        approved_columns={key: approved[key] for key in wanted
                          if key not in dependencies})
    values = list(execution.result.after[variable])
    if wrong:
        # The rows that a fixed template line clears keep their route code.
        pending = executor.execute_variable(
            proposal, columns, column_types=lf.TYPES,
            dependency_columns=dependencies,
            dependency_revisions={key: "d" * 64 for key in dependencies})
        values = list(pending.result.after[variable])
    identity = {key: {"survey_id": proposal["survey_id"],
                      "input_revision": proposal["input_revision"],
                      "shared_payload_sha256": proposal["shared_payload_sha256"],
                      "result_revision": "d" * 64, "approval_scope": "complete"}
                for key in dependencies}
    block = render(proposal, column_types=lf.TYPES, available_columns=set(columns),
                   approved_dependencies=identity)
    lines = [f"* case: {name}", *setup_lines({**columns, **approved}, lf.TYPES),
             block.rstrip("\n"), *assertion_lines(variable, values)]
    return lines, values


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class D2aStataParityTests(unittest.TestCase):
    # CHANGED (2026-10-28, readable code): each case runs the plain form of
    # its block and then the compiled form (_plain_lines patched to None)
    # when the two texts differ. The labor routes have two forms, and hsize
    # has two forms too since the second step of the plain form. The other
    # direction runs each form alone.

    def test_python_and_stata_give_the_same_rows(self):
        text = ["clear all", "set more off"]
        for kind, seed in (("string", 3), ("numeric", 5)):
            lines, values = hsize_case(kind, seed)
            # Each case has a blank key and several sizes.
            self.assertIn(None, values)
            self.assertGreater(len({value for value in values if value is not None}), 2)
            text += both_forms(lambda: [*hsize_case(kind, seed)[0], "label drop _all"])
        for index, (name, build, _unused) in enumerate(LABOR_CASES):
            lines, values = labor_case(name, build, 11 + index)
            # Each case has a code and a blank.
            self.assertTrue(any(value is not None for value in values), name)
            self.assertIn(None, values, name)
            forms = form_texts(lambda: [*labor_case(name, build, 11 + index)[0],
                                        "label drop _all"])
            self.assertEqual(2, len(forms), name)
            text += [line for _form, part in forms for line in part]
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_wrong_rows_fail_in_stata(self):
        # The other direction for each kind of case.
        for build in (lambda: hsize_case("string", 3, wrong=True)[0],
                      lambda: labor_case(*LABOR_CASES[0][:2], 11, wrong=True)[0]):
            for form, lines in form_texts(build):
                with self.subTest(form=form):
                    text = ["clear all", "set more off", *lines, f'display "{PASSED}"']
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)

    def test_the_sort_back_keeps_each_row_in_its_place(self):
        # Without the sort back, the rows stay sorted by hhid, and the
        # assertions of the Python rows fail.
        # CHANGED (2026-10-28, readable code): the test runs in both forms.
        # The compiled form drops the sort of constructions._count_lines, as
        # before. The plain form drops the sort of _Plain.household_count.
        # Before, the test patched _count_lines alone, and the render of the
        # plain form kept its sort back.
        real = constructions._count_lines
        plain = template_adapter._Plain.household_count

        def unsorted(*args, **kwargs):
            return [line for line in real(*args, **kwargs)
                    if not line.startswith("sort ")]

        def plain_unsorted(self, name):
            return [line for line in plain(self, name) if not line.startswith("sort ")]

        for form, patch, mark in (
                ("compiled", mock.patch.object(constructions, "_count_lines", unsorted),
                 "sort `gld_row"),
                ("plain", mock.patch.object(template_adapter._Plain, "household_count",
                                            plain_unsorted), "sort _hh_row")):
            with self.subTest(form=form):
                with block_form(form), patch:
                    lines, _values = hsize_case("string", 3)
                self.assertFalse(any(line.strip().startswith(mark) for line in lines))
                self.assertEqual(form == "plain", not any(
                    "tempvar" in line for line in lines))
                text = ["clear all", "set more off", *lines, f'display "{PASSED}"']
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)


if __name__ == "__main__":
    unittest.main()

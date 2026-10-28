"""The Python executor and the Stata block give the same rows (build B1).

Added (2026-09-30, B1 run loop). Set GLD_STATA_EXE to a Stata console
executable. Every column, code and label in here is invented. For each case
the Python executor gives the values, and the do-file asserts each row from
those values after it runs the rendered block. The test fails when Stata and
Python differ in one row.

Stage 1 holds the industry_orig recode of R9: a source code with no mapping
row keeps its code as text. Spec R9: "the executor accepts the unmapped rule
of its output schema". The text case holds a text of spaces, which the Stata
copy keeps as a value.

Stage 2 adds the fixed template lines and the labor-age rule (spec R5 and
decision D1): "Python and Stata apply it the same way." Each case gives the
approved GLD columns (lstatus, age, minlaborage, wage_no_compen) to the
Python executor as approved columns and to Stata as columns of the data.

Stage 3 adds a job variable whose scope reads the approved lstatus (spec R5:
"The fill may then declare a dependency on them, for example the scope
lstatus == 1"). The do-file runs the lstatus block and then the whours
block, in template order, so the whours block reads the lstatus that the
first block made.

Verifier round 1 (2026-10-01) adds a raw column age with the name of its GLD
variable. The do-file runs the age block and then the lstatus block, so the
lstatus block reads the GLD age, and Python reads the same column
(proposal_executor.columns_for_block).

Verifier round 2 (2026-10-01) adds a declared dependency on the approved age
while the data has a raw column age. The do-file runs the age block and then
a whours block whose scope reads age, and Python gives the whours executor
the GLD age in place of the raw column.
"""
from __future__ import annotations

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
from test_fixed_rules import lstatus_proposal  # noqa: E402
from run_fixtures import age_copy  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_schema_catalog import base, classification, source  # noqa: E402
from test_template_adapter import both_forms, form_texts, render  # noqa: E402
from test_variable_executor import copy_proposal, industry_recode  # noqa: E402

NAN = float("nan")
PASSED = "RUN_PARITY_PASSED"


def stata_batch_flag(system: str = os.name) -> str:
    """The batch flag of Stata: "/e" on Windows, "-b" elsewhere.

    CHANGED (2026-10-10, kb-c7-progress): C7 of the KB chain runs this file
    on the Windows laptop. "-b" is the batch flag of the Mac and Linux. On
    Windows, "/e" runs the do-file and exits, and "/b" waits for a dialog
    (stata_exec._batch_command of Codes/readiness uses the same flags). With
    GLD_STATA_EXE set on Windows, a Stata test of this file could wait until
    its time limit (60 seconds) and fail. On the Mac nothing changes.
    """
    return "/e" if system == "nt" else "-b"


# (name, proposal, columns, column types)
CASES = [
    ("industry_orig recode of a numeric source",
     lambda: industry_recode(),
     {"raw_value": [1.0, 25.0, NAN, 1.0, 0.0, 99.0]},
     {"raw_value": "numeric"}),
    ("industry_orig recode of a text source",
     lambda: industry_recode(codes=("A1",), target="0101"),
     {"raw_value": ["A1", "B22", "", "A1", "C3", " "]},
     {"raw_value": "string"}),
]


def unitwage_recode() -> dict:
    """An invented recode of the pay period."""
    proposal = base("unitwage")
    proposal["sources"] = [source("period")]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "period",
                             "page": None, "quote": None}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "period",
        "mapping": [{"source_codes": [1], "target": 5, "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": 2, "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "Invented pay periods.",
    }
    proposal["domain"] = {"paired_amount_variable": "wage_no_compen",
                          "period_evidence_refs": ["e1"],
                          "missing_when_amount_missing": True}
    return proposal


def isic_recode() -> dict:
    """An invented ISIC recode of a text column."""
    return classification("industrycat_isic")


# (name, proposal, columns, column types, approved columns, labor-age line)
FIXED_CASES = [
    ("lstatus with the labor-age rule", lstatus_proposal,
     {"q1": [1.0, 1.0, 2.0, 1.0, 1.0, 1.0], "q2": [1.0] * 6},
     {"q1": "numeric", "q2": "numeric"},
     {"age": [30.0, 10.0, NAN, 15.0, 40.0, 70.0],
      "minlaborage": [15.0, 15.0, 15.0, 15.0, NAN, 15.0]}, True),
    ("empstat copy", lambda: copy_proposal("empstat", "status", "identity"),
     {"status": [1.0, 4.0, 1.0, 3.0, 2.0]}, {"status": "numeric"},
     {"lstatus": [1.0, 1.0, 2.0, 3.0, NAN]}, False),
    ("industrycat_isic recode of a text column", isic_recode,
     {"raw_value": ["8610"] * 5}, {"raw_value": "string"},
     {"lstatus": [1.0, 2.0, 3.0, NAN, 1.0]}, False),
    ("unempldur_l copy", lambda: copy_proposal("unempldur_l", "months", "identity"),
     {"months": [3.0, 6.0, 12.0, 1.0, NAN]}, {"months": "numeric"},
     {"lstatus": [2.0, 1.0, 3.0, NAN, 2.0]}, False),
    # CHANGED (2026-10-09, the lstatus group): the rendered unitwage block
    # ends with `replace unitwage = . if lstatus != 1`, so the case gives
    # the approved lstatus too. Every invented person is employed, so the
    # rows do not change. Before, the case gave wage_no_compen only.
    ("unitwage recode with a blank wage", unitwage_recode,
     {"period": [1.0, 2.0, 1.0, 2.0]}, {"period": "numeric"},
     {"wage_no_compen": [90.0, NAN, 50.0, NAN], "lstatus": [1.0] * 4}, False),
]


def fixed_case_text(cases=FIXED_CASES, *, wrong: bool = False) -> tuple[list[str], int]:
    """The do-file lines of the fixed-line cases, and the count of rows that
    a fixed line cleared in Python. ``wrong`` asserts the uncleared Python
    values of the first case, so Stata must refuse them."""
    text: list[str] = ["clear all", "set more off"]
    cleared = 0
    for name, build, columns, types, approved, labor_age in cases:
        proposal = build()
        variable = proposal["variable"]
        values = executor.execute_variable(
            proposal, columns, column_types=types,
            approved_columns=approved).result.after[variable]
        pending = executor.execute_variable(
            proposal, columns, column_types=types).result.after[variable]
        cleared += sum(left is not None and right is None
                       for left, right in zip(pending, values))
        block = render(proposal, column_types=types,
                       available_columns=set(columns), labor_age_rule=labor_age)
        data_types = {**types, **{key: "numeric" for key in approved}}
        text += [f"* case: {name}", *setup_lines({**columns, **approved}, data_types),
                 block.rstrip("\n"),
                 *assertion_lines(variable, pending if wrong else values)]
    return text, cleared


def scoped_whours() -> dict:
    """An invented whours copy whose scope reads the approved lstatus."""
    proposal = copy_proposal("whours", "hours", "lossless_numeric")
    proposal["scope"]["applies_if"] = {"input": {"gld_variable": "lstatus"},
                                       "operator": "eq", "value": 1}
    proposal["dependencies"] = ["lstatus"]
    return proposal


def chained_text(*, wrong: bool = False) -> tuple[list[str], dict]:
    """The do-file of the lstatus block and the whours block in template
    order, with the Python rows of each, and the Python results.

    lstatus takes the approved age and minlaborage (decision D1). whours
    declares lstatus as a dependency with its pin, and its fixed line
    `replace whours = . if lstatus != 1` runs after the slot. ``wrong``
    asserts the whours values of a run with no lstatus, so Stata must refuse
    them."""
    columns = {"q1": [1.0, 1.0, 2.0, 1.0, 1.0, 1.0], "q2": [1.0] * 6,
               "hours": [40.0, 20.0, 35.0, NAN, 10.0, 50.0]}
    types = {name: "numeric" for name in columns}
    approved = {"age": [30.0, 10.0, 45.0, 15.0, NAN, 70.0],
                "minlaborage": [15.0] * 6}
    status = lstatus_proposal()
    lstatus = executor.execute_variable(
        status, {"q1": columns["q1"], "q2": columns["q2"]},
        column_types=types, approved_columns=approved).result
    hours = scoped_whours()
    hours["dependency_revisions"] = {"lstatus": lstatus.result_revision}
    identity = {"lstatus": {
        "survey_id": hours["survey_id"], "input_revision": hours["input_revision"],
        "shared_payload_sha256": hours["shared_payload_sha256"],
        "result_revision": lstatus.result_revision, "approval_scope": "complete"}}
    whours = executor.execute_variable(
        hours, {"hours": columns["hours"]}, column_types=types,
        dependency_columns={"lstatus": lstatus.after["lstatus"]},
        dependency_revisions={"lstatus": lstatus.result_revision}).result
    if wrong:
        alone = copy_proposal("whours", "hours", "lossless_numeric")
        whours_rows = executor.execute_variable(
            alone, {"hours": columns["hours"]},
            column_types=types).result.after["whours"]
    else:
        whours_rows = whours.after["whours"]
    first = render(status, column_types=types, available_columns={"q1", "q2"},
                   labor_age_rule=True)
    second = render(hours, column_types=types, available_columns={"hours"},
                    approved_dependencies=identity)
    data_types = {**types, "age": "numeric", "minlaborage": "numeric"}
    text = ["clear all", "set more off",
            *setup_lines({**columns, **approved}, data_types),
            first.rstrip("\n"), *assertion_lines("lstatus", lstatus.after["lstatus"]),
            second.rstrip("\n"), *assertion_lines("whours", whours_rows)]
    return text, {"lstatus": lstatus.after["lstatus"], "whours": whours.after["whours"]}


def same_name_text(*, wrong: bool = False) -> tuple[list[str], list]:
    """The do-file of the age block and the lstatus block in template order,
    and the Python lstatus rows.

    Added (2026-10-01, B1 run loop, verifier round 1). The invented raw
    column age holds the code 99, and the age proposal makes 99 missing.
    The age block keeps the raw column as age_orig and gives the GLD age the
    name age, so the lstatus block reads the GLD age (decision D1). Python
    gives the lstatus executor the same column through columns_for_block.
    ``wrong`` gives Python the raw age as the approved age, so Stata must
    refuse its rows."""
    raw = [30.0, 10.0, 99.0, 15.0, 40.0, 70.0]
    columns = {"q1": [1.0, 1.0, 2.0, 1.0, 1.0, 1.0], "q2": [1.0] * 6, "age": raw}
    types = {name: "numeric" for name in columns}
    age = age_copy()
    gld_age = executor.execute_variable(
        age, {"age": raw}, column_types={"age": "numeric"}).result.after["age"]
    minimum = [15.0] * 6
    approved = {"age": raw if wrong else gld_age, "minlaborage": minimum}
    status = lstatus_proposal()
    lstatus = executor.execute_lstatus(
        status, executor.columns_for_block(columns, approved),
        approved_columns=approved).result.after["lstatus"]
    first = render(age, column_types={"age": "numeric"}, available_columns={"age"})
    second = render(status, column_types=types, available_columns=set(columns),
                    labor_age_rule=True)
    text = ["clear all", "set more off",
            *setup_lines({**columns, "minlaborage": minimum},
                         {**types, "minlaborage": "numeric"}),
            first.rstrip("\n"), *assertion_lines("age", gld_age),
            "assert age_orig == 99 in 3",
            second.rstrip("\n"), *assertion_lines("lstatus", lstatus)]
    return text, lstatus


def declared_text(*, wrong: bool = False) -> tuple[list[str], list]:
    """The do-file of the age block and the whours block in template order,
    and the Python whours rows.

    Added (2026-10-01, B1 run loop, verifier round 2). whours declares the
    approved age in its scope (age >= 15). The invented raw column age holds
    the code 99, and the age proposal makes 99 missing. The age block keeps
    the raw column as age_orig, so the whours block reads the GLD age.
    Python gives the whours executor the same column through
    columns_for_block. The invented approved lstatus is a column of the data
    for Stata and an approved column for Python. ``wrong`` gives Python the
    raw age as the dependency, so Stata must refuse its rows."""
    raw = [30.0, 10.0, 99.0, 15.0, 40.0, 70.0]
    columns = {"hours": [40.0, 20.0, 35.0, NAN, 10.0, 50.0], "age": raw}
    types = {name: "numeric" for name in columns}
    status = [1.0, 1.0, 1.0, 1.0, 2.0, 1.0]
    age = age_copy()
    first_run = executor.execute_variable(
        age, {"age": raw}, column_types={"age": "numeric"}).result
    gld_age = first_run.after["age"]
    hours = copy_proposal("whours", "hours", "lossless_numeric")
    hours["scope"]["applies_if"] = {"input": {"gld_variable": "age"},
                                    "operator": "ge", "value": 15}
    hours["dependencies"] = ["age"]
    hours["dependency_revisions"] = {"age": first_run.result_revision}
    identity = {"age": {
        "survey_id": hours["survey_id"], "input_revision": hours["input_revision"],
        "shared_payload_sha256": hours["shared_payload_sha256"],
        "result_revision": first_run.result_revision, "approval_scope": "complete"}}
    dependency = {"age": raw if wrong else gld_age}
    whours = executor.execute_variable(
        hours, executor.columns_for_block(columns, None,
                                          dependency_columns=dependency),
        column_types=types, dependency_columns=dependency,
        dependency_revisions={"age": first_run.result_revision},
        approved_columns={"lstatus": status}).result.after["whours"]
    first = render(age, column_types={"age": "numeric"}, available_columns={"age"})
    second = render(hours, column_types=types, available_columns=set(columns),
                    approved_dependencies=identity)
    text = ["clear all", "set more off",
            *setup_lines({**columns, "lstatus": status},
                         {**types, "lstatus": "numeric"}),
            first.rstrip("\n"), *assertion_lines("age", gld_age),
            "assert age_orig == 99 in 3",
            second.rstrip("\n"), *assertion_lines("whours", whours)]
    return text, whours


def run_stata(text: str) -> str:
    """Run one do-file in a temporary folder and return its log."""
    with tempfile.TemporaryDirectory(prefix="gld-run-parity-") as directory:
        folder = Path(directory)
        dofile = folder / "parity.do"
        dofile.write_text(text, encoding="utf-8")
        subprocess.run([os.environ["GLD_STATA_EXE"], stata_batch_flag(), "do", str(dofile)],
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


# CHANGED (2026-10-28, readable code): each Stata test runs the plain form of
# the blocks and then the compiled form (_plain_lines patched to None), when
# the two texts differ (both_forms, form_texts). The other direction runs
# each form alone, so each form must refuse the wrong rows.


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class RunStataParityTests(unittest.TestCase):
    def test_python_and_stata_give_the_same_rows(self):
        text = ["clear all", "set more off"]
        kept = 0
        for name, build, columns, types in CASES:
            proposal = build()
            variable = proposal["variable"]
            # CHANGED (2026-10-09, the lstatus group): the rendered
            # industry_orig block ends with `replace industry_orig = "" if
            # lstatus != 1`. The data holds lstatus, as the do-file does
            # (the lstatus block comes first), and Python gets the same
            # approved lstatus. Every invented person is employed, so the
            # values do not change. Before, neither side had lstatus.
            employed = {"lstatus": [1.0] * len(next(iter(columns.values())))}
            values = executor.execute_variable(
                proposal, columns, column_types=types,
                approved_columns=employed).result.after[variable]
            # Each case keeps at least one code with no mapping row.
            mapped = {row["target"] for row in proposal["construction"]["mapping"]}
            kept += sum(value is not None and value not in mapped for value in values)
            forms = form_texts(lambda: render(proposal, column_types=types,
                                              available_columns=set(columns)))
            self.assertEqual(2, len(forms), name)
            for form, block in forms:
                text += [f"* case: {name}, the {form} form",
                         *setup_lines({**columns, **employed},
                                      {**types, "lstatus": "numeric"}),
                         block.rstrip("\n"), *assertion_lines(variable, values)]
        self.assertGreaterEqual(kept, 4)
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_the_fixed_lines_and_the_labor_age_rule_give_the_same_rows(self):
        _text, cleared = fixed_case_text()
        # Each case clears at least one row with a fixed line.
        self.assertGreaterEqual(cleared, len(FIXED_CASES))
        text = both_forms(lambda: fixed_case_text()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_python_without_the_fixed_lines_fails_in_stata(self):
        # The other direction: the values with the fixed lines pending
        # differ from the Stata rows, so the do-file stops.
        for case in FIXED_CASES[:2]:
            for form, text in form_texts(lambda: fixed_case_text([case], wrong=True)[0]):
                with self.subTest(case=case[0], form=form):
                    text.append(f'display "{PASSED}"')
                    output = run_stata("\n".join(text) + "\n")
                    self.assertNotIn(f"\n{PASSED}\n", output)
                    self.assertIn("assertion is false", output)

    def test_a_job_scope_on_the_approved_lstatus_gives_the_same_rows(self):
        # Added (2026-09-30, B1 run loop, stage 3). Spec R5: "The do-file
        # follows template order, so each approved variable exists before a
        # later block reads it."
        blocks = template_adapter.Template.from_path().blocks
        self.assertLess(blocks["lstatus"].start, blocks["whours"].start)
        _text, results = chained_text()
        # The labor-age rule clears the 10-year-old and the blank age; the
        # scope and the fixed line keep whours for the employed only.
        self.assertEqual([1, None, 3, 1, None, 1], results["lstatus"])
        self.assertEqual([40, None, None, None, None, 50], results["whours"])
        text = both_forms(lambda: chained_text()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_a_job_copy_without_the_approved_lstatus_fails_in_stata(self):
        # The other direction: Python rows made with no lstatus keep the
        # hours of people who are not employed, so the do-file stops.
        for form, text in form_texts(lambda: chained_text(wrong=True)[0]):
            with self.subTest(form=form):
                text.append(f'display "{PASSED}"')
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)

    def test_a_later_block_reads_the_gld_age_in_place_of_the_raw_age(self):
        # Added (2026-10-01, B1 run loop, verifier round 1). Spec R5: "Apply
        # the fixed lines of the GLD template blocks ... in Python too, so
        # that Python and Stata give the same rows."
        blocks = template_adapter.Template.from_path().blocks
        self.assertLess(blocks["age"].start, blocks["lstatus"].start)
        _text, lstatus = same_name_text()
        # The code 99 is a blank GLD age, so the rule also clears the third
        # person (decision D1: "missing when age is below minlaborage or
        # blank").
        self.assertEqual([1, None, None, 1, 1, 1], lstatus)
        text = both_forms(lambda: same_name_text()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_python_rows_from_the_raw_age_fail_in_stata(self):
        # The other direction: with the raw age, Python keeps the third
        # person (99 is above 15), and the do-file stops.
        _text, lstatus = same_name_text(wrong=True)
        self.assertEqual([1, None, 3, 1, 1, 1], lstatus)
        for form, text in form_texts(lambda: same_name_text(wrong=True)[0]):
            with self.subTest(form=form):
                text.append(f'display "{PASSED}"')
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)

    def test_a_declared_age_reads_the_gld_age_in_place_of_the_raw_age(self):
        # Added (2026-10-01, B1 run loop, verifier round 2). Spec R5: "The
        # fill may then declare a dependency on them". The blank GLD age of
        # the third person is outside the scope, and the fixed line clears
        # the fifth person (lstatus 2).
        blocks = template_adapter.Template.from_path().blocks
        self.assertLess(blocks["age"].start, blocks["whours"].start)
        _text, whours = declared_text()
        self.assertEqual([40, None, None, None, None, 50], whours)
        text = both_forms(lambda: declared_text()[0])
        text.append(f'display "{PASSED}"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{PASSED}\n", output, output[-6000:])

    def test_python_rows_from_a_declared_raw_age_fail_in_stata(self):
        # The other direction: with the raw age, Python keeps the hours of
        # the third person (99 is above 15), and the do-file stops.
        _text, whours = declared_text(wrong=True)
        self.assertEqual([40, None, 35, None, None, 50], whours)
        for form, text in form_texts(lambda: declared_text(wrong=True)[0]):
            with self.subTest(form=form):
                text.append(f'display "{PASSED}"')
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)

    def test_a_wrong_python_row_fails_in_stata(self):
        # The other direction: the do-file stops when one asserted row
        # differs from the Stata result.
        name, build, columns, types = CASES[0]
        proposal = build()
        values = executor.execute_variable(
            proposal, columns, column_types=types).result.after["industry_orig"]
        wrong = list(values)
        wrong[1] = "0025"
        # CHANGED (2026-10-09, the lstatus group): the data holds lstatus
        # for the line `replace industry_orig = "" if lstatus != 1` of the
        # block. Every invented person is employed. Before, the data had no
        # lstatus.
        employed = {"lstatus": [1.0] * len(values)}
        forms = form_texts(lambda: render(proposal, column_types=types,
                                          available_columns=set(columns)))
        self.assertEqual(2, len(forms))
        for form, block in forms:
            with self.subTest(form=form):
                text = ["clear all", "set more off",
                        *setup_lines({**columns, **employed},
                                     {**types, "lstatus": "numeric"}),
                        block.rstrip("\n"), *assertion_lines("industry_orig", wrong),
                        f'display "{PASSED}"']
                output = run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{PASSED}\n", output)
                self.assertIn("assertion is false", output)


class StataBatchFlagTests(unittest.TestCase):
    """Added (2026-10-10, kb-c7-progress): the batch flag of each system.
    No Stata runs: subprocess.run is a fake that writes an INVENTED log."""

    def test_windows_gets_e_and_the_mac_keeps_b(self):
        self.assertEqual("/e", stata_batch_flag("nt"))
        self.assertEqual("-b", stata_batch_flag("posix"))

    def test_run_stata_passes_the_flag_of_this_system(self):
        calls = []

        def fake_run(args, **kwargs):
            calls.append(list(args))
            (Path(kwargs["cwd"]) / "parity.log").write_text(f"\n{PASSED}\n")
            return subprocess.CompletedProcess(args, 0)

        with mock.patch.dict(os.environ, {"GLD_STATA_EXE": "invented-stata"}), \
                mock.patch.object(subprocess, "run", fake_run):
            output = run_stata("display 1\n")
        flag = "/e" if os.name == "nt" else "-b"
        self.assertEqual(["invented-stata", flag, "do"], calls[0][:3])
        self.assertIn(f"\n{PASSED}\n", output)


if __name__ == "__main__":
    unittest.main()

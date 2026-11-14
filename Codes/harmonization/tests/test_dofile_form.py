"""The do-file form of each block gives the values of the Python replay.

Added (2026-11-14, plain do-file). The export writes each approved block in
the do-file form (template_adapter.render_proposal with do_file). The card
keeps its bytes. Real Stata runs each case. Set GLD_STATA_EXE to the Stata
program to run the Stata tests.

1. Each case of test_plain_stata_parity.py, in the do-file form, gives the
   executor rows in Stata. A blank number cell of a source column is .a in
   Stata. The cases of a text of spaces and of a negative code meet each
   form too.
2. The fixture export of test_readable_export.py passes the value check,
   and a planted fault fails it.
4. A raw column that is an approved input of the block keeps its GLD name.
5. The plain helper form of each case gives the compiled values in Stata.
6. A failed render passes Stata with the restore wrapper and fails with no
   wrapper.
7. 260 whole codes give one inrange() line, 260 codes with gaps give the
   helper _universe, and 250 codes keep inlist().

golden/dofile-form.json holds the do-file form of each case. Every column,
code and value here is invented. No model call and no network call happen.
"""

from __future__ import annotations

from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
import export_verify  # noqa: E402
import plain_writer_fixtures as fx  # noqa: E402
import proposal_executor as executor  # noqa: E402
import template_adapter  # noqa: E402
import test_plain_stata_parity as tps  # noqa: E402
from test_plain_writer import compiled_marks  # noqa: E402
from test_template_adapter import render  # noqa: E402

STATA = os.environ.get("GLD_STATA_EXE")
GOLDEN = HERE / "golden" / "dofile-form.json"
NAN = float("nan")


def lstatus_rows():
    """Invented answers. The columns age and minlaborage clear no row, so
    the template line of the block changes no value."""
    pick = __import__("random").Random(5)
    return {"q1": [pick.choice([1.0, 2.0, 9.0, NAN]) for _ in range(80)],
            "q2": [pick.choice([1.0, 2.0, 3.0, NAN]) for _ in range(80)],
            "form": [pick.choice([1.0, 2.0]) for _ in range(80)],
            "age": [30.0] * 80, "minlaborage": [15.0] * 80}


def number_periods():
    return {"wgt": [1234.5, 987.25, NAN, -99.0, 1000.0 / 3.0, 456.0, 0.1, 50.0],
            "quarter": [1.0, 2.0, 3.0, NAN, NAN, 1.0, 2.0, 3.0]}


def code_rows():
    """Rows for a universe of many codes: whole codes, a code of 2.5, a code
    past the list, a negative code and blanks."""
    return {"hours": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, NAN],
            "form": [1.0, 2.0, 2.5, 260.0, 261.0, 520.0, -4.0, NAN, 4.0, 3.0],
            "lstatus": [1.0] * 10}


def code_case(name, values):
    def proposal():
        return fx.copy_of("whours", "hours", extra=("form",), scope={
            "input": {"source_id": "form"}, "operator": "in", "value": values})
    return tps.Case2(name, proposal, code_rows,
                     {"hours": "numeric", "form": "numeric", "lstatus": "numeric"},
                     approved=("lstatus",))


LSTATUS_TYPES = {**fx.LSTATUS_TYPES, "age": "numeric", "minlaborage": "numeric"}
# The cases of the second step that test_plain_stata_parity.py lacks: an
# undecided lstatus route, a number period column and the long code lists.
EXTRA = [
    tps.Case2("lstatus routes with a universe", fx.lstatus_with_scope, lstatus_rows,
              LSTATUS_TYPES),
    tps.Case2("lstatus routes with an undecided route", fx.undecided_lstatus,
              lstatus_rows, LSTATUS_TYPES),
    tps.Case2("weight divided by the periods of a number column", fx.periods,
              number_periods, {"wgt": "numeric", "quarter": "numeric"}),
    code_case("260 whole codes", list(range(1, 261))),
    code_case("260 codes with gaps", list(range(2, 522, 2))),
    code_case("250 whole codes", list(range(1, 251))),
]
CASES_2 = [*tps.CASES_2, *EXTRA]


def first_block(case, *, helper=False) -> str:
    """The do-file block of a case of the first step."""
    types = case.types if case.render_types is None else case.render_types
    with (mock.patch.object(template_adapter, "_plain_lines", return_value=None)
          if helper else nullcontext()):
        return render(case.proposal(), column_types=types or None, do_file=True,
                      **case.extra)


def second_block(case, *, helper=False) -> str:
    """The do-file block of a case of the second step."""
    before, _approved = tps.split_data(case, case.data())
    types = {name: case.types[name] for name in before}
    with (mock.patch.object(template_adapter, "_plain_lines", return_value=None)
          if helper else nullcontext()):
        return render(case.proposal(), column_types=types or None,
                      available_columns=set(before), do_file=True)


def golden_blocks() -> dict:
    """The do-file form of each case, for golden/dofile-form.json."""
    found = {case.name: first_block(case) for case in tps.CASES}
    found.update({case.name: second_block(case) for case in CASES_2})
    return found


def edge_lines(data: dict, types: dict) -> list[str]:
    """A blank number cell of a source column becomes .a. The executor reads
    it as blank. The cases with a text of spaces are cases of
    test_plain_stata_parity.py, where the executor reads the same text."""
    return [f"replace {name} = .a if {name} == ." for name in data
            if types.get(name) != "string"]


def parity_text() -> tuple[str, int]:
    """One do-file with both forms of each case, and the count of its
    CASE_OK lines."""
    text = ["clear all", "set more off"]
    count = 0
    for number, case in enumerate(tps.CASES, start=1):
        columns = case.columns()
        variable = case.proposal()["variable"]
        # The plain helper form gives the values of the compiled form.
        expected = [found[variable] for found in tps.case_values(case, columns)]
        string = template_adapter._value_kind(variable) == "string"
        source = {name: value for name, value in columns.items() if name != "lstatus"}
        for form, values in (("plain", expected[0]), ("helper", expected[1])):
            block = first_block(case, helper=form == "helper")
            text += [f"* ==== 1.{number} {case.name}, {form}",
                     *tps.setup_lines(columns, case.types),
                     *edge_lines(source, case.types), "gen long rowid = _n",
                     block.rstrip("\n"),
                     *tps.assertion_lines(variable, values, string), "assert rowid == _n",
                     *tps.wrong_lines(variable, values, string),
                     f'display "CASE_OK {form} 1.{number}"']
            count += 1
    for number, case in enumerate(CASES_2, start=1):
        variable = case.proposal()["variable"]
        string = template_adapter._value_kind(variable) == "string"
        data = case.data()
        values = tps.executor_rows_2(case, data)
        before, _approved = tps.split_data(case, data)
        for form in ("plain", "helper"):
            block = second_block(case, helper=form == "helper")
            text += [f"* ==== 2.{number} {case.name}, {form}",
                     *tps.data_lines(data, case.types, case.formats)[:-1],
                     *edge_lines(before, case.types), "gen long rowid = _n",
                     block.rstrip("\n"),
                     *tps.assertion_lines(variable, values, string), "assert rowid == _n",
                     *tps.wrong_lines(variable, values, string),
                     f'display "CASE_OK {form} 2.{number}"']
            count += 1
    text.append(f'display "{tps.PASSED}"')
    return "\n".join(text) + "\n", count


class TheDoFileFormTests(unittest.TestCase):
    """The checks that need no Stata."""

    def test_each_form_matches_the_golden_and_has_no_mark(self):
        golden = json.loads(GOLDEN.read_text(encoding="utf-8"))["blocks"]
        found = golden_blocks()
        self.assertEqual(golden, found)
        for name, block in found.items():
            with self.subTest(case=name):
                self.assertEqual([], compiled_marks(block))
                self.assertNotIn("confirm new variable", block)

    def test_the_card_keeps_its_bytes(self):
        for case in tps.CASES_2:
            with self.subTest(case=case.name):
                before, _approved = tps.split_data(case, case.data())
                types = {name: case.types[name] for name in before}
                card = render(case.proposal(), column_types=types or None,
                              available_columns=set(before))
                self.assertEqual(tps.blocks_2(case)[0], card)

    def test_the_plain_helper_form_has_no_tempvar(self):
        for case in CASES_2:
            with self.subTest(case=case.name):
                block = second_block(case, helper=True)
                self.assertNotIn("tempvar", block)
                self.assertNotRegex(block, r"\bgld_")

    def test_long_code_lists(self):
        whole = second_block(EXTRA[3])
        self.assertIn("replace whours = . if !inrange(form, 1, 260) | form != int(form)",
                      whole)
        self.assertNotIn("inlist(", whole)
        gaps = second_block(EXTRA[4])
        self.assertIn("gen byte _universe = 0", gaps)
        self.assertEqual(2, gaps.count("replace _universe = 1 if"))
        self.assertIn("replace whours = . if _universe != 1", gaps)
        self.assertIn("drop _universe", gaps)
        kept = second_block(EXTRA[5])
        self.assertEqual(2, kept.count("inlist(form,"))
        self.assertNotIn("inrange(", kept)

    def test_a_raw_column_that_is_an_input_keeps_its_gld_name(self):
        template = template_adapter.Template.from_path()
        record = export_do.ExportRecord(
            "whours", Path("/tmp/attempt"), None, "LBR", fx.copy_of("whours", "age"),
            {}, "", "r")
        renames = export_do.raw_renames(("age", "hours"), template)
        self.assertEqual({"age": "__age_raw_0"}, renames)
        self.assertEqual({"age": "__age_raw_0"}, export_do._used_renames(record, renames))
        self.assertEqual({}, export_do._used_renames(
            export_do.replace(record, inputs=("age",)), renames))


@unittest.skipUnless(STATA, "GLD_STATA_EXE is not configured")
class TheDoFileStataTests(unittest.TestCase):
    """Real Stata runs the do-file form."""

    def test_each_form_gives_the_replay_rows_and_a_changed_value_fails(self):
        text, count = parity_text()
        with tempfile.TemporaryDirectory(prefix="gld-dofile-form-") as directory:
            output = tps.run_stata(text, Path(directory))
        self.assertIn(f"\n{tps.PASSED}\n", output, output[-6000:])
        self.assertEqual(count, sum(1 for line in output.splitlines()
                                    if line.startswith("CASE_OK ")))
        self.assertEqual(2 * (len(tps.CASES) + len(CASES_2)), count)

    def test_an_input_reads_the_gld_column_and_a_source_reads_the_raw_column(self):
        # The raw age is 20, 40 and blank. The GLD age that an earlier block
        # made is the raw age + 100. Both values are invented.
        template = template_adapter.Template.from_path()
        renames = export_do.raw_renames(("age",), template)
        record = export_do.ExportRecord(
            "whours", Path("/tmp/attempt"), None, "LBR", fx.copy_of("whours", "age"),
            {}, "", "r")
        lines = ["clear all", "set obs 3", "gen double lstatus = 1",
                 "gen double age = 20 in 1",
                 "replace age = 40 in 2", "rename age __age_raw_0",
                 "gen double age = __age_raw_0 + 100"]
        for inputs, expected in (((), (20, 40)), (("age",), (120, 140))):
            used = export_do._used_renames(export_do.replace(record, inputs=inputs),
                                           renames)
            proposal = export_do._renamed_proposal(fx.copy_of("whours", "age"), used)
            columns = {used.get("age", "age")}
            block = render(proposal, available_columns=columns,
                           column_types={name: "numeric" for name in columns},
                           do_file=True)
            lines += [block.rstrip("\n"), f"assert whours == {expected[0]} in 1",
                      f"assert whours == {expected[1]} in 2", "assert whours == . in 3",
                      "drop whours"]
        lines.append(f'display "{tps.PASSED}"')
        with tempfile.TemporaryDirectory(prefix="gld-dofile-input-") as directory:
            output = tps.run_stata("\n".join(lines) + "\n", Path(directory))
        self.assertIn(f"\n{tps.PASSED}\n", output, output[-4000:])


@unittest.skipUnless(STATA, "GLD_STATA_EXE is not configured")
class TheExportStataTests(unittest.TestCase):
    """The value check of the fixture export with real Stata."""

    def setUp(self):
        from test_readable_export import ReadableCase  # noqa: PLC0415
        self.case = ReadableCase()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.approve_all()

    def check(self, result, text):
        """The status of the value check of ``text`` as the do-file."""
        import hashlib  # noqa: PLC0415
        path = Path(result.path)
        old = hashlib.sha256(path.read_bytes()).hexdigest()
        path.write_text(text, encoding="utf-8")
        new = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest = Path(result.manifest_path)
        manifest.write_text(manifest.read_text(encoding="utf-8").replace(old, new),
                            encoding="utf-8")
        report = export_verify.verify_export(result, stata_exe=STATA)
        return report["status"], report

    def test_the_export_passes_and_a_planted_fault_fails(self):
        result = export_do.export_survey(self.case.survey)
        text = result.path.read_text(encoding="utf-8")
        self.assertNotIn("tempvar", text)
        status, report = self.check(result, text)
        self.assertEqual("passed", status, report)
        wrong = text.replace("replace male = 1 if q_work == 1",
                             "replace male = 0 if q_work == 1")
        self.assertNotEqual(text, wrong)
        self.assertEqual("failed", self.check(result, wrong)[0])

    def test_a_failed_render_needs_its_restore_wrapper(self):
        real = export_do._render_again

        def failing(record, store, **options):
            if record.variable == "male":
                raise template_adapter.UnsupportedConstruction(
                    "Invented fault of the renderer: male")
            return real(record, store, **options)

        with mock.patch.object(export_do, "_render_again", side_effect=failing):
            result = export_do.export_survey(self.case.survey)
        text = result.path.read_text(encoding="utf-8")
        start = text.index(export_do.RESTORE_COMMENT)
        block = text[start:text.index("*</_male_>", start)]
        self.assertIn("clonevar age = __age_raw_0", block)
        self.assertIn(template_adapter.PLAIN_HELPER_HEAD + "the new render failed", block)
        self.assertNotRegex(block, r"`|\btempvar\b")
        status, report = self.check(result, text)
        self.assertEqual("passed", status, report)
        bare = re.sub(r"(?ms)^\* Give the raw columns.*?(?=^\*<_male_>)", "", text)
        bare = re.sub(r"(?m)^(\*</_male_>\n)(?:drop age\n)?(?:rename _kept_age age\n)?",
                      r"\1", bare)
        self.assertNotIn(export_do.RESTORE_COMMENT, bare)
        self.assertEqual("failed", self.check(result, bare)[0])


if __name__ == "__main__":
    unittest.main()

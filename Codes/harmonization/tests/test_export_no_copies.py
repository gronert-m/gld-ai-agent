"""The do-file makes no copy of a source column under a new name.

Added (2026-11-12, no source copies). An approved proposal can ask for a
copy of a source column (preserve_and_compare.preserved_names). Before, the
block of the variable held "clonevar <name> = <source>", the final keep line
kept the name, and two approved blocks with one name stopped the export:
"Preserved source aliases collide across approved blocks:
industry_major_source". Owner, 2026-11-12: "the final step should only just
be consolidating all the code that's produced in every variable card. It's
that simple." Now the do-file has no such line, and the final file holds
only the GLD variables.

The fixture is the invented survey of test_readable_export with more
copies:

- male and marital copy q_work to work_source (one name, one source). male
  gets the plain form and marital keeps its saved block.
- urban copies Urban_Rural to geo_source and subnatid1 copies Region to
  geo_source (one name, two sources).
- age and weight have the name of a raw column, with the copies age_orig and
  weight_orig. Each block builds its result from the raw column that the
  export restores before the block.

The tests:

- no block of the do-file copies a source column, in the plain form and in
  the saved form, and the saved approvals keep their bytes;
- the final keep line and the order line are the lines of the template;
- export.json names the copies of each block with the reason, and report.md
  has one line with the count and the names;
- a copy whose name a later block reads stays as a helper;
- a survey with no such copy gets no new key and no new line;
- Stata runs each do-file, every approved variable matches the Python
  replay, and the final file holds only GLD variables (GLD_STATA_EXE);
- the other direction: with the copy lines back in the blocks, Stata stops
  at the second copy of one name.

A name of a copy that is the name of a raw column, or of a GLD variable,
cannot come from an approval: the render and the replay refuse it. So the
tests of that name build the records by hand, and Stata runs the blocks.

Every column, code, label and value here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import export_do  # noqa: E402
import export_verify  # noqa: E402
import template_adapter  # noqa: E402
import test_readable_export as readable  # noqa: E402
from test_geo_stata_parity import setup_lines  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402

STATA = readable.STATA
PASSED = "NO_COPIES_PASSED"
# (variable, name of the copy, source column), in the order of the template.
COPIES = (("weight", "weight_orig", "weight"), ("urban", "geo_source", "Urban_Rural"),
          ("subnatid1", "geo_source", "Region"), ("age", "age_orig", "age"),
          ("male", "work_source", "q_work"), ("marital", "work_source", "q_work"))
NAMES = sorted({name for _variable, name, _source in COPIES})
COPY_LINE = re.compile(r"(?m)^\s*clonevar\s+(?:" + "|".join(NAMES) + r")\b")


def keep(parts: dict, source: str, name: str) -> None:
    """Add the copy of ``source`` under ``name`` to the invented proposal."""
    parts["preserve_and_compare"] = {
        "provided_source_ids": [source],
        "preserved_names": [{"source_id": source, "name": name}],
        "comparison": "not_needed", "reason": "Keep the invented column."}


def proposals(copies: bool = True) -> dict:
    """The invented proposals of test_readable_export with the copies of
    COPIES. With ``copies`` False no proposal asks for a copy: age and
    weight are gone, because a target with the name of a raw column needs
    its copy in the proposal. marital is gone too, because it needs the
    approved age."""
    found = readable.proposals()
    if not copies:
        return {name: found[name] for name in ("urban", "subnatid1", "male")}
    for variable, name, source in COPIES:
        if variable not in ("age", "weight"):
            keep(found[variable][1], source, name)
    return found


class CopiesCase(readable.ReadableCase):
    """The invented survey with the compiled approvals of proposals()."""

    copies = True

    def approve_all(self):
        real = template_adapter._note_lines
        with mock.patch.object(template_adapter, "_plain_lines", return_value=None), \
                mock.patch.object(template_adapter, "_note_lines",
                                  side_effect=readable.note_lines(real)):
            for variable, (section, parts) in proposals(self.copies).items():
                self.approve(variable, section, parts)


class NoCopiesCase(CopiesCase):
    copies = False


def all_saved(result) -> dict:
    """The ``saved`` option that keeps the saved block of each variable."""
    return {name: export_do.STATA_REASON for name in result.included}


def final_lines(text: str) -> list[str]:
    return [line for line in text.splitlines()
            if line.lstrip().startswith(("keep countrycode", "order countrycode"))]


def final_columns(report: dict) -> set[str]:
    """The columns of the final file of a Stata check, with no column of
    the check itself."""
    data, _meta = export_verify._read(Path(report["final_path"]))
    return {name for name in data.columns if not name.startswith("_gld_export_")}


class TheNoCopiesExportTests(unittest.TestCase):
    """The export of approvals that ask for copies, with no Stata."""

    @classmethod
    def setUpClass(cls):
        cls.case = CopiesCase()
        cls.case.setUp()
        cls.case.approve_all()
        cls.before = cls.case.attempt_files()
        cls.plain = export_do.export_survey(cls.case.survey)
        cls.saved = export_do.export_survey(cls.case.survey, saved=all_saved(cls.plain))
        cls.template = template_adapter.Template.from_path()

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def forms(self):
        return (("plain", self.plain), ("saved", self.saved))

    def test_the_fixture_has_each_form_and_two_blocks_with_one_name(self):
        self.assertEqual({name for name, _alias, _source in COPIES},
                         set(self.plain.included), self.plain.pending)
        forms = {record.variable: record.form for record in self.plain.records}
        self.assertEqual({**dict.fromkeys(readable.PLAIN, export_do.FORM_PLAIN),
                          **dict.fromkeys(readable.SAVED, export_do.FORM_SAVED)}, forms)
        # CHANGED (2026-11-14, plain do-file): the second try gives the plain
        # helper form. It was FORM_SAVED.
        self.assertEqual({export_do.FORM_HELPER},
                         {record.form for record in self.saved.records})
        # Each saved block and each new block holds the line of its copy, so
        # the do-file of before held it too. CHANGED (2026-11-14, plain
        # do-file): a new block reads the renamed source.
        for result in (self.plain, self.saved):
            for record in result.records:
                name, source = next((alias, source) for variable, alias, source in COPIES
                                    if variable == record.variable)
                with self.subTest(variable=record.variable, form=record.form):
                    self.assertIn(f"clonevar {name} = {source}\n", record.block)
                    if record.form in (export_do.FORM_PLAIN, export_do.FORM_HELPER):
                        renamed = record.renames.get(source, source)
                        self.assertIn(f"clonevar {name} = {renamed}\n",
                                      record.plain_block)

    def test_no_block_of_the_do_file_copies_a_source_column(self):
        for form, result in self.forms():
            text = result.path.read_text(encoding="utf-8")
            with self.subTest(form=form):
                self.assertIsNone(COPY_LINE.search(text))
                for name in NAMES:
                    self.assertNotRegex(text, rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])")
                # CHANGED (2026-11-14, plain do-file): one rename step takes
                # the place of the hidden raw copies of the export.
                self.assertIn("rename age __age_raw_0\n", text)
                self.assertNotIn("_raw_age", text)
                self.assertNotIn("capture drop", text)

    def test_a_block_is_its_block_with_no_copy_line(self):
        for form, result in self.forms():
            text = result.path.read_text(encoding="utf-8")
            for record in result.records:
                name, source = record.left_out[0]
                # CHANGED (2026-11-14, plain do-file): a new block (plain or
                # plain helper form) reads the renamed source.
                new = record.form in (export_do.FORM_PLAIN, export_do.FORM_HELPER)
                whole = record.plain_block if new else record.block
                source = record.renames.get(source, source) if new else source
                with self.subTest(form=form, variable=record.variable):
                    lines = whole.rstrip("\n").split("\n")
                    copy = [line for line in lines
                            if line.strip() == f"clonevar {name} = {source}"]
                    self.assertEqual(1, len(copy))
                    lines.remove(copy[0])
                    block = readable.block_of(text, record.variable).rstrip("\n").split("\n")
                    # The do-file notes of the decision follow the open tag.
                    self.assertEqual(lines, [line for line in block
                                             if line != "\t* Note: " + readable.DECISION_NOTE])

    def test_the_final_keep_and_order_lines_are_the_lines_of_the_template(self):
        expected = final_lines(self.template.text)
        self.assertEqual(2, len(expected))
        for form, result in self.forms():
            with self.subTest(form=form):
                found = final_lines(result.path.read_text(encoding="utf-8"))
                self.assertEqual(expected, found)
                for line in found:
                    self.assertLessEqual(set(line.split()[1:]), set(self.template.blocks))
                self.assertEqual({}, dict(result.aliases))

    def test_export_json_names_the_copies_of_each_block(self):
        for form, result in self.forms():
            text = result.path.read_text(encoding="utf-8")
            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual({}, manifest["preserved_names"])
            items = {item["variable"]: item for item in manifest["records"]}
            for variable, name, source in COPIES:
                item = items[variable]
                with self.subTest(form=form, variable=variable):
                    self.assertEqual([{"name": name, "source_id": source}],
                                     item["copies_left_out"])
                    self.assertEqual(export_do.COPIES_REASON, item["copies_left_out_reason"])
                    self.assertEqual("the final file holds only the GLD variables",
                                     item["copies_left_out_reason"])
                    self.assertEqual(hashlib.sha256(readable.block_of(text, variable)
                                                    .encode("utf-8")).hexdigest(),
                                     item["dofile_block_sha256"])
                    attempt = self.case.work / item["attempt"]
                    self.assertEqual(hashlib.sha256(
                        (attempt / "rendered-block.do").read_bytes()).hexdigest(),
                        item["block_sha256"])
                    if form == "saved":
                        # CHANGED (2026-11-14, plain do-file): the plain
                        # helper form. It was "saved".
                        self.assertEqual(("plain helper", export_do.STATA_REASON),
                                         (item["form"], item["form_reason"]))

    def test_report_md_has_one_line_with_the_count_and_the_names(self):
        line = ("The final file holds only the GLD variables. The export left out 6 "
                "copies of source columns: weight_orig (weight), geo_source (urban), "
                "geo_source (subnatid1), age_orig (age), work_source (male), "
                "work_source (marital).")
        for form, result in self.forms():
            with self.subTest(form=form):
                self.assertEqual(1, result.report_path.read_text(encoding="utf-8")
                                 .splitlines().count(line))
                self.assertEqual(set(COPIES), set(result.copies))
        self.assertEqual("The final file holds only the GLD variables. The export left "
                         "out 1 copy of source columns: a_copy (age).",
                         export_do._copies_line((("age", "a_copy", "x"),)))

    def test_the_saved_approvals_and_the_replay_do_not_change(self):
        self.assertEqual(self.before, self.case.attempt_files())
        for form, result in self.forms():
            with self.subTest(form=form):
                self.assertEqual(set(result.included),
                                 set(export_do.replay_export(result)))

    def test_a_later_block_that_reads_the_copy_keeps_it_as_a_helper(self):
        real = template_adapter._Plain.lines

        def lines(plain):
            found = real(plain)
            if found is not None and plain.variable == "male":
                found = [*found, "confirm numeric variable age_orig"]
            return found

        with mock.patch.object(template_adapter._Plain, "lines", lines):
            result = export_do.export_survey(self.case.survey)
        text = result.path.read_text(encoding="utf-8")
        records = {record.variable: record for record in result.records}
        self.assertEqual((), records["age"].left_out)
        # CHANGED (2026-11-14, plain do-file): the copy reads the renamed raw
        # age. It read age.
        self.assertIn("\tclonevar age_orig = __age_raw_0\n", readable.block_of(text, "age"))
        self.assertIn("confirm numeric variable age_orig", readable.block_of(text, "male"))
        # The other copies are gone, and the final lines name no copy.
        self.assertEqual(1, len(re.findall(COPY_LINE, text)))
        self.assertEqual(final_lines(self.template.text), final_lines(text))
        self.assertEqual({}, dict(result.aliases))
        items = {item["variable"]: item for item in
                 json.loads(result.manifest_path.read_text(encoding="utf-8"))["records"]}
        self.assertNotIn("copies_left_out", items["age"])
        self.assertIn("copies_left_out", items["male"])


def record(variable: str, block: list[str], copies=(), sources=()) -> export_do.ExportRecord:
    """An invented approved block, made by hand."""
    proposal = {"sources": [{"id": source, "kind": "raw_answer"} for source in sources],
                "preserve_and_compare": {"preserved_names": [
                    {"source_id": source, "name": name} for name, source in copies]}}
    text = "\n".join([f"*<_{variable}_>", *block, f"*</_{variable}_>"])
    return export_do.ExportRecord(variable, Path("/tmp/attempt"), None, "GEO", proposal, {},
                                  text, "r")


class TheNamesTests(unittest.TestCase):
    """The names that stopped the export before, with records made by hand."""

    @classmethod
    def setUpClass(cls):
        cls.template = template_adapter.Template.from_path()

    def test_no_name_stops_the_export(self):
        # One name in two blocks, the name of a raw column and the name of a
        # GLD variable: each one raised ExportError before.
        urban = record("urban", ["gen double urban = q1", "clonevar q2 = q1"],
                       [("q2", "q1")], ["q1"])
        male = record("male", ["gen double male = q2", "clonevar age = q2",
                               "clonevar kept = q1"],
                      [("age", "q2"), ("kept", "q1")], ["q2"])
        marital = record("marital", ["gen double marital = q1", "clonevar kept = q1"],
                         [("kept", "q1")], ["q1"])
        found = export_do._without_copies((urban, male, marital), ("q1", "q2"),
                                          self.template)
        self.assertEqual([(("q2", "q1"),), (("age", "q2"), ("kept", "q1")),
                          (("kept", "q1"),)], [item.left_out for item in found])
        for item in found:
            self.assertNotIn("clonevar", item.do_file_block())
            # The saved block keeps its bytes.
            self.assertIn("clonevar", item.block)

    def test_a_copy_that_a_code_line_reads_stays(self):
        year = record("year", ["gen double _new = 2024", "clonevar year_src = year",
                               "drop year", "rename _new year"],
                      [("year_src", "year")], ["year"])
        reads = record("hsize", ["gen double hsize = year_src"], sources=["x"])
        says = record("hsize", ["* year_src is the raw year", "gen double hsize = x"],
                      sources=["x"])
        found = export_do._without_copies((year, reads), ("year", "x"), self.template)
        self.assertEqual((), found[0].left_out)
        self.assertIn("clonevar year_src = year", found[0].do_file_block())
        # CHANGED (2026-11-14, plain do-file): _raw_sources is gone. The
        # renames of the block hold the source of the copy that stays.
        self.assertEqual({"year": "__year_raw_0"},
                         export_do._used_renames(found[0], {"year": "__year_raw_0"}))
        # The other direction: a comment that names the copy does not keep it.
        found = export_do._without_copies((year, says), ("year", "x"), self.template)
        self.assertEqual((("year_src", "year"),), found[0].left_out)
        self.assertNotIn("year_src", found[0].do_file_block())

    def test_a_source_of_a_copy_alone_gets_no_restore(self):
        # urban copies the raw age and does not read it. Before, the export
        # restored the raw age around the block for the copy line.
        pending = dict.fromkeys(self.template.blocks, "skipped")
        urban = record("urban", ["gen double urban = q1", "clonevar age_kept = age"],
                       [("age_kept", "age")], ["q1"])
        # CHANGED (2026-11-14, plain do-file): _raw_sources is gone, and no
        # block restores a raw column. The asserts on _raw_sources went.
        found = export_do._without_copies((urban,), ("q1", "age"), self.template)
        text = export_do._compose(self.template, found, pending, ("q1", "age"), [],
                                  "use raw, clear", {})
        self.assertNotIn("uses the raw age", text)
        self.assertNotIn("clonevar", text)
        self.assertNotIn("age_kept", text)

    @unittest.skipUnless(STATA, "GLD_STATA_EXE is not configured")
    def test_stata_runs_the_blocks_of_the_names_that_stopped_the_export(self):
        # q2 is a raw column, and age is a GLD variable with a raw column.
        columns = {"q1": [1.0, 2.0, 1.0], "q2": [5.0, 6.0, 7.0], "age": [30.0, 40.0, 50.0]}
        types = dict.fromkeys(columns, "numeric")
        urban = record("urban", ["gen double urban = q1 + 10", "clonevar q2 = q1"],
                       [("q2", "q1")], ["q1"])
        male = record("male", ["gen double male = q2 + 20", "clonevar age = q2",
                               "clonevar kept = q1"],
                      [("age", "q2"), ("kept", "q1")], ["q2"])
        marital = record("marital", ["gen double marital = q1 + 30", "clonevar kept = q1"],
                         [("kept", "q1")], ["q1"])
        asserts = ["assert urban == q1 + 10", "assert male == q2 + 20",
                   "assert marital == q1 + 30", "assert q2 == 4 + _n",
                   "assert age == 20 + 10 * _n", "capture confirm variable kept",
                   "assert _rc != 0"]

        def program(records):
            blocks = [line for item in records
                      for line in item.do_file_block().splitlines()]
            return "\n".join(["clear all", "set more off", *setup_lines(columns, types),
                              *blocks, *asserts, f'display "{PASSED}"', ""])

        found = export_do._without_copies((urban, male, marital), tuple(columns),
                                          self.template)
        self.assertIn(f"\n{PASSED}\n", run_stata(program(found)))
        # The other direction: the blocks of before stop at the first copy.
        output = run_stata(program((urban, male, marital)))
        self.assertNotIn(f"\n{PASSED}\n", output)
        self.assertIn("already defined", output)


class TheSurveyWithNoCopyTests(unittest.TestCase):
    """A survey whose approvals ask for no copy gets no new key and no new
    line."""

    @classmethod
    def setUpClass(cls):
        cls.case = NoCopiesCase()
        cls.case.setUp()
        cls.case.approve_all()
        cls.result = export_do.export_survey(cls.case.survey)

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def test_the_export_has_no_key_and_no_line_of_a_copy(self):
        result = self.result
        self.assertEqual({"urban", "subnatid1", "male"}, set(result.included),
                         result.pending)
        self.assertEqual((), result.copies)
        self.assertEqual({}, dict(result.aliases))
        self.assertEqual({()}, {item.left_out for item in result.records})
        manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
        self.assertEqual({}, manifest["preserved_names"])
        for item in manifest["records"]:
            self.assertEqual([], [key for key in item if key.startswith("copies")])
        self.assertNotIn("copies of source columns", result.report_path.read_text())
        # The records are the objects of before: _without_copies changes none.
        self.assertIs(result.records, export_do._without_copies(
            result.records, result.columns, template_adapter.Template.from_path()))


@unittest.skipUnless(STATA, "GLD_STATA_EXE is not configured")
class TheNoCopiesStataTests(unittest.TestCase):
    """Stata runs the do-file of approvals that ask for copies."""

    @classmethod
    def setUpClass(cls):
        cls.case = CopiesCase()
        cls.case.setUp()
        cls.case.approve_all()
        cls.blocks = set(template_adapter.Template.from_path().blocks)

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def check(self, result):
        report = export_verify.verify_export(result, stata_exe=STATA)
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(len(result.included), report["variables_compared"])
        self.assertEqual(0, report["aliases_compared"])
        columns = final_columns(report)
        # The final file holds only GLD variables: no copy and no helper.
        self.assertLessEqual(columns, self.blocks)
        self.assertLessEqual(set(result.included), columns)
        self.assertFalse(columns & set(NAMES))
        self.assertFalse([name for name in columns if name.startswith("_")])
        return report

    def values(self, result, report, variable):
        """The rows of ``variable`` in the final file, in the order of the
        assembly, next to the rows of the Python replay."""
        data, _meta = export_verify._read(Path(report["final_path"]))
        data = data.sort_values(export_verify.ROW_TOKEN)
        return data[variable].tolist(), list(export_do.replay_export(result)[variable])

    def test_stata_passes_the_plain_form_and_the_final_file_has_only_gld_variables(self):
        result = export_do.export_survey(self.case.survey)
        report = self.check(result)
        # age and weight have the name of a raw column. Each one holds the
        # rows of the Python replay, the same rows as before this change.
        for variable in ("age", "weight"):
            found, expected = self.values(result, report, variable)
            self.assertEqual(len(readable.AGE), len(found))
            for left, right in zip(found, expected):
                self.assertTrue(export_verify._same_result(right, left, "double"),
                                (variable, found, expected))
        age, _expected = self.values(result, report, "age")
        self.assertNotEqual([float(value) for value in readable.AGE], age)

    def test_stata_passes_the_saved_form_and_the_final_file_has_only_gld_variables(self):
        first = export_do.export_survey(self.case.survey)
        result = export_do.export_survey(self.case.survey, saved=all_saved(first))
        # CHANGED (2026-11-14, plain do-file): the plain helper form. It was
        # FORM_SAVED.
        self.assertEqual({export_do.FORM_HELPER}, {item.form for item in result.records})
        report = self.check(result)
        for variable in ("age", "weight"):
            found, expected = self.values(result, report, variable)
            for left, right in zip(found, expected):
                self.assertTrue(export_verify._same_result(right, left, "double"),
                                (variable, found, expected))

    def test_a_copy_that_a_later_block_reads_is_a_helper_and_stata_passes(self):
        real = template_adapter._Plain.lines

        def lines(plain):
            found = real(plain)
            if found is not None and plain.variable == "male":
                found = [*found, "confirm numeric variable age_orig"]
            return found

        with mock.patch.object(template_adapter._Plain, "lines", lines):
            result = export_do.export_survey(self.case.survey)
        text = result.path.read_text(encoding="utf-8")
        # CHANGED (2026-11-14, plain do-file): the renamed raw age.
        self.assertIn("\tclonevar age_orig = __age_raw_0\n", readable.block_of(text, "age"))
        self.check(result)

    def test_with_the_copy_lines_back_stata_stops_at_the_second_copy(self):
        # The other direction: the do-file of before, with one name in two
        # blocks, does not pass Stata. So the check above can fail.
        with mock.patch.object(export_do, "_without_copies",
                               side_effect=lambda records, raw, template: records):
            result = export_do.export_survey(self.case.survey)
        text = result.path.read_text(encoding="utf-8")
        self.assertEqual(len(COPIES), len(re.findall(COPY_LINE, text)))
        report = export_verify.verify_export(result, stata_exe=STATA)
        self.assertEqual("failed", report["status"], report)
        self.assertIn(110, report["repair"]["r_codes"])


if __name__ == "__main__":
    unittest.main()

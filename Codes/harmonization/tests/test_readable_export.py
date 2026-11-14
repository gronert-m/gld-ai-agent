"""The export writes each approved block again in the plain form, and Stata proves it.

Added (2026-10-28, readable export). Owner, 2026-10-28: "at the end, when we
have the codes ready, we would convert them all to a readable code. So rather
than the kind of like the hardcore coding you did for each variable card, we
would convert those codes into like a readable format." An approval that was
saved before the plain form keeps its compiled block (rendered-block.do). The
export renders each approved block again from its approved proposal and
writes the plain block into the do-file. The saved approval does not change.

The fixture makes code attempts of six invented proposals and approves
them, with _plain_lines patched to None, so each saved block is in the
compiled form, as test_plain_writer.compiled_case renders it. The kinds:

- urban, a recode, with an old note line that names the reviewer;
- subnatid1, a recode with a limitation note, a decision note and one more
  note of the saved block that the new block lacks;
- weight, divide_by_periods (an operation with helpers) over the raw weight,
  with the preserved name weight_orig;
- age, a copy with the universe q_work == 1, the declared missing code 99 and
  the preserved name age_orig;
- male, a recode with the universe "raw age >= 30", so the export restores the
  raw age around the block (_raw_age and _hold_age);
- marital, a recode whose universe lists 260 numbers, so the new block keeps
  the compiled form and the do-file keeps the saved block.

The tests:

- each block of the do-file has its form, and export.json records it with the
  sha256 of the block in the do-file;
- the notes: the limitation note, the decision note and the note that the new
  block lacked (with one flag) are in the block, and the reviewer line is gone
  with no flag;
- the do-file holds no tempvar and no gld_ name in a plain block, and the
  scan finds both in a planted block;
- a render that fails keeps the saved block with one flag, and the export
  goes on;
- Stata runs the whole do-file, and every approved variable matches the
  Python replay (GLD_STATA_EXE);
- a plain block that Stata does not pass goes back to its saved block, with
  no repair and no model call, and a flag names it; with correct blocks
  Stata runs once.

Every column, code, label and value here is invented. No model call and no
network call happen.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import export_do  # noqa: E402
import export_repair  # noqa: E402
import export_run  # noqa: E402
import export_verify  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import readiness_chat  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import template_adapter  # noqa: E402
from test_plain_writer import compiled_marks  # noqa: E402

STATA = os.environ.get("GLD_STATA_EXE")
# The raw age of the invented survey: 99 is the declared missing code of the
# age copy.
AGE = [20, 99, 48, 62]
REVIEWER_LINE = ["\t* Coded by the reviewer (card talk of 2026-10-27, message 1): "
                 "Urban_Rural code 1", "\t*   to 1."]
OLD_NOTE = "An invented note of an earlier render."
FILL_NOTE = "Invented caveat of the fill."
DECISION_NOTE = "Invented caveat of the owner."
# CHANGED (2026-11-14, plain do-file): marital has the plain form. Its 260
# codes give one inrange() line in the do-file form. Before, it kept the
# saved block, because the plain writer refused more than 250 numbers.
PLAIN = ("urban", "subnatid1", "weight", "age", "male", "marital")
SAVED = ()


def source(column, kind="raw_answer", codes=()):
    return {"id": column, "kind": kind, "missing_codes": list(codes)}


def evidence(column):
    return [{"id": "e1", "kind": "profile", "reference": column, "page": None,
             "quote": None}]


def proposals() -> dict:
    """The invented proposals of the fixture, by variable, with their agent."""
    urban = geo.urban_recode()
    subnatid1 = geo.subnatid1_recode()
    subnatid1["limitations"] = [{"affected_refs": [], "issue": FILL_NOTE,
                                 "needed_evidence": "None."}]
    weight = {"sources": [source("weight"), source("Region")],
              "evidence": evidence("weight"), "domain": {},
              "construction": {
                  "strategy": "calculation_or_derivation",
                  "operation": "divide_by_periods", "source_id": "weight",
                  "period_id": "Region", "evidence_refs": ["e1"],
                  "explanation": "The invented weight expands each region."},
              "preserve_and_compare": {
                  "provided_source_ids": ["weight"],
                  "preserved_names": [{"source_id": "weight", "name": "weight_orig"}],
                  "comparison": "not_needed", "reason": "Keep the invented weight."}}
    age = {"sources": [source("age", "provided_classification", [99]),
                       source("q_work")],
           "evidence": evidence("age"),
           "domain": {"source_form": "exact_age_years", "unit": "years",
                      "preferred_sources_unavailable": []},
           "applies_if": {"input": {"source_id": "q_work"}, "operator": "eq",
                          "value": 1},
           "construction": {"strategy": "direct_copy", "source_id": "age",
                            "conversion": "identity", "evidence_refs": ["e1"],
                            "explanation": "Copy the invented age."},
           "preserve_and_compare": {
               "provided_source_ids": ["age"],
               "preserved_names": [{"source_id": "age", "name": "age_orig"}],
               "comparison": "not_needed", "reason": "Keep the invented age."}}
    male = {"sources": [source("q_work"), source("age")],
            "evidence": evidence("q_work"), "domain": {},
            "applies_if": {"input": {"source_id": "age"}, "operator": "ge",
                           "value": 30},
            "construction": {
                "strategy": "recode_or_standardize", "source_id": "q_work",
                "mapping": [{"source_codes": [1], "target": 1, "evidence_refs": ["e1"]},
                            {"source_codes": [2], "target": 0, "evidence_refs": ["e1"]}],
                "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
                "explanation": "Map the invented codes."}}
    marital = {"sources": [source("q_work"), source("Region")],
               "evidence": evidence("q_work"), "domain": {},
               "applies_if": {"input": {"source_id": "Region"}, "operator": "in",
                              "value": list(range(1, 261))},
               "construction": {
                   "strategy": "recode_or_standardize", "source_id": "q_work",
                   "mapping": [{"source_codes": [1], "target": 1,
                                "evidence_refs": ["e1"]},
                               {"source_codes": [2], "target": 2,
                                "evidence_refs": ["e1"]}],
                   "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
                   "explanation": "Map the invented codes."}}
    return {"urban": ("GEO", urban), "subnatid1": ("GEO", subnatid1),
            "weight": ("SUR", weight), "age": ("DEM", age), "male": ("DEM", male),
            "marital": ("DEM", marital)}


def note_lines(real):
    """_note_lines of the run of the fixture: the old reviewer line before the
    notes of urban, and one more old note after the notes of subnatid1. They
    stand for a saved block of an earlier render."""
    def lines(proposal):
        found = real(proposal)
        if proposal.get("variable") == "urban":
            return [line.lstrip("\t") for line in REVIEWER_LINE] + found
        if proposal.get("variable") == "subnatid1":
            return found + template_adapter.note_lines([OLD_NOTE])
        return found
    return lines


class ReadableCase(rf.RunCase):
    """The invented survey with the raw age AGE and the compiled approvals of
    proposals()."""

    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_columns=None, **options):
            return real(case, extra_columns={**(extra_columns or {}), "age": AGE},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()
        # As in test_export_do.ExportTests: the fake merge of the payload
        # fixture is not needed, because persons.dta holds the assembled rows.
        import assembly  # noqa: PLC0415
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")

    def approve_all(self):
        """Approve the proposals in the compiled form of before."""
        real = template_adapter._note_lines
        with mock.patch.object(template_adapter, "_plain_lines", return_value=None), \
                mock.patch.object(template_adapter, "_note_lines",
                                  side_effect=note_lines(real)):
            for variable, (section, parts) in proposals().items():
                self.approve(variable, section, parts)

    def approve(self, variable, section, parts):
        payload = section_run._load_or_build_payload(self.survey, section=section)
        proposal = code_built.proposal_frame(payload, variable, section=section)
        for key in ("sources", "evidence", "domain", "construction",
                    "preserve_and_compare", "limitations"):
            if key in parts:
                proposal[key] = parts[key]
        if "applies_if" in parts:
            proposal["scope"]["applies_if"] = parts["applies_if"]
        elif parts.get("scope"):
            proposal["scope"]["applies_if"] = parts["scope"]["applies_if"]
        attempt = code_built.write_code_attempt(self.survey, payload, variable, proposal,
                                                section=section, basis="invented")
        section_run._execute_and_persist(self.survey, payload, attempt, section=section)
        if variable == "subnatid1":
            proposal_review.save_do_file_notes(attempt, [DECISION_NOTE])
        proposal_review.save_approval(attempt, review_acknowledged=True)
        return attempt

    def attempt_files(self):
        root = self.work / "variables"
        return {str(path.relative_to(root)): path.read_bytes()
                for path in sorted(root.rglob("*")) if path.is_file()
                and "attempts" in path.relative_to(root).parts}


def block_of(text: str, variable: str) -> str:
    match = re.search(rf"(?ms)^\*<_{variable}_>\n.*?^\*</_{variable}_>\n", text)
    if match is None:
        raise AssertionError(f"The do-file has no {variable} block.")
    return match.group(0)


def scan(block: str) -> list[str]:
    """The tempvar and gld_ marks of the code lines of one block: the
    compiled marks (test_plain_writer.compiled_marks) and each gld_ name."""
    marks = list(compiled_marks(block))
    for line in block.splitlines():
        code = line.strip()
        if code.startswith("*"):
            continue
        if re.search(r"\bgld_\w+", re.sub(r'"[^"]*"', '""', code)):
            marks.append("gld_: " + code)
    return marks


class TheReadableExportTests(unittest.TestCase):
    """The export of the compiled approvals, with no Stata."""

    @classmethod
    def setUpClass(cls):
        cls.case = ReadableCase()
        cls.case.setUp()
        cls.case.approve_all()
        cls.before = cls.case.attempt_files()
        cls.result = export_do.export_survey(cls.case.survey)
        cls.text = cls.result.path.read_text(encoding="utf-8")
        cls.manifest = json.loads(cls.result.manifest_path.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def records(self):
        return {record.variable: record for record in self.result.records}

    def test_every_approval_is_included_and_its_saved_block_is_compiled(self):
        records = self.records()
        self.assertEqual(set(PLAIN) | set(SAVED), set(records), self.result.pending)
        for variable, record in records.items():
            with self.subTest(variable=variable):
                self.assertTrue(compiled_marks(record.block), record.block)

    def test_each_block_has_its_form_and_export_json_records_it(self):
        records = self.records()
        items = {item["variable"]: item for item in self.manifest["records"]}
        for variable in PLAIN:
            with self.subTest(variable=variable):
                self.assertEqual(export_do.FORM_PLAIN, records[variable].form)
                self.assertEqual("plain", items[variable]["form"])
                self.assertNotIn("form_reason", items[variable])
                block = block_of(self.text, variable)
                self.assertEqual([], scan(block), block)
                self.assertNotEqual(records[variable].block, records[variable].plain_block)
        for variable in SAVED:
            with self.subTest(variable=variable):
                self.assertEqual(("saved", export_do.COMPILED_REASON),
                                 (items[variable]["form"], items[variable]["form_reason"]))
                # The do-file keeps the bytes of the saved block.
                self.assertIn(records[variable].block.rstrip("\n"), self.text)
                self.assertTrue(scan(block_of(self.text, variable)))
        for variable, item in items.items():
            with self.subTest(variable=variable):
                expected = hashlib.sha256(block_of(self.text, variable).encode("utf-8")) \
                    .hexdigest()
                self.assertEqual(expected, item["dofile_block_sha256"])
                attempt = self.case.work / item["attempt"]
                self.assertEqual(hashlib.sha256(
                    (attempt / "rendered-block.do").read_bytes()).hexdigest(),
                    item["block_sha256"])
        self.assertIn("## " + export_do.FORM_HEAD, self.result.report_path.read_text())
        # CHANGED (2026-11-14, plain do-file): the line counts the three
        # forms, and marital has the plain form.
        self.assertIn("The do-file writes 6 of the approved blocks in the plain form and "
                      "0 in the plain helper form. 0 blocks keep the saved block.",
                      self.result.report_path.read_text())

    def test_the_saved_approvals_do_not_change(self):
        self.assertEqual(self.before, self.case.attempt_files())
        self.assertEqual(set(self.result.included), set(export_do.replay_export(self.result)))

    def test_the_notes_of_the_saved_block_stay_and_the_reviewer_line_goes(self):
        block = block_of(self.text, "subnatid1").splitlines()
        self.assertEqual("*<_subnatid1_>", block[0])
        self.assertEqual("\t* Note: " + DECISION_NOTE, block[1])
        self.assertEqual("\t* Note: " + OLD_NOTE, block[2])
        self.assertIn("\t* Note: " + FILL_NOTE, block)
        self.assertEqual(1, block.count("\t* Note: " + OLD_NOTE))
        self.assertEqual(1, block.count("\t* Note: " + FILL_NOTE))
        flag = export_do.NOTES_FLAG.format(variable="subnatid1", count="1 note", them="it")
        self.assertEqual([flag], [line for line in self.result.form_flags
                                  if line.startswith("subnatid1")])
        self.assertIn("- " + flag, self.result.report_path.read_text())
        # The reviewer line is gone with no flag. The saved block holds it.
        urban = block_of(self.text, "urban")
        self.assertNotIn("Coded by the reviewer", urban)
        self.assertIn("Coded by the reviewer", self.records()["urban"].block)
        self.assertFalse([line for line in self.result.form_flags if line.startswith("urban")])
        for words in ("reviewer", "Reviewer", "your request"):
            self.assertNotIn(words, self.text)

    def test_the_raw_columns_get_new_names_once(self):
        # CHANGED (2026-11-14, plain do-file): one rename step after the
        # assembly takes the place of the raw copies, the holds, the
        # restores and the final drop. The blocks read the new names. The
        # test was test_the_raw_columns_come_back_with_plain_helper_names.
        text = self.text
        # The raw hhid and pid share a GLD name too.
        self.assertIn(export_do.ASSEMBLY_END + "\n* Rename the raw columns that have a "
                      "GLD name\nrename age __age_raw_0\nrename hhid __hhid_raw_0\n"
                      "rename pid __pid_raw_0\nrename weight __weight_raw_0\n", text)
        self.assertIn("replace male = . if missing(__age_raw_0) | __age_raw_0 < 30",
                      block_of(text, "male"))
        self.assertIn("gen double age = __age_raw_0 if", block_of(text, "age"))
        self.assertIn("\n" + export_do.FINAL_KEEP_MARKER, text)
        for mark in ("_raw_age", "_hold_", "clonevar", "capture drop", "tempvar",
                     "gld_export", "Move aside the raw value labels"):
            self.assertNotIn(mark, text)
        self.assertEqual((), self.result.helpers)
        self.assertEqual((("age", "__age_raw_0"), ("hhid", "__hhid_raw_0"),
                          ("pid", "__pid_raw_0"), ("weight", "__weight_raw_0")),
                         self.result.renamed)

    def test_the_scan_finds_a_tempvar_and_a_gld_name(self):
        self.assertEqual(["tempvar: tempvar gld_scope1", "gld_: tempvar gld_scope1"],
                         scan("tempvar gld_scope1"))
        self.assertEqual(["gld_: gen double x = gld_export_raw_0"],
                         scan("gen double x = gld_export_raw_0"))
        self.assertEqual([], scan('gen strL x = "gld_a tempvar"\n* tempvar gld_b'))

    def test_a_render_that_fails_keeps_the_saved_block_with_a_flag(self):
        real = export_do._render_again

        def failing(record, store):
            if record.variable == "urban":
                raise template_adapter.UnsupportedConstruction(
                    "Invented fault of the renderer: urban")
            return real(record, store)

        with mock.patch.object(export_do, "_render_again", side_effect=failing):
            result = export_do.export_survey(self.case.survey)
        records = {record.variable: record for record in result.records}
        self.assertEqual(export_do.FORM_SAVED, records["urban"].form)
        self.assertEqual("the new render failed: Invented fault of the renderer",
                         records["urban"].form_reason)
        flag = ("urban: the new render failed (Invented fault of the renderer), so the "
                "do-file keeps the saved block.")
        self.assertIn(flag, result.form_flags)
        self.assertIn("- " + flag, result.report_path.read_text())
        text = result.path.read_text(encoding="utf-8")
        # CHANGED (2026-11-14, plain do-file): the saved block gets plain
        # helper names in place of its tempvars, after one comment. Before,
        # the do-file held the bytes of the saved block.
        urban = block_of(text, "urban")
        self.assertIn(template_adapter.PLAIN_HELPER_HEAD + "the new render failed", urban)
        self.assertNotRegex(urban, r"\btempvar\b|`")
        self.assertIn("rename _result2 urban", urban)
        # The other blocks keep the plain form.
        for variable in ("subnatid1", "weight", "age", "male"):
            self.assertEqual(export_do.FORM_PLAIN, records[variable].form)

    def test_a_render_with_other_inputs_gives_another_block(self):
        # The other direction of the inputs: the column types of the payload
        # decide the confirm line of a copy. With no column type, the new age
        # block holds "confirm numeric variable age", and the test sees it.
        self.assertNotIn("confirm numeric variable age", block_of(self.text, "age"))
        real = export_do._render_again

        def untyped(record, store):
            return real(replace(record, render={**record.render, "column_types": {}}),
                        store)

        with mock.patch.object(export_do, "_render_again", side_effect=untyped):
            result = export_do.export_survey(self.case.survey)
        self.assertIn("confirm numeric variable age",
                      block_of(result.path.read_text(encoding="utf-8"), "age"))


@unittest.skipUnless(STATA, "GLD_STATA_EXE is not configured")
class TheReadableStataTests(unittest.TestCase):
    """Stata runs the do-file of the plain blocks."""

    def setUp(self):
        self.case = ReadableCase()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.approve_all()

    def run_export(self, *, wrong=(), ready=True):
        """export_run.run on the fixture. ``wrong`` names the variables whose
        plain block gets one more invented line that changes each value. The
        status is set to ready_for_verification, so a repair could start.
        It returns (exit code, screen lines, the reports in order)."""
        reports = []
        real_verify = export_verify.verify_export

        def verify(result, **options):
            report = real_verify(result, **options)
            reports.append((result, report))
            return report

        real_lines = template_adapter._Plain.lines

        def lines(plain):
            found = real_lines(plain)
            if found is not None and plain.variable in wrong:
                found = [*found, f"replace {plain.variable} = {plain.variable} + 7 "
                                 f"if !missing({plain.variable})"]
            return found

        real_export = export_do.export_survey

        def export(survey, **options):
            result = real_export(survey, **options)
            return replace(result, status="ready_for_verification") if ready else result

        screen_lines = []
        screen = plan_page.Screen(say=screen_lines.append, plain=True,
                                  ask=lambda _: self.fail("No question."))
        with mock.patch.object(export_verify, "verify_export", side_effect=verify), \
                mock.patch.object(template_adapter._Plain, "lines", lines), \
                mock.patch.object(export_do, "export_survey", side_effect=export), \
                mock.patch.object(export_repair, "RepairSession",
                                  side_effect=AssertionError("no repair")), \
                mock.patch.object(readiness_chat, "build_runner",
                                  side_effect=AssertionError("no model request")):
            code = export_run.run(self.case.survey, screen, stata_exe=STATA)
        return code, screen_lines, reports

    def test_stata_passes_the_plain_blocks_and_every_value_matches(self):
        result = export_do.export_survey(self.case.survey)
        text = result.path.read_text(encoding="utf-8")
        for variable in PLAIN:
            self.assertEqual([], scan(block_of(text, variable)), variable)
        report = export_verify.verify_export(result, stata_exe=STATA)
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(len(result.included), report["variables_compared"])
        self.assertEqual(set(PLAIN) | set(SAVED), set(result.included))
        self.assertEqual(len(result.aliases), report["aliases_compared"])

    def test_correct_plain_blocks_need_one_stata_check(self):
        code, lines, reports = self.run_export()
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(reports))
        self.assertEqual("passed", reports[0][1]["status"])
        self.assertFalse([line for line in lines if "Stata did not pass" in line])

    def test_a_wrong_plain_block_goes_back_to_its_saved_block(self):
        code, lines, reports = self.run_export(wrong=("male",))
        said = " ".join(" ".join(lines).split())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(2, len(reports))
        first, second = reports
        self.assertEqual("failed", first[1]["status"])
        self.assertEqual("male", first[1]["repair"]["block"])
        self.assertTrue(first[1]["repairable"])
        self.assertEqual("passed", second[1]["status"], second[1])
        self.assertEqual("saved-blocks-1", second[0].path.parent.name)
        # CHANGED (2026-11-14, plain do-file): the block that goes back gets
        # the plain helper form, with no tempvar. Before, it got its saved
        # block, and the flag words said so.
        forms = {record.variable: record.form for record in second[0].records}
        self.assertEqual(export_do.FORM_HELPER, forms["male"])
        self.assertEqual(export_do.FORM_PLAIN, forms["age"])
        manifest = json.loads(second[0].manifest_path.read_text())
        item = next(item for item in manifest["records"] if item["variable"] == "male")
        self.assertEqual(export_do.STATA_REASON, item["form_reason"])
        self.assertIn("- male: Stata did not pass the plain form, so the do-file writes "
                      "the block in the plain helper form.", second[0].report_path.read_text())
        self.assertIn("flag " + export_run.SAVED_FLAG.format(
            names="male", blocks="the block"), said)
        male = block_of(second[0].path.read_text(encoding="utf-8"), "male")
        self.assertIn(template_adapter.PLAIN_HELPER_HEAD + export_do.STATA_REASON, male)
        self.assertNotRegex(male, r"\btempvar\b|`")
        self.assertEqual(second[0].programs_path.read_bytes(),
                         second[0].path.read_bytes())

    def test_two_wrong_plain_blocks_take_at_most_two_more_checks(self):
        code, lines, reports = self.run_export(wrong=("male", "age"))
        said = " ".join(" ".join(lines).split())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(3, len(reports))
        self.assertEqual(["failed", "failed", "passed"],
                         [report["status"] for _result, report in reports])
        # The first check names age, the first wrong block in template order.
        # Its saved block alone does not pass, so every plain block goes back.
        self.assertEqual("age", reports[0][1]["repair"]["block"])
        self.assertEqual("saved-blocks-1", reports[1][0].path.parent.name)
        self.assertEqual("male", reports[1][1]["repair"]["block"])
        self.assertEqual("saved-blocks-2", reports[2][0].path.parent.name)
        # CHANGED (2026-11-14, plain do-file): the plain helper form. It was
        # FORM_SAVED.
        self.assertEqual({export_do.FORM_HELPER}, {record.form for record in
                                                    reports[2][0].records})
        plain = [record.variable for record in reports[0][0].records
                 if record.form == export_do.FORM_PLAIN]
        self.assertEqual(set(PLAIN), set(plain))
        self.assertIn("flag " + export_run.SAVED_FLAG.format(
            names=export_run._names(plain), blocks="the blocks"), said)


class TheWordsTests(unittest.TestCase):
    """Added (2026-10-28, readable export, owner's check): the placeholder
    reasons read in plain words, and an old note that names the reviewer
    does not come back. Owner, 2026-10-28: "Avoid ai sounding comments or
    prose."""

    def test_a_placeholder_reason_reads_in_plain_words(self):
        self.assertEqual("* Not harmonized: not in the scope of the agents",
                         export_do.placeholder_comment("outside active scope"))
        self.assertEqual("* Not harmonized: no approved code yet",
                         export_do.placeholder_comment("no current approval"))
        self.assertEqual("* Not harmonized: its inputs changed or cannot be read: "
                         "the age column is gone",
                         export_do.placeholder_comment(
                             "stale or unavailable inputs: the age column is gone"))
        # The other direction: a reason with no plain words keeps its words,
        # and the reason of a person's [m] keeps its own line.
        self.assertEqual("* Not harmonized: skipped",
                         export_do.placeholder_comment("skipped"))
        self.assertEqual("* Set to missing",
                         export_do.placeholder_comment(proposal_review.MISSING_REASON))

    def test_a_note_that_names_the_reviewer_does_not_come_back(self):
        saved = ("*<_empstat_>\n"
                 "\t* Note: Coded by the reviewer (card 3): the routes.\n"
                 "\t* Note: Code 9 has no GLD category, so it stays missing.\n"
                 "\tgen byte empstat = 1\n"
                 "*</_empstat_>")
        new = "*<_empstat_>\n\tgen byte empstat = 1\n*</_empstat_>"
        text, count = export_do._carry_notes(saved, new, "empstat")
        # The caveat comes back with one flag, and the reviewer line does not.
        self.assertEqual(1, count)
        self.assertIn("* Note: Code 9 has no GLD category", text)
        self.assertNotIn("reviewer", text)
        # The other direction: a new block that already has the caveat gets
        # no second copy and no flag.
        again, count = export_do._carry_notes(saved, text, "empstat")
        self.assertEqual((text, 0), (again, count))


if __name__ == "__main__":
    unittest.main()

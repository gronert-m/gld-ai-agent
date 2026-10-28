#!/usr/bin/env python3
"""Tests for the doc-check screen.

The contracts under test:

  * BLOCKED is the contract's word, not this module's. It appears when, and
    only when, a ``block_batch`` code fired. A missing questionnaire is a
    flag and never blocks.
  * One file is one line, at any console width, in rich and in plain mode.
    A cut cell is always carried in full by its numbered note.
  * The screen never says what the run did not measure.

The fixture surveys under fixtures/ drive the whole read path, so the rows
here are the ones the real classifier seam produces.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import _support  # noqa: E402

_support.ensure_fixtures()
_support.ensure_clean_fixtures()

from unittest import mock  # noqa: E402

import classify  # noqa: E402
import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import intake  # noqa: E402
import readability  # noqa: E402
import run_full  # noqa: E402
import run_read_path  # noqa: E402
import ui  # noqa: E402

BOX = set("─│┌┐└┘━┃╭╮╰╯═║")

try:
    from rich.console import Console  # noqa: E402

    HAVE_RICH = True
except Exception:  # pragma: no cover - depends on the machine
    HAVE_RICH = False


def read_path(doc_dir: Path, responses: Path):
    c = contracts_mod.load_contracts()
    return c, run_read_path.run_read_path(doc_dir, responses, c, "R1", "1970-01-01T00:00:00Z")


def plain(result, contracts, doc_dir) -> tuple[str, str]:
    ui.force_plain()
    buf = io.StringIO()
    with redirect_stdout(buf):
        state = doc_check.terminal_report(result.manifest, result.rows, result.summary,
                                          contracts, doc_dir, Path("<out>/review_table.md"))
    return state, buf.getvalue()


def rich_text(result, contracts, doc_dir, width: int) -> tuple[str, str]:
    """The rendering at one width. Nothing may bypass the ui layer, so any
    stray stdout is returned for the caller to assert on."""
    console = Console(record=True, width=width, force_terminal=True,
                      color_system=None, file=io.StringIO())
    ui._console = console
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            doc_check.terminal_report(result.manifest, result.rows, result.summary,
                                      contracts, doc_dir, Path("<out>/review_table.md"))
        return console.export_text(), buf.getvalue()
    finally:
        ui.force_plain()


def table_body(text: str) -> list[str]:
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if "file" in ln and "action" in ln)
    body = []
    for ln in lines[start + 1:]:
        if ln.strip().startswith(("Notes", "type =", "Renames", "See ")):
            break
        if not ln.strip() or set(ln.strip()) <= BOX | set("- "):
            continue
        body.append(ln)
    return body


def row(name: str, **fields) -> dict:
    base = {"original_filename": name, "proposed_filename": "", "type": "annual_report",
            "destination": "Doc/Technical", "certainty": "sure", "uncertain_fields": "",
            "readability_status": "machine_readable", "blocking_conditions": "",
            "recommended_action": "auto_file", "evidence_summary": ""}
    base.update(fields)
    return base


def manifest(**fields) -> intake.IntakeManifest:
    base = {"survey_id": "GEO_2024_LFS", "survey_identifier_ok": True,
            "folder_context": "master", "files": [],
            "subfolder_files": {intake.QUESTIONNAIRES: [], intake.TECHNICAL: []},
            "readme_present": True}
    base.update(fields)
    return intake.IntakeManifest(**base)


def summary(**fields) -> dict:
    base = {"halted": False, "batch_conditions": [], "classifier_mode": "fixture",
            "attribution": {}}
    base.update(fields)
    return base


class TestOnTheMessyFixture(unittest.TestCase):
    """The fixture with a duplicate name, a pre-existing target, and every
    unreadable kind. Its batch halts."""

    @classmethod
    def setUpClass(cls):
        cls.contracts, cls.result = read_path(_support.DOC_DIR, _support.RESPONSES)

    def setUp(self):
        ui.force_plain()

    def tearDown(self):
        ui.force_plain()

    # CHANGED (2026-10-27, check audit): the three tests below were
    # test_a_halted_batch_is_blocked_and_names_the_codes,
    # test_nothing_is_filed_while_the_batch_is_blocked and
    # test_the_files_that_halt_the_batch_are_marked_bl_and_listed_first. A
    # duplicate proposed name and a target name that exists stopped the
    # batch (BLOCKED, three BL rows, nothing filed). Only the files that
    # collide wait for a person now (HR, with the code in their note), a
    # flag names them, and the other files are filed. The owner: "checks
    # flag, never block".
    def test_a_collision_holds_its_files_and_names_the_codes(self):
        state, text = plain(self.result, self.contracts, _support.DOC_DIR)
        self.assertEqual(state, "REVIEW")
        self.assertTrue(text.startswith("Doc check for GEO_2024_LFS: REVIEW"))
        self.assertIn("duplicate proposed filename", text)
        self.assertIn("target filename exists", text)
        self.assertIn("Flag: 3 file(s) wait, because another file has their "
                      "proposed name:", " ".join(text.split()))

    def test_the_other_files_are_not_held_by_the_collision(self):
        _, text = plain(self.result, self.contracts, _support.DOC_DIR)
        self.assertNotIn("Nothing is filed while the batch is blocked.", text)
        self.assertNotIn("Type yes", text)

    def test_the_files_that_collide_are_marked_hr_and_none_bl(self):
        _, text = plain(self.result, self.contracts, _support.DOC_DIR)
        body = table_body(text)
        self.assertEqual([], [ln for ln in body if ln.split()[-2] == "BL"])
        colliding = [ln for ln in body
                     if ln.split()[0] in ("GEO_2024_LFS_isic_codes.pdf",
                                          "GEO_2024_LFS_isic_codes_v2.pdf",
                                          "GEO_2024_LFS_occupation_codes.pdf")]
        self.assertEqual(3, len(colliding))
        for line in colliding:
            self.assertEqual("HR", line.split()[-2])
            self.assertRegex(line, r"\[\d+\]$")

    def test_every_unreadable_kind_gets_its_own_code(self):
        _, text = plain(self.result, self.contracts, _support.DOC_DIR)
        by_name = {ln.split()[0]: ln.split() for ln in table_body(text)}
        self.assertEqual(by_name["broken.pdf"][3], "CO")
        self.assertEqual(by_name["empty.pdf"][3], "EM")
        self.assertEqual(by_name["encrypted.pdf"][3], "EN")
        self.assertEqual(by_name["notes.xyz"][3], "UN")
        self.assertEqual(by_name["scanned_form.pdf"][3], "IS")
        for name in ("broken.pdf", "empty.pdf", "encrypted.pdf", "notes.xyz"):
            self.assertEqual(by_name[name][1], "--", name)

    def test_an_auto_file_row_carries_no_note(self):
        # The rename line says where it goes. A note repeating what the file
        # is would bury the rows that need reading.
        #
        # Find the AF rows by the action COLUMN, not by the last token: a row
        # that wrongly carries a note ends in "[12]", so a last-token test
        # would skip the very rows it is meant to catch.
        _, text = plain(self.result, self.contracts, _support.DOC_DIR)
        auto = [ln for ln in table_body(text) if "AF" in ln.split()]
        self.assertTrue(auto, "the fixture has no auto-file row to check")
        for line in auto:
            self.assertNotIn("[", line, line)

    def test_the_fixture_classifier_is_named(self):
        _, text = plain(self.result, self.contracts, _support.DOC_DIR)
        self.assertIn("fixture: canned answers, no model was called", text)

    def test_plain_mode_draws_no_box(self):
        _, text = plain(self.result, self.contracts, _support.DOC_DIR)
        self.assertFalse(set(text) & BOX)


class TestOnTheCleanFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts, cls.result = read_path(_support.CLEAN_DOC, _support.CLEAN_RESPONSES)

    def setUp(self):
        ui.force_plain()

    def tearDown(self):
        ui.force_plain()

    def test_the_renames_name_both_ends_in_full(self):
        """ASSERTIONS CHANGED, because the block changed shape.

        The renames were two lines per file, "name" then "==> full path".
        They are one table row per file now: the name now, the name
        proposed, and the letter of any set that wants the same name.

        The proposed name no longer carries its folder. The folder is the
        dest column of the table above, and repeating it here made the
        widest column in the run twice as wide for no new fact. Both names
        are still there in full, which is what this test is for.
        """
        state, text = plain(self.result, self.contracts, _support.CLEAN_DOC)
        self.assertEqual(state, "REVIEW")
        self.assertIn("Proposed renames (2)", text)
        for name in ("GEO_2024_LFS_annual_report.pdf",
                     "GEO_2024_LFS_AR-Main.pdf",
                     "GEO_2024_LFS_household_questionnaire.pdf",
                     "GEO_2024_LFS_Q-Household.pdf"):
            self.assertIn(name, text)
        # One line per file, both ends on it.
        row = next(line for line in text.splitlines()
                   if "GEO_2024_LFS_annual_report.pdf" in line
                   and "GEO_2024_LFS_AR-Main.pdf" in line)
        self.assertNotIn("==>", row)

    def test_the_questionnaire_is_found_and_named(self):
        _, text = plain(self.result, self.contracts, _support.CLEAN_DOC)
        self.assertIn("questionnaire", text)
        self.assertIn("yes, 1: GEO_2024_LFS_household_questionnaire.pdf", text)


class TestFolderReport(unittest.TestCase):
    """The folder check, which is the one answer no existing code computed."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.contracts = contracts_mod.load_contracts()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def build(self, holder_name: str, *, subs=("Questionnaires", "Technical"),
              extra=()) -> Path:
        doc = self.tmp / holder_name / "Doc"
        doc.mkdir(parents=True)
        for name in subs:
            (doc / name).mkdir()
        for name in extra:
            (doc / name).mkdir()
            (doc / name / "old.pdf").write_bytes(b"x")
        return doc

    def test_a_good_master_folder_passes(self):
        report = doc_check.folder_report(self.build("GEO_2024_LFS_V01_M"), self.contracts)
        self.assertTrue(report.ok)
        self.assertEqual(report.survey_id, "GEO_2024_LFS")
        self.assertEqual(report.context, "master")
        self.assertEqual(report.notes, [])

    def test_a_harmonized_folder_passes_and_is_named_as_one(self):
        report = doc_check.folder_report(
            self.build("GEO_2024_LFS_V01_M_V01_A_GLD"), self.contracts)
        self.assertTrue(report.ok)
        self.assertEqual(report.context, "harmonized")

    def test_a_folder_that_does_not_parse_says_what_to_rename(self):
        report = doc_check.folder_report(self.build("GEO_LFS_2024_V01_M"), self.contracts)
        self.assertFalse(report.ok)
        self.assertIsNone(report.survey_id)
        self.assertIn("does not match the GLD pattern", report.notes[0])
        self.assertIn("CCC_YYYY_SurveyName_V##_M", report.notes[0])

    def test_a_missing_doc_subfolder_is_named(self):
        report = doc_check.folder_report(
            self.build("GEO_2024_LFS_V01_M", subs=("Technical",)), self.contracts)
        self.assertFalse(report.ok)
        self.assertEqual(len(report.notes), 1)
        self.assertIn("Doc/Questionnaires does not exist", report.notes[0])

    def test_an_unread_subfolder_is_reported_with_its_file_count(self):
        doc = self.build("GEO_2024_LFS_V01_M", extra=("Old", "Spanish"))
        report = doc_check.folder_report(doc, self.contracts)
        self.assertTrue(report.ok)
        self.assertEqual(report.unread_subfolders, [("Old", 1), ("Spanish", 1)])

    def test_the_unread_subfolders_reach_the_screen(self):
        doc = self.build("GEO_2024_LFS_V01_M", extra=("Old",))
        ui.force_plain()
        buf = io.StringIO()
        with redirect_stdout(buf):
            doc_check.terminal_report(manifest(), [], summary(), self.contracts, doc, None)
        self.assertIn("Not looked in: Doc/Old (1 file(s) inside)", buf.getvalue())

    def test_the_archive_folder_is_not_unread(self):
        """Doc/Archive is where this pipeline itself puts byte-identical
        copies, each recorded in the log. Counting it as unread held a
        survey in REVIEW for the check's own action. Any OTHER stray
        folder is still flagged, in the same run."""
        doc = self.build("GEO_2024_LFS_V01_M",
                         extra=(doc_check.ARCHIVE_DIRNAME, "Old"))
        report = doc_check.folder_report(doc, self.contracts)
        self.assertEqual(report.unread_subfolders, [("Old", 1)])
        self.assertEqual(report.archived_files, 1)

    def test_the_archive_count_reaches_the_screen_without_a_flag(self):
        doc = self.build("GEO_2024_LFS_V01_M",
                         extra=(doc_check.ARCHIVE_DIRNAME,))
        ui.force_plain()
        buf = io.StringIO()
        with redirect_stdout(buf):
            state = doc_check.terminal_report(manifest(), [], summary(),
                                              self.contracts, doc, None)
        text = buf.getvalue()
        self.assertIn("Doc/Archive holds 1 archived file(s)", text)
        self.assertNotIn("Not looked in: Doc/Archive", text)
        # This bare fixture is REVIEW for its own reasons (it has no
        # questionnaire). The archive must not be one of them.
        self.assertNotIn("subfolder(s) were not read", text)


class TestTheState(unittest.TestCase):
    """PROCEED, REVIEW, BLOCKED and NOT RUN, on hand-built inputs."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.doc = self.tmp / "GEO_2024_LFS_V01_M" / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def screen(self, rows, sm, man=None) -> tuple[str, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            state = doc_check.terminal_report(man or manifest(), rows, sm,
                                              self.contracts, self.doc, None)
        return state, buf.getvalue()

    def test_a_filed_survey_with_nothing_outstanding_proceeds(self):
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: ["GEO_2024_LFS_Q-Main.pdf"],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        state, text = self.screen([], summary(), man)
        self.assertEqual(state, "PROCEED")
        self.assertIn("yes, 1: GEO_2024_LFS_Q-Main.pdf", text)

    def test_a_block_batch_code_blocks_and_nothing_else_does(self):
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: ["GEO_2024_LFS_Q-Main.pdf"],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        state, text = self.screen(
            [row("dup.pdf", blocking_conditions="duplicate_proposed_filename",
                 recommended_action="needs_human")],
            summary(halted=True, batch_conditions=["duplicate_proposed_filename"]), man)
        self.assertEqual(state, "BLOCKED")
        self.assertIn("duplicate proposed filename", text)

    # CHANGED (2026-10-01, no questionnaire is a flag): the state was
    # REVIEW with the reason "no questionnaire", and prep then waited. The
    # owner: "we have to let the agent decide where to look not impose that
    # it should look for the questionnaire", and "sometimes there is no
    # questionnaire then it should rely on codebooks in that case". The
    # state is PROCEED now. The flag stays on the screen: the questionnaire
    # line still says NONE and still says to ask the NSO.
    def test_a_missing_questionnaire_is_a_flag_and_never_blocks(self):
        # No contract makes the questionnaire mandatory, so blocking on it
        # would refuse to file a good report with no code to explain why.
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        state, text = self.screen([], summary(), man)
        self.assertEqual(state, "PROCEED")
        self.assertIn("NONE", text)
        self.assertIn("No questionnaire was found", text)

    def test_no_questionnaire_adds_no_reason_even_with_no_filed_document(self):
        # Doc holds the ReadMe only: no questionnaire, no codebook, no
        # stand-in. The reasons stay empty, so the state is PROCEED.
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        folders = doc_check.folder_report(self.doc, self.contracts)
        answer = doc_check.questionnaire_answer([], man, {})
        self.assertEqual("NONE", answer.text)
        self.assertEqual(("PROCEED", []),
                         doc_check.state_of(folders, man, [], {}, summary(),
                                            answer))

    # CHANGED (2026-10-02, the questionnaire flags): this test was
    # test_a_questionnaire_that_needs_a_look_still_stops, and it asserted
    # REVIEW with the reason "the questionnaire needs a look". The owner:
    # "the missing questionnaire is a bit of a problem, we should allow
    # that to be waived!" The build brief makes an image-scan
    # questionnaire a flag, because the agents read a scanned page as an
    # image. The assertion now says PROCEED with no reason, and the test
    # still asserts that the screen keeps the image-scan line.
    def test_an_image_scan_questionnaire_is_a_flag_and_never_stops(self):
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        scan = row("scan.pdf", type="questionnaire",
                   readability_status="image_scan")
        answer = doc_check.questionnaire_answer([scan], man,
                                                {"scan.pdf": "AF"})
        self.assertEqual("yellow", answer.style)
        self.assertIn("is an image scan", answer.note)
        state, reasons = doc_check.state_of(
            doc_check.folder_report(self.doc, self.contracts), man, [scan],
            {"scan.pdf": "AF"}, summary(), answer)
        self.assertEqual("PROCEED", state)
        self.assertEqual([], reasons)
        _, text = self.screen([scan], summary(), man)
        self.assertIn("is an image scan", text)

    def test_a_waived_questionnaire_is_a_flag_and_never_stops(self):
        # A questionnaire a person waived (WA) is not settled as a filed
        # questionnaire, so the line says "none settled" in yellow. It
        # used to give "the questionnaire needs a look"; now it proceeds.
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        scan = row("scan.pdf", type="questionnaire",
                   readability_status="image_scan",
                   recommended_action="needs_human", certainty="review")
        answer = doc_check.questionnaire_answer([scan], man,
                                                {"scan.pdf": "WA"})
        self.assertEqual("none settled", answer.text)
        state, reasons = doc_check.state_of(
            doc_check.folder_report(self.doc, self.contracts), man, [scan],
            {"scan.pdf": "WA"}, summary(), answer)
        self.assertEqual(("PROCEED", []), (state, reasons))

    def test_a_questionnaire_that_needs_a_person_still_stops(self):
        # The other direction: a questionnaire file that a person must
        # decide (HR) and nobody waived still stops, as any such file
        # does. The reason names the file count, not the questionnaire.
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        scan = row("scan.pdf", type="questionnaire",
                   readability_status="image_scan",
                   recommended_action="needs_human", certainty="review")
        answer = doc_check.questionnaire_answer([scan], man,
                                                {"scan.pdf": "HR"})
        state, reasons = doc_check.state_of(
            doc_check.folder_report(self.doc, self.contracts), man, [scan],
            {"scan.pdf": "HR"}, summary(), answer)
        self.assertEqual("REVIEW", state)
        self.assertEqual(["1 file(s) need a person"], reasons)

    def test_a_missing_questionnaire_names_what_could_stand_in(self):
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt",
                               "GEO_2024_LFS_Codebook-Variables.pdf"]})
        _, text = self.screen([], summary(), man)
        self.assertIn("may carry the same information", text)
        self.assertIn("GEO_2024_LFS_Codebook-Variables.pdf", text)

    def test_with_nothing_to_stand_in_the_note_says_to_ask_the_nso(self):
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: [],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        _, text = self.screen([], summary(), man)
        self.assertIn("Ask the NSO for the instrument.", text)

    def test_a_classifier_that_never_ran_is_not_run(self):
        state, text = self.screen([], summary(classifier_mode=None))
        self.assertEqual(state, "NOT RUN")
        self.assertIn("the classifier did not run", text)
        self.assertIn("did not run", text)

    def test_a_bad_folder_name_is_review_not_blocked(self):
        # The contract gives survey_identifier_unparseable the action
        # route_to_human_review, so the files go to a person, not to a halt.
        self.assertEqual(
            self.contracts.blocking_action("survey_identifier_unparseable"),
            "route_to_human_review")
        doc = self.tmp / "GEO_LFS_2024_V01_M" / "Doc"
        (doc / "Questionnaires").mkdir(parents=True)
        (doc / "Technical").mkdir()
        buf = io.StringIO()
        man = manifest(subfolder_files={
            intake.QUESTIONNAIRES: ["GEO_2024_LFS_Q-Main.pdf"],
            intake.TECHNICAL: ["Where is this data from - ReadMe.txt"]})
        with redirect_stdout(buf):
            state = doc_check.terminal_report(man, [], summary(), self.contracts, doc, None)
        # CHANGED (2026-10-27, check audit): the state was REVIEW, with the
        # folders as its reason. The folders are a flag now, and they do not
        # change the state. The owner: "checks flag, never block".
        self.assertEqual(state, "PROCEED")
        self.assertIn("Flag: The folders do not follow the GLD structure",
                      buf.getvalue())


class TestTheReadMe(unittest.TestCase):
    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.name = self.contracts.readme_filename()

    def test_present_says_where_it_is(self):
        answer = doc_check.readme_answer(manifest(), self.contracts)
        self.assertEqual(answer.text, "in Doc/Technical")
        self.assertEqual(answer.note, "")

    def test_absent_says_a_person_writes_it(self):
        answer = doc_check.readme_answer(manifest(readme_present=False), self.contracts)
        self.assertEqual(answer.text, "MISSING")
        self.assertIn("A person writes it", answer.note)

    def test_in_the_wrong_folder_says_move_it_not_write_it(self):
        # The file exists. Saying MISSING would send someone off to write a
        # file they already have.
        record = intake.FileRecord(path="/x", name=self.name, sha256="", size=1, ext=".txt")
        answer = doc_check.readme_answer(
            manifest(readme_present=False, files=[record]), self.contracts)
        self.assertEqual(answer.text, "in the wrong folder")
        self.assertIn("is in the top of Doc", answer.note)
        # WORDING CHANGED: the note used to order "Move it there" and
        # claim filing was gated on it, which no code enforced. The plan
        # offers the move itself now, and the note says so.
        self.assertIn("the action plan offers the move", answer.note)
        self.assertNotIn("writes it", answer.note)


class TestTheCodes(unittest.TestCase):
    def setUp(self):
        self.contracts = contracts_mod.load_contracts()

    def test_every_readability_status_in_the_contract_has_a_code(self):
        for status in self.contracts.raw["readability_statuses"]["statuses"]:
            self.assertIn(status["code"], doc_check.READ_CODES, status["code"])
            self.assertIn(doc_check.READ_CODES[status["code"]], doc_check.READ_WORDS)

    def test_the_type_code_is_the_filename_prefix(self):
        for type_code in self.contracts.type_codes():
            code = doc_check.type_code(type_code, self.contracts)
            if type_code in {"unknown", "unreadable"}:
                continue
            prefix, _ = self.contracts.type_prefix_and_destination(type_code)
            self.assertEqual(code, prefix.rstrip("-"), type_code)

    def test_the_escape_hatches_have_their_own_marks(self):
        self.assertEqual(doc_check.type_code("unknown", self.contracts), "??")
        self.assertEqual(doc_check.type_code("unreadable", self.contracts), "--")
        self.assertEqual(doc_check.type_code(None, self.contracts), "??")

    def test_the_destination_comes_from_the_row_not_the_type(self):
        # The taxonomy sets a default per type; the run may resolve another,
        # and the file goes where the row says.
        self.assertEqual(doc_check.dest_code("Doc/Questionnaires"), "Q")
        self.assertEqual(doc_check.dest_code("Doc/Technical"), "T")
        self.assertEqual(doc_check.dest_code(None), "?")
        odd = row("x.pdf", type="annual_report", destination="Doc/Questionnaires")
        self.assertEqual(doc_check.dest_code(odd["destination"]), "Q")

    # CHANGED (2026-10-27, check audit): the code was
    # duplicate_proposed_filename, whose action is route_to_human_review
    # now. readme_would_be_renamed still stops the batch.
    def test_a_block_batch_code_beats_the_recommended_action(self):
        self.assertEqual(self.contracts.blocking_action("readme_would_be_renamed"),
                         "block_batch")
        blocked = row("x.pdf", blocking_conditions="readme_would_be_renamed",
                      recommended_action="auto_file")
        self.assertEqual(doc_check.row_action(blocked, self.contracts), "BL")

    def test_a_route_to_human_code_is_hr_not_bl(self):
        self.assertEqual(self.contracts.blocking_action("file_unreadable"),
                         "route_to_human_review")
        r = row("x.pdf", blocking_conditions="file_unreadable",
                recommended_action="needs_human")
        self.assertEqual(doc_check.row_action(r, self.contracts), "HR")

    def test_a_clean_auto_file_row_is_af(self):
        self.assertEqual(doc_check.row_action(row("x.pdf"), self.contracts), "AF")


class TestTheProvenanceReadMe(unittest.TestCase):
    """Where the ReadMe is, and what the run does about it.

    A ReadMe outside Doc/Technical used to halt the whole batch. It is not
    missing: it exists, its name is fixed by contract, its home is fixed by
    contract, and moving it is mechanical. Only a ReadMe that is nowhere at
    all still blocks, because only a person can write one.
    """

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.readme = self.contracts.readme_filename()
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def survey(self, where):
        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        existing = doc / "Technical" / self.readme
        text = existing.read_text()
        if where != "technical":
            existing.unlink()
        if where == "doc_root":
            (doc / self.readme).write_text(text)
        elif where == "questionnaires":
            (doc / "Questionnaires").mkdir(exist_ok=True)
            (doc / "Questionnaires" / self.readme).write_text(text)
        elif where == "no_technical_folder":
            shutil.rmtree(doc / "Technical")
            (doc / self.readme).write_text(text)
        return doc

    def run_live(self, doc):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = run_full.main([
                "--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(self.tmp / "out"), "--run-id", "README",
                "--timestamp", "1970-01-01T00:00:00Z", "--live"])
        return code, buf.getvalue()

    def test_it_is_found_wherever_it_sits(self):
        for where, expected in (("technical", intake.TECHNICAL),
                                ("doc_root", "Doc"),
                                ("questionnaires", intake.QUESTIONNAIRES),
                                ("nowhere", None)):
            with self.subTest(where):
                doc = self.survey(where)
                manifest = intake.scan(doc, self.readme)
                self.assertEqual(manifest.readme_location, expected)
                shutil.rmtree(doc.parent)

    def test_a_misplaced_readme_is_moved_and_never_blocks(self):
        for where in ("doc_root", "questionnaires", "no_technical_folder"):
            with self.subTest(where):
                doc = self.survey(where)
                _, text = self.run_live(doc)
                self.assertNotIn("BLOCKED", text.splitlines()[0])
                self.assertTrue((doc / "Technical" / self.readme).is_file(),
                                f"{where}: the ReadMe did not reach Technical")
                self.assertFalse((doc / self.readme).exists())
                self.assertFalse((doc / "Questionnaires" / self.readme).exists())
                shutil.rmtree(doc.parent)

    def test_a_missing_technical_folder_is_created_for_it(self):
        doc = self.survey("no_technical_folder")
        self.assertFalse((doc / "Technical").exists())
        self.run_live(doc)
        self.assertTrue((doc / "Technical" / self.readme).is_file())

    # CHANGED (2026-10-27, check audit): the test was
    # test_only_a_readme_that_is_nowhere_blocks. A ReadMe that is nowhere
    # stopped the filing of every document (BLOCKED). It is a flag now, and
    # the other documents are filed. The owner: "checks flag, never block".
    def test_a_readme_that_is_nowhere_is_a_flag_and_the_rest_is_filed(self):
        doc = self.survey("nowhere")
        before = sorted(p.name for p in doc.iterdir() if p.is_file())
        _, text = self.run_live(doc)
        self.assertNotIn("BLOCKED", text.splitlines()[0])
        self.assertIn("Flag: The provenance ReadMe is missing.", text)
        after = sorted(p.name for p in doc.iterdir() if p.is_file())
        self.assertLess(len(after), len(before), text)
        self.assertFalse((doc / "Technical" / self.readme).exists())

    def test_it_keeps_its_own_name(self):
        # The GFFS contract calls it "the one file that breaks the naming
        # pattern... never renamed and never prefixed". Left to the normal
        # path it came out as GEO_2024_LFS_Other-01.txt.
        doc = self.survey("doc_root")
        contracts = self.contracts
        result = run_read_path.run_read_path(
            doc, _support.CLEAN_RESPONSES, contracts, "R", "1970-01-01T00:00:00Z")
        row = next(r for r in result.rows if r["original_filename"] == self.readme)
        self.assertEqual(row["proposed_filename"], self.readme)
        self.assertEqual(row["destination"], "Doc/Technical")
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertEqual(row["blocking_conditions"], [])

    def test_no_model_call_is_spent_on_it(self):
        # Its name identifies it outright, so there is nothing to classify
        # and a paid call would buy an answer that is thrown away.
        result = classify.classify(self.readme, "machine_readable", {}, self.contracts)
        self.assertEqual(result.certainty, "sure")
        self.assertEqual(result.destination, "Technical")
        self.assertFalse(result.unreadable)
        self.assertIn("never renamed", result.evidence[0]["finding"])


class TestOfferConversion(unittest.TestCase):
    """The offer to convert a format this pipeline cannot open.

    It runs before anything is rated, so a document converted here is read
    and classified in the same run instead of being reported unreadable and
    opened by hand later.
    """

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.doc = self.tmp / "GEO_2024_LFS_V01_M" / "Doc"
        self.doc.mkdir(parents=True)
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def make_doc(self, name="Industry_code.doc"):
        """A real .doc, written by the same converter that reads them, so
        the test needs no binary fixture in the repository."""
        converter = doc_check.find_converter()
        if converter is None or converter[0] != "textutil":
            self.skipTest("this machine has no textutil to build a .doc with")
        source = self.tmp / "seed.txt"
        source.write_text("\u0e23\u0e2b\u0e31\u0e2a\u0e2d\u0e38\u0e15\u0e2a\u0e32\u0e2b\u0e01\u0e23\u0e23\u0e21\\nIndustry codes\\n", encoding="utf-8")
        target = self.doc / name
        import subprocess
        subprocess.run(["textutil", "-convert", "doc", "-output", str(target),
                        str(source)], check=True, capture_output=True)
        return target

    def call(self, *answers):
        """Drive the questions in order. There are TWO now: convert, then
        create the archive folder and move the originals into it."""
        answers = list(answers) or ["yes"]
        asked = []

        def reply(prompt):
            asked.append(prompt)
            return answers[min(len(asked) - 1, len(answers) - 1)]

        buf = io.StringIO()
        with redirect_stdout(buf):
            out = doc_check.offer_conversion(self.doc, confirm=reply)
        return out, asked, buf.getvalue()

    @property
    def archive(self) -> Path:
        # CHANGED (2026-10-06, archive rule): the archive was Doc/Archive.
        # The owner, 2026-10-04: "It should not create the Archive in Data
        # or Doc top folders", and the owner chose "Doc/Technical/Archive"
        # for the original of a document converted at the top of Doc.
        return self.doc / "Technical" / doc_check.ARCHIVE_DIRNAME

    def test_a_doc_is_offered_and_converted(self):
        """ASSERTIONS CHANGED. There are two questions now, and on a yes to
        both the original moves into Doc/Archive instead of staying at the
        top of Doc. It is still KEPT, which is what this test is for;
        nothing is deleted."""
        self.make_doc()
        out, asked, text = self.call("yes", "yes")
        self.assertEqual(len(asked), 2)
        self.assertIn("CONVERT 1 document(s)", text)
        self.assertIn("Industry_code.doc  ==>  Industry_code.docx", text)
        self.assertEqual(out["converted"], [("Industry_code.doc", "Industry_code.docx")])
        self.assertTrue((self.doc / "Industry_code.docx").is_file())
        self.assertTrue((self.archive / "Industry_code.doc").is_file())

    def test_the_converted_file_is_readable_and_the_original_is_not(self):
        """ASSERTIONS CHANGED for the original's PATH only. It is in the
        archive now, and it is still the same unreadable file."""
        self.make_doc()
        self.call("yes", "yes")
        self.assertEqual(readability.rate(self.archive / "Industry_code.doc"),
                         "unsupported")
        self.assertEqual(readability.rate(self.doc / "Industry_code.docx"),
                         "machine_readable")

    # -- the archive, which is its own question ---------------------------

    def test_the_archive_is_a_second_question(self):
        self.make_doc()
        _, asked, _ = self.call("yes", "yes")
        self.assertIn("convert", asked[0])
        # A literal, not the constant: an assertion that follows
        # ARCHIVE_DIRNAME would pass whatever the folder is called.
        self.assertIn("create Archive and move them", asked[1])

    def test_a_no_to_the_archive_leaves_the_original_where_it_was(self):
        """The other direction. The conversion still happened; only the
        move was declined."""
        source = self.make_doc()
        out, _, text = self.call("yes", "no")
        self.assertTrue((self.doc / "Industry_code.docx").is_file())
        self.assertTrue(source.is_file())
        self.assertFalse(self.archive.exists())
        self.assertIn("originals stay where they are", text)
        self.assertFalse(out["archive"]["created"])

    def test_the_folder_is_created_only_on_a_yes(self):
        self.make_doc("first.doc")
        self.call("yes", "no")
        self.assertFalse(self.archive.exists())
        # A SECOND file, because the first one's .docx now exists and
        # convert_one refuses to write over a name that is already taken.
        self.make_doc("second.doc")
        self.call("yes", "yes")
        self.assertTrue(self.archive.is_dir())
        self.assertTrue((self.archive / "second.doc").is_file())

    def test_nothing_is_asked_when_nothing_converted(self):
        """A no to the conversion means there is no original to move, so
        the second question is never put."""
        self.make_doc()
        _, asked, _ = self.call("no")
        self.assertEqual(1, len(asked))

    def test_an_original_is_never_overwritten_in_the_archive(self):
        """CHANGED (2026-10-07, archive rule): the original stayed in place
        when its name was taken in the archive. The owner chose "Number on a
        name clash": it moves as Industry_code1.doc, and the older copy
        does not change."""
        self.archive.mkdir(parents=True)
        (self.archive / "Industry_code.doc").write_bytes(b"an older copy")
        source = self.make_doc()
        out, _, text = self.call("yes", "yes")
        self.assertEqual(b"an older copy",
                         (self.archive / "Industry_code.doc").read_bytes())
        self.assertFalse(source.exists())
        self.assertTrue((self.archive / "Industry_code1.doc").is_file())
        self.assertEqual(["Industry_code.doc"], out["archive"]["archived"])
        self.assertIn("moved as Industry_code1.doc", text)

    def test_what_happened_is_written_to_the_log(self):
        import sys as _sys  # noqa: PLC0415

        _sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                                / "readiness"))
        import runlog  # noqa: PLC0415

        self.make_doc()
        log = runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS",
                            run_id="r1")
        answers = iter(["yes", "yes"])
        with redirect_stdout(io.StringIO()):
            doc_check.offer_conversion(self.doc, confirm=lambda p: next(answers),
                                       log=log)
        kinds = [entry["kind"] for entry in log.entries()]
        self.assertIn("converted", kinds)
        self.assertIn("folder_created", kinds)
        self.assertIn("archived", kinds)
        text = (self.tmp / "out" / "doc_log.md").read_text()
        self.assertIn("Converted Industry_code.doc to Industry_code.docx", text)
        # CHANGED (2026-10-06, archive rule): the line said "into
        # Doc/Archive". The owner chose "Doc/Technical/Archive".
        self.assertIn("Moved Industry_code.doc into Doc/Technical/Archive", text)

    def test_a_declined_conversion_is_a_consent_entry(self):
        import sys as _sys  # noqa: PLC0415

        _sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                                / "readiness"))
        import runlog  # noqa: PLC0415

        self.make_doc()
        log = runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS")
        with redirect_stdout(io.StringIO()):
            doc_check.offer_conversion(self.doc, confirm=lambda p: "no",
                                       log=log)
        entry = [e for e in log.entries() if e["kind"] == "consent"][0]
        self.assertEqual("no", entry["answer"])
        self.assertEqual("declined", entry["outcome"])
        self.assertEqual("convert 1 document(s)", entry["question"])

    def test_a_kept_original_is_logged_as_not_archived(self):
        import sys as _sys  # noqa: PLC0415

        _sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                                / "readiness"))
        import runlog  # noqa: PLC0415

        # CHANGED (2026-10-07, archive rule): a taken name in the archive
        # kept the original in place. A taken name now gets a number, so
        # the original stays in place only when no numbered name is free.
        # The stand-in below finds no free name.
        self.archive.mkdir(parents=True)
        (self.archive / "Industry_code.doc").write_bytes(b"an older copy")
        self.make_doc()
        log = runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS")
        answers = iter(["yes", "yes"])
        with redirect_stdout(io.StringIO()), \
             mock.patch.object(doc_check, "free_archive_name",
                               return_value=None):
            doc_check.offer_conversion(self.doc,
                                       confirm=lambda p: next(answers),
                                       log=log)
        entry = [e for e in log.entries()
                 if e["kind"] == "not_archived"][0]
        self.assertEqual("Industry_code.doc", entry["file"])
        self.assertEqual("skipped", entry["outcome"])
        self.assertIn("no free numbered name", entry["why"])
        self.assertTrue((self.doc / "Industry_code.doc").is_file())

    def test_an_approved_archive_carries_the_person_as_actor(self):
        import sys as _sys  # noqa: PLC0415

        _sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                                / "readiness"))
        import runlog  # noqa: PLC0415

        self.make_doc()
        log = runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS")
        answers = iter(["yes", "yes"])
        with redirect_stdout(io.StringIO()):
            doc_check.offer_conversion(self.doc,
                                       confirm=lambda p: next(answers),
                                       log=log)
        entry = [e for e in log.entries() if e["kind"] == "archived"][0]
        self.assertEqual("person", entry["actor"])

    def test_a_failed_plan_archive_is_logged_as_not_archived(self):
        import sys as _sys  # noqa: PLC0415

        _sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                                / "readiness"))
        import runlog  # noqa: PLC0415

        # CHANGED (2026-10-07, archive rule): a taken name made the move
        # fail. A taken name now gets a number, so an invented error of the
        # move makes it fail here.
        (self.doc / "copy.pdf").write_bytes(b"%PDF-1.4 twin")
        (self.doc / "original.pdf").write_bytes(b"%PDF-1.4 twin")
        self.archive.mkdir(parents=True)
        (self.archive / "copy.pdf").write_bytes(b"already there")
        log = runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS")
        plan = [{"kind": "archive_duplicate", "file": "copy.pdf",
                 "duplicate_of": "original.pdf",
                 "sentence": "copy.pdf holds the same bytes."}]
        with mock.patch.object(doc_check, "_replace_with_retry",
                               side_effect=OSError("an invented lock")):
            outcome = doc_check.execute_plan(plan, self.doc, log)
        self.assertTrue(outcome["failed"])
        entry = [e for e in log.entries()
                 if e["kind"] == "not_archived"][0]
        self.assertEqual("failed", entry["outcome"])
        self.assertEqual("copy.pdf", entry["file"])
        self.assertIn("an invented lock", entry["why"])
        self.assertFalse((self.archive / "copy1.pdf").exists())
        # The failure moved nothing and overwrote nothing.
        self.assertEqual(b"already there",
                         (self.archive / "copy.pdf").read_bytes())
        self.assertTrue((self.doc / "copy.pdf").is_file())

    def test_the_advisory_names_pywin32_when_office_sits_blocked(self):
        self.make_doc()
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: None), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: True):
            _, asked, text = self.call("yes")
        self.assertEqual(asked, [])
        self.assertIn("pip install pywin32", text)
        self.assertNotIn("install LibreOffice", text)

    def test_a_no_converts_nothing(self):
        self.make_doc()
        out, _, text = self.call("no")
        self.assertEqual(out["converted"], [])
        self.assertFalse((self.doc / "Industry_code.docx").exists())
        self.assertIn("not converted", text)

    def test_nothing_to_convert_asks_nothing(self):
        (self.doc / "report.pdf").write_bytes(b"%PDF-1.4\n")
        out, asked, text = self.call("yes")
        self.assertEqual(asked, [])
        self.assertFalse(out["asked"])
        self.assertEqual(text, "")

    def test_an_existing_docx_is_not_offered_again(self):
        # Offering it again would invite overwriting the earlier result.
        self.make_doc()
        (self.doc / "Industry_code.docx").write_bytes(b"already here")
        out, asked, _ = self.call("yes")
        self.assertEqual(asked, [])
        self.assertEqual(doc_check.convertible_documents(self.doc), [])
        self.assertEqual((self.doc / "Industry_code.docx").read_bytes(), b"already here")

    def test_with_no_converter_it_says_so_and_does_not_ask(self):
        # The bank laptops this pipeline targets are Windows and may have
        # neither textutil nor LibreOffice. Asking there would promise
        # something that cannot happen.
        self.make_doc()
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: None):
            out, asked, text = self.call("yes")
        self.assertEqual(asked, [])
        self.assertFalse(out["asked"])
        self.assertIn("no converter for them is installed here", text)
        self.assertIn("Industry_code.doc would become Industry_code.docx", text)
        self.assertIn("install LibreOffice", text)

    def test_a_failing_converter_leaves_no_half_written_file(self):
        self.make_doc()
        with mock.patch.object(doc_check, "convert_one",
                               lambda s, t, c: "the converter exploded"):
            out, _, text = self.call("yes")
        self.assertEqual(out["converted"], [])
        self.assertEqual(out["failed"], [("Industry_code.doc", "the converter exploded")])
        self.assertFalse((self.doc / "Industry_code.docx").exists())
        self.assertIn("could not be converted", text)

    def test_offers_follow_readability_not_the_extension_alone(self):
        """The generalized rule: offer the upgrade when THIS file cannot
        be read. A garbage .xls is corrupted, so Excel gets a chance; an
        empty one is excluded, because no app fills an empty file; a
        format with no known upgrade is never offered."""
        (self.doc / "notes.xyz").write_bytes(b"x")
        (self.doc / "scan.pdf").write_bytes(b"x")
        (self.doc / "book.xls").write_bytes(b"not really a spreadsheet")
        (self.doc / "blank.xls").write_bytes(b"")
        offered = doc_check.convertible_documents(self.doc)
        self.assertEqual([("book.xls", "book.xlsx")],
                         [(s_.name, t.name) for s_, t in offered])


class TestTheLocalScreen(unittest.TestCase):
    """A run the classifier never reached still owes the reader the three
    answers that cost nothing."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def survey(self) -> Path:
        return _support.copy_clean_survey(self.tmp) / "Doc"

    def local(self, doc: Path, reason: str = "the classifier failed"):
        buf = io.StringIO()
        with redirect_stdout(buf):
            state = doc_check.local_report(doc, self.contracts, reason)
        return state, buf.getvalue()

    def test_the_free_checks_still_print(self):
        state, text = self.local(self.survey())
        self.assertEqual(state, "NOT RUN")
        self.assertIn("questionnaire", text)
        self.assertIn("ReadMe", text)
        self.assertIn("folders", text)

    def test_the_reason_is_named(self):
        _, text = self.local(self.survey(), "the cost guard refused the run")
        self.assertIn("did not run: the cost guard refused the run", text)

    def test_there_is_no_table_and_no_rename_list(self):
        # Nothing was typed, so there is nothing to file and nothing to offer.
        _, text = self.local(self.survey())
        self.assertNotIn("action", text)
        self.assertNotIn("Renames proposed", text)
        self.assertNotIn("Type yes", text)

    def test_the_unfiled_files_are_counted_not_called_filed(self):
        # The bug this pins: with no rows the tally read "1 files: 1 filed",
        # reporting a tidy folder while three documents sat unfiled.
        _, text = self.local(self.survey())
        self.assertIn("3 not typed", text)
        self.assertNotIn("4 files: 4 filed", text)
        self.assertIn("3 file(s) at the top of Doc are still unfiled", text)

    def test_a_missing_readme_is_reported_without_any_model(self):
        doc = self.survey()
        (doc / "Technical" / self.contracts.readme_filename()).unlink()
        _, text = self.local(doc)
        self.assertIn("MISSING", text)
        self.assertIn("A person writes it", text)

    def test_the_cli_prints_it_when_the_classifier_fails(self):
        doc = self.survey()
        config = self.tmp / "live.yaml"
        prompt = Path(doc_check.__file__).resolve().parent / "classifier_prompt.txt"
        config.write_text("mode: live\nprompt:\n"
                          f"  path: {json.dumps(str(prompt))}\n"
                          "model:\n  provider: wb_gateway\n  id: \"gpt-5.6-sol\"\n")
        buf, err = io.StringIO(), io.StringIO()
        env = dict(os.environ)
        env.pop("WB_TEAM_NAME", None)
        with mock.patch.dict(os.environ, env, clear=True), \
                redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = run_full.main(["--doc-dir", str(doc), "--out", str(self.tmp / "out"),
                                  "--model-config", str(config)])
        self.assertEqual(code, 3)
        self.assertIn("the classifier failed", err.getvalue())
        self.assertIn("Doc check for GEO_2024_LFS: NOT RUN", buf.getvalue())
        self.assertIn("ReadMe", buf.getvalue())


class TestTheApprovalGate(unittest.TestCase):
    """One question per proposed action, and the agent question before any
    of them. The batch confirmation is gone: each action is its own
    decision now, so a person can convert the .doc, decline the rename
    beside it, and have both answers land in the log."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        ui.force_plain()

    def tearDown(self):
        ui.force_plain()

    def step(self, current="a.pdf", target="Doc/Technical/b.pdf"):
        return {"kind": "rename", "file": current, "target": Path(target).name,
                "sentence": f"Rename {current} to {Path(target).name} and "
                            f"file it into {Path(target).parent}."}

    def ask(self, answer, step=None, index=1, total=1):
        asked = []

        def confirm(prompt):
            asked.append(prompt)
            return answer

        buf = io.StringIO()
        with redirect_stdout(buf):
            ok = doc_check.ask_action(step or self.step(), index, total, confirm)
        return ok, asked, buf.getvalue()

    def test_a_typed_yes_approves_one_action(self):
        ok, asked, text = self.ask("yes",
                                   self.step("a.pdf",
                                             "Doc/Technical/GEO_2024_LFS_AR-Main.pdf"),
                                   index=1, total=2)
        self.assertTrue(ok)
        self.assertEqual(len(asked), 1)
        self.assertIn("Do this? (y/n)", asked[0])
        self.assertIn("[1/2] Rename a.pdf to GEO_2024_LFS_AR-Main.pdf", text)

    def test_anything_that_is_not_a_yes_is_no(self):
        """"y" and "Yes." are yes by an explicit instruction, and the same
        set is accepted at every gate in the pipeline. What IS a safety
        property is tested here: an empty line, whitespace, a refusal,
        and anything unrecognised are all no. A run with no keyboard
        gives an empty line.

        CHANGED (2026-10-15, reply style): "YES please" moved to the yes
        list below, and "yes no" and "please" are new here. The owner,
        2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        recognized", and the plan he approved added "yes please"."""
        for answer in ("no", "n", "", "  ", "nope", "later", "yes no",
                       "please", "yesterday", "maybe"):
            with self.subTest(answer=answer):
                ok, _, _ = self.ask(answer)
                self.assertFalse(ok, answer)

    def test_the_ordinary_ways_of_saying_yes_are_accepted(self):
        # CHANGED (2026-10-15, reply style): "sure", "ok", "okay" and
        # "YES please" are a yes too.
        for answer in ("yes", "YES", "  Yes  ", "y", "Y", "ye", "yeah",
                       "yea", "yep", "yup", "Yes.", "yse", "ys", "sure",
                       "OK", "okay", "YES please"):
            with self.subTest(answer=answer):
                ok, _, _ = self.ask(answer)
                self.assertTrue(ok, answer)

    def test_this_screen_agrees_with_every_other_gate(self):
        """One rule, or a person learns "y" works here and is silently
        refused at the next prompt."""
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import ui  # noqa: PLC0415

        for answer in ("yes", "y", "yeah", "", "no", "yesterday", "Yes.",
                       "YES please", "yup", "  "):
            with self.subTest(answer=answer):
                self.assertEqual(ui.is_yes(answer), doc_check._yes(answer),
                                 answer)

    def test_the_agent_question_uses_the_same_yes(self):
        asked = []

        def script(answer):
            def confirm(prompt):
                asked.append(prompt)
                return answer
            return confirm

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertTrue(doc_check.ask_agent_first(script("y")))
            self.assertFalse(doc_check.ask_agent_first(script("nope")))
        self.assertEqual(2, len(asked))
        self.assertIn("Spawn the doc-check agent? (y/n)", asked[0])

    def test_a_closed_input_is_a_no_at_both_questions(self):
        # A scheduled run has no keyboard. Taking silence for consent
        # would file documents nobody approved, or open an agent nobody
        # asked for.
        def closed(prompt):
            raise EOFError

        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertFalse(doc_check.ask_action(self.step(), 1, 1, closed))
            self.assertFalse(doc_check.ask_agent_first(closed))

    def test_a_row_without_a_proposed_name_is_never_offered(self):
        # Offering one would be an offer to guess.
        rows = [row("named.pdf", proposed_filename="GEO_2024_LFS_AR-Main.pdf"),
                row("unnamed.pdf", proposed_filename="")]
        actions = doc_check.actions_of(rows, self.contracts)
        with tempfile.TemporaryDirectory() as tmp:
            plan = doc_check.action_plan(rows, actions, tmp)
        self.assertEqual(["named.pdf"], [step["file"] for step in plan])

    def test_a_needs_human_row_is_never_offered(self):
        rows = [row("ok.pdf", proposed_filename="GEO_2024_LFS_AR-Main.pdf"),
                row("person.pdf", proposed_filename="GEO_2024_LFS_AR-Other.pdf",
                    recommended_action="needs_human")]
        actions = doc_check.actions_of(rows, self.contracts)
        with tempfile.TemporaryDirectory() as tmp:
            plan = doc_check.action_plan(rows, actions, tmp)
        self.assertEqual(["ok.pdf"], [step["file"] for step in plan])


class TestTheReadMeMoveStep(unittest.TestCase):
    """The ReadMe's move is its own plan step, not a rename. The name is
    fixed, the destination is the contract's, and no model judgment is
    involved, so a halt that takes the renames off the plan must not
    take this offer with them. On the first halted real survey it did,
    and the person was offered nothing but two conversions while the
    screen said the ReadMe sat in the wrong place."""

    README = "Where is this data from - ReadMe.txt"

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        self.doc = self.tmp / "GEO_2024_LFS_V01_M" / "Doc"
        self.doc.mkdir(parents=True)
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def plan(self):
        return doc_check.action_plan([], {}, self.doc, self.contracts)

    def log(self):
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import runlog  # noqa: PLC0415
        return runlog.RunLog(self.tmp / "out", "doc", "GEO_2024_LFS")

    def test_a_readme_at_the_top_of_doc_is_offered_its_move(self):
        (self.doc / self.README).write_text("provenance")
        steps = self.plan()
        self.assertEqual(["move_readme"], [s["kind"] for s in steps])
        self.assertIn("into Doc/Technical", steps[0]["sentence"])

    def test_a_readme_in_questionnaires_is_offered_too(self):
        (self.doc / "Questionnaires").mkdir()
        (self.doc / "Questionnaires" / self.README).write_text("provenance")
        self.assertEqual(["move_readme"], [s["kind"] for s in self.plan()])

    def test_a_readme_already_in_technical_is_left_alone(self):
        (self.doc / "Technical").mkdir()
        (self.doc / "Technical" / self.README).write_text("provenance")
        self.assertEqual([], self.plan())

    def test_two_readmes_are_a_person_problem_not_an_offer(self):
        # Never overwrite, and never spend a yes on a step that must
        # refuse: with a copy already in Technical, nothing is offered.
        (self.doc / self.README).write_text("one")
        (self.doc / "Technical").mkdir()
        (self.doc / "Technical" / self.README).write_text("two")
        self.assertEqual([], self.plan())

    def test_the_readme_never_appears_as_a_rename(self):
        (self.doc / self.README).write_text("provenance")
        rows = [{"original_filename": self.README,
                 "proposed_filename": self.README,
                 "recommended_action": "auto_file",
                 "destination": "Doc/Technical", "blocking_conditions": []}]
        actions = {self.README: "AF"}
        steps = doc_check.action_plan(rows, actions, self.doc, self.contracts)
        self.assertEqual(["move_readme"], [s["kind"] for s in steps])

    def test_the_move_creates_technical_moves_and_logs(self):
        (self.doc / self.README).write_text("provenance")
        log = self.log()
        outcome = doc_check.execute_plan(
            [{"kind": "move_readme", "file": self.README,
              "sentence": "Move it."}], self.doc, log)
        self.assertEqual([], outcome["failed"])
        self.assertEqual([self.README], outcome["moved"])
        self.assertEqual("provenance",
                         (self.doc / "Technical" / self.README).read_text())
        self.assertFalse((self.doc / self.README).exists())
        kinds = [e["kind"] for e in log.entries()]
        self.assertIn("folder_created", kinds)
        self.assertIn("readme_moved", kinds)
        entry = [e for e in log.entries() if e["kind"] == "readme_moved"][0]
        self.assertEqual(f"Doc/{self.README}", entry["from"])
        self.assertEqual(f"Doc/Technical/{self.README}", entry["to"])
        self.assertEqual("person", entry["actor"])

    def test_the_move_never_overwrites_and_logs_the_failure(self):
        (self.doc / self.README).write_text("one")
        (self.doc / "Technical").mkdir()
        (self.doc / "Technical" / self.README).write_text("two")
        log = self.log()
        outcome = doc_check.execute_plan(
            [{"kind": "move_readme", "file": self.README,
              "sentence": "Move it."}], self.doc, log)
        self.assertIn("already exists", outcome["failed"][0][1])
        self.assertEqual("one", (self.doc / self.README).read_text())
        self.assertEqual("two",
                         (self.doc / "Technical" / self.README).read_text())
        entry = [e for e in log.entries() if e["kind"] == "not_filed"][0]
        self.assertEqual("failed", entry["outcome"])


class TestARealConversionThroughTheWholeRun(unittest.TestCase):
    """A REAL .doc, made and converted by textutil, through run_full.main:
    converted as phase 1 of the session, classified in the same run,
    renamed, filed, and every step in the metadata log. This proves the
    whole journey, and that the text inside the document survives the
    conversion. (SCRIPT CHANGED with the sequenced-session change: the
    pre-read offer is gone, so the agent question comes first and one
    in-session question covers the convert-and-archive step. The count
    drops from 6 to 5. The outcome assertions are unchanged.)"""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def test_a_doc_is_converted_classified_and_filed_in_one_run(self):
        converter = doc_check.find_converter()
        if converter is None or converter[0] != "textutil":
            self.skipTest("this machine has no textutil to build a .doc with")
        import subprocess  # noqa: PLC0415

        doc = _support.copy_clean_survey(self.tmp) / "Doc"
        seed = self.tmp / "seed.txt"
        seed.write_text("Recode of education levels 2024\n"
                        "ISCED mapping table\n", encoding="utf-8")
        subprocess.run(["textutil", "-convert", "doc", "-output",
                        str(doc / "recode_education.doc"), str(seed)],
                       check=True, capture_output=True)
        # The converted file's canned answer, keyed by its FUTURE name:
        # the .doc itself is unreadable and never reaches the classifier.
        responses = json.loads(Path(_support.CLEAN_RESPONSES).read_text())
        responses["recode_education.docx"] = {
            "current_file_name": "recode_education.docx",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "type_code": "questionnaire",
            "destination": "Questionnaires",
            "descriptor": "Recode",
            "language": None,
            "certainty": "sure",
            "evidence": [{"finding": "Recode table cover page."}],
        }
        responses_path = self.tmp / "responses.json"
        responses_path.write_text(json.dumps(responses))
        out = self.tmp / "out"
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        # agent no, convert yes (the one step converts and archives),
        # then one yes per rename (annual report, questionnaire, and
        # the converted recode).
        script = iter(("no", "yes", "yes", "yes", "yes"))
        asked: list[str] = []
        buf = io.StringIO()
        with mock.patch("builtins.input",
                        lambda prompt="": (asked.append(prompt),
                                           next(script))[1]), \
                redirect_stdout(buf):
            code = run_full.main(
                ["--doc-dir", str(doc), "--responses", str(responses_path),
                 "--out", str(out), "--metadata-dir", str(metadata),
                 "--run-id", "E2E", "--timestamp", "1970-01-01T00:00:00Z"])
        self.assertEqual(code, 0)
        self.assertEqual(5, len(asked), asked)
        # The original is kept in the archive; the conversion is filed
        # under its proposed name; the text inside it survived.
        # CHANGED (2026-10-06, archive rule): the archive was Doc/Archive.
        # The owner chose "Doc/Technical/Archive" for an original whose
        # folder is not known when it is converted.
        self.assertTrue((doc / "Technical" / "Archive"
                         / "recode_education.doc").is_file())
        self.assertFalse((doc / "Archive").exists())
        filed = doc / "Questionnaires" / "GEO_2024_LFS_Q-Recode.docx"
        self.assertTrue(filed.is_file(), buf.getvalue())
        import zipfile  # noqa: PLC0415

        with zipfile.ZipFile(filed) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        self.assertIn("Recode of education levels 2024", xml)
        self.assertIn("ISCED mapping table", xml)
        # Every step is in the metadata log, in order.
        entries = [json.loads(line) for line
                   in (metadata / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        kinds = [e.get("kind") for e in entries if e.get("kind")]
        for kind in ("converted", "archived", "run", "filed"):
            self.assertIn(kind, kinds)
        self.assertEqual(3, kinds.count("filed"))


class TestTheFilingSeam(unittest.TestCase):
    """run_full's decide_live seam: the screen prints, then the answer settles
    whether anything moves. Nothing has moved when the question is asked."""

    def setUp(self):
        self.contracts = contracts_mod.load_contracts()
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def survey(self) -> Path:
        return _support.copy_clean_survey(self.tmp) / "Doc"

    def run_cli(self, doc: Path, extra: list[str],
                answers: tuple[str, ...] = ("no",)):
        """Run the CLI with scripted answers, one per prompt in order.

        The FIRST prompt is always the agent question, so every script
        here starts with a "no": a "yes" would launch the real chat
        program. The prompts go to input(), which the stub swallows, so
        they are returned separately rather than looked for in stdout.
        A script shorter than the prompts raises, which pins the count.
        """
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(out), "--run-id", "SEAM", "--timestamp",
                "1970-01-01T00:00:00Z", *extra]
        asked: list[str] = []
        script = iter(answers)
        buf = io.StringIO()
        with mock.patch("builtins.input",
                        lambda prompt="": (asked.append(prompt), next(script))[1]), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        return code, buf.getvalue(), asked

    def test_a_typed_no_files_nothing(self):
        doc = self.survey()
        before = sorted(p.name for p in doc.iterdir())
        code, text, asked = self.run_cli(doc, [], answers=("no", "no", "no"))
        self.assertEqual(code, 0)
        self.assertEqual(len(asked), 3)
        self.assertIn("Spawn the doc-check agent? (y/n)", asked[0])
        self.assertIn("Do this? (y/n)", asked[1])
        self.assertIn("Do this? (y/n)", asked[2])
        self.assertIn("Proposed actions for GEO_2024_LFS (2):", text)
        self.assertIn("Rename GEO_2024_LFS_annual_report.pdf to "
                      "GEO_2024_LFS_AR-Main.pdf and file it into "
                      "Doc/Technical.", text)
        self.assertIn("Nothing is deleted and nothing is overwritten.", text)
        # The status reason already says "1 file(s) need a person" for
        # empty.pdf; a second phrasing of the same count stays quiet.
        self.assertIn("1 file(s) need a person", text)
        self.assertNotIn("stay where they are", text)
        self.assertEqual(sorted(p.name for p in doc.iterdir()), before)
        self.assertFalse((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").exists())

    def test_a_decline_is_written_to_the_log(self):
        # A survey where somebody declined an action must not look like a
        # survey nobody opened. The yes needs no twin entry: the action's
        # own record is its proof.
        doc = self.survey()
        self.run_cli(doc, [], answers=("no", "no", "no"))
        log_path = self.tmp / "out" / "doc_log.jsonl"
        entries = [json.loads(line) for line
                   in log_path.read_text().splitlines() if line.strip()]
        consents = [e for e in entries if e.get("kind") == "consent"]
        # Three answers, three entries: the declined agent question and
        # the two declined actions. All of them are decisions.
        self.assertEqual(3, len(consents))
        agent_q = [e for e in consents
                   if e["question"] == doc_check.AGENT_QUESTION]
        declines = [e for e in consents
                    if e["question"] != doc_check.AGENT_QUESTION]
        self.assertEqual(1, len(agent_q))
        self.assertEqual("no", agent_q[0]["answer"])
        self.assertEqual(2, len(declines))
        for entry in declines:
            self.assertEqual("no", entry["answer"])
            self.assertEqual("declined", entry["outcome"])
            self.assertIn("Rename", entry["question"])
        # The history note counts only the ACTION declines: telling the
        # next reviewer "3 actions declined" when one was the agent
        # question would overstate what was refused.
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import runlog  # noqa: PLC0415
        self.assertEqual(
            2, doc_check.declines_in_last_run(
                runlog.History(self.tmp / "out", "doc")))

    def test_a_typed_yes_files_the_documents(self):
        doc = self.survey()
        code, text, _ = self.run_cli(doc, [], answers=("no", "yes", "yes"))
        self.assertEqual(code, 0)
        self.assertTrue((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file())
        self.assertTrue((doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf").is_file())
        self.assertFalse((doc / "GEO_2024_LFS_annual_report.pdf").exists())
        # The one file a person must decide about is left exactly where it was.
        self.assertTrue((doc / "empty.pdf").is_file())
        # Each filing is said out loud, and the screen prints again so
        # the person sees the survey as it is NOW, not a stale table.
        self.assertIn("done: filed GEO_2024_LFS_annual_report.pdf as "
                      "GEO_2024_LFS_AR-Main.pdf", text)
        self.assertEqual(2, text.count("Doc check for GEO_2024_LFS:"))

    def test_one_yes_one_no_files_only_the_yes(self):
        # The point of asking one by one: the answers can differ.
        doc = self.survey()
        code, text, asked = self.run_cli(doc, [], answers=("no", "yes", "no"))
        self.assertEqual(code, 0)
        self.assertEqual(3, len(asked))
        filed = [(doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file(),
                 (doc / "Questionnaires"
                  / "GEO_2024_LFS_Q-Household.pdf").is_file()]
        self.assertEqual(1, sum(filed), text)

    def test_the_summary_reports_what_happened_not_what_was_typed(self):
        # All noes turn the run into a dry run, and the summary says so.
        doc = self.survey()
        _, text, _ = self.run_cli(doc, [], answers=("no", "no", "no"))
        self.assertIn("DRY RUN", text)
        self.assertNotIn("LIVE (files will move)", text)

    def test_live_given_up_front_still_files_without_asking(self):
        # The bug this pins: routing every run through the screen once turned
        # --live into a dry run, because the unasked answer defaulted to no.
        doc = self.survey()
        asked = []
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(out), "--run-id", "SEAM", "--timestamp",
                "1970-01-01T00:00:00Z", "--live"]
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "no"), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [], "--live must not stop to ask")
        self.assertTrue((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file())

    def test_no_ask_prints_the_screen_and_files_nothing(self):
        doc = self.survey()
        asked = []
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(out), "--run-id", "SEAM", "--timestamp",
                "1970-01-01T00:00:00Z", "--no-ask"]
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda prompt="": asked.append(prompt) or "yes"), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        self.assertEqual(asked, [])
        self.assertIn("Doc check for GEO_2024_LFS:", buf.getvalue())
        self.assertFalse((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").exists())

    def test_a_collision_holds_its_files_and_the_rest_is_filed(self):
        """CHANGED (2026-10-27, check audit). The test was
        test_a_blocked_batch_is_asked_about_cleanup_and_never_renames. A
        duplicate proposed name and a target name that exists stopped the
        batch, so the run offered only the cleanup of the duplicate pair
        and filed nothing. The contract routes only the files that collide
        to a person now. The run offers the cleanup and the renames of the
        other files, files them after the yes, and overwrites nothing. The
        owner: "checks flag, never block".
        """
        dest = self.tmp / "GEO_2024_LFS_V01_M"
        shutil.copytree(_support.SURVEY_ROOT, dest)
        doc = dest / "Doc"
        technical = {p.name: p.read_bytes()
                     for p in (doc / "Technical").iterdir() if p.is_file()}
        asked = []
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc), "--responses", str(_support.RESPONSES),
                "--out", str(out), "--run-id", "SEAM", "--timestamp",
                "1970-01-01T00:00:00Z"]

        def answer(prompt=""):
            asked.append(prompt)
            return "no" if "Spawn the doc-check agent" in prompt else "yes"

        buf = io.StringIO()
        with mock.patch("builtins.input", answer), redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertNotIn("BLOCKED", text)
        self.assertIn("Spawn the doc-check agent? (y/n)", asked[0])
        self.assertIn("Do this? (y/n)", asked[1])
        plan_text = text.split("Proposed actions", 1)[-1]
        self.assertIn("holds the same bytes as", plan_text)
        # The file whose target name exists stays where it is, and every
        # file that was in Doc/Technical keeps its bytes.
        self.assertTrue((doc / "GEO_2024_LFS_occupation_codes.pdf").is_file())
        for name, data in technical.items():
            self.assertEqual(data, (doc / "Technical" / name).read_bytes(),
                             name)
        self.assertFalse((doc / "Archive").exists(), text)
        filed_into = [p.name for sub in ("Questionnaires", "Technical")
                      if (doc / sub).is_dir()
                      for p in (doc / sub).iterdir()
                      if p.name.startswith("GEO_2024_LFS_AR")
                      or p.name.startswith("GEO_2024_LFS_Q-")]
        self.assertTrue(filed_into, "no file was filed beside the collision")

    def test_a_yes_to_the_agent_question_launches_the_chat(self):
        """The regression this pins: run_full called subprocess.run
        without importing subprocess, so the FIRST yes to the agent
        question died on a NameError. The chat program itself is mocked;
        what matters is that the command is built and launched, and that
        the action questions still follow."""
        doc = self.survey()
        out = self.tmp / "out"
        (self.tmp / "metadata").mkdir()
        argv = ["--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(out), "--metadata-dir", str(self.tmp / "metadata"),
                "--run-id", "SEAM", "--timestamp", "1970-01-01T00:00:00Z"]
        script = iter(("yes", "no", "no"))
        asked: list[str] = []
        launched: list[list[str]] = []
        buf = io.StringIO()
        with mock.patch("builtins.input",
                        lambda prompt="": (asked.append(prompt),
                                           next(script))[1]), \
                mock.patch("subprocess.run",
                           lambda cmd, *a, **k: launched.append(list(cmd))), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        self.assertEqual(1, len(launched))
        joined = " ".join(launched[0])
        self.assertIn("readiness_chat.py", joined)
        self.assertIn("--docs", joined)
        self.assertIn(str(self.tmp / "metadata"), joined)
        # The agent question does not swallow the action questions.
        self.assertEqual(3, len(asked))
        self.assertIn("Do this? (y/n)", asked[1])
        # The yes is logged: an agent session leaves no action record in
        # this log to prove it, unlike an approved plan action.
        entries = [json.loads(line) for line
                   in (self.tmp / "metadata" / "doc_log.jsonl")
                   .read_text().splitlines() if "kind" in line]
        agent_entries = [e for e in entries
                         if e.get("kind") == "consent"
                         and e.get("question") == doc_check.AGENT_QUESTION]
        self.assertEqual(["yes"], [e["answer"] for e in agent_entries])

    def test_metadata_dir_routes_the_log_beside_the_data_log(self):
        """The harmonization-prep gate reads doc_log.jsonl from the
        metadata folder. Without --metadata-dir the log landed in the
        docreview out folder and the gate read doc-review as never run."""
        doc = self.survey()
        out = self.tmp / "out"
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        argv = ["--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(out), "--metadata-dir", str(metadata),
                "--run-id", "SEAM", "--timestamp", "1970-01-01T00:00:00Z"]
        script = iter(("no", "no", "no"))
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda prompt="": next(script)), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        self.assertTrue((metadata / "doc_log.jsonl").is_file())
        self.assertFalse((out / "doc_log.jsonl").exists())
        entries = [json.loads(line) for line
                   in (metadata / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        kinds = [e.get("kind") for e in entries if e.get("kind")]
        self.assertIn("consent", kinds)
        self.assertIn("run", kinds)
        # And the prep gate's own reader finds the run.
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import runlog  # noqa: PLC0415
        history = runlog.History(metadata, "doc")
        self.assertEqual(1, history.run_count())
        # And through the gate itself, not only its reader. This survey
        # still holds empty.pdf for a person, so the recorded state is
        # REVIEW and prep must refuse, naming doc-review.
        import run_harmonization_prep as prep  # noqa: PLC0415
        runlog.RunLog(metadata, "data", "GEO_2024_LFS").record(
            "run", check="Data check", state="OK")
        why = prep.readiness_gate(prep.last_check_state(metadata, "data"),
                                  prep.last_check_state(metadata, "doc"))
        self.assertIn("doc-review", why)
        self.assertIn("REVIEW", why)

    def test_a_waived_file_is_neither_held_nor_logged_as_waiting(self):
        """A waiver IS the person's decision. The screen must not count
        the file as waiting for one, and the log must not record it as
        needs_human, or the "still waiting" note would grow run after
        run for a file nobody is waiting on."""
        doc = self.survey()
        root = doc.parent
        out = self.tmp / "out"
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import survey_tools  # noqa: PLC0415
        tools = survey_tools.SurveyTools(root, metadata_dir=metadata)
        tools.waive("Doc/empty.pdf", "fine, known-empty placeholder",
                    confirm=lambda prompt: "y")
        argv = ["--doc-dir", str(doc), "--responses", str(_support.CLEAN_RESPONSES),
                "--out", str(out), "--metadata-dir", str(metadata),
                "--run-id", "SEAM", "--timestamp", "1970-01-01T00:00:00Z"]
        script = iter(("no", "no", "no"))
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda prompt="": next(script)), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("waived: fine, known-empty placeholder", text)
        self.assertNotIn("stay where they are", text)
        entries = [json.loads(line) for line
                   in (metadata / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        waiting = [e for e in entries if e.get("kind") == "needs_human"]
        self.assertEqual([], waiting)

    def test_a_failed_filing_is_in_the_log_with_the_unattempted_files(self):
        """The person approved these renames one by one, and a yes has no
        twin entry: the filed record is its proof. When the filing FAILS,
        that proof never lands, so without not_filed entries the decision
        and the attempt would both vanish from the log."""
        doc = self.survey()
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        report = run_full.filing_mod.FilingReport(
            mode="live", halted=False,
            failed={"from_name": "GEO_2024_LFS_annual_report.pdf",
                    "original_path": "x", "error": "the disk is full"},
            not_attempted=["GEO_2024_LFS_household_questionnaire.pdf"])
        # The agent re-offer after the failure takes the fourth answer.
        with mock.patch.object(run_full.filing_mod, "run_filing",
                               lambda *a, **k: report):
            code, text, asked = self.run_cli(
                doc, ["--metadata-dir", str(metadata)],
                answers=("no", "yes", "yes", "no"))
        self.assertEqual(code, 1, "a live failure must be a nonzero exit")
        self.assertIn("action cannot be done", text)
        entries = [json.loads(line) for line
                   in (metadata / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        not_filed = [e for e in entries if e.get("kind") == "not_filed"]
        self.assertEqual(2, len(not_filed))
        self.assertEqual("failed", not_filed[0]["outcome"])
        self.assertEqual("GEO_2024_LFS_annual_report.pdf",
                         not_filed[0]["from"])
        self.assertEqual("the disk is full", not_filed[0]["why"])
        self.assertEqual("skipped", not_filed[1]["outcome"])
        self.assertIn("batch stopped after", not_filed[1]["why"])

    def test_a_mid_run_conversion_survives_the_closing_refresh(self):
        """The worst defect the audit found. A plan conversion creates a
        file the canned answers do not know, the closing re-read raised
        MissingFixtureResponse, the exception escaped into the
        "classifier failed; nothing was filed" handler AFTER two files
        had moved, and the log lost the run and filed entries. The
        refresh is best effort now: the run closes on the last good
        read, says so, and the record of the moves survives."""
        converter = doc_check.find_converter()
        if converter is None or converter[0] != "textutil":
            self.skipTest("this machine has no textutil to build a .doc with")
        import subprocess  # noqa: PLC0415

        doc = self.survey()
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        seed = self.tmp / "seed.txt"
        seed.write_text("Recode of education levels\n", encoding="utf-8")
        subprocess.run(["textutil", "-convert", "doc", "-output",
                        str(doc / "recode_education.doc"), str(seed)],
                       check=True, capture_output=True)
        # NO seeded answer for the future .docx: the person approves the
        # phase-1 conversion, so the new file is unknown to the canned
        # answers at every refresh. (SCRIPT CHANGED with the
        # sequenced-session change: the pre-read offer is gone, so the
        # agent question comes first and the conversion is one
        # in-session question. The assertions are unchanged.)
        code, text, asked = self.run_cli(
            doc, ["--metadata-dir", str(metadata)],
            answers=("no", "yes", "yes", "yes"))
        self.assertEqual(code, 0, text)
        self.assertNotIn("the classifier failed", text)
        self.assertIn("the closing screen could not be refreshed", text)
        # The moves happened and the log says so.
        self.assertTrue((doc / "Technical"
                         / "GEO_2024_LFS_AR-Main.pdf").is_file())
        self.assertTrue((doc / "recode_education.docx").is_file())
        entries = [json.loads(line) for line
                   in (metadata / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        kinds = [e.get("kind") for e in entries if e.get("kind")]
        self.assertIn("run", kinds)
        self.assertIn("converted", kinds)
        self.assertEqual(2, kinds.count("filed"))
        filed = [e for e in entries if e.get("kind") == "filed"]
        # type/certainty come from the rows filing judged, not the
        # refreshed rows that no longer list the moved files.
        for entry in filed:
            self.assertTrue(entry.get("type"), entry)

    def test_a_voided_waiver_reaches_the_log_and_the_screen(self):
        doc = self.survey()
        root = doc.parent
        out = self.tmp / "out"
        metadata = self.tmp / "metadata"
        metadata.mkdir()
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import survey_tools  # noqa: PLC0415
        tools = survey_tools.SurveyTools(root, metadata_dir=metadata)
        tools.waive("Doc/empty.pdf", "known placeholder",
                    confirm=lambda prompt: "y")
        # The file changes after the waiver. CHANGED (2026-10-27, check
        # audit): the waiver died with the old content, the finding came
        # back, and the log recorded the file as waiting for a person. The
        # waiver still counts now, the screen flags the change, and the log
        # entry says that the waiver still counts. The owner's rule of
        # 2026-10-17: a record follows its file, with a flag.
        (doc / "empty.pdf").write_bytes(b"new bytes the waiver never saw")
        code, text, _ = self.run_cli(
            doc, ["--metadata-dir", str(metadata)],
            answers=("no", "no", "no"))
        self.assertEqual(code, 0)
        self.assertIn("empty.pdf changed after your waiver. The waiver still "
                      "counts. It said: known placeholder", text)
        entries = [json.loads(line) for line
                   in (metadata / "doc_log.jsonl").read_text().splitlines()
                   if line.strip()]
        void = [e for e in entries if e.get("kind") == "waiver_void"]
        self.assertEqual(1, len(void))
        self.assertEqual("empty.pdf", void[0]["file"])
        self.assertEqual("known placeholder", void[0]["reason"])
        self.assertEqual(run_full.WAIVER_CHANGED_WHY, void[0]["why"])
        # The file is not waiting for a person: the waiver covers it.
        self.assertNotIn("empty.pdf", [e.get("file") for e in entries
                                       if e.get("kind") == "needs_human"])

    def test_the_solutions_print_under_the_issues_not_below_the_table(self):
        """The user's words: issues first, then the recommended
        solutions. The plan used to print after the full table, so on a
        nineteen-file survey the offers sat below nineteen rows of
        evidence."""
        doc = self.survey()
        _, text, _ = self.run_cli(doc, [], answers=("no", "no", "no"))
        plan_at = text.index("Proposed actions for GEO_2024_LFS")
        self.assertLess(text.index("Doc check for GEO_2024_LFS:"), plan_at)
        self.assertLess(plan_at, text.index("questionnaire"),
                        "the plan must come before the detail panel")
        self.assertLess(plan_at, text.index("  file"),
                        "the plan must come before the table")

    def test_the_plan_is_written_as_json_for_the_agent(self):
        doc = self.survey()
        self.run_cli(doc, [], answers=("no", "no", "no"))
        blob = json.loads((self.tmp / "out" / "proposed_actions.json")
                          .read_text())
        self.assertEqual("GEO_2024_LFS", blob["survey"])
        self.assertEqual([1, 2], [a["n"] for a in blob["actions"]])
        self.assertEqual(["rename", "rename"],
                         [a["kind"] for a in blob["actions"]])
        for action in blob["actions"]:
            self.assertIn("sentence", action)
        # The screen JSON carries the same numbered list, so "note 4"
        # and "action 2" both mean what the person saw.
        screen = json.loads((self.tmp / "out" / "doc_check_screen.json")
                            .read_text())
        self.assertEqual(blob["actions"], screen["proposed_actions"])

    def test_a_clean_plan_still_writes_the_json_empty(self):
        # The agent must never read last week's offers about files that
        # have since moved: an empty plan writes an empty list.
        doc = self.survey()
        self.run_cli(doc, [], answers=("no", "yes", "yes"))
        blob = json.loads((self.tmp / "out" / "proposed_actions.json")
                          .read_text())
        self.assertEqual([], blob["actions"],
                         "the final re-read settled everything but "
                         "empty.pdf, which is held, not planned")

    def test_a_misplaced_readme_is_moved_on_its_own_yes(self):
        doc = self.survey()
        readme = "Where is this data from - ReadMe.txt"
        (doc / "Technical" / readme).rename(doc / readme)
        code, text, asked = self.run_cli(doc, [],
                                         answers=("no", "yes", "yes", "yes"))
        self.assertEqual(code, 0)
        self.assertEqual(4, len(asked))
        self.assertIn("Move Where is this data from - ReadMe.txt into "
                      "Doc/Technical", text)
        self.assertTrue((doc / "Technical" / readme).is_file())
        self.assertFalse((doc / readme).exists())
        # The final screen shows the settled answer, and the log holds
        # the move under the kind the renderer always knew how to say.
        self.assertIn("in Doc/Technical", text)
        entries = [json.loads(line) for line
                   in (self.tmp / "out" / "doc_log.jsonl")
                   .read_text().splitlines() if "kind" in line]
        self.assertIn("readme_moved", [e.get("kind") for e in entries])

    def test_a_collision_never_takes_the_readme_move_off_the_plan(self):
        """The regression from the first halted real survey: the batch
        was blocked by target_filename_exists, the renames correctly
        came off the plan, and the ReadMe move silently left with them,
        so the person was offered nothing but conversions while the
        screen said the ReadMe sat in the wrong place. Its move needs no
        judgment and no filing.

        CHANGED (2026-10-27, check audit): the test was
        test_a_halt_never_takes_the_readme_move_off_the_plan. A target name
        that exists no longer stops the batch: only its file waits. The
        ReadMe move stays on the plan beside the collision, and the
        renames of the other files are on it too. The owner: "checks flag,
        never block"."""
        dest = self.tmp / "GEO_2024_LFS_V01_M"
        shutil.copytree(_support.SURVEY_ROOT, dest)
        doc = dest / "Doc"
        readme = "Where is this data from - ReadMe.txt"
        (doc / "Technical" / readme).rename(doc / readme)
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc), "--responses", str(_support.RESPONSES),
                "--out", str(out), "--run-id", "SEAM", "--timestamp",
                "1970-01-01T00:00:00Z"]
        asked: list[str] = []

        def answer(prompt=""):
            asked.append(prompt)
            return "no" if "Spawn the doc-check agent" in prompt else "yes"

        buf = io.StringIO()
        with mock.patch("builtins.input", answer), redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        text = buf.getvalue()
        plan_text = text.split("Proposed actions", 1)[-1]
        self.assertIn("Move Where is this data from - ReadMe.txt", plan_text)
        self.assertTrue((doc / "Technical" / readme).is_file())
        self.assertNotIn("BLOCKED", text)

    def test_a_failed_action_is_said_in_red_and_the_agent_is_offered_again(self):
        """The user's words: if the action cannot be done, say so in a red
        line and offer the agent again. The disk stays untouched."""
        dest = self.tmp / "GEO_2024_LFS_V01_M"
        shutil.copytree(_support.SURVEY_ROOT, dest)
        doc = dest / "Doc"
        asked = []
        out = self.tmp / "out"
        argv = ["--doc-dir", str(doc), "--responses", str(_support.RESPONSES),
                "--out", str(out), "--run-id", "SEAM", "--timestamp",
                "1970-01-01T00:00:00Z"]

        # CHANGED (2026-10-27, check audit): the script was three answers
        # (no, yes, no). The batch no longer stops for the collision, so the
        # plan holds more actions. Each agent offer gets no, and each action
        # gets yes. The assertions about the failure are as before.
        def answer(prompt=""):
            asked.append(prompt)
            return "no" if "Spawn the doc-check agent" in prompt else "yes"

        def broken(plan, doc_dir, log=None):
            return {"converted": [], "archived": [],
                    "failed": [(step["file"], "the disk said no")
                               for step in plan]}

        buf = io.StringIO()
        with mock.patch("builtins.input", answer), \
                mock.patch.object(doc_check, "execute_plan", broken), \
                redirect_stdout(buf):
            code = run_full.main(argv)
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("action cannot be done: the disk said no", text)
        self.assertIn("Do this? (y/n)", asked[1])
        self.assertIn("Spawn the doc-check agent? (y/n)", asked[2])
        self.assertFalse((doc / "Archive").exists(), "the failure moved a file")

    def test_the_screen_runs_before_anything_moves(self):
        # The seam is called with the finished read path and before filing, so
        # a person always decides on a folder nothing has touched.
        doc = self.survey()
        seen: list[list[str]] = []

        def decide(result):
            seen.append(sorted(p.name for p in doc.iterdir()))
            return True

        contracts = self.contracts
        bundle = run_full.run_full(doc, _support.CLEAN_RESPONSES, contracts, "SEAM",
                                   "1970-01-01T00:00:00Z", live=False, decide_live=decide)
        self.assertEqual(len(seen), 1)
        self.assertIn("GEO_2024_LFS_annual_report.pdf", seen[0])
        self.assertEqual(bundle["filing"].mode, "live")
        self.assertTrue((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file())

    def test_without_the_seam_nothing_changes(self):
        doc = self.survey()
        bundle = run_full.run_full(doc, _support.CLEAN_RESPONSES, self.contracts, "SEAM",
                                   "1970-01-01T00:00:00Z", live=False)
        self.assertEqual(bundle["filing"].mode, "dry_run")
        self.assertTrue((doc / "GEO_2024_LFS_annual_report.pdf").is_file())


@unittest.skipUnless(HAVE_RICH, "rich is needed for the terminal rendering")
class TestRendering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts, cls.result = read_path(_support.DOC_DIR, _support.RESPONSES)

    def tearDown(self):
        ui.force_plain()

    def test_one_file_is_one_line_at_every_width(self):
        for width in (120, 100, 80, 60):
            with self.subTest(width=width):
                text, stray = rich_text(self.result, self.contracts, _support.DOC_DIR, width)
                self.assertEqual(stray, "", "a block bypassed the ui layer")
                self.assertTrue(all(len(ln) <= width for ln in text.splitlines()),
                                f"a line is wider than {width}")
                body = table_body(text)
                self.assertEqual(len(body), len(self.result.rows))

    def test_every_block_goes_through_the_ui_layer(self):
        # Plain mode must carry the same words, so nothing may print with a
        # bare print().
        _, stray = rich_text(self.result, self.contracts, _support.DOC_DIR, 100)
        self.assertEqual(stray, "")

    def test_the_notes_are_numbered_once_across_the_whole_screen(self):
        text, _ = rich_text(self.result, self.contracts, _support.DOC_DIR, 100)
        marks = [ln.split("]")[0].split("[")[-1] for ln in text.splitlines()
                 if ln.strip().startswith("[")]
        numbers = [int(m) for m in marks if m.isdigit()]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))

    def test_a_cut_name_is_carried_in_full_by_its_note(self):
        text, _ = rich_text(self.result, self.contracts, _support.DOC_DIR, 80)
        self.assertIn("…", text)
        self.assertIn("report_with_questionnaire_inside.pdf", text)

    def test_plain_and_rich_say_the_same_words(self):
        rich_out, _ = rich_text(self.result, self.contracts, _support.DOC_DIR, 200)
        _, plain_out = plain(self.result, self.contracts, _support.DOC_DIR)
        for row_dict in self.result.rows:
            name = row_dict["original_filename"]
            self.assertIn(name, rich_out, name)
            self.assertIn(name, plain_out, name)


class TestTheRenameTable(unittest.TestCase):
    """The proposed renames, one row per file, under the file table.

    Three columns: the name now, the name proposed, and the letter of the
    set that wants the same name. The letter is empty on almost every run,
    which is the point of having it.
    """

    def row(self, name, proposed, dest="Technical"):
        return {"original_filename": name, "proposed_filename": proposed,
                "destination": dest}

    def table(self, rows, actions=None):
        actions = actions or {r["original_filename"]: "AF" for r in rows}
        return doc_check.rename_table(rows, actions)

    # -- the letters ------------------------------------------------------

    def test_two_files_wanting_one_name_share_a_letter(self) -> None:
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf"),
                self.row("b.pdf", "GEO_AR-Main.pdf")]
        self.assertEqual(["A", "A"], [flag for _, _, flag in self.table(rows)])

    def test_a_second_set_gets_the_next_letter(self) -> None:
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf"),
                self.row("b.pdf", "GEO_AR-Main.pdf"),
                self.row("c.pdf", "GEO_QR-Main.pdf"),
                self.row("d.pdf", "GEO_QR-Main.pdf")]
        self.assertEqual(["A", "A", "B", "B"],
                         [flag for _, _, flag in self.table(rows)])

    def test_a_name_nobody_else_wants_has_no_letter(self) -> None:
        """The other direction. A column that is always filled says
        nothing."""
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf"),
                self.row("b.pdf", "GEO_QR-Main.pdf")]
        self.assertEqual(["", ""], [flag for _, _, flag in self.table(rows)])

    def test_three_files_on_one_name_are_all_one_set(self) -> None:
        rows = [self.row(f"{n}.pdf", "GEO_AR-Main.pdf") for n in "abc"]
        self.assertEqual(["A", "A", "A"],
                         [flag for _, _, flag in self.table(rows)])

    def test_one_name_in_two_folders_is_not_a_collision(self) -> None:
        """Filing is by folder, so the same name in Technical and in
        Questionnaires would not overwrite anything."""
        rows = [self.row("a.pdf", "GEO_X.pdf", dest="Technical"),
                self.row("b.pdf", "GEO_X.pdf", dest="Questionnaires")]
        self.assertEqual(["", ""], [flag for _, _, flag in self.table(rows)])

    # -- what is in the table ---------------------------------------------

    def test_a_file_with_no_proposal_is_not_a_rename(self) -> None:
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf"),
                self.row("notes.txt", None)]
        self.assertEqual(["a.pdf"], [now for now, _, _ in self.table(rows)])

    def test_a_file_left_for_a_person_is_not_a_rename(self) -> None:
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf"),
                self.row("b.pdf", "GEO_QR-Main.pdf")]
        actions = {"a.pdf": "AF", "b.pdf": "HR"}
        self.assertEqual(["a.pdf"],
                         [now for now, _, _ in self.table(rows, actions)])

    def test_a_blocked_file_is_still_listed(self) -> None:
        """A collision blocks the batch, so a colliding row is never an
        auto-file row. Listing only auto-file rows would leave the letters
        out of exactly the runs they exist for."""
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf"),
                self.row("b.pdf", "GEO_AR-Main.pdf")]
        actions = {"a.pdf": "BL", "b.pdf": "BL"}
        self.assertEqual(2, len(self.table(rows, actions)))

    def test_the_proposed_name_carries_no_folder(self) -> None:
        """The folder is the dest column of the table above. Repeating it
        doubled the width of the widest column in the run."""
        rows = [self.row("a.pdf", "GEO_AR-Main.pdf")]
        self.assertEqual("GEO_AR-Main.pdf", self.table(rows)[0][1])


class TestWordAsAConverter(unittest.TestCase):
    """Microsoft Word as the .doc converter on Windows.

    The bank laptops this pipeline targets have neither textutil nor
    LibreOffice, and on the first real Windows run both proposed
    conversions failed with "no converter installed" while Word sat
    right there. Word is driven through cscript and VBScript, because
    the second real Windows run proved PowerShell COM dies on those
    laptops: they run PowerShell in Constrained Language Mode, where
    New-Object -ComObject fails with "Only core types are supported in
    this language mode". The Windows Script Host is a different engine
    that policy does not constrain. PowerShell stays as the fallback
    for a machine without cscript. None of that can RUN on this
    development machine, so these tests pin the contract instead: what
    is detected, what command is built, and how its quoting holds.
    """

    @staticmethod
    def which_with(**named):
        def which(name):
            return named.get(name)
        return which

    def test_cscript_wins_so_language_mode_cannot_block_word(self):
        """The regression this pins: with both engines present, the
        command must not touch PowerShell at all."""
        with mock.patch.object(doc_check.shutil, "which", self.which_with(
                cscript=r"C:\Windows\System32\cscript.exe",
                powershell=r"C:\Windows\System32\powershell.exe")), \
                mock.patch.object(doc_check, "_cscript_usable",
                                  lambda exe: True), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: True):
            found = doc_check.find_converter()
        self.assertEqual("office_script", found[0])
        self.assertIn("cscript", found[1])
        self.assertNotIn("powershell", found[1])

    def test_word_falls_back_to_powershell_without_cscript(self):
        with mock.patch.object(doc_check.shutil, "which", self.which_with(
                powershell=r"C:\Windows\System32\powershell.exe")), \
                mock.patch.object(doc_check, "_powershell_usable",
                                  lambda exe: True), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: True):
            found = doc_check.find_converter()
        self.assertEqual("word_powershell", found[0])
        self.assertIn("powershell", found[1])

    def test_a_policy_blocked_machine_gets_no_shell_route_at_all(self):
        """The bank laptop, exactly: Office installed, cscript on PATH
        but killed by the application control policy, PowerShell in
        Constrained Language Mode, no pywin32. The plan must offer
        NOTHING rather than sell a yes every policy will refuse."""
        with mock.patch.object(doc_check.shutil, "which", self.which_with(
                cscript=r"C:\Windows\System32\cscript.exe",
                powershell=r"C:\Windows\System32\powershell.exe")), \
                mock.patch.object(doc_check, "_cscript_usable",
                                  lambda exe: False), \
                mock.patch.object(doc_check, "_powershell_usable",
                                  lambda exe: False), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: True):
            self.assertIsNone(doc_check.find_converter())

    def test_the_probes_run_once_and_remember_the_answer(self):
        """converter_for runs per file per screen; the probe must not
        spawn a process every time."""
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            return mock.Mock(returncode=1, stdout="", stderr="blocked")

        doc_check._ROUTE_PROBES.pop("cscript", None)
        try:
            with mock.patch.object(doc_check.subprocess, "run", fake_run):
                first = doc_check._cscript_usable("cscript.exe")
                second = doc_check._cscript_usable("cscript.exe")
        finally:
            doc_check._ROUTE_PROBES.pop("cscript", None)
        self.assertFalse(first)
        self.assertFalse(second)
        self.assertEqual(1, len(calls), "the verdict must be cached")


    def test_powershell_never_offers_excel_or_powerpoint(self):
        """The PS fallback speaks the Word family only: a .xls or .ppt
        on a cscript-less, pywin32-less machine gets no converter, and
        so is never offered, rather than offered and failed."""
        with mock.patch.object(doc_check.shutil, "which", self.which_with(
                powershell=r"C:\Windows\System32\powershell.exe")), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: True):
            self.assertIsNone(doc_check.converter_for(".xls"))
            self.assertIsNone(doc_check.converter_for(".ppt"))

    def test_no_word_and_no_office_tools_is_honestly_none(self):
        with mock.patch.object(doc_check.shutil, "which", lambda name: None), \
                mock.patch.object(doc_check, "_word_installed",
                                  lambda: False):
            self.assertIsNone(doc_check.find_converter())

    def test_word_detection_is_false_off_windows_not_an_error(self):
        """winreg does not exist here, and that must read as "no Word",
        never as a crash."""
        self.assertFalse(doc_check._word_installed())

    def test_the_word_command_opens_read_only_and_saves_as_docx(self):
        cmd = doc_check._word_command(
            "powershell.exe", Path(r"C:\Doc\Industry_code.doc"),
            Path(r"C:\Temp\Industry_code.docx"))
        script = cmd[-1]
        self.assertIn("-NonInteractive", cmd)
        self.assertIn("$false,$true)", script,
                      "the original must be opened read-only")
        self.assertIn("SaveAs2", script)
        self.assertIn(",16)", script, "16 is wdFormatDocumentDefault, .docx")
        self.assertIn("$w.Quit()", script)
        self.assertIn("$w.AutomationSecurity=3", script,
                      "the fallback needs the same macro guard")

    def test_a_path_with_a_quote_cannot_break_out_of_the_string(self):
        """Bank paths carry spaces and sometimes apostrophes. A single
        quote ends a PowerShell string, so an unescaped one would hand
        path text to the shell as code."""
        cmd = doc_check._word_command(
            "powershell.exe", Path("C:/GLD - Angelo's files/a.doc"),
            Path("C:/Temp/a.docx"))
        self.assertIn("Angelo''s", cmd[-1])
        self.assertNotIn("Angelo's", cmd[-1])

    def test_the_vbs_opens_read_only_saves_docx_and_fails_loudly(self):
        script = doc_check._office_vbs(Path(r"C:\Doc\Industry_code.doc"),
                                       Path(r"C:\Temp\Industry_code.docx"))
        self.assertIn('CreateObject("Word.Application")', script)
        self.assertIn('", False, True)', script,
                      "the original must be opened read-only")
        self.assertIn("w.AutomationSecurity = 3", script,
                      "document macros must be force-disabled: these files "
                      "come from outside, and a conversion must never run "
                      "what a document carries")
        self.assertIn('d.SaveAs2 "C:\\Temp\\Industry_code.docx", 12', script,
                      "12 is wdFormatXMLDocument: ALWAYS .docx, never the "
                      "machine's configured default format")
        self.assertIn("w.Quit", script)
        self.assertIn("WScript.Quit 1", script,
                      "every failure must exit nonzero with its reason")
        self.assertNotIn("New-Object", script,
                         "nothing here may depend on PowerShell")

    def test_the_vbs_speaks_excel_and_powerpoint_too(self):
        script = doc_check._office_vbs(Path(r"C:\Doc\book.xls"),
                                       Path(r"C:\Temp\book.xlsx"))
        self.assertIn('CreateObject("Excel.Application")', script)
        self.assertIn('d.SaveAs "C:\\Temp\\book.xlsx", 51', script,
                      "51 is xlOpenXMLWorkbook, .xlsx")
        self.assertIn("w.AutomationSecurity = 3", script)
        self.assertIn('Workbooks.Open("C:\\Doc\\book.xls", 0, True)',
                      script, "read-only, and links never update")
        script = doc_check._office_vbs(Path(r"C:\Doc\deck.ppt"),
                                       Path(r"C:\Temp\deck.pdf"))
        self.assertIn('CreateObject("PowerPoint.Application")', script)
        self.assertIn('d.SaveAs "C:\\Temp\\deck.pdf", 32', script,
                      "32 is ppSaveAsPDF: the pipeline reads PDFs, "
                      "not .pptx")
        self.assertIn('Presentations.Open("C:\\Doc\\deck.ppt", -1, 0, 0)',
                      script, "read-only, and no window")
        self.assertNotIn("w.Visible", script,
                         "PowerPoint raises on Visible=False")

    def test_convert_one_writes_the_vbs_and_accepts_the_output(self):
        """The cscript branch end to end with a fake cscript: the staged
        file appearing where SaveAs2 was pointed is what success is."""
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "Industry_code.doc"
            source.write_bytes(b"old word bytes")
            target = Path(tmp) / "Industry_code.docx"

            def fake_run(cmd, capture_output, text, timeout):
                self.assertIn("cscript", Path(cmd[0]).name)
                self.assertEqual("//NoLogo", cmd[1])
                raw = Path(cmd[2]).read_bytes()
                # The Script Host reads a BOM-less file through the ANSI
                # code page, so a Thai file name or a non-ASCII Windows
                # user name in the temp path would mis-decode. UTF-16
                # with its BOM is the one encoding WSH always honors.
                self.assertTrue(raw.startswith(b"\xff\xfe"),
                                "the VBS must carry the UTF-16 LE BOM")
                script = raw.decode("utf-16")
                line = [l for l in script.splitlines()
                        if l.startswith("d.SaveAs2")][0]
                staged = line.split('"')[1]
                Path(staged).write_bytes(b"docx bytes")
                return mock.Mock(returncode=0, stdout="", stderr="")

            with mock.patch.object(doc_check.subprocess, "run", fake_run):
                problem = doc_check.convert_one(
                    source, target,
                    ("office_script", r"C:\Windows\System32\cscript.exe"))
            self.assertEqual("", problem)
            self.assertEqual(b"docx bytes", target.read_bytes())
            self.assertEqual(b"old word bytes", source.read_bytes(),
                             "the original must never be touched")

    def test_convert_one_accepts_words_output_as_success(self):
        """The word branch, end to end with a fake PowerShell: the staged
        file appearing where SaveAs2 was pointed is what success is."""
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "Industry_code.doc"
            source.write_bytes(b"old word bytes")
            target = Path(tmp) / "Industry_code.docx"

            def fake_run(cmd, capture_output, text, timeout):
                script = cmd[-1]
                staged = script.split("SaveAs2('")[1].split("'")[0]
                Path(staged.replace("''", "'")).write_bytes(b"docx bytes")
                return mock.Mock(returncode=0, stdout="", stderr="")

            with mock.patch.object(doc_check.subprocess, "run", fake_run):
                problem = doc_check.convert_one(
                    source, target, ("word_powershell", "powershell.exe"))
            self.assertEqual("", problem)
            self.assertEqual(b"docx bytes", target.read_bytes())
            self.assertEqual(b"old word bytes", source.read_bytes(),
                             "the original must never be touched")


class TestThePythonOfficeTool(unittest.TestCase):
    """office_convert.py: open the file in the Office app that owns it,
    save the modern copy, close. The first choice on Windows because it
    needs no shell, so no shell policy (Constrained Language Mode, a
    disabled Script Host) can touch it. Office itself cannot run here,
    so a fake win32com pins the exact call sequence per application."""

    class Recorder:
        """One COM app fake: records every property set and call."""

        def __init__(self, log, fail_save=False):
            object.__setattr__(self, "log", log)
            object.__setattr__(self, "fail_save", fail_save)
            object.__setattr__(self, "Documents", self)
            object.__setattr__(self, "Workbooks", self)
            object.__setattr__(self, "Presentations", self)

        def __setattr__(self, name, value):
            self.log.append((name, value))
            object.__setattr__(self, name, value)

        def Open(self, path, *args):
            self.log.append(("Open", path, *args))
            return self

        def SaveAs2(self, path, fmt):
            self.log.append(("SaveAs2", path, fmt))
            self._save(path)

        def SaveAs(self, path, fmt):
            self.log.append(("SaveAs", path, fmt))
            self._save(path)

        def _save(self, path):
            if self.fail_save:
                raise RuntimeError("disk full")
            Path(path).write_bytes(b"modern bytes")

        def Close(self, *args):
            self.log.append(("Close", *args))

        def Quit(self):
            self.log.append(("Quit",))

    def run_convert(self, source, target, fail_save=False):
        import types  # noqa: PLC0415

        import office_convert  # noqa: PLC0415

        log: list = []
        client = types.SimpleNamespace(
            DispatchEx=lambda name: (log.append(("DispatchEx", name)),
                                     self.Recorder(log, fail_save))[1])
        win32com = types.SimpleNamespace(client=client)
        with mock.patch.dict(sys.modules, {"win32com": win32com,
                                           "win32com.client": client}):
            problem = office_convert.convert(source, target)
        return problem, log

    def make(self, tmp, name):
        source = Path(tmp) / name
        source.write_bytes(b"legacy bytes")
        return source

    def test_word_sequence_is_secure_open_save_close_quit(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make(tmp, "a.doc")
            target = Path(tmp) / "a.docx"
            problem, log = self.run_convert(source, target)
        self.assertEqual("", problem)
        self.assertIn(("DispatchEx", "Word.Application"), log)
        names = [entry[0] for entry in log]
        self.assertLess(names.index("AutomationSecurity"),
                        names.index("Open"),
                        "macros are force-disabled BEFORE the open")
        self.assertIn(("AutomationSecurity", 3), log)
        self.assertIn(("Open", str(source), False, True), log,
                      "the original must be opened read-only")
        self.assertIn(("SaveAs2", str(target), 12), log,
                      "12 is wdFormatXMLDocument: ALWAYS .docx")
        self.assertIn(("Close", False), log)
        self.assertEqual(("Quit",), log[-1])

    def test_excel_opens_read_only_without_updating_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make(tmp, "book.xls")
            target = Path(tmp) / "book.xlsx"
            problem, log = self.run_convert(source, target)
        self.assertEqual("", problem)
        self.assertIn(("DispatchEx", "Excel.Application"), log)
        self.assertIn(("AutomationSecurity", 3), log)
        self.assertIn(("Open", str(source), 0, True), log,
                      "read-only, and external links never fetch")
        self.assertIn(("SaveAs", str(target), 51), log,
                      "51 is xlOpenXMLWorkbook, .xlsx")
        self.assertEqual(("Quit",), log[-1])

    def test_powerpoint_opens_windowless_and_saves_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make(tmp, "deck.ppt")
            target = Path(tmp) / "deck.pdf"
            problem, log = self.run_convert(source, target)
        self.assertEqual("", problem)
        self.assertIn(("DispatchEx", "PowerPoint.Application"), log)
        self.assertIn(("AutomationSecurity", 3), log)
        self.assertIn(("Open", str(source), -1, 0, 0), log,
                      "read-only, untitled off, and no window")
        self.assertIn(("SaveAs", str(target), 32), log,
                      "32 is ppSaveAsPDF: the pipeline reads PDFs, "
                      "not .pptx")
        self.assertNotIn(("Visible", False), log,
                         "PowerPoint raises on Visible=False")
        self.assertEqual(("Quit",), log[-1])

    def test_a_failure_still_quits_the_app_and_names_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make(tmp, "a.doc")
            target = Path(tmp) / "a.docx"
            problem, log = self.run_convert(source, target, fail_save=True)
        self.assertIn("disk full", problem)
        self.assertEqual(("Quit",), log[-1],
                         "a failed save must not leave the app behind")

    def test_without_pywin32_it_says_what_to_install(self):
        # Real on this machine: the import genuinely fails here.
        import office_convert  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            source = self.make(tmp, "a.doc")
            problem = office_convert.convert(source, Path(tmp) / "a.docx")
        self.assertIn("pip install pywin32", problem)

    def test_the_cli_refuses_an_existing_target(self):
        import office_convert  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            source = self.make(tmp, "a.doc")
            target = Path(tmp) / "a.docx"
            target.write_bytes(b"already here")
            code = office_convert.main([str(source), str(target)])
        self.assertEqual(1, code)

    def test_pywin32_makes_it_the_first_route_for_every_family(self):
        def find_spec(name, *args, **kwargs):
            return object() if name == "win32com" else None

        with mock.patch.object(doc_check.shutil, "which",
                               lambda name: None), \
                mock.patch("importlib.util.find_spec", find_spec), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: True):
            for suffix in (".doc", ".xls", ".ppt"):
                found = doc_check.converter_for(suffix)
                self.assertEqual("office_python", found[0], suffix)
                self.assertEqual(sys.executable, found[1])

    def test_a_missing_office_app_refuses_its_family_only(self):
        def find_spec(name, *args, **kwargs):
            return object() if name == "win32com" else None

        with mock.patch.object(doc_check.shutil, "which",
                               lambda name: None), \
                mock.patch("importlib.util.find_spec", find_spec), \
                mock.patch.object(doc_check, "_office_installed",
                                  lambda family: family != "excel"):
            self.assertIsNone(doc_check.converter_for(".xls"))
            self.assertEqual("office_python",
                             doc_check.converter_for(".ppt")[0])

    def test_convert_one_calls_the_tool_as_a_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "book.xls"
            source.write_bytes(b"old excel bytes")
            target = Path(tmp) / "book.xlsx"

            def fake_run(cmd, capture_output, text, timeout):
                self.assertEqual(sys.executable, cmd[0])
                self.assertTrue(cmd[1].endswith("office_convert.py"))
                self.assertEqual(str(source.resolve()), cmd[2])
                Path(cmd[3]).write_bytes(b"xlsx bytes")
                return mock.Mock(returncode=0, stdout="", stderr="")

            with mock.patch.object(doc_check.subprocess, "run", fake_run):
                problem = doc_check.convert_one(
                    source, target, ("office_python", sys.executable))
            self.assertEqual("", problem)
            self.assertEqual(b"xlsx bytes", target.read_bytes())
            self.assertEqual(b"old excel bytes", source.read_bytes())


class TestThePlanNeverOffersWhatCannotHappen(unittest.TestCase):
    """The action plan proposed two .doc conversions on a machine with no
    converter at all; the person paid a yes and both steps failed without
    a word on screen. Everything refusable is refused before it is asked.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.doc = Path(self._tmp.name) / "Doc"
        self.doc.mkdir()
        (self.doc / "Industry_code.doc").write_bytes(b"a .doc nobody can read")

    def test_no_converter_means_no_convert_step_in_the_plan(self):
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: None):
            plan = doc_check.action_plan([], {}, self.doc)
        self.assertEqual([], [s for s in plan if s["kind"] == "convert"])

    def test_with_a_converter_the_step_is_offered(self):
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: ("office_script", "cscript")):
            plan = doc_check.action_plan([], {}, self.doc)
        kinds = [s["kind"] for s in plan]
        self.assertIn("convert", kinds)

    def test_the_converter_is_judged_per_format_not_globally(self):
        """A machine with Word but no Excel offers the .doc and holds the
        garbage .xls, instead of all or nothing."""
        (self.doc / "book.xls").write_bytes(b"not really a spreadsheet")

        def per_format(suffix):
            if suffix.lower() in (".doc", ".rtf", ".odt"):
                return ("office_script", "cscript")
            return None

        with mock.patch.object(doc_check, "converter_for", per_format):
            plan = doc_check.action_plan([], {}, self.doc)
        offered = [s["file"] for s in plan if s["kind"] == "convert"]
        self.assertEqual(["Industry_code.doc"], offered)

    def test_a_confirmed_conversion_that_fails_is_logged(self):
        """The data side logs every refusal, because "why was this one
        never converted" is the question that comes up months later. A
        CONFIRMED action that failed deserves the same memory."""
        recorded = []

        class Log:
            def record(self, kind, **fields):
                recorded.append((kind, fields))

        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: None):
            outcome = doc_check.execute_plan(
                [{"kind": "convert", "file": "Industry_code.doc",
                  "target": "Industry_code.docx"}], self.doc, Log())
        self.assertEqual(
            [("Industry_code.doc", "no converter installed for .doc")],
            outcome["failed"])
        kinds = [k for k, _ in recorded]
        self.assertIn("not_converted", kinds)
        _, fields = recorded[kinds.index("not_converted")]
        self.assertEqual("failed", fields.get("outcome"))
        self.assertIn("no converter", fields.get("why", ""))


class TestWaivedFindings(unittest.TestCase):
    """WA: a person looked at an HR finding and set it aside, with a
    reason. The waiver is written by the agent's waive tool and read back
    by the screen, so this test writes through the REAL tool: the two
    sides cannot drift apart in format or in the sha-binding rule.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "GEO_2024_LFS_V01_M"
        self.doc = self.root / "Doc"
        self.doc.mkdir(parents=True)
        self.metadata = Path(self._tmp.name) / "metadata"
        self.metadata.mkdir()
        self.file = self.doc / "questionnaire_reused.pdf"
        self.file.write_bytes(b"%PDF-1.4 the reused questionnaire")

    def waive(self, reason="fine because the questionnaire is reused"):
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                               / "readiness"))
        import survey_tools  # noqa: PLC0415

        tools = survey_tools.SurveyTools(self.root, metadata_dir=self.metadata)
        out = tools.waive("Doc/questionnaire_reused.pdf", reason,
                          confirm=lambda prompt: "y")
        assert "recorded" in out or "waiver" in out.lower(), out
        return self.metadata / "waivers.json"

    def row(self):
        return {"original_filename": "questionnaire_reused.pdf",
                "recommended_action": "needs_human",
                "blocking_conditions": "", "proposed_filename": ""}

    def test_a_changed_file_voids_the_waiver_and_says_so(self):
        """Both halves. CHANGED (2026-10-27, check audit): the waiver
        stopped applying (load_waivers dropped it). It still applies now,
        and the change is named (voided_waivers returns it), so the screen
        and the verdict can flag it. The owner's rule of 2026-10-17: a
        record follows its file, with a flag."""
        path = self.waive()
        self.file.write_bytes(b"%PDF-1.4 corrected content")
        self.assertIn("questionnaire_reused.pdf",
                      doc_check.load_waivers(path, self.doc))
        voided = doc_check.voided_waivers(path, self.doc)
        self.assertIn("questionnaire_reused.pdf", voided)
        self.assertIn("questionnaire is reused",
                      voided["questionnaire_reused.pdf"])

    def test_a_gone_file_does_not_void_its_waiver(self):
        """Filing and archiving remove files legitimately. Calling a
        settled file's waiver dead would flag the pipeline's own work."""
        path = self.waive()
        self.file.unlink()
        self.assertEqual({}, doc_check.voided_waivers(path, self.doc))

    def test_the_screen_explains_a_voided_waiver(self):
        path = self.waive()
        self.file.write_bytes(b"%PDF-1.4 corrected content")
        ui.force_plain()
        buf = io.StringIO()
        with redirect_stdout(buf):
            doc_check.terminal_report(manifest(), [], summary(),
                                      load_contracts_for_tests(),
                                      self.doc, None, waivers_path=path)
        text = buf.getvalue()
        # CHANGED (2026-10-27, check audit): the line said that the waiver
        # is void. The waiver still counts, and the line is its flag.
        self.assertIn("questionnaire_reused.pdf changed after your waiver. "
                      "The waiver still counts.", text)
        self.assertIn("questionnaire is reused", text)

    def test_a_waiver_written_by_the_agent_reads_back_as_wa(self):
        path = self.waive()
        waivers = doc_check.load_waivers(path, self.doc)
        self.assertIn("questionnaire_reused.pdf", waivers)
        self.assertIn("questionnaire is reused",
                      waivers["questionnaire_reused.pdf"])
        self.assertEqual("WA", doc_check.row_action(
            self.row(), load_contracts_for_tests(), waivers))

    def test_a_changed_file_keeps_its_waiver(self):
        """CHANGED (2026-10-27, check audit). The test was
        test_a_changed_file_voids_its_waiver: a corrected file lost its
        waiver, and the row went back to HR. The waiver still counts now
        (WA), and voided_waivers names the file for the flag. The owner's
        rule of 2026-10-17: a record follows its file, with a flag."""
        path = self.waive()
        self.file.write_bytes(b"%PDF-1.4 completely different content")
        waivers = doc_check.load_waivers(path, self.doc)
        self.assertIn("questionnaire_reused.pdf", waivers)
        self.assertEqual("WA", doc_check.row_action(
            self.row(), load_contracts_for_tests(), waivers))
        self.assertIn("questionnaire_reused.pdf",
                      doc_check.voided_waivers(path, self.doc))

    def test_a_waiver_never_downgrades_a_block(self):
        """A person can set aside a finding that was theirs to decide,
        and cannot wave away a contract-level block. CHANGED (2026-10-27,
        check audit): the block was duplicate_proposed_filename, which
        holds only its file now. readme_would_be_renamed still blocks."""
        path = self.waive()
        waivers = doc_check.load_waivers(path, self.doc)
        blocked = dict(self.row(),
                       blocking_conditions="readme_would_be_renamed")
        self.assertEqual("BL", doc_check.row_action(
            blocked, load_contracts_for_tests(), waivers))

    def test_no_waivers_file_means_no_waivers_and_no_error(self):
        self.assertEqual({}, doc_check.load_waivers(
            self.metadata / "waivers.json", self.doc))
        self.assertEqual({}, doc_check.load_waivers(None, self.doc))

    def test_a_waived_file_is_never_offered_a_rename(self):
        """A plain waived file stays where the person left it. The one
        exception is a waiver-cleared row: the waiver covers every
        finding that froze it, so it shows WA and still gets its
        rename step (proposal F3, amendment 4)."""
        path = self.waive()
        waivers = doc_check.load_waivers(path, self.doc)
        rows = [dict(self.row(), proposed_filename="GEO_2024_LFS_Q-Main.pdf",
                     destination="Questionnaires")]
        actions = doc_check.actions_of(rows, load_contracts_for_tests(),
                                       waivers)
        self.assertEqual({"questionnaire_reused.pdf": "WA"}, actions)
        self.assertEqual([], doc_check.rename_table(rows, actions))

        cleared = [dict(rows[0], recommended_action="auto_file",
                        waiver_cleared=True)]
        actions = doc_check.actions_of(cleared, load_contracts_for_tests(),
                                       waivers)
        self.assertEqual({"questionnaire_reused.pdf": "WA"}, actions)
        self.assertEqual(
            [("questionnaire_reused.pdf", "GEO_2024_LFS_Q-Main.pdf", "")],
            doc_check.rename_table(cleared, actions))


def load_contracts_for_tests():
    return contracts_mod.load_contracts()


class TestTheScreenWritesItselfDown(unittest.TestCase):
    """doc_check_screen.json, the screen as the person saw it.

    The note numbers on the screen exist nowhere else. A person says
    "note 4" to the agent, the agent reads review_table.csv, which has no
    note 4, and answers about the wrong file while sounding sure.
    """

    @classmethod
    def setUpClass(cls) -> None:
        _support.ensure_fixtures()
        cls.tmp = tempfile.mkdtemp()
        cls.out = Path(cls.tmp) / "out"
        import run_full  # noqa: PLC0415

        with contextlib.redirect_stdout(io.StringIO()):
            bundle = run_full.run_full(
                _support.DOC_DIR, _support.RESPONSES, contracts_mod.load_contracts(),
                "SCREEN", "1970-01-01T00:00:00Z", live=False,
                decide_live=lambda result: run_full.screen_and_ask(
                    result, contracts_mod.load_contracts(), _support.DOC_DIR, ask=False,
                    out_dir=cls.out),
            )
        cls.bundle = bundle
        cls.screen = json.loads(
            (cls.out / doc_check.SCREEN_FILENAME).read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_file_is_written_beside_the_other_reports(self) -> None:
        self.assertTrue((self.out / doc_check.SCREEN_FILENAME).is_file())

    def test_every_numbered_row_resolves_to_a_note(self) -> None:
        """The property the file exists for: "note N" always answers."""
        for row in self.screen["rows"]:
            if row["note"] is not None:
                self.assertIn(str(row["note"]), self.screen["notes"], row)
                self.assertIn(row["file"], self.screen["notes"][str(row["note"])])

    def test_the_numbers_are_one_sequence_with_no_gaps(self) -> None:
        numbers = sorted(int(k) for k in self.screen["notes"])
        self.assertEqual(list(range(1, len(numbers) + 1)), numbers)

    def test_the_state_matches_what_the_run_decided(self) -> None:
        self.assertEqual(self.bundle["state"], self.screen["state"])

    def test_the_renames_carry_the_duplicate_set_letters(self) -> None:
        flagged = [r for r in self.screen["renames"] if r["duplicate_set"]]
        self.assertTrue(flagged, "the fixture holds a duplicate pair")
        letters = {r["duplicate_set"] for r in flagged}
        self.assertEqual({"A"}, letters)

    def test_the_agent_is_told_where_the_numbers_live(self) -> None:
        readiness = Path(doc_check.__file__).resolve().parents[1] / "readiness"
        sys.path.insert(0, str(readiness))
        import readiness_chat  # noqa: PLC0415

        self.assertIn(doc_check.SCREEN_FILENAME, readiness_chat.DOC_REPORTS)
        self.assertIn(doc_check.SCREEN_FILENAME, readiness_chat.SYSTEM)

    def test_no_save_folder_means_no_file_and_no_error(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            doc_check.terminal_report(
                self.bundle["result"].manifest, self.bundle["result"].rows,
                self.bundle["result"].summary, contracts_mod.load_contracts(),
                _support.DOC_DIR)


class TestHistoryAnswer(unittest.TestCase):
    """The history line on the screen.

    The rule these tests hold: what an earlier run did is CONTEXT for the
    reader. It never silences a finding that is still true today.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        sys.path.insert(0, str(Path(doc_check.__file__).resolve().parents[1]
                              / "readiness"))
        import runlog  # noqa: PLC0415

        self.runlog = runlog

    def log(self, run_id: str = "r1"):
        return self.runlog.RunLog(self.tmp, "doc", "GEO_2024_LFS", run_id=run_id)

    def answer(self, rows=()):
        history = self.runlog.History(self.tmp, "doc")
        return doc_check.history_answer(history, list(rows), self.tmp / "survey")

    def test_no_log_says_first_run(self) -> None:
        self.assertEqual("first run for this survey", self.answer().text)
        self.assertEqual("", self.answer().note)

    def test_it_reports_how_many_runs_came_before(self) -> None:
        self.log("r1").record("run", check="Doc check")
        self.log("r2").record("run", check="Doc check")
        self.assertEqual("2 earlier run(s)", self.answer().text)

    def test_a_file_still_waiting_is_named_with_its_run_count(self) -> None:
        for run in ("r1", "r2"):
            self.log(run).record("needs_human", outcome="skipped",
                                 file="empty.pdf", why="file_unreadable")
        rows = [{"original_filename": "empty.pdf",
                 "recommended_action": "needs_human"}]
        note = self.answer(rows).note
        self.assertIn("empty.pdf, 3 runs now", note)

    def test_a_file_seen_for_the_first_time_is_not_called_stale(self) -> None:
        self.log().record("run", check="Doc check")
        rows = [{"original_filename": "fresh.pdf",
                 "recommended_action": "needs_human"}]
        self.assertNotIn("Still waiting", self.answer(rows).note)

    def test_a_declined_action_is_said_out_loud(self) -> None:
        self.log().record("consent", actor="person", outcome="declined",
                          answer="no", question="rename a.pdf to b.pdf")
        self.assertIn("declined 1 action on the last run", self.answer().note)

    def test_several_declines_are_counted(self) -> None:
        log = self.log()
        log.record("consent", actor="person", outcome="declined",
                   answer="no", question="rename a.pdf to b.pdf")
        log.record("consent", actor="person", outcome="declined",
                   answer="no", question="archive c.pdf")
        self.assertIn("declined 2 actions on the last run", self.answer().note)

    def test_only_the_latest_run_is_counted(self) -> None:
        first = self.log("r1")
        first.record("consent", actor="person", outcome="declined",
                     answer="no", question="rename a.pdf to b.pdf")
        first.record("run", check="Doc check")
        second = self.log("r2")
        second.record("run", check="Doc check")
        self.assertNotIn("declined", self.answer().note)

    def test_an_approved_action_is_not_mentioned(self) -> None:
        self.log().record("consent", actor="person", answer="yes",
                          question="rename a.pdf to b.pdf")
        self.assertNotIn("declined", self.answer().note)

    def test_a_filing_the_disk_lost_is_a_finding_not_a_footnote(self) -> None:
        self.log().record("filed", **{"from": "a.pdf",
                                      "to": "Doc/Technical/gone.pdf"})
        answer = self.answer()
        self.assertIn("Doc/Technical/gone.pdf", answer.note)
        self.assertIn("the disk is right", answer.note)
        self.assertEqual("yellow", answer.style)

    def test_a_log_that_agrees_with_the_disk_is_quiet(self) -> None:
        target = self.tmp / "survey" / "Doc" / "Technical" / "there.pdf"
        target.parent.mkdir(parents=True)
        target.write_text("x")
        self.log().record("filed", **{"from": "a.pdf",
                                      "to": "Doc/Technical/there.pdf"})
        answer = self.answer()
        self.assertEqual("", answer.note)
        self.assertEqual("dim", answer.style)

    def test_the_history_never_changes_what_the_screen_flags(self) -> None:
        """A file left for a person on five earlier runs is still HR
        today. Age is context, never permission to go quiet."""
        for run in ("r1", "r2", "r3", "r4", "r5"):
            self.log(run).record("needs_human", outcome="skipped",
                                 file="empty.pdf", why="file_unreadable")
        rows = [{"original_filename": "empty.pdf",
                 "recommended_action": "needs_human"}]
        self.assertEqual("needs_human", rows[0]["recommended_action"])
        self.assertIn("Still waiting", self.answer(rows).note)

    def test_a_broken_history_object_never_reaches_the_screen(self) -> None:
        self.assertEqual("first run for this survey",
                         doc_check.history_answer(None, [], self.tmp).text)


if __name__ == "__main__":
    unittest.main()

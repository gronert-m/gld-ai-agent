#!/usr/bin/env python3
"""The three interactive-flow contracts.

  * An unfiled copy of an already-FILED file gets an archive proposal,
    and the filed copy is always the keep. The stray ReadMe, a waived
    row, and a subfolder row never enter that pass.
  * The archive executor and the chat's action tool refuse any step
    whose names are not plain file names. A crafted JSON step cannot
    walk a move outside Doc.
  * The year conversation asks one question per mismatched file: waive
    (recorded, with the reason), agent (with the closing question), or
    leave (logged as a decline). Silence and a closed keyboard leave.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]
                       / "Codes" / "readiness"))

import doc_check
import run_full
from contracts import load_contracts, DEFAULT_CONTRACTS_DIR

EOF = object()


class FakeLog:
    def __init__(self):
        self.entries = []

    def record(self, kind, **fields):
        self.entries.append({"kind": kind, **fields})

    def of_kind(self, kind):
        return [e for e in self.entries if e["kind"] == kind]


def scripted(*answers):
    """A confirm() that plays the given answers, then refuses to be asked."""
    seq = list(answers)

    def confirm(prompt=""):
        if not seq:
            raise AssertionError(f"asked one question too many: {prompt!r}")
        nxt = seq.pop(0)
        if nxt is EOF:
            raise EOFError
        return nxt

    return confirm, seq


class FlowCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "THA_2003_LFS-Q1"
        self.doc = self.survey / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir(parents=True)
        self.meta = self.survey / "metadata"
        self.meta.mkdir()
        self.waivers = self.meta / "waivers.json"
        self.contracts = load_contracts(DEFAULT_CONTRACTS_DIR)
        self.log = FakeLog()

    def top(self, name, content=b"survey bytes"):
        path = self.doc / name
        path.write_bytes(content)
        return path

    def filed(self, sub, name, content=b"survey bytes"):
        path = self.doc / sub / name
        path.write_bytes(content)
        return path

    def row(self, name, *, sha=None, action="auto_file", codes=(),
            proposed=None, parent=None, evidence=""):
        parent = parent or self.doc
        return {
            "original_filename": name,
            "original_path": str(parent / name),
            "file_hash": sha,
            "recommended_action": action,
            "blocking_conditions": list(codes),
            "proposed_filename": proposed,
            "destination": "Questionnaires" if proposed else None,
            "evidence_summary": evidence,
        }

    def sha(self, path):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from vendored import sha256_file
        return sha256_file(path)


class TestFiledDuplicates(FlowCase):
    def test_a_copy_of_a_filed_file_gets_the_archive_offer(self):
        keep = self.filed("Questionnaires", "Q-LFS-2003.pdf")
        dup = self.top("questionnaire_final.pdf")
        rows = [self.row(dup.name, sha=self.sha(dup),
                         proposed="Q-LFS-2003.pdf",
                         codes=["target_filename_exists"],
                         action="needs_human")]
        plan = doc_check.action_plan(rows, {}, self.doc, self.contracts)
        steps = [s for s in plan if s["kind"] == "archive_duplicate"]
        self.assertEqual(1, len(steps))
        self.assertEqual("Questionnaires/Q-LFS-2003.pdf",
                         steps[0]["duplicate_of"])
        self.assertIn("the filed", steps[0]["sentence"])
        self.assertEqual([], [s for s in plan if s["kind"] == "rename"],
                         "a copy leaving for the archive is not renamed")

    def test_two_copies_of_one_filed_file_get_one_offer_each(self):
        self.filed("Questionnaires", "Q-LFS-2003.pdf")
        a = self.top("copy_a.pdf")
        b = self.top("copy_b.pdf")
        rows = [self.row(a.name, sha=self.sha(a), proposed="Q-LFS-2003.pdf",
                         codes=["duplicate_proposed_filename"]),
                self.row(b.name, sha=self.sha(b), proposed="Q-LFS-2003.pdf",
                         codes=["duplicate_proposed_filename"])]
        plan = doc_check.action_plan(rows, {}, self.doc, self.contracts)
        steps = [s for s in plan if s["kind"] == "archive_duplicate"]
        self.assertEqual(2, len(steps), "one offer per file, never two")
        self.assertEqual({a.name, b.name}, {s["file"] for s in steps})
        for step in steps:
            self.assertEqual("Questionnaires/Q-LFS-2003.pdf",
                             step["duplicate_of"],
                             "the filed copy is always the keep")

    def test_the_stray_readme_never_matches_itself(self):
        readme = self.contracts.readme_filename()
        stray = self.filed("Questionnaires", readme)
        rows = [self.row(readme, sha=self.sha(stray),
                         parent=self.doc / "Questionnaires",
                         action="needs_human")]
        plan = doc_check.action_plan(rows, {}, self.doc, self.contracts)
        self.assertEqual([], [s for s in plan
                              if s["kind"] == "archive_duplicate"])

    def test_a_waived_row_stays_put(self):
        """A plain waived row keeps no archive offer. The one exception
        is a waiver-cleared row: the waiver covers every finding that
        froze it, and a cleared copy of a filed file takes the archive
        offer, never a rename of the same bytes (proposal F3,
        amendment 4; the changed assertion is declared there)."""
        self.filed("Technical", "T-report.pdf")
        dup = self.top("report_copy.pdf")
        rows = [self.row(dup.name, sha=self.sha(dup), action="needs_human")]
        waivers = {dup.name: "the person set the finding aside"}
        actions = doc_check.actions_of(rows, self.contracts, waivers)
        self.assertEqual({dup.name: "WA"}, actions)
        plan = doc_check.action_plan(rows, actions, self.doc,
                                     self.contracts)
        self.assertEqual([], [s for s in plan
                              if s["kind"] == "archive_duplicate"],
                         "a waived row with an uncovered finding stays put")

        cleared = [dict(rows[0], recommended_action="auto_file",
                        waiver_cleared=True)]
        actions = doc_check.actions_of(cleared, self.contracts, waivers)
        self.assertEqual({dup.name: "WA"}, actions,
                         "the screen keeps WA and the reason")
        plan = doc_check.action_plan(cleared, actions, self.doc,
                                     self.contracts)
        steps = [s for s in plan if s["kind"] == "archive_duplicate"]
        self.assertEqual(1, len(steps),
                         "a cleared copy of a filed file gets the offer")
        self.assertEqual("Technical/T-report.pdf", steps[0]["duplicate_of"])
        self.assertEqual([], [s for s in plan if s["kind"] == "rename"],
                         "the same bytes are archived, never renamed")


class TestArchiveExecution(FlowCase):
    def test_a_subfolder_keep_is_verified_and_the_dup_archived(self):
        self.filed("Questionnaires", "Q-LFS-2003.pdf")
        dup = self.top("questionnaire_final.pdf")
        step = {"kind": "archive_duplicate", "file": dup.name,
                "duplicate_of": "Questionnaires/Q-LFS-2003.pdf",
                "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        # CHANGED (2026-10-06, archive rule): the copy went to Doc/Archive.
        # The owner, 2026-10-04: "It should not create the Archive in Data
        # or Doc top folders". A copy of a filed document goes to the
        # Archive of the folder of the filed copy, here Questionnaires.
        self.assertTrue((self.doc / "Questionnaires" / "Archive"
                         / dup.name).is_file())
        self.assertFalse((self.doc / "Archive").exists())
        self.assertTrue((self.doc / "Questionnaires"
                         / "Q-LFS-2003.pdf").is_file(), "the keep stays")
        self.assertEqual(1, len(self.log.of_kind("archived")))

    def test_changed_bytes_refuse_the_archive(self):
        self.filed("Questionnaires", "Q.pdf", b"one thing")
        dup = self.top("copy.pdf", b"another thing")
        step = {"kind": "archive_duplicate", "file": dup.name,
                "duplicate_of": "Questionnaires/Q.pdf", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertIn("no longer hold the same bytes",
                      outcome["failed"][0][1])
        self.assertTrue(dup.is_file(), "nothing moved")

    def test_a_path_in_the_step_is_refused_before_any_join(self):
        outside = self.survey / "Data.dta"
        outside.write_bytes(b"the data")
        step = {"kind": "archive_duplicate", "file": "../Data.dta",
                "duplicate_of": "../Data.dta", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertIn("does not name a plain file", outcome["failed"][0][1])
        self.assertTrue(outside.is_file(), "the file outside Doc is safe")
        stale = doc_check.step_stale(step, self.doc)
        self.assertIn("does not name a plain file", stale,
                      "a malformed step is never even asked")

    def test_archive_file_moves_and_logs(self):
        target = self.top("old_year.pdf")
        step = {"kind": "archive_file", "file": target.name,
                "why": "the year does not match", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertEqual([], outcome["failed"])
        # CHANGED (2026-10-06, archive rule): the file went to Doc/Archive.
        # The owner chose "Doc/Technical/Archive" for a document at the
        # top of Doc, whose folder is not known.
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / target.name).is_file())
        entry = self.log.of_kind("archived")[0]
        self.assertEqual("the year does not match", entry["why"])

    def test_archive_file_is_honest_about_a_missing_file(self):
        step = {"kind": "archive_file", "file": "gone.pdf", "sentence": "x"}
        outcome = doc_check.execute_plan([step], self.doc, self.log)
        self.assertIn("is not at the top of Doc", outcome["failed"][0][1])


class TestLockedFileRetry(unittest.TestCase):
    class FakeSource:
        def __init__(self, failures):
            self.failures = failures
            self.calls = 0

        def replace(self, target):
            self.calls += 1
            if self.calls <= self.failures:
                raise PermissionError(32, "used by another process")

    def test_a_transient_lock_is_outlasted(self):
        source = self.FakeSource(failures=2)
        with mock.patch.object(doc_check.time, "sleep"):
            doc_check._replace_with_retry(source, Path("x"))
        self.assertEqual(3, source.calls)

    def test_a_real_hold_still_fails_honestly(self):
        source = self.FakeSource(failures=10)
        with mock.patch.object(doc_check.time, "sleep"):
            with self.assertRaises(PermissionError):
                doc_check._replace_with_retry(source, Path("x"))
        self.assertEqual(4, source.calls, "four tries, then the truth")


class TestLockedFileMessages(FlowCase):
    def test_a_held_archive_names_the_problem_in_plain_words(self):
        self.top("held.pdf")
        step = {"kind": "archive_file", "file": "held.pdf", "sentence": "x"}
        with mock.patch.object(doc_check, "_replace_with_retry",
                               side_effect=PermissionError(32, "in use")):
            outcome = doc_check.execute_plan([step], self.doc, self.log)
        message = outcome["failed"][0][1]
        self.assertIn("is open in another program", message)
        self.assertIn("Close it", message)
        self.assertNotIn("WinError", message)

    def test_a_held_filing_source_says_the_copy_landed(self):
        import filing
        src = self.top("report.pdf", b"the report")
        dst = self.doc / "Questionnaires" / "Q-report.pdf"
        with mock.patch.object(Path, "unlink",
                               side_effect=PermissionError(32, "in use")):
            with self.assertRaises(filing.FilingError) as caught:
                filing.file_one(src, dst)
        message = str(caught.exception)
        self.assertIn("a verified copy landed at Q-report.pdf", message)
        self.assertIn("is open in another program", message)
        self.assertTrue(dst.is_file(), "the verified copy stays")
        self.assertTrue(src.is_file(), "the held original stays too")

    def test_off_windows_the_holder_list_is_empty(self):
        from vendored import holders_of
        self.assertEqual([], holders_of(self.doc))


class TestChatActionGuard(FlowCase):
    def _tools(self, step):
        import survey_tools
        docs = self.meta / "docs"
        docs.mkdir(exist_ok=True)
        (docs / "proposed_actions.json").write_text(json.dumps(
            {"actions": [{"n": 1, **step}]}))
        return survey_tools.SurveyTools(self.survey, metadata_dir=self.meta,
                                        docs_dir=docs, doc_dir=self.doc)

    def test_a_crafted_file_path_is_refused(self):
        outside = self.survey / "Data.dta"
        outside.write_bytes(b"the data")
        tools = self._tools({"kind": "archive_duplicate",
                             "file": "../Data.dta",
                             "duplicate_of": "../Data.dta",
                             "sentence": "x"})
        answer = tools.apply_proposed_action(1, confirm=lambda p: "yes")
        self.assertIn("carries a path where a file name belongs", answer)
        self.assertTrue(outside.is_file())

    def test_an_unknown_keep_prefix_is_refused(self):
        self.top("copy.pdf")
        tools = self._tools({"kind": "archive_duplicate", "file": "copy.pdf",
                             "duplicate_of": "Other/x.pdf", "sentence": "x"})
        answer = tools.apply_proposed_action(1, confirm=lambda p: "yes")
        self.assertIn("not a file this tool touches", answer)

    def test_a_filed_keep_is_accepted_and_the_action_runs(self):
        self.filed("Questionnaires", "Q.pdf")
        dup = self.top("copy.pdf")
        tools = self._tools({"kind": "archive_duplicate", "file": dup.name,
                             "duplicate_of": "Questionnaires/Q.pdf",
                             "sentence": "x"})
        answer = tools.apply_proposed_action(1, confirm=lambda p: "yes")
        self.assertIn("done", answer)
        # CHANGED (2026-10-06, archive rule): the copy went to Doc/Archive.
        # The owner, 2026-10-04: "It should not create the Archive in Data
        # or Doc top folders". A copy of a filed document goes to the
        # Archive of the folder of the filed copy, here Questionnaires.
        self.assertTrue((self.doc / "Questionnaires" / "Archive"
                         / dup.name).is_file())


class TestResolvableHalt(FlowCase):
    def _result(self, rows, codes):
        return SimpleNamespace(rows=rows, summary={
            "halted": True, "batch_conditions": list(codes)})

    def test_a_covered_filed_name_halt_keeps_the_renames(self):
        self.filed("Questionnaires", "Q.pdf")
        dup = self.top("copy.pdf")
        other = self.top("other.pdf", b"different")
        rows = [self.row(dup.name, sha=self.sha(dup), proposed="Q.pdf",
                         codes=["target_filename_exists"],
                         action="needs_human"),
                self.row(other.name, sha=self.sha(other),
                         proposed="Q-other.pdf")]
        plan = run_full.build_plan(
            self._result(rows, ["target_filename_exists"]),
            self.contracts, self.doc, {})
        self.assertTrue([s for s in plan if s["kind"] == "rename"],
                        "archiving settles the halt, so renames stay")

    def test_different_bytes_keep_the_halt_and_strip_renames(self):
        self.filed("Questionnaires", "Q.pdf", b"filed bytes")
        dup = self.top("copy.pdf", b"other bytes")
        other = self.top("other.pdf", b"different")
        rows = [self.row(dup.name, sha=self.sha(dup), proposed="Q.pdf",
                         codes=["target_filename_exists"],
                         action="needs_human"),
                self.row(other.name, sha=self.sha(other),
                         proposed="Q-other.pdf")]
        plan = run_full.build_plan(
            self._result(rows, ["target_filename_exists"]),
            self.contracts, self.doc, {})
        self.assertEqual([], [s for s in plan if s["kind"] == "rename"],
                         "same name, different bytes: a person decides")


class TestStrandedOfferNeverCoversAHalt(FlowCase):
    def test_the_conversion_product_does_not_join_the_covered_set(self):
        import run_full as rf
        from types import SimpleNamespace

        plan = [{"kind": "archive_duplicate", "file": "old.doc",
                 "duplicate_of": "old.docx", "already_converted": True,
                 "sentence": "x"},
                {"kind": "rename", "file": "other.pdf", "target": "T.pdf",
                 "destination": "Doc/Technical", "sentence": "y"}]
        rows = [{"original_filename": "old.docx",
                 "blocking_conditions": ["duplicate_proposed_filename"],
                 "recommended_action": "needs_human"}]
        with mock.patch.object(rf.doc_check, "actions_of",
                               return_value={}), \
             mock.patch.object(rf.doc_check, "action_plan",
                               return_value=list(plan)):
            result = SimpleNamespace(rows=rows, summary={
                "halted": True,
                "batch_conditions": ["duplicate_proposed_filename"]})
            out = rf.build_plan(result, None, self.doc, {})
        self.assertEqual([], [s2 for s2 in out if s2["kind"] == "rename"],
                         "the product stays, so its collision stays too")


class TestScreenWaiver(FlowCase):
    def test_the_entry_satisfies_both_readers(self):
        import survey_tools
        target = self.top("old_year.pdf")
        problem = run_full.record_screen_waiver(
            self.waivers, self.doc, target.name, "reused questionnaire",
            self.log)
        self.assertEqual("", problem)
        active = doc_check.load_waivers(self.waivers, self.doc)
        self.assertEqual({"old_year.pdf": "reused questionnaire"}, active)
        tools = survey_tools.SurveyTools(self.survey,
                                         metadata_dir=self.meta)
        entry = json.loads(self.waivers.read_text())["waivers"][0]
        self.assertEqual("active", tools.waiver_status(entry))
        self.assertEqual(1, len(self.log.of_kind("waived")))

    def test_an_earlier_entry_survives_the_append(self):
        self.waivers.write_text(json.dumps({"waivers": [
            {"target": "Doc/agent_one.pdf", "sha256": "abc",
             "reason": "the agent wrote this"}]}))
        target = self.top("mine.pdf")
        self.assertEqual("", run_full.record_screen_waiver(
            self.waivers, self.doc, target.name, "fine"))
        entries = json.loads(self.waivers.read_text())["waivers"]
        self.assertEqual(2, len(entries))
        self.assertEqual("Doc/agent_one.pdf", entries[0]["target"])

    def test_a_corrupt_file_refuses_the_write(self):
        self.waivers.write_text("{not json")
        target = self.top("mine.pdf")
        problem = run_full.record_screen_waiver(
            self.waivers, self.doc, target.name, "fine")
        self.assertIn("could not be read", problem)

    def test_the_reason_is_sanitized(self):
        target = self.top("mine.pdf")
        self.assertEqual("", run_full.record_screen_waiver(
            self.waivers, self.doc, target.name,
            "ok\x1b[31m " + "x" * 600))
        reason = json.loads(self.waivers.read_text())["waivers"][0]["reason"]
        self.assertNotIn("\x1b", reason)
        self.assertLessEqual(len(reason), 500)


class TestWaiversInDocSubfolders(FlowCase):
    """Added 2026-10-27 (check audit). The intake takes in a file from
    Doc/Questionnaires or Doc/Technical whose name does not follow the
    naming convention. A waiver on such a file was recorded and never
    counted, because the readers took only files directly in Doc. The
    owner: "Override that! I'm already telling you what to do." The file
    names and their bytes are invented."""

    def entry(self, target, path, reason="a person looked"):
        return {"target": target, "sha256": self.sha(path), "reason": reason}

    def store(self, *entries):
        self.waivers.write_text(json.dumps({"waivers": list(entries)}))

    def test_a_waiver_on_a_technical_file_counts(self):
        path = self.filed("Technical", "raw_export.csv", b"code,label\n1,a\n")
        self.store(self.entry("Doc/Technical/raw_export.csv", path))
        self.assertEqual({"raw_export.csv": "a person looked"},
                         doc_check.load_waivers(self.waivers, self.doc))
        self.assertEqual({}, doc_check.voided_waivers(self.waivers, self.doc))
        # The other direction: a change of the bytes is named. CHANGED
        # (2026-10-27, check audit): the change voided the waiver. The
        # waiver still counts now, and voided_waivers names the file for
        # the flag. The owner's rule of 2026-10-17: a record follows its
        # file, with a flag.
        path.write_bytes(b"code,label\n1,b\n")
        self.assertEqual({"raw_export.csv": "a person looked"},
                         doc_check.load_waivers(self.waivers, self.doc))
        self.assertEqual({"raw_export.csv": "a person looked"},
                         doc_check.voided_waivers(self.waivers, self.doc))

    def test_a_waiver_on_a_questionnaires_file_counts(self):
        path = self.filed("Questionnaires", "hh form.pdf")
        self.store(self.entry("Doc/Questionnaires/hh form.pdf", path))
        self.assertEqual({"hh form.pdf": "a person looked"},
                         doc_check.load_waivers(self.waivers, self.doc))

    def test_a_file_that_the_intake_does_not_read_gets_no_waiver(self):
        (self.doc / "Technical" / "Archive").mkdir()
        archived = self.filed("Technical/Archive", "old.pdf")
        (self.doc / "Other").mkdir()
        other = self.filed("Other", "notes.pdf")
        top = self.top("twin.pdf", b"top bytes")
        twin = self.filed("Technical", "twin.pdf", b"technical bytes")
        self.store(self.entry("Doc/Technical/Archive/old.pdf", archived),
                   self.entry("Doc/Other/notes.pdf", other),
                   self.entry("Doc/Technical/twin.pdf", twin))
        # The intake reads the top-of-Doc twin.pdf, so the waiver on the
        # copy in Doc/Technical binds to nothing.
        self.assertEqual({}, doc_check.load_waivers(self.waivers, self.doc))
        self.assertEqual({}, doc_check.voided_waivers(self.waivers, self.doc))
        self.store(self.entry("Doc/twin.pdf", top))
        self.assertEqual({"twin.pdf": "a person looked"},
                         doc_check.load_waivers(self.waivers, self.doc))

    def test_intake_file_names_the_file_of_each_intake_row(self):
        import intake  # noqa: PLC0415

        self.top("report.pdf")
        self.filed("Questionnaires", "form a.pdf", b"q bytes")
        self.filed("Technical", "form a.pdf", b"t bytes")
        self.filed("Technical", "raw notes.txt", b"notes")
        survey = self.survey.parent / "THA_2003_LFS_V01_M"
        self.survey.rename(survey)
        doc = survey / "Doc"
        manifest = intake.scan(doc, self.contracts.readme_filename(),
                               self.contracts)
        self.assertEqual({"report.pdf", "form a.pdf", "raw notes.txt"},
                         {rec.name for rec in manifest.files})
        for rec in manifest.files:
            with self.subTest(name=rec.name):
                self.assertEqual(Path(rec.path),
                                 doc_check.intake_file(doc, rec.name).resolve())
        self.assertIsNone(doc_check.intake_file(doc, "missing.pdf"))

    def test_the_screen_waiver_writes_the_real_place(self):
        import survey_tools
        path = self.filed("Technical", "notes on weights.txt")
        self.assertEqual("", run_full.record_screen_waiver(
            self.waivers, self.doc, path.name, "the year is right", self.log))
        [entry] = json.loads(self.waivers.read_text())["waivers"]
        self.assertEqual("Doc/Technical/notes on weights.txt", entry["target"])
        self.assertEqual({"notes on weights.txt": "the year is right"},
                         doc_check.load_waivers(self.waivers, self.doc))
        tools = survey_tools.SurveyTools(self.survey, metadata_dir=self.meta)
        self.assertEqual("active", tools.waiver_status(entry))
        self.assertEqual("Doc/Technical/notes on weights.txt",
                         self.log.of_kind("waived")[0]["file"])

    def test_the_screen_waiver_refuses_a_file_that_is_gone(self):
        self.assertEqual("gone.pdf is not in Doc any more",
                         run_full.record_screen_waiver(
                             self.waivers, self.doc, "gone.pdf", "fine"))
        self.assertFalse(self.waivers.exists())


class TestYearConversationInDocSubfolders(FlowCase):
    """Added 2026-10-27 (check audit): the year conversation asks about a
    file that the intake took from a Doc subfolder, as it asks about a file
    at the top of Doc."""

    def technical_row(self, name):
        row = self.row(name, action="needs_human",
                       codes=["document_year_mismatch"],
                       evidence="The title page says 2001.",
                       parent=self.doc / "Technical")
        row["location"] = "Doc/Technical"
        return row

    def ask(self, rows, confirm, spawn=None):
        return run_full.ask_year_questions(
            lambda: rows, self.doc, self.waivers, confirm, self.log,
            spawn or (lambda findings: None))

    def test_w_waives_a_technical_file(self):
        self.filed("Technical", "old notes.pdf")
        confirm, left = scripted("w", "the questionnaire is reused")
        self.assertTrue(self.ask([self.technical_row("old notes.pdf")],
                                 confirm))
        self.assertEqual([], left)
        [entry] = json.loads(self.waivers.read_text())["waivers"]
        self.assertEqual("Doc/Technical/old notes.pdf", entry["target"])
        self.assertEqual({"old notes.pdf": "the questionnaire is reused"},
                         doc_check.load_waivers(self.waivers, self.doc))

    def test_agent_then_archive_moves_it_to_its_own_archive(self):
        target = self.filed("Technical", "old notes.pdf")
        confirm, left = scripted("a", "a", "y")
        self.assertTrue(self.ask([self.technical_row("old notes.pdf")],
                                 confirm))
        self.assertEqual([], left)
        self.assertFalse(target.exists())
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / "old notes.pdf").is_file())

    def test_a_row_whose_file_is_not_the_intake_file_is_not_asked(self):
        # A file of the same name at the top of Doc is the intake row, so
        # the copy in Doc/Technical gets no question.
        self.top("old notes.pdf")
        self.filed("Technical", "old notes.pdf")
        confirm, _ = scripted()
        self.assertFalse(self.ask([self.technical_row("old notes.pdf")],
                                  confirm))


class TestYearConversation(FlowCase):
    def rows_for(self, *names):
        return [self.row(n, action="needs_human",
                         codes=["document_year_mismatch"],
                         evidence="The title page says 2001.")
                for n in names]

    def ask(self, rows, confirm, spawn=None):
        # CHANGED (2026-10-09, agent finding context): spawn_agent gets the
        # findings of the file as its one argument, so each spawn callback
        # of this class takes it. No assertion changed.
        return run_full.ask_year_questions(
            lambda: rows, self.doc, self.waivers, confirm, self.log,
            spawn or (lambda findings: None))

    def test_w_records_the_waiver_and_the_log_entry(self):
        self.top("old.pdf")
        confirm, left = scripted("w", "the questionnaire is reused")
        changed = self.ask(self.rows_for("old.pdf"), confirm)
        self.assertTrue(changed)
        self.assertEqual([], left)
        self.assertEqual({"old.pdf": "the questionnaire is reused"},
                         doc_check.load_waivers(self.waivers, self.doc))
        self.assertEqual(1, len(self.log.of_kind("waived")))

    def test_enter_leaves_and_logs_the_decline(self):
        self.top("old.pdf")
        confirm, left = scripted("")
        changed = self.ask(self.rows_for("old.pdf"), confirm)
        self.assertFalse(changed)
        self.assertFalse(self.waivers.exists())
        decline = self.log.of_kind("consent")[0]
        self.assertEqual("no", decline["answer"])
        self.assertIn("year mismatch on old.pdf", decline["question"])

    def test_eof_at_the_reason_records_nothing(self):
        self.top("old.pdf")
        confirm, _ = scripted("w", EOF)
        changed = self.ask(self.rows_for("old.pdf"), confirm)
        self.assertFalse(changed)
        self.assertFalse(self.waivers.exists(),
                         "a closed keyboard is never a reason")
        self.assertEqual(1, len(self.log.of_kind("consent")))

    def test_eof_at_the_first_question_leaves(self):
        self.top("old.pdf")
        confirm, _ = scripted(EOF)
        self.assertFalse(self.ask(self.rows_for("old.pdf"), confirm))
        self.assertEqual(1, len(self.log.of_kind("consent")))

    def test_agent_then_archive_moves_the_file(self):
        target = self.top("old.pdf")
        spawned = []
        confirm, left = scripted("a", "a", "y")
        changed = self.ask(self.rows_for("old.pdf"), confirm,
                           spawn=lambda findings: spawned.append(True))
        self.assertTrue(changed)
        self.assertEqual([True], spawned)
        self.assertEqual([], left)
        # CHANGED (2026-10-06, archive rule): the file went to Doc/Archive.
        # The owner chose "Doc/Technical/Archive" for a document at the
        # top of Doc, whose folder is not known.
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / target.name).is_file())
        entry = self.log.of_kind("archived")[0]
        self.assertIn("does not match the survey", entry["why"])

    def test_an_agent_waive_suppresses_the_closing_question(self):
        target = self.top("old.pdf")

        def agent_waives(findings):
            run_full.record_screen_waiver(self.waivers, self.doc,
                                          target.name, "agent settled it")

        confirm, left = scripted("a")
        changed = self.ask(self.rows_for("old.pdf"), confirm,
                           spawn=agent_waives)
        self.assertFalse(changed, "the agent's change is the agent's")
        self.assertEqual([], left, "no closing question for a settled file")

    def test_two_files_get_two_questions(self):
        self.top("one.pdf")
        self.top("two.pdf")
        confirm, left = scripted("", "w", "")
        self.ask(self.rows_for("one.pdf", "two.pdf"), confirm)
        self.assertEqual([], left)
        self.assertEqual(["two.pdf"],
                         list(doc_check.load_waivers(self.waivers, self.doc)))

    def test_back_at_the_reason_returns_to_the_question(self):
        self.top("old.pdf")
        confirm, left = scripted("w", "back", "")
        changed = self.ask(self.rows_for("old.pdf"), confirm)
        self.assertFalse(changed)
        self.assertEqual([], left)
        self.assertFalse(self.waivers.exists(), "a slip records nothing")
        self.assertEqual(1, len(self.log.of_kind("consent")),
                         "only the final leave is a decision")

    def test_back_then_waive_again_records_the_real_reason(self):
        self.top("old.pdf")
        confirm, left = scripted("w", "b", "w", "the real reason")
        changed = self.ask(self.rows_for("old.pdf"), confirm)
        self.assertTrue(changed)
        self.assertEqual([], left)
        self.assertEqual({"old.pdf": "the real reason"},
                         doc_check.load_waivers(self.waivers, self.doc))

    def test_back_at_the_closing_question_returns_there(self):
        target = self.top("old.pdf")
        confirm, left = scripted("a", "w", "back", "a", "y")
        changed = self.ask(self.rows_for("old.pdf"), confirm,
                           spawn=lambda findings: None)
        self.assertTrue(changed)
        self.assertEqual([], left)
        # CHANGED (2026-10-06, archive rule): the file went to Doc/Archive.
        # The owner chose "Doc/Technical/Archive" for a document at the
        # top of Doc, whose folder is not known.
        self.assertTrue((self.doc / "Technical" / "Archive"
                         / target.name).is_file(),
                        "back to the closing question, then archive")

    def test_a_waived_row_is_not_asked_again(self):
        target = self.top("old.pdf")
        run_full.record_screen_waiver(self.waivers, self.doc, target.name,
                                      "done earlier")
        confirm, _ = scripted()
        self.assertFalse(self.ask(self.rows_for("old.pdf"), confirm))


class TestHistoryAndGate(FlowCase):
    def _history(self):
        return SimpleNamespace(
            entries=[{"kind": "run"}],
            run_count=lambda: 2,
            stuck=lambda name: (1, "2026-09-01T00:00:00"),
            missing_from_disk=lambda root: [],
        )

    def test_a_waived_file_loses_the_still_waiting_line(self):
        rows = [{"original_filename": "old.pdf",
                 "recommended_action": "needs_human"}]
        with_waiver = doc_check.history_answer(
            self._history(), rows, self.survey, {"old.pdf": "fine"})
        self.assertNotIn("Still waiting", with_waiver.note or "")
        without = doc_check.history_answer(
            self._history(), rows, self.survey, {})
        self.assertIn("Still waiting", without.note or "")

    def test_a_mismatch_alone_makes_the_run_interactive(self):
        self.top("old.pdf")
        rows = [self.row("old.pdf", action="needs_human",
                         codes=["document_year_mismatch"])]
        result = SimpleNamespace(
            rows=rows, summary={"halted": False},
            manifest=SimpleNamespace(survey_id="THA_2003_LFS-Q1"))
        with mock.patch.object(run_full.doc_check, "terminal_report",
                               return_value="REVIEW"):
            _, _, interactive, plan = run_full.screen_and_ask(
                result, self.contracts, self.doc, ask=True,
                out_dir=self.meta / "docs", metadata_dir=self.meta)
        self.assertTrue(interactive,
                        "the year question must fire with an empty plan")
        self.assertEqual([], plan)
        with mock.patch.object(run_full.doc_check, "terminal_report",
                               return_value="REVIEW"):
            _, _, quiet, _ = run_full.screen_and_ask(
                result, self.contracts, self.doc, ask=False,
                out_dir=self.meta / "docs", metadata_dir=self.meta)
        self.assertFalse(quiet, "--no-ask and --live stay silent")


if __name__ == "__main__":
    unittest.main()

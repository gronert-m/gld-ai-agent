#!/usr/bin/env python3
"""Tests for the append-only run log.

Three properties matter and each has a test that fails loudly without it:
the file is APPENDED to and never rewritten, a damaged line costs one
entry instead of the history, and a failure inside the log never reaches
the caller. The rest of the file checks the wording and the shapes.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import runlog


class LogTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp,
                                                            ignore_errors=True))

    def log(self, which: str = "doc", run_id: str = "20260101-000000"):
        return runlog.RunLog(self.tmp, which, "GEO_2024_LFS", run_id=run_id)


class TestAppendOnly(LogTestCase):
    """The one property the whole design exists for."""

    def test_a_second_run_keeps_the_first_runs_entries(self) -> None:
        self.log(run_id="run-1").record("run", check="Doc check", files=3)
        self.log(run_id="run-2").record("run", check="Doc check", files=1)
        entries = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))
        self.assertEqual(["run-1", "run-2"], [e["run"] for e in entries])

    def test_the_header_is_written_once(self) -> None:
        log = self.log()
        log.record("run", check="Doc check")
        log.record("run", check="Doc check")
        lines = (self.tmp / "doc_log.jsonl").read_text().strip().splitlines()
        self.assertEqual(1, sum(1 for line in lines if "schema" in line))

    def test_the_header_names_the_survey_and_the_schema(self) -> None:
        self.log().record("run", check="Doc check")
        header = runlog.header_of(self.tmp / "doc_log.jsonl")
        self.assertEqual("GEO_2024_LFS", header["survey_id"])
        self.assertEqual(runlog.SCHEMA, header["schema"])

    def test_the_markdown_is_rebuilt_and_never_appended_to(self) -> None:
        log = self.log()
        log.record("run", check="Doc check", files=3)
        first = (self.tmp / "doc_log.md").read_text()
        log.record("filed", **{"from": "a.pdf", "to": "Doc/Technical/b.pdf"})
        second = (self.tmp / "doc_log.md").read_text()
        # Rebuilt, so the first render is not a prefix of the second.
        self.assertNotIn(first, second)
        self.assertEqual(1, second.count("# Document log"))


class TestDamage(LogTestCase):
    def test_one_broken_line_costs_one_entry_not_the_history(self) -> None:
        log = self.log()
        log.record("run", check="Doc check", files=3)
        with (self.tmp / "doc_log.jsonl").open("a") as handle:
            handle.write("{not json at all\n")
        log.record("filed", **{"from": "a.pdf", "to": "Doc/Technical/b.pdf"})
        entries = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))
        self.assertEqual(["run", "filed"], [e["kind"] for e in entries])

    def test_reading_a_log_that_does_not_exist_is_empty_not_an_error(self) -> None:
        self.assertEqual([], list(runlog.read_entries(self.tmp / "nothing.jsonl")))
        self.assertEqual({}, runlog.header_of(self.tmp / "nothing.jsonl"))

    def test_a_log_failure_never_reaches_the_caller(self) -> None:
        """The run did the work. Losing the note must not lose the work."""
        log = self.log()
        log.path = Path("/does/not/exist/anywhere/doc_log.jsonl")
        log.dir = Path("/does/not/exist/anywhere")
        log.record("filed", **{"from": "a.pdf", "to": "b.pdf"})  # must not raise


class TestWhatIsLeftOut(LogTestCase):
    """Fields that would be the same on every line are not written."""

    def test_the_survey_id_is_not_repeated_on_every_entry(self) -> None:
        self.log().record("run", check="Doc check")
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertNotIn("survey_id", entry)

    def test_a_done_outcome_is_not_written(self) -> None:
        self.log().record("filed", **{"from": "a.pdf", "to": "b.pdf"})
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertNotIn("outcome", entry)

    def test_an_outcome_that_is_not_done_is_written(self) -> None:
        self.log().record("needs_human", outcome="skipped", file="a.pdf")
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertEqual("skipped", entry["outcome"])

    def test_the_pipeline_actor_is_not_written(self) -> None:
        self.log().record("run", check="Doc check")
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertNotIn("actor", entry)

    def test_a_person_as_the_actor_is_written(self) -> None:
        self.log().record("consent", actor="person", answer="yes",
                          question="file these documents")
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertEqual("person", entry["actor"])

    def test_a_detail_that_is_none_is_dropped(self) -> None:
        self.log().record("run", check="Doc check", state=None, files=2)
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertNotIn("state", entry)
        self.assertEqual(2, entry["files"])

    def test_the_sentence_is_not_stored(self) -> None:
        """It is built at render time, so fixing the wording fixes every
        old entry too."""
        self.log().record("filed", **{"from": "a.pdf", "to": "b.pdf"})
        entry = list(runlog.read_entries(self.tmp / "doc_log.jsonl"))[0]
        self.assertNotIn("sentence", entry)
        self.assertIn("Filed a.pdf", runlog.sentence(entry))


class TestPaths(unittest.TestCase):
    def test_a_path_inside_the_survey_becomes_the_survey_view(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "GEO_2024_LFS_V01_M"
            target = root / "Doc" / "Technical" / "report.pdf"
            target.parent.mkdir(parents=True)
            target.write_text("x")
            self.assertEqual("Doc/Technical/report.pdf",
                             runlog.within(target, root))

    def test_a_path_outside_the_survey_keeps_only_its_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "survey"
            root.mkdir()
            self.assertEqual("elsewhere.pdf",
                             runlog.within("/somewhere/else/elsewhere.pdf", root))

    def test_nothing_is_an_empty_string(self) -> None:
        self.assertEqual("", runlog.within(None, "/tmp"))


class TestSentences(unittest.TestCase):
    def sentence(self, **entry) -> str:
        return runlog.sentence(entry)

    def test_a_run_says_the_count_and_the_state(self) -> None:
        self.assertEqual("Doc check run. 4 file(s). State REVIEW.",
                         self.sentence(kind="run", check="Doc check", files=4,
                                       state="REVIEW"))

    def test_a_run_with_no_state_does_not_invent_one(self) -> None:
        self.assertEqual("Data check run. 2 file(s).",
                         self.sentence(kind="run", check="Data check", files=2))

    def test_a_filing_names_both_ends(self) -> None:
        self.assertEqual("Filed report.pdf as Doc/Technical/GEO_AR-Main.pdf.",
                         self.sentence(kind="filed", **{
                             "from": "report.pdf",
                             "to": "Doc/Technical/GEO_AR-Main.pdf"}))

    def test_a_declined_consent_says_declined(self) -> None:
        self.assertEqual("Declined: file these documents (3 file(s)).",
                         self.sentence(kind="consent", answer="no",
                                       question="file these documents", count=3))

    def test_an_approved_consent_says_approved(self) -> None:
        self.assertIn("Approved", self.sentence(kind="consent", answer="yes",
                                                question="convert 1 dataset"))

    def test_a_file_left_for_a_person_says_why(self) -> None:
        self.assertEqual("empty.pdf was left in place: file_unreadable.",
                         self.sentence(kind="needs_human", file="empty.pdf",
                                       why="file_unreadable"))

    def test_a_kind_with_no_wording_still_reads(self) -> None:
        """An entry written by a later version must never render blank."""
        self.assertEqual("Something new happened.",
                         self.sentence(kind="something_new_happened"))


class TestMarkdown(LogTestCase):
    def render(self) -> str:
        return (self.tmp / "doc_log.md").read_text()

    def test_an_empty_log_says_so(self) -> None:
        text = runlog.render_markdown(self.tmp / "missing.jsonl", "Document log",
                                      "GEO_2024_LFS")
        self.assertIn("Nothing has been recorded yet.", text)

    def test_the_newest_run_is_first(self) -> None:
        self.log(run_id="20260101-000000").record("run", check="Doc check")
        self.log(run_id="20260301-000000").record("run", check="Doc check")
        text = self.render()
        self.assertLess(text.index("20260301"), text.index("20260101"))

    def test_a_run_that_changed_nothing_says_so(self) -> None:
        self.log().record("run", check="Doc check", files=0)
        self.assertIn("Nothing changed on disk.", self.render())

    def test_a_conversion_then_a_filing_is_one_journey(self) -> None:
        log = self.log()
        log.record("converted", **{"from": "survey.doc", "to": "survey.docx",
                                   "converter": "textutil"})
        log.record("filed", **{"from": "survey.docx",
                               "to": "Doc/Technical/GEO_AR-Main.docx",
                               "certainty": "sure"})
        text = self.render()
        rows = [l for l in text.splitlines() if l.startswith("| survey.doc ")]
        self.assertEqual(1, len(rows), text)
        self.assertIn("converted first", rows[0])

    def test_a_conversion_and_its_archiving_are_one_row(self) -> None:
        """Two rows for one file read as two files, and a person counting
        them gets the wrong number."""
        log = self.log()
        log.record("converted", **{"from": "codes.doc", "to": "codes.docx",
                                   "converter": "textutil"})
        log.record("archived", **{"file": "codes.doc", "to": "Doc/Archive",
                                  "why": "converted to a readable format"})
        rows = [line for line in self.render().splitlines()
                if line.startswith("| codes.doc ")]
        self.assertEqual(1, len(rows), self.render())
        self.assertIn("the original is in Doc/Archive", rows[0])

    def test_an_archived_file_nobody_converted_gets_its_own_row(self) -> None:
        self.log().record("archived", **{"file": "stray.doc",
                                         "to": "Doc/Archive"})
        self.assertIn("moved out of the way", self.render())

    def test_a_conversion_that_was_never_filed_still_shows(self) -> None:
        self.log().record("converted", **{"from": "a.doc", "to": "a.docx"})
        self.assertIn("converted, not filed", self.render())

    def test_the_journey_table_is_absent_when_nothing_moved(self) -> None:
        self.log().record("run", check="Doc check", files=2)
        self.assertNotIn("Where each file ended up", self.render())


class TestNaming(unittest.TestCase):
    def test_an_unknown_log_name_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            runlog.RunLog("/tmp", "labels", "GEO_2024_LFS")

    def test_the_two_logs_have_their_own_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = runlog.RunLog(tmp, "data", "GEO")
            doc = runlog.RunLog(tmp, "doc", "GEO")
            self.assertNotEqual(data.path, doc.path)
            self.assertEqual("data_log.jsonl", data.path.name)
            self.assertEqual("doc_log.md", doc.markdown_path.name)


class TestHistory(LogTestCase):
    """Reading the log back. The rule under test everywhere here: the log
    is the memory of intent, and the disk is the truth."""

    def history(self, which: str = "doc") -> runlog.History:
        return runlog.History(self.tmp, which)

    def test_no_log_is_an_empty_history_not_an_error(self) -> None:
        history = self.history()
        self.assertFalse(history)
        self.assertEqual(0, history.run_count())
        self.assertEqual((0, ""), history.stuck("anything.pdf"))
        self.assertEqual("", history.origin_of("Doc/Technical/x.pdf"))

    def test_it_counts_the_runs(self) -> None:
        self.log(run_id="r1").record("run", check="Doc check")
        self.log(run_id="r2").record("run", check="Doc check")
        self.log(run_id="r2").record("filed", **{"from": "a.pdf", "to": "b.pdf"})
        self.assertEqual(2, self.history().run_count())

    # -- how long something has been stuck --------------------------------

    def test_a_file_stuck_over_three_runs_is_counted(self) -> None:
        for run in ("r1", "r2", "r3"):
            self.log(run_id=run).record("needs_human", outcome="skipped",
                                        file="empty.pdf", why="file_unreadable")
        count, since = self.history().stuck("empty.pdf")
        self.assertEqual(3, count)
        self.assertTrue(since.startswith("20"), since)

    def test_a_file_nobody_has_seen_is_not_stuck(self) -> None:
        self.log().record("needs_human", outcome="skipped", file="empty.pdf")
        self.assertEqual((0, ""), self.history().stuck("other.pdf"))

    def test_stuck_matches_on_the_name_not_the_path(self) -> None:
        self.log().record("needs_human", outcome="skipped",
                          file="Doc/empty.pdf")
        self.assertEqual(1, self.history().stuck("empty.pdf")[0])

    # -- where a filed document came from ---------------------------------

    def test_it_remembers_the_name_a_rename_destroyed(self) -> None:
        self.log().record("filed", **{"from": "annual report 2024.docx",
                                      "to": "Doc/Technical/GEO_AR-Main.docx"})
        self.assertEqual("annual report 2024.docx",
                         self.history().origin_of("Doc/Technical/GEO_AR-Main.docx"))

    def test_the_most_recent_filing_wins(self) -> None:
        """A destination reused after a file was removed and refiled must
        report the file that is there now, not the one that was."""
        self.log(run_id="r1").record("filed", **{"from": "old.pdf",
                                                 "to": "Doc/Technical/x.pdf"})
        self.log(run_id="r2").record("filed", **{"from": "new.pdf",
                                                 "to": "Doc/Technical/x.pdf"})
        self.assertEqual("new.pdf", self.history().origin_of("Doc/Technical/x.pdf"))

    # -- what a person answered -------------------------------------------

    def test_it_remembers_a_no_which_the_disk_cannot(self) -> None:
        self.log().record("consent", actor="person", outcome="declined",
                          answer="no", question="file these documents")
        self.assertEqual("no", self.history().last_answer("file these documents"))

    def test_the_latest_answer_wins(self) -> None:
        self.log(run_id="r1").record("consent", actor="person", answer="no",
                                     question="file these documents")
        self.log(run_id="r2").record("consent", actor="person", answer="yes",
                                     question="file these documents")
        self.assertEqual("yes", self.history().last_answer("file these documents"))

    def test_a_question_never_asked_has_no_answer(self) -> None:
        self.log().record("consent", actor="person", answer="yes",
                          question="convert 1 dataset")
        self.assertEqual("", self.history().last_answer("file these documents"))

    # -- where the log and the disk disagree ------------------------------

    def test_a_filing_the_disk_lost_is_reported(self) -> None:
        root = self.tmp / "GEO_2024_LFS_V01_M"
        (root / "Doc" / "Technical").mkdir(parents=True)
        self.log().record("filed", **{"from": "a.pdf",
                                      "to": "Doc/Technical/gone.pdf"})
        self.assertEqual(["Doc/Technical/gone.pdf"],
                         self.history().missing_from_disk(root))

    def test_a_filing_the_disk_still_has_is_not_reported(self) -> None:
        root = self.tmp / "GEO_2024_LFS_V01_M"
        target = root / "Doc" / "Technical" / "there.pdf"
        target.parent.mkdir(parents=True)
        target.write_text("x")
        self.log().record("filed", **{"from": "a.pdf",
                                      "to": "Doc/Technical/there.pdf"})
        self.assertEqual([], self.history().missing_from_disk(root))

    def test_an_unknown_log_name_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            runlog.History(self.tmp, "labels")


class TestNotWaivedSentence(unittest.TestCase):
    def test_the_failed_waiver_keeps_both_facts(self):
        import runlog
        line = runlog.sentence({
            "kind": "not_waived", "file": "Doc/old.pdf",
            "why": "waivers.json could not be read",
            "reason": "the year note is wrong",
        })
        self.assertIn("old.pdf", line)
        self.assertIn("could not be recorded", line)
        self.assertIn("waivers.json could not be read", line)
        self.assertIn("the year note is wrong", line)


if __name__ == "__main__":
    unittest.main()

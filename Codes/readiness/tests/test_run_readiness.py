#!/usr/bin/env python3
"""Tests for the two decision gates in run_readiness.

Both are pure functions, one over the conversion plan and history and one
over the state of the billable steps, so no survey folder, no subprocess,
and no terminal is needed here. The entry-normalization tests at the end
are the one exception: they build a small survey folder in a temporary
directory, because the thing under test is where main() puts Work.
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import json
import shutil
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_readiness
import ui


def days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def history(*, at: str, converted_count: int) -> dict:
    return {"runs": [{
        "at_utc": at, "status": "stata_created", "returncode": 0,
        "converted": [{"source": f"s{i}.sav", "target": f"s{i}.dta",
                       "target_exists": True}
                      for i in range(converted_count)],
        "already_present_count": 0, "held_back_count": 0,
    }]}


class TestModelStepsPlan(unittest.TestCase):
    """The gate in front of a step that spends money. Each billable step
    asks its own, beside the work it does."""

    def plan(self, **over):
        base = dict(enabled=True, explicit=False, backend="wb_gateway",
                    label_gap_count=1, doc_dir=Path("Doc"), documents=4,
                    misfiled=0, labels_reason=None)
        base.update(over)
        return run_readiness.model_steps_plan(**base)

    def test_no_docs_skips_and_says_nothing_was_spent(self):
        action, lines, short = self.plan(enabled=False)
        self.assertEqual(action, "skip")
        self.assertIn("--no-docs", lines[0])
        self.assertIn("no model call", lines[0])
        self.assertEqual(short, "--no-docs was given")

    def test_no_backend_skips_and_the_remedy_is_said_in_the_header(self):
        # ASSERTION CHANGED. The plan used to repeat the whole remedy per
        # step, with a banner apiece, so one fact about the machine took
        # more screen space than the data-check table. main() now prints
        # the remedy once in the run header, and each step says only that
        # it was skipped.
        action, lines, short = self.plan(backend=None)
        self.assertEqual(action, "skip")
        self.assertEqual(short, "no model backend")
        self.assertIn("no model backend", lines[0])
        self.assertNotIn("WB_TEAM_NAME", " ".join(lines))

    def test_nothing_to_do_never_asks(self):
        action, lines, short = self.plan(label_gap_count=0, documents=0, misfiled=0)
        self.assertEqual(action, "skip")
        self.assertIn("nothing for a model to do", lines[0])
        self.assertIn("every label is resolved", lines[0])
        self.assertEqual(short, "nothing for a model to do")

    def test_nothing_to_do_does_not_claim_a_label_check_that_never_ran(self):
        for reason in ("no label check ran",
                       "the label proposal module could not be imported",
                       "no gap in the datasets that were checked, and 1 "
                       "dataset(s) FAILED the label check"):
            action, lines, _short = self.plan(label_gap_count=0, documents=0,
                                              misfiled=0, labels_reason=reason)
            self.assertEqual(action, "skip")
            self.assertIn(reason, lines[0])
            self.assertNotIn("every label is resolved", lines[0])

    def test_the_default_asks_and_states_the_cost(self):
        action, lines, short = self.plan()
        self.assertEqual(action, "ask")
        body = " ".join(lines)
        self.assertIn("BILLABLE", body)
        self.assertIn("Propose labels", body)
        self.assertIn("Classify the documents", body)
        # ASSERTION CHANGED. It used to require "does not file any document",
        # which was true when the pipeline only ran the read path. doc-check
        # now files after a second typed yes, so the old sentence would be a
        # false promise on a consent panel. The new sentence says what
        # actually happens, and that a separate yes gates it.
        self.assertIn("Filing them asks you again", body)
        self.assertIn("files nothing until you type yes", body)
        self.assertEqual(short, "")

    def test_an_explicit_flag_is_the_consent_and_skips_the_question(self):
        action, lines, short = self.plan(explicit=True)
        self.assertEqual(action, "run")
        self.assertIn("BILLABLE", " ".join(lines))

    def test_already_filed_documents_are_named_as_read_not_moved(self):
        # ASSERTION CHANGED. It used to require the word MOVE, because the
        # unfiling step pulled mis-named files out of the Doc subfolders
        # before classifying. That step is gone, so promising a move would
        # describe work that never happens.
        action, lines, short = self.plan(misfiled=3)
        body = " ".join(lines)
        self.assertEqual(action, "ask")
        self.assertNotIn("MOVE", body)
        self.assertIn("3 document(s) are already filed", body)
        self.assertIn("not sent to the model", body)

    def test_each_scope_asks_about_its_own_step_only(self):
        docs = " ".join(self.plan(scope="documents")[1])
        self.assertIn("Classify the documents", docs)
        self.assertNotIn("Propose labels", docs)
        labels = " ".join(self.plan(scope="labels")[1])
        self.assertIn("Propose labels", labels)
        self.assertNotIn("Classify the documents", labels)

    def test_a_scope_with_no_work_skips_with_its_own_reason(self):
        action, lines, short = self.plan(scope="documents", documents=0, misfiled=0)
        self.assertEqual(action, "skip")
        self.assertEqual(short, "no document to classify")
        action, lines, short = self.plan(scope="labels", label_gap_count=0)
        self.assertEqual(action, "skip")
        self.assertEqual(short, "nothing to propose")

    def test_one_item_says_step_and_two_say_steps(self):
        self.assertIn("This step sends", " ".join(self.plan(scope="documents")[1]))
        self.assertIn("These steps send", " ".join(self.plan()[1]))

    def test_documents_alone_are_enough_work_to_ask(self):
        action, _, _short = self.plan(label_gap_count=0)
        self.assertEqual(action, "ask")

    def test_label_gaps_alone_are_enough_work_to_ask(self):
        action, lines, short = self.plan(doc_dir=None, documents=0, misfiled=0)
        self.assertEqual(action, "ask")
        # With no document to classify, the sentence about filing would be
        # answering a question nobody asked.
        self.assertNotIn("Classify", " ".join(lines))
        self.assertNotIn("does not file", " ".join(lines))


class TestCountDocuments(unittest.TestCase):
    def test_top_and_below_are_counted_separately(self):
        # Hidden files count: intake and unfile act on every file, and the
        # question must name what a yes will touch.
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "Doc"
            (doc / "Questionnaires").mkdir(parents=True)
            (doc / "a.pdf").write_text("x")
            (doc / "b.docx").write_text("x")
            (doc / ".DS_Store").write_text("x")
            (doc / "Questionnaires" / "c.pdf").write_text("x")
            (doc / "Questionnaires" / ".DS_Store").write_text("x")
            top, below = run_readiness.count_documents(doc)
            self.assertEqual((top, below), (3, 2))

    def test_a_missing_folder_counts_nothing(self):
        self.assertEqual(run_readiness.count_documents(None), (0, 0))
        self.assertEqual(
            run_readiness.count_documents(Path("/no/such/folder")), (0, 0))


class TestBoardRows(unittest.TestCase):
    """The status board: one pure row builder per step."""

    def test_data_check_row_reads_the_counts(self):
        summary = {"counts": {"names_total": 4, "names_agreed": 3,
                              "names_disagreed": 1, "names_not_checked": 0,
                              "conversions_needed": 0,
                              "duplicate_file_groups": 2}}
        mark, finding = run_readiness.data_check_row(summary, 0)
        self.assertEqual(mark, "review")
        self.assertIn("4 names, 3 agreed", finding)
        self.assertIn("1 disagreed", finding)
        self.assertIn("2 duplicate file groups", finding)
        self.assertNotIn("not checked", finding)

    def test_data_check_row_is_ok_when_nothing_is_open(self):
        summary = {"counts": {"names_total": 2, "names_agreed": 2}}
        self.assertEqual(run_readiness.data_check_row(summary, 0),
                         ("ok", "2 names, 2 agreed"))

    def test_data_check_row_fails_on_a_crash_even_with_an_old_report(self):
        # Exit 2 is a crash and writes nothing, so a report handed in with it
        # can only be an earlier run's. Exit 1 is deliberate: nothing was
        # delivered yet, and the report says so.
        mark, finding = run_readiness.data_check_row(None, 2)
        self.assertEqual(mark, "FAIL")
        self.assertIn("code 2", finding)
        mark, finding = run_readiness.data_check_row(
            {"status": "success", "counts": {"names_total": 1, "names_agreed": 1}}, 2)
        self.assertEqual(mark, "FAIL")
        self.assertIn("earlier run", finding)
        mark, finding = run_readiness.data_check_row(
            {"status": "no_source_datasets", "counts": {}}, 1)
        self.assertEqual(mark, "review")
        self.assertIn("nothing delivered", finding)

    def test_data_check_row_follows_the_report_status(self):
        # A format nobody could read is a finding in data-check's own status
        # even when every name agreed, and the board must not contradict it.
        summary = {"status": "completed_with_findings",
                   "counts": {"names_total": 3, "names_agreed": 3,
                              "formats_not_read": 1}}
        mark, finding = run_readiness.data_check_row(summary, 0)
        self.assertEqual(mark, "review")
        self.assertIn("1 formats not read", finding)

    def test_completeness_row_marks(self):
        row = run_readiness.completeness_row
        self.assertEqual(row({"variables": 10, "complete": 10,
                              "unresolved": 0, "failed": 0}, 2)[0], "ok")
        mark, finding = row({"variables": 10, "complete": 7,
                             "unresolved": 3, "failed": 0}, 1)
        self.assertEqual(mark, "review")
        self.assertIn("3 unresolved", finding)
        mark, finding = row({"variables": 5, "complete": 5,
                             "unresolved": 0, "failed": 1}, 2)
        self.assertEqual(mark, "review")
        self.assertIn("1 dataset(s) FAILED", finding)
        self.assertEqual(row({"variables": 0, "complete": 0,
                              "unresolved": 0, "failed": 2}, 2)[0], "FAIL")

    def test_proposals_row_marks(self):
        row = run_readiness.proposals_row
        self.assertEqual(row(3, 0, 0, 1)[0], "ok")
        self.assertEqual(row(3, 2, 0, 1)[0], "review")
        self.assertEqual(row(0, 0, 1, 2)[0], "review")
        mark, finding = row(0, 0, 2, 2)
        self.assertEqual(mark, "FAIL")
        self.assertIn("2 FAILED", finding)
        # No readable document is work for a person; documents that said
        # nothing are a plain result.
        mark, finding = row(0, 0, 0, 1, unreadable=1)
        self.assertEqual(mark, "review")
        self.assertIn("1 with no readable document", finding)
        mark, finding = row(0, 0, 0, 1, empty=1)
        self.assertEqual(mark, "ok")
        self.assertIn("documents said nothing", finding)

    def test_doc_review_row_reads_the_review_table(self):
        import csv
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review_table.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "original_filename", "recommended_action",
                    "blocking_conditions", "evidence_summary"])
                writer.writeheader()
                writer.writerow({"original_filename": "q.pdf",
                                 "recommended_action": "auto_file",
                                 "blocking_conditions": "",
                                 "evidence_summary": "cover says questionnaire"})
                writer.writerow({"original_filename": "codes.xlsx",
                                 "recommended_action": "needs_human",
                                 "blocking_conditions": "descriptor_undeterminable",
                                 "evidence_summary": "sheet names only"})
                writer.writerow({"original_filename": "odd.docx",
                                 "recommended_action": "needs_human",
                                 "blocking_conditions": "",
                                 "evidence_summary": "model said review"})
            mark, finding, detail = run_readiness.doc_review_row(path)
        self.assertEqual(mark, "review")
        self.assertIn("3 document(s)", finding)
        self.assertIn("1 can be filed", finding)
        self.assertIn("2 need a person", finding)
        # The blocking condition wins over the evidence as the reason.
        self.assertEqual(detail, [["codes.xlsx", "descriptor_undeterminable"],
                                  ["odd.docx", "model said review"]])

    def test_doc_review_row_reports_a_batch_halt(self):
        import csv
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review_table.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=[
                    "original_filename", "recommended_action",
                    "blocking_conditions", "evidence_summary"])
                writer.writeheader()
                writer.writerow({"original_filename": "q.pdf",
                                 "recommended_action": "auto_file",
                                 "blocking_conditions": "",
                                 "evidence_summary": "clean"})
            log = Path(tmp) / "doc_actions_RUN_LOCAL.log"
            log.write_text(json.dumps([
                {"file": "q.pdf", "action": "renamed_and_moved"},
                {"file": "", "action": "blocked",
                 "blocking_conditions": ["readme_missing"],
                 "review_reason": "Batch halted: readme_missing"},
            ]))
            mark, finding, detail = run_readiness.doc_review_row(path, log)
        self.assertEqual(mark, "review")
        self.assertIn("batch halted (readme_missing)", finding)
        self.assertNotIn("can be filed", finding)
        self.assertEqual(detail[0], ["(the whole batch)",
                                     "Batch halted: readme_missing"])

    def test_doc_review_row_without_a_table_fails(self):
        mark, finding, detail = run_readiness.doc_review_row(
            Path("/no/such/review_table.csv"))
        self.assertEqual((mark, detail), ("FAIL", []))
        self.assertIn("no review table", finding)

    def test_conversion_row_believes_the_recheck_not_stata(self):
        row = run_readiness.conversion_row
        self.assertEqual(row(0, {"counts": {"conversions_needed": 0}})[0], "ok")
        mark, finding = row(0, {"counts": {"conversions_needed": 2}})
        self.assertEqual(mark, "review")
        self.assertIn("2 file(s) still need converting", finding)
        mark, finding = row(2, None)
        self.assertEqual(mark, "review")
        self.assertIn("no fresh report", finding)

    def test_verdict_after_a_crash_is_not_ready_and_says_why(self):
        import io
        from contextlib import redirect_stdout
        import ui
        ui.force_plain()
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            run_readiness._verdict_summary(Path("/tmp/meta"), None)
        text = buffer.getvalue()
        self.assertIn("readiness: not_ready", text)
        self.assertIn("no fresh report", text)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            run_readiness._verdict_summary(
                Path("/tmp/meta"),
                {"harmonization_can_begin": True, "counts": {}})
        # The clean verdict carries its scope now: this box judges
        # data-check, not the whole run.
        self.assertIn("readiness: data_ready", buffer.getvalue())

    def test_board_replace_keeps_one_row_per_step(self):
        """ASSERTION CHANGED, on the ORDER only. One row per step is
        unchanged and is what this test is for.

        The row used to be removed and appended, which put data-check
        below conversion and doc-review after a re-check. data-check is
        step one, and a board that reorders itself reads as if the steps
        ran in that order. It now replaces in place.
        """
        run_readiness._BOARD.clear()
        run_readiness.board_row("review", "data-check", "first run", "1.0s")
        run_readiness.board_row("skip", "conversion", "nothing left")
        run_readiness.board_replace("ok", "data-check", "after the re-check", "2.0s")
        steps = [row[1] for row in run_readiness._BOARD]
        self.assertEqual(steps, ["data-check", "conversion"])
        self.assertEqual(run_readiness._BOARD[0][2], "after the re-check")
        run_readiness._BOARD.clear()


class TestVerdict(unittest.TestCase):
    """The readiness box. It judges data-check, says so in its own word,
    and never says READY over a finding its own report printed."""

    def verdict(self, counts, can_begin=True) -> str:
        import io
        from contextlib import redirect_stdout
        run_readiness.ui.force_plain()
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_readiness._verdict_summary(
                Path("/x/meta"),
                {"harmonization_can_begin": can_begin, "counts": counts})
        return buf.getvalue()

    def test_it_does_not_claim_agreement_that_never_happened(self):
        """Twelve datasets delivered once each. Nothing was compared, so
        "every dataset agrees" claimed an agreement that never took place,
        directly under a tally that said 0 agreed."""
        text = self.verdict({"names_total": 12, "names_compared": 0,
                             "names_agreed": 0, "names_disagreed": 0,
                             "names_nothing_to_compare": 12})
        self.assertIn("no dataset had a second copy to compare", text)
        self.assertNotIn("every dataset agrees", text)

    def test_it_still_says_they_agree_when_they_were_compared(self):
        """The other direction. A box that never says it is no fix."""
        text = self.verdict({"names_total": 3, "names_compared": 3,
                             "names_agreed": 3, "names_disagreed": 0})
        self.assertIn("every dataset agrees", text)

    def test_a_clean_survey_is_data_ready(self):
        # ASSERTION CHANGED. The verdict words carry their scope now:
        # "READY" in a box titled readiness was read as a verdict on the
        # whole run, and this box judges data-check alone.
        text = self.verdict({"names_total": 2, "names_agreed": 2})
        self.assertIn("readiness: data_ready", text)
        self.assertIn("every dataset agrees, nothing outstanding", text)

    def test_a_duplicate_file_group_is_not_ready(self):
        # A survey holding one dataset twice was told it was READY,
        # because the verdict counted three of the five findings.
        text = self.verdict({"names_total": 2, "duplicate_file_groups": 1})
        self.assertIn("readiness: data_needs_human", text)
        self.assertIn("duplicate file groups: 1", text)

    def test_a_format_nobody_could_read_is_not_ready(self):
        text = self.verdict({"names_total": 2, "formats_not_read": 1})
        self.assertIn("readiness: data_needs_human", text)
        self.assertIn("formats not read: 1", text)

    def test_every_finding_still_counts(self):
        for key, label in (("names_disagreed", "disagreed"),
                           ("names_not_checked", "not checked"),
                           ("conversions_needed", "conversions outstanding")):
            with self.subTest(key=key):
                text = self.verdict({key: 1})
                self.assertIn("readiness: data_needs_human", text)
                self.assertIn(f"{label}: 1", text)

    def test_only_the_findings_that_fired_are_listed(self):
        # Five counts on one line put the number that mattered mid-line
        # among four zeros, and wrapped between a name and its number.
        text = self.verdict({"names_total": 3, "names_disagreed": 1})
        self.assertIn("disagreed: 1", text)
        for absent in ("not checked: 0", "conversions outstanding: 0",
                       "duplicate file groups: 0", "formats not read: 0"):
            self.assertNotIn(absent, text)

    def test_no_dta_says_there_is_nothing_to_harmonize(self):
        text = self.verdict({}, can_begin=False)
        self.assertIn("readiness: data_not_ready", text)
        self.assertIn("no .dta in Data/Stata", text)
        self.assertNotIn("harmonization_can_begin", text)

    def test_the_box_names_what_it_did_not_judge(self):
        """It judges data-check alone, and says so.

        The wording changed with the split: labels are no longer a row on
        the board above, they are the next phase, and the box has to stop
        pointing at a row that is not there.
        """
        text = self.verdict({"names_total": 1, "names_agreed": 1})
        self.assertIn("Documents have their own row", text)
        self.assertIn("Labels are not judged here", text)

    def test_the_box_prints_no_path_at_all(self):
        # It used to print the metadata folder under the word "reports",
        # while the run header printed a DIFFERENT folder under the same
        # word. One word named two places in one run, and folded inside a
        # border the path could not be selected or copied either.
        text = self.verdict({"names_total": 1, "names_agreed": 1})
        self.assertNotIn("reports:", text)
        self.assertNotIn("/x/meta", text)


class TestFiledCount(unittest.TestCase):
    """The board says how many documents actually moved."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def log(self, entries) -> Path:
        path = self.tmp / "doc_actions_X.log"
        path.write_text(json.dumps(entries))
        return path

    def test_a_live_filed_entry_counts(self):
        path = self.log([{"action": "filed", "mode": "live"},
                         {"action": "filed", "mode": "live"},
                         {"action": "needs_human", "mode": "live"}])
        self.assertEqual(run_readiness.filed_count(path), 2)

    def test_a_dry_run_entry_never_counts(self):
        # A dry run records its intended moves with the same action. Counting
        # those would report work that never happened.
        path = self.log([{"action": "filed", "mode": "dry_run"},
                         {"action": "filed", "mode": "dry_run"}])
        self.assertEqual(run_readiness.filed_count(path), 0)

    def test_no_log_and_a_broken_log_count_nothing(self):
        self.assertEqual(run_readiness.filed_count(None), 0)
        broken = self.tmp / "broken.log"
        broken.write_text("not json")
        self.assertEqual(run_readiness.filed_count(broken), 0)
        obj = self.tmp / "obj.log"
        obj.write_text('{"action": "filed"}')
        self.assertEqual(run_readiness.filed_count(obj), 0)


class TestConversionPromptState(unittest.TestCase):
    def test_a_missing_plan_asks_to_be_safe(self):
        needs, notes = run_readiness.conversion_prompt_state(None, None)
        self.assertTrue(needs)
        self.assertTrue(any("could not be read" in n for n in notes))

    def test_work_remaining_still_asks(self):
        plan = {"to_convert": ["a.sav"], "already_present": [],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertTrue(needs)

    def test_a_nesstar_only_plan_still_asks(self):
        """The container converts with Python, not the do-file, and the
        question covers it like any other source."""
        plan = {"to_convert": [], "to_convert_nesstar": ["survey.Nesstar"],
                "already_present": [], "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertTrue(needs)

    def test_a_clean_plan_with_a_recorded_conversion_skips(self):
        plan = {"to_convert": [], "already_present": ["a.sav", "b.sav"],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(
            plan, history(at=days_ago(7), converted_count=2))
        self.assertFalse(needs)
        text = " ".join(notes)
        # ASSERTION CHANGED. The notes used to repeat "nothing to convert:
        # N source dataset(s) already have their .dta". The step now prints
        # that as a status line above a list naming every one of those
        # files, so the note said the same thing a third time. What the
        # notes still owe the reader is the conversion history.
        self.assertIn("2 file(s) converted 7 days ago", text)
        self.assertIn("conversion_history.json", text)

    def test_a_clean_plan_without_history_says_so(self):
        plan = {"to_convert": [], "already_present": ["a.sav"],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertFalse(needs)
        self.assertTrue(any("outside this pipeline" in n for n in notes))

    def test_held_back_files_are_surfaced_even_when_skipping(self):
        plan = {"to_convert": [], "already_present": ["a.sav"],
                "held_back": ["odd.sav"]}
        needs, notes = run_readiness.conversion_prompt_state(plan, None)
        self.assertFalse(needs)
        self.assertTrue(any("held back" in n for n in notes))

    def test_history_is_mentioned_when_work_remains(self):
        plan = {"to_convert": ["new.sav"], "already_present": ["a.sav"],
                "held_back": []}
        needs, notes = run_readiness.conversion_prompt_state(
            plan, history(at=days_ago(1), converted_count=1))
        self.assertTrue(needs)
        self.assertTrue(any("yesterday" in n for n in notes))

    def test_ago_wording(self):
        self.assertIn("today", run_readiness._ago(days_ago(0)))
        self.assertIn("yesterday", run_readiness._ago(days_ago(1)))
        self.assertIn("7 days ago", run_readiness._ago(days_ago(7)))
        self.assertEqual(run_readiness._ago(None), "at an unrecorded time")
        self.assertEqual(run_readiness._ago("not-a-date"), "on not-a-date")


class TestTheAgentOffer(unittest.TestCase):
    """When the data agent is put in front of a person.

    It sits after the data checks and BEFORE doc-review spends anything.
    The document agent left this gate: run_full asks its own agent
    question in-flow, beside the per-action approvals.
    """

    def reason(self, no_chat=False, backend="wb_gateway") -> str:
        return run_readiness.agent_offer_reason(no_chat, backend)

    def test_the_run_no_longer_offers_a_document_agent(self) -> None:
        """The question moved into doc-review itself. A second offer here
        would ask about the same screen twice in a row."""
        source = Path(run_readiness.__file__).read_text()
        self.assertNotIn('offer_agent("documents")', source)
        self.assertIn("Spawn the doc-check agent?",
                      (Path(run_readiness.__file__).resolve().parents[1]
                       / "docreview" / "doc_check.py").read_text())

    def test_a_backend_and_no_flag_means_offer_it(self) -> None:
        self.assertEqual("", self.reason())

    def test_the_final_chat_call_matches_the_signature(self) -> None:
        """The regression this pins: build_chat_command gained a required
        with_docs parameter while the end-of-run call kept passing
        nothing, so every run that reached the final chat died on a
        TypeError. The no-argument call is the intended one (the final
        chat covers everything), so the parameter must keep a default."""
        source = Path(run_readiness.__file__).read_text()
        self.assertIn("def build_chat_command(with_docs: bool = True)",
                      source)

    def test_pywin32_is_a_windows_dependency(self) -> None:
        """The bank laptops block PowerShell (Constrained Language Mode)
        and the Script Host (application control policy), so the Python
        COM driver is the one Office route left, and the first-run setup
        must install it there. Never here: pywin32 does not exist off
        Windows."""
        source = Path(run_readiness.__file__).read_text()
        self.assertIn('REQUIRED_PACKAGES["win32com"] = "pywin32"', source)
        block = source.split('if sys.platform == "win32":', 1)[1][:600]
        self.assertIn('REQUIRED_PACKAGES["win32com"]', block)
        if sys.platform != "win32":
            self.assertNotIn("win32com", run_readiness.REQUIRED_PACKAGES)

    def test_the_dry_run_planner_reads_the_pipelines_metadata(self) -> None:
        """Without --metadata-dir the planner looks for the Nesstar
        receipt in the old ai_run default and re-offers containers the
        pipeline already converted."""
        source = Path(run_readiness.__file__).read_text()
        block = source.split('"conversion plan (dry run)"', 1)[1][:400]
        self.assertIn('"--metadata-dir", str(metadata_dir)', block)

    def test_a_waived_document_is_settled_on_the_board(self) -> None:
        """The board and the doc-check screen print in the same run; they
        must not disagree about who still needs a person."""
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "review_table.csv"
            csv_path.write_text(
                "original_filename,recommended_action,blocking_conditions,"
                "evidence_summary\n"
                "empty.pdf,needs_human,,unreadable\n"
                "q.pdf,auto_file,,\n")
            mark, finding, detail = run_readiness.doc_review_row(
                csv_path, None, waived={"empty.pdf"})
        self.assertEqual("ok", mark)
        self.assertIn("0 need a person", finding)
        self.assertIn("1 waived", finding)
        self.assertEqual([], detail)

    def test_a_nesstar_row_prints_as_a_conversion_not_held_back(self) -> None:
        """The container the run is about to convert must not read as
        "held back for a person" under a status line that counts it as
        work to do."""
        rows = [{"source_file": "x/survey.Nesstar", "action": "convert_nesstar",
                 "note": "converted with Python", "matched_stata_file": "",
                 "expected_stata_file": ""},
                {"source_file": "x/old.Nesstar",
                 "action": "already_converted_from_nesstar",
                 "note": "receipt matches", "matched_stata_file": "",
                 "expected_stata_file": ""}]
        items = run_readiness.conversion_items(rows)
        sentences = [sentence for sentence, _, _ in items]
        self.assertIn("Convert survey.Nesstar with Python "
                      "(nesstar-converter), one .dta per dataset inside it.",
                      sentences)
        self.assertIn("old.Nesstar is already converted from this container.",
                      sentences)
        # The pending conversion sorts first, styled like the others.
        self.assertTrue(sentences[0].startswith("Convert survey.Nesstar"))
        self.assertEqual("bold cyan", items[0][1])
        self.assertNotIn("held back", " ".join(sentences))

    def test_the_data_side_consents_are_logged(self) -> None:
        """The conversion decline and both agent answers reach the data
        log. Source-level, like the pins above: these lines live inside
        main and cannot be called without a survey and a keyboard."""
        source = Path(run_readiness.__file__).read_text()
        self.assertIn('data_consent("convert into Data/Stata", False)',
                      source)
        self.assertIn('data_consent("open the data check agent", False)',
                      source)
        self.assertIn('data_consent("open the data check agent", True)',
                      source)

    def test_doc_review_is_launched_with_the_metadata_dir(self) -> None:
        """The harmonization-prep gate reads doc_log.jsonl from the
        metadata folder. run_full writes it wherever --metadata-dir
        says, so the pipeline must pass that flag or the gate reads
        doc-review as never run."""
        source = Path(run_readiness.__file__).read_text()
        self.assertIn('"--metadata-dir", str(metadata_dir),', source)

    def test_no_chat_turns_it_off(self) -> None:
        self.assertEqual("--no-chat was given", self.reason(no_chat=True))

    def test_no_backend_means_there_is_nothing_to_talk_to(self) -> None:
        """Asked nothing, because the agent could not run on a yes."""
        self.assertEqual("no model backend", self.reason(backend=None))

    def test_the_flag_is_the_first_reason_given(self) -> None:
        """Both true. The flag is the one the person chose, so it is the
        one they are told about."""
        self.assertEqual("--no-chat was given",
                         self.reason(no_chat=True, backend=None))

    def test_a_clean_survey_is_still_offered_the_agent(self) -> None:
        """Nothing to fix is not a reason to withhold it. A person may
        want to ask what the run found."""
        self.assertEqual("", self.reason())


class TestTheAgentBoxSaysHowToLeave(unittest.TestCase):
    """The one line in that box a person cannot work out for themselves.

    Somebody who does not know opens the agent, finishes, and then sits at
    a prompt wondering whether closing the window loses the run.
    """

    # CHANGED (2026-11-20): the box tells people to press Enter in the
    # empty chat box. The owner asked on 2026-11-19 that every chat ends
    # the same way. These two tests asserted the word exit before.

    def test_enter_is_what_the_chat_actually_accepts(self) -> None:
        """The box tells people to press Enter in the empty box. This
        checks that the chat ends on an empty message, so the instruction
        cannot rot. The words exit and quit still end it."""
        import readiness_chat
        self.assertTrue(readiness_chat.is_chat_end(""))
        for word in ("exit", "quit", "EXIT", "Quit"):
            self.assertTrue(readiness_chat.is_chat_end(word), word)
        for text in ("usage", "tokens", "exit now", "which file?"):
            self.assertFalse(readiness_chat.is_chat_end(text), text)

    def test_the_run_tells_people_to_press_enter(self) -> None:
        source = Path(run_readiness.__file__).read_text(encoding="utf-8")
        self.assertIn('"Press Enter in the empty chat box when you are '
                      'done. When "', source)
        self.assertNotIn("Type exit in the agent", source)


class TestTheBoardAgreesWithDataCheck(unittest.TestCase):
    """The board and data-check's own tally must say the same thing.

    They did not. The board said "12 names, 0 agreed" and the verdict box
    printed right underneath it said "every dataset agrees". Both were
    true and together they made no sense, so the phrase now comes from one
    function that both callers use.
    """

    def phrase(self, counts: dict) -> str:
        return run_readiness._compared_phrase(counts)

    def test_nothing_compared_does_not_read_as_a_failure(self) -> None:
        self.assertEqual("12 single files, nothing to compare",
                         self.phrase({"names_total": 12, "names_compared": 0,
                                      "names_agreed": 0,
                                      "names_nothing_to_compare": 12}))

    def test_a_real_comparison_still_says_agreed(self) -> None:
        self.assertEqual("3 agreed",
                         self.phrase({"names_compared": 3, "names_agreed": 3}))

    def test_it_is_the_same_phrase_data_check_prints(self) -> None:
        """One function, so the two can never drift apart again."""
        sys.path.insert(0, str(run_readiness.CODES / "datacheck"))
        import data_check  # noqa: PLC0415

        for counts in (
            {"names_total": 12, "names_compared": 0, "names_agreed": 0,
             "names_nothing_to_compare": 12},
            {"names_total": 3, "names_compared": 3, "names_agreed": 3},
            {"names_total": 5, "names_compared": 4, "names_agreed": 3,
             "names_disagreed": 1, "names_nothing_to_compare": 1},
            {"names_total": 2, "names_compared": 0, "names_not_checked": 2},
            {"names_total": 4, "names_agreed": 3, "names_disagreed": 1},
        ):
            self.assertEqual(data_check.compared_phrase(counts),
                             self.phrase(counts), counts)


class TestTheReadinessBoardScope(unittest.TestCase):
    def setUp(self) -> None:
        run_readiness._BOARD.clear()
        self.addCleanup(run_readiness._BOARD.clear)

    def test_a_re_run_keeps_the_step_in_its_own_place(self) -> None:
        """data-check runs again after a conversion and again after the
        agent. Removing its row and appending a new one put it below
        doc-review, and a board that reorders itself reads as if the steps
        ran in that order."""
        run_readiness.board_row("review", "data-check", "first", "1s")
        run_readiness.board_row("skip", "conversion", "nothing", "")
        run_readiness.board_row("ok", "doc-review", "4 documents", "2s")
        run_readiness.board_replace("ok", "data-check", "second", "3s")
        self.assertEqual(["data-check", "conversion", "doc-review"],
                         [row[1] for row in run_readiness._BOARD])
        self.assertEqual("second", run_readiness._BOARD[0][2])

    def test_a_step_that_never_ran_is_appended(self) -> None:
        run_readiness.board_row("ok", "data-check", "x", "")
        run_readiness.board_replace("ok", "doc-review", "y", "")
        self.assertEqual(["data-check", "doc-review"],
                         [row[1] for row in run_readiness._BOARD])


class TestMasterRootedEntry(unittest.TestCase):
    """main() climbs from the master folder to the survey folder.

    The climb must happen BEFORE find_work_folder runs, or Work is
    created inside the master folder. The run is stopped at the first
    subprocess step, because everything under test has happened by then.
    """

    class Stop(Exception):
        pass

    def setUp(self) -> None:
        # resolve() so the paths compare equal to main's own resolved
        # survey path on macOS, where /var is a link to /private/var.
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.container = self.tmp / "IND_1999_EUS"
        self.master = self.container / "IND_1999_EUS_V01_M"
        (self.master / "Data" / "Stata").mkdir(parents=True)
        self.harm = self.container / "IND_1999_EUS_V01_M_V01_A_GLD"
        self.harm.mkdir()
        ui.force_plain()

    def start(self, root: Path) -> tuple[list, str]:
        calls: list = []

        def fake_run_step(name, cmd, **kwargs):
            calls.append((name, [str(part) for part in cmd]))
            raise self.Stop()

        out = io.StringIO()
        argv = ["run_readiness.py", str(root)]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(run_readiness, "ensure_dependencies"), \
                mock.patch.object(run_readiness, "detect_model_backend",
                                  return_value="wb_gateway"), \
                mock.patch.object(run_readiness, "run_step",
                                  side_effect=fake_run_step), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(self.Stop):
                run_readiness.main()
        return calls, out.getvalue()

    def test_a_master_rooted_start_never_creates_work_in_the_master(self):
        calls, text = self.start(self.master)
        self.assertIn("the given folder is the master folder; using its "
                      "parent IND_1999_EUS as the survey folder", text)
        self.assertEqual(str(self.container), calls[0][1][1])
        expected = (self.harm / "Work" / run_readiness.OUT_DIRNAME
                    / "metadata")
        self.assertTrue(expected.is_dir())
        self.assertFalse((self.master / "Work").exists())

    def test_a_survey_rooted_start_is_unchanged(self):
        calls, text = self.start(self.container)
        self.assertNotIn("as the survey folder", text)
        self.assertEqual(str(self.container), calls[0][1][1])
        expected = (self.harm / "Work" / run_readiness.OUT_DIRNAME
                    / "metadata")
        self.assertTrue(expected.is_dir())
        self.assertFalse((self.master / "Work").exists())


class TestNothingToConvertNeverCallsTheDataReady(unittest.TestCase):
    """The conversion line spoke for data-check and contradicted it.

    A run with nothing left to convert printed "the data is ready" from the
    conversion plan alone, while data-check had just counted unreadable
    formats. The verdict at the end then said a person was needed, from the
    same report. The line now speaks for the conversion only, and names the
    board's own finding whenever data-check flagged something.
    """

    CLEAN = {"status": "success", "harmonization_can_begin": True,
             "counts": {"names_total": 15}}
    FLAGGED = {"status": "completed_with_findings",
               "harmonization_can_begin": True,
               "counts": {"names_total": 15, "formats_not_read": 3}}

    def test_a_clean_report_gets_one_line_and_no_verdict(self) -> None:
        lines = run_readiness.nothing_to_convert_lines(self.CLEAN, 0)
        self.assertEqual(["every source file already has its .dta."], lines)

    def test_open_findings_are_named_with_the_boards_own_words(self) -> None:
        lines = run_readiness.nothing_to_convert_lines(self.FLAGGED, 1)
        self.assertEqual(2, len(lines))
        _, finding = run_readiness.data_check_row(self.FLAGGED, 1)
        self.assertIn(finding, lines[1])
        self.assertIn("3 formats not read", lines[1])

    def test_a_failed_check_is_said_plainly(self) -> None:
        lines = run_readiness.nothing_to_convert_lines(None, 2)
        self.assertIn("did not finish", lines[1])

    def test_the_run_prints_through_the_helper(self) -> None:
        """A static guard: the conversion step has no runtime test, so the
        source must route the nothing-to-convert line through the helper."""
        source = Path(run_readiness.__file__).read_text(encoding="utf-8")
        self.assertIn('nothing_to_convert_lines(accepted["report"], code)',
                      source)
        self.assertNotIn('"the data is ready."', source)

    def test_no_case_ever_says_ready(self) -> None:
        for report, code in ((self.CLEAN, 0), (self.FLAGGED, 1), (None, 2)):
            text = " ".join(run_readiness.nothing_to_convert_lines(report, code))
            self.assertNotRegex(text.lower(), r"\bis ready\b|\bready\.", text)


if __name__ == "__main__":
    unittest.main()

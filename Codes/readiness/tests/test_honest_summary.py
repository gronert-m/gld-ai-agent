#!/usr/bin/env python3
"""Tests for the honest closing board in run_readiness.

The next-step line is a claim that both checks are settled. These tests
prove the claim in both directions: a settled run still gets the line,
and an unsettled run gets the review instruction with the pending items.
The builders are pure functions, so no survey, no subprocess and no
terminal is needed, except where a test writes real files to prove the
waiver hashing and the untouched logs.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_readiness


def clean_report(**over) -> dict:
    """A fresh data-check report with nothing pending."""
    report = {
        "status": "success",
        "harmonization_can_begin": True,
        "counts": {"names_disagreed": 0, "names_not_checked": 0,
                   "conversions_needed": 0, "duplicate_file_groups": 0,
                   "formats_not_read": 0},
    }
    report.update(over)
    return report


def proceed_screen(**over) -> dict:
    """A doc-check screen that ended PROCEED with nothing open."""
    screen = {"state": "PROCEED", "reasons": [], "rows": []}
    screen.update(over)
    return screen


NO_ACTIONS = {"state": "PROCEED", "actions": []}


class TestDataPendingItems(unittest.TestCase):
    def test_a_settled_report_has_no_items(self):
        self.assertEqual(
            run_readiness.data_pending_items(clean_report(), []), [])

    def test_no_fresh_report_is_pending(self):
        items = run_readiness.data_pending_items(None, [])
        self.assertEqual(len(items), 1)
        self.assertIn("no fresh report this run", items[0])

    def test_nothing_delivered_is_pending(self):
        items = run_readiness.data_pending_items(
            clean_report(status="no_source_datasets",
                         harmonization_can_begin=False), [])
        self.assertEqual(len(items), 1)
        self.assertIn("nothing delivered yet", items[0])

    def test_no_dta_is_pending(self):
        items = run_readiness.data_pending_items(
            clean_report(harmonization_can_begin=False), [])
        self.assertEqual(items, ["no .dta in Data/Stata, so there is "
                                 "nothing to harmonize yet"])

    def test_every_open_count_becomes_one_item(self):
        report = clean_report(status="completed_with_findings")
        report["counts"] = {"names_disagreed": 1, "names_not_checked": 2,
                            "conversions_needed": 3,
                            "duplicate_file_groups": 4, "formats_not_read": 5}
        items = run_readiness.data_pending_items(report, [])
        self.assertEqual(len(items), 5)
        self.assertIn("1 dataset name(s) disagreed between the copies", items)
        self.assertIn("2 dataset name(s) were not checked", items)
        self.assertIn("3 file(s) still need converting", items)
        self.assertIn("4 duplicate file group(s) in the data folders", items)
        self.assertIn("5 format(s) no reader could open", items)

    def test_the_report_status_is_the_last_word(self):
        # The same rule data_check_row follows: the closing must never
        # read as settled over a report whose own status says findings,
        # even when every count this module knows reads zero.
        items = run_readiness.data_pending_items(
            clean_report(status="completed_with_findings"), [])
        self.assertEqual(len(items), 1)
        self.assertIn("data-check reports findings", items[0])

    def test_a_failed_conversion_adds_its_finding(self):
        board = [("FAIL", "conversion", "Stata exited with code 601", "3s")]
        items = run_readiness.data_pending_items(clean_report(), board)
        self.assertEqual(items,
                         ["the conversion failed: Stata exited with code 601"])

    def test_a_review_conversion_adds_no_duplicate_item(self):
        # The review mark always repeats a count the report already put
        # on the list, so it must not appear twice.
        report = clean_report(status="completed_with_findings")
        report["counts"]["conversions_needed"] = 2
        board = [("review", "conversion",
                  "Stata exited 0, but 2 file(s) still need converting", "3s")]
        items = run_readiness.data_pending_items(report, board)
        self.assertEqual(items, ["2 file(s) still need converting"])


class TestDocPendingItems(unittest.TestCase):
    def test_a_proceed_screen_with_nothing_open_has_no_items(self):
        items = run_readiness.doc_pending_items(
            True, [], proceed_screen(), NO_ACTIONS, {})
        self.assertEqual(items, [])

    def test_not_run_reads_the_reason_from_the_board(self):
        board = [("skip", "doc-review", "not confirmed", "")]
        items = run_readiness.doc_pending_items(False, board, None, None, {})
        self.assertEqual(items, ["the documents were not classified this "
                                 "run: not confirmed"])

    def test_not_run_without_a_board_row_still_says_so(self):
        items = run_readiness.doc_pending_items(False, [], None, None, {})
        self.assertEqual(len(items), 1)
        self.assertIn("were not classified this run", items[0])

    def test_a_run_without_a_fresh_screen_is_pending(self):
        items = run_readiness.doc_pending_items(True, [], None, None, {})
        self.assertEqual(len(items), 1)
        self.assertIn("no fresh doc-check screen", items[0])

    def test_a_blocked_state_carries_its_reasons(self):
        screen = proceed_screen(state="BLOCKED",
                                reasons=["duplicate proposed filenames"])
        items = run_readiness.doc_pending_items(
            True, [], screen, NO_ACTIONS, {})
        self.assertEqual(items, ["the doc check ended BLOCKED: duplicate "
                                 "proposed filenames"])

    def test_review_names_the_files_that_need_a_person(self):
        screen = proceed_screen(
            state="REVIEW", reasons=["2 file(s) need a person"],
            rows=[{"file": "a.pdf", "action": "HR"},
                  {"file": "b.pdf", "action": "HR"},
                  {"file": "c.pdf", "action": "AF"}])
        items = run_readiness.doc_pending_items(
            True, [], screen, NO_ACTIONS, {})
        self.assertIn("the doc check ended REVIEW: 2 file(s) need a person",
                      items)
        self.assertIn("the file(s) that need a person: a.pdf, b.pdf", items)

    def test_open_proposed_actions_keep_a_proceed_screen_pending(self):
        # A person can decline every filing: the state reads PROCEED and
        # the offers stay open. The closing must not call that settled.
        proposed = {"state": "PROCEED",
                    "actions": [{"n": 1, "kind": "rename"}]}
        items = run_readiness.doc_pending_items(
            True, [], proceed_screen(), proposed, {})
        self.assertEqual(items, ["1 proposed action(s) are still open; "
                                 "see proposed_actions.json"])

    def test_a_fully_waived_screen_is_settled(self):
        # A waived file carries action WA, not HR, and adds no reason, so
        # a survey whose every remaining finding is waived ends PROCEED
        # and the closing reads it as settled.
        screen = proceed_screen(rows=[{"file": "scan.pdf", "action": "WA"}])
        items = run_readiness.doc_pending_items(
            True, [], screen, NO_ACTIONS, {})
        self.assertEqual(items, [])

    # CHANGED (2026-10-27, check audit): the item said that the waiver is
    # void. The waiver of a changed file still counts now, and the item is
    # its flag. The owner's rule of 2026-10-17: a record follows its file.
    def test_a_void_waiver_is_listed_with_its_old_reason(self):
        items = run_readiness.doc_pending_items(
            True, [], proceed_screen(), NO_ACTIONS,
            {"scan.pdf": "the scan is legible enough"})
        self.assertEqual(items, ["scan.pdf changed after your waiver, and "
                                 "the waiver still counts; it said: the scan "
                                 "is legible enough"])

    def test_a_failed_filing_is_listed_from_the_board(self):
        board = [("FAIL", "doc-review",
                  "3 document(s): 2 can be filed, 0 need a person; "
                  "a file failed to move", "9s")]
        items = run_readiness.doc_pending_items(
            True, board, proceed_screen(), NO_ACTIONS, {})
        self.assertEqual(len(items), 1)
        self.assertIn("a file failed to move", items[0])


class TestClosingLines(unittest.TestCase):
    # ASSERTION CHANGED (2026-09-18, no workbook). The line named "the
    # variable and category profile", a step prep no longer runs. It now
    # names the four steps prep runs.
    NEXT = ("next: harmonization-prep GEO_2024_LFS for the label check, "
            "the variable labels, the dataset classification and the "
            "assembly")

    def test_both_settled_prints_the_next_line_exactly_as_today(self):
        lines = run_readiness.closing_lines([], [], "GEO_2024_LFS")
        self.assertEqual(lines, [(self.NEXT, "dim")])

    def test_doc_pending_prints_the_doc_instruction(self):
        lines = run_readiness.closing_lines(
            ["the documents were not classified this run: not confirmed"],
            [], "GEO_2024_LFS")
        texts = [text for text, _ in lines]
        self.assertEqual(texts[0], "Not ready for harmonization-prep. "
                                   "Please review the doc check for the "
                                   "pending issues:")
        self.assertEqual(texts[1], "  - the documents were not classified "
                                   "this run: not confirmed")
        self.assertNotIn(self.NEXT, texts)

    def test_data_pending_prints_the_data_twin(self):
        lines = run_readiness.closing_lines(
            [], ["2 file(s) still need converting"], "GEO_2024_LFS")
        texts = [text for text, _ in lines]
        self.assertEqual(texts[0], "Not ready for harmonization-prep. "
                                   "Please review the data check for the "
                                   "pending issues:")
        self.assertEqual(texts[1], "  - 2 file(s) still need converting")
        self.assertNotIn(self.NEXT, texts)

    def test_both_pending_lists_documents_first(self):
        lines = run_readiness.closing_lines(
            ["the doc check ended REVIEW: no questionnaire"],
            ["2 file(s) still need converting"], "GEO_2024_LFS")
        texts = [text for text, _ in lines]
        self.assertNotIn(self.NEXT, texts)
        doc_at = texts.index("Not ready for harmonization-prep. Please "
                             "review the doc check for the pending issues:")
        data_at = texts.index("Please review the data check too, for the "
                              "pending issues:")
        self.assertLess(doc_at, data_at)
        self.assertLess(texts.index("  - the doc check ended REVIEW: no "
                                    "questionnaire"), data_at)
        self.assertIn("  - 2 file(s) still need converting",
                      texts[data_at:])

    def test_the_headers_are_styled_and_the_items_are_plain(self):
        lines = run_readiness.closing_lines(["a doc item"], ["a data item"],
                                            "GEO_2024_LFS")
        for text, style in lines:
            if text.startswith("  - "):
                self.assertEqual(style, "")
            else:
                self.assertEqual(style, "yellow")

    def test_the_typical_declined_doc_run_end_to_end(self):
        # The proposal's first shape: data settled, documents never
        # classified. The builders and the closing agree without a
        # survey folder.
        board = [("ok", "data-check", "4 names, 4 agreed", "2s"),
                 ("skip", "conversion", "nothing left to convert", ""),
                 ("skip", "doc-review", "no model backend", "")]
        doc_items = run_readiness.doc_pending_items(
            False, board, None, None, {})
        data_items = run_readiness.data_pending_items(clean_report(), board)
        lines = run_readiness.closing_lines(doc_items, data_items,
                                            "GEO_2024_LFS")
        texts = [text for text, _ in lines]
        self.assertNotIn(self.NEXT, texts)
        self.assertEqual(texts, [
            "Not ready for harmonization-prep. Please review the doc "
            "check for the pending issues:",
            "  - the documents were not classified this run: "
            "no model backend",
        ])


class TestFreshJson(unittest.TestCase):
    def test_only_a_file_this_run_wrote_is_read(self):
        # The closing reads the doc-check screen and the proposed
        # actions through this rule, so a stale file from an earlier
        # run can never make a run look settled.
        import os
        import time
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc_check_screen.json"
            path.write_text('{"state": "PROCEED"}', encoding="utf-8")
            now = time.time()
            self.assertEqual(run_readiness.fresh_json(path, now - 1),
                             {"state": "PROCEED"})
            # A file written a minute before the step started is stale.
            os.utime(path, (now - 60, now - 60))
            self.assertIsNone(run_readiness.fresh_json(path, now))
            self.assertIsNone(
                run_readiness.fresh_json(Path(tmp) / "absent.json", now))


class TestVoidedWaiverNames(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.doc_dir = root / "survey" / "Doc"
        self.doc_dir.mkdir(parents=True)
        self.meta = root / "metadata"
        self.meta.mkdir()

    def waive(self, name: str, sha256: str, reason: str) -> None:
        path = self.meta / "waivers.json"
        blob = json.loads(path.read_text()) if path.exists() \
            else {"waivers": []}
        blob["waivers"].append({"target": f"Doc/{name}", "sha256": sha256,
                                "reason": reason})
        path.write_text(json.dumps(blob), encoding="utf-8")

    def sha_of(self, name: str) -> str:
        import hashlib
        return hashlib.sha256(
            (self.doc_dir / name).read_bytes()).hexdigest()

    def test_a_changed_file_voids_its_waiver(self):
        (self.doc_dir / "scan.pdf").write_bytes(b"old bytes")
        self.waive("scan.pdf", self.sha_of("scan.pdf"), "legible enough")
        (self.doc_dir / "scan.pdf").write_bytes(b"new bytes")
        self.assertEqual(
            run_readiness.voided_waiver_names(self.meta, self.doc_dir),
            {"scan.pdf": "legible enough"})

    def test_an_unchanged_file_keeps_its_waiver(self):
        (self.doc_dir / "scan.pdf").write_bytes(b"same bytes")
        self.waive("scan.pdf", self.sha_of("scan.pdf"), "legible enough")
        self.assertEqual(
            run_readiness.voided_waiver_names(self.meta, self.doc_dir), {})

    def test_a_filed_file_is_not_called_void(self):
        # Filing removes the file from the top of Doc legitimately, so
        # its waiver is settled work, never a dead decision.
        self.waive("gone.pdf", "0" * 64, "legible enough")
        self.assertEqual(
            run_readiness.voided_waiver_names(self.meta, self.doc_dir), {})

    def test_a_missing_or_broken_waivers_file_names_nothing(self):
        self.assertEqual(
            run_readiness.voided_waiver_names(self.meta, self.doc_dir), {})
        (self.meta / "waivers.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(
            run_readiness.voided_waiver_names(self.meta, self.doc_dir), {})

    # Added 2026-10-27 (check audit): the board reads a waiver on a file
    # that the intake took from Doc/Technical, the same as the doc check.
    def test_a_waiver_in_technical_counts_on_the_board(self):
        technical = self.doc_dir / "Technical"
        technical.mkdir()
        (technical / "raw scan.pdf").write_bytes(b"old bytes")
        import hashlib
        digest = hashlib.sha256(b"old bytes").hexdigest()
        path = self.meta / "waivers.json"
        path.write_text(json.dumps({"waivers": [
            {"target": "Doc/Technical/raw scan.pdf", "sha256": digest,
             "reason": "legible enough"}]}), encoding="utf-8")
        self.assertEqual({"raw scan.pdf"}, run_readiness.active_waiver_names(
            self.meta, self.doc_dir))
        self.assertEqual({}, run_readiness.voided_waiver_names(
            self.meta, self.doc_dir))
        (technical / "raw scan.pdf").write_bytes(b"new bytes")
        # CHANGED (2026-10-27, check audit): the changed file lost its
        # waiver (set()). The waiver stays active now, and the file is
        # named as changed. The owner's rule of 2026-10-17: a record
        # follows its file, with a flag.
        self.assertEqual({"raw scan.pdf"}, run_readiness.active_waiver_names(
            self.meta, self.doc_dir))
        self.assertEqual({"raw scan.pdf": "legible enough"},
                         run_readiness.voided_waiver_names(
                             self.meta, self.doc_dir))

    def test_a_waiver_on_an_archived_document_does_not_count(self):
        archive = self.doc_dir / "Technical" / "Archive"
        archive.mkdir(parents=True)
        (archive / "old.pdf").write_bytes(b"bytes")
        import hashlib
        path = self.meta / "waivers.json"
        path.write_text(json.dumps({"waivers": [
            {"target": "Doc/Technical/Archive/old.pdf",
             "sha256": hashlib.sha256(b"bytes").hexdigest(),
             "reason": "set aside"}]}), encoding="utf-8")
        self.assertEqual(set(), run_readiness.active_waiver_names(
            self.meta, self.doc_dir))


class TestTheGateInputsAreUntouched(unittest.TestCase):
    def test_the_closing_builders_write_nothing(self):
        # The harmonization-prep gate reads data_log.jsonl and
        # doc_log.jsonl. The closing is display only, so building every
        # list must leave both logs, the waivers and the doc outputs
        # byte for byte as they were.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "metadata"
            meta.mkdir()
            doc_dir = root / "survey" / "Doc"
            doc_dir.mkdir(parents=True)
            (doc_dir / "scan.pdf").write_bytes(b"bytes")
            files = {
                meta / "data_log.jsonl":
                    b'{"event": "run", "state": "success"}\n',
                meta / "doc_log.jsonl":
                    b'{"event": "run", "state": "PROCEED"}\n',
                meta / "waivers.json":
                    json.dumps({"waivers": [{"target": "Doc/scan.pdf",
                                             "sha256": "0" * 64,
                                             "reason": "old"}]}).encode(),
            }
            for path, content in files.items():
                path.write_bytes(content)
            voided = run_readiness.voided_waiver_names(meta, doc_dir)
            doc_items = run_readiness.doc_pending_items(
                True, [("review", "doc-review", "1 need a person", "")],
                {"state": "REVIEW", "reasons": ["1 file(s) need a person"],
                 "rows": [{"file": "scan.pdf", "action": "HR"}]},
                {"actions": [{"n": 1}]}, voided)
            data_items = run_readiness.data_pending_items(
                clean_report(status="completed_with_findings"),
                [("FAIL", "conversion", "Stata exited with code 1", "")])
            run_readiness.closing_lines(doc_items, data_items, "SURVEY")
            self.assertTrue(doc_items and data_items)
            for path, content in files.items():
                self.assertEqual(path.read_bytes(), content, path.name)


if __name__ == "__main__":
    unittest.main()

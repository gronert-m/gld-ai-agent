from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import label_summary
import ui


class TestLabelSummary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.datasets = [self.root / f"Block53-sch10-Persons-daily-activity-{n}.dta" for n in (1, 2)]
        self.report = self.root / "metadata" / "label-summary.md"
        self.screen = label_summary.LabelSummary(self.datasets, self.report, "IND_1999_EUS")
        ui.force_plain()

    def render(self, method, width=80):
        buffer = io.StringIO()
        with mock.patch.object(label_summary.shutil, "get_terminal_size", return_value=os.terminal_size((width, 24))), \
                contextlib.redirect_stdout(buffer):
            method()
        return buffer.getvalue()

    def checked(self, index=0, records=None):
        self.screen.checked(self.datasets[index], {"variables": records or [], "counts": {}},
                            self.root / "metadata" / "file with spaces", None)

    def test_independent_gaps_and_text_codes_preserve_identifiers(self):
        self.checked(records=[
            {"variable": "both", "needs_variable_label": True, "needs_value_labels": True},
            {"variable": "text_id", "needs_variable_label": True, "needs_value_labels": True,
             "needs_encoding": True, "status": "no_variable_label"},
            {"variable": "legacy_text", "status": "string_coded"},
        ])
        self.checked(index=1)
        output = self.render(self.screen.show_checks)
        self.assertIn("metadata/label-summary.md", output)
        row = next(line for line in output.splitlines() if line.strip().startswith("D01"))
        self.assertEqual(["2", "1", "2", "review"], row.split()[-4:])
        # CHANGED (2026-10-02, the ready-items build): the screen said no
        # word "encode". The owner asked why "labels of some variables are
        # text, when they are numeric ... Maybe it just means there is no
        # label?". The approved words split the note: "destring" for text
        # that looks like numbers, and "encode" for text codes such as M/F.
        # The screen must say it is a note, not a missing label, and it
        # must not tell the person to encode by itself, without the kind.
        self.assertIn(label_summary.TEXT_LINE, output)
        self.assertIn(label_summary.TEXT_KINDS_LINE, output)
        self.assertIn("It is a note, not a missing label.", output)
        self.assertNotIn("text codes;", output)
        report = self.report.read_text()
        self.assertIn("text\\_id", report)
        self.assertIn("legacy\\_text", report)

    def test_the_report_names_the_kind_of_each_text_variable(self):
        self.checked(records=[
            {"variable": "age_txt", "status": "string_coded",
             "needs_encoding": True, "text_kind": "numbers_as_text",
             "observed_values": ["15", "16"]},
            {"variable": "sex", "status": "string_coded",
             "needs_encoding": True, "text_kind": "text_codes",
             "observed_values": ["F", "M"]},
            # A summary written before 2026-10-02 has no text_kind: its
            # observed values decide.
            {"variable": "old_code", "status": "string_coded",
             "observed_values": ["01", "02"]},
            {"variable": "old_text", "status": "string_coded",
             "observed_values": ["A", "1"]},
        ])
        self.render(self.screen.show_checks)
        report = self.report.read_text()
        self.assertIn("Stored as text, the values look like numbers (destring; "
                      "a note, not a missing label): age\\_txt, old\\_code", report)
        self.assertIn("Stored as text codes such as M/F (encode; a note, not a "
                      "missing label): sex, old\\_text", report)
        self.assertNotIn("Text codes to review", report)
        self.assertIn("It is a note, not a missing label.", report)

    def test_zero_and_failed_check_are_distinct(self):
        self.checked()
        self.screen.failed_check(self.datasets[1], "PermissionError: busy file")
        output = self.render(self.screen.show_checks)
        first = next(line for line in output.splitlines() if line.strip().startswith("D01"))
        second = next(line for line in output.splitlines() if line.strip().startswith("D02"))
        self.assertEqual(["0", "0", "0", "ok"], first.split()[-4:])
        self.assertEqual(["-", "-", "-", "FAIL"], second.split()[-4:])
        self.assertIn("PermissionError: busy file", self.report.read_text())

    def test_plain_tables_fit_and_similar_long_names_keep_distinct_keys(self):
        for dataset in self.datasets:
            self.screen.proposed(dataset, {"status": "proposals_written", "proposals_sure": [{}],
                                           "proposals_unsure": [{}, {}], "cache_hits": 1})
        for width in (80, 60):
            with self.subTest(width=width):
                output = self.render(self.screen.show_proposals, width)
                self.assertTrue(all(len(line) <= width for line in output.splitlines()), output)
                self.assertIn("D01", output)
                self.assertIn("D02", output)
        report = self.report.read_text()
        for dataset in self.datasets:
            self.assertIn(dataset.name, report)

    def test_statuses_do_not_claim_success_or_zero_for_failed_work(self):
        expected = {"proposals_ready": "proposals", "nothing_found": "none found",
                    "nothing_to_propose": "no eligible gaps", "no_readable_documents": "no readable docs",
                    "model_call_failed": "FAILED", "model_output_invalid": "invalid output",
                    "unexpected": "review status"}
        for status, result in expected.items():
            with self.subTest(status=status):
                self.screen.proposed(self.datasets[0], {"status": status, "errors": ["full diagnostic"]})
                output = self.render(self.screen.show_proposals)
                row = next(line for line in output.splitlines() if line.strip().startswith("D01"))
                self.assertIn(result, row)
                if status in {"no_readable_documents", "model_call_failed", "model_output_invalid", "unexpected"}:
                    self.assertEqual(["-", "-", "-"], row.split()[-3:])
                self.assertIn(label_summary._md(status), self.report.read_text())
                self.assertIn("full diagnostic", self.report.read_text())

    def test_the_failed_line_on_screen_says_why(self):
        """On the laptop the line said only 'See the summary for the
        error', and the reason stayed in label-summary.md."""
        flat = lambda text: "".join(text.split())  # noqa: E731 - wrap-proof
        cases = [
            ({"status": "model_call_failed",
              "errors": ["ModelCallError: bank gateway sign-in failed: token expired"]},
             "D02: label proposals FAILED. The model call failed: "
             "ModelCallError: bank gateway sign-in failed: token expired"),
            ({"status": "model_output_invalid",
              "errors": ["Your previous reply was not valid JSON",
                         "proposed_variable_label must be a non-empty string"]},
             "D02: label proposals FAILED. The model answer was invalid: "
             "proposed_variable_label must be a non-empty string"),
        ]
        for outcome, expected in cases:
            with self.subTest(status=outcome["status"]):
                output = self.render(lambda: self.screen.proposed(self.datasets[1], outcome))
                self.assertIn(flat(expected), flat(output))
        output = self.render(lambda: self.screen.failed_proposal(
            self.datasets[1], "UnicodeEncodeError: 'utf-8' codec can't encode character"))
        self.assertIn(flat("D02: label proposals FAILED. The step stopped: "
                           "UnicodeEncodeError: 'utf-8' codec can't encode character"),
                      flat(output))

    def test_a_long_error_is_cut_on_screen_and_kept_whole_in_the_file(self):
        error = "BadRequestError: Error code: 400 - " + "detail " * 300 + "LAST"
        output = self.render(lambda: self.screen.proposed(
            self.datasets[0], {"status": "model_call_failed", "errors": [error]}))
        self.assertIn("BadRequestError: Error code: 400", " ".join(output.split()))
        self.assertNotIn("LAST", output)
        self.assertLess(len(output), 500)
        self.assertIn("metadata/label-summary.md", output)
        self.assertIn("LAST", self.report.read_text())

    def test_a_thai_error_does_not_crash_a_cp1252_console(self):
        """A redirected Windows console encodes cp1252, strictly. The label
        view prints outside the runner's try, so a Thai gateway message
        must print escaped and must not raise."""
        raw = io.BytesIO()
        console = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        with mock.patch.object(label_summary.shutil, "get_terminal_size",
                               return_value=os.terminal_size((80, 24))), \
                contextlib.redirect_stdout(console):
            self.screen.proposed(self.datasets[0], {
                "status": "model_call_failed",
                "errors": ["ModelCallError: ข้อ quota exceeded"]})
            console.flush()
        text = raw.getvalue().decode("cp1252")
        self.assertIn("quota exceeded", text)
        self.assertIn("\\u0e02", text)

    def test_report_escapes_markdown_and_links_relative_paths(self):
        self.checked(records=[{"variable": "a|b`[x]", "needs_variable_label": True}])
        self.screen.failed_proposal(self.datasets[1], "bad | output\n<script>")
        self.render(self.screen.show_proposals)
        report = self.report.read_text()
        self.assertIn("a\\|b\\`\\[x\\]", report)
        self.assertIn("bad \\| output \\<script\\>", report)
        self.assertIn("(file%20with%20spaces/variable_completeness.md)", report)
        self.assertNotIn(str(self.root), report)
        self.assertIn("Checked at (UTC):", report)
        self.assertIn("IND\\_1999\\_EUS", report)

    def test_singular_model_error_is_saved_and_recovered_if_report_write_fails(self):
        self.screen.proposed(self.datasets[0], {"status": "model_call_failed", "error": "connection ended"})
        self.render(self.screen.show_proposals)
        self.assertIn("connection ended", self.report.read_text())
        with mock.patch.object(Path, "write_text", side_effect=PermissionError("locked")):
            output = self.render(self.screen.show_proposals)
        self.assertIn("connection ended", output)

    def test_unwritable_report_warns_and_prints_full_file_key(self):
        self.screen.failed_check(self.datasets[1], "read error")
        with mock.patch.object(Path, "write_text", side_effect=PermissionError("locked")):
            output = self.render(self.screen.show_checks)
        self.assertIn("Warning: could not save label summary", output)
        self.assertIn(self.datasets[0].name, output)
        self.assertIn(self.datasets[1].name, output)
        self.assertIn("read error", output)

    def test_progress_is_short_and_does_not_need_an_existing_report(self):
        output = self.render(lambda: self.screen.proposing(self.datasets[0], 1, 2))
        self.assertIn("Labels [1/2] D01", output)
        self.assertTrue(all(len(line) <= 80 for line in output.splitlines()))
        self.assertFalse(self.report.exists())

    def test_completed_proposal_is_saved_before_the_whole_stage_finishes(self):
        self.checked()
        self.screen.proposed(self.datasets[0], {"status": "proposals_written",
                                               "proposals_sure": [{"variable": "age"}]})
        report = self.report.read_text()
        self.assertIn("proposals\\_written", report)
        self.assertIn("not run", report)
        self.screen.failed_proposal(self.datasets[1], "request interrupted")
        self.assertIn("request interrupted", self.report.read_text())

    def test_no_eligible_gaps_does_not_link_to_a_report_that_is_not_written(self):
        self.checked()
        self.screen.proposed(self.datasets[0], {"status": "nothing_to_propose"})
        report = self.report.read_text()
        self.assertIn("no eligible gaps", report)
        self.assertNotIn("document_label_proposals.md)", report)

    def test_rich_table_keeps_status_and_counts_at_narrow_width(self):
        try:
            from rich.console import Console
        except ImportError:
            self.skipTest("rich unavailable")
        self.checked()
        self.screen.failed_check(self.datasets[1], "failed")
        for width in (80, 60):
            console = Console(record=True, width=width, file=io.StringIO(), color_system=None)
            ui._console = console
            try:
                self.render(self.screen.show_checks, width)
                output = console.export_text()
            finally:
                ui.force_plain()
            self.assertIn("D01", output)
            self.assertIn("FAIL", output)
            self.assertTrue(all(len(line) <= width for line in output.splitlines()))


if __name__ == "__main__":
    unittest.main()

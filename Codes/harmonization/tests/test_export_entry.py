"""The export command uses saved decisions and never enters a paid run."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import harmonize
import plan_page


class ExportEntryTests(unittest.TestCase):
    def setUp(self):
        self.survey = Path("GEO_2024_LFS").resolve()
        self.lines = []
        self.screen = plan_page.Screen(say=self.lines.append, plain=True)
        self.result = types.SimpleNamespace(
            path=self.survey / "Work/export/candidate.do",
            report_path=self.survey / "Work/export/report.md",
            included=("age",), pending={}, status="ready_for_verification")
        self.exporter = types.ModuleType("export_do")
        self.exporter.ExportError = type("ExportError", (ValueError,), {})
        self.exporter.export_survey = mock.Mock(return_value=self.result)
        self.verifier = types.ModuleType("export_verify")
        self.verifier.ExportVerificationError = type("ExportVerificationError", (ValueError,), {})
        self.verifier.verify_export = mock.Mock(return_value={"status": "passed"})
        self.verifier.publish_export = mock.Mock(return_value=self.survey / "Programs/final.do")
        patcher = mock.patch.dict(sys.modules, export_do=self.exporter, export_verify=self.verifier)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_export_bypasses_sign_in_plan_and_model_run(self):
        with mock.patch.object(harmonize, "settle_sign_in", side_effect=AssertionError("sign-in")), \
                mock.patch.object(harmonize, "run", side_effect=AssertionError("paid run")), \
                mock.patch.object(harmonize, "fresh_start", side_effect=AssertionError("archive")), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            harmonize.main([str(self.survey), "--export-do", "--plain", "--stata-exe", "stata-test"])
        self.assertEqual(stopped.exception.code, 0)
        self.exporter.export_survey.assert_called_once_with(self.survey)
        self.verifier.verify_export.assert_called_once_with(self.result, stata_exe="stata-test")
        self.verifier.publish_export.assert_called_once_with(self.result)

    def test_unverified_or_failed_candidate_is_not_published(self):
        for status in ("failed", "unavailable"):
            with self.subTest(status=status):
                self.verifier.verify_export.return_value = {"status": status, "reason": "Stata check unavailable"}
                self.assertEqual(harmonize.export_command(self.survey, self.screen), 2)
                self.verifier.publish_export.assert_not_called()
        self.assertIn("The candidate is kept in Work. Nothing was copied to Programs.", self.lines)

    def test_pending_review_stays_in_work_after_passing_stata(self):
        self.result.status = "draft"
        self.result.pending = {"male": "not yet reviewed"}
        self.assertEqual(harmonize.export_command(self.survey, self.screen), 2)
        self.verifier.verify_export.assert_called_once()
        self.verifier.publish_export.assert_not_called()

    def test_explicit_skips_do_not_block_a_complete_export(self):
        self.result.pending = {"male": "skipped", "panel": "outside active scope"}
        self.assertEqual(harmonize.export_command(self.survey, self.screen), 0)
        self.verifier.publish_export.assert_called_once()

    def test_bad_approval_stops_before_stata(self):
        self.exporter.export_survey.side_effect = self.exporter.ExportError("Approval changed")
        self.assertEqual(harmonize.export_command(self.survey, self.screen), 1)
        self.verifier.verify_export.assert_not_called()
        self.verifier.publish_export.assert_not_called()
        self.assertIn("FAIL  Export stopped: Approval changed", self.lines)

    def test_export_conflicting_flags_are_refused(self):
        for flags in (("--fresh",), ("--section", "DEM"), ("--plan-only",), ("--lstatus-pilot",)):
            with self.subTest(flags=flags), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as stopped:
                harmonize.main([str(self.survey), "--export-do", *flags])
            self.assertEqual(stopped.exception.code, 2)
        self.exporter.export_survey.assert_not_called()

    def test_stata_override_requires_export(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            harmonize.main([str(self.survey), "--stata-exe", "stata-test"])
        self.assertEqual(stopped.exception.code, 2)

    def test_end_prompt_can_be_skipped_or_accepted(self):
        for answer in (None, "", "no"):
            screen = plan_page.Screen(say=self.lines.append, ask=lambda _: answer, plain=True)
            self.assertEqual(harmonize.offer_export(self.survey, screen), 0)
        self.exporter.export_survey.assert_not_called()
        screen = plan_page.Screen(say=self.lines.append, ask=lambda _: "YES", plain=True)
        self.assertEqual(harmonize.offer_export(self.survey, screen), 0)
        self.exporter.export_survey.assert_called_once()

    def test_only_completed_whole_run_offers_export(self):
        import run_start
        import survey_run
        for status in (0, 1, 2, 130):
            with self.subTest(status=status), \
                    mock.patch.object(run_start, "check", return_value=object()), \
                    mock.patch.object(survey_run, "run", return_value=status), \
                    mock.patch.object(harmonize, "offer_export", return_value=0) as offer:
                result = harmonize.continue_with_run(self.survey, self.screen, object())
                self.assertEqual(result, status)
                self.assertEqual(offer.call_count, int(status == 0))


if __name__ == "__main__":
    unittest.main()

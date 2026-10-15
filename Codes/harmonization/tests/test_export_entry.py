"""Whole-survey completion and --export-do use the same finalization flow."""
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
import run_start
import section_run
import survey_run


class ExportEntryTests(unittest.TestCase):
    def setUp(self):
        self.survey = Path("GEO_2024_LFS").resolve()
        self.lines = []
        self.screen = plan_page.Screen(say=self.lines.append, plain=True)
        self.controller = types.ModuleType("export_run")
        self.controller.run = mock.Mock(return_value=0)
        patcher = mock.patch.dict(sys.modules, export_run=self.controller)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_export_delegates_without_starting_harmonization_or_sign_in(self):
        with mock.patch.object(harmonize, "settle_sign_in", side_effect=AssertionError("sign-in")), \
                mock.patch.object(harmonize, "run", side_effect=AssertionError("harmonization")), \
                mock.patch.object(harmonize, "fresh_start", side_effect=AssertionError("archive")), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            harmonize.main([str(self.survey), "--export-do", "--plain", "--stata-exe", "stata-test"])
        self.assertEqual(stopped.exception.code, 0)
        self.controller.run.assert_called_once()
        args, kwargs = self.controller.run.call_args
        self.assertEqual(args[0], self.survey)
        self.assertIsInstance(args[1], plan_page.Screen)
        self.assertEqual(kwargs, {"stata_exe": "stata-test"})

    def test_controller_outcomes_are_returned_unchanged(self):
        for status in (0, 1, 2, 130):
            with self.subTest(status=status):
                self.controller.run.return_value = status
                self.assertEqual(harmonize.export_command(self.survey, self.screen), status)
                self.controller.run.assert_called_with(self.survey, self.screen, stata_exe=None)

    def test_export_conflicting_flags_are_refused(self):
        for flags in (("--fresh",), ("--section", "DEM"), ("--tier", "1"),
                      ("--plan-only",), ("--lstatus-pilot",)):
            with self.subTest(flags=flags), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as stopped:
                harmonize.main([str(self.survey), "--export-do", *flags])
            self.assertEqual(stopped.exception.code, 2)
        self.controller.run.assert_not_called()

    def test_stata_override_requires_export(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stopped:
            harmonize.main([str(self.survey), "--stata-exe", "stata-test"])
        self.assertEqual(stopped.exception.code, 2)
        self.controller.run.assert_not_called()

    def test_last_variable_starts_finalization_without_another_question(self):
        self.screen.ask = mock.Mock(side_effect=AssertionError("unexpected export prompt"))
        self.controller.run.return_value = 2
        self.assertEqual(harmonize.finish_export(self.survey, self.screen), 2)
        self.assertIn("You have reached the last GLD variable.", self.lines)
        self.controller.run.assert_called_once_with(self.survey, self.screen, stata_exe=None)
        self.screen.ask.assert_not_called()

    def test_only_completed_whole_run_finalizes_and_propagates_result(self):
        for status in (0, 1, 2, 130):
            with self.subTest(status=status), \
                    mock.patch.object(run_start, "check", return_value=object()), \
                    mock.patch.object(survey_run, "run", return_value=status), \
                    mock.patch.object(harmonize, "finish_export", return_value=7) as finish:
                result = harmonize.continue_with_run(self.survey, self.screen, object())
                self.assertEqual(result, 7 if status == 0 else status)
                self.assertEqual(finish.call_count, int(status == 0))

    def test_start_check_stop_does_not_finalize(self):
        with mock.patch.object(run_start, "check", return_value=None), \
                mock.patch.object(survey_run, "run") as run:
            self.assertEqual(harmonize.continue_with_run(self.survey, self.screen, object()), 0)
        run.assert_not_called()
        self.controller.run.assert_not_called()

    def test_selected_completion_does_not_finalize(self):
        for section in ("DEM", "TIER1"):
            with self.subTest(section=section), \
                    mock.patch.object(section_run, "replay_saved") as replay, \
                    mock.patch.object(run_start, "check", return_value=object()), \
                    mock.patch.object(section_run, "run", return_value=0) as run:
                confirmation = object()
                result = harmonize.continue_with_section(
                    self.survey, self.screen, confirmation, section=section)
                self.assertEqual(result, 0)
                replay.assert_called_once()
                self.assertIs(replay.call_args.kwargs["confirmation"], confirmation)
                self.assertTrue(run.call_args.kwargs["with_prerequisites"])
        self.controller.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()

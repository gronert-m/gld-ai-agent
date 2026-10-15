"""Tests of the command docmap.py (Added 2026-10-06, document map).

The command saves the free outline with no model call, prints the recall,
and asks the typed yes before a paid map. A master folder given as the
survey is read as its survey folder, as readiness reads it. The adapter is
never built when the answer is not yes. The texts are invented.
"""
from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import docmap_fakes as fakes  # noqa: E402  (puts Codes/docmap on the path)
import docmap  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import test_mapper as cases  # noqa: E402


class CommandTests(cases.MapperCase):
    def run_command(self, *argv, answer=""):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch("builtins.input", return_value=answer):
            code = docmap.main([str(item) for item in argv])
        return code, out.getvalue()

    def test_the_outline_needs_no_call_and_a_master_folder_works(self):
        survey = self.survey()
        master = survey / "TST_2024_LFS_V01_M"
        with mock.patch.object(mapper, "build_adapter",
                               side_effect=AssertionError("paid")):
            code, said = self.run_command(master)
        self.assertEqual(0, code)
        self.assertIn("Questionnaires/main.pdf, map outline_only, 3 pages", said)
        self.assertIn(str(store.folder_for(survey)), said)
        self.assertFalse((master / "Work").exists())

    def test_a_no_at_the_box_makes_no_call(self):
        survey = self.survey()
        with mock.patch.object(mapper, "build_adapter",
                               side_effect=AssertionError("paid")):
            code, said = self.run_command(survey, "--map", answer="no")
        self.assertEqual(0, code)
        self.assertIn("No model call was made. The free outline is kept.", said)

    def test_a_yes_maps_and_the_recall_prints(self):
        survey = self.survey()
        adapter = fakes.scripted_adapter([cases.good_answer()])
        with mock.patch.object(mapper, "build_adapter", return_value=adapter):
            _, said = self.run_command(survey, "--map", answer="yes")
        self.assertIn("2 of 2 documents mapped", said)
        _, said = self.run_command(survey, "--recall")
        self.assertIn("main.pdf   by page   no flag", said)
        self.assertIn("roster.pdf   by page   no flag", said)


if __name__ == "__main__":
    unittest.main()

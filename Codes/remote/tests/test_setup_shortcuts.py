#!/usr/bin/env python3
"""The shortcut writer's promises: one .bat per command on the PATH
folder, arguments forwarded, and the old profile block cleaned away."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import setup_shortcuts


class ShortcutCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.target = Path(self._tmp.name) / "WindowsApps"

    def test_one_bat_per_pipeline_command(self):
        written = setup_shortcuts.write_launchers(self.target)
        # CHANGED (2026-09-28, setup-harmonization-2): harmonization.bat
        # and harmonization-diagnose.bat left this list. The
        # harmonization-2 checkout writes the harmonization launcher
        # now, and a later setup-shortcuts on this branch must not
        # point it back at the old paid pipeline. The old assertion
        # expected both files and read request_log.py from the
        # diagnose file.
        self.assertEqual(["harmonization-prep.bat",
                          "harmonization-readiness.bat",
                          "survey-board.bat"], written)
        self.assertFalse((self.target / "harmonization.bat").exists())
        self.assertFalse(
            (self.target / "harmonization-diagnose.bat").exists())
        text = (self.target / "harmonization-readiness.bat").read_text()
        self.assertIn("run_readiness.py", text)
        self.assertIn("%*", text, "arguments are forwarded")
        self.assertTrue(text.startswith("@echo off"))
        self.assertNotIn("setup-shortcuts",
                         [p.stem for p in self.target.iterdir()],
                         "the writer does not shortcut itself")

    def test_rewriting_is_idempotent(self):
        setup_shortcuts.write_launchers(self.target)
        first = (self.target / "harmonization-prep.bat").read_text()
        setup_shortcuts.write_launchers(self.target)
        self.assertEqual(first,
                         (self.target / "harmonization-prep.bat").read_text())

    def test_the_profile_block_is_removed_and_the_rest_kept(self):
        profile = Path(self._tmp.name) / "profile.ps1"
        profile.write_text(
            "# my own alias\n"
            f"{setup_shortcuts.BEGIN}\nfunction x {{}}\n"
            f"{setup_shortcuts.END}\n"
            "# my other alias\n")
        note = setup_shortcuts.remove_profile_block(profile)
        text = profile.read_text()
        self.assertIn("removed", note)
        self.assertNotIn("function x", text)
        self.assertNotIn(setup_shortcuts.BEGIN, text)
        self.assertIn("# my own alias", text)
        self.assertIn("# my other alias", text)

    def test_a_profile_without_the_block_is_untouched(self):
        profile = Path(self._tmp.name) / "profile.ps1"
        profile.write_text("# just mine\n")
        self.assertEqual("", setup_shortcuts.remove_profile_block(profile))
        self.assertEqual("# just mine\n", profile.read_text())


if __name__ == "__main__":
    unittest.main()

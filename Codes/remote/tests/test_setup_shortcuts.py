#!/usr/bin/env python3
"""The shortcut writer's promises: a managed block, everything else
kept byte for byte, and full-path functions for every command."""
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
        self.profile = Path(self._tmp.name) / "WindowsPowerShell" \
            / "Microsoft.PowerShell_profile.ps1"

    def test_the_block_names_every_pipeline_command(self):
        block = setup_shortcuts.shortcut_block()
        for command in ("harmonization-readiness", "harmonization-prep",
                        "dataset-relationships"):
            self.assertIn(f"function {command} {{", block)
        self.assertIn('@args', block)
        self.assertNotIn("function setup-shortcuts", block,
                         "the writer does not shortcut itself")

    def test_a_fresh_profile_is_created_with_the_block(self):
        did = setup_shortcuts.write_shortcuts(self.profile, "BLOCK")
        self.assertIn("added", did)
        self.assertIn("BLOCK", self.profile.read_text())

    def test_the_block_is_replaced_and_the_rest_kept(self):
        self.profile.parent.mkdir(parents=True)
        self.profile.write_text(
            "# my own alias\n"
            f"{setup_shortcuts.BEGIN}\nOLD PATHS\n{setup_shortcuts.END}\n"
            "# my other alias\n")
        did = setup_shortcuts.write_shortcuts(
            self.profile,
            f"{setup_shortcuts.BEGIN}\nNEW PATHS\n{setup_shortcuts.END}")
        text = self.profile.read_text()
        self.assertIn("updated", did)
        self.assertIn("NEW PATHS", text)
        self.assertNotIn("OLD PATHS", text)
        self.assertIn("# my own alias", text)
        self.assertIn("# my other alias", text)
        self.assertEqual(1, text.count(setup_shortcuts.BEGIN),
                         "one managed block, never two")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""The shortcut writer's promises: one .bat per command on the PATH
folder, arguments forwarded, and the old profile block cleaned away."""
from __future__ import annotations

import os
import subprocess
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
        # CHANGED (2026-09-25, harmonization-2): the harmonization and
        # harmonization-diagnose launchers left the list, because the
        # branch removed their mailbox commands and their modules.
        # CHANGED (2026-09-26, milestone 1): harmonization.bat comes
        # back, because harmonize.py exists again as a command that a
        # person types. It is not a mailbox command, so the test below
        # checks that the watcher still refuses it.
        # harmonization-diagnose stays out.
        # CHANGED (2026-09-28, tool tiers): wba.bat joins the list,
        # because the owner asked that wba "directory" work in any
        # window. It is not a mailbox command either.
        # CHANGED (2026-10-07, harmonize-compare): harmonize-compare.bat
        # joins the list, because the owner asked for the command
        # harmonize-compare [survey 1] [survey 2]. It is not a mailbox
        # command. The list grows by one; no other launcher changes.
        self.assertEqual(["harmonization.bat",
                          "harmonization-prep.bat",
                          "harmonization-readiness.bat",
                          "harmonize-compare.bat",
                          "survey-board.bat",
                          "wba.bat"], written)
        text = (self.target / "harmonization-readiness.bat").read_text()
        # CHANGED (2026-11-20): the old command is now a part of
        # harmonization-prep. Its launcher starts readiness_notice.py,
        # which prints the new command and runs nothing. The assert
        # names the new script and also checks that the old one is gone.
        self.assertIn("readiness_notice.py", text)
        self.assertNotIn("run_readiness.py", text)
        self.assertIn("%*", text, "arguments are forwarded")
        self.assertTrue(text.startswith("@echo off"))
        self.assertNotIn("setup-shortcuts",
                         [p.stem for p in self.target.iterdir()],
                         "the writer does not shortcut itself")

    def test_the_harmonization_launcher_calls_harmonize_py(self):
        """The full Python and script paths run in copy-safe wait mode."""
        setup_shortcuts.write_launchers(self.target)
        script = (setup_shortcuts.REPO / "Codes" / "harmonization"
                  / "harmonize.py")
        self.assertTrue(script.is_file())
        self.assertEqual(setup_shortcuts.bat_text(sys.executable,
                                                  str(script),
                                                  copy_safe=True),
                         (self.target / "harmonization.bat").read_text())

    def test_the_wba_launcher_calls_wba_py_with_the_full_python_path(self):
        """The same launcher text as harmonization.bat: the full Python
        path, then the full path of wba/wba.py, then %*."""
        setup_shortcuts.write_launchers(self.target)
        script = setup_shortcuts.REPO / "wba" / "wba.py"
        self.assertTrue(script.is_file())
        text = (self.target / "wba.bat").read_text()
        self.assertEqual(f'@echo off\n"{sys.executable}" "{script}" %*\n',
                         text)
        self.assertTrue(Path(sys.executable).is_absolute())

    def test_the_harmonize_compare_launcher_calls_its_command(self):
        """The full Python and script paths, in copy-safe wait mode, as
        harmonization.bat. It is not a mailbox command."""
        import request_run
        import watch_and_run

        setup_shortcuts.write_launchers(self.target)
        script = (setup_shortcuts.REPO / "Codes" / "harmonization"
                  / "harmonize_compare.py")
        self.assertTrue(script.is_file())
        self.assertEqual(setup_shortcuts.bat_text(sys.executable,
                                                  str(script),
                                                  copy_safe=True),
                         (self.target / "harmonize-compare.bat").read_text())
        self.assertNotIn("harmonize-compare", watch_and_run._launchers())
        self.assertNotIn("harmonize-compare", request_run.COMMANDS)

    def test_wba_is_not_a_mailbox_command(self):
        import request_run
        import watch_and_run

        self.assertNotIn("wba", watch_and_run._launchers())
        self.assertNotIn("wba", watch_and_run.ALLOWED_REQUEST_FLAGS)
        self.assertNotIn("wba", request_run.COMMANDS)

    def test_the_launcher_text_returns_the_exit_code_of_the_run(self):
        """A launcher reads no %ERRORLEVEL% inside a parenthesized block.
        cmd.exe expands it when it reads the block, before the run. The
        run is the last line, so cmd.exe returns its exit code."""
        text = setup_shortcuts.bat_text("C:\\py\\python.exe",
                                        "C:\\repo\\harmonize.py")
        lines = text.splitlines()
        self.assertEqual(['@echo off',
                          '"C:\\py\\python.exe" "C:\\repo\\harmonize.py" %*'],
                         lines)
        self.assertFalse(any(line.rstrip().endswith("(") for line in lines))

    def test_harmonization_launcher_reserves_ctrl_c_for_copying(self):
        text = setup_shortcuts.bat_text(
            "C:\\py\\python.exe", "C:\\repo\\harmonize.py",
            copy_safe=True,
        )
        self.assertEqual(
            ["@echo off",
             'start "" /wait /b "C:\\py\\python.exe" '
             '"C:\\repo\\harmonize.py" %*',
             "exit /b %ERRORLEVEL%"],
            text.splitlines(),
        )

    @unittest.skipUnless(os.name == "nt", "the test runs cmd.exe")
    def test_copy_safe_launcher_waits_and_returns_the_child_exit_code(self):
        helper = Path(self._tmp.name) / "exit_37.py"
        helper.write_text("raise SystemExit(37)\n", encoding="ascii")
        launcher = Path(self._tmp.name) / "copy-safe.bat"
        launcher.write_text(
            setup_shortcuts.bat_text(
                sys.executable, str(helper), copy_safe=True
            ),
            encoding="ascii",
        )
        completed = subprocess.run(
            ["cmd.exe", "/d", "/c", str(launcher)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(37, completed.returncode, completed.stderr)

    def test_harmonization_is_not_a_mailbox_command(self):
        import request_run
        import watch_and_run

        for name in ("harmonization", "harmonization-diagnose"):
            self.assertNotIn(name, watch_and_run._launchers())
            self.assertNotIn(name, watch_and_run.ALLOWED_REQUEST_FLAGS)
            self.assertNotIn(name, request_run.COMMANDS)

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

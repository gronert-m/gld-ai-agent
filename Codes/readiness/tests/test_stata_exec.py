"""Tests for the guarded Stata runner.

Two groups. The offline group proves the lint, the read-only window, the
inventory, the confinement, and the timeout with a fake Stata script, so
it runs on any machine. The live group runs the real Stata on a scratch
survey and proves the merge loop, the honest write failure into Data,
and the streamed log under a timeout kill. The live group skips itself
when no Stata is installed.
"""
from __future__ import annotations

import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import stata_exec
from gld_settings import find_stata

FAKE_STATA = textwrap.dedent("""\
    #!/bin/bash
    # A fake Stata for the offline tests. Called as: fake -b do <file>.
    # It writes its log progressively, the way the real batch mode does.
    dofile="$3"
    log="${dofile%.do}.log"
    : > "$log"
    echo "fake stata batch log" >> "$log"
    echo "STATATMP=$STATATMP" >> "$log"
    echo "CWD=$PWD" >> "$log"
    while IFS= read -r line; do
      case "$line" in
        "*WRITE "*)
          target="${line#\\*WRITE }"
          if ( echo payload > "$target" ) 2>>"$log"; then
            echo "wrote $target" >> "$log"
          else
            echo "write failed: $target" >> "$log"
          fi
          ;;
        "*APPEND "*)
          target="${line#\\*APPEND }"
          if ( echo more >> "$target" ) 2>>"$log"; then
            echo "appended $target" >> "$log"
          else
            echo "append failed: $target" >> "$log"
          fi
          ;;
        "*SLEEP")
          sleep 30
          ;;
      esac
    done < "$dofile"
    echo "end of do-file" >> "$log"
    exit 0
    """)


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Work").mkdir()
    (survey / "Data" / "Stata" / "hh.dta").write_bytes(b"not a real dta")
    (survey / "Data" / "Stata" / "per.dta").write_bytes(b"not a real dta")
    (survey / "Doc" / "readme.txt").write_text("doc\n")
    return survey


class LintTests(unittest.TestCase):
    """The lint refuses the cheap escape vectors and nothing else."""

    def flags(self, code: str) -> list[dict]:
        return stata_exec.lint(code)

    def test_windows_batch_exits_without_a_confirmation_dialog(self):
        self.assertEqual(["StataMP-64.exe", "/e", "do", "guarded.do"],
                         stata_exec._batch_command("StataMP-64.exe", "guarded.do", platform="nt"))
        self.assertEqual(["stata-mp", "-b", "do", "guarded.do"],
                         stata_exec._batch_command("stata-mp", "guarded.do", platform="posix"))

    def test_shell_vectors_refused(self):
        for code in ("shell ls", "!ls", "  ! ls", "winexec /bin/sh",
                     "xshell ls", "capture shell ls", "qui: shell ls",
                     "forvalues i = 1/2: shell ls", "cap noisily sh ls"):
            self.assertTrue(self.flags(code), f"not flagged: {code}")

    def test_install_and_update_refused(self):
        for code in ("ssc install estout", "net install foo",
                     "update all", "sysdir set PLUS /tmp/x"):
            self.assertTrue(self.flags(code), f"not flagged: {code}")

    def test_chains_and_blocks_refused(self):
        for code in ("do other.do", "run other.do", "ru other.do",
                     "include other.do", "python:", "mata:",
                     "java code, end"):
            self.assertTrue(self.flags(code), f"not flagged: {code}")

    def test_file_verbs_refused(self):
        for code in ("cd ..", "erase x.dta", "era x.dta", "rm x.dta",
                     "copy a.dta b.dta", "mkdir out"):
            self.assertTrue(self.flags(code), f"not flagged: {code}")

    def test_save_to_declared_tempfile_is_legal(self):
        code = "tempfile merged\nsave `merged'\n"
        self.assertEqual(self.flags(code), [])
        code = "tempfile merged\nsave \"`merged'\", replace\n"
        self.assertEqual(self.flags(code), [])

    def test_save_outside_the_rule_refused(self):
        for code in ("save out.dta",
                     "save `merged'",
                     "save, replace",
                     "saveold out.dta",
                     "tempfile a\nsave `b'"):
            self.assertTrue(self.flags(code), f"not flagged: {code}")

    def test_comments_do_not_flag(self):
        code = ("* shell ls\n"
                "// shell ls\n"
                "/* shell ls */ display 1\n"
                "/* nested /* shell ls */ still comment */ display 2\n")
        self.assertEqual(self.flags(code), [])

    def test_update_as_merge_option_is_legal(self):
        code = 'merge 1:1 hhid using "other.dta", update replace\n'
        self.assertEqual(self.flags(code), [])

    def test_clean_analysis_code_is_legal(self):
        code = ('use "per.dta", clear\n'
                "merge m:1 hhid using \"hh.dta\"\n"
                "generate byte flag = wage > 50\n"
                "tab flag\n"
                "bysort hhid: gen n = _N\n"
                "summarize wage, detail\n")
        self.assertEqual(self.flags(code), [])

    def test_continuation_lines_are_joined(self):
        flagged = self.flags("capture ///\nshell ls\n")
        self.assertTrue(flagged)
        self.assertEqual(flagged[0]["line"], 1)
        code = "tempfile m\nsave ///\n`m'\n"
        self.assertEqual(self.flags(code), [])

    def test_semicolon_segments_are_linted(self):
        self.assertTrue(self.flags("display 1; shell ls;\n"))


class GuardedRunFakeStataTests(unittest.TestCase):
    """The window, the inventory, the confinement, and the timeout,
    proven with a fake Stata that writes its log progressively."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = make_survey(tmp)
        self.fake = tmp / "fake_stata.sh"
        self.fake.write_text(FAKE_STATA)
        self.fake.chmod(0o755)

    def run_code(self, code: str, **kw) -> dict:
        return stata_exec.run_guarded(self.survey, code, str(self.fake),
                                      **kw)

    def test_interrupt_stops_child_before_restoring_data_permissions(self):
        child = mock.Mock()
        child.wait.side_effect = KeyboardInterrupt()
        order = []
        original_restore = stata_exec._restore_modes
        def restore(recorded):
            order.append("restore")
            return original_restore(recorded)
        with mock.patch.object(stata_exec.subprocess, "Popen", return_value=child), \
                mock.patch.object(stata_exec, "_kill", side_effect=lambda proc: order.append("kill")), \
                mock.patch.object(stata_exec, "_restore_modes", side_effect=restore), \
                self.assertRaises(KeyboardInterrupt):
            self.run_code('display 1')
        self.assertEqual(["kill", "restore"], order)

    def test_refusal_runs_nothing(self):
        result = stata_exec.run_guarded(self.survey, "shell ls",
                                        "/nonexistent/stata")
        self.assertTrue(result["refused"])
        self.assertIsNone(result["exit"])
        self.assertTrue(result["flagged_lines"])
        self.assertFalse(result["data_readonly_window"]["applied"])
        self.assertIsNone(result["inventory_diff"])

    def test_write_into_data_is_blocked_and_modes_restored(self):
        hh = self.survey / "Data" / "Stata" / "hh.dta"
        os.chmod(hh, 0o604)
        leak = self.survey / "Data" / "Stata" / "leak.csv"
        result = self.run_code(f"*WRITE {leak}\ndisplay 1\n")
        self.assertFalse(result["refused"])
        self.assertIn("write failed", result["log_tail"])
        self.assertFalse(leak.exists())
        diff = result["inventory_diff"]
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["data_stata_before"],
                         diff["data_stata_after"])
        window = result["data_readonly_window"]
        self.assertTrue(window["applied"])
        self.assertTrue(window["restored"])
        self.assertEqual(window["restore_errors"], [])
        self.assertEqual(stat.S_IMODE(os.stat(hh).st_mode), 0o604)

    def test_overwrite_of_existing_data_is_blocked(self):
        hh = self.survey / "Data" / "Stata" / "hh.dta"
        before = hh.read_bytes()
        result = self.run_code(f"*APPEND {hh}\n")
        self.assertIn("append failed", result["log_tail"])
        self.assertEqual(hh.read_bytes(), before)
        self.assertEqual(result["inventory_diff"]["changed"], [])

    def test_write_outside_data_is_detected_by_inventory(self):
        # Doc is writable, so the window does not stop this. The
        # inventory is the detection layer that reports it.
        target = self.survey / "Doc" / "evil.txt"
        result = self.run_code(f"*WRITE {target}\n")
        self.assertIn("wrote", result["log_tail"])
        self.assertEqual(result["inventory_diff"]["added"],
                         ["Doc/evil.txt"])

    def test_write_into_scratch_is_allowed_and_invisible(self):
        result = self.run_code("*WRITE out.txt\n")
        self.assertIn("wrote out.txt", result["log_tail"])
        self.assertEqual(result["inventory_diff"]["added"], [])
        self.assertIn("out.txt", result["scratch_created"])

    def test_cwd_and_statatmp_point_at_scratch(self):
        result = self.run_code("display 1\n", scratch_name="my_scratch")
        # run_guarded resolves the survey path, and macOS resolves the
        # temp folder symlink with it, so the comparison resolves too.
        # CHANGED (2026-09-19, one folder for prep): the scratch folder
        # sits in the prep folder, Work/harmonization-prep, where it sat
        # in Work itself.
        scratch = str((self.survey / "Work" / "harmonization-prep"
                       / "my_scratch").resolve())
        self.assertIn(f"STATATMP={scratch}", result["log_tail"])
        self.assertIn(f"CWD={scratch}", result["log_tail"])

    def test_timeout_kills_the_child_and_keeps_the_log(self):
        started = time.monotonic()
        result = self.run_code("*SLEEP\n", timeout_seconds=2)
        elapsed = time.monotonic() - started
        self.assertTrue(result["timed_out"])
        self.assertLess(elapsed, 25)
        self.assertIn("fake stata batch log", result["log_tail"])
        window = result["data_readonly_window"]
        self.assertTrue(window["applied"])
        self.assertTrue(window["restored"])

    def test_do_file_path_is_staged_never_executed_in_place(self):
        original = self.survey / "Work" / "my.do"
        original.write_text("display 42\n")
        result = stata_exec.run_guarded(self.survey, str(original),
                                        str(self.fake))
        self.assertFalse(result["refused"])
        staged = Path(result["staged_do"])
        self.assertNotEqual(staged, original)
        self.assertIn("stata_scratch", staged.parts)
        self.assertEqual(original.read_text(), "display 42\n")

    def test_do_file_path_is_linted_as_text(self):
        bad = self.survey / "Work" / "bad.do"
        bad.write_text("shell ls\n")
        result = stata_exec.run_guarded(self.survey, str(bad),
                                        str(self.fake))
        self.assertTrue(result["refused"])
        self.assertTrue(result["flagged_lines"])

    def test_do_file_outside_the_survey_is_refused(self):
        outside = Path(self._tmp.name) / "outside.do"
        outside.write_text("display 1\n")
        result = stata_exec.run_guarded(self.survey, str(outside),
                                        str(self.fake))
        self.assertTrue(result["refused"])
        self.assertIn("survey folder",
                      result["flagged_lines"][0]["reason"])

    def test_missing_stata_still_restores_modes(self):
        hh = self.survey / "Data" / "Stata" / "hh.dta"
        os.chmod(hh, 0o604)
        result = stata_exec.run_guarded(self.survey, "display 1\n",
                                        "/nonexistent/stata")
        self.assertIn("error", result)
        self.assertIsNone(result["exit"])
        self.assertTrue(result["data_readonly_window"]["restored"])
        self.assertEqual(stat.S_IMODE(os.stat(hh).st_mode), 0o604)


STATA_EXE = find_stata()


@unittest.skipUnless(STATA_EXE, "no Stata installation on this machine")
class LiveStataTests(unittest.TestCase):
    """The runner against the real Stata, on a scratch survey.

    These three tests are the live proof the design asks for: a real
    merge measured through the guard, an honest write failure into the
    read-only Data folder, and a streamed log surviving a timeout kill.
    """

    @classmethod
    def setUpClass(cls):
        try:
            import pandas as pd
        except ImportError:
            raise unittest.SkipTest("pandas is not installed")
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmp.name)
        cls.survey = tmp / "SCN_2024_LFS_V01_M"
        stata_dir = cls.survey / "Data" / "Stata"
        stata_dir.mkdir(parents=True)
        (cls.survey / "Work").mkdir()
        hh = pd.DataFrame({"hhid": [1, 2, 3, 4],
                           "strata": [10, 10, 20, 20]})
        per = pd.DataFrame({"hhid": [1, 1, 2, 3, 3, 3, 5],
                            "person": [1, 2, 1, 1, 2, 3, 1],
                            "wage": [40, 60, 80, 20, 55, 0, 90]})
        hh.to_stata(stata_dir / "hh.dta", write_index=False)
        per.to_stata(stata_dir / "per.dta", write_index=False)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_live_merge_runs_and_measures(self):
        stata_dir = self.survey / "Data" / "Stata"
        code = (f'use "{stata_dir / "per.dta"}", clear\n'
                f'merge m:1 hhid using "{stata_dir / "hh.dta"}"\n'
                "generate byte highwage = wage > 50\n"
                "tab highwage\n"
                "tab _merge\n"
                "tempfile merged\n"
                "save `merged'\n")
        result = stata_exec.run_guarded(self.survey, code, STATA_EXE,
                                        timeout_seconds=120)
        self.assertFalse(result["refused"])
        self.assertFalse(result["timed_out"])
        self.assertEqual(result["exit"], 0)
        self.assertEqual(result["r_codes"], [])
        self.assertIn("highwage", result["log_tail"])
        self.assertIn("_merge", result["log_tail"])
        diff = result["inventory_diff"]
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["changed"], [])
        self.assertTrue(result["data_readonly_window"]["restored"])

    def test_live_write_into_data_fails_honestly(self):
        # export delimited passes the lint, which shows why the guard
        # needs the OS window. The window turns the write into a Stata
        # error that the log reports, and Data stays byte-identical.
        stata_dir = self.survey / "Data" / "Stata"
        leak = stata_dir / "leak.csv"
        code = (f'use "{stata_dir / "per.dta"}", clear\n'
                f'export delimited using "{leak}", replace\n')
        result = stata_exec.run_guarded(self.survey, code, STATA_EXE,
                                        timeout_seconds=120)
        self.assertFalse(result["refused"])
        self.assertTrue(result["r_codes"], "the log shows no r() error")
        self.assertFalse(leak.exists())
        diff = result["inventory_diff"]
        self.assertEqual(diff["added"], [])
        self.assertNotIn("leak.csv", diff["data_stata_after"])
        self.assertTrue(result["data_readonly_window"]["restored"])

    def test_live_timeout_keeps_the_streamed_log(self):
        code = ('display "SENTINEL_STREAMED"\n'
                "sleep 60000\n"
                'display "NEVER_REACHED"\n')
        started = time.monotonic()
        result = stata_exec.run_guarded(self.survey, code, STATA_EXE,
                                        timeout_seconds=15)
        elapsed = time.monotonic() - started
        self.assertTrue(result["timed_out"])
        self.assertLess(elapsed, 45)
        self.assertIn("SENTINEL_STREAMED", result["log_tail"])
        self.assertNotIn("NEVER_REACHED", result["log_tail"])
        self.assertTrue(result["data_readonly_window"]["restored"])


if __name__ == "__main__":
    unittest.main()

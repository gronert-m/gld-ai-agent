"""The error file of the launcher, for a pipeline command that fails.

The owner's report, 2026-10-17: harmonization-readiness stopped with only
"GLD: [Errno 22] Invalid argument", and the cause needed a second run by
hand. Now the launcher writes the traceback to
<GLD root>/logs/error-YYYYMMDD-HHMMSS.txt and says where it is. An error of
the installer itself keeps its old message.

Temporary folders, an invented release and invented errors. No network.
"""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))
import gld
from gld import InstallError
from test_install import fixture

COMMAND = "harmonization-readiness"
FAILING = ('import errno\n'
           'def read_the_log():\n'
           '    raise OSError(errno.EINVAL, "Invalid argument")\n'
           'read_the_log()\n')


class LaunchErrorFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gld launch tests ")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "GLD"
        self.root.mkdir()
        self.release = self.root / "releases/old"
        fixture(self.release / "code")
        gld.activate(self.root, "old", bootstrap_python=sys.executable)
        self.script = self.release / "code" / gld.COMMANDS[COMMAND]

    def launch(self, script_text):
        """gld.launch in this process. (exit code, stdout, stderr)."""
        self.script.write_text(script_text, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with ExitStack() as stack:
            # The launcher runs the release in this interpreter only when
            # sys.prefix is the release environment.
            stack.enter_context(patch.object(sys, "prefix", str(self.release / "env")))
            stack.enter_context(patch.object(sys, "argv", list(sys.argv)))
            stack.enter_context(patch.object(sys, "path", list(sys.path)))
            stack.enter_context(patch.dict(os.environ))
            stack.enter_context(redirect_stdout(out))
            stack.enter_context(redirect_stderr(err))
            code = gld.launch(self.root, COMMAND, [])
        return code, out.getvalue(), err.getvalue()

    def error_files(self):
        return sorted((self.root / "logs").glob("error-*.txt"))

    def test_a_pipeline_error_writes_the_traceback_file_and_names_it(self):
        code, _, err = self.launch(FAILING)
        self.assertEqual(1, code)
        files = self.error_files()
        self.assertEqual(1, len(files))
        name = files[0].name
        self.assertRegex(name, r"\Aerror-\d{8}-\d{6}\.txt\Z")
        self.assertNotIn(":", name)
        lines = err.strip().splitlines()
        self.assertEqual(["GLD: [Errno 22] Invalid argument",
                          f"The full error is in {files[0]}."], lines)
        text = files[0].read_text(encoding="utf-8")
        self.assertTrue(text.startswith(f"GLD 0.1.0 | {COMMAND}\n"))
        self.assertIn("Traceback (most recent call last):", text)
        self.assertIn("read_the_log", text)
        self.assertIn("OSError: [Errno 22] Invalid argument", text)
        self.assertNotIn("Traceback", err)

    def test_a_second_error_in_the_same_second_gets_its_own_file(self):
        with patch.object(gld, "datetime") as clock:
            clock.now.return_value.strftime.return_value = "20261017-101500"
            self.launch(FAILING)
            _, _, err = self.launch(FAILING)
        names = [path.name for path in self.error_files()]
        self.assertEqual(["error-20261017-101500-2.txt",
                          "error-20261017-101500.txt"], names)
        self.assertIn("error-20261017-101500-2.txt", err)

    def test_an_odd_character_in_the_error_still_gives_the_file(self):
        # A lone surrogate cannot be encoded in UTF-8. Without
        # backslashreplace the write fails with UnicodeEncodeError, and
        # main() prints that error in place of the pipeline error.
        code, _, err = self.launch('raise RuntimeError("bad \\udcff name")\n')
        self.assertEqual(1, code)
        files = self.error_files()
        self.assertEqual(1, len(files))
        self.assertIn("RuntimeError: bad \\udcff name",
                      files[0].read_text(encoding="utf-8"))
        self.assertIn(f"The full error is in {files[0]}.", err)

    def test_an_error_with_no_os_words_names_its_type(self):
        code, _, err = self.launch('raise KeyError("lstatus")\n')
        self.assertEqual(1, code)
        self.assertTrue(err.startswith("GLD: KeyError: 'lstatus'\n"), err)

    def test_a_clean_exit_and_a_stop_keep_their_codes_and_write_nothing(self):
        code, out, err = self.launch('print("help")\n')
        self.assertEqual((0, ""), (code, err))
        self.assertIn("help", out)
        with self.assertRaises(SystemExit) as stop:
            self.launch('raise SystemExit(3)\n')
        self.assertEqual(3, stop.exception.code)
        with self.assertRaises(KeyboardInterrupt):
            self.launch('raise KeyboardInterrupt\n')
        self.assertEqual([], self.error_files())

    def test_the_traceback_goes_to_stderr_when_the_log_folder_cannot_be_written(self):
        # A file where the logs folder must be: mkdir fails.
        logs = self.root / "logs"
        if logs.is_dir():
            for path in logs.iterdir():
                path.unlink()
            logs.rmdir()
        logs.write_text("not a folder", encoding="utf-8")
        code, _, err = self.launch(FAILING)
        self.assertEqual(1, code)
        self.assertIn("Traceback (most recent call last):", err)
        self.assertIn("read_the_log", err)
        self.assertIn("GLD: [Errno 22] Invalid argument", err)
        self.assertIn(f"The error file could not be written in {logs}", err)
        self.assertIn("The full error is above.", err)
        self.assertNotIn("The full error is in", err)

    def test_an_install_error_keeps_the_old_message_and_writes_no_file(self):
        (self.root / "current.json").unlink()
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gld.main(["--root", str(self.root), COMMAND])
        self.assertEqual(1, code)
        self.assertEqual(f"GLD: Cannot read {self.root / 'current.json'}. "
                         "No release was activated.", err.getvalue().strip())
        self.assertEqual([], self.error_files())

    def test_an_install_command_error_keeps_the_old_message(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gld.main(["--root", str(self.root), "gld", "nonsense"])
        self.assertEqual(1, code)
        self.assertEqual("GLD: Unknown command. Run gld --help.", err.getvalue().strip())
        self.assertEqual([], self.error_files())
        self.assertFalse(re.search(r"error-\d", err.getvalue()))

    def test_the_errors_of_the_install_commands_keep_the_old_message(self):
        # update, doctor, configure and uninstall: an InstallError and an
        # OSError give the one line "GLD: <error>" and no error file.
        problems = {"update": InstallError("A published version changed."),
                    "doctor": OSError(22, "Invalid argument"),
                    "configure": InstallError("The settings are invalid."),
                    "uninstall": OSError(13, "Permission denied")}
        for command, problem in problems.items():
            with self.subTest(command=command), \
                    patch.object(gld, command, side_effect=problem):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    code = gld.main(["--root", str(self.root), "gld", command])
                self.assertEqual(1, code)
                self.assertEqual(f"GLD: {problem}", err.getvalue().strip())
                self.assertEqual([], self.error_files())


if __name__ == "__main__":
    unittest.main()

"""The old command harmonization-readiness prints a notice and runs nothing.

The survey folder, its files and the paths are INVENTED. No test calls a
model, a gateway or Stata.
"""
import ast
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import readiness_notice  # noqa: E402

SCRIPT = HERE / "readiness_notice.py"
FIRST = "harmonization-readiness is now a part of harmonization-prep. Nothing ran."


def run(arguments, cwd=None):
    """The notice script as a program: (exit code, stdout, stderr)."""
    done = subprocess.run([sys.executable, "-B", str(SCRIPT), *arguments],
                          cwd=cwd, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    return done.returncode, done.stdout, done.stderr


def snapshot(folder):
    """The name, size and change time of each file and folder below folder."""
    seen = {}
    for path in sorted(Path(folder).rglob("*")):
        stat = path.stat()
        seen[str(path.relative_to(folder))] = (path.is_dir(), stat.st_size, stat.st_mtime_ns)
    top = Path(folder).stat()
    seen["."] = (True, top.st_size, top.st_mtime_ns)
    return seen


class NoticeTextTests(unittest.TestCase):
    def test_a_survey_path_with_a_flag_gives_the_two_lines_of_the_mockup(self):
        code, out, err = run([r"C:\surveys\XXX_2024_LFS", "--no-docs"])
        self.assertEqual(2, code)
        self.assertEqual("", err)
        self.assertEqual([FIRST, r'Run: harmonization-prep "C:\surveys\XXX_2024_LFS" --no-docs'],
                         out.splitlines())

    def test_each_flag_comes_back_in_its_order(self):
        code, out, _ = run(["/data/XXX_2024_LFS", "--no-chat", "--no-convert",
                            "--provider", "company", "--no-install"])
        self.assertEqual(2, code)
        self.assertEqual('Run: harmonization-prep "/data/XXX_2024_LFS" --no-chat '
                         '--no-convert --provider company --no-install',
                         out.splitlines()[1])

    def test_configure_gives_the_new_configure_command(self):
        code, out, err = run(["--configure"])
        self.assertEqual(2, code)
        self.assertEqual("", err)
        self.assertEqual([FIRST, "Run: harmonization-prep --configure"], out.splitlines())

    def test_help_exits_0_and_names_the_new_help(self):
        for flag in ("--help", "-h"):
            with self.subTest(flag=flag):
                code, out, err = run([flag])
                self.assertEqual(0, code)
                self.assertEqual("", err)
                self.assertEqual(["harmonization-readiness is now a part of harmonization-prep.",
                                  "Run: harmonization-prep --help"], out.splitlines())

    def test_help_after_a_path_also_exits_0(self):
        code, out, _ = run(["/data/XXX_2024_LFS", "--help"])
        self.assertEqual(0, code)
        self.assertEqual("Run: harmonization-prep --help", out.splitlines()[1])

    def test_no_argument_exits_2_with_the_bare_new_command(self):
        code, out, _ = run([])
        self.assertEqual(2, code)
        self.assertEqual([FIRST, "Run: harmonization-prep"], out.splitlines())

    def test_a_path_with_a_space_or_a_quote_is_quoted_for_pasting(self):
        self.assertEqual('"C:\\my surveys\\XXX"', readiness_notice.quoted("C:\\my surveys\\XXX"))
        self.assertEqual('"a\\"b"', readiness_notice.quoted('a"b'))
        self.assertEqual('""', readiness_notice.quoted(""))
        self.assertEqual("--no-docs", readiness_notice.quoted("--no-docs"))
        self.assertEqual("XXX_2024_LFS", readiness_notice.quoted("XXX_2024_LFS"))

    def test_a_help_word_after_a_lone_double_dash_is_an_argument(self):
        lines, code = readiness_notice.notice(["--", "--help"])
        self.assertEqual(2, code)
        self.assertEqual("Run: harmonization-prep -- --help", lines[1])


class NothingRunsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="notice survey ")
        self.addCleanup(tmp.cleanup)
        # An INVENTED survey folder with the usual parts.
        self.survey = Path(tmp.name) / "XXX_2024_LFS"
        for relative, data in {
                "XXX_2024_LFS_v01_M/Data/Original/xxx_lfs.sav": b"invented data",
                "XXX_2024_LFS_v01_M/Data/Stata/xxx_lfs.dta": b"invented stata bytes",
                "XXX_2024_LFS_v01_M/Doc/Questionnaire.pdf": b"%PDF invented",
                "XXX_2024_LFS_v01_M_v01_A_GLD/Work/notes.txt": b"invented notes"}.items():
            path = self.survey / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def test_no_file_of_the_survey_folder_changes(self):
        before = snapshot(self.survey)
        for arguments in ([str(self.survey), "--no-docs"], [str(self.survey)],
                          [str(self.survey), "--convert", "--docs-live"], ["--configure"]):
            with self.subTest(arguments=arguments):
                code, out, _ = run(arguments, cwd=self.survey)
                self.assertEqual(2, code)
                self.assertTrue(out.startswith(FIRST))
        self.assertEqual(before, snapshot(self.survey))

    def test_the_script_imports_only_sys(self):
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module)
        self.assertEqual({"sys"}, names)


class WrapperTests(unittest.TestCase):
    def test_the_two_wrappers_start_the_notice_script(self):
        for name in ("harmonization-readiness", "harmonization-readiness.bat"):
            with self.subTest(name=name):
                text = (HERE / name).read_text(encoding="utf-8")
                self.assertIn("readiness_notice.py", text)
                self.assertNotIn("run_readiness.py", text)
        self.assertEqual(2, (HERE / "harmonization-readiness.bat").read_text(
            encoding="utf-8").count('readiness_notice.py" %*'))

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash") or not shutil.which("python3"),
                     "the shell wrapper needs bash and python3")
    def test_the_shell_wrapper_prints_the_notice_and_keeps_the_exit_code(self):
        done = subprocess.run(["bash", str(HERE / "harmonization-readiness"),
                               "/data/XXX_2024_LFS", "--no-docs"],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(2, done.returncode)
        self.assertEqual([FIRST, 'Run: harmonization-prep "/data/XXX_2024_LFS" --no-docs'],
                         done.stdout.splitlines())


if __name__ == "__main__":
    unittest.main()

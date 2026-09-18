#!/usr/bin/env python3
r"""A long Windows path must not read as outside its own folder.

On 2026-09-18 the prep run on THA_2003_LFS-Q1 refused its own profile build:
Windows returned the files below the build folder as \\?\C:\... and the
folder itself as C:\..., because long-path support is off on the laptop.
These tests make Path.resolve behave that way on any machine.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import long_paths  # noqa: E402
import propose_from_documents as pfd  # noqa: E402

PREFIX = "\\\\?\\"
REAL_RESOLVE = Path.resolve


def windows_resolve(marker: str):
    """Path.resolve that adds the prefix to every path holding ``marker``."""
    def resolve(path, strict=False):
        answer = REAL_RESOLVE(path, strict=strict)
        return Path(PREFIX + str(answer)) if marker in answer.parts else answer
    return resolve


class TestThePrefixRule(unittest.TestCase):

    def test_the_prefix_is_removed(self):
        self.assertEqual("C:\\a\\b.csv",
                         long_paths.plain_path_text("\\\\?\\C:\\a\\b.csv"))
        self.assertEqual("\\\\srv\\share\\x",
                         long_paths.plain_path_text("\\\\?\\UNC\\srv\\share\\x"))
        self.assertEqual("C:\\a", long_paths.plain_path_text("C:\\a"))


class TestDocumentsOnALongPath(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.survey = Path(tmp.name) / "THA_2003_LFS"
        (self.survey / "Doc").mkdir(parents=True)
        (self.survey / "Doc" / "codebook.txt").write_text(
            "var1 Sex of the respondent\n" * 5, encoding="utf-8")
        self.outside = Path(tmp.name) / "elsewhere.txt"
        self.outside.write_text("var1 Not this survey\n" * 5, encoding="utf-8")

    def test_a_document_on_a_long_path_is_read(self):
        with mock.patch.object(Path, "resolve", windows_resolve("Doc")):
            used, skipped = pfd.gather_documents(
                self.survey, [{"file": "Doc/codebook.txt"}])
        self.assertEqual(["Doc/codebook.txt"], [d["file"] for d in used])
        self.assertEqual([], skipped)

    def test_a_document_outside_the_survey_is_still_refused(self):
        with mock.patch.object(Path, "resolve", windows_resolve("elsewhere.txt")):
            used, skipped = pfd.gather_documents(
                self.survey, [{"file": "../elsewhere.txt"}])
        self.assertEqual([], used)
        self.assertEqual("outside the survey folder; refused", skipped[0]["note"])


class TestTheImportOrderOfThePrepRunner(unittest.TestCase):
    """The prep runner adds Codes/varprofile to sys.path, imports the label
    module, and removes the folder again before it calls the step. A name
    the module imports only when a function first runs is then missing,
    and the step fails with ModuleNotFoundError on every dataset."""

    def test_gather_documents_runs_after_the_folder_leaves_sys_path(self):
        import importlib
        import subprocess
        folder = str(HERE.parent)
        code = (
            "import sys\n"
            f"sys.path.insert(0, {folder!r})\n"
            "import completeness, propose_from_documents as pfd\n"
            "import python_profiles as pp\n"
            f"while {folder!r} in sys.path: sys.path.remove({folder!r})\n"
            "for name in ('long_paths',):\n"
            "    sys.modules.pop(name, None)\n"
            "from pathlib import Path\n"
            "print(pfd.gather_documents(Path('.'), []))\n"
            "print(pp._resolved(Path('.')))\n")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True,
                              text=True, cwd=tempfile.gettempdir())
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("([], [])", done.stdout)



if __name__ == "__main__":
    unittest.main()

"""Tests for the line ends of the files that the knowledge-base chain writes.

Added (2026-10-09, kb-lf-writes). The laptop proof K4 (request
20261010-004434-kb-dry-run, Windows, Python 3.13.7) stopped at C0. After
schema_catalog.py --build on origin/harmonization-2 itself, git status listed
all 51 contracts and all 51 output schemas as changed. Python on Windows
writes "\\r\\n" for each "\\n" of a text write, and under "* text eol=lf" git
status shows " M" for a file whose only change is CRLF line ends. git diff
is empty for that file.

The Mac cannot run Windows, so windows_writes.py emulates its text writes.
The tests run in both directions:

* The build and the audit run in a clone of this repository. With the
  writes of Windows, the files have the bytes of the commit and git status
  is clean. In legacy mode (a writer without the LF setting), every
  generated file is " M" and git diff is empty, as on the laptop.
* One dry run of kb_change.py drafts its INVENTED change with the real chain
  in a clone. It passes C0 to C8 and writes no CR byte. In legacy mode it
  stops at C0, as on the laptop.
* write_lf and the ledger of kb_change.py write LF, and in legacy mode CRLF.

No model and no network. The clones are "git clone --shared": they read the
objects of this repository and write nothing in it.
"""
from __future__ import annotations

import builtins
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
HARMONIZATION = HERE.parent
REPO = HARMONIZATION.parents[1]
READINESS = HARMONIZATION.parent / "readiness"
for _folder in (HARMONIZATION, READINESS, READINESS / "tests", HERE):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_change as cc  # noqa: E402
import code_change_fakes as fakes  # noqa: E402
import kb_change as kc  # noqa: E402
import windows_writes  # noqa: E402

REAL_GIT = fakes.REAL_GIT
S = kc.SCHEMA
HELPER = HERE / "windows_writes.py"
AUDIT_FILES = tuple(f"{S}/{name}" for name in (
    "contract-output-audit.json", "contract-output-audit.csv",
    "contract-output-audit.md", "official-manual-template-extract.json"))
# A short test file of KB_TESTS, so that C7 runs under the writes of Windows
# too, in a few seconds.
SHORT_KB_TESTS = ("test_own_use_page.py",)
DATE = "2026-10-09"
needs_git = unittest.skipUnless(REAL_GIT, "git is not installed")


def git(cwd, *args) -> str:
    return fakes.git(cwd, *[str(a) for a in args])


def clone_of_this_checkout(tmp: Path) -> tuple[Path, Path]:
    """origin.git and a laptop clone at HEAD, with the two writers of this checkout.

    The build script and the audit script of this checkout go into one more
    commit, so the tests run the code on disk and not only the code of HEAD.
    """
    common = git(REPO, "rev-parse", "--path-format=absolute", "--git-common-dir")
    head = git(REPO, "rev-parse", "HEAD")
    origin = tmp / "origin.git"
    git(tmp, "clone", "--quiet", "--bare", "--shared", common, origin)
    git(origin, "update-ref", "refs/heads/harmonization-2", head)
    checkout = tmp / "laptop" / "gld-ai-agent"
    checkout.parent.mkdir(parents=True)
    git(tmp, "clone", "--quiet", "--shared", "--branch", "harmonization-2", origin, checkout)
    for rel in (kc.CATALOG, kc.AUDIT):
        (checkout / rel).write_bytes((REPO / rel).read_bytes())
    git(checkout, "add", "--", kc.CATALOG, kc.AUDIT)
    git(checkout, "commit", "--quiet", "--allow-empty", "-m",
        "The two writers of the checkout under test")
    git(checkout, "push", "--quiet", "origin", "harmonization-2")
    return origin, checkout


def run_written(folder: Path, mode: str, *args) -> subprocess.CompletedProcess:
    """One script of the chain, with the text writes of Windows."""
    return subprocess.run([sys.executable, str(HELPER), mode, *args], cwd=str(folder),
                          capture_output=True, text=True, encoding="utf-8",
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


def generated(folder: Path) -> list[str]:
    """The files that the build and the audit write, as git names them."""
    names = git(folder, "ls-files", "-z", "--", f"{S}/contract schema",
                f"{S}/output schema").split("\0")
    return sorted(n for n in names if n) + list(AUDIT_FILES)


def not_committed_bytes(folder: Path, names) -> list[str]:
    """The files whose bytes on disk differ from the bytes of the commit."""
    staged = {}
    for line in git(folder, "ls-files", "-s", "-z", "--", *names).split("\0"):
        if line:
            meta, name = line.split("\t", 1)
            staged[name] = meta.split()[1]
    raw = git(folder, "hash-object", "--no-filters", "--", *names).split("\n")
    return [name for name, sha in zip(names, raw) if staged.get(name) != sha]


def windows_open_in_process(legacy: bool):
    """The writes of Windows in this process: builtins.open and io.open."""
    fake = windows_writes.make_open(legacy)
    return [mock.patch.object(builtins, "open", fake), mock.patch.object(io, "open", fake)]


def windows_chain_steps(mode: str):
    """Every Python step of the chain runs through windows_writes.py."""
    real = cc.run_bounded

    def run(argv, cwd, env, timeout):
        argv = list(argv)
        if argv and argv[0] == sys.executable:
            argv = [sys.executable, str(HELPER), mode, *argv[1:]]
        return real(argv, cwd, env, timeout)

    return mock.patch.object(cc, "run_bounded", run)


class TheEmulationTests(unittest.TestCase):
    """windows_writes.py gives CRLF for a plain text write, as Windows does."""

    def write(self, path: Path, legacy: bool, newline) -> bytes:
        patches = windows_open_in_process(legacy)
        for patch in patches:
            patch.start()
        try:
            if newline == "pathlib":
                path.write_text("a\nb\n", encoding="utf-8")
            else:
                with open(path, "w", encoding="utf-8", newline=newline) as handle:
                    handle.write("a\nb\n")
        finally:
            for patch in patches:
                patch.stop()
        return path.read_bytes()

    def test_each_kind_of_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.txt"
            for legacy, newline, expected in (
                    (False, "pathlib", b"a\r\nb\r\n"), (False, None, b"a\r\nb\r\n"),
                    (False, "\n", b"a\nb\n"), (False, "", b"a\nb\n"),
                    (True, "pathlib", b"a\r\nb\r\n"), (True, None, b"a\r\nb\r\n"),
                    (True, "\n", b"a\r\nb\r\n"), (True, "", b"a\r\nb\r\n")):
                with self.subTest(legacy=legacy, newline=newline):
                    self.assertEqual(expected, self.write(path, legacy, newline))
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("a\nb\n")
            self.assertEqual(b"a\nb\n", path.read_bytes(), "the patch must not stay")


class TheKBChangeWriterTests(unittest.TestCase):
    """write_lf and the ledger of kb_change.py, in both directions."""

    def write_both(self, legacy: bool, folder: Path) -> tuple[bytes, bytes]:
        page = folder / "VAR-x.md"
        ledger = folder / "settings" / kc.LEDGER_NAME
        tools = kc.KBTools(folder, ledger_path=ledger)
        patches = windows_open_in_process(legacy)
        for patch in patches:
            patch.start()
        try:
            kc.write_lf(page, "# An invented page\n\nOne line.\r\n")
            tools._record("kb_change_dry_run", folder="an invented folder")
            tools._record("kb_change_dry_run", folder="an invented folder")
        finally:
            for patch in patches:
                patch.stop()
        return page.read_bytes(), ledger.read_bytes()

    def test_lf_with_the_writes_of_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            page, ledger = self.write_both(False, Path(tmp))
        self.assertEqual(b"# An invented page\n\nOne line.\n", page)
        self.assertNotIn(b"\r", ledger)
        self.assertEqual(2, ledger.count(b"\n"))

    def test_crlf_without_the_lf_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            page, ledger = self.write_both(True, Path(tmp))
        self.assertEqual(b"# An invented page\r\n\r\nOne line.\r\n", page)
        self.assertEqual(2, ledger.count(b"\r\n"))


@needs_git
class TheBuildAndAuditTests(unittest.TestCase):
    """schema_catalog.py --build and the audit, with the writes of Windows."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, fakes.git_environment(self.tmp))
        patcher.start()
        self.addCleanup(patcher.stop)
        _, self.checkout = clone_of_this_checkout(self.tmp)

    def build_and_audit(self, mode: str) -> None:
        for args in ((kc.CATALOG, "--build"), (kc.AUDIT,)):
            done = run_written(self.checkout, mode, *args)
            self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_the_build_and_the_audit_write_the_bytes_of_the_commit(self):
        self.build_and_audit("windows")
        names = generated(self.checkout)
        contracts = [n for n in names if "/contract schema/" in n]
        self.assertTrue(contracts)
        self.assertEqual(2 * len(contracts) + len(AUDIT_FILES), len(names))
        self.assertEqual([], not_committed_bytes(self.checkout, names))
        self.assertEqual("", git(self.checkout, "status", "--porcelain"))
        check = run_written(self.checkout, "windows", kc.AUDIT, "--check")
        self.assertEqual(0, check.returncode, check.stdout + check.stderr)

    def test_without_the_lf_setting_git_status_lists_every_file(self):
        """The K4 result: every generated file is " M" and git diff is empty."""
        self.build_and_audit("legacy")
        names = generated(self.checkout)
        status = subprocess.run([REAL_GIT, "status", "--porcelain", "-z"],
                                cwd=str(self.checkout), capture_output=True, text=True,
                                check=True).stdout.split("\0")
        self.assertEqual(sorted(" M " + n for n in names), sorted(s for s in status if s))
        self.assertEqual(names, not_committed_bytes(self.checkout, names))
        self.assertEqual("", git(self.checkout, "diff"))
        sample = self.checkout / S / "contract schema" / "contract_age.json"
        self.assertIn(b"\r\n", sample.read_bytes())


@needs_git
class TheDryRunTests(unittest.TestCase):
    """One dry run of the INVENTED change, the real chain, the writes of Windows."""

    def dry_run(self, mode: str):
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        tmp = Path(tmp_dir.name).resolve()
        for patcher in (mock.patch.dict(os.environ, fakes.git_environment(tmp)),
                        mock.patch.object(cc, "_default_opener", _no_real_network)):
            patcher.start()
            self.addCleanup(patcher.stop)
        origin, checkout = clone_of_this_checkout(tmp)
        helper = ("!f() { test \"$1\" = get && echo username=x-access-token "
                  f"&& echo password={fakes.FAKE_TOKEN}; }}; f")
        git(checkout, "config", "credential.helper", helper)
        tools = kc.KBTools(checkout, work_dir=tmp / "work",
                           ledger_path=tmp / "settings" / kc.LEDGER_NAME,
                           git_exe=REAL_GIT, repository=fakes.REPOSITORY,
                           opener=fakes.FakeGitHub(origin, tmp),
                           kb_tests=SHORT_KB_TESTS, today=lambda: DATE,
                           sleep=lambda seconds: None, echo=lambda text: None)
        patches = windows_open_in_process(mode == "legacy") + [windows_chain_steps(mode)]
        for patch in patches:
            patch.start()
        try:
            status, text = tools.dry_run()
        finally:
            for patch in patches:
                patch.stop()
        ledger = (tmp / "settings" / kc.LEDGER_NAME).read_bytes()
        return tools, status, text, ledger, origin

    def test_the_dry_run_passes_and_writes_lf_only(self):
        tools, status, text, ledger, origin = self.dry_run("windows")
        self.assertEqual(0, status, text)
        self.assertIn("Result: PASSED. Every step of the chain passed.", text)
        draft = tools.last_draft
        # CHANGED (2026-11-12, section 10): 11 files. It was 9. The invented
        # change is also on the page of empstat_2, and empstat_2 has a
        # contract and an output schema again, so the draft builds them too.
        self.assertEqual(11, len(draft.files), draft.files)
        self.assertIn(f"In the worktree: 0 of {len(draft.files)} files have CRLF line ends.",
                      text)
        self.assertEqual([], not_committed_bytes(draft.folder, draft.files))
        for name in draft.files:
            self.assertNotIn(b"\r", (draft.folder / name).read_bytes(), name)
        self.assertEqual("", git(draft.folder, "status", "--porcelain",
                                 "--untracked-files=all"))
        self.assertNotIn(b"\r", ledger)
        self.assertEqual([], [line for line in git(origin, "for-each-ref",
                                                   "--format=%(refname:short)",
                                                   "refs/heads/kb/").splitlines() if line])

    def test_without_the_lf_setting_the_dry_run_stops_at_c0(self):
        tools, status, text, ledger, _ = self.dry_run("legacy")
        self.assertEqual(1, status, text)
        self.assertIn("Result: STOPPED. the KB draft stopped at C0: harmonization-2 itself "
                      "fails the check:", text)
        for name in ("contract schema/contract_age.json", "output schema/output_age.json",
                     "contract schema/contract_empstat.json"):
            self.assertIn(name, text)
        self.assertIsNone(tools.last_draft)
        self.assertIn(b"\r\n", ledger)


def _no_real_network(*args, **kwargs):
    raise AssertionError("a test tried to build the real GitHub opener")


if __name__ == "__main__":
    unittest.main()

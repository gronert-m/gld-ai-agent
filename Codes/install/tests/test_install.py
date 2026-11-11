"""Lifecycle tests use temporary repositories and no network or paid calls."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0] / "readiness"))
import gld
import release as release_export
import managed_source
import probe


def fixture(code, version="0.1.0"):
    code.mkdir(parents=True, exist_ok=True)
    files = {**{name: 'print("help")\n' for name in gld.COMMANDS.values()},
             "install.py": "# installer\n", "Codes/install/gld.py": "# manager\n",
             "Codes/install/launcher.py": "# launcher\n", "Codes/install/probe.py": "# probe\n",
             "Codes/install/requirements.lock": "rich==13.7.1\n",
             "docs/windows-install.md": "# Windows installation\n\nUse the published release.\n"}
    for name, data in files.items():
        path = code / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")
    manifest = {"format": 1, "version": version, "source_commit": "a" * 40,
                "notes": ["Example release."],
                "files": {name: hashlib.sha256((code / name).read_bytes()).hexdigest() for name in files}}
    gld.atomic_json(code / "release.json", manifest)
    return manifest


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gld install tests ")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "GLD"
        self.root.mkdir()
        self.old = self.root / "releases/old"
        self.new = self.root / "releases/new"
        fixture(self.old / "code")
        fixture(self.new / "code", "0.2.0")
        gld.activate(self.root, "old", bootstrap_python=sys.executable)

    def test_manifest_hash_and_missing_file(self):
        self.assertEqual(gld.verify_release(self.old / "code")["version"], "0.1.0")
        (self.old / "code/install.py").write_text("changed")
        with self.assertRaisesRegex(gld.InstallError, "failed its check"):
            gld.verify_release(self.old / "code")

    def test_documentation_only_change_invalidates_release(self):
        code = self.old / "code"
        original_manifest = (code / "release.json").read_bytes()
        self.assertEqual(gld.verify_release(code)["version"], "0.1.0")
        (code / "docs/windows-install.md").write_text(
            "# Revised installation instructions\n", encoding="utf-8")
        self.assertEqual((code / "release.json").read_bytes(), original_manifest)
        with self.assertRaisesRegex(gld.InstallError,
                                    r"Release file failed its check: docs/windows-install\.md"):
            gld.verify_release(code)

    def test_manifest_escape_refused(self):
        manifest = gld.read_json(self.old / "code/release.json")
        manifest["files"]["../outside"] = "x"
        gld.atomic_json(self.old / "code/release.json", manifest)
        with self.assertRaisesRegex(gld.InstallError, "outside"):
            gld.verify_release(self.old / "code")

    def test_incomplete_manifest_refused(self):
        manifest = gld.read_json(self.old / "code/release.json")
        del manifest["files"]["Codes/install/probe.py"]
        gld.atomic_json(self.old / "code/release.json", manifest)
        with self.assertRaisesRegex(gld.InstallError, "incomplete"):
            gld.verify_release(self.old / "code")

    def test_development_tree_is_not_a_release(self):
        with self.assertRaises(gld.InstallError):
            gld.verify_release(HERE.parents[1])

    def test_state_cannot_escape_release_directory(self):
        for name in ("../outside", "", str(self.root)):
            with self.assertRaises(gld.InstallError):
                gld.release_dir(self.root, name)

    def test_parallel_sessions_block_only_maintenance(self):
        with gld.session(self.root), gld.session(self.root):
            with self.assertRaisesRegex(gld.InstallError, "busy"):
                with gld.maintenance(self.root):
                    self.fail("must not enter maintenance")
        with gld.maintenance(self.root):
            pass

    def test_maintenance_blocks_new_session(self):
        with gld.maintenance(self.root):
            with self.assertRaisesRegex(gld.InstallError, "busy"):
                with gld.session(self.root):
                    self.fail("must not launch during update")

    def test_dead_lease_is_cleaned(self):
        path = self.root / "sessions/dead.lock"
        path.parent.mkdir()
        path.write_bytes(b"0")
        with gld.maintenance(self.root):
            self.assertFalse(path.exists())

    def test_failed_preparation_keeps_active(self):
        before = (self.root / "current.json").read_bytes()
        with patch.object(gld, "git", side_effect=lambda *a, **kw: fixture(Path(a[-1]), "0.2.0")), \
             patch.object(gld, "prepare", side_effect=gld.InstallError("pip failed")):
            with self.assertRaisesRegex(gld.InstallError, "pip failed"):
                gld.update(self.root)
        self.assertEqual((self.root / "current.json").read_bytes(), before)

    def test_update_activation_and_notes(self):
        with patch.object(gld, "git", side_effect=lambda *a, **kw: fixture(Path(a[-1]), "0.2.0")), \
             patch.object(gld, "prepare", return_value=("new", {})), redirect_stdout(io.StringIO()) as screen:
            self.assertEqual(gld.update(self.root), 0)
        self.assertIn("Example release.", screen.getvalue())
        self.assertEqual(gld.current(self.root)["active"], "new")
        self.assertEqual(gld.current(self.root)["previous"], "old")

    def test_same_version_does_not_install(self):
        with patch.object(gld, "git", side_effect=lambda *a, **kw: fixture(Path(a[-1]))), \
             patch.object(gld, "prepare") as prepare:
            self.assertEqual(gld.update(self.root), 0)
        prepare.assert_not_called()

    def test_rewritten_version_is_refused(self):
        def fetch(*args, **kwargs):
            path = Path(args[-1])
            manifest = fixture(path)
            manifest["source_commit"] = "b" * 40
            gld.atomic_json(path / "release.json", manifest)
        with patch.object(gld, "git", side_effect=fetch):
            with self.assertRaisesRegex(gld.InstallError, "published version changed"):
                gld.update(self.root)

    def test_rollback_checks_before_switching(self):
        gld.activate(self.root, "new", bootstrap_python=sys.executable, previous="old")
        with patch.object(gld, "smoke", side_effect=gld.InstallError("check failed")):
            with self.assertRaises(gld.InstallError):
                gld.rollback(self.root)
        self.assertEqual(gld.current(self.root)["active"], "new")
        with patch.object(gld, "smoke"):
            gld.rollback(self.root)
        self.assertEqual(gld.current(self.root)["active"], "old")
        self.assertEqual(gld.current(self.root)["previous"], "new")

    def test_bat_quotes_paths_and_preserves_exit(self):
        bat = gld.bat_text(r"C:\Program Files\Python\python.exe", r"C:\Users\A B\GLD\launcher.py", "harmonization")
        self.assertIn('start "" /wait /b "C:\\Program Files\\Python\\python.exe"', bat)
        self.assertIn('harmonization %*', bat)
        self.assertIn('exit /b %ERRORLEVEL%', bat)
        self.assertNotIn('powershell', bat.lower())
        with self.assertRaises(gld.InstallError):
            gld.bat_text("C:/%secret%/python", "launcher.py", "gld")

    @unittest.skipUnless(sys.platform == "win32", "Windows batch execution")
    def test_uninstall_batch_finishes_after_removing_itself(self):
        script = self.root / "remove_launcher.py"
        script.write_text("from pathlib import Path\nimport sys\n"
                          "Path(__file__).with_name('trial.bat').unlink()\n"
                          "raise SystemExit(int(sys.argv[-1]))\n", encoding="utf-8")
        batch = self.root / "trial.bat"
        (self.root / "uninstall.bat").write_bytes(
            gld.bat_text(sys.executable, script, "gld", forward_uninstall=False).encode("utf-8"))
        for expected in (0, 1, 2, 37):
            with self.subTest(expected=expected):
                batch.write_bytes(gld.bat_text(sys.executable, script, "gld").encode("utf-8"))
                result = subprocess.run(["cmd.exe", "/d", "/c", "trial.bat", "uninstall", str(expected)],
                                        cwd=self.root, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertFalse(batch.exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows batch execution")
    def test_normal_batch_preserves_child_exit_codes(self):
        script = self.root / "exit_status.py"
        script.write_text("import sys\nraise SystemExit(int(sys.argv[-1]))\n", encoding="utf-8")
        batch = self.root / "trial.bat"
        for command in ("gld", "harmonization"):
            for expected in (0, 2, 37):
                with self.subTest(command=command, expected=expected):
                    batch.write_bytes(gld.bat_text(sys.executable, script, command).encode("utf-8"))
                    result = subprocess.run(["cmd.exe", "/d", "/c", "trial.bat", str(expected)],
                                            cwd=self.root, capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, expected, result.stderr)
                    self.assertTrue(batch.exists())

    def test_uninstall_restores_previous_launchers_preserves_edits_and_settings(self):
        target = self.root / "bin"
        target.mkdir()
        old = b'@echo off\r\n"python" "C:\\old\\harmonize.py" %*\r\n'
        (target / "harmonization.bat").write_bytes(old)
        settings = self.root / "settings.json"
        settings.write_text('{"keep":true}')
        gld.install_launchers(self.root, target, sys.executable)
        (target / "wba.bat").write_bytes(b"user changed this")
        gld.uninstall(self.root)
        self.assertEqual((target / "harmonization.bat").read_bytes(), old)
        self.assertEqual((target / "wba.bat").read_bytes(), b"user changed this")
        self.assertFalse((target / "gld.bat").exists())
        self.assertFalse((self.root / "current.json").exists())
        self.assertEqual(settings.read_text(), '{"keep":true}')

    def test_conflict_does_not_overwrite_any_launcher(self):
        target = self.root / "bin"
        target.mkdir()
        other = target / "wba.bat"
        other.write_bytes(b"other program")
        with self.assertRaises(gld.InstallError):
            gld.install_launchers(self.root, target, sys.executable)
        self.assertEqual(other.read_bytes(), b"other program")
        self.assertFalse((target / "gld.bat").exists())

    def test_failed_stage_removes_only_new_release(self):
        with patch.object(gld, "git", side_effect=gld.InstallError("clone failed")):
            with self.assertRaises(gld.InstallError):
                gld.prepare(self.root, self.old / "code", sys.executable)
        self.assertEqual({p.name for p in (self.root / "releases").iterdir()}, {"old", "new"})
        self.assertEqual(gld.current(self.root)["active"], "old")

    def test_tool_edits_are_redirected_only_in_installed_release(self):
        with patch.dict(os.environ, {"GLD_INSTALL_ROOT": str(self.root)}):
            self.assertEqual(managed_source.development_root(self.old / "code"), self.root / "development")
            external = Path(self.tmp.name) / "my own checkout"
            self.assertEqual(managed_source.development_root(external), external)

    def test_existing_settings_need_no_questions(self):
        stata = self.root / "Stata.exe"
        stata.touch()
        values = {"WB_TEAM_NAME": "test-team", "STATA_EXE": str(stata),
                  "WB_AUTH_METHOD": "desktop", "MAIFACTORY_MODEL": "test-model"}
        with patch.object(probe.gld_settings, "get", side_effect=lambda key, default="": values.get(key, default)), \
             patch.object(probe.gld_settings, "save") as save, \
             patch.object(probe, "settings", return_value={"problems": []}), \
             patch("builtins.input", side_effect=AssertionError("should not ask")):
            self.assertEqual(probe.configure(), 0)
            save.assert_not_called()

    def test_incomplete_settings_have_distinct_exit_code(self):
        with patch.object(probe.gld_settings, "get", return_value=""), \
             patch.object(probe.gld_settings, "save"), \
             patch.object(probe.gld_settings, "find_stata", return_value=""), \
             patch.object(probe, "settings", return_value={"problems": ["Stata is absent"]}), \
             patch("builtins.input", side_effect=AssertionError("non-interactive")):
            self.assertEqual(probe.configure(interactive=False), 2)

    def test_package_release_allowlist(self):
        for path in (*gld.COMMANDS.values(), "Codes/readiness/prompts/brief.md",
                     ".gitignore",
                     ".github/workflows/release-integrity.yml", "docs/windows-install.md",
                     "Codes/docreview/PROMPT_VERSIONS.md",
                     "Codes/docreview/future-prompt-reference.md",
                     "skills/gld_labor_status/SKILL.md",
                     "skills/gld_labor_status/references/sources.md",
                     "skills/gld-report-pr-workflow/scripts/publish_report_pr.sh",
                     "Codes/harmonization/templates/template.do",
                     "Codes/harmonization/prompts/reuse-assessment.md",
                     "Codes/harmonization/schemas/reuse-assessment.schema.json",
                     "Codes/harmonization/compare_assessment.py",
                     "Codes/harmonization/compare_session.py",
                     "Environment Prepping/GLD Schema/output schema/output_age.json",
                     "Environment Prepping/GLD Schema/LAB/VAR-lstatus.md",
                     "Environment Prepping/blocking_conditions.yaml"):
            self.assertTrue(release_export.included(path), path)
        for path in ("runs/results/a/console.log", "GEO/raw.dta", "credentials.env",
                     ".github/workflows/windows-install.yml",
                     "Codes/readiness/tests/fixtures/data.dta", "skills/a/tests/fixture.dta",
                     "Codes/harmonization/tests/test_a.py", "Environment Prepping/build_specs/build.md",
                     "Environment Prepping/harmonization_block_design.md", "All_skills_in_one.docx"):
            self.assertFalse(release_export.included(path), path)

    def test_subprocess_errors_do_not_echo_credentials(self):
        process = MagicMock()
        process.__enter__.return_value = process
        process.communicate.return_value = ("https://secret@private.example", "token-value")
        process.returncode = 1
        with patch.object(gld.subprocess, "Popen", return_value=process):
            with self.assertRaises(gld.InstallError) as caught:
                gld.run(["git", "fetch"])
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("token-value", str(caught.exception))

    def test_timeout_stops_child_process(self):
        process = MagicMock()
        process.__enter__.return_value = process
        process.communicate.side_effect = [subprocess.TimeoutExpired("git", 1), ("", "")]
        with patch.object(gld.subprocess, "Popen", return_value=process), \
             patch.object(gld.subprocess, "run"), \
             patch.object(gld.os, "killpg", create=True):
            with self.assertRaisesRegex(gld.InstallError, "TimeoutExpired"):
                gld.run(["git", "fetch"], timeout=1)
        process.kill.assert_called_once()

    def test_interrupted_launcher_write_restores_previous_files(self):
        target = self.root / "bin"
        target.mkdir()
        previous = b'@echo off\npython C:\\old\\harmonize.py %*\n'
        path = target / "harmonization.bat"
        path.write_bytes(previous)
        real_write = Path.write_bytes
        failed = False

        def write(path, data):
            nonlocal failed
            if path.name == "wba.bat" and not failed:
                failed = True
                raise OSError("disk write failed")
            return real_write(path, data)

        with patch.object(Path, "write_bytes", write):
            with self.assertRaises(OSError):
                gld.install_launchers(self.root, target, sys.executable)
        self.assertEqual(path.read_bytes(), previous)
        self.assertFalse((target / "gld.bat").exists())
        self.assertFalse((self.root / "launchers.json").exists())
        self.assertFalse((self.root / "uninstall.bat").exists())


if __name__ == "__main__":
    unittest.main()

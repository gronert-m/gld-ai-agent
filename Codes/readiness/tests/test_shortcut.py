"""Tests for the PATH shortcut the setup interview offers.

PATH is the one setting that breaks every other program on the machine when
it is written badly, so these tests care most about what is NOT done: nothing
removed, nothing duplicated, the old value saved first, and the registry
value's type preserved.

Every test redirects the config folder and the shell profile into a temporary
directory. None of them touches the real ones.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import shortcut  # noqa: E402


class FakeRegistry:
    """The USER PATH, as the registry holds it: a value and a type."""

    REG_SZ = 1
    REG_EXPAND_SZ = 2

    def __init__(self, value: str = "", kind: int = REG_EXPAND_SZ):
        self.value = value
        self.kind = kind
        self.writes = 0

    def read(self):
        return self.value, self.kind

    def write(self, value, kind):
        self.value = value
        self.kind = kind
        self.writes += 1


class ShortcutFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        self.repo = self.home / "gld-ai-agent"
        self.readiness = self.repo / "Codes" / "readiness"
        self.wba = self.repo / "wba"
        self.readiness.mkdir(parents=True)
        self.wba.mkdir(parents=True)
        (self.readiness / "harmonization-readiness.bat").write_text("rem")
        (self.wba / "wba.bat").write_text("rem")
        # the config folder every backup goes into
        self.config = self.home / ".gld-readiness" / "config.json"
        patcher = mock.patch.dict(
            os.environ, {"GLD_READINESS_CONFIG": str(self.config)})
        patcher.start()
        self.addCleanup(patcher.stop)

    @property
    def folders(self) -> list[Path]:
        return [self.readiness, self.wba]

    def backups(self, stem: str) -> list[Path]:
        folder = self.config.parent
        return sorted(folder.glob(f"{stem}*")) if folder.is_dir() else []


class FindingTheLaunchersTests(ShortcutFixture):
    def test_it_finds_both_launcher_folders(self) -> None:
        self.assertEqual(shortcut.launcher_dirs(self.repo), self.folders)

    def test_a_folder_without_its_launcher_is_never_added(self) -> None:
        (self.wba / "wba.bat").unlink()

        self.assertEqual(shortcut.launcher_dirs(self.repo), [self.readiness])

    def test_an_unrecognisable_repo_yields_nothing_to_add(self) -> None:
        self.assertEqual(shortcut.launcher_dirs(self.home / "elsewhere"), [])
        self.assertIn("nothing was changed",
                      " ".join(shortcut.install([])).lower())


class ComparingPathEntriesTests(ShortcutFixture):
    def test_an_entry_already_there_is_not_added_again(self) -> None:
        value = os.pathsep.join(["C:/Windows", str(self.readiness)])

        self.assertEqual(shortcut.missing_from(value, self.folders), [self.wba])

    def test_a_trailing_separator_and_quotes_do_not_fool_it(self) -> None:
        value = os.pathsep.join([f'"{self.readiness}{os.sep}"', str(self.wba)])

        self.assertEqual(shortcut.missing_from(value, self.folders), [])

    def test_an_entry_written_with_a_variable_is_recognised(self) -> None:
        # Each platform expands its own syntax, and this runs on both.
        form = "%MYREPO%" if sys.platform.startswith("win") else "$MYREPO"
        with mock.patch.dict(os.environ, {"MYREPO": str(self.repo)}):
            value = form + os.sep + os.path.join("Codes", "readiness")
            missing = shortcut.missing_from(value, self.folders)

        self.assertEqual(missing, [self.wba])

    def test_an_empty_path_means_both_are_missing(self) -> None:
        self.assertEqual(shortcut.missing_from("", self.folders), self.folders)
        self.assertEqual(shortcut.missing_from(os.pathsep * 3, self.folders),
                         self.folders)


class WindowsPathTests(ShortcutFixture):
    """The registry branch, driven through a fake registry."""

    def install(self, registry: FakeRegistry) -> list[str]:
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(shortcut, "read_user_path", registry.read), \
                mock.patch.object(shortcut, "write_user_path", registry.write), \
                mock.patch.object(shortcut, "announce_change", lambda: None):
            return shortcut.install(self.folders)

    def test_it_appends_and_keeps_every_existing_entry(self) -> None:
        # Neutral entries: the separator differs between the machine that
        # runs these tests and the machine that runs the tool.
        existing = [str(self.home / "one"), str(self.home / "two")]
        registry = FakeRegistry(os.pathsep.join(existing))

        lines = self.install(registry)

        parts = registry.value.split(os.pathsep)
        self.assertEqual(parts[:2], existing)
        self.assertEqual(parts[2:], [str(self.readiness), str(self.wba)])
        self.assertIn("Added to your PATH", " ".join(lines))
        self.assertIn("open a new one", " ".join(lines))

    def test_it_keeps_the_value_type_so_variables_still_expand(self) -> None:
        registry = FakeRegistry("%USERPROFILE%\\bin",
                                FakeRegistry.REG_EXPAND_SZ)

        self.install(registry)

        self.assertEqual(registry.kind, FakeRegistry.REG_EXPAND_SZ)
        self.assertIn("%USERPROFILE%\\bin", registry.value)

    def test_a_plain_string_path_is_written_back_as_a_plain_string(self) -> None:
        registry = FakeRegistry(r"C:\tools", FakeRegistry.REG_SZ)

        self.install(registry)

        self.assertEqual(registry.kind, FakeRegistry.REG_SZ)

    def test_the_old_value_is_saved_before_anything_is_written(self) -> None:
        before = os.pathsep.join([str(self.home / "one"), str(self.home / "two")])
        registry = FakeRegistry(before)

        self.install(registry)

        saved = self.backups("path_before_shortcut")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(), before)

    def test_running_it_twice_changes_nothing_the_second_time(self) -> None:
        registry = FakeRegistry(str(self.home / "one"))

        self.install(registry)
        first = registry.value
        lines = self.install(registry)

        self.assertEqual(registry.value, first)
        self.assertEqual(registry.writes, 1)
        self.assertIn("already", " ".join(lines).lower())

    def test_a_registry_failure_changes_nothing_and_says_so(self) -> None:
        def explode():
            raise PermissionError("access is denied")

        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(shortcut, "read_user_path", explode):
            lines = shortcut.install(self.folders)

        self.assertIn("Could not change your PATH", lines[0])
        self.assertIn("Nothing was changed", " ".join(lines))
        self.assertEqual(self.backups("path_before_shortcut"), [])

    def test_a_blank_path_entry_is_kept(self) -> None:
        # A PATH that ends with a separator, or holds a doubled one, carries
        # blank entries. The offer promises to remove nothing.
        before = os.pathsep.join(
            [str(self.home / "one"), "", str(self.home / "two"), ""])
        registry = FakeRegistry(before)

        self.install(registry)

        parts = registry.value.split(os.pathsep)
        self.assertEqual(parts[:4], before.split(os.pathsep))
        self.assertEqual(parts[4:], [str(self.readiness), str(self.wba)])

    def test_an_empty_user_path_gains_no_leading_separator(self) -> None:
        registry = FakeRegistry("")

        self.install(registry)

        self.assertEqual(registry.value.split(os.pathsep),
                         [str(self.readiness), str(self.wba)])

    def test_it_never_reads_the_joined_environment_path(self) -> None:
        # os.environ["PATH"] holds the system and user halves already joined.
        # Writing that back into the user half is the bug this guards.
        user_half = str(self.home / "just-the-user-half")
        registry = FakeRegistry(user_half)
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join(
                [str(self.home / "system-half"), user_half])}):
            self.install(registry)

        self.assertNotIn("system-half", registry.value)


class PosixProfileTests(ShortcutFixture):
    def profile(self) -> Path:
        return self.home / ".zshrc"

    def install(self) -> list[str]:
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(shortcut, "profile_path", self.profile):
            return shortcut.install(self.folders)

    def test_it_appends_a_marked_block_and_keeps_the_file(self) -> None:
        self.profile().write_text("export EDITOR=vim\n")

        lines = self.install()

        text = self.profile().read_text()
        self.assertIn("export EDITOR=vim", text)
        self.assertIn(shortcut.MARK_START, text)
        self.assertIn(str(self.readiness), text)
        self.assertIn(str(self.wba), text)
        self.assertIn("Open a new terminal", " ".join(lines))

    def test_the_profile_is_saved_before_it_is_changed(self) -> None:
        self.profile().write_text("export EDITOR=vim\n")

        self.install()

        saved = self.backups(".zshrc_before_shortcut")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(), "export EDITOR=vim\n")

    def test_running_it_twice_adds_the_block_once(self) -> None:
        # DECLARED CHANGE: the second run used to answer "already carries the
        # block". It now checks the folders too, so the honest answer is that
        # they are already named there.
        self.install()
        first = self.profile().read_text()
        lines = self.install()

        self.assertEqual(self.profile().read_text(), first)
        self.assertEqual(first.count(shortcut.MARK_START), 1)
        self.assertIn("already", " ".join(lines).lower())
        self.assertIn("Nothing changed", " ".join(lines))

    def test_a_missing_profile_is_created_without_a_backup(self) -> None:
        self.assertFalse(self.profile().exists())

        self.install()

        self.assertTrue(self.profile().exists())
        self.assertEqual(self.backups(".zshrc_before_shortcut"), [])

    def test_the_profile_chosen_follows_the_shell_and_the_platform(self) -> None:
        # DECLARED CHANGE: this used to assert bash -> .bashrc on every
        # platform, which is wrong on macOS and is the defect being fixed. A
        # terminal there starts a LOGIN bash, which reads .bash_profile and
        # never reads .bashrc. Path.home() is redirected so the test never
        # looks at the real home folder.
        cases = (
            ("linux", "/bin/zsh", ".zshrc"),
            ("linux", "/bin/bash", ".bashrc"),
            ("darwin", "/bin/bash", ".bash_profile"),
            ("darwin", "/usr/bin/fish", ".profile"),
            ("darwin", "", ".profile"),
        )
        for platform, shell, expected in cases:
            with mock.patch.object(sys, "platform", platform), \
                    mock.patch.dict(os.environ, {"SHELL": shell}, clear=False), \
                    mock.patch.object(Path, "home",
                                      staticmethod(lambda: self.home)):
                os.environ.pop("ZDOTDIR", None)
                self.assertEqual(shortcut.profile_path().name, expected,
                                 f"{platform} {shell}")

    def test_macos_bash_appends_to_a_file_that_is_already_there(self) -> None:
        # bash reads the FIRST of .bash_profile, .bash_login and .profile that
        # exists. Creating .bash_profile beside an existing .profile would
        # stop bash reading .profile at all.
        (self.home / ".profile").write_text("export EDITOR=vim\n")
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.dict(os.environ, {"SHELL": "/bin/bash"}, clear=False), \
                mock.patch.object(Path, "home", staticmethod(lambda: self.home)):
            self.assertEqual(shortcut.profile_path().name, ".profile")

    def test_an_unknown_shell_is_not_promised_that_the_command_works(self) -> None:
        with mock.patch.dict(os.environ, {"SHELL": "/usr/local/bin/fish"},
                             clear=False):
            lines = self.install()

        self.assertNotIn("the short command works", " ".join(lines))
        self.assertIn("fish", " ".join(lines))

    def test_a_folder_already_on_path_by_hand_is_not_added_twice(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join(
                [str(self.readiness), str(self.wba)])}):
            lines = self.install()

        self.assertFalse(self.profile().exists())
        self.assertIn("already on your PATH", " ".join(lines))

    def test_a_second_copy_of_the_repo_is_reported_not_silently_ignored(self) -> None:
        self.install()
        other = self.home / "second-clone" / "Codes" / "readiness"
        other.mkdir(parents=True)
        (other / "harmonization-readiness.bat").write_text("rem")

        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(shortcut, "profile_path", self.profile):
            lines = shortcut.install([other])

        joined = " ".join(lines)
        self.assertIn("already carries the block", joined)
        self.assertIn("second-clone", joined)


class TheOfferTests(ShortcutFixture):
    def offer(self, answer: str) -> list[str]:
        with mock.patch.object(shortcut, "launcher_dirs",
                               lambda root=None: self.folders), \
                mock.patch.object(shortcut, "on_current_path", lambda f: []), \
                mock.patch.object(shortcut, "install",
                                  lambda folders=None: ["INSTALLED"]):
            return shortcut.offer(confirm=lambda prompt: answer)

    def test_anything_that_is_not_a_yes_leaves_the_path_alone(self) -> None:
        """ASSERTION CHANGED. "y" used to be a refusal here and is a yes
        now, by the pipeline's one rule. Everything genuinely not a yes is
        still asserted to be one, including an empty line.

        CHANGED (2026-10-15, reply style): "sure" and "YES please" moved to
        the yes list below, and "yes no" and "please" are new here. The
        owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        recognized", and the plan he approved added "sure" and "yes
        please"."""
        for answer in ("", "  ", "n", "no", "nope", "yes no", "please",
                       "yesterday", "later"):
            self.assertEqual(self.offer(answer), ["Left your PATH alone."],
                             answer)

    def test_a_typed_yes_installs(self) -> None:
        # CHANGED (2026-10-15, reply style): "sure", "ok" and "YES please"
        # are a yes too.
        for answer in ("yes", "  YES  ", "y", "Y", "yeah", "yep", "Yes.",
                       "sure", "ok", "YES please"):
            self.assertEqual(self.offer(answer), ["INSTALLED"], answer)

    def test_it_does_not_ask_when_the_command_already_works(self) -> None:
        asked = []
        with mock.patch.object(shortcut, "launcher_dirs",
                               lambda root=None: self.folders), \
                mock.patch.object(shortcut, "on_current_path",
                                  lambda f: self.folders):
            lines = shortcut.offer(confirm=lambda p: asked.append(p) or "yes")

        self.assertEqual(asked, [])
        self.assertIn("already type the short command", lines[0])


class ConfigureCallsItTests(ShortcutFixture):
    def test_the_interview_ends_by_offering_the_shortcut(self) -> None:
        import gld_settings

        # CHANGED (2026-10-01, gateway sign-in): the interview asks three
        # more questions before the shortcut (the sign-in method, the
        # credentials file and the scope), so three more Enters come
        # before the "no". The assertions do not change. Owner's go-ahead:
        # "Yes, keep 5.6 sol, then build this overnight as well" (brief
        # item 3: --configure asks for WB_AUTH_METHOD, WB_CREDENTIALS_FILE
        # and WB_AUTH_SCOPE).
        answers = iter(["gld-test", "", "", "", "", "", "no"])
        # configure() calls offer() with no confirm, so this proves the
        # prompt reaches the real input() and a "no" stops there.
        with mock.patch("builtins.input", lambda prompt="": next(answers)), \
                mock.patch.object(shortcut, "launcher_dirs",
                                  lambda root=None: self.folders), \
                mock.patch.object(shortcut, "on_current_path", lambda f: []):
            gld_settings.configure()

        self.assertTrue(self.config.exists())
        import json
        self.assertEqual(json.loads(self.config.read_text())["WB_TEAM_NAME"],
                         "gld-test")


if __name__ == "__main__":
    unittest.main()

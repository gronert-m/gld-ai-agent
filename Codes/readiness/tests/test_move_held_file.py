"""Tests for a move or a rename of a file that another program holds.

Added 2026-10-15 (held file). The owner, 2026-10-15: "i told the agent to
move it to the archive in Data/Original/Archive and it did. Then i ran data
check again but still the data check is flagging that the file is still in
Data/Original... It only created a copy." The move used shutil.move. On
Windows a held file (OneDrive, an open program) refuses the rename, and
shutil.move then copies the file and fails to delete the source.

The Mac reproduces that case: os.rename and os.unlink raise
PermissionError, as Windows does for a held file. Each rule is tested in
both directions. All files and names are invented. No model call and no
network call.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
import sys  # noqa: E402

sys.path.insert(0, str(HERE.parent))

import runlog  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

MASTER = "ZZZ_2025_LFS_V01_M"


def held(*args, **kwargs):
    """What Windows raises for a file that another program holds."""
    raise PermissionError(32, "The process cannot access the file because "
                              "it is being used by another process")


class HeldCase(unittest.TestCase):

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.master = base / "ZZZ_2025_LFS" / MASTER
        self.archive = self.master / "Data" / "Original" / "Archive"
        self.archive.mkdir(parents=True)
        (self.master / "Data" / "Stata").mkdir(parents=True)
        self.meta = base / "meta"
        self.meta.mkdir()
        self.source = self.master / "Data" / "Original" / "held.nesstar"
        self.source.write_bytes(b"invented bytes of a file no reader opens")
        self.tools = SurveyTools(self.master, metadata_dir=self.meta)
        self.panels: list[str] = []
        patches = [
            mock.patch.object(survey_tools.ui, "confirm_panel",
                              side_effect=lambda action, lines:
                              self.panels.append(" ".join(lines))),
            # The waits of file_retry, so the test does not sleep 5 s.
            mock.patch.object(survey_tools._file_retry(), "sleep"),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def move(self) -> str:
        return self.tools.move_file("Data/Original/held.nesstar",
                                    "Data/Original/Archive",
                                    confirm=lambda _: "yes")

    def data_log(self) -> list[dict]:
        return list(runlog.History(self.meta, "data").entries)


class TestAHeldFileIsNeverCopied(HeldCase):

    def test_a_held_file_leaves_no_copy_and_says_nothing_was_moved(self):
        with mock.patch("os.rename", side_effect=held), \
                mock.patch("os.unlink", side_effect=held):
            out = self.move()
        self.assertEqual(
            "Nothing was moved: the system says another program is using "
            "held.nesstar (for example OneDrive or an open program). Close "
            "it or wait for OneDrive to finish, then ask again.", out)
        self.assertTrue(self.source.is_file())
        self.assertEqual([], list(self.archive.iterdir()))
        self.assertFalse((self.meta / survey_tools.CHANGES_FILENAME).exists())
        failed = [e for e in self.data_log() if e.get("kind") == "not_moved"]
        self.assertEqual(1, len(failed))
        self.assertEqual("failed", failed[0]["outcome"])
        self.assertEqual("Data/Original/held.nesstar", failed[0]["from"])
        self.assertEqual("Data/Original/Archive/held.nesstar", failed[0]["to"])
        self.assertEqual("Data/Original/held.nesstar was not moved to "
                         "Data/Original/Archive/held.nesstar: another program "
                         "is using the file.", runlog.sentence(failed[0]))
        self.assertFalse(any(e.get("kind") == "moved"
                             for e in self.data_log()))

    def test_the_rename_is_tried_again_before_it_gives_up(self):
        calls = []

        def refuse_then_allow(source, target):
            calls.append(source)
            if len(calls) < 3:
                held()
            return real_rename(source, target)

        import os  # noqa: PLC0415
        real_rename = os.rename
        with mock.patch("os.rename", side_effect=refuse_then_allow):
            out = self.move()
        self.assertEqual(3, len(calls))
        self.assertIn("moved: Data/Original/held.nesstar -> "
                      "Data/Original/Archive/held.nesstar", out)
        self.assertFalse(self.source.exists())

    def test_a_held_file_is_not_renamed_either(self):
        with mock.patch("os.rename", side_effect=held):
            out = self.tools.rename_file("Data/Original/held.nesstar",
                                         "held_old.nesstar",
                                         confirm=lambda _: "yes")
        self.assertTrue(out.startswith("Nothing was renamed: the system says "
                                       "another program is using "
                                       "held.nesstar"), out)
        self.assertTrue(self.source.is_file())
        self.assertFalse((self.source.parent / "held_old.nesstar").exists())

    def test_another_refusal_says_nothing_was_moved(self):
        with mock.patch("os.rename",
                        side_effect=OSError(18, "Invalid cross-device link")):
            out = self.move()
        self.assertEqual("Nothing was moved: the system refused it (OSError: "
                         "Invalid cross-device link). "
                         "Data/Original/held.nesstar stays where it is.", out)
        self.assertTrue(self.source.is_file())
        self.assertEqual([], list(self.archive.iterdir()))

    def test_a_rename_that_leaves_the_source_is_not_recorded(self):
        with mock.patch("os.rename"):  # reports success and moves nothing
            out = self.move()
        self.assertIn("did not finish", out)
        self.assertFalse((self.meta / survey_tools.CHANGES_FILENAME).exists())


class TestANormalMoveStillWorks(HeldCase):

    def test_a_normal_move_is_done_and_recorded(self):
        out = self.move()
        self.assertEqual("moved: Data/Original/held.nesstar -> "
                         "Data/Original/Archive/held.nesstar. Recorded in "
                         f"{survey_tools.CHANGES_FILENAME}.", out)
        self.assertFalse(self.source.exists())
        self.assertEqual(b"invented bytes of a file no reader opens",
                         (self.archive / "held.nesstar").read_bytes())
        changes = json.loads((self.meta / survey_tools.CHANGES_FILENAME)
                             .read_text())["changes"]
        self.assertEqual("move", changes[-1]["action"])
        moved = [e for e in self.data_log() if e.get("kind") == "moved"]
        self.assertEqual(1, len(moved))
        self.assertFalse(any(e.get("kind") == "not_moved"
                             for e in self.data_log()))

    def test_a_normal_rename_is_done(self):
        out = self.tools.rename_file("Data/Original/held.nesstar",
                                     "held_old.nesstar",
                                     confirm=lambda _: "yes")
        self.assertIn("renamed: ", out)
        self.assertTrue((self.source.parent / "held_old.nesstar").is_file())
        self.assertFalse(self.source.exists())


class TestTheIdenticalCopyNote(HeldCase):

    def test_an_identical_copy_in_the_archive_is_named_before_the_question(self):
        # The state that the old fault left: the same bytes in the archive.
        (self.archive / "held.nesstar").write_bytes(self.source.read_bytes())
        out = self.move()
        self.assertIn("An identical copy of held.nesstar is already in "
                      "Data/Original/Archive, probably from a move that did "
                      "not finish.", self.panels[-1])
        self.assertIn("held.nesstar already exists in Data/Original/Archive. "
                      "Nothing is overwritten: the file takes the name "
                      "held1.nesstar.", self.panels[-1])
        self.assertIn("Data/Original/Archive/held1.nesstar", out)
        self.assertFalse(self.source.exists())

    def test_a_different_file_of_that_name_gets_no_note(self):
        (self.archive / "held.nesstar").write_bytes(b"an older delivery")
        out = self.move()
        self.assertNotIn("identical copy", self.panels[-1])
        self.assertIn("Nothing is overwritten", self.panels[-1])
        self.assertIn("Data/Original/Archive/held1.nesstar", out)
        self.assertEqual(b"an older delivery",
                         (self.archive / "held.nesstar").read_bytes())


class TestTheMoveBackIsRefused(HeldCase):
    """Why the owner read "it cannot move the file out of Archive". After
    the old fault, the original was still in Data/Original, so the move of
    the archive copy back would overwrite it. The no-overwrite rule refuses
    it. The rule stays."""

    def test_the_move_back_onto_the_original_is_refused(self):
        (self.archive / "held.nesstar").write_bytes(self.source.read_bytes())
        out = self.tools.move_file("Data/Original/Archive/held.nesstar",
                                   "Data/Original", confirm=lambda _: "yes")
        self.assertEqual("refusing: 'Data/Original/held.nesstar' already "
                         "exists, and nothing is ever overwritten.", out)

    def test_a_file_can_leave_an_archive(self):
        """The other direction: no rule refuses a source in an archive."""
        moved = self.archive / "old.nesstar"
        moved.write_bytes(b"an older delivery")
        out = self.tools.move_file("Data/Original/Archive/old.nesstar",
                                   "Data/Original", confirm=lambda _: "yes")
        self.assertIn("moved: Data/Original/Archive/old.nesstar -> "
                      "Data/Original/old.nesstar", out)
        self.assertFalse(moved.exists())


if __name__ == "__main__":
    unittest.main()

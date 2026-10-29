#!/usr/bin/env python3
"""Tests for copy_file, the chat's gated copy, and for moves into Data/Archive.

The owner, 2026-10-01: "No let me copy data files, stop being so strict. We
need to flag when copying into Doc that it cant be done safely, but are you
sure you want ot proceed? If a copy results in duplicate file name, that
should be flagged and rpopose a rename..."

So copy_file copies any file into any existing folder of the survey. The
guards against loss stay and are tested in the stop direction: the survey
confinement, the protected ReadMe, no overwrite, the misplaced-archive rule,
a typed yes and a record. The flags are tested in the allow direction: a
flag never refuses.

The owner on Data/Archive: "I dont like restrictions like that". move_file
takes any file type into Data/Archive.

No model, no network. Every survey, file and value is invented.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import readiness_chat as rc  # noqa: E402
import runlog  # noqa: E402
import flag_helpers  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import (CHANGES_FILENAME, COPY_DATA_FLAG,  # noqa: E402
                          COPY_DATA_INTO_DOC_FLAG, COPY_DOC_FLAG,
                          PROTECTED_FILENAME, SurveyTools)

SID = "ZZZ_2025_LFS"
MASTER = f"{SID}_V01_M"
CODEBOOK = f"{SID}_Codebook-Main.pdf"


def tree(root: Path) -> dict[str, bytes | None]:
    """Every file and folder under root, with the bytes of each file."""
    out: dict[str, bytes | None] = {}
    for path in sorted(root.rglob("*")):
        out[path.relative_to(root).as_posix()] = (
            path.read_bytes() if path.is_file() else None)
    return out


class CopyCase(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        base = Path(holder.name).resolve()
        self.survey = base / SID
        self.master = self.survey / MASTER
        self.doc = self.master / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        (self.doc / "Technical" / CODEBOOK).write_bytes(b"%PDF invented codebook")
        (self.doc / "Technical" / PROTECTED_FILENAME).write_text("provenance")
        self.stata = self.master / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        (self.master / "Data" / "Original").mkdir()
        (self.stata / "hh.dta").write_bytes(b"invented dta bytes")
        (self.master / "Data" / "Original" / "extra.csv").write_text("a,b\n1,2\n")
        self.meta = (self.survey / f"{SID}_V01_A_GLD" / "Work"
                     / "harmonization-readiness" / "metadata")
        self.meta.mkdir(parents=True)
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)
        self.panels: list[list[str]] = []
        self.asked: list[str] = []
        patch = mock.patch.object(
            survey_tools.ui, "confirm_panel",
            side_effect=lambda action, lines: self.panels.append(list(lines)))
        patch.start()
        self.addCleanup(patch.stop)

    def yes(self, prompt: str = "") -> str:
        self.asked.append(prompt)
        return "yes"

    def no(self, prompt: str = "") -> str:
        self.asked.append(prompt)
        return "no"

    def entries(self, which: str) -> list[dict]:
        return list(runlog.History(self.meta, which).entries)

    def receipt(self) -> list[dict]:
        path = self.meta / CHANGES_FILENAME
        return json.loads(path.read_text())["changes"] if path.exists() else []


class TestTheCopyRuns(CopyCase):
    """Allow: a copy that a person confirms is made, with its flags."""

    def test_a_filed_document_is_copied_under_a_new_name(self):
        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                                   f"{MASTER}/Doc/Questionnaires",
                                   f"{SID}_Q-Main.pdf", confirm=self.yes)
        copy = self.doc / "Questionnaires" / f"{SID}_Q-Main.pdf"
        self.assertEqual(f"copied: {MASTER}/Doc/Technical/{CODEBOOK} -> "
                         f"{MASTER}/Doc/Questionnaires/{SID}_Q-Main.pdf. "
                         f"Recorded in {CHANGES_FILENAME}.", out)
        self.assertEqual(b"%PDF invented codebook", copy.read_bytes())
        self.assertTrue((self.doc / "Technical" / CODEBOOK).is_file())
        self.assertEqual(["  Type yes to copy this file: "], self.asked)
        panel = self.panels[0]
        self.assertEqual("The chat proposes to COPY:", panel[0])
        self.assertIn(f"{CODEBOOK} is not changed and not deleted.", panel)
        self.assertIn(COPY_DOC_FLAG, panel)
        self.assertIn("This copy changes the document type from Codebook to "
                      "Q. No check reads the content again, so make sure "
                      "that the document holds what the new name says.", panel)
        self.assertEqual("Are you sure you want to proceed?", panel[-1])
        copied = [e for e in self.entries("doc") if e["kind"] == "copied"]
        self.assertEqual(1, len(copied))
        self.assertEqual(f"Copied {MASTER}/Doc/Technical/{CODEBOOK} to "
                         f"{MASTER}/Doc/Questionnaires/{SID}_Q-Main.pdf.",
                         runlog.sentence(copied[0]))
        self.assertEqual("copy", self.receipt()[-1]["action"])
        self.assertEqual([], list(self.master.rglob("*.part")))
        self.assertEqual([], [e for e in self.entries("data")
                              if e["kind"] == "copied"])

    def test_a_copy_that_keeps_its_type_shows_no_type_line(self):
        self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                             f"{MASTER}/Doc/Technical",
                             f"{SID}_Codebook-Second.pdf", confirm=self.yes)
        self.assertTrue((self.doc / "Technical"
                         / f"{SID}_Codebook-Second.pdf").is_file())
        self.assertFalse(any("changes the document type" in line
                             for line in self.panels[0]))

    def test_a_data_file_copies_into_data_with_the_review_flag(self):
        out = self.tools.copy_file(f"{MASTER}/Data/Stata/hh.dta",
                                   f"{MASTER}/Data/Stata", "hh_second.dta",
                                   confirm=self.yes)
        self.assertIn("copied:", out)
        self.assertEqual(b"invented dta bytes",
                         (self.stata / "hh_second.dta").read_bytes())
        panel = " ".join(self.panels[0])
        self.assertIn(COPY_DATA_FLAG, panel)
        self.assertIn("CAUTION: this is inside the Data folder", panel)
        self.assertNotIn(COPY_DOC_FLAG, panel)
        self.assertEqual(1, len([e for e in self.entries("data")
                                 if e["kind"] == "copied"]))

    def test_a_data_file_copied_into_doc_names_the_model(self):
        out = self.tools.copy_file(f"{MASTER}/Data/Original/extra.csv",
                                   f"{MASTER}/Doc", confirm=self.yes)
        self.assertIn("copied:", out)
        self.assertTrue((self.doc / "extra.csv").is_file())
        panel = self.panels[0]
        self.assertIn(COPY_DOC_FLAG, panel)
        self.assertIn(COPY_DATA_INTO_DOC_FLAG, panel)
        self.assertNotIn("CAUTION: this is inside the Data folder",
                         " ".join(panel))

    def test_any_file_copies_into_data_archive_with_no_review_flag(self):
        archive = self.master / "Data" / "Archive"
        archive.mkdir()
        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                                   f"{MASTER}/Data/Archive", confirm=self.yes)
        self.assertIn("copied:", out)
        self.assertTrue((archive / CODEBOOK).is_file())
        self.assertNotIn(COPY_DATA_FLAG, self.panels[0])

    def test_a_copy_into_original_or_stata_archive_has_no_review_flag(self):
        """The owner, 2026-10-02: "In creating an archive, it should be
        possible to create for Data/Original/Archive and Data/Stata/Archive".
        A copy into either one is a copy into an archive, so the panel has
        no data-check flag. A copy into a folder with a similar name keeps
        the flag."""
        for folder in ("Original/Archive", "Stata/archive", "Stata/archive/2022"):
            (self.master / "Data" / folder).mkdir(parents=True, exist_ok=True)
        (self.stata / "Archive_2022").mkdir()
        for destination, flagged in (("Original/Archive", False),
                                     ("Stata/archive", False),
                                     ("Stata/archive/2022", False),
                                     ("Stata/Archive_2022", True)):
            with self.subTest(destination=destination):
                self.panels.clear()
                out = self.tools.copy_file(f"{MASTER}/Data/Stata/hh.dta",
                                           f"{MASTER}/Data/{destination}",
                                           confirm=self.yes)
                self.assertIn("copied:", out)
                self.assertEqual(flagged, COPY_DATA_FLAG in self.panels[0])

    def test_a_name_that_exists_takes_a_free_name(self):
        source = f"{MASTER}/Doc/Technical/{CODEBOOK}"
        first = self.tools.copy_file(source, f"{MASTER}/Doc/Technical",
                                     confirm=self.yes)
        free = f"{SID}_Codebook-Main-copy.pdf"
        self.assertIn(f"-> {MASTER}/Doc/Technical/{free}.", first)
        self.assertIn(f"{CODEBOOK} already exists in {MASTER}/Doc/Technical. "
                      "Nothing is overwritten: the copy takes the free name "
                      f"{free}.", self.panels[0])
        self.assertIn(f"  to  : {MASTER}/Doc/Technical/{free}", self.panels[0])
        second = self.tools.copy_file(source, f"{MASTER}/Doc/Technical",
                                      confirm=self.yes)
        self.assertIn(f"{SID}_Codebook-Main-copy2.pdf", second)
        self.assertEqual(b"%PDF invented codebook",
                         (self.doc / "Technical" / CODEBOOK).read_bytes())
        # A given new name that exists also takes a free name.
        self.tools.copy_file(source, f"{MASTER}/Doc/Technical", free,
                             confirm=self.yes)
        self.assertTrue((self.doc / "Technical"
                         / f"{SID}_Codebook-Main-copy-copy.pdf").is_file())

    def test_a_new_name_is_a_name_and_never_a_path(self):
        self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                             f"{MASTER}/Doc/Questionnaires",
                             "../../../escape.pdf", confirm=self.yes)
        self.assertTrue((self.doc / "Questionnaires" / "escape.pdf").is_file())
        self.assertFalse((self.survey / "escape.pdf").exists())
        self.assertFalse((self.survey.parent / "escape.pdf").exists())

    def test_the_chat_dispatch_passes_the_new_name(self):
        _, dispatch = rc.build_tools(self.meta, None, survey_root=self.survey,
                                     stage="readiness")
        with mock.patch.object(SurveyTools, "copy_file", autospec=True,
                               return_value="copied: fake") as tool:
            out = dispatch("copy_file", {
                "path": f"{MASTER}/Doc/Technical/{CODEBOOK}",
                "destination": f"{MASTER}/Doc/Technical",
                "new_name": f"{SID}_Codebook-Copy.pdf"})
        self.assertIn("copied: fake", out)
        self.assertEqual((f"{MASTER}/Doc/Technical/{CODEBOOK}",
                          f"{MASTER}/Doc/Technical",
                          f"{SID}_Codebook-Copy.pdf"),
                         tool.call_args.args[1:])
        self.assertIn("copy_file", rc.GATED_TOOLS)
        # CHANGED (2026-10-02, the ready-items build): copy_file was on the
        # plan menu in "Documents and files". It is in tier 1 now. The
        # owner: "Can the harmonization agent (the one in the beginning) be
        # given authority to change the questionnaire or the assembled data
        # when i ask it to do it?"
        self.assertIn("copy_file", rc.PLAN_TIER_ONE)
        self.assertNotIn("copy_file", rc.PLAN_MENU_GROUPS)


class TestTheCopyRefuses(CopyCase):
    """Stop: each guard against loss refuses before the question."""

    def test_each_refusal_asks_nothing_and_changes_nothing(self):
        # CHANGED (2026-10-02, the ready-items build): the misplaced archive
        # was Data/Stata/archive, a valid archive now (the owner: "In
        # creating an archive, it should be possible to create for
        # Data/Original/Archive and Data/Stata/Archive"). The case uses the
        # misplaced Data/Stata/2022/archive and the new rule sentence.
        (self.stata / "2022" / "archive").mkdir(parents=True)
        cases = {
            "the ReadMe is the source": (
                self.tools, f"{MASTER}/Doc/Technical/{PROTECTED_FILENAME}",
                f"{MASTER}/Doc/Questionnaires", "", "never renamed, moved or copied"),
            "the ReadMe is the new name": (
                self.tools, f"{MASTER}/Doc/Technical/{CODEBOOK}",
                f"{MASTER}/Doc/Questionnaires", PROTECTED_FILENAME,
                "never renamed, moved or copied"),
            "the ReadMe name exists at the target": (
                self.tools, f"{MASTER}/Doc/Technical/{CODEBOOK}",
                f"{MASTER}/Doc/Technical", PROTECTED_FILENAME,
                "never renamed, moved or copied"),
            # CHANGED (2026-10-27, check audit): three cases left this table:
            # a misplaced archive, a destination folder that does not exist,
            # and no metadata folder. They protect no file from loss, so
            # they are flags in the panel now, and the copy happens after
            # the yes (test_tool_flags.py).
            # The owner's rule of 2026-10-01: flag a file operation, and do
            # not restrict it. A destination that is a file stays refused.
            "a destination that is a file": (
                self.tools, f"{MASTER}/Data/Stata/hh.dta",
                f"{MASTER}/Doc/Technical/{CODEBOOK}", "",
                "is not a folder in this survey"),
            "a source that is not a file": (
                self.tools, f"{MASTER}/Doc/missing.pdf",
                f"{MASTER}/Doc", "", "is not a file in this survey"),
            "a new name that is a folder": (
                self.tools, f"{MASTER}/Doc/Technical/{CODEBOOK}",
                f"{MASTER}/Doc/Questionnaires", "..", "not a folder"),
        }
        for label, (tools, path, destination, new_name, words) in cases.items():
            with self.subTest(label):
                before = tree(self.survey.parent)
                self.asked.clear()
                self.panels.clear()
                out = tools.copy_file(path, destination, new_name,
                                      confirm=self.yes)
                self.assertIn(words, out)
                self.assertEqual([], self.asked)
                self.assertEqual([], self.panels)
                self.assertEqual(before, tree(self.survey.parent))

    def test_a_path_outside_the_survey_is_refused_through_the_chat(self):
        outside = self.survey.parent / "outside.pdf"
        outside.write_bytes(b"not the survey")
        _, dispatch = rc.build_tools(self.meta, None, survey_root=self.survey,
                                     stage="readiness")
        for args in ({"path": str(outside), "destination": f"{MASTER}/Doc"},
                     {"path": f"{MASTER}/Doc/Technical/{CODEBOOK}",
                      "destination": str(self.survey.parent)}):
            with self.subTest(args=args):
                before = tree(self.survey.parent)
                out = dispatch("copy_file", args)
                self.assertIn("outside the survey folder", out)
                self.assertEqual([], self.asked)
                self.assertEqual(before, tree(self.survey.parent))

    def test_a_typed_no_changes_nothing(self):
        before = tree(self.survey / MASTER)
        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                                   f"{MASTER}/Doc/Questionnaires",
                                   confirm=self.no)
        self.assertIn("did not confirm; nothing changed", out)
        self.assertEqual(before, tree(self.survey / MASTER))
        consent = [e for e in self.entries("doc") if e["kind"] == "consent"]
        self.assertEqual(1, len(consent))
        self.assertEqual("no", consent[0]["answer"])
        self.assertIn("copy ", consent[0]["question"])
        self.assertEqual([], self.receipt())

    def test_a_target_that_appears_during_the_question_is_never_overwritten(self):
        target = self.doc / "Questionnaires" / CODEBOOK

        def appear(prompt: str = "") -> str:
            target.write_bytes(b"a person saved this meanwhile")
            return "yes"

        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                                   f"{MASTER}/Doc/Questionnaires",
                                   confirm=appear)
        self.assertIn("appeared in the meantime", out)
        self.assertEqual(b"a person saved this meanwhile", target.read_bytes())
        self.assertEqual([], self.receipt())

    def test_a_part_file_in_the_way_is_never_touched(self):
        part = self.doc / "Questionnaires" / f"{CODEBOOK}.part"
        part.write_bytes(b"someone else's partial file")
        out = self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                                   f"{MASTER}/Doc/Questionnaires",
                                   confirm=self.yes)
        self.assertIn("is in the way", out)
        self.assertEqual(b"someone else's partial file", part.read_bytes())
        self.assertFalse((self.doc / "Questionnaires" / CODEBOOK).exists())
        self.assertEqual([], self.receipt())

    def test_a_copy_that_does_not_match_its_source_is_removed(self):
        real = survey_tools._sha256
        calls = []

        def differing(path):
            calls.append(path)
            return "0" * 64 if str(path).endswith(".part") else real(path)

        with mock.patch.object(survey_tools, "_sha256", side_effect=differing):
            out = self.tools.copy_file(f"{MASTER}/Doc/Technical/{CODEBOOK}",
                                       f"{MASTER}/Doc/Questionnaires",
                                       confirm=self.yes)
        self.assertEqual("the copy did not match its source; nothing was "
                         "written.", out)
        self.assertEqual([], list((self.doc / "Questionnaires").iterdir()))
        self.assertEqual([], self.receipt())


class TestDataArchiveTakesAnyFile(CopyCase):
    """D1: move_file takes any file type into Data/Archive."""

    def test_any_file_type_moves_into_data_archive(self):
        archive = self.master / "Data" / "Archive"
        archive.mkdir()
        names = ("report.pdf", "notes.docx", "readme.txt", "no_extension",
                 "old.sav", "extra.csv")
        for name in names[:-1]:
            (self.master / "Data" / "Original" / name).write_bytes(b"x")
        for name in names:
            with self.subTest(name=name):
                out = self.tools.move_file(f"{MASTER}/Data/Original/{name}",
                                           f"{MASTER}/Data/Archive",
                                           confirm=self.yes)
                self.assertIn("moved:", out)
                self.assertTrue((archive / name).is_file())

    def test_the_tool_and_the_prompt_say_any_type(self):
        schemas = {tool["name"]: tool for tool in survey_tools.tool_schemas()}
        # CHANGED (2026-10-02, the ready-items build): the sentence was
        # "Data/Archive takes any file retired from the current delivery, of
        # any type." The owner: "it should be possible to create for
        # Data/Original/Archive and Data/Stata/Archive", so it names the
        # three archives.
        # CHANGED (2026-10-06, archive rule): the sentence named
        # Data/Archive first. The owner, 2026-10-04: "It should not create
        # the Archive in Data or Doc top folders". It names the two data
        # archives, and an old Data/Archive still takes files.
        self.assertIn("Data/Original/Archive and Data/Stata/Archive take any "
                      "file retired from that folder, of any type",
                      schemas["move_file"]["description"])
        self.assertIn("An old Data/Archive or Doc/Archive that exists still "
                      "takes files.", schemas["move_file"]["description"])
        self.assertNotIn("retired data files", schemas["move_file"]["description"])
        self.assertIn("copy_file", schemas)

    def test_a_misplaced_archive_still_refuses(self):
        # The other direction: the one archive rule that stays.
        # CHANGED (2026-10-02, the ready-items build): the destination was
        # Data/Stata/archive, a valid archive now (the owner: "it should be
        # possible to create for Data/Original/Archive and
        # Data/Stata/Archive"). A deeper archive folder is misplaced.
        # CHANGED (2026-10-27, check audit): the misplaced archive was
        # refused with no question. It is a flag in the panel now, and a no
        # moves nothing. The owner's rule of 2026-10-01: flag a file
        # operation, and do not restrict it.
        (self.stata / "2022" / "archive").mkdir(parents=True)
        with flag_helpers.panel_lines() as lines:
            out = self.tools.move_file(f"{MASTER}/Data/Original/extra.csv",
                                       f"{MASTER}/Data/Stata/2022/archive",
                                       confirm=flag_helpers.no)
        # CHANGED (2026-10-06, archive rule): the words were "An archive
        # folder belongs directly in Data, Data/Original or Data/Stata". The
        # owner, 2026-10-04: "It should not create the Archive in Data or Doc
        # top folders".
        self.assertEqual(flag_helpers.DECLINED, out)
        self.assertTrue(any(
            f"{survey_tools.ARCHIVE_RULE} The convention place is "
            f"{MASTER}/Data/Stata/Archive." in line for line in lines), lines)
        self.assertTrue((self.master / "Data" / "Original" / "extra.csv")
                        .is_file())

    def test_any_file_type_moves_into_a_folder_archive(self):
        (self.stata / "archive").mkdir()
        out = self.tools.move_file(f"{MASTER}/Data/Original/extra.csv",
                                   f"{MASTER}/Data/Stata/archive",
                                   confirm=self.yes)
        self.assertIn("moved:", out)
        self.assertTrue((self.stata / "archive" / "extra.csv").is_file())


if __name__ == "__main__":
    unittest.main()

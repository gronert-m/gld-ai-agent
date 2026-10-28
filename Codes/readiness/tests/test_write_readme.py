#!/usr/bin/env python3
"""Tests for write_readme, the gated note tool of every agent.

The owner, 2026-10-02: "Can you also let it create or edit a readme.txt
just to document things? i meant that for all agents".

Each rule is tested in both directions. The allow direction: create, add
and edit write the note after a typed yes, an edit keeps the old version
in readme.history.txt, a note in Data or Doc is flagged and still written.
The stop direction: no overwrite on create, no write on a no, the
provenance ReadMe is refused with the reason, a path outside the survey
is refused, a file that changed while the panel waited is not touched.

No model, no network. Every survey, file and note is invented.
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
import survey_tools  # noqa: E402
from survey_tools import (CHANGES_FILENAME, PROTECTED_FILENAME,  # noqa: E402
                          README_DATA_FLAG, README_DOC_FLAG,
                          README_LARGE_ADD_FLAG, README_LARGE_FLAG,
                          README_NOT_TXT_FLAG, README_PROCEED, SurveyTools)

SID = "ZZZ_2025_LFS"
MASTER = f"{SID}_V01_M"
HARMONIZED = f"{SID}_V01_M_V01_A_GLD"


class ReadmeCase(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        base = Path(holder.name).resolve()
        self.survey = base / SID
        self.master = self.survey / MASTER
        (self.master / "Doc" / "Technical").mkdir(parents=True)
        (self.master / "Doc" / "Technical" / PROTECTED_FILENAME).write_text(
            "invented provenance\n")
        (self.master / "Data" / "Stata").mkdir(parents=True)
        self.work = self.survey / HARMONIZED / "Work"
        self.meta = self.work / "harmonization-readiness" / "metadata"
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

    def boom(self, prompt: str = "") -> str:
        raise AssertionError(f"a question was asked: {prompt!r}")

    def entries(self, which: str) -> list[dict]:
        return list(runlog.History(self.meta, which).entries)

    def receipt(self) -> list[dict]:
        path = self.meta / CHANGES_FILENAME
        return json.loads(path.read_text())["changes"] if path.exists() else []

    def panel_text(self) -> str:
        return "\n".join(self.panels[-1])


class TestTheThreeModes(ReadmeCase):
    """Allow: create, add and edit write after a typed yes."""

    def test_create_writes_work_readme_by_default_and_records_it(self):
        out = self.tools.write_readme("Kept LFS_2025.dta as the master.",
                                      "create", confirm=self.yes)
        note = self.work / "readme.txt"
        self.assertEqual("Kept LFS_2025.dta as the master.\n",
                         note.read_text())
        self.assertIn(f"wrote {HARMONIZED}/Work/readme.txt (create)", out)
        text = self.panel_text()
        self.assertIn("    | Kept LFS_2025.dta as the master.", text)
        self.assertNotIn("Are you sure", text)
        self.assertEqual(1, len(self.asked))
        written = [e for e in self.entries("doc")
                   if e["kind"] == "readme_written"]
        self.assertEqual(1, len(written))
        self.assertEqual("person via chat", written[0]["actor"])
        self.assertEqual("create", written[0]["mode"])
        self.assertEqual(f"{HARMONIZED}/Work/readme.txt", written[0]["path"])
        self.assertEqual(["write note (create)"],
                         [c["action"] for c in self.receipt()])
        self.assertIn("Created the note",
                      (self.meta / "doc_log.md").read_text())

    def test_add_puts_a_dated_entry_at_the_end(self):
        note = self.work / "readme.txt"
        note.write_text("First line, no newline")
        out = self.tools.write_readme("Moved the old copy to Data/Archive.",
                                      "add", confirm=self.yes)
        self.assertIn("(add)", out)
        text = note.read_text()
        self.assertTrue(text.startswith("First line, no newline\n\n["))
        self.assertTrue(text.endswith("UTC]\nMoved the old copy to "
                                      "Data/Archive.\n"))
        self.assertIn("    | Moved the old copy to Data/Archive.",
                      self.panel_text())
        self.assertFalse((self.work / "readme.history.txt").exists())

    def test_edit_replaces_the_text_and_keeps_the_old_version(self):
        note = self.work / "readme.txt"
        note.write_text("line one\nline two\n")
        out = self.tools.write_readme("line one\nline 2\n", "edit",
                                      confirm=self.yes)
        self.assertEqual("line one\nline 2\n", note.read_text())
        history = (self.work / "readme.history.txt").read_text()
        self.assertIn("the version before an edit by write_readme", history)
        self.assertIn("line one\nline two\n", history)
        self.assertIn("readme.history.txt", out)
        text = self.panel_text()
        self.assertIn("    -line two", text)
        self.assertIn("    +line 2", text)
        self.assertNotIn("    -line one", text)
        # A second edit adds a second old version; the first stays.
        self.tools.write_readme("third text", "edit", confirm=self.yes)
        history = (self.work / "readme.history.txt").read_text()
        self.assertIn("line two", history)
        self.assertIn("line 2", history)
        self.assertEqual(2, history.count("the version before an edit"))
        self.assertEqual(["edit", "edit"],
                         [e["mode"] for e in self.entries("doc")
                          if e["kind"] == "readme_written"])

    def test_the_work_folder_is_made_when_it_is_missing(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        survey = Path(holder.name).resolve() / SID
        (survey / MASTER / "Doc").mkdir(parents=True)
        (survey / HARMONIZED).mkdir()
        meta = Path(holder.name).resolve() / "metadata"
        meta.mkdir()
        tools = SurveyTools(survey, metadata_dir=meta)
        tools.write_readme("A note.", "create", confirm=self.yes)
        self.assertIn("It is made first.", self.panel_text())
        self.assertTrue((survey / HARMONIZED / "Work" / "readme.txt").is_file())

    def test_a_master_rooted_chat_writes_into_the_harmonized_work(self):
        tools = SurveyTools(self.master, metadata_dir=self.meta)
        out = tools.write_readme("A note.", "create", confirm=self.yes)
        self.assertTrue((self.work / "readme.txt").is_file())
        self.assertIn(f"{HARMONIZED}/Work/readme.txt", out)
        self.assertFalse((self.master / "Work").exists())


class TestTheFlags(ReadmeCase):
    """Allow: a note in a folder a check reads is flagged, then written."""

    def test_a_note_in_data_is_flagged_and_still_written(self):
        out = self.tools.write_readme(
            "Stata files came from the NSO.", "create",
            folder=f"{MASTER}/Data/Stata", confirm=self.yes)
        self.assertIn("(create)", out)
        text = self.panel_text()
        self.assertIn(README_DATA_FLAG, text)
        self.assertIn("data-check will report this file", text)
        self.assertIn("Are you sure you want to proceed?", text)
        self.assertTrue((self.master / "Data" / "Stata" / "readme.txt").is_file())
        self.assertEqual(1, sum(1 for e in self.entries("data")
                                if e["kind"] == "readme_written"))

    def test_a_note_in_doc_is_flagged_and_still_written(self):
        self.tools.write_readme("Report filed by hand.", "create",
                                folder=f"{MASTER}/Doc", confirm=self.yes)
        text = self.panel_text()
        self.assertIn(README_DOC_FLAG, text)
        self.assertIn("the doc check will try to file it", text.lower())
        self.assertIn("Are you sure you want to proceed?", text)
        self.assertTrue((self.master / "Doc" / "readme.txt").is_file())

    def test_a_doc_subfolder_is_flagged_too(self):
        self.tools.write_readme("A note.", "create",
                                folder=f"{MASTER}/Doc/Technical",
                                confirm=self.yes)
        self.assertIn(README_DOC_FLAG, self.panel_text())

    def test_every_panel_says_never_values_from_the_data(self):
        self.tools.write_readme("A note.", "create", confirm=self.yes)
        self.assertIn("never values from the data", self.panel_text())


class TestTheGuards(ReadmeCase):
    """Stop: what write_readme refuses, before or after the question."""

    def test_create_never_overwrites(self):
        note = self.work / "readme.txt"
        note.write_text("keep me\n")
        out = self.tools.write_readme("new", "create", confirm=self.boom)
        self.assertIn("already exists, and nothing is ever overwritten", out)
        self.assertEqual("keep me\n", note.read_text())

    def test_add_and_edit_need_an_existing_note(self):
        for mode in ("add", "edit"):
            with self.subTest(mode=mode):
                out = self.tools.write_readme("x", mode, confirm=self.boom)
                self.assertIn("Use mode create", out)
        self.assertFalse((self.work / "readme.txt").exists())

    def test_a_no_changes_nothing_and_is_recorded(self):
        out = self.tools.write_readme("A note.", "create", confirm=self.no)
        self.assertIn("did not confirm; nothing changed", out)
        self.assertFalse((self.work / "readme.txt").exists())
        declines = [e for e in self.entries("doc") if e["kind"] == "consent"]
        self.assertEqual(1, len(declines))
        self.assertEqual("no", declines[0]["answer"])
        self.assertEqual([], self.receipt())

    def test_the_provenance_readme_is_refused_with_the_reason(self):
        technical = f"{MASTER}/Doc/Technical"
        for kwargs in ({"name": PROTECTED_FILENAME, "folder": technical},
                       {"folder": f"{technical}/{PROTECTED_FILENAME}"},
                       {"name": PROTECTED_FILENAME.upper()}):
            with self.subTest(**kwargs):
                out = self.tools.write_readme("overwrite", "edit",
                                              confirm=self.boom, **kwargs)
                self.assertIn("never writes the provenance ReadMe", out)
                self.assertIn("only a person changes it by hand", out)
        self.assertEqual("invented provenance\n",
                         (self.master / "Doc" / "Technical"
                          / PROTECTED_FILENAME).read_text())

    def test_a_folder_outside_the_survey_is_refused(self):
        outside = self.survey.parent / "elsewhere"
        outside.mkdir()
        out = rc_dispatch(self, "write_readme",
                          {"text": "x", "mode": "create",
                           "folder": str(outside)})
        self.assertIn("outside the survey folder", out)
        self.assertFalse((outside / "readme.txt").exists())

    # CHANGED (2026-10-02, the ready-items build): the next two tests
    # asserted refusals: test_a_name_that_is_not_a_txt_note_is_refused and
    # test_a_large_file_is_not_a_note. The owner prefers flags to refusals:
    # "flag a risk and ask, never refuse by file type or folder; keep only
    # the guards against loss". Each one now asserts the flag, the question
    # "Are you sure you want to proceed?", a write after a yes, and no
    # write after a no. The old version of an edited large file is kept in
    # the history file.
    def test_a_name_that_is_not_a_txt_note_is_flagged_and_asks(self):
        out = self.tools.write_readme("x", "create", name="assembly.do",
                                      confirm=self.no)
        self.assertIn("did not confirm; nothing changed", out)
        self.assertFalse((self.work / "assembly.do").exists())
        text = self.panel_text()
        self.assertIn(README_NOT_TXT_FLAG, text)
        self.assertEqual(README_PROCEED, self.panels[-1][-1])
        out = self.tools.write_readme("x", "create", name="assembly.do",
                                      confirm=self.yes)
        self.assertIn(f"wrote {HARMONIZED}/Work/assembly.do (create)", out)
        self.assertEqual("x\n", (self.work / "assembly.do").read_text())
        self.assertEqual("this is not a .txt note.",
                         README_NOT_TXT_FLAG.lower())

    def test_a_txt_note_gets_no_name_flag(self):
        self.tools.write_readme("x", "create", name="notes.TXT",
                                confirm=self.yes)
        self.assertNotIn(README_NOT_TXT_FLAG, self.panel_text())
        self.assertNotIn(README_PROCEED, self.panel_text())

    def test_a_large_file_is_flagged_and_its_old_version_is_kept(self):
        big = self.master / "Data" / "Stata" / "readme.txt"
        old = b"1,2\n" * 300_000
        big.write_bytes(old)
        out = self.tools.write_readme("x", "edit",
                                      folder=f"{MASTER}/Data/Stata",
                                      confirm=self.no)
        self.assertIn("did not confirm; nothing changed", out)
        self.assertEqual(old, big.read_bytes())
        text = self.panel_text()
        self.assertIn(README_LARGE_FLAG, text)
        self.assertIn(README_DATA_FLAG, text)
        self.assertEqual(README_PROCEED, self.panels[-1][-1])
        # The panel shows no line of the old file: it can be a dataset.
        self.assertNotIn("1,2", text)
        self.assertIn("does not show the changed lines", text)
        out = self.tools.write_readme("x", "edit",
                                      folder=f"{MASTER}/Data/Stata",
                                      confirm=self.yes)
        self.assertIn("The old version is in", out)
        self.assertEqual("x\n", big.read_text())
        history = (self.master / "Data" / "Stata" / "readme.history.txt").read_bytes()
        self.assertIn(old, history)

    def test_a_large_file_add_is_flagged_and_keeps_the_old_text(self):
        big = self.work / "readme.txt"
        old = b"a" * (survey_tools.README_MAX_BYTES + 1)
        big.write_bytes(old)
        out = self.tools.write_readme("entry", "add", confirm=self.yes)
        self.assertIn("wrote", out)
        self.assertIn(README_LARGE_ADD_FLAG, self.panel_text())
        self.assertEqual(README_PROCEED, self.panels[-1][-1])
        self.assertTrue(big.read_bytes().startswith(old))
        self.assertTrue(big.read_text().rstrip().endswith("entry"))

    def test_a_file_at_the_limit_gets_no_size_flag(self):
        note = self.work / "readme.txt"
        note.write_bytes(b"a" * survey_tools.README_MAX_BYTES)
        self.tools.write_readme("entry", "add", confirm=self.yes)
        self.assertNotIn(README_LARGE_ADD_FLAG, self.panel_text())
        self.assertNotIn(README_PROCEED, self.panel_text())

    def test_a_name_that_is_a_folder_is_still_refused(self):
        for name in ("..", ".txt"):
            with self.subTest(name=name):
                out = self.tools.write_readme("x", "create", name=name,
                                              confirm=self.boom)
                self.assertIn("give a file name for the note", out)

    def test_the_provenance_readme_stays_refused_with_any_flag(self):
        out = self.tools.write_readme(
            "x", "edit", folder=f"{MASTER}/Doc/Technical",
            name=PROTECTED_FILENAME, confirm=self.boom)
        self.assertIn("never writes the provenance ReadMe", out)

    def test_a_file_that_changed_while_the_panel_waited_is_not_touched(self):
        note = self.work / "readme.txt"
        note.write_text("old\n")

        def change_then_yes(prompt):
            note.write_text("someone else wrote this\n")
            return "yes"

        out = self.tools.write_readme("new", "edit", confirm=change_then_yes)
        self.assertIn("changed in the meantime", out)
        self.assertEqual("someone else wrote this\n", note.read_text())
        self.assertFalse((self.work / "readme.history.txt").exists())

    # CHANGED (2026-10-27, check audit): the test was
    # test_no_metadata_folder_means_no_write, and the tool refused before
    # the question. The panel says now that the run log will not record the
    # note, a no writes nothing, and a yes writes the note and says that no
    # log recorded it. The owner: "checks flag, never block".
    def test_no_metadata_folder_is_a_flag_and_a_yes_writes(self):
        tools = SurveyTools(self.survey)
        panels: list[list[str]] = []
        with mock.patch.object(survey_tools.ui, "confirm_panel",
                               side_effect=lambda title, lines:
                               panels.append(list(lines))):
            out = tools.write_readme("x", "create", confirm=lambda _: "no")
            self.assertIn("did not confirm", out)
            self.assertFalse((self.work / "readme.txt").exists())
            self.assertIn(survey_tools.NO_LOG_FLAG, panels[-1])
            out = tools.write_readme("x", "create", confirm=lambda _: "yes")
        self.assertTrue(out.endswith(survey_tools.NO_LOG_DONE), out)
        self.assertTrue((self.work / "readme.txt").is_file())

    def test_an_unknown_mode_and_an_empty_text_are_refused(self):
        self.assertIn("give the mode", self.tools.write_readme(
            "x", "replace", confirm=self.boom))
        self.assertIn("give the text", self.tools.write_readme(
            "   ", "create", confirm=self.boom))


def rc_dispatch(case: ReadmeCase, name: str, args: dict) -> str:
    with mock.patch.object(rc, "TOOLS_DIR", case.survey / "no-such-packs"):
        _, dispatch = rc.build_tools(case.meta, None, survey_root=case.survey,
                                     stage="readiness")
        return dispatch(name, args)


class TestEveryAgentHasIt(ReadmeCase):
    """The tool is mounted, routed and gated in each form of the chat."""

    def test_the_schema_is_offered_and_gated(self):
        names = [t["name"] for t in survey_tools.tool_schemas()]
        self.assertIn("write_readme", names)
        self.assertIn("write_readme", rc.GATED_TOOLS)
        self.assertEqual("Documents and files",
                         rc.PLAN_MENU_GROUPS["write_readme"])
        schema = next(t for t in survey_tools.tool_schemas()
                      if t["name"] == "write_readme")
        self.assertIn("never values from the data", schema["description"])
        self.assertEqual(["text"], schema["input_schema"]["required"])

    def test_each_stage_mounts_and_routes_it(self):
        # CHANGED (2026-10-15, reply style): the fake takes the confirm that
        # the chat now gives (ui.ask, so the typed yes is cyan), and the test
        # checks that it is ui.ask. The fake took only the positional
        # arguments before. The routing assertion is the same.
        for stage in ("readiness", "prep", "plan"):
            given = []
            with self.subTest(stage=stage), \
                 mock.patch.object(rc, "TOOLS_DIR",
                                   self.survey / "no-such-packs"), \
                 mock.patch.object(SurveyTools, "write_readme",
                                   lambda self, *a, confirm=None:
                                   given.append(confirm) or f"routed {a}"):
                tools, dispatch = rc.build_tools(
                    self.meta, None, survey_root=self.survey, stage=stage)
                self.assertIn("write_readme", [t["name"] for t in tools])
                out = dispatch("write_readme", {"text": "n", "mode": "edit",
                                                "folder": "Work"})
                self.assertEqual("routed ('n', 'edit', 'Work', '')", out)
                self.assertEqual([rc.ui.ask], given)

    def test_the_prompt_tells_the_agents_never_values(self):
        text = " ".join(rc.SURVEY_ADDENDUM.split())
        self.assertIn("Write notes about decisions, files and steps, never "
                      "values from the data.", text)
        self.assertIn("write_readme never writes the provenance ReadMe",
                      text)


class TestTheRunLogSentence(unittest.TestCase):
    def test_each_mode_reads_as_a_sentence(self):
        self.assertEqual(
            "Created the note Work/readme.txt.",
            runlog.sentence({"kind": "readme_written", "mode": "create",
                             "path": "Work/readme.txt"}))
        self.assertEqual(
            "Edited the note Work/readme.txt; the old version is in "
            "Work/readme.history.txt.",
            runlog.sentence({"kind": "readme_written", "mode": "edit",
                             "path": "Work/readme.txt",
                             "history": "Work/readme.history.txt"}))


if __name__ == "__main__":
    unittest.main()

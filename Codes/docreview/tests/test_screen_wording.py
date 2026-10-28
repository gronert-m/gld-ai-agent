#!/usr/bin/env python3
"""Tests for the screen wording around waiver-cleared and GFFS-aligned rows.

The contracts under test:

  * A waiver-cleared row shows WA on the screen and still gets its filing
    steps. The waiver is why it files, and the reason must stay visible.
  * The unfreeze moves the archive offer and the rename together: a
    cleared copy of a filed file gets the archive offer, never a rename.
  * A GFFS-aligned file keeps its name. The plan says so in one sentence,
    the renames table says "no need; the name follows the GFFS", and the
    screen JSON carries name_already_aligned on aligned entries only.
    The real file name stays in every data structure; the phrase lives
    only in the rendering.
  * The convert sentence tells the person when the new file is
    classified: this session after its own billable yes, or the next run.
  * The classify-gate question is a named constant and a no to it never
    counts as a declined proposed action.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import contracts as contracts_mod  # noqa: E402
import doc_check  # noqa: E402
import intake  # noqa: E402
import ui  # noqa: E402


def load_contracts():
    return contracts_mod.load_contracts()


def manifest(**fields) -> intake.IntakeManifest:
    base = {"survey_id": "GEO_2024_LFS", "survey_identifier_ok": True,
            "folder_context": "master", "files": [],
            "subfolder_files": {intake.QUESTIONNAIRES: [],
                                intake.TECHNICAL: []},
            "readme_present": True}
    base.update(fields)
    return intake.IntakeManifest(**base)


def summary(**fields) -> dict:
    base = {"halted": False, "batch_conditions": [],
            "classifier_mode": "fixture", "attribution": {}}
    base.update(fields)
    return base


def row(name: str, proposed: str, dest: str = "Questionnaires",
        **fields) -> dict:
    base = {"original_filename": name, "proposed_filename": proposed,
            "destination": dest, "recommended_action": "auto_file",
            "blocking_conditions": "", "type": "questionnaire",
            "readability_status": "machine_readable", "certainty": "high",
            "evidence_summary": ""}
    base.update(fields)
    return base


class TestWaiverClearedRowAction(unittest.TestCase):
    """row_action: WA for a cleared row, checked before the AF branch."""

    def test_a_waiver_cleared_row_shows_wa_not_af(self):
        cleared = row("a.pdf", "GEO_2024_LFS_Q-Main.pdf",
                      waiver_cleared=True)
        self.assertEqual("WA", doc_check.row_action(
            cleared, load_contracts(), {"a.pdf": "the reason"}))

    def test_the_flag_alone_is_enough_for_wa(self):
        # apply_waiver_coverage sets the flag only on waived rows, so the
        # screen can trust it even when no waivers dict is passed.
        cleared = row("a.pdf", "GEO_2024_LFS_Q-Main.pdf",
                      waiver_cleared=True)
        self.assertEqual("WA", doc_check.row_action(cleared,
                                                    load_contracts()))

    def test_a_block_still_wins_over_a_cleared_waiver(self):
        # CHANGED (2026-10-27, check audit): the block was
        # duplicate_proposed_filename, which holds only its file now.
        # readme_would_be_renamed still stops the batch.
        blocked = row("a.pdf", "GEO_2024_LFS_Q-Main.pdf",
                      waiver_cleared=True,
                      blocking_conditions="readme_would_be_renamed")
        self.assertEqual("BL", doc_check.row_action(
            blocked, load_contracts(), {"a.pdf": "the reason"}))

    def test_a_plain_auto_file_row_stays_af(self):
        # The other direction: the new branch fires only on the flag.
        self.assertEqual("AF", doc_check.row_action(
            row("a.pdf", "GEO_2024_LFS_Q-Main.pdf"), load_contracts()))


class TestTheUnfreezeMovesArchiveAndRenameTogether(unittest.TestCase):
    """A cleared copy of a filed file gets the archive offer, and a plain
    waived row stays on no step at all."""

    BYTES = b"%PDF-1.4 the same questionnaire bytes"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.doc = Path(self._tmp.name) / "Doc"
        filed = self.doc / "Questionnaires"
        filed.mkdir(parents=True)
        (filed / "GEO_2024_LFS_Q-Main.pdf").write_bytes(self.BYTES)
        (self.doc / "copy.pdf").write_bytes(self.BYTES)

    def copy_row(self, **fields) -> dict:
        return row("copy.pdf", "GEO_2024_LFS_Q-Main.pdf",
                   file_hash=hashlib.sha256(self.BYTES).hexdigest(),
                   original_path=str(self.doc / "copy.pdf"), **fields)

    def test_a_cleared_copy_gets_the_archive_offer_not_a_rename(self):
        rows = [self.copy_row(waiver_cleared=True)]
        plan = doc_check.action_plan(rows, {"copy.pdf": "WA"}, self.doc,
                                     load_contracts())
        kinds = [(s["kind"], s["file"]) for s in plan]
        self.assertIn(("archive_duplicate", "copy.pdf"), kinds)
        self.assertNotIn(("rename", "copy.pdf"), kinds)

    def test_a_plain_waived_copy_stays_on_no_step(self):
        rows = [self.copy_row()]
        plan = doc_check.action_plan(rows, {"copy.pdf": "WA"}, self.doc,
                                     load_contracts())
        self.assertEqual([], [s for s in plan
                              if s.get("file") == "copy.pdf"])

    def test_a_cleared_row_with_no_filed_twin_gets_its_rename(self):
        (self.doc / "Questionnaires" / "GEO_2024_LFS_Q-Main.pdf").unlink()
        rows = [self.copy_row(waiver_cleared=True)]
        plan = doc_check.action_plan(rows, {"copy.pdf": "WA"}, self.doc,
                                     load_contracts())
        kinds = [(s["kind"], s["file"]) for s in plan]
        self.assertIn(("rename", "copy.pdf"), kinds)
        self.assertNotIn(("archive_duplicate", "copy.pdf"), kinds)


class TestTheAlignedPlanSentence(unittest.TestCase):
    """The plan for an aligned file says "File ..." and keeps kind
    "rename", so the stale checks and the consent loop keep working."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.doc = Path(self._tmp.name) / "Doc"
        self.doc.mkdir()

    def plan(self):
        rows = [
            row("GEO_2024_LFS_Q-Main.pdf", "GEO_2024_LFS_Q-Main.pdf",
                name_already_aligned=True),
            row("a.pdf", "GEO_2024_LFS_AR-Main.pdf", dest="Technical"),
        ]
        actions = {"GEO_2024_LFS_Q-Main.pdf": "AF", "a.pdf": "AF"}
        return doc_check.action_plan(rows, actions, self.doc,
                                     load_contracts())

    def test_the_aligned_step_says_file_not_rename(self):
        step = next(s for s in self.plan()
                    if s["file"] == "GEO_2024_LFS_Q-Main.pdf")
        self.assertEqual("rename", step["kind"])
        self.assertEqual("GEO_2024_LFS_Q-Main.pdf", step["target"])
        self.assertIs(True, step["name_already_aligned"])
        self.assertEqual(
            "File GEO_2024_LFS_Q-Main.pdf into Questionnaires. The name "
            "already follows the GFFS naming convention.",
            step["sentence"])

    def test_a_plain_rename_step_is_unchanged(self):
        step = next(s for s in self.plan() if s["file"] == "a.pdf")
        self.assertEqual(
            "Rename a.pdf to GEO_2024_LFS_AR-Main.pdf and file it into "
            "Technical.", step["sentence"])
        self.assertNotIn("name_already_aligned", step)


class TestTheRenamesTableWording(unittest.TestCase):
    """The "no need" phrase lives only in the rendering. The tuple and
    the screen JSON keep the real file name."""

    def setUp(self):
        ui.force_plain()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.doc = Path(self._tmp.name) / "Doc"
        self.doc.mkdir()
        self.out = Path(self._tmp.name) / "out"

    def tearDown(self):
        ui.force_plain()

    def rows(self):
        return [
            row("GEO_2024_LFS_Q-Main.pdf", "GEO_2024_LFS_Q-Main.pdf",
                name_already_aligned=True),
            row("a.pdf", "GEO_2024_LFS_AR-Main.pdf", dest="Technical"),
        ]

    def screen_and_text(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            doc_check.terminal_report(manifest(), self.rows(), summary(),
                                      load_contracts(), self.doc,
                                      save_to=self.out)
        screen = json.loads(
            (self.out / doc_check.SCREEN_FILENAME).read_text(
                encoding="utf-8"))
        return screen, buf.getvalue()

    def test_the_table_says_no_need_for_the_aligned_file(self):
        _, text = self.screen_and_text()
        self.assertIn("no need; the name follows the GFFS", text)
        self.assertIn("GEO_2024_LFS_AR-Main.pdf", text)

    def test_the_tuple_keeps_the_real_file_name(self):
        rows = self.rows()
        actions = doc_check.actions_of(rows, load_contracts())
        table = doc_check.rename_table(rows, actions)
        self.assertIn(("GEO_2024_LFS_Q-Main.pdf",
                       "GEO_2024_LFS_Q-Main.pdf", ""), table)
        for _, proposed, _ in table:
            self.assertNotIn("no need", proposed)

    def test_the_screen_json_flags_aligned_entries_only(self):
        screen, _ = self.screen_and_text()
        by_name = {e["file_now"]: e for e in screen["renames"]}
        aligned = by_name["GEO_2024_LFS_Q-Main.pdf"]
        self.assertIs(True, aligned["name_already_aligned"])
        self.assertEqual("GEO_2024_LFS_Q-Main.pdf",
                         aligned["proposed_name"])
        # The other entry must stay byte-identical to the old shape, so
        # the key is absent, never false.
        self.assertNotIn("name_already_aligned", by_name["a.pdf"])


class TestTheConvertSentence(unittest.TestCase):
    """The offer says when the new file is classified, both ways."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.doc = Path(self._tmp.name) / "Doc"
        self.doc.mkdir()
        (self.doc / "Industry_code.doc").write_bytes(b"a .doc nobody can read")

    def test_the_sentence_names_the_gate_and_the_next_run(self):
        with mock.patch.object(doc_check, "converter_for",
                               lambda suffix: ("office_script", "cscript")):
            plan = doc_check.action_plan([], {}, self.doc)
        step = next(s for s in plan if s["kind"] == "convert")
        # CHANGED (2026-10-06, archive rule): the original moved to
        # Doc/Archive. The owner chose "Doc/Technical/Archive" for the
        # original of a document converted at the top of Doc.
        self.assertEqual(
            "Convert Industry_code.doc into Industry_code.docx. The "
            f"original moves to Doc/Technical/{doc_check.ARCHIVE_DIRNAME}; "
            "the new file is classified this session after its own billable "
            "yes, and otherwise waits for the next run.", step["sentence"])
        self.assertEqual("Technical", step["archive_folder"])
        self.assertNotIn("read on the next check", step["sentence"])


class FakeHistory:
    def __init__(self, entries):
        self.entries = entries


def consent(question: str, answer: str) -> dict:
    return {"kind": "consent", "question": question, "answer": answer}


class TestTheClassifyGateQuestion(unittest.TestCase):
    """The gate question is a named constant here, because run_full
    already imports doc_check and the other direction would cycle."""

    def test_the_constant_is_the_exact_logged_question(self):
        # run_full logs this string and declines_in_last_run compares by
        # equality, so the value is pinned.
        self.assertEqual("billable model calls: classify the new files",
                         doc_check.CLASSIFY_GATE_QUESTION)

    def test_a_gate_decline_is_not_a_declined_action(self):
        history = FakeHistory([
            {"kind": "run"}, {"kind": "run"},
            consent(doc_check.CLASSIFY_GATE_QUESTION, "no"),
            consent(doc_check.AGENT_QUESTION, "no"),
        ])
        self.assertEqual(0, doc_check.declines_in_last_run(history))

    def test_an_ordinary_decline_still_counts(self):
        # The other direction: the exclusion is by question, never by
        # answer.
        history = FakeHistory([
            {"kind": "run"}, {"kind": "run"},
            consent(doc_check.CLASSIFY_GATE_QUESTION, "no"),
            consent("Rename a.pdf to GEO_2024_LFS_AR-Main.pdf and file "
                    "it into Technical.", "no"),
            consent("Convert Industry_code.doc into Industry_code.docx.",
                    "yes"),
        ])
        self.assertEqual(1, doc_check.declines_in_last_run(history))

    def test_a_gate_yes_is_not_counted_either(self):
        history = FakeHistory([
            {"kind": "run"}, {"kind": "run"},
            consent(doc_check.CLASSIFY_GATE_QUESTION, "yes"),
        ])
        self.assertEqual(0, doc_check.declines_in_last_run(history))


if __name__ == "__main__":
    unittest.main()

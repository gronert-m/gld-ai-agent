"""Tests for two invariants around the chat's typed-yes actions.

The first invariant: waive() reads waivers.json again at write time,
after the typed yes. A waiver that another writer records while the
prompt waits must survive, and a store that became corrupt in that
window must refuse the write. The screen side, record_screen_waiver,
already keeps this rule.

The second invariant: one approved chat rename is one action in the
run log. The unverified filed entry is the one record, and the chat
receipt in chat_changes.json still lists the change.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from survey_tools import SurveyTools


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Data" / "Stata" / "a.csv").write_text("id,wage\n1,10\n")
    (survey / "Data" / "Stata" / "b.csv").write_text("id,wage\n1,20\n")
    (survey / "Data" / "Stata" / "c.csv").write_text("id,wage\n1,30\n")
    (survey / "Doc" / "note.txt").write_text("The 2024 round notes.")
    return survey


class TestWaiveRereadsAtWriteTime(unittest.TestCase):
    """The confirm prompt can wait for minutes. Another writer can
    record a waiver in that window, and the store can also become
    corrupt in it. The write must keep the first and refuse on the
    second."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)
        self.path = self.meta / "waivers.json"
        # CHANGED (2026-10-15, data waiver): the tests waived a.csv and
        # c.csv in Data/Stata. A waiver on a data file now applies only to
        # a file in Data/Original, and it moves the file to
        # Data/Original/Archive. The owner, 2026-10-15: "the waived data
        # file is only in Original". The re-read rule does not depend on
        # the folder, so the tests waive the same files in Doc, and the
        # entries written by hand name Doc too. Every assertion stays.
        # test_data_waiver.py tests the same rule for a data waiver.
        for name in ("a.csv", "c.csv"):
            (self.survey / "Doc" / name).write_text("id,wage\n1,10\n")

    def targets(self):
        blob = json.loads(self.path.read_text())
        return [entry["target"] for entry in blob["waivers"]]

    def test_a_waiver_recorded_while_the_prompt_waits_survives(self):
        out = self.tools.waive("Doc/a.csv", "seeded first",
                               confirm=lambda _: "yes")
        self.assertIn("waiver recorded", out)

        def concurrent_writer_then_yes(prompt):
            # The same interleaving the doc-check screen produces: it
            # appends its own entry while this chat's prompt waits.
            blob = json.loads(self.path.read_text())
            blob["waivers"].append({
                "target": "Doc/b.csv",
                "sha256": "0" * 64,
                "reason": "recorded by the screen meanwhile",
                "recorded_via": "doc-check screen",
                "recorded_on": "2026-09-08 00:00 UTC",
            })
            self.path.write_text(json.dumps(blob, indent=2))
            return "yes"

        out = self.tools.waive("Doc/c.csv", "reviewed in chat",
                               confirm=concurrent_writer_then_yes)
        self.assertIn("waiver recorded", out)
        self.assertEqual(
            ["Doc/a.csv", "Doc/b.csv", "Doc/c.csv"],
            self.targets(),
            "the concurrently recorded waiver must survive the write")

    def test_a_store_corrupted_while_the_prompt_waits_refuses(self):
        self.tools.waive("Doc/a.csv", "seeded first",
                         confirm=lambda _: "yes")
        corrupt = '{"waivers": [{"target": "Doc/a.csv"'

        def corrupter_then_yes(prompt):
            self.path.write_text(corrupt)
            return "yes"

        out = self.tools.waive("Doc/c.csv", "reviewed in chat",
                               confirm=corrupter_then_yes)
        self.assertIn("refusing to write", out)
        self.assertEqual(corrupt, self.path.read_text(),
                         "a corrupt store is never overwritten")


class TestOneRenameIsOneRunLogAction(unittest.TestCase):
    """One approved rename through apply_proposed_action writes one
    run-log entry for the action: the unverified filed record. A
    moved twin would count one decision as two actions. The chat
    receipt in chat_changes.json still lists the change."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.doc = self.survey / "Doc"
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.docs = tmp / "docreview"
        self.docs.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta,
                                 docs_dir=self.docs)
        (self.docs / "proposed_actions.json").write_text(json.dumps({
            "survey": "SCN_2024_LFS", "state": "REVIEW",
            "actions": [{
                "n": 1, "kind": "rename", "file": "note.txt",
                "target": "SCN_2024_LFS_Q-Main.txt",
                "destination": "Questionnaires",
                "sentence": "Rename note.txt to SCN_2024_LFS_Q-Main.txt "
                            "and file it into Questionnaires."}]}))

    def entries(self):
        path = self.meta / "doc_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line
                in path.read_text().splitlines()
                if line.strip() and "kind" in line]

    def test_one_approved_rename_writes_one_run_log_entry(self):
        out = self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertIn("filed:", out)
        self.assertTrue((self.doc / "Questionnaires"
                         / "SCN_2024_LFS_Q-Main.txt").is_file())
        action_entries = [e for e in self.entries()
                         if e["kind"] in ("filed", "moved", "renamed")]
        self.assertEqual(1, len(action_entries),
                         "one decision must be one run-log action, "
                         f"got kinds {[e['kind'] for e in action_entries]}")
        entry = action_entries[0]
        self.assertEqual("filed", entry["kind"])
        self.assertEqual(False, entry["verified"])
        self.assertEqual("person via chat", entry["actor"])
        self.assertEqual("Doc/Questionnaires/SCN_2024_LFS_Q-Main.txt",
                         entry["to"])

    def test_the_chat_receipt_still_lists_the_rename(self):
        self.tools.apply_proposed_action(1, confirm=lambda _: "yes")
        record = json.loads((self.meta / "chat_changes.json").read_text())
        change = record["changes"][0]
        self.assertEqual("move", change["action"])
        self.assertEqual("Doc/note.txt", change["from"])
        self.assertEqual("Doc/Questionnaires/SCN_2024_LFS_Q-Main.txt",
                         change["to"])


if __name__ == "__main__":
    unittest.main()

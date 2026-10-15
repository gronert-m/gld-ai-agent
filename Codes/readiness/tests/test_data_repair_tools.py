"""Same-format dataset repairs use one consent and the ordinary recheck path."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))

import fresh_checks
import readiness_chat
import runlog
import survey_tools
from survey_tools import SurveyTools


class DataRepairToolsTests(unittest.TestCase):
    def setUp(self):
        self.holder = tempfile.TemporaryDirectory()
        self.addCleanup(self.holder.cleanup)
        self.base = Path(self.holder.name).resolve()
        self.root = self.base / "ZZZ_2026_LFS_V01_M"
        self.original = self.root / "Data" / "Original"
        self.original.mkdir(parents=True)
        self.metadata = self.root / "Work" / "harmonization-readiness" / "metadata"
        self.metadata.mkdir(parents=True)
        self.source = self.original / "people.csv"
        self.rows = [["person", "answer", "note"],
                     ["00123", "NA", "quoted, text"],
                     ["00004", "", "two\nlines"]]
        stream = io.StringIO(newline="")
        csv.writer(stream).writerows(self.rows)
        self.original_bytes = stream.getvalue().encode("utf-16")
        self.source.write_bytes(self.original_bytes)
        self.tools = SurveyTools(self.root, metadata_dir=self.metadata)
        self.panel = mock.Mock()
        self.patch = mock.patch.object(survey_tools.ui, "confirm_panel", self.panel)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def repair(self, confirm=lambda _: "yes", **kwargs):
        return self.tools.repair_dataset(
            "Data/Original/people.csv", "utf-16", ",",
            "The byte order mark identifies UTF-16; comma fields are consistent.",
            confirm=confirm, **kwargs)

    def receipts(self):
        return [json.loads(p.read_text())
                for p in (self.metadata / "data_repairs").glob("*.json")]

    def test_repairs_same_path_preserves_every_cell_and_archives_once(self):
        marks = fresh_checks.log_marks(self.metadata)
        answers = []

        def confirm(question):
            answers.append(question)
            # Verification and its receipt precede the sole approval.
            self.assertEqual(self.source.read_bytes(), self.original_bytes)
            self.assertFalse((self.original / "Archive").exists())
            self.assertTrue(self.receipts()[0]["validation"]["all_cells_verified"])
            return "yes"

        answer = self.repair(confirm)
        self.assertIn("repaired:", answer)
        self.assertEqual(len(answers), 1)
        self.panel.assert_called_once()
        with self.source.open(encoding="utf-8", newline="") as handle:
            self.assertEqual(list(csv.reader(handle)), self.rows)
        self.assertEqual((self.original / "Archive" / "people.csv").read_bytes(),
                         self.original_bytes)
        self.assertEqual(self.receipts()[0]["status"], "repaired")
        self.assertEqual(fresh_checks.changes_since(self.metadata, marks), ["repaired"])
        self.assertFalse((self.metadata / "conversion_history.json").exists())
        self.assertFalse(list(self.root.rglob("*.dta")))
        self.assertEqual(sorted(p.name for p in self.original.iterdir()),
                         ["Archive", "people.csv"])
        log = list(runlog.read_entries(self.metadata / "data_log.jsonl"))
        self.assertEqual(log[-1]["kind"], "repaired_dataset")
        self.assertIn("source_sha256", log[-1])

    def test_empty_and_eof_decline_leave_source_and_no_scratch(self):
        for confirm in (lambda _: "", mock.Mock(side_effect=EOFError)):
            with self.subTest(confirm=confirm):
                marks = fresh_checks.log_marks(self.metadata)
                self.assertIn("did not confirm", self.repair(confirm))
                self.assertEqual(self.source.read_bytes(), self.original_bytes)
                self.assertEqual(list(self.original.iterdir()), [self.source])
                self.assertEqual(fresh_checks.changes_since(self.metadata, marks), [])
        self.assertTrue(all(r["status"] == "declined" for r in self.receipts()))
        self.assertTrue(all(row["kind"] == "consent"
                            for row in runlog.read_entries(self.metadata / "data_log.jsonl")))

    def test_numbered_archive_name_is_shown_before_approval(self):
        archive = self.original / "archive"
        archive.mkdir()
        old = archive / "people.csv"
        old.write_bytes(b"prior original")

        def confirm(_):
            shown = "\n".join(self.panel.call_args.args[1])
            self.assertIn("Data/Original/archive/people1.csv", shown)
            return "yes"

        self.assertIn("repaired:", self.repair(confirm))
        self.assertEqual(old.read_bytes(), b"prior original")
        self.assertEqual((archive / "people1.csv").read_bytes(), self.original_bytes)
        self.assertNotIn("Archive", [p.name for p in self.original.iterdir()])

    def test_nested_file_archives_at_data_home(self):
        nested = self.original / "delivery"
        nested.mkdir()
        self.source.rename(nested / "people.csv")
        answer = self.tools.repair_dataset("Data/Original/delivery/people.csv",
                                          "utf-16", ",", "UTF-16 source",
                                          confirm=lambda _: "yes")
        self.assertIn("repaired:", answer)
        self.assertTrue((self.original / "Archive" / "people.csv").is_file())
        self.assertFalse((nested / "Archive").exists())

    def test_invalid_read_does_not_ask_or_move(self):
        confirm = mock.Mock(return_value="yes")
        self.source.write_bytes("a,b\n1,2,3\n".encode("utf-16"))
        before = self.source.read_bytes()
        self.assertIn("could not be verified", self.repair(confirm))
        confirm.assert_not_called()
        self.panel.assert_not_called()
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(list(self.original.iterdir()), [self.source])

    def test_missing_metadata_refuses_before_staging_or_prompt(self):
        self.tools = SurveyTools(self.root)
        self.assertIn("no metadata", self.repair().lower())
        self.panel.assert_not_called()
        self.assertEqual(list(self.original.iterdir()), [self.source])

    def test_metadata_write_failure_refuses_and_cleans_stage(self):
        with mock.patch.object(survey_tools, "_write_json_atomic", side_effect=OSError):
            answer = self.repair()
        self.assertIn("record could not be saved", answer)
        self.panel.assert_not_called()
        self.assertEqual(list(self.original.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_source_change_during_confirmation_is_never_overwritten(self):
        changed = "new,delivery\n3,4\n".encode("utf-16")

        def confirm(_):
            self.source.write_bytes(changed)
            return "yes"

        self.assertIn("not completed", self.repair(confirm))
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertFalse((self.original / "Archive" / "people.csv").exists())
        self.assertEqual(self.receipts()[0]["status"], "failed")

    def test_interrupted_publish_records_interruption_and_cleans_stage(self):
        repair = survey_tools._load_data_repair()
        for interrupt in (KeyboardInterrupt, SystemExit):
            with self.subTest(interrupt=interrupt), \
                 mock.patch.object(repair, "publish_repair", side_effect=interrupt):
                with self.assertRaises(interrupt):
                    self.repair()
                self.assertEqual(self.source.read_bytes(), self.original_bytes)
                self.assertFalse((self.original / "Archive").exists())
                self.assertEqual(list((self.metadata / "data_repairs" / "staging").iterdir()), [])
        self.assertTrue(all(record["status"] == "interrupted" for record in self.receipts()))

    def test_interrupted_confirmation_records_decline_and_cleans_stage(self):
        with self.assertRaises(KeyboardInterrupt):
            self.repair(mock.Mock(side_effect=KeyboardInterrupt))
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertEqual(self.receipts()[0]["status"], "interrupted")
        self.assertEqual(list((self.metadata / "data_repairs" / "staging").iterdir()), [])

    def test_taken_archive_during_prompt_refuses_unshown_destination(self):
        def confirm(_):
            archive = self.original / "Archive"
            archive.mkdir()
            (archive / "people.csv").write_bytes(b"another original")
            return "yes"

        self.assertIn("not completed", self.repair(confirm))
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertFalse((self.original / "Archive" / "people1.csv").exists())

    def test_archived_protected_and_outside_paths_refuse(self):
        archived = self.original / "Archive" / "people.csv"
        archived.parent.mkdir()
        archived.write_bytes(self.original_bytes)
        protected = self.original / "household-heads.csv"
        protected.write_text("hhid,pid,before,after,reason\n1,1,1,1,x\n")
        outside = self.base / "outside.csv"
        outside.write_bytes(self.original_bytes)
        for path, phrase in ((str(archived), "archived"),
                             (str(protected), "household-heads"),
                             (str(outside), "outside the survey")):
            with self.subTest(path=path):
                self.assertIn(phrase, self.tools.inspect_dataset_reading(path))
                self.assertIn(phrase, self.tools.repair_dataset(
                    path, "utf-16", ",", "reason", confirm=lambda _: "yes"))
        self.panel.assert_not_called()

    def test_diagnostics_contain_structure_without_cells(self):
        answer = self.tools.inspect_dataset_reading("Data/Original/people.csv")
        result = json.loads(answer)
        self.assertIn("candidates", result)
        self.assertNotIn("00123", answer)
        self.assertNotIn("quoted, text", answer)
        self.assertNotIn("two\\nlines", answer)
        self.assertEqual(list(self.original.iterdir()), [self.source])
        self.panel.assert_not_called()

    def test_repair_receipt_alone_triggers_recheck_without_conversion(self):
        marks = fresh_checks.log_marks(self.metadata)
        with mock.patch.object(self.tools, "_run_log", return_value=None), \
             mock.patch.object(self.tools, "_record_receipt", side_effect=OSError):
            answer = self.repair()
        self.assertIn("repaired:", answer)
        self.assertIn("receipt could not be updated", answer)
        self.assertEqual(fresh_checks.changes_since(self.metadata, marks), ["repaired"])

    def test_both_stages_mount_and_dispatch_tools_and_repair_is_gated(self):
        for stage in ("readiness", "prep"):
            tools, dispatch = readiness_chat.build_tools(
                self.metadata, None, survey_root=self.root, stage=stage)
            names = {tool["name"] for tool in tools}
            self.assertTrue({"inspect_dataset_reading", "repair_dataset"} <= names)
            result = json.loads(dispatch("inspect_dataset_reading",
                                         {"path": "Data/Original/people.csv"}))
            self.assertIn("candidates", result)
            with mock.patch.object(SurveyTools, "repair_dataset", return_value="called") as call:
                self.assertEqual(dispatch("repair_dataset", {
                    "path": "Data/Original/people.csv", "encoding": "utf-16",
                    "delimiter": ",", "reason": "BOM and records"}), "called")
                self.assertEqual(call.call_args.args,
                                 ("Data/Original/people.csv", "utf-16", ",", "BOM and records"))
        with self.assertRaisesRegex(ValueError, "repair_dataset"):
            readiness_chat.assert_no_gated_tools(["repair_dataset"])
        readiness_chat.assert_no_gated_tools(["inspect_dataset_reading"])


if __name__ == "__main__":
    unittest.main()

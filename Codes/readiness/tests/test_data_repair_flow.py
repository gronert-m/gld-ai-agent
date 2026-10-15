"""Reader recovery is offered before conversion; all fixtures stay local."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
for folder in (HERE, HERE.parent / "datacheck"):
    sys.path.insert(0, str(folder))

import blocks
import child_screen
import data_check
import data_repair
import readiness_blocks as rb
import run_readiness as rr
from survey_tools import SurveyTools


class RepairFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.survey = Path(self.tmp.name) / "ZZZ_2025_LFS"
        self.master = self.survey / "ZZZ_2025_LFS_V01_M"
        self.harm = self.survey / "ZZZ_2025_LFS_V01_M_V01_A_GLD"
        self.original = self.master / "Data/Original"
        self.original.mkdir(parents=True)
        (self.master / "Data/Stata").mkdir()
        self.metadata = self.harm / "Work/harmonization-readiness/metadata"
        self.metadata.mkdir(parents=True)
        self.file = self.original / "people.csv"
        self.file.write_text('id;answer\n00123;NA\n00456;yes\n', encoding="utf-16")
        self.args = argparse.Namespace(no_chat=False, convert=True)
        self.view = blocks.Blocks(child_screen.Screen(io.StringIO()))

    def check(self):
        return data_check.run_data_check(self.survey, self.metadata)

    def run_state(self, report):
        run = rb.Run(self.args, self.survey, self.metadata.parent,
                     self.metadata, self.metadata.parent / "docreview", self.view)
        run.report = report
        run.files = ["people.csv"]
        return run

    def test_lone_csv_is_investigated_without_a_stata_copy(self):
        report = self.check()
        self.assertEqual(1, report["counts"]["reading_issues"])
        self.assertEqual("people.csv", report["reading_issues"][0]["file"])
        self.assertTrue(rr.needs_reading_help(report))
        self.assertIn("00123", self.file.read_text(encoding="utf-16"))
        self.assertFalse((self.original / "Archive").exists())

    def test_repaired_csv_rechecks_and_still_requires_separate_conversion(self):
        original_bytes = self.file.read_bytes()
        with data_repair.prepare_repair(
                self.file, {"encoding": "utf-16", "delimiter": ";"}) as prepared:
            archive = self.original / "Archive/people.csv"
            data_repair.publish_repair(prepared, archive)
        report = self.check()
        self.assertNotIn("reading_issues", report)
        self.assertEqual(1, report["counts"]["conversions_needed"])
        self.assertEqual(original_bytes, archive.read_bytes())
        self.assertIn("00123,NA", self.file.read_text(encoding="utf-8"))
        self.assertEqual([], list((self.master / "Data/Stata").iterdir()))

    def test_early_agent_then_conversion_without_second_immediate_offer(self):
        run = self.run_state(self.check())
        with mock.patch.object(rb, "agent_possible", return_value=True):
            self.assertEqual("reading-agent", rb.next_question(run))
            run.reading_agent_asked = True
            self.assertEqual("convert:people.csv", rb.next_question(run))
            run.status["people.csv"] = "kept"
            self.assertEqual("docs", rb.next_question(run))
            run.conversion_failed = "conversion failed"
            self.assertEqual("agent", rb.next_question(run))

    def test_clean_csv_keeps_the_normal_conversion_flow(self):
        self.file.write_text("id,answer\n1,yes\n2,no\n", encoding="utf-8")
        run = self.run_state(self.check())
        self.assertFalse(rr.needs_reading_help(run.report))
        with mock.patch.object(rb, "agent_possible", return_value=True):
            self.assertEqual("convert:people.csv", rb.next_question(run))

    def test_without_agent_recovery_never_runs_implicitly(self):
        run = self.run_state(self.check())
        with mock.patch.object(rb, "agent_possible", return_value=False):
            self.assertEqual("convert:people.csv", rb.next_question(run))
        self.assertFalse((self.original / "Archive").exists())

    def test_agent_opening_asks_for_repair_not_conversion(self):
        run = self.run_state(self.check())
        with mock.patch.object(run.view, "agent", return_value=True), \
                mock.patch.object(rb, "_open_chat", return_value=0) as opened:
            rb.ask_agent(run, reading=True)
        command = opened.call_args.args[0]
        opening = command[command.index("--ask") + 1]
        self.assertIn("repair_dataset", opening)
        self.assertIn("Do not convert to Stata", opening)
        self.assertTrue(run.reading_agent_asked)

    def test_report_and_stop_record_name_the_problem(self):
        report = self.check()
        path = self.metadata / "data_check.md"
        data_check.write_markdown(path, report)
        self.assertIn("Files needing a different reader", path.read_text())
        data_check._record_run(self.metadata, report)
        entries = [json.loads(line) for line in
                   (self.metadata / "data_log.jsonl").read_text().splitlines()]
        self.assertEqual(1, entries[-1]["stops"]["reading_issues"])

    def test_default_command_repairs_rechecks_then_replans_before_conversion(self):
        events = []

        class Replanned(Exception):
            pass

        def check(run):
            events.append("check")
            run.report = self.check()

        def plan(run):
            events.append("plan")
            run.files = ["people.csv"]
            if events.count("plan") == 2:
                self.assertNotIn("reading_issues", run.report)
                self.assertIn("00123,NA", self.file.read_text(encoding="utf-8"))
                raise Replanned

        def chat(command):
            events.append("agent")
            self.assertIn("--ask", command)
            tools = SurveyTools(self.survey, metadata_dir=self.metadata)
            answer = tools.repair_dataset(str(self.file), "utf-16", ";",
                                          "The BOM and field widths support this reader.",
                                          confirm=lambda _: "yes")
            self.assertIn("repaired:", answer)
            return 0

        with mock.patch.object(rr, "detect_model_backend", return_value="wb_gateway"), \
                mock.patch.object(rr, "asks_sign_in", return_value=False), \
                mock.patch.object(rb, "_data_check", side_effect=check), \
                mock.patch.object(rb, "plan_conversion", side_effect=plan), \
                mock.patch.object(rb, "_open_chat", side_effect=chat), \
                mock.patch.object(blocks.Blocks, "agent", return_value=True), \
                mock.patch.object(rb, "ask_convert") as convert, \
                mock.patch("sys.stdout", new=io.StringIO()):
            with self.assertRaises(Replanned):
                rb.run_blocks(self.args, self.survey, self.metadata.parent,
                              self.metadata, self.metadata.parent / "docreview")
        self.assertEqual(["check", "plan", "agent", "check", "plan"], events)
        convert.assert_not_called()
        self.assertFalse(list(self.master.rglob("*.dta")))


if __name__ == "__main__":
    unittest.main()

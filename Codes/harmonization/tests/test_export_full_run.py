"""Real Stata failure, scripted repair, approved-value parity and publication.

The survey and model responses are invented. Only Stata is real; the
readiness runner uses a local script and cannot send a model request.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import export_do
import export_run
import export_verify
import plan_page
import readiness_chat
from transport_control import RequestControl


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"),
                     "Set GLD_STATA_EXE for the full local Stata repair run")
class FullExportRunTests(unittest.TestCase):
    def test_failed_age_source_is_repaired_verified_and_published_automatically(self):
        from test_export_do import ExportTests
        ExportTests.setUpClass()
        self.addCleanup(ExportTests.tearDownClass)
        result = ExportTests.result
        work = ExportTests.fixture.work
        original = result.path.read_text(encoding="utf-8")
        age = re.search(r"(?ms)^\s*\*<_age_>\n(.*?)^\s*\*</_age_>", original)
        self.assertIsNotNone(age)
        # CHANGED (2026-10-28, readable code): the new execution writes the
        # plain form, where the line that reads the age source starts with
        # gen. The compiled form had a replace line. The test took the
        # replace line only.
        # CHANGED (2026-11-14, plain do-file): the block reads the raw age by
        # its new name __age_raw_0. It read age.
        compute = [line for line in age[1].splitlines()
                   if line.lstrip().startswith(("replace ", "gen "))
                   and " = __age_raw_0 if " in line]
        self.assertEqual(1, len(compute))
        correct = compute[0]
        broken = correct.replace(" = __age_raw_0 if ", " = gld_missing_age_source if ", 1)
        damaged = original.replace(correct, broken, 1)
        result.path.write_text(damaged, encoding="utf-8")
        manifest = json.loads(result.manifest_path.read_text())
        # Simulate a generator fault, rather than an unapproved edit after export.
        manifest["candidate_sha256"] = hashlib.sha256(result.path.read_bytes()).hexdigest()
        result.manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

        def saved_work():
            return {str(path.relative_to(work)): path.read_bytes()
                    for path in work.rglob("*") if path.is_file()
                    and "full-test-run" not in path.relative_to(work).parts}

        saved_before = saved_work()
        patch = {"explanation": "Restore the approved age source used by the saved construction.",
                 "edits": [{"block": "age", "before": broken, "after": correct}]}
        requests, replies, stopped = [], [], []

        def scripted_builder(provider, system, tools, dispatch, *, observer):
            self.assertEqual("company", provider)
            # CHANGED (2026-11-14, flat tool form): a tool has its name at the top level.
            self.assertIn("submit_export_repair", [tool["name"] for tool in tools])
            control = RequestControl()

            def turn(opening):
                failure = json.loads(opening)["failure"]
                self.assertEqual("failed", failure["status"])
                self.assertEqual("age", failure["diagnostic"]["block"])
                self.assertTrue(control.begin_request())
                requests.append(opening)
                replies.append(json.loads(dispatch("submit_export_repair", patch)))
                observer({"request_no": 1, "status": "completed"})
                # The real runner control must stop before a second model request.
                stopped.append(control.should_stop())
                if stopped[-1]:
                    self.assertFalse(control.begin_request())
                return ""

            return readiness_chat.ChatRunner(provider, system, [], turn, control=control)

        lines = []
        # CHANGED (2026-11-14, repair question): this run must repair, so the
        # repair question gets a yes. The run asks no other question.
        screen = plan_page.Screen(say=lines.append, plain=True, ask=lambda _prompt: "yes")
        with mock.patch.object(export_do, "export_survey", return_value=result) as generate, \
                mock.patch.object(readiness_chat, "build_runner", side_effect=scripted_builder) as build, \
                mock.patch("builtins.input", side_effect=AssertionError("Unexpected sign-in or confirmation")):
            status = export_run.run(result.survey, screen, stata_exe=os.environ["GLD_STATA_EXE"])
        self.assertEqual(0, status, "\n".join(lines) + f"\nRepair replies: {replies!r}")
        # CHANGED (2026-11-14, plain do-file): the age block has the plain
        # form, because the do-file form differs from the saved block. So the
        # free second tries of the plain helper form run before the repair:
        # one export and MAX_SAVED_CHECKS more. It asserted one call.
        self.assertEqual(1 + export_run.MAX_SAVED_CHECKS, generate.call_count)
        self.assertEqual(mock.call(result.survey), generate.call_args_list[0])
        build.assert_called_once()
        self.assertEqual(1, len(requests))
        self.assertEqual([True], stopped)
        self.assertEqual("saved", replies[0]["status"])
        self.assertEqual("passed", replies[0]["verification"]["status"])

        first_report = json.loads(result.path.with_suffix(".verification.json").read_text())
        self.assertEqual("failed", first_report["status"])
        self.assertEqual("final_run", first_report["phase"])
        self.assertEqual("age", first_report["repair"]["block"])
        self.assertIn(111, first_report["repair"]["r_codes"])
        failed_run = next(run for run in first_report["runs"] if run["phase"] == "final_run")
        failed_log = Path(failed_run["log_path"])
        self.assertTrue(failed_log.is_relative_to(result.path.parent))
        self.assertIn("gld_missing_age_source not found", failed_log.read_text(errors="replace"))
        self.assertEqual(damaged, result.path.read_text())

        run_root = result.path.parent.parent
        second = run_root / "iteration-002"
        repaired_path = second / result.path.name
        repaired_report = json.loads(repaired_path.with_suffix(".verification.json").read_text())
        self.assertEqual("passed", repaired_report["status"], repaired_report)
        self.assertEqual(len(result.included), repaired_report["variables_compared"])
        self.assertEqual(len(result.aliases), repaired_report["aliases_compared"])
        self.assertEqual(patch, json.loads((second / "repair.json").read_text()))
        self.assertIn("passed", (second / "report.md").read_text())
        repair_manifest = json.loads((second / "export.json").read_text())
        self.assertEqual(str(result.path), repair_manifest["repair"]["parent_candidate"])
        self.assertEqual(original, repaired_path.read_text())
        self.assertEqual(repaired_path.read_bytes(), result.programs_path.read_bytes())
        self.assertEqual(saved_before, saved_work())
        self.assertEqual(["iteration-001", "iteration-002"],
                         sorted(path.name for path in run_root.glob("iteration-*")))

        summary = json.loads((run_root / "repair-summary.json").read_text())
        self.assertEqual(1, summary["repair_drafts"])
        self.assertEqual(1, summary["usage"]["requests"])
        self.assertTrue(summary["audit_complete"])
        self.assertEqual([], summary["log_flags"])
        self.assertEqual(1, len((run_root / "repair-requests.jsonl").read_text().splitlines()))
        events = [json.loads(line) for line in (run_root / "run.jsonl").read_text().splitlines()]
        # CHANGED (2026-11-14, plain do-file): the two free second tries also
        # fail, because the export of this test gives the damaged draft each
        # time. It asserted ["failed", "passed"].
        self.assertEqual(["failed", "failed", "failed", "passed"],
                         [event["status"] for event in events if event["event"] == "verification_finished"])
        self.assertEqual("published", events[-1]["event"])
        self.assertIn("Updating harmonization code…", lines)
        self.assertIn("Saving in Programs folder…", lines)

        # Inspect the actual Stata dataset retained by the passing verifier.
        import pandas as pd
        final, final_meta = export_verify._read(Path(repaired_report["final_path"]))
        _, approved_meta = export_verify._read(result.dataset_path)
        expected_age = export_do.replay_export(result)["age"]
        pd.testing.assert_series_equal(
            pd.Series(expected_age, dtype=float),
            final.sort_values(export_verify.ROW_TOKEN)["age"].reset_index(drop=True),
            check_names=False, check_dtype=False)
        self.assertEqual("Individual age", final_meta.column_names_to_labels["age"])
        self.assertEqual("Labor status", final_meta.column_names_to_labels["lstatus"])
        # CHANGED (2026-11-12, no source copies): the final file holds no
        # copy of the raw age, and each column is a GLD variable. The test
        # asserted that the column age_orig had the variable label and the
        # value labels of the raw age. Owner, 2026-11-12: "the final step
        # should only just be consolidating all the code that's produced in
        # every variable card."
        import template_adapter  # noqa: PLC0415
        self.assertIn("age", approved_meta.column_names_to_labels)
        self.assertNotIn("age_orig", final_meta.column_names)
        self.assertLessEqual({name for name in final_meta.column_names
                              if not name.startswith("_gld_export_")},
                             set(template_adapter.Template.from_path().blocks))

    def fixture(self):
        from test_export_do import ExportTests
        ExportTests.setUpClass()
        self.addCleanup(ExportTests.tearDownClass)
        return ExportTests

    def finish(self, result):
        lines = []
        screen = plan_page.Screen(say=lines.append, plain=True,
            ask=lambda _: self.fail("Automatic finalization must not ask another question."))
        with mock.patch.object(export_do, "export_survey", return_value=result), \
                mock.patch.object(readiness_chat, "build_runner",
                                  side_effect=AssertionError("no model request")), \
                mock.patch("builtins.input", side_effect=AssertionError("Unexpected confirmation")):
            status = export_run.run(result.survey, screen, stata_exe=os.environ["GLD_STATA_EXE"])
        return status, lines, " ".join(" ".join(lines).split())

    def test_a_label_difference_publishes_in_stata_with_no_repair(self):
        # Added (2026-10-27, check audit): a label difference failed the
        # verification as repairable, so a paid repair started that cannot
        # write a label line. Now Stata passes it with flags, and the
        # do-file goes to Programs. The changed labels are invented.
        result = self.fixture().result
        text = result.path.read_text(encoding="utf-8")
        for old in ('label var age "Individual age"', "label values lstatus lbllstatus"):
            self.assertEqual(1, text.count(old))
        changed = (text.replace('label var age "Individual age"',
                                'label var age "Age of the person"', 1)
                   .replace("label values lstatus lbllstatus", "label values lstatus", 1))
        result.path.write_text(changed, encoding="utf-8")
        manifest = json.loads(result.manifest_path.read_text())
        # Simulate a generator fault, rather than an unapproved edit after export.
        manifest["candidate_sha256"] = hashlib.sha256(result.path.read_bytes()).hexdigest()
        result.manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        status, lines, said = self.finish(result)
        self.assertEqual(0, status, "\n".join(lines))
        report = json.loads(result.path.with_suffix(".verification.json").read_text())
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(["age: the variable label differs from the GLD template.",
                          "lstatus: the value labels differ from the GLD template in 3 codes."],
                         report["label_flags"])
        self.assertIn("flag 2 labels differ from the expected labels.", said)
        self.assertNotIn("The agent is checking", said)
        self.assertEqual(result.path.read_bytes(), result.programs_path.read_bytes())
        # CHANGED (2026-10-28, night merge): the heading is "Label differences",
        # because "Label flag" already names a card line. Same assertion.
        self.assertIn("### Label differences", result.report_path.read_text())

    def test_folder_names_with_no_standard_name_pass_stata_and_stay_in_work(self):
        # Added (2026-10-27, check audit): such folder names stopped the
        # export with no draft. Now Stata checks the draft with its
        # fallback name, and the draft stays in Work with the flag.
        from test_export_do import no_standard_name
        cases = self.fixture()
        with no_standard_name():
            result = export_do.export_survey(cases.fixture.survey)
        self.assertEqual("TST_2024_LFS_ALL.do", result.path.name)
        status, lines, said = self.finish(result)
        self.assertEqual(2, status, "\n".join(lines))
        report = json.loads(result.path.with_suffix(".verification.json").read_text())
        self.assertEqual("passed", report["status"], report)
        self.assertEqual(len(result.included), report["variables_compared"])
        self.assertIn("flag " + result.name_flag, said)
        self.assertIn("flag " + export_run.NAME_STAYS, said)
        self.assertNotIn("Saving in Programs folder", said)
        programs = cases.result.programs_path.parent
        self.assertFalse(programs.exists() and any(programs.iterdir()))
        events = [json.loads(line) for line in
                  (result.path.parent.parent / "run.jsonl").read_text().splitlines()]
        self.assertEqual("name_kept_in_work", events[-1]["event"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Readiness and prep tests for possible alternate representations.

The survey is the EPHPM case of Codes/datacheck/tests/variant_fixtures.py.
Data/Original holds a raw-code CSV. Data/Stata holds two .dta of the same
dimensions, one with value labels and one with text labels. The
value-labelled file has one household number more. The data are invented.

No model, no network and no Stata. The fakes are those of the existing
prep tests. A fake adapter answers the classification, the scripted fake
of agent_fakes is the key agent, and the fake of stata_fakes is Stata. The
document side of readiness needs a model, so a test that needs a clean
document record writes it by hand, as prep_fixtures.build_survey does.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE.parent, CODES / "datacheck", CODES / "datacheck" / "tests",
                CODES / "assembly", CODES / "assembly" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import agent_fakes  # noqa: E402
import assembly  # noqa: E402
import data_check  # noqa: E402
import dataset_classification as dc  # noqa: E402
import ensure_stata_inputs as esi  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import stata_exec  # noqa: E402
import stata_fakes  # noqa: E402
import ui  # noqa: E402
import variant_fixtures as vf  # noqa: E402


ANSWER = {"datasets": [{
    "relevant": True, "relevance_reason": "A GLD variable can come from it.",
    "file": vf.VALUE_LABELLED, "classification": "all-in-one",
    "concepts": ["labor status", "age", "sex", "household and person keys",
                 "sampling design"],
    "note": "The whole survey extract of one month in one file."}]}


class _Outcome:
    def __init__(self, obj):
        self.obj, self.valid, self.errors = obj, True, ()


class FakeAdapter:
    """The classification answer for the one active dataset, no model."""

    def __init__(self):
        self.calls = 0

    def classify(self, packet):
        self.calls += 1
        return _Outcome(json.loads(json.dumps(ANSWER)))

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


class RefusingAdapter:
    def classify(self, packet):
        raise AssertionError("prep classified an unresolved survey")

    def attribution(self):
        return {"provider": "fake", "model_id": "fake-1"}


# What the scripted key agent reads as the identifiers of the kept file.
# It is test data that stands where the model stands, as in agent_fakes.
UNIVERSE = {vf.VALUE_LABELLED: [
    {"variable": "HOGAR", "role": kc.HOUSEHOLD,
     "reason": "the name and the label say household number"},
    {"variable": "PERSONA", "role": kc.PERSON_LINE,
     "reason": "the name and the label say person number"}]}


def greedy_runner(provider, tools, dispatch):
    return agent_fakes.GreedySearch(dispatch.__self__, universe=UNIVERSE)


class VariantSurvey(unittest.TestCase):
    """The EPHPM case in a temporary folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.folders = vf.build_ephpm_case(self.tmp)
        self.survey = self.folders["survey"]
        self.meta = self.folders["metadata"]
        self.meta.mkdir(parents=True, exist_ok=True)
        ui.force_plain()

    def check(self) -> dict:
        """data-check the way readiness runs it: the report and the log."""
        summary = data_check.run_data_check(self.survey, self.meta)
        (self.meta / "data_check.json").write_text(json.dumps(summary), encoding="utf-8")
        data_check._record_run(self.meta, summary)
        return summary

    def record_documents_clean(self):
        """The doc log says PROCEED. Doc-review needs a model, so this is
        written by hand, the way prep_fixtures.build_survey writes it."""
        runlog.RunLog(self.meta, "doc", vf.SURVEY, run_id="doc").record(
            "run", check="Doc check", state="PROCEED")

    def archive_the_alternates(self):
        """What the reviewer does by hand: keep the value-labelled file and
        move the other representations to Data/Archive."""
        archive = self.folders["archive"]
        archive.mkdir(parents=True, exist_ok=True)
        shutil.move(str(self.folders["stata"] / vf.TEXT_LABELLED), str(archive))
        shutil.move(str(self.folders["original"] / vf.RAW_SOURCE), str(archive))

    def run_prep(self, adapter, *flags) -> tuple[int, str]:
        fakes = self.tmp / "fakes"
        exe = str(stata_fakes.fake_exe(fakes, {"master_rows": 40, "counts": {},
                                               "final": [40, 12]}))
        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend", return_value="fake"), \
                mock.patch.object(dc, "build_adapter", side_effect=lambda which: adapter), \
                mock.patch.object(key_agent, "build_runner", side_effect=greedy_runner), \
                mock.patch.object(stata_exec, "find_stata_exe", return_value=exe), \
                mock.patch.object(prep.ui, "ask", side_effect=lambda prompt: ""), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(self.survey), "--no-profile", "--no-labels", "--no-chat",
                              "--no-install", "--no-short-paths", "--classify-live",
                              "--assemble-live", *flags])
        return code, output.getvalue()

    def prep_json(self, name: str) -> dict:
        folder = self.folders["harmonized"] / "Work" / prep.PREP_DIRNAME
        return json.loads((folder / name).read_text(encoding="utf-8"))


class TestReadiness(VariantSurvey):
    """Readiness tests 1 and 2 of the task."""

    def test_1_an_unresolved_group_makes_readiness_require_review(self):
        report = self.check()
        self.assertEqual(1, report["counts"]["possible_variant_groups"])
        mark, finding = run_readiness.data_check_row(report, 0)
        self.assertEqual("review", mark)
        self.assertIn("1 possible alternate representation groups", finding)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            run_readiness._verdict_summary(self.meta, report)
        self.assertIn("readiness: data_needs_human", buffer.getvalue())
        self.assertIn("possible alternate representation groups: 1", buffer.getvalue())
        items = run_readiness.data_pending_items(report, [])
        self.assertIn("1 group(s) of possible alternate representations of one dataset "
                      "in Data/Stata", items)
        closing = " ".join(text for text, _ in run_readiness.closing_lines([], items, "S"))
        self.assertIn("Not ready for harmonization-prep", closing)
        self.assertNotIn("next: harmonization-prep", closing)
        self.assertIn(data_check.VARIANT_NEXT_ACTION, closing)
        self.assertIn(f"{vf.TEXT_LABELLED} and {vf.VALUE_LABELLED}", closing)

    def test_2_the_readiness_screen_lists_the_affected_files(self):
        report = self.check()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            data_check.terminal_report(report, self.meta)
        screen = buffer.getvalue()
        self.assertIn(f"Group 1: {vf.TEXT_LABELLED}, {vf.VALUE_LABELLED}", screen)
        self.assertIn("Evidence for", screen)
        self.assertIn("Differences between", screen)
        # The conversion step shows the hold, naming both candidates.
        sources = sorted(self.folders["original"].iterdir())
        dtas = sorted(self.folders["stata"].iterdir())
        decisions = esi.plan_conversions(sources, dtas)
        items = run_readiness.conversion_items(esi.decision_rows(decisions, self.folders["stata"]))
        sentence, style, detail = items[0]
        self.assertEqual(f"{vf.RAW_SOURCE} is held back: it may be an alternate "
                         "representation of a .dta in Data/Stata.", sentence)
        self.assertEqual("yellow", style)
        self.assertIn(vf.TEXT_LABELLED, detail)
        self.assertIn(vf.VALUE_LABELLED, detail)
        self.assertIn("Review the representations before conversion.", detail)


class TestThePrepGate(VariantSurvey):
    """Readiness and prep tests 3 to 5 of the task."""

    def test_3_prep_refuses_on_the_non_clean_record(self):
        # Without the raw source, the group is the one finding, so the
        # refusal can only come from it.
        (self.folders["original"] / vf.RAW_SOURCE).unlink()
        report = self.check()
        findings = {key: value for key, value in report["counts"].items()
                    if value and key in ("names_disagreed", "names_not_checked",
                                         "conversions_needed", "formats_not_read",
                                         "duplicate_file_groups", "possible_variant_groups")}
        self.assertEqual({"possible_variant_groups": 1}, findings)
        self.record_documents_clean()
        state = prep.last_check_state(self.meta, "data")
        self.assertEqual("REVIEW", state)
        self.assertIn("data-check's last recorded run was REVIEW, not clean",
                      prep.readiness_gate(state, "PROCEED"))
        code, screen = self.run_prep(RefusingAdapter())
        self.assertEqual(1, code)
        self.assertIn("not run: data-check's last recorded run was REVIEW, not clean", screen)
        self.assertFalse((self.folders["harmonized"] / "Work" / prep.PREP_DIRNAME
                          / dc.JSON_NAME).exists())

    def test_4_after_the_alternates_are_in_data_archive_readiness_is_clean(self):
        self.check()
        self.archive_the_alternates()
        report = self.check()
        self.assertEqual("success", report["status"])
        self.assertNotIn("possible_variant_groups", report)
        self.assertEqual("ok", run_readiness.data_check_row(report, 0)[0])
        self.assertEqual([], run_readiness.data_pending_items(report, []))
        self.assertEqual("OK", prep.last_check_state(self.meta, "data"))
        self.assertEqual("", prep.readiness_gate("OK", "PROCEED"))

    def test_5_one_active_all_in_one_dataset_is_the_one_master(self):
        self.archive_the_alternates()
        self.check()
        self.record_documents_clean()
        adapter = FakeAdapter()
        code, screen = self.run_prep(adapter)
        self.assertEqual(0, code, screen)
        self.assertEqual(1, adapter.calls)
        classification = self.prep_json(dc.JSON_NAME)
        self.assertEqual(vf.VALUE_LABELLED, classification["master"])
        self.assertEqual([(vf.VALUE_LABELLED, "all-in-one", "M")],
                         [(row["dataset"], row["classification"], row["position"])
                          for row in classification["rows"]])
        plan = self.prep_json(assembly.JSON_NAME)
        self.assertEqual(vf.VALUE_LABELLED, plan["master"])
        self.assertEqual([], plan["steps"])
        # CHANGED (2026-10-01, build P1, one-file survey): the test asserted
        # the status no_plan and the reason "the survey holds one dataset,
        # so there is nothing to assemble". The owner's go-ahead: "Yes!
        # please prioritize that one... thats super important". The one
        # dataset is now a one-dataset plan that Stata can save. The test
        # keyboard answers "" to the Stata question, so Stata is declined
        # and the plan stays planned.
        self.assertEqual("planned", plan["status"])
        self.assertEqual("declined", plan["stata"]["status"])
        self.assertEqual("", plan["reason"])
        self.assertTrue(assembly.one_dataset(plan))
        folder = self.folders["harmonized"] / "Work" / prep.PREP_DIRNAME
        self.assertIn(assembly.ONE_DATASET,
                      (folder / assembly.MD_NAME).read_text(encoding="utf-8"))
        text = json.dumps([classification, plan])
        for retired in (vf.TEXT_LABELLED, vf.RAW_SOURCE):
            self.assertNotIn(retired, text)


class TestTheDefinitionOfDone(VariantSurvey):
    """The end-to-end regression: readiness as a person runs it, then prep.

    Readiness runs as its own process, with no model backend, --no-docs and
    --no-chat. Nothing in it is faked. Prep runs in this process with the
    fakes of the existing prep tests.
    """

    def readiness(self) -> str:
        env = {key: value for key, value in os.environ.items()
               if key not in ("ANTHROPIC_API_KEY", "WB_TEAM_NAME")}
        env.update(GLD_READINESS_CONFIG=str(self.tmp / "no-config.json"),
                   GLD_PLAIN="1", PYTHONDONTWRITEBYTECODE="1",
                   STATA_EXE=str(self.tmp / "no-stata-here"))
        result = subprocess.run(
            [sys.executable, str(HERE.parent / "run_readiness.py"), str(self.survey),
             "--no-docs", "--no-chat", "--no-install"],
            capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=600)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        return result.stdout

    def snapshot(self) -> dict[str, float]:
        data = self.folders["master"] / "Data"
        return {str(path.relative_to(data)): path.stat().st_mtime_ns
                for path in data.rglob("*") if path.is_file()}

    def test_the_survey_is_held_then_resolved_by_hand_then_prepared(self):
        before = self.snapshot()
        screen = self.readiness()

        # 1. Readiness names the group.
        report = json.loads((self.meta / "data_check.json").read_text())
        self.assertEqual([[vf.TEXT_LABELLED, vf.VALUE_LABELLED]],
                         [[f["name"] for f in g["files"]]
                          for g in report["possible_variant_groups"]])
        self.assertIn(f"{data_check.VARIANT_TITLE} (1 group)", screen)
        # 2. The conversion of a third .dta is held back.
        self.assertIn(f"{vf.RAW_SOURCE} is held back: it may be an alternate "
                      "representation of a .dta in Data/Stata.", screen)
        plan = json.loads((self.meta / "conversion_plan.json").read_text())
        self.assertEqual([vf.RAW_SOURCE], [Path(p).name for p in plan["held_back"]])
        self.assertEqual([], plan["to_convert"])
        self.assertFalse((self.folders["stata"] / "EPHPM JULIO 2025.dta").exists())
        # 3. Readiness needs a person and says why.
        board = screen.split("=== summary ===", 1)[1]
        self.assertRegex(board, r"(?m)^\s*review +data-check .*1 possible alternate "
                                r"representation groups")
        self.assertRegex(board, r"(?m)^\s*review +conversion +nothing converted; 1 source "
                                r"file\(s\) held back for a person")
        self.assertIn("readiness: data_needs_human", board)
        self.assertIn("Please review the data check", board)
        self.assertIn(data_check.VARIANT_NEXT_ACTION, board)
        self.assertEqual("REVIEW", prep.last_check_state(self.meta, "data"))
        # 4. Prep refuses the unresolved set, even with clean documents.
        self.record_documents_clean()
        code, prep_screen = self.run_prep(RefusingAdapter())
        self.assertEqual(1, code)
        self.assertIn("data-check's last recorded run was REVIEW", prep_screen)
        # 5. Nothing was chosen, moved or changed.
        self.assertEqual(before, self.snapshot())

        # 6. The reviewer keeps one file and archives the others. Readiness passes.
        self.archive_the_alternates()
        screen = self.readiness()
        report = json.loads((self.meta / "data_check.json").read_text())
        self.assertEqual("success", report["status"])
        self.assertNotIn(data_check.VARIANT_TITLE, screen)
        self.assertIn("readiness: data_ready", screen)
        self.assertNotIn("Please review the data check", screen)
        self.assertEqual("OK", prep.last_check_state(self.meta, "data"))
        self.assertEqual([vf.VALUE_LABELLED],
                         sorted(p.name for p in self.folders["stata"].iterdir()))

        # 7. Prep sees one all-in-one master and no merge or append.
        self.record_documents_clean()
        adapter = FakeAdapter()
        code, prep_screen = self.run_prep(adapter)
        self.assertEqual(0, code, prep_screen)
        classification = self.prep_json(dc.JSON_NAME)
        self.assertEqual(vf.VALUE_LABELLED, classification["master"])
        self.assertEqual(["M"], [row["position"] for row in classification["rows"]])
        plan = self.prep_json(assembly.JSON_NAME)
        self.assertEqual([], plan["steps"])
        # CHANGED (2026-10-01, build P1, one-file survey): the test asserted
        # "nothing to assemble" in the reason. The owner's go-ahead: "Yes!
        # please prioritize that one... thats super important". A one-file
        # survey now gets a one-dataset plan with no reason. Stata is
        # declined here, so the status is planned.
        self.assertEqual("", plan["reason"])
        self.assertEqual("planned", plan["status"])


if __name__ == "__main__":
    unittest.main()

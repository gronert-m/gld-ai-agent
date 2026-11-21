#!/usr/bin/env python3
"""Tests for the fresh checks: the reruns after an agent and prep's
courtesy check.

The owner, 2026-10-02: "if i make changes with the agent in the
harmnization-readiness, it should automatically re-run the check so that
the recorded run is updated, or whne harmonization-prep runs, it should do
a courtesy data and doc check, only if BLOCKED/Review".

Each rule is tested in both directions. A session with a change makes the
checks run again; a session with no change makes nothing run. A courtesy
check runs on a record that is not clean and clears a cause that is gone;
it does not run on a clean record or on a record that was never written,
and a cause that is still there still stops prep when it is a stop of the
rule. CHANGED (2026-10-27, check audit): a record that was never written
is a flag of the rule now, so prep goes on. A missing doc record runs
nothing. A data record that cannot answer the rule (no record, a log that
the run cannot read, or a record that is not OK with no "stops" field)
makes the free data-check run alone, so two copies of one dataset still
stop prep, and one .dta goes on with the flags.

No model, no network and no Stata. data-check runs for real. The doc
check runs for real from an answer cache that the provider's own writer
fills with invented answers, so no model is called; where a test needs a
paid count, the child process is faked. The survey ZZZ_2025_LFS, its files
and its values are invented.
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
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
DOCREVIEW = CODES / "docreview"
if str(DOCREVIEW) not in sys.path:
    sys.path.insert(0, str(DOCREVIEW))

import pandas as pd  # noqa: E402

import fresh_checks  # noqa: E402
import readiness_rule  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

SID = "ZZZ_2025_LFS"
MASTER = f"{SID}_V01_M"
README = "Where is this data from - ReadMe.txt"
FIXTURE_DOC = DOCREVIEW / "fixtures" / "GEO_2024_LFS_V01_M" / "Doc"
# No child of these tests can reach a network: the proxy is a dead port.
OFFLINE = {"PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1",
           "HTTP_PROXY": "http://127.0.0.1:9",
           "HTTPS_PROXY": "http://127.0.0.1:9"}


def answer(name: str, type_code: str = "annual_report",
           destination: str | None = "Technical",
           descriptor: str | None = "Main", certainty: str = "sure",
           status: str = "machine_readable") -> dict:
    """One invented classifier answer, in the shape the model gives."""
    return {"current_file_name": name, "readability_status": status,
            "survey_identifier_determined": True, "survey_identifier": SID,
            "type_code": type_code, "destination": destination,
            "descriptor": descriptor, "certainty": certainty,
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "invented answer"}]}


class Survey:
    """One invented survey with a live doc config and an answer cache."""

    def __init__(self, base: Path) -> None:
        self.survey = base / SID
        self.master = self.survey / MASTER
        self.harmonized = self.survey / f"{SID}_V01_A_GLD"
        self.stata = self.master / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        (self.master / "Data" / "Original").mkdir()
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 52]}).to_stata(
            self.stata / "hh.dta", write_index=False)
        self.doc = self.master / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        (self.doc / "Technical" / README).write_text("invented provenance\n")
        self.meta = (self.harmonized / "Work" / "harmonization-readiness"
                     / "metadata")
        self.meta.mkdir(parents=True)
        self.docs = self.meta.parent / "docreview"
        self.docs.mkdir()
        prompt = (DOCREVIEW / "classifier_prompt.txt").resolve()
        cache = self.docs / "classifier_answers.json"
        (self.docs / "live_config.yaml").write_text("\n".join([
            "mode: live", "prompt:", f"  path: {json.dumps(str(prompt))}",
            "cache:", "  enabled: true",
            f"  responses_path: {json.dumps(str(cache))}",
            "model:", "  provider: wb_gateway", '  id: "gpt-5.6-sol"']) + "\n")

    # -- the records ---------------------------------------------------
    def seed(self, answers: dict[str, dict]) -> None:
        """Invented answers in the cache, written by the provider."""
        import classifier_config  # noqa: PLC0415
        import contracts as contracts_mod  # noqa: PLC0415
        import intake  # noqa: PLC0415
        import response_provider  # noqa: PLC0415

        contracts = contracts_mod.load_contracts()
        config = classifier_config.load_classifier_config(
            self.docs / "live_config.yaml")
        provider = response_provider.LiveModelProvider(config,
                                                       contracts=contracts)
        for record in intake.scan(self.doc, contracts.readme_filename(),
                                  contracts).files:
            if record.name in answers:
                provider._write_disk_cache(record, answers[record.name])

    def record(self, *, data: dict | None = None,
               doc: dict | None = None) -> None:
        """A run entry written by hand, in the shape the checks write."""
        if data is not None:
            runlog.RunLog(self.meta, "data", SID).record(
                "run", check="Data check",
                **{"stops": {}, "can_begin": True, **data})
        if doc is not None:
            runlog.RunLog(self.meta, "doc", SID).record(
                "run", check="Doc check",
                **{"why": [], "unfiled": 0, "waived_files": [], **doc})

    def old_data_record(self, state: str) -> None:
        """A data run entry in the shape before 2026-10-02: no "stops"
        field (added 2026-10-27, check audit)."""
        runlog.RunLog(self.meta, "data", SID).record(
            "run", check="Data check", state=state, files=1, agreed=0,
            disagreed=0, to_convert=0, can_begin=True)

    def runs(self, which: str) -> int:
        return sum(1 for entry in runlog.History(self.meta, which).runs())

    def state(self, which: str) -> str | None:
        return readiness_rule.last_check_state(self.meta, which)

    def tools(self) -> SurveyTools:
        return SurveyTools(self.survey, metadata_dir=self.meta,
                           docs_dir=self.docs, doc_dir=self.doc)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        env = mock.patch.dict(os.environ, OFFLINE)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("WB_TEAM_NAME", None)
        os.environ.pop("MAI_TEAM_NAME", None)
        panel = mock.patch.object(survey_tools.ui, "confirm_panel",
                                  side_effect=self.panel)
        panel.start()
        self.addCleanup(panel.stop)
        self.panels: list[list[str]] = []

    def panel(self, action: str, lines: list[str]) -> None:
        self.panels.append(list(lines))

    def make(self) -> Survey:
        return Survey(Path(tempfile.mkdtemp(dir=self.tmp)))

    @staticmethod
    def boom(prompt: str = "") -> str:
        raise AssertionError(f"a question was asked: {prompt!r}")

    @staticmethod
    def quiet(function, *args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return function(*args, **kwargs)


# ---------------------------------------------------------------------------
# what a session changed
# ---------------------------------------------------------------------------


class TestTheChangeRecords(Case):
    """A change of the agent counts; a check run, a no and a pipeline
    step do not."""

    def test_no_new_record_is_no_change(self):
        s = self.make()
        marks = fresh_checks.log_marks(s.meta)
        self.assertEqual({"data": 0, "doc": 0, "receipt": 0,
                          "conversion": ""}, marks)
        self.assertEqual([], fresh_checks.changes_since(s.meta, marks))

    def test_each_gated_change_of_the_agent_counts(self):
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / "notes.pdf")
        (s.master / "Data" / "Archive").mkdir()
        marks = fresh_checks.log_marks(s.meta)
        tools = s.tools()
        yes = lambda prompt: "yes"  # noqa: E731
        self.quiet(tools.waive, f"{MASTER}/Doc/notes.pdf", "a person looked",
                   confirm=yes)
        self.quiet(tools.move_file, f"{MASTER}/Data/Stata/hh.dta",
                   f"{MASTER}/Data/Archive", confirm=yes)
        self.quiet(tools.write_readme, "Moved hh.dta.", "create", confirm=yes)
        items = fresh_checks.changes_since(s.meta, marks)
        self.assertEqual(sorted(["waived", "moved", "note written"]),
                         sorted(items))
        line = fresh_checks.changes_line(items)
        self.assertTrue(line.startswith("The agent made 3 change(s) ("))

    def test_check_runs_declines_and_pipeline_steps_do_not_count(self):
        s = self.make()
        marks = fresh_checks.log_marks(s.meta)
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        data = runlog.RunLog(s.meta, "data", SID)
        data.record("consent", actor="person", outcome="declined",
                    answer="no", question="convert into Data/Stata")
        doc = runlog.RunLog(s.meta, "doc", SID)
        doc.record("filed", **{"from": "a.pdf", "to": "Doc/Technical/b.pdf"})
        doc.record("archived", actor="person", file="c.pdf", to="Doc/Archive")
        doc.record("not_converted", outcome="failed",
                   actor="person via chat", file="d.doc", why="invented")
        self.assertEqual([], fresh_checks.changes_since(s.meta, marks))

    def test_a_receipt_or_a_conversion_alone_counts(self):
        s = self.make()
        marks = fresh_checks.log_marks(s.meta)
        (s.meta / "chat_changes.json").write_text(json.dumps(
            {"changes": [{"action": "copy", "from": "a", "to": "b"}]}))
        self.assertEqual(["changed"],
                         fresh_checks.changes_since(s.meta, marks))
        marks = fresh_checks.log_marks(s.meta)
        (s.meta / "conversion_history.json").write_text(json.dumps(
            {"runs": [{"at_utc": "2026-10-02T10:00:00Z",
                       "converted": []}]}))
        self.assertEqual(["converted"],
                         fresh_checks.changes_since(s.meta, marks))

    def test_one_change_is_not_counted_twice(self):
        s = self.make()
        (s.master / "Data" / "Archive").mkdir()
        marks = fresh_checks.log_marks(s.meta)
        self.quiet(s.tools().move_file, f"{MASTER}/Data/Stata/hh.dta",
                   f"{MASTER}/Data/Archive", confirm=lambda _: "yes")
        # The move wrote a log entry and a receipt entry: one change.
        self.assertEqual(["moved"], fresh_checks.changes_since(s.meta, marks))


# ---------------------------------------------------------------------------
# the doc check again
# ---------------------------------------------------------------------------


class FakePopen:
    """A stand-in child for the paid path. Writes a doc run entry."""

    calls: list[list[str]] = []
    meta: Path | None = None
    returncode_next = 0
    stderr_next = ""

    def __init__(self, command, **kwargs):
        FakePopen.calls.append(list(command))
        self.returncode = FakePopen.returncode_next
        if FakePopen.meta is not None and self.returncode == 0:
            runlog.RunLog(FakePopen.meta, "doc", SID).record(
                "run", check="Doc check", state="PROCEED", why=[],
                unfiled=0, waived_files=[])

    def communicate(self, timeout=None):
        return "", FakePopen.stderr_next


class TestTheDocCheckAgain(Case):
    """Free from the cache with no question; a paid run asks first."""

    def setUp(self):
        super().setUp()
        FakePopen.calls, FakePopen.meta = [], None
        FakePopen.returncode_next, FakePopen.stderr_next = 0, ""

    def rerun(self, s: Survey, **options):
        defaults = {"doc_dir": s.doc, "docs_dir": s.docs,
                    "metadata_dir": s.meta, "survey_id": SID,
                    "who": "harmonization-readiness", "confirm": self.boom}
        return self.quiet(fresh_checks.rerun_doc_check,
                          **{**defaults, **options})

    def test_a_cached_survey_runs_free_for_real_with_no_question(self):
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / f"{SID}_AR-Main.pdf")
        s.seed({f"{SID}_AR-Main.pdf": answer(f"{SID}_AR-Main.pdf")})
        result = self.rerun(s)
        self.assertTrue(result.ran, result.said)
        self.assertEqual("PROCEED", result.state)
        self.assertIn("free from the answer cache", result.said)
        self.assertEqual(1, s.runs("doc"))
        self.assertEqual([], self.panels)

    # CHANGED (2026-10-27, check audit): the test was
    # test_no_live_config_says_so_and_runs_nothing. With no live_config.yaml
    # the rerun refused, said so and ran nothing. The rerun now writes the
    # config from the classifier defaults and runs (the owner: "checks flag,
    # never block"). Here the cache holds the answer of the one document,
    # so the rerun runs free with no question, for real.
    def test_no_live_config_is_built_from_the_defaults_and_the_check_runs(self):
        # The model of the built config comes from the settings. The
        # environment wins there, so the cache of this test always matches.
        os.environ["MAIFACTORY_MODEL"] = "gpt-5.6-sol"
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / f"{SID}_AR-Main.pdf")
        s.seed({f"{SID}_AR-Main.pdf": answer(f"{SID}_AR-Main.pdf")})
        (s.docs / "live_config.yaml").unlink()
        result = self.rerun(s)
        self.assertTrue(result.ran, result.said)
        self.assertEqual("PROCEED", result.state)
        self.assertIn("free from the answer cache", result.said)
        self.assertEqual([], self.panels)
        self.assertEqual(fresh_checks.live_config_text(s.docs),
                         (s.docs / "live_config.yaml").read_text())

    # Added 2026-10-27 (check audit): the guard of a paid call stays. With
    # the built config, a document with no cached answer still asks first,
    # and a no runs nothing.
    def test_a_built_config_still_asks_before_a_paid_call(self):
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / "new report.pdf")
        (s.docs / "live_config.yaml").unlink()
        asked = []
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s, confirm=lambda p: asked.append(p) or "no")
        self.assertFalse(result.ran)
        self.assertEqual(["  Type yes to spend the model calls: "], asked)
        self.assertIn("1 file(s) need billable model calls",
                      "\n".join(self.panels[0]))
        self.assertEqual([], FakePopen.calls)
        self.assertTrue((s.docs / "live_config.yaml").is_file())

    def test_the_built_config_is_the_live_config_of_the_pipeline(self):
        import classifier_config  # noqa: PLC0415

        os.environ["MAIFACTORY_MODEL"] = "gpt-5.6-sol"
        s = self.make()
        path = s.docs / "built.yaml"
        path.write_text(fresh_checks.live_config_text(s.docs))
        config = classifier_config.load_classifier_config(path)
        self.assertTrue(config.is_live)
        self.assertEqual("wb_gateway", config.model.provider)
        self.assertEqual(
            (CODES / "docreview" / "classifier_prompt.txt").resolve(),
            Path(config.prompt_path).resolve())
        # The same values as the live config that the pipeline writes. Only
        # the hash of the file bytes may differ.
        pipeline = classifier_config.load_classifier_config(
            s.docs / "live_config.yaml").attribution()
        built = config.attribution()
        pipeline.pop("config_sha256")
        built.pop("config_sha256")
        self.assertEqual(pipeline, built)

    def test_no_doc_folder_says_so(self):
        s = self.make()
        result = self.rerun(s, doc_dir=None)
        self.assertFalse(result.ran)
        self.assertIn("no Doc folder was found", result.said)

    def put_unclassified(self, s: Survey) -> None:
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / "new report.pdf")

    def test_a_paid_run_asks_with_the_cost_text_and_a_yes_runs_it(self):
        s = self.make()
        self.put_unclassified(s)
        FakePopen.meta = s.meta
        asked = []
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s, confirm=lambda p: asked.append(p) or "yes")
        self.assertTrue(result.ran)
        self.assertEqual(["  Type yes to spend the model calls: "], asked)
        text = "\n".join(self.panels[0])
        self.assertIn("harmonization-readiness proposes to RE-RUN the "
                      "document check:", text)
        self.assertIn("1 file(s) need billable model calls; 0 are read "
                      "from the cache free.", text)
        command = FakePopen.calls[0]
        self.assertIn("--no-ask", command)
        self.assertNotEqual("0", command[command.index("--max-model-calls")
                                         + 1])

    def test_the_cost_text_is_the_text_of_run_doc_check(self):
        s = self.make()
        self.put_unclassified(s)
        count, _ = survey_tools.count_doc_check(s.doc, s.docs)
        chat = survey_tools.doc_check_cost_lines(count)
        prep_text = survey_tools.doc_check_cost_lines(count,
                                                      "harmonization-prep")
        self.assertEqual(chat[1:], prep_text[1:])
        self.assertEqual("The chat proposes to RE-RUN the document check:",
                         chat[0])

    def test_a_no_leaves_the_old_record_and_logs_the_decline(self):
        s = self.make()
        self.put_unclassified(s)
        s.record(doc={"state": "REVIEW"})
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s, confirm=lambda p: "no")
        self.assertFalse(result.ran)
        self.assertIn("not confirmed. The old doc check record stands.",
                      result.said)
        self.assertEqual([], FakePopen.calls)
        self.assertEqual("REVIEW", s.state("doc"))
        declines = [e for e in runlog.History(s.meta, "data").entries
                    if e.get("kind") == "consent"]
        self.assertEqual([survey_tools.SPEND_QUESTION],
                         [e["question"] for e in declines])

    def test_no_offer_means_no_question_and_no_run(self):
        s = self.make()
        self.put_unclassified(s)
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s, may_ask=False,
                                why_not_ask="--no-docs was given")
        self.assertFalse(result.ran)
        self.assertIn("needs billable model calls for 1 file(s), and "
                      "--no-docs was given", result.said)
        self.assertEqual([], self.panels)
        self.assertEqual([], FakePopen.calls)

    def test_a_stopped_sign_in_runs_nothing(self):
        s = self.make()
        self.put_unclassified(s)
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s, confirm=lambda p: "yes",
                                before_paid=lambda: False)
        self.assertFalse(result.ran)
        self.assertIn("the sign-in stopped it", result.said)
        self.assertEqual([], FakePopen.calls)

    def test_a_failed_child_says_why_and_keeps_the_old_record(self):
        s = self.make()
        s.record(doc={"state": "REVIEW"})
        FakePopen.returncode_next = 3
        FakePopen.stderr_next = "ERROR: the classifier failed; nothing was filed"
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s)
        self.assertFalse(result.ran)
        self.assertIn("The doc check failed (exit 3). It said: ERROR: the "
                      "classifier failed", result.said)
        self.assertEqual("REVIEW", s.state("doc"))

    def test_a_surprise_miss_on_a_free_run_keeps_the_old_record(self):
        s = self.make()
        FakePopen.returncode_next = 2
        FakePopen.stderr_next = "REFUSED: call budget: 0 calls allowed"
        with mock.patch("subprocess.Popen", FakePopen):
            result = self.rerun(s)
        self.assertFalse(result.ran)
        self.assertIn("could not run free", result.said)


# ---------------------------------------------------------------------------
# the courtesy check of harmonization-prep
# ---------------------------------------------------------------------------


class TestTheCourtesyCheck(Case):
    """It runs on a record that is not clean, and only then."""

    def courtesy(self, s: Survey, **options):
        return self.quiet(fresh_checks.courtesy_check, s.survey, s.meta,
                          s.docs, confirm=self.boom, **options)

    def test_clean_records_run_nothing(self):
        s = self.make()
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        result = self.courtesy(s)
        self.assertFalse(result.ran)
        self.assertEqual([], result.lines)
        self.assertEqual((1, 1), (s.runs("data"), s.runs("doc")))

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_record_that_was_never_written_runs_nothing, with three cases.
    # A missing doc record still runs nothing (this test). A missing data
    # record now runs the free data-check alone (the next test), because a
    # missing record is a flag of the rule and prep goes on. The stop of
    # two copies of one dataset waits for the owner, and only a data-check
    # record can show it.
    def test_a_missing_doc_record_runs_nothing(self):
        for data in ({"state": "REVIEW"}, {"state": "OK"}):
            with self.subTest(data=data):
                s = self.make()
                s.record(data=data)
                result = self.courtesy(s)
                self.assertFalse(result.ran)
                self.assertFalse(fresh_checks.needs_courtesy(s.meta))
                self.assertEqual([], result.lines)
                self.assertEqual((1, 0), (s.runs("data"), s.runs("doc")))

    # Added 2026-10-27 (check audit): with no data record, the free
    # data-check runs alone and writes the record that the rule reads. The
    # doc check does not run, and its record stays as it was.
    def test_a_missing_data_record_runs_data_check_alone(self):
        for doc in (None, {"state": "REVIEW"}, {"state": "PROCEED"}):
            with self.subTest(doc=doc):
                s = self.make()
                s.record(doc=doc)
                self.assertTrue(fresh_checks.needs_courtesy(s.meta))
                result = self.courtesy(s)
                self.assertTrue(result.ran)
                self.assertEqual(
                    ["Courtesy check: data-check has no recorded run, so "
                     "prep ran data-check: data-check now OK."],
                    result.lines)
                self.assertEqual((1, int(doc is not None)),
                                 (s.runs("data"), s.runs("doc")))
                self.assertEqual({"data": "OK", "doc": result.before["doc"]},
                                 result.after)
                self.assertEqual(self.panels, [])

    # Added 2026-10-27 (check audit): a data record from before
    # 2026-10-02 has no "stops" field, so the rule cannot see two copies
    # of one dataset in it. A record that is not OK makes data-check run
    # again; an OK record of that shape runs nothing.
    def test_an_old_record_that_is_not_ok_runs_data_check_again(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        s.old_data_record("REVIEW")
        result = self.courtesy(s)
        self.assertTrue(result.ran)
        self.assertEqual(
            ["Courtesy check: the last data-check record is not OK and does "
             "not name its causes, so prep ran data-check: data-check still "
             "REVIEW."], result.lines)
        self.assertEqual((2, 0), (s.runs("data"), s.runs("doc")))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)
        self.assertIn("duplicate file group", " ".join(decision.stops))

    def test_an_old_record_that_is_ok_runs_nothing(self):
        s = self.make()
        s.old_data_record("OK")
        result = self.courtesy(s)
        self.assertFalse(result.ran)
        self.assertEqual((1, 0), (s.runs("data"), s.runs("doc")))

    # Added 2026-10-27 (check audit): a data log that the run cannot read
    # makes data-check run again. When the read works after the run, the
    # rule decides on the new record, and two copies still stop. When the
    # fault lasts, the line says so, and the rule names the log as a flag.
    @contextlib.contextmanager
    def unreadable_data_log(self, fault: dict[str, bool]):
        real = Path.read_text

        def read_text(path: Path, *args, **kwargs) -> str:
            if path.name == "data_log.jsonl" and fault["on"]:
                raise OSError(22, "Invalid argument")
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_text), \
                mock.patch.object(runlog, "sleep"):
            yield

    def test_an_unreadable_data_log_runs_data_check_and_the_rule_decides(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        fault = {"on": True}
        real_rerun = fresh_checks.rerun_data_check

        def rerun(survey, metadata_dir):
            fault["on"] = False  # the file is readable again
            return real_rerun(survey, metadata_dir)

        with self.unreadable_data_log(fault), \
                mock.patch.object(fresh_checks, "rerun_data_check", rerun):
            result = self.courtesy(s)
            decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertTrue(result.ran)
        self.assertEqual(
            ["Courtesy check: the run could not read the data-check record, "
             "so prep ran data-check: data-check unknown -> REVIEW."],
            result.lines)
        self.assertEqual((2, 1), (s.runs("data"), s.runs("doc")))
        self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)

    def test_a_lasting_read_fault_runs_data_check_and_is_a_flag(self):
        s = self.make()
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        with self.unreadable_data_log({"on": True}):
            result = self.courtesy(s)
            decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertTrue(result.ran)
        self.assertEqual(
            ["Courtesy check: the run could not read the data-check record, "
             "so prep ran data-check: data-check still unknown."],
            result.lines)
        self.assertEqual(2, s.runs("data"))
        self.assertEqual(readiness_rule.READY, decision.verdict)
        self.assertEqual([], decision.stops)
        self.assertTrue(any("data_log.jsonl" in flag
                            for flag in decision.flags), decision.flags)

    # Added 2026-10-27 (check audit): a change of the waivers after the last
    # doc check is a flag of the rule. The courtesy check runs only on a
    # record that is not clean (the owner, 2026-10-02: "only if
    # BLOCKED/Review"), so the clean records run nothing here.
    def test_a_change_of_the_waivers_runs_nothing_and_is_a_flag(self):
        s = self.make()
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        (s.doc / "notes.pdf").write_bytes(b"%PDF-1.4 invented")
        import hashlib  # noqa: PLC0415

        digest = hashlib.sha256((s.doc / "notes.pdf").read_bytes()).hexdigest()
        (s.meta / "waivers.json").write_text(json.dumps({"waivers": [{
            "target": "Doc/notes.pdf", "sha256": digest,
            "reason": "invented", "recorded_on": "2026-10-27 10:00 UTC"}]}))
        result = self.courtesy(s)
        self.assertFalse(result.ran)
        self.assertEqual((1, 1), (s.runs("data"), s.runs("doc")))
        readiness = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual("ready", readiness.verdict, readiness.stops)
        self.assertTrue(readiness.rerun_doc)
        self.assertTrue(any("the waivers changed" in flag
                            for flag in readiness.flags), readiness.flags)

    def test_a_review_whose_cause_is_gone_clears(self):
        s = self.make()
        s.record(data={"state": "REVIEW",
                       "stops": {"duplicate_file_groups": 1}},
                 doc={"state": "REVIEW", "why": ["1 file(s) need a person"]})
        result = self.courtesy(s)
        self.assertTrue(result.ran)
        self.assertEqual({"data": "OK", "doc": "PROCEED"}, result.after)
        self.assertEqual(1, len(result.lines))
        self.assertIn("prep ran the checks again: data-check REVIEW -> OK; "
                      "the doc check REVIEW -> PROCEED.", result.lines[0])
        self.assertEqual("ready", readiness_rule.decide_readiness(
            s.meta, s.survey).verdict)

    def test_a_cause_that_is_still_there_still_stops(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        s.record(data={"state": "REVIEW"}, doc={"state": "PROCEED"})
        result = self.courtesy(s)
        self.assertTrue(result.ran)
        self.assertEqual("REVIEW", result.after["data"])
        self.assertIn("data-check still REVIEW", result.lines[0])
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertFalse(decision.ready)
        self.assertIn("duplicate file group", " ".join(decision.reasons))

    # CHANGED (2026-10-27, check audit): the doc check could not run
    # because live_config.yaml was missing. The rerun now builds that file
    # (the owner: "checks flag, never block"), so the test names a Doc
    # folder that is not there, a cause that is still real. The one line
    # and the old record are asserted as before.
    def test_a_doc_check_that_cannot_run_says_so_in_one_line(self):
        s = self.make()
        s.record(data={"state": "OK"},
                 doc={"state": "BLOCKED", "why": ["readme missing"]})
        result = self.courtesy(s, doc_dir=s.master / "no such Doc")
        self.assertTrue(result.ran)
        self.assertEqual(2, len(result.lines))
        self.assertIn("the doc check stays BLOCKED", result.lines[0])
        self.assertIn("no Doc folder was found", result.lines[1])
        self.assertIn("Prep decides on the old doc check record",
                      result.lines[1])
        self.assertEqual("BLOCKED", s.state("doc"))

    # Added 2026-10-27 (check audit): with no live_config.yaml, the
    # courtesy check runs the doc check again from the classifier defaults.
    # The cause of the old BLOCKED record is gone, so the record clears.
    def test_a_missing_live_config_no_longer_stops_the_courtesy_check(self):
        s = self.make()
        (s.docs / "live_config.yaml").unlink()
        s.record(data={"state": "OK"},
                 doc={"state": "BLOCKED", "why": ["readme missing"]})
        result = self.courtesy(s)
        self.assertTrue(result.ran)
        self.assertEqual(1, len(result.lines), result.lines)
        self.assertIn("the doc check BLOCKED -> PROCEED", result.lines[0])
        self.assertEqual("PROCEED", s.state("doc"))

    def test_a_not_run_doc_state_is_not_clean(self):
        s = self.make()
        s.record(data={"state": "OK"}, doc={"state": "NOT RUN"})
        self.assertTrue(fresh_checks.needs_courtesy(s.meta))
        s2 = self.make()
        s2.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        self.assertFalse(fresh_checks.needs_courtesy(s2.meta))


class TestThePrepGate(Case):
    """harmonization-prep runs the courtesy check at its gate."""

    def prep(self, s: Survey, *extra: str) -> tuple[int, str]:
        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=None), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=lambda prompt: ""), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(s.survey), "--no-profile", "--no-labels",
                              "--no-classify", "--no-assemble",
                              "--no-chat", "--no-install",
                              "--no-short-paths", *extra])
        return code, output.getvalue()

    def test_a_review_whose_cause_is_gone_lets_prep_run(self):
        s = self.make()
        s.record(data={"state": "REVIEW",
                       "stops": {"duplicate_file_groups": 1}},
                 doc={"state": "PROCEED"})
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertIn("Courtesy check: a recorded state was not clean, so "
                      "prep ran the checks again: data-check REVIEW -> OK",
                      screen)
        self.assertNotIn("not run:", screen)
        self.assertEqual(2, s.runs("data"))

    def test_a_clean_record_runs_no_check(self):
        s = self.make()
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertNotIn("Courtesy check", screen)
        self.assertEqual((1, 1), (s.runs("data"), s.runs("doc")))

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_missing_record_still_says_run_readiness_first, and prep
    # stopped with "Run harmonization-readiness". A missing doc record is a
    # flag now: the courtesy check runs nothing, and prep goes on. The
    # owner: "checks flag, never block". The data record here has its
    # "stops" field, so it answers the rule, and data-check does not run.
    def test_a_missing_doc_record_runs_nothing_and_prep_goes_on(self):
        s = self.make()
        s.record(data={"state": "REVIEW"})
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertNotIn("Courtesy check", screen)
        self.assertNotIn("not run:", screen)
        self.assertEqual(1, s.runs("data"))
        self.assertEqual(0, s.runs("doc"))

    # Added 2026-10-27 (check audit): with no data record, prep runs the
    # free data-check, and the rule decides on its record. Two copies of
    # one dataset in Data/Stata still stop prep (this stop waits for the
    # owner). One .dta goes on, and the open items are flags.
    def test_a_duplicate_with_no_data_record_still_stops_prep(self):
        for doc in (None, {"state": "PROCEED"}):
            with self.subTest(doc=doc):
                s = self.make()
                shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
                s.record(doc=doc)
                code, screen = self.prep(s)
                self.assertEqual(1, code, screen)
                self.assertIn("Courtesy check: data-check has no recorded "
                              "run, so prep ran data-check: data-check now "
                              "REVIEW.", screen)
                self.assertIn("not run: data-check's last recorded run was "
                              "REVIEW", screen)
                self.assertIn("duplicate file group", screen)
                self.assertEqual(1, s.runs("data"))

    def test_one_dta_with_no_data_record_goes_on_with_the_flags(self):
        s = self.make()
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertIn("Courtesy check: data-check has no recorded run, so "
                      "prep ran data-check: data-check now OK.", screen)
        self.assertNotIn("not run:", screen)
        self.assertEqual((1, 0), (s.runs("data"), s.runs("doc")))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.READY, decision.verdict)
        self.assertEqual([], decision.stops)
        self.assertTrue(any("the documents are not classified" in flag
                            for flag in decision.flags), decision.flags)

    def test_an_old_data_record_with_a_duplicate_still_stops_prep(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        s.old_data_record("REVIEW")
        code, screen = self.prep(s)
        self.assertEqual(1, code, screen)
        self.assertIn("does not name its causes, so prep ran data-check",
                      screen)
        self.assertIn("duplicate file group", screen)

    def test_an_old_data_record_with_one_dta_lets_prep_run(self):
        s = self.make()
        s.old_data_record("REVIEW")
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertIn("data-check REVIEW -> OK", screen)
        self.assertEqual(2, s.runs("data"))

    # Added 2026-10-27 (check audit): a survey with no
    # harmonization-readiness folder. Prep makes no such folder for a
    # clean result (the owner, 2026-09-19: "it should just be in
    # harmonization-prep in Work"). data-check runs in a temporary folder,
    # and only two copies of one dataset make the record that stops prep.
    def no_readiness_folder(self, s: Survey) -> Path:
        folder = s.meta.parent
        shutil.rmtree(folder)
        return folder

    def test_no_readiness_folder_and_one_dta_goes_on_and_makes_no_folder(self):
        s = self.make()
        folder = self.no_readiness_folder(s)
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertIn("Courtesy check: data-check has no recorded run, so "
                      "prep ran data-check: data-check says OK and found no "
                      "second copy of one dataset.", " ".join(screen.split()))
        self.assertNotIn("not run:", screen)
        self.assertFalse(folder.exists())

    def test_no_readiness_folder_and_two_copies_still_stops_prep(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        self.no_readiness_folder(s)
        code, screen = self.prep(s)
        self.assertEqual(1, code, screen)
        self.assertIn("so prep ran data-check: data-check now REVIEW.",
                      screen)
        self.assertIn("duplicate file group", screen)
        self.assertEqual(1, s.runs("data"))

    def test_no_readiness_folder_and_no_dta_runs_nothing(self):
        s = self.make()
        (s.stata / "hh.dta").unlink()
        folder = self.no_readiness_folder(s)
        code, screen = self.prep(s)
        self.assertEqual(1, code, screen)
        self.assertNotIn("Courtesy check", screen)
        self.assertFalse(folder.exists())

    # Added 2026-10-27 (check audit): when data-check fails again, the
    # missing record is a flag, and prep goes on. The audit: "if that also
    # fails, flag it and go on".
    def test_a_data_check_that_fails_again_is_a_flag(self):
        s = self.make()
        with mock.patch.object(fresh_checks, "DATA_CHECK",
                               self.tmp / "no such data_check.py"):
            code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertIn("so prep ran data-check: data-check failed (exit 2) "
                      "and wrote no record.", screen)
        self.assertEqual(0, s.runs("data"))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.READY, decision.verdict)
        self.assertIn("data-check's last recorded run was never run, not "
                      "clean", decision.flags)

    def test_a_cause_that_is_still_there_still_stops_prep(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        s.record(data={"state": "REVIEW"}, doc={"state": "PROCEED"})
        code, screen = self.prep(s)
        self.assertEqual(1, code)
        self.assertIn("Courtesy check", screen)
        self.assertIn("not run: data-check's last recorded run was REVIEW",
                      screen)

    def test_force_still_overrides_after_the_courtesy_check(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        s.record(data={"state": "REVIEW"}, doc={"state": "PROCEED"})
        code, screen = self.prep(s, "--force")
        self.assertEqual(0, code, screen)
        self.assertIn("Courtesy check", screen)
        self.assertIn("--force given, proceeding anyway", screen)

    def test_a_survey_with_no_questionnaire_clears_prep(self):
        s = self.make()
        self.assertEqual([], list((s.doc / "Questionnaires").iterdir()))
        s.record(data={"state": "REVIEW"}, doc={"state": "REVIEW"})
        code, screen = self.prep(s)
        self.assertEqual(0, code, screen)
        self.assertIn("the doc check REVIEW -> PROCEED", screen)

    # Added 2026-10-28 (the stop for two copies): when data-check fails
    # again and writes no record, two copies of one dataset still stop
    # prep. The courtesy check counts them in its own process. One .dta
    # still goes on with the flag (test_a_data_check_that_fails_again_is_a_flag).
    def failing_data_check(self):
        return mock.patch.object(fresh_checks, "DATA_CHECK",
                                 self.tmp / "no such data_check.py")

    def test_two_copies_still_stop_prep_when_data_check_fails_again(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        with self.failing_data_check():
            code, screen = self.prep(s)
        flat = " ".join(screen.split())
        self.assertEqual(1, code, screen)
        self.assertIn("so prep ran data-check: data-check failed (exit 2) and "
                      "wrote no record.", flat)
        self.assertIn("A copy count in this run found 1 duplicate "
                      "file group(s) in the data folders, so prep stops until "
                      "you decide.", flat)
        self.assertIn("not run:", screen)
        self.assertIn("duplicate file group", screen)
        self.assertEqual(0, s.runs("data"))

    def test_no_readiness_folder_two_copies_and_a_failing_record_still_stop(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        shutil.rmtree(s.meta.parent)
        with self.failing_data_check():
            code, screen = self.prep(s)
        flat = " ".join(screen.split())
        self.assertEqual(1, code, screen)
        self.assertIn("data-check failed (exit 2) and wrote no record.", flat)
        self.assertIn("so prep stops until you decide.", flat)
        self.assertIn("duplicate file group", screen)

    def test_force_still_passes_the_held_stop(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        with self.failing_data_check():
            code, screen = self.prep(s, "--force")
        self.assertEqual(0, code, screen)
        self.assertIn("--force given, proceeding anyway", screen)

    # Added 2026-10-28 (copy count limit): the tests above run on the long
    # screen, because conftest.py sets GLD_SCREEN=long. This test runs the
    # held stop on the default vertical screen. The courtesy line and the
    # stop show in the READINESS block. The other direction: one .dta gives
    # no copy count line, and prep goes on.
    def test_the_held_stop_on_the_vertical_screen(self):
        for copies in (True, False):
            with self.subTest(copies=copies):
                s = self.make()
                if copies:
                    shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
                # The held stop belongs to the readiness gate of the old
                # order, so this test runs that order (--no-stages).
                with mock.patch.dict(os.environ, {"GLD_SCREEN": ""}), \
                        self.failing_data_check():
                    code, screen = self.prep(s, "--no-stages")
                flat = " ".join(screen.split())
                block = " ".join(screen.split("READINESS", 1)[-1].split())
                self.assertIn("READINESS", screen)
                self.assertNotIn("--force given", screen)
                self.assertIn("data-check has no recorded run, so prep ran "
                              "data-check: data-check failed (exit 2) and "
                              "wrote no record.", block)
                if copies:
                    self.assertEqual(1, code, screen)
                    self.assertIn("A copy count in this run found 1 "
                                  "duplicate file group(s) in the data "
                                  "folders, so prep stops until you decide.",
                                  block)
                    self.assertIn("A copy count found 1 duplicate file "
                                  "group(s) in the data folders after a "
                                  "data-check run that left no record that "
                                  "this rule can read", block)
                    self.assertIn("NOT READY for harmonization-prep", block)
                else:
                    self.assertEqual(0, code, screen)
                    self.assertNotIn("copy count", flat)
                    self.assertTrue(block.startswith("READY"), block)
                    self.assertNotIn("NOT READY for harmonization-prep", flat)


class TestTheHeldCopies(Case):
    """Added 2026-10-28 (the stop for two copies). The courtesy check holds
    the counts of two copies of one dataset when data-check left no record
    that the rule can read: a crash, a timeout or an unreadable log. Each
    rule is tested in both directions."""

    def courtesy(self, s: Survey, **options):
        return self.quiet(fresh_checks.courtesy_check, s.survey, s.meta,
                          s.docs, confirm=self.boom, **options)

    def two_copies(self) -> Survey:
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        return s

    def test_a_timeout_with_two_copies_stops(self):
        # The mocked timeout returns at once, so the copy count gets the
        # whole time of data-check. TestTheCopyCountLimit tests a timeout
        # that used the whole time (added 2026-10-28, copy count limit).
        for copies in (True, False):
            with self.subTest(copies=copies):
                s = self.two_copies() if copies else self.make()
                with mock.patch.object(fresh_checks, "rerun_data_check",
                                       return_value=(-1, None)):
                    result = self.courtesy(s)
                decision = readiness_rule.decide_readiness(s.meta, s.survey)
                self.assertIn("data-check failed (exit -1) and wrote no "
                              "record", result.lines[0])
                if copies:
                    self.assertEqual({"duplicate_file_groups": 1}, result.copies)
                    self.assertEqual(2, len(result.lines), result.lines)
                    self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)
                    self.assertEqual(
                        ["a copy count found 1 duplicate file group(s) in the "
                         "data folders after a data-check run that left no "
                         "record that this rule can read"], decision.stops)
                    self.assertIn(readiness_rule.STEP_BY_STOP[
                        "duplicate_file_groups"], decision.next_steps)
                else:
                    self.assertEqual({}, result.copies)
                    self.assertEqual(1, len(result.lines), result.lines)
                    self.assertEqual(readiness_rule.READY, decision.verdict)
                    self.assertEqual([], decision.stops)

    def test_a_lasting_read_fault_with_two_copies_stops(self):
        s = self.two_copies()
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        real = Path.read_text

        def read_text(path: Path, *args, **kwargs) -> str:
            if path.name == "data_log.jsonl":
                raise OSError(22, "Invalid argument")
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_text), \
                mock.patch.object(runlog, "sleep"):
            result = self.courtesy(s)
            decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(2, len(result.lines), result.lines)
        self.assertIn("so prep stops until you decide.", result.lines[1])
        self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)
        self.assertIn("duplicate file group", " ".join(decision.stops))
        # The flag of the unreadable log stays too.
        self.assertTrue(any("data_log.jsonl" in flag
                            for flag in decision.flags), decision.flags)

    def test_an_old_record_and_a_failed_rerun_with_two_copies_stop(self):
        # Both records are not clean, so both checks run again. The old
        # data record has no "stops" field and stays when data-check fails.
        for doc in ({"state": "PROCEED"}, {"state": "REVIEW"}):
            with self.subTest(doc=doc):
                s = self.two_copies()
                s.old_data_record("REVIEW")
                s.record(doc=doc)
                with mock.patch.object(fresh_checks, "DATA_CHECK",
                                       self.tmp / "no such data_check.py"):
                    result = self.courtesy(s)
                decision = readiness_rule.decide_readiness(s.meta, s.survey)
                self.assertEqual(1, s.runs("data"))
                self.assertEqual({"duplicate_file_groups": 1}, result.copies)
                self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)

    def test_a_working_rerun_holds_nothing(self):
        # The other direction: data-check writes its record, and the rule
        # reads the stop from the record, not from the held counts.
        s = self.two_copies()
        result = self.courtesy(s)
        self.assertEqual({}, result.copies)
        self.assertEqual({}, readiness_rule.found_copies(s.meta))
        self.assertEqual(1, s.runs("data"))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)
        self.assertNotIn("after a data-check run that left no record",
                         " ".join(decision.stops))

    def test_a_record_that_answers_wins_over_held_counts(self):
        s = self.make()
        readiness_rule.hold_found_copies(s.meta, {"duplicate_file_groups": 2})
        self.addCleanup(readiness_rule.drop_found_copies, s.meta)
        self.assertEqual(readiness_rule.NEEDS_HUMAN, readiness_rule.decide_readiness(
            s.meta, s.survey).verdict)
        s.record(data={"state": "OK"}, doc={"state": "PROCEED"})
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.READY, decision.verdict, decision.stops)
        # A new courtesy check starts with no held counts.
        readiness_rule.hold_found_copies(s.meta, {"duplicate_file_groups": 2})
        self.courtesy(s)
        self.assertEqual({}, readiness_rule.found_copies(s.meta))

    def test_only_the_counts_of_two_copies_are_held(self):
        # A data disagreement clears only on a person's decision in
        # data-check, so it is never held: it gives no stop here.
        s = self.make()
        self.addCleanup(readiness_rule.drop_found_copies, s.meta)
        readiness_rule.hold_found_copies(s.meta, {"names_disagreed": 2,
                                                  "possible_variant_groups": 0})
        self.assertEqual({}, readiness_rule.found_copies(s.meta))
        readiness_rule.hold_found_copies(s.meta, {"possible_variant_groups": 1,
                                                  "names_disagreed": 3})
        self.assertEqual({"possible_variant_groups": 1},
                         readiness_rule.found_copies(s.meta))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)
        self.assertNotIn("disagreed", " ".join(decision.stops))

    def test_no_readiness_folder_and_a_crash_of_the_whole_check(self):
        # With no readiness folder, data-check first runs in this process.
        # When that run crashes, the two counts alone still find the copy.
        for copies in (True, False):
            with self.subTest(copies=copies):
                s = self.two_copies() if copies else self.make()
                shutil.rmtree(s.meta.parent)
                with mock.patch.object(fresh_checks, "_data_check_here",
                                       return_value=(None, {}, "ValueError")):
                    result = self.courtesy(s)
                decision = readiness_rule.decide_readiness(s.meta, s.survey)
                self.assertIn("data-check could not run (ValueError) and wrote "
                              "no record.", result.lines[0])
                self.assertFalse(s.meta.exists())
                if copies:
                    self.assertEqual({"duplicate_file_groups": 1}, result.copies)
                    self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)
                else:
                    self.assertEqual({}, result.copies)
                    self.assertEqual(1, len(result.lines))
                    self.assertEqual(readiness_rule.READY, decision.verdict)

    def test_a_count_that_cannot_run_holds_nothing_and_stays_a_flag(self):
        s = self.two_copies()
        with mock.patch.object(fresh_checks, "rerun_data_check",
                               return_value=(-2, None)), \
                mock.patch.object(fresh_checks, "_copies_here",
                                  return_value=({}, "OSError")):
            result = self.courtesy(s)
        self.assertEqual({}, result.copies)
        self.assertEqual(1, len(result.lines))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.READY, decision.verdict)


class FakeClock:
    """A clock that moves only when a test moves it."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def after(self, seconds: float, answer):
        """A side effect that moves the clock, then gives ``answer``."""
        def run(*_args, **_kwargs):
            self.now += seconds
            return answer
        return run


class TestTheCopyCountLimit(Case):
    """Added 2026-10-28 (copy count limit). The copy count of the courtesy
    check gets the time that data-check left of DATA_TIMEOUT_SECONDS. When
    the time ends, the count gives no stop, and one courtesy line says
    that it did not finish. Each rule is tested in both directions."""

    LATE = ("Courtesy check: the copy count did not finish in the 15 minutes "
            "that prep gives data-check, so prep cannot tell if a dataset has "
            "two copies. The flag of the data-check record stays.")

    def setUp(self) -> None:
        super().setUp()
        self.clock = FakeClock()
        patch = mock.patch.object(fresh_checks, "_clock", self.clock)
        patch.start()
        self.addCleanup(patch.stop)

    def courtesy(self, s: Survey, **options):
        return self.quiet(fresh_checks.courtesy_check, s.survey, s.meta,
                          s.docs, confirm=self.boom, **options)

    def two_copies(self) -> Survey:
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        return s

    def assert_flag_only(self, s: Survey, result) -> None:
        self.assertEqual({}, result.copies)
        self.assertEqual({}, readiness_rule.found_copies(s.meta))
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.READY, decision.verdict)
        self.assertEqual([], decision.stops)

    def test_a_timeout_that_used_the_whole_time_starts_no_count(self):
        s = self.two_copies()
        timeout = self.clock.after(fresh_checks.DATA_TIMEOUT_SECONDS,
                                   (-1, None))
        with mock.patch.object(fresh_checks, "rerun_data_check",
                               side_effect=timeout), \
                mock.patch.object(fresh_checks.subprocess, "run",
                                  side_effect=AssertionError("a child ran")) as child:
            result = self.courtesy(s)
        child.assert_not_called()
        self.assertEqual(2, len(result.lines), result.lines)
        self.assertIn("data-check failed (exit -1) and wrote no record",
                      result.lines[0])
        self.assertEqual(self.LATE, result.lines[1])
        self.assert_flag_only(s, result)

    def test_the_time_that_data_check_left_lets_the_count_find_two_copies(self):
        # The other direction: data-check used 600 of its 900 seconds, so
        # the count gets the other 300, finds the copy and stops prep.
        s = self.two_copies()
        crash = self.clock.after(600, (2, None))
        real = subprocess.run
        with mock.patch.object(fresh_checks, "rerun_data_check",
                               side_effect=crash), \
                mock.patch.object(fresh_checks.subprocess, "run",
                                  side_effect=real) as child:
            result = self.courtesy(s)
        self.assertEqual(1, child.call_count)
        self.assertEqual(300, child.call_args.kwargs["timeout"])
        self.assertEqual({"duplicate_file_groups": 1}, result.copies)
        self.assertNotIn(self.LATE, result.lines)
        decision = readiness_rule.decide_readiness(s.meta, s.survey)
        self.assertEqual(readiness_rule.NEEDS_HUMAN, decision.verdict)

    def test_one_dta_and_time_left_adds_no_line(self):
        s = self.make()
        with mock.patch.object(fresh_checks, "rerun_data_check",
                               side_effect=self.clock.after(5, (2, None))):
            result = self.courtesy(s)
        self.assertEqual(1, len(result.lines), result.lines)
        self.assert_flag_only(s, result)

    def test_a_count_that_runs_past_the_limit_is_stopped(self):
        # A copy count that does not end: the child stops at the limit,
        # and the line says so. The real clock runs here.
        s = self.two_copies()
        slow = self.tmp / "slow_count.py"
        slow.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
        with mock.patch.object(fresh_checks, "_clock", time.monotonic), \
                mock.patch.object(fresh_checks, "DATA_TIMEOUT_SECONDS", 2), \
                mock.patch.object(fresh_checks, "COPY_COUNT_SCRIPT", slow), \
                mock.patch.object(fresh_checks, "rerun_data_check",
                                  return_value=(-1, None)):
            started = time.monotonic()
            result = self.courtesy(s)
            spent = time.monotonic() - started
        self.assertLess(spent, 30)
        self.assertEqual(
            "Courtesy check: the copy count did not finish in the 2 seconds "
            "that prep gives data-check, so prep cannot tell if a dataset has "
            "two copies. The flag of the data-check record stays.",
            result.lines[-1])
        self.assert_flag_only(s, result)

    def test_the_doc_check_does_not_use_the_time_of_the_count(self):
        # Both records are not clean, so the doc check runs after
        # data-check. Its time does not count against the copy count.
        s = self.two_copies()
        s.old_data_record("REVIEW")
        s.record(doc={"state": "REVIEW"})
        doc = fresh_checks.DocRerun(False, None, "The doc check could not run "
                                    "again. The old doc check record stands.")
        with mock.patch.object(fresh_checks, "rerun_data_check",
                               side_effect=self.clock.after(10, (2, "REVIEW"))), \
                mock.patch.object(fresh_checks, "rerun_doc_check",
                                  side_effect=self.clock.after(3600, doc)):
            result = self.courtesy(s)
        self.assertEqual({"duplicate_file_groups": 1}, result.copies)
        self.assertNotIn(self.LATE, result.lines)

    def test_no_readiness_folder_and_a_crash_after_the_whole_time(self):
        for minutes, copies in ((15, True), (5, True), (15, False)):
            with self.subTest(minutes=minutes, copies=copies):
                s = self.two_copies() if copies else self.make()
                shutil.rmtree(s.meta.parent)
                crash = self.clock.after(minutes * 60, (None, {}, "MemoryError"))
                with mock.patch.object(fresh_checks, "_data_check_here",
                                       side_effect=crash):
                    result = self.courtesy(s)
                self.assertIn("data-check could not run (MemoryError) and "
                              "wrote no record.", result.lines[0])
                self.assertFalse(s.meta.exists())
                if minutes == 15:
                    self.assertEqual([result.lines[0], self.LATE], result.lines)
                    self.assert_flag_only(s, result)
                else:
                    self.assertEqual({"duplicate_file_groups": 1}, result.copies)
                    self.assertEqual(readiness_rule.NEEDS_HUMAN,
                                     readiness_rule.decide_readiness(
                                         s.meta, s.survey).verdict)

    def test_a_count_that_fails_in_another_way_holds_nothing_and_adds_no_line(self):
        # A fault of the count is a flag, as before: no stop and no line.
        for answer in (ValueError("an invented fault"),
                       subprocess.CompletedProcess([], 0, stdout="no json here"),
                       subprocess.CompletedProcess([], 2, stdout="")):
            with self.subTest(answer=repr(answer)):
                s = self.two_copies()
                run = ({"side_effect": answer} if isinstance(answer, Exception)
                       else {"return_value": answer})
                with mock.patch.object(fresh_checks, "rerun_data_check",
                                       return_value=(-2, None)), \
                        mock.patch.object(fresh_checks.subprocess, "run", **run):
                    result = self.courtesy(s)
                self.assertEqual(1, len(result.lines), result.lines)
                self.assert_flag_only(s, result)

    def test_the_limit_words(self):
        for seconds, words in ((900, "15 minutes"), (60, "1 minute"),
                               (90, "90 seconds"), (1, "1 second")):
            with self.subTest(seconds=seconds), \
                    mock.patch.object(fresh_checks, "DATA_TIMEOUT_SECONDS",
                                      seconds):
                self.assertEqual(words, fresh_checks._limit_words())


# ---------------------------------------------------------------------------
# harmonization-readiness: the reruns after an agent
# ---------------------------------------------------------------------------


class TestTheReadinessReruns(Case):
    """run_readiness.main with a scripted agent in place of the model.

    The agent is a function that calls the real gated tools of
    SurveyTools, so the change records are the real ones. Every other
    child (data-check, the doc check) runs for real.
    """

    def run_main(self, s: Survey, agents: list, answers: list[str],
                 extra: tuple[str, ...] = (),
                 doc_review=None) -> tuple[int, str]:
        real_run = subprocess.run
        agent_calls = []

        def fake_run(command, *args, **kwargs):
            if any(str(part).endswith("readiness_chat.py")
                   for part in command):
                agent = agents.pop(0)
                agent_calls.append(command)
                with contextlib.redirect_stdout(io.StringIO()):
                    agent(s)
                return subprocess.CompletedProcess(command, 0)
            if doc_review is not None and any(
                    str(part).endswith("run_full.py") for part in command):
                with contextlib.redirect_stdout(io.StringIO()):
                    doc_review(s)
                return subprocess.CompletedProcess(command, 0)
            return real_run(command, *args, **kwargs)

        asked = list(answers)
        output = io.StringIO()
        # main() runs once per process in real use; the board is module
        # state, so each run here starts with an empty board.
        run_readiness._BOARD.clear()
        argv = ["harmonization-readiness", str(s.survey), "--no-convert",
                "--no-install", "--sign-in", "desktop", *extra]
        with mock.patch.dict(os.environ, {"WB_TEAM_NAME": "invented-team"}), \
                mock.patch.object(sys, "argv", argv), \
                mock.patch.object(run_readiness.subprocess, "run", fake_run), \
                mock.patch.object(run_readiness.ui, "ask",
                                  side_effect=lambda prompt: asked.pop(0)), \
                contextlib.redirect_stdout(output):
            try:
                run_readiness.main()
                code = 0
            except SystemExit as stop:
                code = int(stop.code or 0)
        self.agent_calls = agent_calls
        return code, output.getvalue()

    @staticmethod
    def move_a_copy(s: Survey) -> None:
        (s.master / "Data" / "Archive").mkdir(exist_ok=True)
        s.tools().move_file(f"{MASTER}/Data/Stata/hh copy.dta",
                            f"{MASTER}/Data/Archive",
                            confirm=lambda _: "yes")

    @staticmethod
    def change_nothing(s: Survey) -> None:
        s.tools().list_files(".")

    def test_a_data_agent_change_reruns_both_checks(self):
        s = self.make()
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        code, screen = self.run_main(
            s, [self.move_a_copy, self.change_nothing], ["yes"],
            ("--no-docs",))
        self.assertEqual(0, code, screen)
        self.assertIn("The agent made 1 change(s) (1 moved). data-check and "
                      "the doc check run again.", screen)
        self.assertIn("data-check (after the agent)", screen)
        # data-check ran twice: the first run (REVIEW, the copy) and the
        # run after the agent (OK).
        states = [e.get("state") for e in runlog.History(s.meta, "data").runs()]
        self.assertEqual(["REVIEW", "OK"], states)
        # The doc check ran again from the cache, free: Doc holds no
        # unfiled document, so it is PROCEED with no model call.
        self.assertIn("The doc check ran again (free from the answer "
                      "cache): PROCEED.", screen)
        self.assertEqual(["PROCEED"],
                         [e.get("state")
                          for e in runlog.History(s.meta, "doc").runs()])
        self.assertIn("next: harmonization-prep", screen)
        # The final chat changed nothing.
        self.assertIn("The chat changed nothing, so no check runs again.",
                      screen)

    def test_a_data_agent_with_no_change_reruns_nothing(self):
        s = self.make()
        code, screen = self.run_main(
            s, [self.change_nothing, self.change_nothing], ["yes"],
            ("--no-docs",))
        self.assertEqual(0, code, screen)
        self.assertIn("The agent changed nothing, so no check runs again.",
                      screen)
        self.assertNotIn("data-check (after the agent)", screen)
        self.assertNotIn("doc check (after the agent)", screen)
        self.assertEqual(1, s.runs("data"))
        self.assertEqual(0, s.runs("doc"))

    def test_a_final_chat_change_reruns_both_and_prints_the_verdict(self):
        s = self.make()
        s.record(doc={"state": "PROCEED"})
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        code, screen = self.run_main(
            s, [self.change_nothing, self.move_a_copy], ["yes"],
            ("--no-docs",))
        self.assertEqual(0, code, screen)
        before, after = screen.split("=== readiness chat ===", 1)
        self.assertIn("Not ready for harmonization-prep", before)
        self.assertIn("The chat made 1 change(s) (1 moved).", after)
        self.assertIn("data-check (after the chat)", after)
        self.assertIn("The doc check ran again", after)
        self.assertIn("next: harmonization-prep", after)
        states = [e.get("state") for e in runlog.History(s.meta, "data").runs()]
        self.assertEqual(["REVIEW", "OK"], states)

    def test_a_doc_check_agent_change_reruns_data_check(self):
        # doc-review runs as a child, and its agent runs inside it. The
        # stand-in child does what the agent and doc-review would record:
        # the agent moves a file (a change record of the agent), and
        # doc-review records its state after the agent.
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / "new report.pdf")
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")

        def doc_review(survey: Survey) -> None:
            self.move_a_copy(survey)
            survey.record(doc={"state": "PROCEED"})

        # no to the data agent, yes to the billable doc-review.
        code, screen = self.run_main(s, [self.change_nothing], ["no", "yes"],
                                     doc_review=doc_review)
        self.assertEqual(0, code, screen)
        self.assertIn("The doc-check agent made 1 change(s) (1 moved). "
                      "doc-review read the documents again after the "
                      "agent, and data-check runs again.", screen)
        self.assertIn("data-check (after the doc-check agent)", screen)
        self.assertEqual(["REVIEW", "OK"],
                         [e.get("state")
                          for e in runlog.History(s.meta, "data").runs()])
        self.assertNotIn("doc check (after the agent)", screen)

    def test_a_doc_review_with_no_agent_change_reruns_nothing(self):
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / "new report.pdf")

        def doc_review(survey: Survey) -> None:
            survey.record(doc={"state": "PROCEED"})

        code, screen = self.run_main(s, [self.change_nothing], ["no", "yes"],
                                     doc_review=doc_review)
        self.assertEqual(0, code, screen)
        self.assertNotIn("The doc-check agent made", screen)
        self.assertNotIn("data-check (after the doc-check agent)", screen)
        self.assertEqual(1, s.runs("data"))

    def test_a_declined_doc_review_is_not_asked_again(self):
        s = self.make()
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_annual_report_2024.pdf",
                        s.doc / "new report.pdf")
        shutil.copyfile(s.stata / "hh.dta", s.stata / "hh copy.dta")
        # yes to the agent, no to the billable doc-review.
        code, screen = self.run_main(
            s, [self.move_a_copy, self.change_nothing], ["yes", "no"])
        self.assertEqual(0, code, screen)
        self.assertIn("needs billable model calls for 1 file(s), and the "
                      "billable doc-review was declined this run", screen)
        # The run showed the agent box and the doc-review box, and no
        # cost panel of a doc check re-run.
        self.assertFalse(any("proposes to RE-RUN" in " ".join(panel)
                             for panel in self.panels))
        self.assertEqual(0, s.runs("doc"))


if __name__ == "__main__":
    unittest.main()

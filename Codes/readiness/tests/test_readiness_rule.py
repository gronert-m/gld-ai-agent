#!/usr/bin/env python3
"""Tests for the one readiness rule, readiness_rule.decide_readiness.

The owner, 2026-10-01: "how does the agent know that i am ready to go? That
should be the same mechanism for the harmonization-prep to know im ready for
prep". The chat's assess_readiness, the harmonization-prep gate and the
closing of harmonization-readiness now call one function. These tests prove
both directions: a clean survey passes all three, and each open item stops
all three with the same reasons.

No model, no network and no Stata. data-check runs for real. The doc check
runs in fixture mode with canned answers (--responses), so no model is
called. The survey ZZZ_2025_LFS, its files and its values are invented.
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
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import pandas as pd  # noqa: E402

import readiness_chat as rc  # noqa: E402
import readiness_rule  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import survey_tools  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

SID = "ZZZ_2025_LFS"
README = "Where is this data from - ReadMe.txt"
FIXTURE_DOC = CODES / "docreview" / "fixtures" / "GEO_2024_LFS_V01_M" / "Doc"
CODEBOOK = f"{SID}_Codebook-Main.pdf"
# A value that the data check could quote in a row. It must never reach the
# chat's answer or readiness_assessment.json.
SENTINEL = "7777.25"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1",
       "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9"}
ENV.pop("WB_TEAM_NAME", None)


def answer(name: str, type_code: str, destination: str | None,
           descriptor: str | None, certainty: str = "sure") -> dict:
    """One canned classifier answer. Invented, no model."""
    return {"current_file_name": name, "readability_status": "machine_readable",
            "survey_identifier_determined": True, "survey_identifier": SID,
            "type_code": type_code, "destination": destination,
            "descriptor": descriptor, "certainty": certainty,
            "evidence": [{"decision": "type_code", "location": "page 1",
                          "finding": "invented fixture answer"}]}


NEEDS_A_PERSON = answer("notes.pdf", "unknown", None, None, certainty="review")
QUESTIONNAIRE = answer("hh questionnaire.pdf", "questionnaire",
                       "Questionnaires", "Household")
DUPLICATE = answer("dup.pdf", "codebook", "Technical", "Main")


class Survey:
    """One invented survey with a master folder and a harmonized folder."""

    def __init__(self, base: Path, *, readme: bool = True) -> None:
        self.base = base
        self.survey = base / SID
        self.master = self.survey / f"{SID}_V01_M"
        self.harmonized = self.survey / f"{SID}_V01_A_GLD"
        self.stata = self.master / "Data" / "Stata"
        self.original = self.master / "Data" / "Original"
        self.stata.mkdir(parents=True)
        self.original.mkdir()
        pd.DataFrame({"hhid": [1, 2, 3], "age": [30, 41, 52]}).to_stata(
            self.stata / "hh.dta", write_index=False)
        self.doc = self.master / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        if readme:
            (self.doc / "Technical" / README).write_text(
                "invented provenance note\n", encoding="utf-8")
        shutil.copyfile(FIXTURE_DOC / "GEO_2024_LFS_occupation_codes.pdf",
                        self.doc / "Technical" / CODEBOOK)
        self.meta = (self.harmonized / "Work" / "harmonization-readiness"
                     / "metadata")
        self.meta.mkdir(parents=True)
        self.docs = self.meta.parent / "docreview"
        self.docs.mkdir()
        self.runs = 0

    # -- the two checks, for real ---------------------------------------
    def data_check(self) -> str:
        done = subprocess.run(
            [sys.executable, str(CODES / "datacheck" / "data_check.py"),
             str(self.survey), "--metadata-dir", str(self.meta)],
            capture_output=True, text=True, env=ENV, timeout=300)
        assert done.returncode in (0, 1), done.stderr[-2000:]
        return readiness_rule.last_check_state(self.meta, "data")

    def doc_check(self, responses: dict | None = None) -> str:
        """A fixture doc run with --no-ask: canned answers, no filing."""
        self.runs += 1
        path = self.base / f"responses_{self.runs}.json"
        path.write_text(json.dumps(responses or {}), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, str(CODES / "docreview" / "run_full.py"),
             "--doc-dir", str(self.doc), "--responses", str(path),
             "--out", str(self.docs), "--metadata-dir", str(self.meta),
             "--no-ask", "--run-id", f"T{self.runs}"],
            capture_output=True, text=True, env=ENV, timeout=300)
        assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
        return readiness_rule.last_check_state(self.meta, "doc")

    def put(self, name: str, source: str = "GEO_2024_LFS_annual_report_2024.pdf",
            folder: Path | None = None) -> Path:
        target = (folder or self.doc) / name
        shutil.copyfile(FIXTURE_DOC / source, target)
        return target

    # -- the three callers ----------------------------------------------
    def tools(self) -> SurveyTools:
        return SurveyTools(self.survey, metadata_dir=self.meta,
                           docs_dir=self.docs, doc_dir=self.doc)

    def assess(self) -> dict:
        with contextlib.redirect_stdout(io.StringIO()):
            return json.loads(self.tools().assess_readiness())

    def decide(self) -> readiness_rule.Readiness:
        return readiness_rule.decide_readiness(self.meta, self.survey)

    def prep(self) -> tuple[int, str]:
        """Check the prep gate in a partial run with no model backend."""
        output = io.StringIO()
        with mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value=None), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=lambda prompt: ""), \
                contextlib.redirect_stdout(output):
            code = prep.main([str(self.survey), "--no-profile", "--no-labels",
                              "--no-classify", "--no-assemble",
                              "--no-chat", "--no-install", "--no-short-paths"])
        return code, output.getvalue()

    def waive(self, target: str, reason: str = "a person looked") -> str:
        with contextlib.redirect_stdout(io.StringIO()):
            return self.tools().waive(target, reason, confirm=lambda _: "yes")


def write_records(meta: Path, *, data: dict | None = None,
                  doc: dict | None = None) -> None:
    """Run entries written by hand, in the shape the checks write."""
    if data is not None:
        runlog.RunLog(meta, "data", SID).record(
            "run", check="Data check", **{"stops": {}, "can_begin": True,
                                          **data})
    if doc is not None:
        runlog.RunLog(meta, "doc", SID).record(
            "run", check="Doc check", **{"why": [], "unfiled": 0,
                                         "waived_files": [], **doc})


class Case(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()

    def make(self, **options) -> Survey:
        base = Path(tempfile.mkdtemp(dir=self.tmp))
        return Survey(base, **options)


class TestTheCleanSurveyPasses(Case):
    """Allow: correct work is never stopped."""

    def test_fresh_clean_records_are_ready(self):
        s = self.make()
        self.assertEqual("OK", s.data_check())
        self.assertEqual("PROCEED", s.doc_check())
        data = readiness_rule.last_run(s.meta, "data")
        doc = readiness_rule.last_run(s.meta, "doc")
        self.assertEqual({}, data["stops"])
        self.assertIs(True, data["can_begin"])
        self.assertEqual(0, doc["unfiled"])
        self.assertEqual([], doc["waived_files"])
        self.assertEqual([], doc["why"])
        self.assertEqual("ready", s.decide().verdict)
        self.assertEqual("ready", s.assess()["verdict"])
        code, screen = s.prep()
        self.assertEqual(0, code)
        self.assertNotIn("not run:", screen)
        self.assertNotIn("relying on", screen)
        # A file in an archive folder is read by no check, so it changes
        # nothing.
        for folder in (s.doc / "Archive", s.master / "Data" / "Archive"):
            with self.subTest(folder=folder.relative_to(s.survey)):
                folder.mkdir(exist_ok=True)
                (folder / "old notes.pdf").write_bytes(b"%PDF retired")
                self.assertEqual("ready", s.decide().verdict)

    def test_records_from_before_this_build_keep_their_answer(self):
        # Decision D2 is out: an entry without the new fields is read as it
        # was read before, so no survey stops only because of its age.
        s = self.make()
        runlog.RunLog(s.meta, "data", SID).record(
            "run", check="Data check", state="OK")
        runlog.RunLog(s.meta, "doc", SID).record(
            "run", check="Doc check", state="PROCEED")
        result = s.decide()
        self.assertEqual("ready", result.verdict)
        self.assertEqual([], result.reasons)

    def test_no_questionnaire_never_stops_prep(self):
        # The owner: "sometimes there is no questionnaire then it should
        # rely on codebooks in that case". Doc holds a codebook and the
        # ReadMe, and no questionnaire.
        s = self.make()
        s.data_check()
        self.assertEqual("PROCEED", s.doc_check())
        screen = json.loads((s.docs / "doc_check_screen.json").read_text())
        shown = json.dumps(screen)
        self.assertIn("NONE", shown)
        self.assertNotIn("no questionnaire", screen["reasons"])
        self.assertEqual("ready", s.decide().verdict)

    def test_no_questionnaire_and_no_filed_document_still_proceeds(self):
        s = self.make()
        (s.doc / "Technical" / CODEBOOK).unlink()
        s.data_check()
        self.assertEqual("PROCEED", s.doc_check())
        self.assertEqual("ready", s.decide().verdict)

    def test_a_waived_document_directly_in_doc_is_ready_and_named(self):
        s = self.make()
        s.put("notes.pdf")
        s.data_check()
        self.assertEqual("REVIEW", s.doc_check({"notes.pdf": NEEDS_A_PERSON}))
        self.assertEqual("needs_human", s.decide().verdict)
        self.assertIn("waiver recorded",
                      s.waive(f"{SID}_V01_M/Doc/notes.pdf"))
        # The waiver is newer than the doc check, so the rule says so.
        waiting = s.decide()
        self.assertIn("the waivers changed after the last doc check: "
                      "Doc/notes.pdf", waiting.reasons)
        self.assertIn(readiness_rule.STEP_RERUN_DOC, waiting.next_steps)
        self.assertEqual("PROCEED", s.doc_check({"notes.pdf": NEEDS_A_PERSON}))
        result = s.decide()
        self.assertEqual("ready", result.verdict)
        self.assertEqual(["Doc/notes.pdf"], result.waivers_used)
        self.assertEqual(["Doc/notes.pdf"], s.assess()["waivers_used"])
        code, screen = s.prep()
        self.assertEqual(0, code)
        self.assertIn("readiness clear, relying on 1 waiver(s): "
                      "Doc/notes.pdf.", screen)


class TestTheOwnerCase(Case):
    """Stop: the case that made the chat say ready while prep refused."""

    def test_the_owner_case_gives_the_chat_and_prep_the_same_reasons(self):
        s = self.make()
        (s.original / "extra.csv").write_text(
            f"hhid,wage\n1,{SENTINEL}\n2,{SENTINEL}\n", encoding="utf-8")
        s.put("dup.pdf", "GEO_2024_LFS_occupation_codes.pdf")
        self.assertEqual("REVIEW", s.data_check())
        self.assertEqual("BLOCKED", s.doc_check({"dup.pdf": DUPLICATE}))
        s.waive(f"{SID}_V01_M/Data/Original/extra.csv")
        s.waive(f"{SID}_V01_M/Doc/dup.pdf")
        out = s.assess()
        self.assertEqual("needs_human", out["verdict"])
        unresolved = " | ".join(out["unresolved"])
        self.assertIn("data-check's last recorded run was REVIEW, not clean "
                      "(1 file(s) still need converting)", unresolved)
        self.assertIn("doc-review's last recorded run was BLOCKED, not clean "
                      "(target filename exists)", unresolved)
        # CHANGED (2026-10-15, data waiver): the data waiver was not counted
        # (WHY_DATA, "data-check does not read waivers", decision D1), and
        # prep then ran on this state. The owner, 2026-10-15: "the waived
        # data file is only in Original... and the waived data file goes to
        # Archive". The waiver now moves extra.csv to Data/Original/Archive,
        # so the verdict names it (waivers_used and caveats). The last
        # data-check run still holds the file, so the rule asks for
        # data-check again. Prep's courtesy check runs data-check again, so
        # the same-reasons check below runs after data-check, as the chat's
        # rerun_check does after a data waiver. The doc block still stops
        # the chat and prep with the same reasons.
        not_counted = {item["target"]: item["why"]
                       for item in out["waivers_not_counted"]}
        self.assertNotIn("Data/Original/extra.csv", not_counted)
        self.assertEqual(["Data/Original/Archive/extra.csv"],
                         out["waivers_used"])
        self.assertEqual(1, len(out["caveats"]))
        self.assertIn(readiness_rule.STEP_BY_STOP["conversions_needed"],
                      out["next_steps"])
        self.assertIn(readiness_rule.STEP_RERUN_DATA, out["next_steps"])
        # No row text and no data value reaches the answer or the file.
        report = json.loads((s.meta / "data_check.json").read_text())
        saved = (s.meta / "readiness_assessment.json").read_text()
        self.assertTrue(any((row.get("reasons") or "").strip()
                            for row in report.get("rows", [])))
        for row in report.get("rows", []):
            reason = (row.get("reasons") or "").strip()
            if reason:
                self.assertNotIn(reason, saved)
        self.assertNotIn(SENTINEL, saved)
        # data-check again: the archive keeps extra.csv out, and the doc
        # block stops the chat and prep with the same reasons.
        self.assertEqual("OK", s.data_check())
        out = s.assess()
        self.assertEqual("needs_human", out["verdict"])
        self.assertFalse(any("data-check" in reason
                             for reason in out["unresolved"]))
        code, screen = s.prep()
        self.assertEqual(1, code)
        self.assertIn("not run: " + "; ".join(out["unresolved"]) + ".", screen)
        for step in out["next_steps"]:
            self.assertIn(f"  - {step}", screen)
        self.assertIn(readiness_rule.STEP_BLOCKED, out["next_steps"])
        saved = (s.meta / "readiness_assessment.json").read_text()
        self.assertNotIn(SENTINEL, saved)
        self.assertNotIn(SENTINEL, screen)


class TestEachOpenItemStops(Case):
    """Stop: each open item stops the rule, the chat and prep."""

    def assert_stops(self, s: Survey, verdict: str, words: str) -> None:
        result = s.decide()
        self.assertEqual(verdict, result.verdict, result.reasons)
        self.assertTrue(any(words in reason for reason in result.reasons),
                        result.reasons)
        self.assertEqual(verdict, s.assess()["verdict"])
        code, screen = s.prep()
        self.assertEqual(1, code)
        self.assertIn("not run:", screen)
        self.assertIn(words, screen)

    def test_the_doc_check_never_ran(self):
        s = self.make()
        s.data_check()
        self.assert_stops(s, "not_ready",
                          "doc-review's last recorded run was never run")

    def test_the_data_check_never_ran(self):
        s = self.make()
        write_records(s.meta, doc={"state": "PROCEED"})
        self.assert_stops(s, "not_ready",
                          "data-check's last recorded run was never run")

    # CHANGED (2026-10-02, the courtesy check): the first survey now has
    # no dataset on the disk, so the NOTHING DELIVERED record is true.
    # Before, hh.dta stayed in Data/Stata under the invented record. The
    # owner: "whne harmonization-prep runs, it should do a courtesy data
    # and doc check, only if BLOCKED/Review". prep runs data-check again
    # on a record that is not clean, and data-check then reads the disk.
    # The stop and its words are asserted as before.
    def test_nothing_delivered_or_no_dta(self):
        s = self.make()
        (s.stata / "hh.dta").unlink()
        write_records(s.meta, data={"state": "NOTHING DELIVERED",
                                    "can_begin": False},
                      doc={"state": "PROCEED"})
        self.assert_stops(s, "not_ready", "no .dta in Data/Stata")
        s2 = self.make()
        write_records(s2.meta, data={"state": "OK", "can_begin": False},
                      doc={"state": "PROCEED"})
        self.assert_stops(s2, "not_ready",
                          "data-check's last recorded run found no .dta")

    def test_a_doc_check_that_did_not_run_the_classifier(self):
        s = self.make()
        write_records(s.meta, data={"state": "OK"},
                      doc={"state": "NOT RUN",
                           "why": ["the classifier did not run"]})
        self.assert_stops(s, "not_ready", "NOT RUN, not clean "
                                          "(the classifier did not run)")

    def test_a_revoked_waiver_that_the_doc_run_used(self):
        s = self.make()
        s.put("notes.pdf")
        s.data_check()
        s.waive(f"{SID}_V01_M/Doc/notes.pdf")
        self.assertEqual("PROCEED", s.doc_check({"notes.pdf": NEEDS_A_PERSON}))
        self.assertEqual("ready", s.decide().verdict)
        with contextlib.redirect_stdout(io.StringIO()):
            s.tools().revoke_waiver(f"{SID}_V01_M/Doc/notes.pdf",
                                    confirm=lambda _: "yes")
        self.assert_stops(s, "needs_human",
                          "the waivers changed after the last doc check: "
                          "Doc/notes.pdf")

    def test_a_waived_file_that_changed(self):
        s = self.make()
        notes = s.put("notes.pdf")
        s.data_check()
        s.waive(f"{SID}_V01_M/Doc/notes.pdf")
        s.doc_check({"notes.pdf": NEEDS_A_PERSON})
        with notes.open("ab") as handle:
            handle.write(b"\n% one more line")
        self.assert_stops(s, "needs_human", "the waivers changed")
        self.assertIn({"target": "Doc/notes.pdf",
                       "why": readiness_rule.WHY_VOID},
                      s.decide().waivers_not_counted)

    # CHANGED (2026-10-02, the courtesy check): the two files are now a
    # real pair of alternate representations, codes with value labels and
    # the same records with text labels (the datacheck variant fixture).
    # Before, the two files were the same frame, and only the invented
    # record said "possible variant group". The owner: "whne
    # harmonization-prep runs, it should do a courtesy data and doc check,
    # only if BLOCKED/Review". prep runs data-check again on the REVIEW
    # record, so the disk must hold the group. The assertions are as
    # before.
    def test_data_review_from_a_variant_group_with_both_files_waived(self):
        s = self.make()
        datacheck_tests = str(CODES / "datacheck" / "tests")
        if datacheck_tests not in sys.path:
            sys.path.insert(0, datacheck_tests)
        import variant_fixtures as vf  # noqa: PLC0415

        vf.write_dta(vf.frame(), s.stata / "hh.dta", value_labels=True)
        vf.write_dta(vf.as_text_labels(vf.frame()), s.stata / "hh_text.dta")
        write_records(s.meta,
                      data={"state": "REVIEW",
                            "stops": {"possible_variant_groups": 1}},
                      doc={"state": "PROCEED"})
        # CHANGED (2026-10-15, data waiver): both waivers were recorded and
        # listed as not counted. A waiver on a data file now applies only
        # to a file in Data/Original (the owner, 2026-10-15: "the waived
        # data file is only in Original"), so a waiver on a file in
        # Data/Stata is not done: each answer is the plain line, and
        # nothing is recorded. The stop is asserted as before.
        for name in ("hh.dta", "hh_text.dta"):
            self.assertEqual(
                survey_tools.WAIVER_DATA_ONLY.format(name=name),
                s.waive(f"{SID}_V01_M/Data/Stata/{name}"))
        self.assert_stops(s, "needs_human",
                          "1 group(s) of possible alternate representations")
        result = s.decide()
        self.assertEqual([], result.waivers_not_counted)
        self.assertIn(readiness_rule.STEP_BY_STOP["possible_variant_groups"],
                      result.next_steps)

    def test_doc_blocked_by_a_missing_readme_with_every_row_auto_file(self):
        s = self.make(readme=False)
        s.put("ar.pdf")
        s.data_check()
        state = s.doc_check({"ar.pdf": answer("ar.pdf", "annual_report",
                                              "Technical", "Main")})
        self.assertEqual("BLOCKED", state)
        self.assert_stops(s, "needs_human", "readme missing")

    def test_a_corrupt_waiver_store(self):
        s = self.make()
        s.data_check()
        s.doc_check()
        (s.meta / "waivers.json").write_text('{"waivers": [', encoding="utf-8")
        self.assert_stops(s, "needs_human", "waivers.json is corrupt")
        self.assertIn(readiness_rule.STEP_REPAIR_STORE, s.decide().next_steps)
        self.assertEqual('{"waivers": [',
                         (s.meta / "waivers.json").read_text())

    def test_unfiled_documents_that_were_not_recorded(self):
        s = self.make()
        write_records(s.meta, data={"state": "OK"},
                      doc={"state": "PROCEED", "unfiled": "unknown"})
        self.assert_stops(s, "needs_human", "did not record its unfiled")


class TestAFolderOutsideThePattern(Case):
    """Stop, and no crash: the rule reads no folder pattern."""

    def test_a_folder_that_does_not_fit_gives_an_answer(self):
        # The agreement critic's S3: infer_folders raised SystemExit on a
        # folder name outside the GLD pattern and ended the chat. The rule
        # never calls infer_folders, so the chat still gets an answer.
        odd = self.tmp / "not a gld survey"
        (odd / "Doc").mkdir(parents=True)
        meta = odd / "metadata"
        meta.mkdir()
        result = readiness_rule.decide_readiness(meta, odd)
        self.assertEqual("not_ready", result.verdict)
        tools = SurveyTools(odd, metadata_dir=meta)
        out = json.loads(tools.assess_readiness())
        self.assertEqual("not_ready", out["verdict"])
        self.assertIn("data-check's last recorded run was never run, not "
                      "clean", out["unresolved"])


class TestUnfiledDocuments(Case):
    """Both: an unfiled document stops prep until it is filed."""

    def test_an_unfiled_document_stops_until_it_is_filed(self):
        s = self.make()
        s.put("hh questionnaire.pdf", "GEO_2024_LFS_household_questionnaire.pdf")
        s.data_check()
        responses = {"hh questionnaire.pdf": QUESTIONNAIRE}
        self.assertEqual("PROCEED", s.doc_check(responses))
        self.assertEqual(1, readiness_rule.last_run(s.meta, "doc")["unfiled"])
        result = s.decide()
        self.assertEqual("needs_human", result.verdict)
        self.assertIn("1 document(s) are classified but not filed",
                      result.reasons)
        self.assertIn(readiness_rule.STEP_FILE, result.next_steps)
        code, _ = s.prep()
        self.assertEqual(1, code)
        with contextlib.redirect_stdout(io.StringIO()):
            filed = s.tools().apply_proposed_action(1, confirm=lambda _: "yes")
        self.assertNotIn("refus", filed.lower())
        self.assertTrue(any((s.doc / "Questionnaires").glob(f"{SID}_Q-*")))
        # The record still describes the run before the filing.
        self.assertEqual("needs_human", s.decide().verdict)
        self.assertEqual("PROCEED", s.doc_check(responses))
        self.assertEqual(0, readiness_rule.last_run(s.meta, "doc")["unfiled"])
        self.assertEqual("ready", s.decide().verdict)
        code, _ = s.prep()
        self.assertEqual(0, code)


class TestTheClosingFollowsTheRule(unittest.TestCase):
    """Both: the closing of harmonization-readiness agrees with prep."""

    READY = readiness_rule.Readiness()
    NOT_READY = readiness_rule.Readiness(
        verdict="needs_human",
        state_reasons=["doc-review's last recorded run was REVIEW, not clean"])

    def text(self, doc_items, data_items, readiness) -> list[str]:
        return [line for line, _ in run_readiness.closing_lines(
            doc_items, data_items, "S", readiness)]

    def test_ready_with_no_item_points_at_prep(self):
        lines = self.text([], [], self.READY)
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].startswith("next: harmonization-prep S"))

    def test_ready_with_items_points_at_prep_and_lists_them(self):
        lines = self.text(["the documents were not classified this run: x"],
                          [], self.READY)
        self.assertTrue(lines[0].startswith("next: harmonization-prep S"))
        self.assertTrue(lines[1].startswith(
            "Also open. These do not stop harmonization-prep"))
        self.assertEqual("  - the documents were not classified this run: x",
                         lines[2])
        self.assertFalse(any("Not ready" in line for line in lines))

    def test_not_ready_with_no_item_gives_the_reasons(self):
        lines = self.text([], [], self.NOT_READY)
        self.assertEqual(["Not ready for harmonization-prep:",
                          "  - doc-review's last recorded run was REVIEW, "
                          "not clean"], lines)
        self.assertFalse(any("next:" in line for line in lines))

    def test_not_ready_with_items_keeps_todays_text(self):
        lines = self.text(["a doc item"], ["a data item"], self.NOT_READY)
        self.assertEqual(lines, self.text(["a doc item"], ["a data item"],
                                          None))
        self.assertTrue(lines[0].startswith("Not ready for harmonization-prep."))
        self.assertFalse(any("next:" in line for line in lines))


class TestTheChatIsToldTheRule(unittest.TestCase):

    def test_the_prompt_states_the_rule_and_the_data_waiver(self):
        text = " ".join(rc.SURVEY_ADDENDUM.split())
        self.assertIn("assess_readiness gives the one readiness verdict. "
                      "harmonization-prep and the closing of "
                      "harmonization-readiness use the same rule.", text)
        # CHANGED (2026-10-06, archive rule): the offer was "move_file to
        # Data/Archive". The owner, 2026-10-04: "It should not create the
        # Archive in Data or Doc top folders".
        # CHANGED (2026-10-15, data waiver): the prompt told the chat to say
        # first that a waiver on a data file does not let harmonization-prep
        # start, and to offer move_file (decision D1). The owner, 2026-10-15:
        # "the waived data file is only in Original... and the waived data
        # file goes to Archive". The prompt now says what a data waiver
        # does, and move_file stays the offer for any other data file.
        self.assertIn("A waiver on a data file applies to a file in "
                      "Data/Original only: waive moves the file to "
                      "Data/Original/Archive with the person's reason, and no "
                      "check reads it there. For any other data file, offer "
                      "move_file.", text)
        self.assertIn("After a change in Data, and after a waiver on a data "
                      "file, call rerun_check.", text)
        self.assertNotIn("does not let harmonization-prep start", text)
        self.assertNotIn("offer move_file to Data/Archive", text)
        self.assertIn("No questionnaire is a flag on the doc screen, never a "
                      "stop.", text)
        system = " ".join(rc.SYSTEM.split())
        self.assertIn("It is not the readiness verdict. Only assess_readiness "
                      "gives the verdict.", system)

    # CHANGED (2026-10-15, data waiver): the name was
    # test_a_data_waiver_says_it_does_not_let_prep_start, and the test
    # asserted that sentence and the move_file offer (decision D1). The
    # owner, 2026-10-15: "the waived data file is only in Original... and
    # the waived data file goes to Archive". The panel and the answer now
    # say that the waiver moves the file to the archive. The document
    # direction is asserted as before.
    def test_a_data_waiver_says_it_moves_the_file_to_the_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Survey(Path(tmp).resolve())
            (s.original / "extra.csv").write_text("a,b\n1,2\n")
            panels = []
            with mock.patch("ui.confirm_panel",
                            side_effect=lambda action, lines: panels.append(lines)):
                out = s.tools().waive(f"{SID}_V01_M/Data/Original/extra.csv",
                                      "not part of the survey",
                                      confirm=lambda _: "yes")
            self.assertTrue(out.startswith(
                f"waived and moved: {SID}_V01_M/Data/Original/extra.csv -> "
                f"{SID}_V01_M/Data/Original/Archive/extra.csv."), out)
            self.assertIn(survey_tools.DATA_WAIVER_NOTE, panels[0])
            self.assertNotIn("does not let harmonization-prep start", out)
            # The other direction: a waiver on a document says nothing of
            # the kind, because the doc check reads it.
            s.put("notes.pdf")
            panels.clear()
            with mock.patch("ui.confirm_panel",
                            side_effect=lambda action, lines: panels.append(lines)):
                out = s.tools().waive(f"{SID}_V01_M/Doc/notes.pdf", "looked",
                                      confirm=lambda _: "yes")
            self.assertNotIn("harmonization-prep", out)
            self.assertFalse(any("harmonization-prep" in line
                                 for line in panels[0]))


class TestThePrepChatCanRunTheDocCheck(unittest.TestCase):

    def test_the_prep_chat_gets_the_doc_folder_when_there_is_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Survey(Path(tmp).resolve())
            command = prep.build_chat_command(s.meta, s.docs, s.survey)
            self.assertEqual(str(s.doc),
                             command[command.index("--doc-dir") + 1])
            shutil.rmtree(s.doc)
            command = prep.build_chat_command(s.meta, s.docs, s.survey)
            self.assertNotIn("--doc-dir", command)
            shutil.rmtree(s.docs)
            self.assertNotIn("--docs", prep.build_chat_command(
                s.meta, s.docs, s.survey))


if __name__ == "__main__":
    unittest.main()

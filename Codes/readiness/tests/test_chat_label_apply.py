#!/usr/bin/env python3
"""The chat's apply_label_proposals: list the proposals, write only the
chosen numbers into a Stata do-file behind one typed yes, refuse bad
input plainly.

CHANGED (2026-09-18, no workbook). Every test here used to read a
harmonizer workbook, because the tool wrote blank workbook cells. The
owner removed the workbook ("No we dont need it. Just give the agent a
tool to do this"), so the tool now writes
Work/harmonization-prep/labels/variable_labels.do and the tests read
that file. Each test that kept its name says what its assertion checks now.

CHANGED (2026-09-19, one folder for prep). The label reports, the label
do-file and the record of each consent moved from
Work/harmonization-readiness to the prep folder, Work/harmonization-prep.
The fixture writes the reports there, the do-file is expected there, and
the consent is read from the prep log, prep_log.jsonl.
The test of workbook_labels' exact category path is gone with the module;
no caller writes a category label.

Both directions: a correct choice writes a correct do-file that real Stata
accepts, and a decline, a bad number or a stale proposal writes nothing.
Every label and value below is made up for the test.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "varprofile"))

import stata_exec  # noqa: E402
import survey_tools  # noqa: E402

SURVEY = "TST_2020_LFS"
MASTER = f"{SURVEY}_V01_M"
HARMONIZED = f"{MASTER}_V01_A_GLD"
DATASET = f"{MASTER}/Data/Stata/lfs.dta"
QUOTED = 'Person "main" identifier'
LABELS = {"age": "Age in years", "hhid": "Household identifier",
          "pid": QUOTED}
STATA = stata_exec.find_stata_exe()
STATA_ERROR = re.compile(r"\br\(\d+\);")
NO_LICENSE = re.compile(
    r"cannot find license|license (is )?(invalid|expired|not found)", re.I)


def no_proof_verdict(log_text: str) -> str:
    """Say what a Stata run that wrote no proof file means for the test.

    The answer is "fail" when the log holds a Stata error code such as
    r(198);, because then Stata ran and rejected the do-file. The answer is
    "skip" when there is no log, or when the log says that Stata found no
    valid license. Every other case is "fail". Every batch log starts with
    the banner line "Stata license: ...", so the word "license" alone
    proves nothing.
    """
    if STATA_ERROR.search(log_text):
        return "fail"
    if not log_text or NO_LICENSE.search(log_text):
        return "skip"
    return "fail"


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(folder: Path) -> dict[str, str]:
    """Every file under the folder by checksum, the run logs left out.

    CHANGED (2026-09-19): the prep log is a run log too, and a consent is
    recorded there, so it is left out with the other two.
    """
    return {str(p.relative_to(folder)): sha(p)
            for p in sorted(folder.rglob("*"))
            if p.is_file() and not p.name.startswith(("data_log", "doc_log",
                                                       "prep_log"))}


class ChatLabelCase(unittest.TestCase):
    def setUp(self):
        import pandas as pd

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.survey = self.root / SURVEY
        stata_dir = self.survey / MASTER / "Data" / "Stata"
        stata_dir.mkdir(parents=True)
        self.dta = stata_dir / "lfs.dta"
        pd.DataFrame({"hhid": [1, 1, 2], "pid": [1, 2, 1],
                      "sex": [1, 2, 1], "age": [34, 31, 50]}).to_stata(
            self.dta, write_index=False, version=118,
            variable_labels={"sex": "Sex (already labelled)"})
        work = self.survey / HARMONIZED / "Work"
        self.meta = work / "harmonization-readiness" / "metadata"
        self.meta.mkdir(parents=True)
        # The prep folder holds the label reports, the do-file and the
        # prep log.
        self.prep = work / "harmonization-prep"
        self.prep.mkdir(parents=True)
        self.dofile = self.prep / "labels" / "variable_labels.do"
        self.write_reports()
        self.tools = survey_tools.SurveyTools(self.survey,
                                              metadata_dir=self.meta)

    def write_reports(self, extra_sure=()):
        (self.prep / "variable_completeness.json").write_text(json.dumps({
            "dataset": DATASET,
            "variables": [
                {"variable": "hhid", "needs_variable_label": True},
                {"variable": "pid", "needs_variable_label": True},
                {"variable": "sex", "needs_variable_label": False},
                {"variable": "age", "needs_variable_label": False,
                 "resolution_kind": "exact",
                 "proposed_variable_label": LABELS["age"],
                 "variable_label_source": "Data/import.do:10"},
            ]}))
        (self.prep / "document_label_proposals.json").write_text(json.dumps({
            "dataset": DATASET,
            "proposals_sure": [
                {"variable": "hhid",
                 "proposed_variable_label": LABELS["hhid"]},
                {"variable": "pid", "proposed_variable_label": QUOTED},
                {"variable": "ghost",
                 "proposed_variable_label": "Not in the dataset"},
                *extra_sure],
            "proposals_unsure": []}))

    def apply(self, numbers, answer="yes"):
        screen = io.StringIO()
        with contextlib.redirect_stdout(screen):
            reply = self.tools.apply_label_proposals(
                numbers, confirm=lambda prompt: answer)
        return reply, screen.getvalue()

    def label_lines(self) -> list[str]:
        return [line for line in self.dofile.read_text().splitlines()
                if line.startswith("label variable")]


class TestListing(ChatLabelCase):
    # ASSERTION CHANGED: the count is 3, where it was 2. The listing now
    # also offers the exact recovery of the label check (age), which only
    # the removed --apply-proposed-labels wrote before. ghost is still
    # never offered: the label check does not name it.
    def test_the_listing_shows_only_writable_proposals(self):
        answer = self.tools.apply_label_proposals("")
        self.assertIn("3 label proposal(s)", answer)
        self.assertIn('1. lfs.dta age: "Age in years" (exact)', answer)
        self.assertIn('2. lfs.dta hhid: "Household identifier" (sure)', answer)
        self.assertIn("3. lfs.dta pid", answer)
        self.assertNotIn("ghost", answer.split("Held back")[0])
        self.assertIn("1 model proposal(s) are held back", answer)
        self.assertIn(str(self.dofile), answer)
        self.assertFalse(self.dofile.exists(), "a listing writes nothing")

    def test_a_listing_with_no_reports_says_so(self):
        for name in ("variable_completeness.json",
                     "document_label_proposals.json"):
            (self.prep / name).unlink()
        self.assertIn("no label proposals to write",
                      self.tools.apply_label_proposals(""))


class TestWriting(ChatLabelCase):
    # ASSERTION CHANGED: the label lands as one "label variable" line in
    # the do-file, where it landed in one workbook cell. An existing label
    # is still never touched: sex is not in the file at all.
    def test_a_chosen_number_writes_exactly_that_label(self):
        reply, _ = self.apply("2")
        self.assertIn("1 label(s) for 1 dataset(s) written into "
                      f"{self.dofile}", reply)
        self.assertEqual(['label variable hhid "Household identifier"  '
                          '// proposed (sure)'], self.label_lines())
        text = self.dofile.read_text()
        self.assertIn(f"* {DATASET}", text)
        self.assertNotIn("sex", text.split("* This file saves no dataset.")[1])

    def test_a_label_with_a_double_quote_uses_compound_quotes(self):
        self.apply("3")
        self.assertEqual([f"label variable pid `\"{QUOTED}\"'  "
                          "// proposed (sure)"], self.label_lines())

    def test_a_backtick_or_a_dollar_cannot_expand_a_macro(self):
        self.write_reports(extra_sure=[])
        report = json.loads((self.prep / "document_label_proposals.json")
                            .read_text())
        report["proposals_sure"][0]["proposed_variable_label"] = \
            "Household `id' in $US"
        (self.prep / "document_label_proposals.json").write_text(
            json.dumps(report))
        self.apply("2")
        (line,) = self.label_lines()
        self.assertNotIn("`id", line)
        self.assertNotIn("$", line)
        self.assertIn("backtick was removed", self.dofile.read_text())

    def test_the_file_is_in_the_durable_work_folder_never_the_alias(self):
        # CHANGED (2026-09-19): the prep folder is reached through another
        # path, the way prep's short drive alias reaches it on Windows. It
        # was the metadata folder, which holds no label report now.
        alias = self.root / "Z_drive"
        alias.symlink_to(self.prep, target_is_directory=True)
        tools = survey_tools.SurveyTools(self.survey, metadata_dir=self.meta,
                                         prep_dir=alias)
        with contextlib.redirect_stdout(io.StringIO()):
            reply = tools.apply_label_proposals("all",
                                                confirm=lambda p: "yes")
        self.assertIn(str(self.dofile), reply)
        self.assertNotIn(str(alias), reply)
        self.assertTrue(self.dofile.is_file())

    def test_it_writes_nothing_else_and_opens_no_dataset(self):
        before = tree(self.survey)
        reply, _ = self.apply("all")
        self.assertIn("3 label(s)", reply)
        after = tree(self.survey)
        added = set(after) - set(before)
        self.assertEqual({str(self.dofile.relative_to(self.survey))}, added)
        self.assertEqual(before, {k: v for k, v in after.items()
                                  if k in before})
        self.assertNotIn("save", "\n".join(
            line for line in self.dofile.read_text().splitlines()
            if not line.startswith("*")))

    def test_a_second_call_replaces_the_file_and_says_so(self):
        self.apply("2")
        reply, screen = self.apply("3")
        self.assertIn("It replaced the earlier file.", reply)
        self.assertIn("exists, and this write replaces it",
                      " ".join(screen.split()))
        self.assertEqual(1, len(self.label_lines()))
        self.assertIn("label variable pid", self.label_lines()[0])

    def test_the_consent_is_recorded_in_the_data_log(self):
        """CHANGED (2026-09-19, one folder for prep). The consent was read
        from the data log of the readiness folder. The label do-file is a
        prep output, so the consent is in the prep log beside it."""
        self.apply("1-2")
        self.assertFalse((self.meta / "data_log.jsonl").exists())
        log = (self.prep / "prep_log.jsonl").read_text()
        self.assertIn("variable_labels.do", log)
        self.assertIn('"yes"', log)


class TestRefusing(ChatLabelCase):
    # ASSERTION CHANGED: "nothing was written" now means no do-file, where
    # it meant empty workbook cells.
    def test_a_decline_writes_nothing_and_is_recorded(self):
        reply, _ = self.apply("all", answer="")
        self.assertIn("did not confirm", reply)
        self.assertFalse(self.dofile.exists())
        self.assertFalse(self.dofile.parent.exists())
        # CHANGED (2026-09-19): the decline is in the prep log, where it
        # was in the data log of the readiness folder.
        log = (self.prep / "prep_log.jsonl").read_text()
        self.assertIn('"declined"', log)

    def test_a_decline_leaves_an_earlier_file_as_it_was(self):
        self.apply("2")
        before = self.dofile.read_bytes()
        self.apply("3", answer="no")
        self.assertEqual(before, self.dofile.read_bytes())

    # ASSERTION CHANGED: the list runs 1 to 3, where it ran 1 to 2, for
    # the same reason as the listing above.
    def test_bad_numbers_are_refused_plainly(self):
        self.assertIn("nothing was written",
                      self.tools.apply_label_proposals("banana").lower())
        self.assertIn("the list runs 1 to 3",
                      self.tools.apply_label_proposals("7"))
        self.assertFalse(self.dofile.exists())

    # ASSERTION CHANGED: it checked the workbook's category cell and the
    # menu from workbook_labels.plan. It now checks that no category line
    # reaches the do-file.
    def test_an_old_report_with_category_labels_offers_none_of_them(self):
        self.write_reports(extra_sure=[
            {"variable": "sex", "proposed_value_labels": {"1.0": "Male"}}])
        reply, _ = self.apply("all")
        self.assertIn("3 label(s)", reply)
        text = self.dofile.read_text()
        self.assertNotIn("Male", text)
        self.assertNotIn("label define", text)
        self.assertNotIn("label values", text)

    def test_a_name_that_is_not_a_stata_name_is_held_back(self):
        import label_dofile

        outcome = label_dofile.write(self.dofile, [
            {"key": ("lfs.dta", 'x"\nshell rm'), "label": "Bad",
             "mark": label_dofile.SURE, "dataset_path": DATASET}])
        self.assertEqual(0, outcome["labels"])
        self.assertEqual(1, len(outcome["held_back"]))
        self.assertNotIn("shell", self.dofile.read_text())


@unittest.skipUnless(STATA, "Stata is not installed here")
class TestRealStataAcceptsTheFile(ChatLabelCase):
    """use the dataset, do the labels file, and read the labels back."""

    def test_stata_applies_every_label_and_saves_nothing(self):
        self.apply("all")
        raw = sha(self.dta)
        proof = self.root / "proof.txt"
        runner = self.root / "run.do"
        runner.write_text(
            f'use "{self.dta}", clear\n'
            f'do "{self.dofile}"\n'
            f'file open h using "{proof}", write replace\n'
            "foreach v in age hhid pid sex {\n"
            "    local vl : variable label `v'\n"
            "    file write h `\"`v'|`vl'\"' _n\n"
            "}\n"
            "file close h\n", encoding="utf-8")
        try:
            subprocess.run([STATA, "-b", "do", str(runner)], cwd=self.root,
                           capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            self.skipTest("Stata did not finish in batch mode within 180s")
        log = self.root / "run.log"
        log_text = log.read_text(errors="replace") if log.exists() else ""
        # ASSERTION CHANGED (2026-09-18): the old guard skipped when the
        # log held the word "license". The banner of every batch log holds
        # "Stata license: ...", so a rejected do-file became a skip and the
        # test could never fail. no_proof_verdict fails on any r(#); code.
        if not proof.exists():
            if no_proof_verdict(log_text) == "skip":
                self.skipTest("Stata could not start in batch mode: "
                              + (log_text[-300:] or "no log written"))
            self.fail("the do-file did not run cleanly:\n" + log_text[-1500:])
        self.assertNotRegex(log_text, r"\br\(\d+\);")
        got = dict(line.split("|", 1)
                   for line in proof.read_text().splitlines())
        self.assertEqual({**LABELS, "sex": "Sex (already labelled)"}, got)
        self.assertEqual(raw, sha(self.dta), "the do-file saves no dataset")


class TestTheStataLogGuard(unittest.TestCase):
    """The real-Stata test must fail on a Stata error and skip only when
    Stata cannot start. The banner below is invented. It copies the shape
    of a real batch log banner, which always holds "Stata license:"."""

    BANNER = ("  ___  ____  ____  ____  ____\n"
              " Statistics and Data Science       Copyright 1985-2025\n"
              "Stata license: Single-user 2-core  perpetual\n"
              "Serial number: 000000000000\n"
              "  Licensed to: Test User\n"
              "Notes:\n      1. Stata is running in batch mode.\n")

    def test_a_missing_do_file_fails(self):
        log = self.BANNER + '. do "labels/variable_labels.do"\n' \
            'file labels/variable_labels.do not found\nr(601);\n'
        self.assertEqual("fail", no_proof_verdict(log))

    def test_a_rejected_label_line_fails(self):
        log = self.BANNER + '. label variable pid "Person "main" id"\n' \
            'invalid syntax\nr(198);\n'
        self.assertEqual("fail", no_proof_verdict(log))

    def test_a_banner_with_no_error_still_fails(self):
        self.assertEqual("fail", no_proof_verdict(self.BANNER))

    def test_no_log_skips(self):
        self.assertEqual("skip", no_proof_verdict(""))

    def test_a_license_failure_skips(self):
        for text in ("Cannot find license file.",
                     "Your license is invalid.",
                     "Stata license expired"):
            with self.subTest(text=text):
                self.assertEqual("skip", no_proof_verdict(text))


if __name__ == "__main__":
    unittest.main()

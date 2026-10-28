"""The auto-file risk policy, proved through the whole pipeline, not just the gate.

``test_decide`` proves the gate function. This file proves the policy survives
the real read path and the real ``--live`` filing step: a low-risk document the
model only said ``review`` about actually gets filed, and a high-risk one with
the same certainty actually stops at a person.

That end-to-end proof does not exist in the pinned fixture, on purpose: every
``review`` row there also carries a blocking flag, so the pin cannot show the
routing cut. These tests build their own copies and never touch the committed
fixture tree.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()
_support.ensure_clean_fixtures()

from contracts import load_contracts
from vendored import sha256_file
import run_full
import run_read_path


TS = "1970-01-01T00:00:00Z"

LOW_RISK_FILE = "GEO_2024_LFS_annual_report.pdf"
HIGH_RISK_FILE = "GEO_2024_LFS_household_questionnaire.pdf"


def hash_tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def responses_with_certainty(low: str, high: str) -> dict:
    """The clean fixture's answers, with the two certainty values swapped in.

    Nothing else changes: no blocking flag, no uncertain check, so the only
    thing deciding these two rows is the type's risk tier against the certainty.
    """
    answers = json.loads(_support.CLEAN_RESPONSES.read_text(encoding="utf-8"))
    answers[LOW_RISK_FILE]["certainty"] = low
    answers[HIGH_RISK_FILE]["certainty"] = high
    if low == "review":
        answers[LOW_RISK_FILE]["uncertain_fields"] = ["descriptor"]
        answers[LOW_RISK_FILE]["review_reason"] = "Descriptor could be Main or Overview."
    if high == "review":
        answers[HIGH_RISK_FILE]["uncertain_fields"] = ["descriptor"]
        answers[HIGH_RISK_FILE]["review_reason"] = "Household or Individual is not clear."
    return answers


class RiskPolicyCase(unittest.TestCase):
    """Base: a private copy of the clean survey plus a written responses file."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def build(self, base: Path, low: str, high: str) -> tuple[Path, Path]:
        survey = _support.copy_clean_survey(base)
        answers_path = base / "responses.json"
        answers_path.write_text(
            json.dumps(responses_with_certainty(low, high), indent=2), encoding="utf-8"
        )
        return survey / "Doc", answers_path

    def rows_by_file(self, result) -> dict[str, dict]:
        return {row["original_filename"]: row for row in result.rows}


class TestReviewRoutingThroughTheReadPath(RiskPolicyCase):
    def test_low_risk_review_auto_files_and_high_risk_review_does_not(self):
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="review", high="review")
            before = hash_tree(doc)
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            rows = self.rows_by_file(result)

            # The whole point of the policy, in one pair of assertions.
            self.assertEqual(rows[LOW_RISK_FILE]["certainty"], "review")
            self.assertEqual(rows[LOW_RISK_FILE]["recommended_action"], "auto_file")
            self.assertEqual(rows[LOW_RISK_FILE]["blocking_conditions"], [])

            self.assertEqual(rows[HIGH_RISK_FILE]["certainty"], "review")
            self.assertEqual(rows[HIGH_RISK_FILE]["recommended_action"], "needs_human")
            self.assertEqual(rows[HIGH_RISK_FILE]["blocking_conditions"], [])

            # The read path is still a read path.
            self.assertEqual(before, hash_tree(doc))

    def test_high_risk_sure_auto_files_through_the_read_path(self):
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="sure", high="sure")
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            rows = self.rows_by_file(result)
            self.assertEqual(rows[HIGH_RISK_FILE]["recommended_action"], "auto_file")
            self.assertEqual(rows[LOW_RISK_FILE]["recommended_action"], "auto_file")

    def test_not_applicable_stops_a_low_risk_document(self):
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="not_applicable", high="sure")
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            rows = self.rows_by_file(result)
            self.assertEqual(rows[LOW_RISK_FILE]["certainty"], "not_applicable")
            self.assertEqual(rows[LOW_RISK_FILE]["recommended_action"], "needs_human")
            self.assertEqual(rows[LOW_RISK_FILE]["blocking_conditions"], [])

    def test_the_auto_filed_review_row_still_names_what_was_uncertain(self):
        # Filed on review is not filed blind: the review table still shows WHICH
        # part the model hesitated over, so a spot check has something to read.
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="review", high="sure")
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            row = self.rows_by_file(result)[LOW_RISK_FILE]
            self.assertEqual(row["recommended_action"], "auto_file")
            self.assertEqual(row["certainty"], "review")
            self.assertEqual(row["uncertain_fields"], ["descriptor"])

    def test_a_review_row_that_auto_files_is_audited_as_filed_not_routed(self):
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="review", high="review")
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            entry = next(
                e for e in result.render.audit_entries if e["file"] == LOW_RISK_FILE
            )
            self.assertEqual(entry["certainty"], "review")
            self.assertNotEqual(entry["action"], "routed_to_human")
            other = next(
                e for e in result.render.audit_entries if e["file"] == HIGH_RISK_FILE
            )
            self.assertEqual(other["action"], "routed_to_human")

    def test_a_row_filed_on_review_keeps_its_reason_in_the_audit(self):
        # The most interesting entry in the whole log: a document that was FILED
        # while the model said it was not certain. If the audit drops the reason,
        # nothing on disk answers "why was this filed while the model hesitated?".
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="review", high="sure")
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            entry = next(
                e for e in result.render.audit_entries if e["file"] == LOW_RISK_FILE
            )
            self.assertEqual(entry["action"], "filed")
            self.assertEqual(entry["certainty"], "review")
            self.assertIn("Descriptor could be Main or Overview.", entry["review_reason"])

    def test_a_row_filed_on_sure_carries_no_reason(self):
        # The other half of the rule: a sure filing has no doubt to record, so
        # the field stays empty rather than filling the log with evidence noise.
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="sure", high="sure")
            result = run_read_path.run_read_path(doc, answers, self.c, "RISK", TS)
            for name in (LOW_RISK_FILE, HIGH_RISK_FILE):
                entry = next(
                    e for e in result.render.audit_entries if e["file"] == name
                )
                self.assertEqual(entry["action"], "filed")
                self.assertEqual(entry["review_reason"], "")


class TestReviewFilesForRealOnALiveRun(RiskPolicyCase):
    """The low-risk ``review`` document is really moved, safely, on a COPY."""

    def test_live_run_files_the_low_risk_review_and_leaves_the_questionnaire(self):
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="review", high="review")
            survey = doc.parent
            source = doc / LOW_RISK_FILE
            payload = source.read_bytes()

            bundle = run_full.run_full(doc, answers, self.c, "RISK", TS, live=True)

            self.assertFalse(bundle["result"].summary["halted"])
            filed = {Path(r["from"]).name for r in bundle["filing"].records if r.get("verified")}
            self.assertIn(LOW_RISK_FILE, filed)
            self.assertNotIn(HIGH_RISK_FILE, filed)

            # Copy-verify-then-remove: the source is gone, the target holds the
            # exact same bytes, and it landed in the taxonomy's destination.
            self.assertFalse(source.exists())
            target = survey / "Doc" / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_bytes(), payload)

            # The high-risk file was never touched.
            self.assertTrue((doc / HIGH_RISK_FILE).is_file())

    def test_dry_run_is_the_default_even_when_a_review_row_would_file(self):
        with tempfile.TemporaryDirectory() as base:
            doc, answers = self.build(Path(base), low="review", high="review")
            survey = doc.parent
            before = hash_tree(survey)

            bundle = run_full.run_full(doc, answers, self.c, "RISK", TS, live=False)

            row = next(
                r for r in bundle["result"].rows if r["original_filename"] == LOW_RISK_FILE
            )
            self.assertEqual(row["recommended_action"], "auto_file")
            # Decided to file, but nothing moved: --live is opt-in.
            self.assertEqual(before, hash_tree(survey))

    def test_a_blocking_condition_still_beats_a_low_risk_sure_end_to_end(self):
        # The halting fixture's ISIC pair duplicates a proposed name. Both are
        # low-risk-adjacent, certainty sure, and both must still stop.
        # CHANGED (2026-10-27, check audit): the duplicate name stopped the
        # whole batch, so nothing was filed. It holds only the two files now:
        # they still stop, are not filed and keep their bytes, and the other
        # auto_file files are filed. The owner: "checks flag, never block".
        c = self.c
        with tempfile.TemporaryDirectory() as base:
            dest = Path(base) / "GEO_2024_LFS_V01_M"
            shutil.copytree(_support.SURVEY_ROOT, dest)
            pair = ("GEO_2024_LFS_isic_codes.pdf",
                    "GEO_2024_LFS_isic_codes_v2.pdf")
            before = {name: sha256_file(dest / "Doc" / name) for name in pair}
            bundle = run_full.run_full(
                dest / "Doc", _support.RESPONSES, c, "RISK", TS, live=True
            )
            self.assertFalse(bundle["result"].summary["halted"])
            rows = {r["original_filename"]: r
                    for r in bundle["result"].rows}
            for name in pair:
                self.assertEqual("needs_human",
                                 rows[name]["recommended_action"])
                self.assertEqual(before[name],
                                 sha256_file(dest / "Doc" / name), name)
            self.assertTrue(bundle["filing"].records)


class TestTheCommittedFixtureIsNeverTouched(unittest.TestCase):
    def test_clean_fixture_survives_the_risk_tests(self):
        # Cheap guard: these tests copy, and a regression that made them write
        # in place would show up here rather than in someone else's failure.
        self.assertTrue((_support.CLEAN_DOC / LOW_RISK_FILE).is_file())
        self.assertTrue((_support.CLEAN_DOC / HIGH_RISK_FILE).is_file())
        answers = json.loads(_support.CLEAN_RESPONSES.read_text(encoding="utf-8"))
        self.assertEqual(answers[LOW_RISK_FILE]["certainty"], "sure")
        self.assertEqual(answers[HIGH_RISK_FILE]["certainty"], "sure")


if __name__ == "__main__":
    unittest.main()

"""The regression pin: what the tool did before the live classifier, it still does.

The live-classifier build changed where the classifier's ANSWER comes from and
nothing else. This file is the tripwire for that claim. It holds the fixture
run's decisions as an explicit committed snapshot rather than recomputing them,
so a change in naming, routing, blocking, or the decision gate fails HERE with a
readable diff instead of surfacing later as a wrongly filed document.

Four things are pinned:

  * every review-table row of the 13-file fixture, field by field;
  * the pipeline's agreement with ``fixtures/ground_truth.json`` - including the
    ONE deliberate disagreement, the planted confident-but-wrong trap, which
    must stay a false auto_file so the accuracy metric can still score it;
  * the read path writes nothing into the survey tree and is byte-deterministic
    across runs;
  * ``--live`` filing on a COPY of the clean fixture still renames and moves the
    right two documents, and still refuses to overwrite.

No network, no model call: fixture answers only.
"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()
_support.ensure_clean_fixtures()

import run_full
import run_read_path
from contracts import load_contracts
from vendored import sha256_file


RUN_ID = "PIN"
TS = "1970-01-01T00:00:00Z"

# The committed decision snapshot for fixtures/GEO_2024_LFS_V01_M/Doc.
# file -> proposed_filename, type, destination, certainty, action, blocking, readability
SNAPSHOT: dict[str, tuple] = {
    "GEO_2024_LFS_annual_report_2024.pdf": (
        "GEO_2024_LFS_AR-Main.pdf", "annual_report", "Doc/Technical",
        "sure", "auto_file", [], "machine_readable",
    ),
    "GEO_2024_LFS_household_questionnaire.pdf": (
        "GEO_2024_LFS_Q-Household.pdf", "questionnaire", "Doc/Questionnaires",
        "sure", "auto_file", [], "machine_readable",
    ),
    "GEO_2024_LFS_isic_codes.pdf": (
        "GEO_2024_LFS_ISIC-R4-CodeList.pdf", "industry_classification_isic", "Doc/Technical",
        "sure", "needs_human", ["duplicate_proposed_filename"], "machine_readable",
    ),
    "GEO_2024_LFS_isic_codes_v2.pdf": (
        "GEO_2024_LFS_ISIC-R4-CodeList.pdf", "industry_classification_isic", "Doc/Technical",
        "sure", "needs_human", ["duplicate_proposed_filename"], "machine_readable",
    ),
    "GEO_2024_LFS_occupation_codes.pdf": (
        "GEO_2024_LFS_ISCO-2008-OccupationCodes.pdf", "occupation_classification_isco",
        "Doc/Technical", "sure", "needs_human", ["target_filename_exists"], "machine_readable",
    ),
    "broken.pdf": (
        "", "unreadable", "", "not_applicable", "needs_human", ["file_unreadable"], "corrupted",
    ),
    "confident_but_wrong.pdf": (
        # The planted trap: a methodology note the classifier calls an annual
        # report, with certainty sure and nothing blocking. It MUST stay an
        # auto_file - that is the false-auto-file the accuracy metric counts.
        "GEO_2024_LFS_AR-Overview.pdf", "annual_report", "Doc/Technical",
        "sure", "auto_file", [], "machine_readable",
    ),
    "empty.pdf": (
        "", "unreadable", "", "not_applicable", "needs_human", ["file_unreadable"], "empty",
    ),
    "encrypted.pdf": (
        "", "unreadable", "", "not_applicable", "needs_human", ["file_unreadable"], "encrypted",
    ),
    "mystery_document.pdf": (
        "", "unknown", "", "review", "needs_human", ["classified_unknown"], "machine_readable",
    ),
    "notes.xyz": (
        "", "unreadable", "", "not_applicable", "needs_human", ["file_unreadable"], "unsupported",
    ),
    "report_with_questionnaire_inside.pdf": (
        "GEO_2024_LFS_AR-Combined.pdf", "annual_report", "Doc/Technical",
        "review", "needs_human", ["file_bundles_multiple_documents"], "machine_readable",
    ),
    "scanned_form.pdf": (
        "", "unknown", "", "review", "needs_human", ["classified_unknown"], "image_scan",
    ),
}

# Every key a dry-run audit entry carried before the model seam existed. A
# fixture run must not grow a "classifier" block: its artifacts are the baseline
# the whole build is diffed against.
AUDIT_KEYS = {
    "action", "blocking_conditions", "certainty", "decided_by", "destination",
    "document_type", "error", "file", "file_hash", "folder_context", "from_name",
    "mode", "original_path", "readability_status", "review_reason", "run_id",
    "survey_id", "timestamp", "to_name", "verification", "versions",
}


def hash_tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def row_tuple(row: dict) -> tuple:
    return (
        row["proposed_filename"],
        row["type"],
        row["destination"],
        row["certainty"],
        row["recommended_action"],
        list(row["blocking_conditions"]),
        row["readability_status"],
    )


class TestFixtureReadPathPin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, cls.c, RUN_ID, TS
        )
        cls.rows = {r["original_filename"]: r for r in cls.result.rows}

    def test_the_same_thirteen_files_are_reviewed(self):
        self.assertEqual(set(self.rows), set(SNAPSHOT))
        self.assertEqual(self.result.summary["total_files"], 13)

    def test_every_row_matches_the_committed_snapshot(self):
        for name, expected in sorted(SNAPSHOT.items()):
            with self.subTest(file=name):
                self.assertEqual(row_tuple(self.rows[name]), expected)

    # CHANGED (2026-10-27, check audit): the batch halted on the two
    # collision codes, and they were its batch conditions. The contract
    # routes only the colliding files to a person now. The counts of the
    # rows do not change: the three files still need a person.
    def test_counts_and_batch_conditions_are_unchanged(self):
        summary = self.result.summary
        self.assertEqual(summary["auto_file"], 3)
        self.assertEqual(summary["needs_human"], 10)
        self.assertFalse(summary["halted"])
        self.assertEqual(summary["batch_conditions"], [])

    def test_the_planted_trap_is_still_a_false_auto_file(self):
        # The trap only measures anything while the pipeline keeps filing it and
        # the ground truth keeps disagreeing. If either side moves, the accuracy
        # metric silently stops testing what it was built to test.
        truth = json.loads(_support.GROUND_TRUTH.read_text(encoding="utf-8"))
        row = self.rows["confident_but_wrong.pdf"]
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertEqual(row["certainty"], "sure")
        self.assertEqual(row["blocking_conditions"], [])
        self.assertEqual(truth["confident_but_wrong.pdf"]["expected_action"], "needs_human")
        self.assertNotEqual(
            row["proposed_filename"],
            truth["confident_but_wrong.pdf"]["correct_proposed_name"],
        )

    def test_pipeline_agrees_with_ground_truth_everywhere_else(self):
        truth = json.loads(_support.GROUND_TRUTH.read_text(encoding="utf-8"))
        self.assertEqual(set(truth), set(self.rows))
        disagreements = []
        for name, expected in sorted(truth.items()):
            row = self.rows[name]
            same_action = row["recommended_action"] == expected["expected_action"]
            same_blocking = sorted(row["blocking_conditions"]) == sorted(
                expected["expected_blocking"]
            )
            # The proposed name only has to be right where it will actually be
            # used. A needs_human row may carry a suggestion for the reviewer
            # that ground truth deliberately leaves open (the bundled
            # report+questionnaire is one document a human must split).
            same_name = True
            if expected["expected_action"] == "auto_file":
                same_name = (
                    row["proposed_filename"] or None
                ) == expected["correct_proposed_name"]
            if not (same_action and same_name and same_blocking):
                disagreements.append(name)
        self.assertEqual(
            disagreements, ["confident_but_wrong.pdf"],
            "the only file the pipeline may disagree with ground truth on is the "
            "planted confident-but-wrong trap",
        )

    def test_the_survey_tree_is_untouched_by_a_read_path_run(self):
        before = hash_tree(_support.DOC_DIR)
        run_read_path.run_read_path(_support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS)
        self.assertEqual(before, hash_tree(_support.DOC_DIR))

    def test_two_runs_produce_byte_identical_artifacts(self):
        again = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS
        )
        self.assertEqual(self.result.render.markdown, again.render.markdown)
        self.assertEqual(self.result.render.csv, again.render.csv)
        self.assertEqual(self.result.render.audit_entries, again.render.audit_entries)

    def test_the_review_table_columns_are_unchanged(self):
        header = self.result.render.csv.splitlines()[0]
        self.assertEqual(
            header,
            "original_filename,proposed_filename,type,destination,certainty,"
            "uncertain_fields,readability_status,blocking_conditions,"
            "recommended_action,evidence_summary",
        )

    def test_the_fixture_audit_keeps_its_old_shape(self):
        entries = self.result.render.audit_entries
        # CHANGED (2026-10-27, check audit): 13 files and the one batch-stop
        # entry. The collision no longer stops the batch, so no batch-stop
        # entry is written. Each entry keeps its old shape.
        self.assertEqual(len(entries), 13)
        for entry in entries:
            self.assertEqual(set(entry), AUDIT_KEYS)
            self.assertEqual(entry["mode"], "dry_run")

    def test_a_fixture_run_reads_no_document_and_sends_nothing(self):
        summary = self.result.summary
        self.assertEqual(summary["classifier_mode"], "fixture")
        self.assertEqual(summary["files_sent_to_model"], 0)
        self.assertEqual(summary["skipped_before_classifier"], {})


class TestCleanFixtureLiveFilingPin(unittest.TestCase):
    """--live still files the clean fixture correctly, through the real CLI."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_live_cli_run_files_two_documents_and_leaves_the_rest(self):
        committed_before = hash_tree(_support.CLEAN_SURVEY)
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            src_q = doc / "GEO_2024_LFS_household_questionnaire.pdf"
            src_ar = doc / "GEO_2024_LFS_annual_report.pdf"
            q_hash = sha256_file(src_q)
            ar_hash = sha256_file(src_ar)
            empty_hash = sha256_file(doc / "empty.pdf")

            with tempfile.TemporaryDirectory() as out:
                buffer = io.StringIO()
                with contextlib.redirect_stdout(buffer):
                    code = run_full.main([
                        "--doc-dir", str(doc),
                        "--responses", str(_support.CLEAN_RESPONSES),
                        "--out", out,
                        "--run-id", "PINLIVE",
                        "--timestamp", TS,
                        "--live",
                    ])
                self.assertEqual(code, 0)
                audit = json.loads((Path(out) / "doc_actions_PINLIVE.log").read_text())
                self.assertTrue((Path(out) / "review_table.md").exists())
                self.assertTrue((Path(out) / "review_table.csv").exists())

            dst_q = doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf"
            dst_ar = doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
            self.assertTrue(dst_q.is_file())
            self.assertTrue(dst_ar.is_file())
            # Bytes survived the move, and the originals are gone.
            self.assertEqual(sha256_file(dst_q), q_hash)
            self.assertEqual(sha256_file(dst_ar), ar_hash)
            self.assertFalse(src_q.exists())
            self.assertFalse(src_ar.exists())
            # The needs_human file stayed exactly where it was.
            self.assertTrue((doc / "empty.pdf").is_file())
            self.assertEqual(sha256_file(doc / "empty.pdf"), empty_hash)
            # The mandatory ReadMe was never touched.
            self.assertTrue((doc / "Technical" / self.c.readme_filename()).is_file())

            filed = [e for e in audit if e["action"] == "filed"]
            self.assertEqual(len(filed), 2)
            for entry in filed:
                self.assertEqual(entry["mode"], "live")
                self.assertEqual(entry["verification"], "passed")
                # `--live` is the FILING switch. The classifier was still the
                # canned fixture, and the audit must never suggest otherwise.
                self.assertEqual(entry.get("classifier", {}).get("mode", "fixture"), "fixture")
                self.assertNotIn("api_key", json.dumps(entry).lower())

        # The committed fixture never moved.
        self.assertEqual(committed_before, hash_tree(_support.CLEAN_SURVEY))

    # CHANGED (2026-10-27, check audit): the test was
    # test_live_run_moves_nothing_when_a_target_name_is_already_taken. An
    # occupied target stopped the batch, and nothing at all was filed. The
    # filing safety stays: the occupied target is never overwritten, and its
    # file is not filed. Only that file waits now, and the other file that
    # was fine is filed. The owner: "checks flag, never block".
    def test_live_run_never_overwrites_an_occupied_target(self):
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            squatter = doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
            squatter.write_bytes(b"%PDF-1.4 squatter\n")
            ar_hash = sha256_file(doc / "GEO_2024_LFS_annual_report.pdf")

            bundle = run_full.run_full(
                doc, _support.CLEAN_RESPONSES, self.c, "PINSQUAT", TS, live=True,
            )

            self.assertFalse(bundle["result"].summary["halted"])
            self.assertNotIn("target_filename_exists",
                             bundle["result"].summary["batch_conditions"])
            self.assertFalse(bundle["filing"].halted)
            # The squatter keeps its bytes, and the annual report stays.
            self.assertEqual(b"%PDF-1.4 squatter\n", squatter.read_bytes())
            self.assertEqual(ar_hash, sha256_file(
                doc / "GEO_2024_LFS_annual_report.pdf"))
            filed = {entry["file"] for entry in bundle["audit_entries"]
                     if entry["action"] == "filed"}
            self.assertNotIn("GEO_2024_LFS_annual_report.pdf", filed)
            # The questionnaire, which was fine, is filed.
            self.assertIn("GEO_2024_LFS_household_questionnaire.pdf", filed)
            self.assertTrue((doc / "Questionnaires"
                             / "GEO_2024_LFS_Q-Household.pdf").is_file())


if __name__ == "__main__":
    unittest.main()

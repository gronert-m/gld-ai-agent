from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import blocking as blocking_mod
from classify import ClassifyResult
from contracts import load_contracts
from intake import FileRecord, IntakeManifest
import run_read_path


RUN_ID = "TEST"
TS = "1970-01-01T00:00:00Z"


class TestBlocking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, cls.c, RUN_ID, TS,
        )
        cls.blocking = cls.result.blocking

    # CHANGED (2026-10-27, check audit): the two tests were
    # test_duplicate_case7_halts and test_target_exists_case8_halts, and the
    # codes stopped the batch (block_batch). The contract routes only the
    # files that collide to a person now, and the batch goes on. The owner:
    # "checks flag, never block".
    def test_duplicate_case7_holds_only_its_files(self):
        for name in ("GEO_2024_LFS_isic_codes.pdf", "GEO_2024_LFS_isic_codes_v2.pdf"):
            self.assertIn("duplicate_proposed_filename", self.blocking.per_file[name])
        self.assertNotIn("duplicate_proposed_filename", self.blocking.batch)
        self.assertEqual(self.c.blocking_action("duplicate_proposed_filename"),
                         "route_to_human_review")
        self.assertFalse(self.blocking.halt)
        self.assertEqual([], self.blocking.batch)

    def test_target_exists_case8_holds_only_its_file(self):
        codes = self.blocking.per_file["GEO_2024_LFS_occupation_codes.pdf"]
        self.assertIn("target_filename_exists", codes)
        self.assertNotIn("target_filename_exists", self.blocking.batch)

    def test_classified_unknown_case5_routes(self):
        codes = self.blocking.per_file["mystery_document.pdf"]
        self.assertIn("classified_unknown", codes)
        self.assertEqual(self.c.blocking_action("classified_unknown"), "route_to_human_review")

    def test_bundle_case6_routes(self):
        codes = self.blocking.per_file["report_with_questionnaire_inside.pdf"]
        self.assertIn("file_bundles_multiple_documents", codes)
        self.assertEqual(self.c.blocking_action("file_bundles_multiple_documents"), "route_to_human_review")

    def test_confident_but_wrong_has_no_per_file_block(self):
        self.assertEqual(self.blocking.per_file["confident_but_wrong.pdf"], [])

    # CHANGED (2026-10-27, check audit): the test was
    # test_readme_missing_blocks_batch. A missing ReadMe is a batch flag now,
    # and the other documents are filed. The renamed ReadMe still stops the
    # batch (test_readme_would_be_renamed_still_blocks).
    def test_readme_missing_is_a_batch_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _support.copy_survey_with_parent(Path(tmp), "GEO_2024_LFS_V01_M")
            readme = doc / "Technical" / self.c.readme_filename()
            readme.unlink()
            result = run_read_path.run_read_path(doc, _support.RESPONSES, self.c, RUN_ID, TS)
            self.assertNotIn("readme_missing", result.blocking.batch)
            self.assertIn("readme_missing", result.blocking.flags)
            self.assertEqual(["readme_missing"],
                             result.summary["batch_flags"])
            self.assertEqual(self.c.blocking_action("readme_missing"), "flag")
            self.assertFalse(result.blocking.halt)

    def test_readme_would_be_renamed_still_blocks(self):
        self.assertEqual(self.c.blocking_action("readme_would_be_renamed"),
                         "block_batch")

    def test_unreadable_files_route(self):
        for name in ("broken.pdf", "encrypted.pdf", "empty.pdf", "notes.xyz"):
            self.assertIn("file_unreadable", self.blocking.per_file[name])


class TestCodeRaisedConditions(unittest.TestCase):
    """Conditions a frozen contract states and the model may simply not flag.

    Each is decidable from the answer alone, so the deterministic layer raises
    it rather than trusting the model to volunteer it about itself.
    """

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def evaluate(self, result: ClassifyResult, survey_id: str = "GEO_2024_LFS"):
        record = FileRecord(path=f"/x/{result.file_name}", name=result.file_name,
                            sha256="0" * 64, size=1, ext=".pdf")
        manifest = IntakeManifest(
            survey_id=survey_id,
            survey_identifier_ok=True,
            folder_context="master",
            files=[record],
            subfolder_files={},
            readme_present=True,
        )
        out = blocking_mod.evaluate(
            manifest,
            {result.file_name: result},
            {"final_names": {}, "destinations": {}, "collisions": [], "checks": {}},
            self.c,
        )
        return out.per_file[result.file_name]

    def test_null_descriptor_on_a_prefixed_type_is_blocked(self):
        # Without this the assembled name is GEO_2024_LFS_AR- , which passes the
        # well-formed pattern and files itself with no free-text detail at all.
        codes = self.evaluate(ClassifyResult(
            file_name="no_descriptor.pdf", readability_status="machine_readable",
            type_code="annual_report", destination="Technical",
            descriptor=None, certainty="sure",
        ))
        self.assertIn("descriptor_undeterminable", codes)
        self.assertEqual(
            self.c.blocking_action("descriptor_undeterminable"), "route_to_human_review"
        )

    def test_blank_descriptor_counts_as_missing(self):
        codes = self.evaluate(ClassifyResult(
            file_name="blank.pdf", readability_status="machine_readable",
            type_code="questionnaire", descriptor="   ", certainty="sure",
        ))
        self.assertIn("descriptor_undeterminable", codes)

    def test_other_needs_no_descriptor(self):
        # Its Other-## number IS the detail part; it never takes a descriptor.
        codes = self.evaluate(ClassifyResult(
            file_name="odd.pdf", readability_status="machine_readable",
            type_code="other", destination="Technical", descriptor=None,
            certainty="sure",
        ))
        self.assertNotIn("descriptor_undeterminable", codes)

    def test_a_real_descriptor_is_not_blocked(self):
        codes = self.evaluate(ClassifyResult(
            file_name="ok.pdf", readability_status="machine_readable",
            type_code="annual_report", descriptor="Main", certainty="sure",
        ))
        self.assertEqual(codes, [])

    def test_unknown_type_raises_classified_unknown_without_the_model_saying_so(self):
        codes = self.evaluate(ClassifyResult(
            file_name="mystery.pdf", readability_status="machine_readable",
            type_code="unknown", certainty="review", blocking_flags=[],
        ))
        self.assertIn("classified_unknown", codes)

    def test_a_volunteered_flag_is_not_duplicated(self):
        codes = self.evaluate(ClassifyResult(
            file_name="mystery.pdf", readability_status="machine_readable",
            type_code="unknown", certainty="review",
            blocking_flags=["classified_unknown"],
        ))
        self.assertEqual(codes.count("classified_unknown"), 1)

    def test_a_wrong_survey_identifier_echo_is_caught(self):
        # The filename is built from the manifest, so a wrong echo can never
        # reach a name - but it is the one free cross-check the echo buys.
        codes = self.evaluate(ClassifyResult(
            file_name="stranger.pdf", readability_status="machine_readable",
            type_code="annual_report", descriptor="Main", certainty="sure",
            survey_identifier="ARM_2014_HIES",
        ))
        self.assertIn("file_unrelated_to_survey", codes)
        self.assertEqual(
            self.c.blocking_action("file_unrelated_to_survey"), "route_to_human_review"
        )

    def test_a_matching_echo_is_silent(self):
        codes = self.evaluate(ClassifyResult(
            file_name="ours.pdf", readability_status="machine_readable",
            type_code="annual_report", descriptor="Main", certainty="sure",
            survey_identifier="GEO_2024_LFS",
        ))
        self.assertEqual(codes, [])

    def test_a_null_echo_says_nothing(self):
        codes = self.evaluate(ClassifyResult(
            file_name="quiet.pdf", readability_status="machine_readable",
            type_code="annual_report", descriptor="Main", certainty="sure",
            survey_identifier=None, survey_identifier_determined=False,
        ))
        self.assertNotIn("file_unrelated_to_survey", codes)


if __name__ == "__main__":
    unittest.main()

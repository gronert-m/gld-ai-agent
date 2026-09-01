from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import blocking as blocking_mod
from classify import ClassifyResult, DocumentCandidate, DocumentReviewCase, _fields_from_legacy_kind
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

    def test_duplicate_case7_halts(self):
        for name in ("GEO_2024_LFS_isic_codes.pdf", "GEO_2024_LFS_isic_codes_v2.pdf"):
            self.assertIn("duplicate_proposed_filename", self.blocking.per_file[name])
        self.assertIn("duplicate_proposed_filename", self.blocking.batch)
        self.assertEqual(self.c.blocking_action("duplicate_proposed_filename"), "block_batch")
        self.assertTrue(self.blocking.halt)

    def test_target_exists_case8_halts(self):
        codes = self.blocking.per_file["GEO_2024_LFS_occupation_codes.pdf"]
        self.assertIn("target_filename_exists", codes)
        self.assertIn("target_filename_exists", self.blocking.batch)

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

    def test_readme_missing_blocks_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _support.copy_survey_with_parent(Path(tmp), "GEO_2024_LFS_V01_M")
            readme = doc / "Technical" / self.c.readme_filename()
            readme.unlink()
            result = run_read_path.run_read_path(doc, _support.RESPONSES, self.c, RUN_ID, TS)
            self.assertIn("readme_missing", result.blocking.batch)
            self.assertEqual(self.c.blocking_action("readme_missing"), "block_batch")
            self.assertTrue(result.blocking.halt)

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

    def result(
        self,
        file_name: str,
        kind: str | None = None,
        descriptor: str | None = None,
        certainty: str = "sure",
        destination: str | None = None,
        survey_identifier: str | None = None,
        survey_identifier_determined: bool = True,
        blocking_flags: list[str] | None = None,
    ) -> ClassifyResult:
        fields = _fields_from_legacy_kind(kind)
        candidates = []
        outcome = "unknown" if kind == "unknown" else "classified"
        if fields:
            candidates.append(DocumentCandidate(
                candidate_id=f"{file_name}#candidate-1",
                file_name=file_name,
                review_case_id=f"{file_name}#review",
                descriptive_label=descriptor or fields["document_genre"],
                descriptor=descriptor,
                destination=destination,
                certainty=certainty,
                evidence=[{"statement": "test"}],
                **fields,
            ))
        case = DocumentReviewCase(
            review_case_id=f"{file_name}#review",
            file_name=file_name,
            readability_status="machine_readable",
            representation_kind="converted_text",
            coverage={"completeness": "complete", "included": [{"kind": "whole_file"}], "truncated": False},
            assessment_outcome=outcome,
            candidates=candidates,
        )
        return ClassifyResult(
            file_name=file_name,
            readability_status="machine_readable",
            review_case=case,
            certainty=certainty,
            survey_identifier=survey_identifier,
            survey_identifier_determined=survey_identifier_determined,
            blocking_flags=blocking_flags or [],
        )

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
        codes = self.evaluate(self.result(
            "no_descriptor.pdf", kind="annual_report", destination="Technical",
            descriptor=None, certainty="sure",
        ))
        self.assertIn("descriptor_undeterminable", codes)
        self.assertEqual(
            self.c.blocking_action("descriptor_undeterminable"), "route_to_human_review"
        )

    def test_blank_descriptor_counts_as_missing(self):
        codes = self.evaluate(self.result("blank.pdf", kind="questionnaire", descriptor="   "))
        self.assertIn("descriptor_undeterminable", codes)

    def test_other_needs_no_descriptor(self):
        # Its Other-## number IS the detail part; it never takes a descriptor.
        codes = self.evaluate(self.result("odd.pdf", kind="other", destination="Technical"))
        self.assertNotIn("descriptor_undeterminable", codes)

    def test_a_real_descriptor_is_not_blocked(self):
        codes = self.evaluate(self.result("ok.pdf", kind="annual_report", descriptor="Main"))
        self.assertEqual(codes, [])

    def test_unknown_type_raises_classified_unknown_without_the_model_saying_so(self):
        codes = self.evaluate(self.result("mystery.pdf", kind="unknown", certainty="review"))
        self.assertIn("classified_unknown", codes)

    def test_a_volunteered_flag_is_not_duplicated(self):
        codes = self.evaluate(self.result(
            "mystery.pdf", kind="unknown", certainty="review",
            blocking_flags=["classified_unknown"],
        ))
        self.assertEqual(codes.count("classified_unknown"), 1)

    def test_a_wrong_survey_identifier_echo_is_caught(self):
        # The filename is built from the manifest, so a wrong echo can never
        # reach a name - but it is the one free cross-check the echo buys.
        codes = self.evaluate(self.result(
            "stranger.pdf", kind="annual_report", descriptor="Main",
            survey_identifier="ARM_2014_HIES",
        ))
        self.assertIn("file_unrelated_to_survey", codes)
        self.assertEqual(
            self.c.blocking_action("file_unrelated_to_survey"), "route_to_human_review"
        )

    def test_a_matching_echo_is_silent(self):
        codes = self.evaluate(self.result(
            "ours.pdf", kind="annual_report", descriptor="Main",
            survey_identifier="GEO_2024_LFS",
        ))
        self.assertEqual(codes, [])

    def test_a_null_echo_says_nothing(self):
        codes = self.evaluate(self.result(
            "quiet.pdf", kind="annual_report", descriptor="Main",
            survey_identifier=None, survey_identifier_determined=False,
        ))
        self.assertNotIn("file_unrelated_to_survey", codes)


if __name__ == "__main__":
    unittest.main()

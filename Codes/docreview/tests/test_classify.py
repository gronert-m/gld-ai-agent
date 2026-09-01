from __future__ import annotations

import copy
import unittest

import _support
_support.ensure_fixtures()

import classify
from contracts import load_contracts


class TestClassify(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()
        cls.responses = classify.load_responses(_support.RESPONSES)

    def test_valid_response_returns_parts(self):
        result = classify.classify(
            "GEO_2024_LFS_household_questionnaire.pdf", "machine_readable",
            self.responses, self.contracts,
        )
        self.assertTrue(result.schema_valid)
        self.assertFalse(result.unreadable)
        candidate = result.primary_candidate
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.document_genre, "questionnaire")
        self.assertEqual(candidate.destination, "Questionnaires")
        self.assertEqual(candidate.descriptor, "Household")
        self.assertEqual(candidate.evidence[0]["supports_property"], "document_genre")
        self.assertEqual(result.certainty, "sure")
        self.assertEqual(result.blocking_flags, [])

    def test_smuggled_proposed_file_name_fails(self):
        bad = copy.deepcopy(self.responses)
        bad["GEO_2024_LFS_household_questionnaire.pdf"]["proposed_file_name"] = "nope.pdf"
        result = classify.classify(
            "GEO_2024_LFS_household_questionnaire.pdf", "machine_readable",
            bad, self.contracts,
        )
        self.assertFalse(result.schema_valid)
        self.assertIn("schema_validation_failed", result.blocking_flags)

    def test_unreadable_short_circuit_without_response(self):
        # No response entry needed for an unreadable file.
        result = classify.classify("encrypted.pdf", "encrypted", self.responses, self.contracts)
        self.assertTrue(result.unreadable)
        self.assertEqual(result.review_case.assessment_outcome, "not_assessed")
        self.assertEqual(result.candidates, [])
        # Nobody judged the file, so there is no judgment to rate: not_applicable,
        # not review. review means we looked and hesitated.
        self.assertEqual(result.certainty, "not_applicable")
        self.assertIn("file_unreadable", result.blocking_flags)

    def test_model_blocking_flag_surfaced(self):
        result = classify.classify(
            "report_with_questionnaire_inside.pdf", "machine_readable",
            self.responses, self.contracts,
        )
        self.assertIn("file_bundles_multiple_documents", result.blocking_flags)

    def test_missing_response_for_readable_file_raises(self):
        with self.assertRaises(KeyError):
            classify.classify("no_such_file.pdf", "machine_readable", self.responses, self.contracts)

    def test_missing_response_is_also_a_provider_error(self):
        # So the CLI prints "the classifier failed; nothing was written" instead
        # of a raw traceback. Both, because KeyError is what callers catch today.
        import response_provider
        with self.assertRaises(response_provider.ProviderError):
            classify.classify("no_such_file.pdf", "machine_readable",
                              self.responses, self.contracts)


class TestCertaintyIsSetByCode(unittest.TestCase):
    """review_table.yaml: certainty is set by plain code, not passed through.

    Certainty is three values, never a number: sure, review, not_applicable.
    An unreadable file is ALWAYS not_applicable (nothing was judged) and an
    Unknown classification is NEVER sure. The schema only enforces the
    unreadable half - "unknown" + "sure" validates - so the downgrade to
    ``review`` has to happen in code. A model saying it cannot tell what a file
    is, confidently, must not read as sure anywhere downstream.
    """

    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def answer(self, **overrides):
        base = {
            "current_file_name": "x.pdf",
            "readability_status": "machine_readable",
            "survey_identifier_determined": True,
            "survey_identifier": "GEO_2024_LFS",
            "destination": None,
            "type_code": "unknown",
            "descriptor": None,
            "certainty": "sure",
            "evidence": [{"finding": "Cannot tell what this is."}],
        }
        base.update(overrides)
        return {"x.pdf": base}

    def test_unknown_with_certainty_sure_is_downgraded_to_review(self):
        responses = self.answer()
        # The frozen schema really does accept this pair; that is the gap.
        self.contracts.validate_classifier_output(
            classify.normalize_response(responses["x.pdf"])
        )
        result = classify.classify("x.pdf", "machine_readable", responses, self.contracts)
        self.assertEqual(result.review_case.assessment_outcome, "unknown")
        # review, not not_applicable: the model DID read the file and still
        # could not choose. That is a judgment, just not a confident one.
        self.assertEqual(result.certainty, "review")

    def test_unknown_with_not_applicable_keeps_not_applicable(self):
        # not_applicable is the weaker claim of the two, so it stands: the code
        # correction only ever lowers "sure", it never raises anything.
        responses = self.answer(certainty="not_applicable")
        result = classify.classify("x.pdf", "machine_readable", responses, self.contracts)
        self.assertEqual(result.certainty, "not_applicable")

    def test_unknown_with_review_is_left_alone(self):
        responses = self.answer(certainty="review")
        result = classify.classify("x.pdf", "machine_readable", responses, self.contracts)
        self.assertEqual(result.certainty, "review")

    def test_a_review_answer_survives_for_a_normal_type(self):
        # The value the risk gate leans on: a low-risk type saying "review" must
        # arrive at the gate as "review", not be rounded to anything else.
        responses = self.answer(
            type_code="annual_report", destination="Technical", descriptor="Main",
            certainty="review",
        )
        result = classify.classify("x.pdf", "machine_readable", responses, self.contracts)
        self.assertEqual(result.certainty, "review")

    def test_a_schema_failure_is_not_applicable(self):
        # An unusable answer means we hold no judgment about the file at all.
        responses = self.answer()
        responses["x.pdf"]["proposed_file_name"] = "the_model_named_it.pdf"
        result = classify.classify("x.pdf", "machine_readable", responses, self.contracts)
        self.assertFalse(result.schema_valid)
        self.assertEqual(result.certainty, "not_applicable")

    def test_the_dataclass_default_never_files_itself(self):
        # A result nobody filled in must not be filable by accident.
        self.assertEqual(classify.ClassifyResult("x.pdf", "machine_readable").certainty,
                         "not_applicable")

    def test_a_normal_answer_keeps_its_certainty(self):
        responses = self.answer(
            type_code="annual_report", destination="Technical", descriptor="Main"
        )
        result = classify.classify("x.pdf", "machine_readable", responses, self.contracts)
        self.assertEqual(result.certainty, "sure")


if __name__ == "__main__":
    unittest.main()

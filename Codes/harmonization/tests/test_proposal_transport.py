"""Tests for the model proposal transport boundary."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import proposal_transport as transport
from test_schema_catalog import age_exact


class ProposalTransportTests(unittest.TestCase):
    def envelope(self, proposal=None):
        proposal = proposal or age_exact()
        return {
            "variable": proposal["variable"],
            "proposal": proposal,
        }

    def test_transport_schema_is_small_and_variable_specific(self):
        schema = transport.tool_schema("age")
        self.assertEqual(schema["name"], "submit_variable_proposal")
        input_schema = schema["input_schema"]
        self.assertEqual(input_schema["properties"]["variable"]["enum"], ["age"])
        self.assertEqual(set(input_schema["properties"]), {"variable", "proposal"})
        self.assertFalse(input_schema["additionalProperties"])

    def test_every_active_variable_has_a_transport_schema_and_full_schema(self):
        paths = sorted((transport.schema_catalog.ROOT / "output schema").glob("output_*.json"))
        self.assertEqual(len(paths), 62)
        for path in paths:
            variable = path.stem.removeprefix("output_")
            with self.subTest(variable=variable):
                self.assertEqual(
                    transport.tool_schema(variable)["input_schema"]["properties"]["variable"]["enum"],
                    [variable],
                )
                self.assertEqual(transport.load_output_schema(variable)["properties"]["variable"]["const"], variable)

    def test_valid_submission_is_locally_validated(self):
        proposal = age_exact()
        decoded, result = transport.decode_submission(
            json.dumps(self.envelope(proposal)),
            expected_variable="age",
            available_columns=["raw_value"],
            expected_input_revision=proposal["input_revision"],
        )
        self.assertEqual(decoded, proposal)
        self.assertTrue(result["schema_valid"])
        self.assertTrue(result["assembly_columns_checked"])

    def test_rejects_wrong_variable_in_envelope_or_body(self):
        envelope = self.envelope()
        envelope["variable"] = "male"
        with self.assertRaisesRegex(transport.ProposalTransportError, "expected 'age'"):
            transport.decode_submission(envelope, expected_variable="age")
        envelope = self.envelope()
        envelope["proposal"]["variable"] = "male"
        with self.assertRaisesRegex(transport.ProposalTransportError, "does not match"):
            transport.decode_submission(envelope, expected_variable="age")

    def test_rejects_stale_revision_and_missing_assembly_source(self):
        proposal = age_exact()
        stale = copy.deepcopy(proposal["input_revision"])
        stale["assembled_dataset"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(transport.ProposalTransportError, "different assembly"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                expected_input_revision=stale,
            )
        with self.assertRaisesRegex(transport.ProposalTransportError, "absent"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                available_columns=["another_column"],
            )

    def test_rejects_duplicate_keys_extra_envelope_keys_and_nonfinite_numbers(self):
        with self.assertRaisesRegex(transport.ProposalTransportError, "Duplicate JSON key"):
            transport.decode_submission(
                '{"variable":"age","variable":"age","proposal":{}}',
                expected_variable="age",
            )
        envelope = self.envelope()
        envelope["extra"] = True
        with self.assertRaisesRegex(transport.ProposalTransportError, "unexpected extra"):
            transport.decode_submission(envelope, expected_variable="age")
        envelope = self.envelope()
        envelope["proposal"]["evidence"][0]["page"] = float("nan")
        with self.assertRaisesRegex(transport.ProposalTransportError, "Non-finite"):
            transport.decode_submission(envelope, expected_variable="age")

    def test_rejects_oversized_or_non_object_payloads(self):
        with self.assertRaisesRegex(transport.ProposalTransportError, "exceeds"):
            transport.decode_submission(
                {"variable": "age", "proposal": {"padding": "x" * 100}},
                expected_variable="age",
                max_proposal_bytes=10,
            )
        with self.assertRaisesRegex(transport.ProposalTransportError, "JSON object"):
            transport.decode_submission(
                {"variable": "age", "proposal": []},
                expected_variable="age",
            )

    def test_unknown_variable_has_no_tool(self):
        with self.assertRaisesRegex(transport.ProposalTransportError, "Unknown active"):
            transport.tool_schema("not_a_gld_variable")


if __name__ == "__main__":
    unittest.main()

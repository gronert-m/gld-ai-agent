"""Tests for the model proposal transport boundary."""
import copy
from collections.abc import Mapping
import json
from pathlib import Path
import subprocess
import sys
import traceback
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

    def decode(self, arguments, **kwargs):
        proposal = kwargs.pop("proposal", None) or age_exact()
        return transport.decode_submission(
            arguments,
            expected_variable=kwargs.pop("expected_variable", "age"),
            expected_input_revision=kwargs.pop(
                "expected_input_revision", proposal["input_revision"]
            ),
            available_columns=kwargs.pop("available_columns", ["raw_value"]),
            **kwargs,
        )

    def test_transport_schema_is_small_and_variable_specific(self):
        schema = transport.tool_schema("age")
        self.assertEqual(schema["name"], "submit_variable_proposal")
        input_schema = schema["input_schema"]
        self.assertEqual(input_schema["properties"]["variable"]["enum"], ["age"])
        self.assertEqual(set(input_schema["properties"]), {"variable", "proposal"})
        self.assertFalse(input_schema["additionalProperties"])

    def test_every_active_variable_has_a_transport_schema_and_full_schema(self):
        paths = sorted((transport.schema_catalog.ROOT / "output schema").glob("output_*.json"))
        active = set(transport.schema_catalog.catalog_scopes()["active"])
        self.assertEqual(
            {path.stem.removeprefix("output_") for path in paths}, active
        )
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
        decoded, result = self.decode(
            json.dumps(self.envelope(proposal)),
            proposal=proposal,
        )
        self.assertEqual(decoded, proposal)
        self.assertTrue(result["schema_valid"])
        self.assertTrue(result["assembly_columns_checked"])

    def test_rejects_wrong_variable_in_envelope_or_body(self):
        envelope = self.envelope()
        envelope["variable"] = "male"
        with self.assertRaisesRegex(transport.ProposalTransportError, "expected 'age'"):
            self.decode(envelope)
        envelope = self.envelope()
        envelope["proposal"]["variable"] = "male"
        with self.assertRaisesRegex(transport.ProposalTransportError, "does not match"):
            self.decode(envelope)

    def test_rejects_stale_revision_and_missing_assembly_source(self):
        proposal = age_exact()
        stale = copy.deepcopy(proposal["input_revision"])
        stale["assembled_dataset"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(transport.ProposalTransportError, "different assembly"):
            self.decode(
                self.envelope(proposal),
                expected_input_revision=stale,
            )
        with self.assertRaisesRegex(transport.ProposalTransportError, "authoritative local"):
            self.decode(
                self.envelope(proposal),
                available_columns=["another_column"],
            )

    def test_trusted_revision_and_column_inventory_are_mandatory(self):
        proposal = age_exact()
        with self.assertRaisesRegex(transport.ProposalTransportError, "revision is required"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                available_columns=["raw_value"],
            )
        with self.assertRaisesRegex(transport.ProposalTransportError, "column inventory"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                expected_input_revision=proposal["input_revision"],
            )

    def test_rejects_duplicate_keys_extra_envelope_keys_and_nonfinite_numbers(self):
        with self.assertRaisesRegex(transport.ProposalTransportError, "Duplicate JSON key"):
            self.decode(
                '{"variable":"age","variable":"age","proposal":{}}',
            )
        envelope = self.envelope()
        envelope["extra"] = True
        with self.assertRaisesRegex(transport.ProposalTransportError, "unexpected extra"):
            self.decode(envelope)
        envelope = self.envelope()
        envelope["proposal"]["evidence"][0]["page"] = float("nan")
        with self.assertRaisesRegex(transport.ProposalTransportError, "Non-finite"):
            self.decode(envelope)

    def test_rejects_oversized_or_non_object_payloads(self):
        with self.assertRaisesRegex(transport.ProposalTransportError, "exceeds"):
            self.decode(
                {"variable": "age", "proposal": {"padding": "x" * 100}},
                max_proposal_bytes=10,
            )
        with self.assertRaisesRegex(transport.ProposalTransportError, "JSON object"):
            self.decode(
                {"variable": "age", "proposal": []},
            )

    def test_validation_error_does_not_echo_private_values(self):
        envelope = self.envelope()
        secret = "private-questionnaire-text-do-not-echo"
        envelope["proposal"]["survey_id"] = secret
        envelope["proposal"]["schema_version"] = {"invalid": secret}
        with self.assertRaises(transport.ProposalTransportError) as caught:
            self.decode(envelope)
        self.assertNotIn(secret, str(caught.exception))
        self.assertIn("ValidationError", str(caught.exception))

    def test_validation_error_detaches_private_exception_chain_and_traceback_locals(self):
        envelope = self.envelope()
        secret = "private-questionnaire-text-chain-and-locals"
        envelope["proposal"]["schema_version"] = {"private": secret}
        try:
            self.decode(envelope)
        except transport.ProposalTransportError as error:
            self.assertIsNone(error.__cause__)
            self.assertIsNone(error.__context__)
            self.assertNotIn(secret, "".join(traceback.format_exception(error)))

            frame = error.__traceback__
            transport_locals = []
            while frame is not None:
                if Path(frame.tb_frame.f_code.co_filename).name == "proposal_transport.py":
                    transport_locals.append(repr(frame.tb_frame.f_locals))
                frame = frame.tb_next
            self.assertTrue(transport_locals)
            self.assertNotIn(secret, "\n".join(transport_locals))
        else:
            self.fail("Invalid private proposal was accepted")

    def test_hostile_mapping_cannot_forge_a_safe_transport_message(self):
        secret = "private-value-raised-by-hostile-mapping"

        class HostileMapping(Mapping):
            def __getitem__(self, key):
                raise KeyError(key)

            def __iter__(self):
                raise transport.ProposalTransportError(secret)

            def __len__(self):
                return 1

        try:
            self.decode(HostileMapping())
        except transport.ProposalTransportError as error:
            self.assertNotIn(secret, str(error))
            self.assertIsNone(error.__cause__)
            self.assertIsNone(error.__context__)
        else:
            self.fail("Hostile mapping was accepted")

    def test_hostile_numbers_and_nesting_are_wrapped(self):
        huge = "9" * 5000
        raw = '{"variable":"age","proposal":{"number":' + huge + "}}"
        with self.assertRaises(transport.ProposalTransportError):
            self.decode(raw)
        nested = None
        for _ in range(110):
            nested = [nested]
        with self.assertRaisesRegex(transport.ProposalTransportError, "nesting limit"):
            self.decode({"variable": "age", "proposal": {"nested": nested}})

    def test_package_import_works_from_repository_root(self):
        repo = Path(__file__).resolve().parents[3]
        run = subprocess.run(
            [sys.executable, "-c", "from Codes.harmonization import proposal_transport"],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_unknown_variable_has_no_tool(self):
        with self.assertRaisesRegex(transport.ProposalTransportError, "Unknown active"):
            transport.tool_schema("not_a_gld_variable")
        for variable in ("educat4", "educat_isced"):
            with self.subTest(variable=variable):
                with self.assertRaisesRegex(
                    transport.ProposalTransportError, "Unknown active"
                ):
                    transport.tool_schema(variable)


if __name__ == "__main__":
    unittest.main()

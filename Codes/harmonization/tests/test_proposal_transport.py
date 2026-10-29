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
            expected_shared_payload_sha256=kwargs.pop(
                "expected_shared_payload_sha256",
                proposal["shared_payload_sha256"],
            ),
            proposal_schema=kwargs.pop(
                "proposal_schema",
                transport.load_output_schema(proposal["variable"]),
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

    def test_section_and_repair_tools_have_stable_allowed_variable_enums(self):
        submit = transport.section_tool_schema(["age", "male"])
        repair = transport.repair_tool_schema(["age", "male"])
        self.assertEqual(
            submit["input_schema"]["properties"]["variable"]["enum"],
            ["age", "male"],
        )
        self.assertEqual(repair["name"], "repair_variable_proposal")
        self.assertEqual(
            repair["input_schema"]["properties"]["variable"]["enum"],
            ["age", "male"],
        )
        self.assertEqual(
            repair["input_schema"]["properties"]["patch"]["items"]
            ["properties"]["op"]["enum"],
            ["add", "replace", "remove"],
        )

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

    def test_questionnaire_citations_are_not_checked_against_the_manifest(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F10: a
        # citation changes no number. The page reader skips a bad citation
        # and the quote check shows it as missing evidence.
        proposal = json.loads((
            Path(__file__).parent / "schema_fixtures" / "lstatus-routing.json"
        ).read_text(encoding="utf-8"))
        proposal["evidence"][0] = {
            "id": "e1", "kind": "questionnaire",
            "reference": "synthetic-form:Q1", "page": 1,
            "quote": "Question wording",
        }
        envelope = self.envelope(proposal)
        decoded, result = transport.decode_submission(
            envelope,
            expected_variable="lstatus",
            proposal_schema=transport.load_output_schema("lstatus"),
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            available_columns=["q1", "q2"],
            questionnaire_documents={"synthetic-form": 1},
        )
        self.assertEqual(proposal, decoded)
        self.assertNotIn("questionnaire_locations_checked", result)

        for reference, page in (
            ("invented-document:Q999", 1),
            ("synthetic-form:Q1", 999),
        ):
            with self.subTest(reference=reference, page=page):
                cited = copy.deepcopy(proposal)
                cited["evidence"][0]["reference"] = reference
                cited["evidence"][0]["page"] = page
                decoded, result = transport.decode_submission(
                    self.envelope(cited),
                    expected_variable="lstatus",
                    proposal_schema=transport.load_output_schema("lstatus"),
                    expected_input_revision=cited["input_revision"],
                    expected_shared_payload_sha256=(
                        cited["shared_payload_sha256"]
                    ),
                    expected_survey_id=cited["survey_id"],
                    expected_row_unit="person",
                    available_columns=["q1", "q2"],
                    questionnaire_documents={"synthetic-form": 1},
                )
                self.assertEqual(cited, decoded)
                self.assertNotIn("questionnaire_locations_checked", result)

    def test_proposal_dependencies_are_bound_to_approved_revisions(self):
        proposal = json.loads((
            Path(__file__).parent / "schema_fixtures" / "lstatus-routing.json"
        ).read_text(encoding="utf-8"))
        proposal["dependencies"] = ["age"]
        proposal["dependency_revisions"] = {"age": "f" * 64}
        common = {
            "expected_variable": "lstatus",
            "expected_input_revision": proposal["input_revision"],
            "expected_shared_payload_sha256": proposal["shared_payload_sha256"],
            "proposal_schema": transport.load_output_schema("lstatus"),
            "expected_survey_id": proposal["survey_id"],
            "expected_row_unit": "person",
            "available_columns": ["q1", "q2"],
            "questionnaire_documents": {"synthetic-form": 1},
        }
        with self.assertRaisesRegex(
                transport.ProposalTransportError, "without an approved result"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_dependency_revisions={},
                **common,
            )
        with self.assertRaisesRegex(
                transport.ProposalTransportError, "do not match"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_dependency_revisions={"age": "e" * 64},
                **common,
            )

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

    def test_rejects_stale_shared_payload_revision(self):
        proposal = age_exact()
        with self.assertRaisesRegex(
                transport.ProposalTransportError, "different shared payload"):
            self.decode(
                self.envelope(proposal),
                expected_shared_payload_sha256="d" * 64,
            )

        decoded, result = self.decode(self.envelope(proposal))
        self.assertEqual(proposal, decoded)
        self.assertTrue(result["schema_valid"])

    def test_trusted_revision_and_column_inventory_are_mandatory(self):
        proposal = age_exact()
        with self.assertRaisesRegex(transport.ProposalTransportError, "revision is required"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                proposal_schema=transport.load_output_schema("age"),
                available_columns=["raw_value"],
            )
        with self.assertRaisesRegex(transport.ProposalTransportError, "column inventory"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                proposal_schema=transport.load_output_schema("age"),
                expected_input_revision=proposal["input_revision"],
                expected_shared_payload_sha256=(
                    proposal["shared_payload_sha256"]
                ),
            )
        with self.assertRaisesRegex(
                transport.ProposalTransportError, "shared-payload revision"):
            transport.decode_submission(
                self.envelope(proposal),
                expected_variable="age",
                proposal_schema=transport.load_output_schema("age"),
                expected_input_revision=proposal["input_revision"],
                available_columns=["raw_value"],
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


class ProposalDraftSessionTests(unittest.TestCase):
    def session(self):
        proposal = age_exact()
        return transport.ProposalDraftSession(
            expected_variable="age",
            proposal_schema=transport.load_output_schema("age"),
            available_columns=["raw_value"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
        )

    @staticmethod
    def envelope(proposal):
        return {"variable": "age", "proposal": proposal}

    @staticmethod
    def repair(revision, patch, variable="age"):
        return {
            "variable": variable,
            "base_revision": revision,
            "patch": patch,
        }

    def test_invalid_full_draft_can_be_repaired_without_resending_it(self):
        session = self.session()
        invalid = age_exact()
        domain = invalid.pop("domain")
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(self.envelope(invalid))
        self.assertEqual(caught.exception.base_revision, 1)
        self.assertTrue(caught.exception.locations)
        self.assertTrue(all(location.startswith("/")
                            for location in caught.exception.locations))
        self.assertIn("/domain", caught.exception.locations)
        self.assertTrue(session.has_draft)
        self.assertFalse(session.is_valid)
        with self.assertRaisesRegex(transport.ProposalTransportError, "not passed"):
            session.accepted()

        proposal, validation = session.repair(
            self.repair(
                caught.exception.base_revision,
                [{"op": "add", "path": "/domain", "value": domain}],
            )
        )
        self.assertTrue(session.is_valid)
        self.assertEqual(session.revision, 2)
        self.assertEqual(proposal, age_exact())
        self.assertTrue(validation["schema_valid"])

        # Results are defensive copies and cannot mutate the retained draft.
        proposal["domain"]["unit"] = "days"
        self.assertEqual(session.accepted()[0]["domain"]["unit"], "years")

    # CHANGED (2026-10-27, check audit): the test asserted that a proposal
    # with no question is refused at /questions when the task requires
    # questionnaire evidence. The rule gives a flag now (item PC-11, owner:
    # "checks flag, never block"): the proposal is accepted, and one
    # limitation of the fill flags it. The test name says the new rule.
    def test_required_questionnaire_evidence_gives_a_flag_when_it_is_missing(self):
        proposal = age_exact()
        session = transport.ProposalDraftSession(
            expected_variable="age",
            proposal_schema=transport.load_output_schema("age"),
            available_columns=["raw_value"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            questionnaire_documents={"household-form": 10},
            require_questionnaire_evidence=True,
        )
        accepted, _validation = session.submit(self.envelope(proposal))
        self.assertEqual([{"affected_refs": [], "issue": transport.NO_QUESTION_FLAG,
                           "needed_evidence": transport.FILL_FLAG_EVIDENCE}],
                         accepted["limitations"])

    def test_required_questionnaire_routes_need_matched_source_bindings(self):
        proposal = json.loads((
            Path(__file__).parent / "schema_fixtures" / "lstatus-routing.json"
        ).read_text(encoding="utf-8"))
        for binding in proposal["bindings"]:
            binding.update(status="missing", source_ids=[], code_map=[])
        session = transport.ProposalDraftSession(
            expected_variable="lstatus",
            proposal_schema=transport.load_output_schema("lstatus"),
            available_columns=["q1", "q2"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            questionnaire_documents={"synthetic-form": 1},
            require_questionnaire_evidence=True,
        )
        envelope = {"variable": "lstatus", "proposal": proposal}
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(envelope)
        self.assertIn("/bindings", caught.exception.locations)

    def test_any_base_revision_is_accepted_and_a_wrong_variable_is_refused(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F3: an
        # attempt has one draft, so any base_revision is accepted.
        session = self.session()
        invalid = age_exact()
        invalid["domain"]["unit"] = "months"
        with self.assertRaises(transport.ProposalRepairRequired):
            session.submit(self.envelope(invalid))
        with self.assertRaisesRegex(transport.ProposalTransportError, "expected 'age'"):
            session.repair(
                self.repair(
                    1,
                    [{"op": "replace", "path": "/domain/unit", "value": "years"}],
                    variable="male",
                )
            )
        self.assertEqual(session.revision, 1)
        self.assertFalse(session.is_valid)
        proposal, validation = session.repair(
            self.repair(
                99,
                [{"op": "replace", "path": "/domain/unit", "value": "years"}],
            )
        )
        self.assertEqual(session.revision, 2)
        self.assertTrue(session.is_valid)
        self.assertEqual(age_exact(), proposal)
        self.assertTrue(validation["schema_valid"])

    def invalid_session(self):
        """A session that holds an invalid age draft (unit "months")."""
        session = self.session()
        invalid = age_exact()
        invalid["domain"]["unit"] = "months"
        with self.assertRaises(transport.ProposalRepairRequired):
            session.submit(self.envelope(invalid))
        return session

    def test_malformed_and_unsafe_patches_are_rejected(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled, "if they are
        # not important or add little value, then lets just remove". F6: the
        # session refuses a repair without an invalid draft, so this test
        # starts from an invalid draft. F2: a patch of an identity field is
        # accepted and refilled. F4: an overlap is no longer a reason to
        # refuse a patch (see PatchTests).
        invalid_patches = [
            [{"op": "move", "path": "/domain/unit"}],
            [{"op": "replace", "path": "domain/unit", "value": "years"}],
            [{"op": "replace", "path": "/domain/~2unit", "value": "years"}],
            [{"op": "add", "path": "/domain/__proto__/x", "value": 1}],
        ]
        for patch in invalid_patches:
            with self.subTest(patch=patch):
                session = self.invalid_session()
                with self.assertRaises(transport.ProposalTransportError):
                    session.repair(self.repair(1, patch))
                self.assertEqual(session.revision, 1)
                self.assertFalse(session.is_valid)

    def test_operation_fields_array_locations_and_nonfinite_values_are_checked(self):
        # CHANGED (2026-09-29, check cleanup): the owner ruled on group 1, "i
        # think we need to fix them". F5: a value field on remove is ignored.
        # The test starts from an invalid draft, because the session refuses
        # a repair of a valid draft.
        invalid_patches = [
            [{"op": "replace", "path": "/domain/unit"}],
            [{"op": "replace", "path": "/limitations/01", "value": {}}],
            [{"op": "replace", "path": "/domain/unit", "value": float("nan")}],
        ]
        for patch in invalid_patches:
            with self.subTest(patch=patch):
                session = self.invalid_session()
                with self.assertRaises(transport.ProposalTransportError):
                    session.repair(self.repair(1, patch))
                self.assertEqual(session.revision, 1)

    def test_complete_patched_result_is_validated_and_can_be_repaired_again(self):
        session = self.session()
        invalid = age_exact()
        invalid["domain"]["unit"] = "months"
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(self.envelope(invalid))
        with self.assertRaises(transport.ProposalRepairRequired) as second:
            session.repair(
                self.repair(
                    caught.exception.base_revision,
                    [{"op": "replace", "path": "/domain/unit", "value": "days"}],
                )
            )
        self.assertEqual(second.exception.base_revision, 2)
        self.assertFalse(session.is_valid)
        self.assertNotIn("days", str(second.exception))
        proposal, validation = session.repair(
            self.repair(
                2,
                [{"op": "replace", "path": "/domain/unit", "value": "years"}],
            )
        )
        self.assertEqual(proposal["domain"]["unit"], "years")
        self.assertTrue(validation["schema_valid"])

    def test_every_schema_error_is_reported_in_one_answer(self):
        # New (2026-09-29, lstatus MVP): one answer names every schema error,
        # so one repair fixes them all.
        session = self.session()
        invalid = age_exact()
        domain = invalid.pop("domain")
        invalid["limitations"] = "none"
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(self.envelope(invalid))
        self.assertGreaterEqual(caught.exception.error_count, 2)
        self.assertIn("/domain", caught.exception.locations)
        self.assertIn("/limitations", caught.exception.locations)
        self.assertIn("places", str(caught.exception))
        proposal, validation = session.repair(self.repair(
            caught.exception.base_revision,
            [{"op": "add", "path": "/domain", "value": domain},
             {"op": "replace", "path": "/limitations", "value": []}],
        ))
        self.assertEqual(age_exact(), proposal)
        self.assertTrue(validation["schema_valid"])

    def test_a_repair_anywhere_is_validated_again(self):
        # CHANGED (2026-09-29, data logic): the owner approved the spec
        # addendum that removes the rule that a patch may change only the
        # reported locations, because the full proposal is validated again
        # after each patch. A patch outside the reported location is applied,
        # and the complete draft is checked again. The draft still lacks
        # /domain, so the repair asks for another repair.
        session = self.session()
        invalid = age_exact()
        invalid.pop("domain")
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(self.envelope(invalid))
        with self.assertRaises(transport.ProposalRepairRequired):
            session.repair(self.repair(
                caught.exception.base_revision,
                [{"op": "replace", "path": "/status", "value": "partial"}],
            ))
        self.assertEqual(2, session.revision)
        self.assertFalse(session.is_valid)

    def test_repair_has_its_own_small_byte_limit(self):
        proposal = age_exact()
        session = transport.ProposalDraftSession(
            expected_variable="age",
            proposal_schema=transport.load_output_schema("age"),
            available_columns=["raw_value"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            max_patch_bytes=100,
        )
        invalid = age_exact()
        invalid.pop("domain")
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(self.envelope(invalid))
        with self.assertRaisesRegex(transport.ProposalTransportError,
                                    "Patch exceeds"):
            session.repair(self.repair(
                caught.exception.base_revision,
                [{"op": "add", "path": "/domain",
                  "value": {"padding": "x" * 200}}],
            ))

    def test_remove_operation_can_clear_an_invalid_extra_field(self):
        session = self.session()
        invalid = age_exact()
        invalid["unexpected_private_field"] = "not echoed"
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            session.submit(self.envelope(invalid))
        proposal, validation = session.repair(
            self.repair(
                caught.exception.base_revision,
                [{"op": "remove", "path": "/unexpected_private_field"}],
            )
        )
        self.assertNotIn("unexpected_private_field", proposal)
        self.assertTrue(validation["schema_valid"])

    def test_bound_invalid_private_values_do_not_enter_public_error_traceback(self):
        session = self.session()
        invalid = age_exact()
        secret = "private-draft-questionnaire-like-text"
        invalid["domain"] = {"private": secret}
        try:
            session.submit(self.envelope(invalid))
        except transport.ProposalRepairRequired as error:
            self.assertNotIn(secret, str(error))
            self.assertIsNone(error.__cause__)
            self.assertIsNone(error.__context__)
            frames = []
            frame = error.__traceback__
            while frame is not None:
                if Path(frame.tb_frame.f_code.co_filename).name == "proposal_transport.py":
                    frames.append(repr(frame.tb_frame.f_locals))
                frame = frame.tb_next
            self.assertNotIn(secret, "\n".join(frames))
        else:
            self.fail("Invalid private proposal was accepted")


if __name__ == "__main__":
    unittest.main()

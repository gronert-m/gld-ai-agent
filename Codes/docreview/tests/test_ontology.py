"""Structural and semantic checks for the docreview ontology contract."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from yaml.constructor import ConstructorError


DOCREVIEW_DIR = Path(__file__).resolve().parents[1]
ONTOLOGY_DIR = DOCREVIEW_DIR / "ontology"
ONTOLOGY_PATH = ONTOLOGY_DIR / "ontology.yaml"
SCHEMA_PATH = ONTOLOGY_DIR / "ontology.schema.json"

EXPECTED_ENTITIES = {
    "SurveyRound",
    "SurveyPackage",
    "File",
    "Document",
    "DocumentOccurrence",
}
EXPECTED_WORKFLOW_RECORDS = {
    "DocReviewRun",
    "IntakeManifest",
    "ReadabilityAssessment",
    "HandoverPacket",
    "ClassificationAssessment",
    "DocumentCandidate",
    "FilingProposal",
    "PolicyFinding",
    "ReviewDecision",
    "FilingActivity",
    "SplitProposal",
    "SplitActivity",
}


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate YAML keys instead of silently taking the last value."""


def construct_unique_mapping(loader, node, deep=False):
    loader.flatten_mapping(node)
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    construct_unique_mapping,
)


def load_contract() -> tuple[dict, dict]:
    ontology = yaml.load(
        ONTOLOGY_PATH.read_text(encoding="utf-8"),
        Loader=UniqueKeyLoader,
    )
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return ontology, schema


def iter_attribute_specs(ontology: dict):
    """Yield paths and specs, including array item declarations."""
    for section in ("structured_values", "entity_types", "workflow_record_types"):
        for type_name, type_spec in ontology[section].items():
            for attr_name, attr_spec in type_spec["attributes"].items():
                path = f"{section}.{type_name}.attributes.{attr_name}"
                yield path, attr_spec
                if "items" in attr_spec:
                    yield f"{path}.items", attr_spec["items"]


class TestOntologyStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ontology, cls.schema = load_contract()

    def test_json_schema_is_valid(self):
        Draft202012Validator.check_schema(self.schema)

    def test_yaml_has_no_duplicate_mapping_keys(self):
        self.assertIsInstance(self.ontology, dict)

    def test_committed_yaml_matches_json_schema(self):
        validator = Draft202012Validator(self.schema)
        errors = sorted(validator.iter_errors(self.ontology), key=lambda error: list(error.path))
        messages = [
            f"{'/'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
            for error in errors
        ]
        self.assertEqual(messages, [], "Ontology schema errors:\n" + "\n".join(messages))

    def test_declares_exact_required_type_sets(self):
        self.assertEqual(self.ontology["metadata"]["status"], "draft")
        self.assertEqual(set(self.ontology["entity_types"]), EXPECTED_ENTITIES)
        self.assertEqual(
            set(self.ontology["workflow_record_types"]),
            EXPECTED_WORKFLOW_RECORDS,
        )

    def test_identity_attributes_exist_and_are_required(self):
        for section in ("entity_types", "workflow_record_types"):
            for type_name, type_spec in self.ontology[section].items():
                with self.subTest(type=f"{section}.{type_name}"):
                    attributes = type_spec["attributes"]
                    for identity_name in type_spec["identity"]:
                        self.assertIn(identity_name, attributes)
                        self.assertTrue(attributes[identity_name]["required"])
                        self.assertEqual(attributes[identity_name]["cardinality"], "1")

    def test_required_attributes_have_nonzero_cardinality(self):
        for path, spec in iter_attribute_specs(self.ontology):
            if "required" not in spec:
                continue
            with self.subTest(attribute=path):
                if spec["required"]:
                    self.assertIn(spec["cardinality"], {"1", "1..*", "2..*"})
                else:
                    self.assertIn(spec["cardinality"], {"0..1", "0..*"})


class TestOntologyReferences(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ontology, _ = load_contract()
        cls.targets = {
            "entity": set(cls.ontology["entity_types"]),
            "workflow": set(cls.ontology["workflow_record_types"]),
            "structured_value": set(cls.ontology["structured_values"]),
            "vocabulary": set(cls.ontology["controlled_vocabularies"]),
        }

    def assert_reference_exists(self, reference: str, path: str):
        namespace, name = reference.split(":", 1)
        self.assertIn(namespace, self.targets, f"Unknown namespace at {path}: {reference}")
        self.assertIn(
            name,
            self.targets[namespace],
            f"Missing reference target at {path}: {reference}",
        )

    def test_all_attribute_references_resolve(self):
        for path, spec in iter_attribute_specs(self.ontology):
            if "reference" in spec:
                with self.subTest(reference=path):
                    self.assert_reference_exists(spec["reference"], path)

    def test_all_relation_endpoints_resolve_to_record_types(self):
        for relation_name, relation in self.ontology["relations"].items():
            for endpoint in ("domain", "range"):
                path = f"relations.{relation_name}.{endpoint}"
                reference = relation[endpoint]
                with self.subTest(reference=path):
                    self.assert_reference_exists(reference, path)
                    namespace = reference.split(":", 1)[0]
                    self.assertIn(namespace, {"entity", "workflow"})


class TestOntologyInvariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ontology, _ = load_contract()
        cls.vocabularies = cls.ontology["controlled_vocabularies"]

    def test_representation_kind_is_exact_and_not_an_entity(self):
        self.assertEqual(
            self.vocabularies["representation_kind"]["values"],
            ["native_pdf", "converted_text", "none"],
        )
        all_type_names = (
            set(self.ontology["entity_types"])
            | set(self.ontology["workflow_record_types"])
            | set(self.ontology["structured_values"])
        )
        self.assertNotIn("payload_kind", all_type_names)
        self.assertNotIn("payload_kind", ONTOLOGY_PATH.read_text(encoding="utf-8"))

    def attributes(self, section: str, type_name: str) -> dict:
        return self.ontology[section][type_name]["attributes"]

    def test_document_dimensions_are_separate_vocabularies(self):
        dimensions = {
            "document_genre",
            "document_purpose",
            "document_subject",
            "reporting_frequency",
            "classification_domain",
            "classification_standard",
        }
        self.assertTrue(dimensions.issubset(self.vocabularies))
        document_attrs = self.attributes("entity_types", "Document")
        expected_references = {
            "primary_genre": "vocabulary:document_genre",
            "purposes": "vocabulary:document_purpose",
            "subjects": "vocabulary:document_subject",
            "reporting_frequency": "vocabulary:reporting_frequency",
            "classification_domain": "vocabulary:classification_domain",
            "classification_standard": "vocabulary:classification_standard",
        }
        for attr_name, expected in expected_references.items():
            spec = document_attrs[attr_name]
            actual = spec.get("reference") or spec.get("items", {}).get("reference")
            self.assertEqual(actual, expected, attr_name)

    def test_operational_outcomes_are_not_document_genres(self):
        genres = set(self.vocabularies["document_genre"]["values"])
        self.assertTrue({"unknown", "unreadable", "other"}.isdisjoint(genres))
        self.assertTrue({"annual_report", "quarterly_report", "monthly_report"}.isdisjoint(genres))
        self.assertIn("report", genres)
        self.assertEqual(
            self.vocabularies["reporting_frequency"]["values"][:3],
            ["annual", "quarterly", "monthly"],
        )
        readability = set(self.vocabularies["readability_status"]["values"])
        self.assertTrue({"encrypted", "corrupted", "unsupported", "empty"}.issubset(readability))
        self.assertNotIn("unreadable", readability)

    def test_file_document_boundary_is_explicit(self):
        occurrence = self.attributes("entity_types", "DocumentOccurrence")
        self.assertEqual(occurrence["file_id"]["reference"], "entity:File")
        self.assertEqual(occurrence["document_id"]["reference"], "entity:Document")
        self.assertEqual(
            occurrence["locators"]["items"]["reference"],
            "structured_value:ContentLocator",
        )
        self.assertEqual(
            occurrence["occurrence_role"]["reference"],
            "vocabulary:occurrence_role",
        )
        self.assertEqual(
            occurrence["completeness"]["reference"],
            "vocabulary:document_completeness",
        )
        self.assertNotIn("is_complete_document", occurrence)

    def test_locators_and_evidence_are_structured_child_values(self):
        structured = self.ontology["structured_values"]
        self.assertIn("ContentLocator", structured)
        self.assertIn("EvidenceItem", structured)
        self.assertEqual(
            set(self.vocabularies["locator_kind"]["values"]),
            {"whole_file", "pages", "sheets", "section", "characters"},
        )
        locator = structured["ContentLocator"]["attributes"]
        self.assertTrue({"character_start", "character_end"}.issubset(locator))
        evidence_locator = structured["EvidenceItem"]["attributes"]["locator"]
        self.assertEqual(evidence_locator["reference"], "structured_value:ContentLocator")

    def test_package_exists_without_a_resolved_survey_round(self):
        package = self.attributes("entity_types", "SurveyPackage")
        self.assertEqual(package["package_id"]["cardinality"], "1")
        self.assertEqual(package["survey_round_id"]["cardinality"], "0..1")
        self.assertFalse(package["survey_round_id"]["required"])
        self.assertTrue(
            {
                "observed_root_path",
                "observed_folder_name",
                "package_context",
                "parsed_version_number",
                "parsed_version_label",
            }.issubset(package)
        )

        file_attrs = self.attributes("entity_types", "File")
        self.assertEqual(file_attrs["package_id"]["reference"], "entity:SurveyPackage")
        self.assertTrue(file_attrs["package_id"]["required"])
        self.assertEqual(
            file_attrs["current_location_role"]["reference"],
            "vocabulary:location_role",
        )
        self.assertNotIn("survey_round_id", file_attrs)

        for record_name in ("DocReviewRun", "IntakeManifest"):
            attrs = self.attributes("workflow_record_types", record_name)
            self.assertEqual(attrs["package_id"]["reference"], "entity:SurveyPackage")
            self.assertTrue(attrs["package_id"]["required"])
            self.assertEqual(attrs["survey_round_id"]["cardinality"], "0..1")
            self.assertFalse(attrs["survey_round_id"]["required"])

    def test_manifest_uses_immutable_structured_entries(self):
        manifest = self.attributes("workflow_record_types", "IntakeManifest")
        self.assertNotIn("file_ids", manifest)
        self.assertNotIn("review_candidate_file_ids", manifest)
        self.assertNotIn("readme_file_id", manifest)
        self.assertEqual(
            manifest["entries"]["items"]["reference"],
            "structured_value:ManifestEntry",
        )
        self.assertEqual(manifest["entries"]["cardinality"], "0..*")
        self.assertFalse(manifest["entries"]["required"])
        entry = self.attributes("structured_values", "ManifestEntry")
        expected = {
            "file_id",
            "observed_name",
            "observed_path",
            "observed_sha256",
            "observed_size_bytes",
            "observed_extension",
            "location_role",
            "is_review_candidate",
            "is_readme",
        }
        self.assertEqual(set(entry), expected)
        self.assertTrue(all(entry[name]["required"] for name in expected))

    def test_confirmed_documents_do_not_carry_assessment_state(self):
        document = self.attributes("entity_types", "Document")
        self.assertNotIn("classification_state", document)
        self.assertNotIn("classification_state", self.vocabularies)
        self.assertEqual(
            self.vocabularies["assessment_outcome"]["values"],
            ["classified", "unmapped", "unknown", "not_assessed", "invalid"],
        )
        self.assertEqual(
            self.vocabularies["candidate_disposition"]["values"],
            ["proposed", "accepted", "rejected"],
        )
        assessment = self.attributes("workflow_record_types", "ClassificationAssessment")
        candidate = self.attributes("workflow_record_types", "DocumentCandidate")
        self.assertEqual(
            assessment["assessment_outcome"]["reference"],
            "vocabulary:assessment_outcome",
        )
        self.assertEqual(
            candidate["candidate_disposition"]["reference"],
            "vocabulary:candidate_disposition",
        )

    def test_run_modes_are_orthogonal_and_configuration_is_pinned(self):
        run = self.attributes("workflow_record_types", "DocReviewRun")
        self.assertNotIn("mode", run)
        self.assertEqual(run["classifier_mode"]["reference"], "vocabulary:classifier_mode")
        self.assertEqual(run["filing_mode"]["reference"], "vocabulary:filing_mode")
        self.assertTrue(run["configuration_digest"]["required"])
        self.assertEqual(self.vocabularies["classifier_mode"]["values"], ["fixture", "live"])
        self.assertEqual(self.vocabularies["filing_mode"]["values"], ["dry_run", "live"])

    def test_handover_uses_format_aware_coverage(self):
        packet = self.attributes("workflow_record_types", "HandoverPacket")
        self.assertEqual(packet["coverage"]["reference"], "structured_value:Coverage")
        self.assertTrue(packet["preparation_policy_version"]["required"])
        self.assertTrue(
            {"selected_locators", "coverage_complete", "content_truncated", "total_pages"}.isdisjoint(packet)
        )
        coverage = self.attributes("structured_values", "Coverage")
        self.assertTrue(
            {
                "included_locators",
                "total_pages",
                "total_sheets",
                "total_characters",
                "completeness",
                "truncated",
                "reason",
            }.issubset(coverage)
        )
        self.assertEqual(
            coverage["included_locators"]["items"]["reference"],
            "structured_value:ContentLocator",
        )

    def test_candidate_can_describe_multiple_documents_in_one_file(self):
        assessment = self.ontology["workflow_record_types"]["ClassificationAssessment"]
        candidates = assessment["attributes"]["candidate_ids"]
        self.assertEqual(candidates["cardinality"], "0..*")
        self.assertEqual(candidates["items"]["reference"], "workflow:DocumentCandidate")
        candidate = self.attributes("workflow_record_types", "DocumentCandidate")
        self.assertEqual(candidate["source_file_id"]["reference"], "entity:File")
        self.assertEqual(candidate["locators"]["cardinality"], "1..*")
        self.assertTrue(candidate["certainty"]["required"])
        self.assertIn("uncertain_attributes", candidate)
        self.assertEqual(
            candidate["resulting_occurrence_id"]["reference"],
            "entity:DocumentOccurrence",
        )
        self.assertEqual(
            candidate["completeness"]["reference"],
            "vocabulary:document_completeness",
        )
        self.assertNotIn("is_complete_document", candidate)

    def test_review_decisions_are_typed_and_traceable(self):
        decision = self.attributes("workflow_record_types", "ReviewDecision")
        required = {"decision_kind", "actor_id", "action", "decided_by", "decided_at"}
        self.assertTrue(all(decision[name]["required"] for name in required))
        self.assertEqual(
            decision["classification_assessment_ids"]["items"]["reference"],
            "workflow:ClassificationAssessment",
        )
        self.assertEqual(
            decision["finding_ids"]["items"]["reference"],
            "workflow:PolicyFinding",
        )
        self.assertEqual(decision["filing_proposal_id"]["reference"], "workflow:FilingProposal")
        self.assertEqual(decision["split_proposal_id"]["reference"], "workflow:SplitProposal")
        self.assertEqual(
            decision["supersedes_decision_id"]["reference"],
            "workflow:ReviewDecision",
        )
        self.assertEqual(
            self.vocabularies["decision_kind"]["values"],
            ["recommendation", "approval"],
        )
        actions = set(self.vocabularies["decision_action"]["values"])
        self.assertTrue(
            {
                "auto_file",
                "needs_human",
                "block_batch",
                "approve_filing",
                "reject_filing",
                "approve_split",
                "reject_split",
            }.issubset(actions)
        )

    def test_filing_activity_supports_honest_dry_runs(self):
        activity = self.attributes("workflow_record_types", "FilingActivity")
        self.assertEqual(activity["review_decision_id"]["reference"], "workflow:ReviewDecision")
        self.assertEqual(
            activity["verification_status"]["reference"],
            "vocabulary:verification_status",
        )
        self.assertFalse(activity["source_hash"]["required"])
        self.assertFalse(activity["target_hash"]["required"])
        self.assertTrue(activity["started_at"]["required"])
        self.assertIn("completed_at", activity)
        self.assertNotIn("verified", activity)
        self.assertEqual(
            self.vocabularies["verification_status"]["values"],
            ["not_performed", "passed", "failed"],
        )
        self.assertEqual(
            self.vocabularies["filing_activity_status"]["values"],
            ["simulated", "succeeded", "failed", "not_attempted"],
        )

    def test_split_is_proposed_separately_from_execution(self):
        workflows = self.ontology["workflow_record_types"]
        proposal = workflows["SplitProposal"]["attributes"]
        activity = workflows["SplitActivity"]["attributes"]
        self.assertEqual(
            proposal["outputs"]["items"]["reference"],
            "structured_value:ProposedSplitOutput",
        )
        self.assertEqual(proposal["outputs"]["cardinality"], "2..*")
        self.assertEqual(activity["split_proposal_id"]["reference"], "workflow:SplitProposal")
        self.assertEqual(activity["approval_decision_id"]["reference"], "workflow:ReviewDecision")
        self.assertNotIn("mode", activity)
        self.assertNotIn("filing_mode", activity)
        self.assertTrue(activity["executed_at"]["required"])
        self.assertTrue(activity["tool_name"]["required"])
        self.assertTrue(activity["tool_version"]["required"])
        self.assertTrue(activity["source_hash"]["required"])
        self.assertEqual(activity["status"]["reference"], "vocabulary:split_activity_status")
        self.assertEqual(
            self.vocabularies["split_activity_status"]["values"],
            ["succeeded", "failed"],
        )
        self.assertEqual(
            activity["outputs"]["items"]["reference"],
            "structured_value:SplitActivityOutput",
        )
        output = self.attributes("structured_values", "SplitActivityOutput")
        self.assertTrue(output["output_file_id"]["required"])
        self.assertTrue(output["output_sha256"]["required"])

    def test_required_relations_cover_membership_promotion_and_authorization(self):
        relations = self.ontology["relations"]
        membership = relations["survey_package_has_file"]
        self.assertEqual(membership["domain"], "entity:SurveyPackage")
        self.assertEqual(membership["range"], "entity:File")
        self.assertEqual(membership["cardinality"]["subjects_per_object"], "1")
        self.assertIn("survey_package_resolves_to_survey_round", relations)
        self.assertIn("document_candidate_promotes_to_document", relations)
        self.assertIn("document_candidate_promotes_to_occurrence", relations)
        self.assertIn("review_decision_authorizes_filing_activity", relations)
        self.assertIn("review_decision_authorizes_split_activity", relations)
        self.assertNotIn("survey_round_has_file", relations)


if __name__ == "__main__":
    unittest.main()

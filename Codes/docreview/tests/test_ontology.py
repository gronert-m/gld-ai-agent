"""Structural and scenario checks for the compact docreview ontology."""
from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

import yaml
from yaml.constructor import ConstructorError


ONTOLOGY_PATH = Path(__file__).resolve().parents[1] / "ontology" / "ontology.yaml"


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


def load_yaml(path: Path) -> dict[str, Any]:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)


class OntologyCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_yaml(ONTOLOGY_PATH)
        cls.objects = cls.model["object_types"]
        cls.structs = cls.model["struct_types"]
        cls.vocabularies = cls.model["controlled_values"]

    def vocabulary_values(self, name: str) -> set[str]:
        definition = self.vocabularies[name]
        if isinstance(definition, list):
            return set(definition)

        source = (ONTOLOGY_PATH.parent / definition["source"]).resolve()
        contract = load_yaml(source)
        entries = contract.get("statuses") or contract.get("conditions")
        return {entry["code"] for entry in entries}

    def validate_spec(self, spec: dict[str, Any], value: Any, path: str) -> None:
        value_type = spec["type"]
        if value_type == "vocabulary":
            self.assertIn(value, self.vocabulary_values(spec["vocabulary"]), path)
        elif value_type == "struct":
            self.validate_record(self.structs[spec["struct"]]["fields"], value, path)
        elif value_type == "list":
            self.assertIsInstance(value, list, path)
            for index, item in enumerate(value):
                self.validate_spec(spec["items"], item, f"{path}[{index}]")
        elif value_type in {"identifier", "reference", "string", "path", "sha256"}:
            self.assertIsInstance(value, str, path)
        elif value_type == "integer":
            self.assertIsInstance(value, int, path)
        elif value_type == "boolean":
            self.assertIsInstance(value, bool, path)

    def validate_record(
        self,
        definitions: dict[str, dict[str, Any]],
        values: dict[str, Any],
        path: str,
    ) -> None:
        self.assertIsInstance(values, dict, path)
        self.assertEqual(set(values) - set(definitions), set(), f"Unknown properties at {path}")
        for name, spec in definitions.items():
            if spec.get("required"):
                self.assertIn(name, values, f"Missing {path}.{name}")
            if name in values:
                self.validate_spec(spec, values[name], f"{path}.{name}")

    def validate_object(self, object_type: str, values: dict[str, Any]) -> None:
        self.validate_record(self.objects[object_type]["properties"], values, object_type)


class TestOntologyStructure(OntologyCase):
    def test_single_canonical_model_has_semantic_and_kinetic_layers(self):
        self.assertEqual(self.model["metadata"]["status"], "draft")
        self.assertTrue(
            {
                "object_types",
                "struct_types",
                "link_types",
                "action_types",
                "function_types",
                "controlled_values",
            }.issubset(self.model)
        )

    def test_keys_and_all_references_resolve(self):
        for object_name, definition in self.objects.items():
            key = definition["key"]
            self.assertIn(key, definition["properties"], object_name)
            self.assertTrue(definition["properties"][key].get("required"), object_name)

        def check_spec(spec: dict[str, Any], path: str) -> None:
            if spec["type"] == "reference":
                self.assertIn(spec["object"], self.objects, path)
            elif spec["type"] == "struct":
                self.assertIn(spec["struct"], self.structs, path)
            elif spec["type"] == "vocabulary":
                self.assertIn(spec["vocabulary"], self.vocabularies, path)
            elif spec["type"] == "list":
                check_spec(spec["items"], f"{path}.items")

        for section_name, section in (
            ("object", self.objects),
            ("struct", self.structs),
        ):
            property_key = "properties" if section_name == "object" else "fields"
            for type_name, definition in section.items():
                for property_name, spec in definition[property_key].items():
                    check_spec(spec, f"{section_name}.{type_name}.{property_name}")

        for name, link in self.model["link_types"].items():
            self.assertIn(link["from"], self.objects, name)
            self.assertIn(link["to"], self.objects, name)
        for name, action in self.model["action_types"].items():
            self.assertIn(action["target"], self.objects, name)
            for function in action.get("functions", []):
                self.assertIn(function, self.model["function_types"], name)
        for name, function in self.model["function_types"].items():
            for object_name in function["reads"]:
                self.assertIn(object_name, self.objects, name)

    def test_external_vocabularies_resolve_to_existing_contracts(self):
        self.assertIn("machine_readable", self.vocabulary_values("readability_status"))
        self.assertIn("file_bundles_multiple_documents", self.vocabulary_values("finding_code"))

    def test_pipeline_traces_are_not_operational_objects(self):
        provenance = set(self.model["provenance_layer"]["records"])
        self.assertTrue(
            {"DocReviewRun", "IntakeManifest", "HandoverPacket", "FilingActivity"}.issubset(
                provenance
            )
        )
        self.assertTrue(provenance.isdisjoint(self.objects))


class TestOntologyScenarios(OntologyCase):
    def test_malformed_package_exists_without_inventing_a_survey_round(self):
        self.validate_object(
            "SurveyPackage",
            {
                "package_id": "pkg-1",
                "root_path": "/surveys/not_a_valid_identifier",
                "folder_name": "not_a_valid_identifier",
                "package_context": "unknown",
            },
        )

    def test_report_can_contain_an_embedded_questionnaire_candidate(self):
        coverage = {
            "completeness": "complete",
            "included": [{"kind": "whole_file"}],
            "total_pages": 50,
            "truncated": False,
        }
        self.validate_object(
            "DocumentReviewCase",
            {
                "review_case_id": "case-1",
                "file_id": "file-1",
                "status": "needs_human",
                "readability_status": "machine_readable",
                "representation_kind": "native_pdf",
                "coverage": coverage,
                "assessment_outcome": "classified",
                "findings": [
                    {
                        "code": "file_bundles_multiple_documents",
                        "scope": "file",
                    }
                ],
                "recommended_action": "needs_human",
                "configuration_digest": "a" * 64,
            },
        )
        candidates = [
            {
                "candidate_id": "candidate-report",
                "review_case_id": "case-1",
                "descriptive_label": "Annual report",
                "primary_genre": "report",
                "locators": [{"kind": "whole_file"}],
                "role": "primary",
                "boundary_certainty": "exact",
                "completeness": "complete",
                "certainty": "sure",
                "disposition": "proposed",
                "evidence": [{"statement": "Report title on cover"}],
            },
            {
                "candidate_id": "candidate-questionnaire",
                "review_case_id": "case-1",
                "descriptive_label": "Questionnaire embedded in Annual Report",
                "primary_genre": "questionnaire",
                "locators": [{"kind": "pages", "page_start": 45, "page_end": 50}],
                "role": "embedded",
                "boundary_certainty": "exact",
                "completeness": "complete",
                "certainty": "review",
                "disposition": "proposed",
                "evidence": [
                    {
                        "statement": "Questionnaire begins on page 45",
                        "locator": {"kind": "pages", "page_start": 45},
                    }
                ],
            },
        ]
        for candidate in candidates:
            self.validate_object("DocumentCandidate", candidate)
        self.assertEqual({candidate["role"] for candidate in candidates}, {"primary", "embedded"})

    def test_partial_coverage_cannot_claim_that_no_other_document_exists(self):
        coverage = {
            "completeness": "partial",
            "included": [
                {"kind": "pages", "page_start": 1, "page_end": 5},
                {"kind": "pages", "page_start": 100, "page_end": 100},
            ],
            "total_pages": 100,
            "truncated": True,
            "reason": "Page policy selected the first five and last page.",
        }
        self.validate_record(self.structs["Coverage"]["fields"], coverage, "Coverage")
        self.assertNotEqual(coverage["completeness"], "complete")

    def test_confirmation_is_an_action_not_a_classifier_side_effect(self):
        action = self.model["action_types"]["confirm_candidate"]
        self.assertEqual(action["target"], "DocumentCandidate")
        self.assertIn("create and link DocumentOccurrence", action["effects"])
        candidate = self.objects["DocumentCandidate"]["properties"]
        self.assertIn("confirmed_document_id", candidate)
        self.assertIn("confirmed_occurrence_id", candidate)

    def test_a_split_plan_is_not_a_split_execution_record(self):
        split_plan = {
            "outputs": [
                {
                    "candidate_id": "candidate-report",
                    "locators": [{"kind": "pages", "page_start": 1, "page_end": 44}],
                },
                {
                    "candidate_id": "candidate-questionnaire",
                    "locators": [{"kind": "pages", "page_start": 45, "page_end": 50}],
                },
            ],
            "rationale": "The questionnaire is independently usable.",
            "status": "proposed",
        }
        self.validate_record(self.structs["SplitPlan"]["fields"], split_plan, "SplitPlan")
        self.assertIn("approve_split", self.model["action_types"])
        self.assertIn("execute_split", self.model["action_types"])
        self.assertNotIn("SplitActivity", self.objects)

    def test_payload_kind_is_only_a_compatibility_mapping(self):
        all_properties = {
            property_name
            for definition in self.objects.values()
            for property_name in definition["properties"]
        }
        self.assertNotIn("payload_kind", all_properties)
        mapping = self.model["compatibility"]["payload_kind"]["value_map"]
        self.assertEqual(
            mapping,
            {"document": "native_pdf", "text": "converted_text", "none": "none"},
        )


if __name__ == "__main__":
    unittest.main()

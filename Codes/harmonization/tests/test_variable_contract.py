"""The GLD knowledge page is compiled into a binding runtime contract."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))

import variable_contract as vc  # noqa: E402
import variable_agent as va  # noqa: E402


SCHEMA_ROOT = ROOT / "Environment Prepping" / "GLD Schema"
AGE_PAGE = SCHEMA_ROOT / "DEM" / "VAR-age.md"


def age_classification(option: str = "exact_age_years") -> dict:
    facts = {
        "provided_in_data": {"answer": False, "searched": ["inventory"]},
        "components_in_data": {"answer": False, "searched": ["inventory"]},
        "asked_in_questionnaire": {"answer": True,
                                     "question": "AGE_Q"},
        "captured_exactly": {"answer": False,
                              "why": "the selected source is not exact age"},
        "twins": {"answer": False},
        "constant_from_identity": {"answer": False},
    }
    if option == "exact_age_years":
        expected = []
        higher = []
        variables = ["raw_age"]
        facts["components_in_data"] = {
            "answer": True, "variables": variables}
        facts["captured_exactly"] = {
            "answer": True, "variables": variables}
    elif option == "age_from_dates":
        expected = [{"type": "arithmetic",
                     "why": "Compute completed years at interview."}]
        variables = ["birth_date", "interview_date"]
        facts["components_in_data"] = {
            "answer": True, "variables": variables}
        higher = [
            {"option": "exact_age_years", "status": "unavailable",
             "searched": ["variable inventory", "question index"],
             "why": "No exact age in completed years was found."},
        ]
    elif option == "age_band_years":
        expected = [
            {"type": "imputation", "why": "Only printed age bands exist."}]
        variables = ["age_band"]
        facts["components_in_data"] = {
            "answer": True, "variables": variables}
        higher = [
            {"option": "exact_age_years", "status": "unavailable",
             "searched": ["variable inventory", "question index"],
             "why": "No exact age in completed years was found."},
            {"option": "age_from_dates", "status": "unavailable",
             "searched": ["variable inventory", "question index"],
             "why": "No documented birth and interview dates were found."},
        ]
    else:
        expected = []
        variables = []
        facts["asked_in_questionnaire"] = {
            "answer": False, "searched": ["question index"]}
        higher = [
            {"option": "exact_age_years", "status": "unavailable",
             "searched": ["variable inventory", "question index"],
             "why": "No exact age in completed years was found."},
            {"option": "age_from_dates", "status": "unavailable",
             "searched": ["variable inventory", "question index"],
             "why": "No documented birth and interview dates were found."},
            {"option": "age_band_years", "status": "unavailable",
             "searched": ["variable inventory", "question index"],
             "why": "No documented age band was found."},
        ]
    return {
        "variable": "age",
        "facts": facts,
        "expected_transforms": expected,
        "contract_source": {"option": option,
                            "variables": variables,
                            "higher_priority": higher},
    }


def age_band_answer(*, rounding: str = "floor_if_fractional",
                    top_factor: float = 1) -> dict:
    return {
        "variable": "age",
        "transforms": [{"type": "imputation", "detail": {
            "source": "age_band",
            "brackets": {"1": [0, 4], "2": [25, 34],
                         "3": [85, None]},
            "point": "midpoint",
            "rounding": rounding,
            "top_factor": top_factor,
            "assumption": ("Use the lower integer median of closed "
                           "bands and the lower bound of the open band."),
        }}],
        "mapping": {"sources": [{"variable": "age_band"}]},
        "logic": {"stata_block": (
            "gen age = .\n"
            "replace age = 2 if age_band == 1\n"
            "replace age = 29 if age_band == 2\n"
            "replace age = 85 if age_band == 3\n")},
    }


def age_from_dates_answer() -> dict:
    return {
        "variable": "age",
        "transforms": [{"type": "arithmetic", "detail": {
            "formula": "completed years at the interview date",
        }}],
        "mapping": {"sources": [
            {"variable": "birth_date"},
            {"variable": "interview_date"},
        ]},
        "logic": {"stata_block": (
            "gen age = floor((interview_date - birth_date) / 365.25)\n"
        )},
    }


class TestCompiler(unittest.TestCase):
    def test_the_frozen_schema_compiles(self):
        import jsonschema

        schema = json.loads(vc.CONTRACT_SCHEMA_PATH.read_text(
            encoding="utf-8"))
        jsonschema.Draft7Validator.check_schema(schema)

    def test_every_production_page_compiles(self):
        pages = sorted(SCHEMA_ROOT.rglob("VAR-*.md"))
        self.assertEqual(len(pages), 176)
        for page in pages:
            with self.subTest(page=page.name):
                contract = vc.compile_page(
                    page, source_name=f"{page.parent.name}/{page.name}")
                self.assertEqual(contract["identity"]["variable_name"],
                                 page.stem.removeprefix("VAR-"))
                self.assertEqual(len(vc.contract_hash(contract)), 64)

    def test_hash_is_deterministic_and_path_independent_when_named(self):
        text = AGE_PAGE.read_text(encoding="utf-8")
        first = vc.compile_page(text, source_name="DEM/VAR-age.md")
        second = vc.compile_page(text, source_name="elsewhere/VAR-age.md")
        self.assertNotEqual(first["provenance"]["source_name"],
                            second["provenance"]["source_name"])
        self.assertEqual(vc.contract_hash(first), vc.contract_hash(second))

    def test_guidance_edits_change_the_source_hash_not_the_contract_hash(self):
        text = AGE_PAGE.read_text(encoding="utf-8")
        changed = text + "\nAn explanatory sentence.\n"
        first = vc.compile_page(text, source_name="DEM/VAR-age.md")
        second = vc.compile_page(changed, source_name="DEM/VAR-age.md")
        self.assertNotEqual(first["provenance"]["source_sha256"],
                            second["provenance"]["source_sha256"])
        self.assertEqual(vc.contract_hash(first), vc.contract_hash(second))

    def test_compiler_version_changes_the_contract_hash(self):
        first = vc.compile_page(
            AGE_PAGE, source_name="DEM/VAR-age.md")
        second = copy.deepcopy(first)
        second["provenance"]["compiler_version"] = "2"
        schema = vc._schema()
        schema["properties"]["provenance"]["properties"] \
            ["compiler_version"] = {"enum": ["1", "2"]}
        with patch.object(vc, "_schema", return_value=schema):
            self.assertNotEqual(vc.contract_hash(first),
                                vc.contract_hash(second))

    def test_delimiter_comments_are_not_mistaken_for_front_matter(self):
        metadata, guidance = vc.split_page(AGE_PAGE.read_text(
            encoding="utf-8"))
        self.assertEqual(metadata["variable_name"], "age")
        self.assertIn("## Definition", guidance)

    def test_duplicate_yaml_key_is_refused(self):
        text = AGE_PAGE.read_text(encoding="utf-8").replace(
            "variable_name: age", "variable_name: age\nvariable_name: age2")
        with self.assertRaisesRegex(vc.ContractError, "duplicate key"):
            vc.compile_page(text, source_name="DEM/VAR-age.md")

    def test_false_binding_or_benchmarks_cannot_disable_rules(self):
        text = AGE_PAGE.read_text(encoding="utf-8")
        start = text.index("binding:")
        end = text.index("\n---", start)
        with self.assertRaisesRegex(vc.ContractError,
                                    "binding must be an object"):
            vc.compile_page(text[:start] + "binding: false" + text[end:],
                            source_name="DEM/VAR-age.md")
        broken = text.replace("binding:\n", "benchmarks: false\nbinding:\n", 1)
        with self.assertRaisesRegex(vc.ContractError, "benchmarks"):
            vc.compile_page(broken, source_name="DEM/VAR-age.md")

    def test_page_identity_must_match_its_filename(self):
        with self.assertRaisesRegex(vc.ContractError, "page is named"):
            vc.compile_page(AGE_PAGE, source_name="DEM/VAR-other.md")


class TestAgeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = vc.compile_page(
            AGE_PAGE, source_name="DEM/VAR-age.md")

    def test_exact_age_is_the_first_source_option(self):
        options = self.contract["source_policy"]["options"]
        self.assertEqual([row["id"] for row in options],
                         ["exact_age_years", "age_from_dates",
                          "age_band_years", "no_usable_source"])
        checks = vc.validate_classification_source(
            self.contract, age_classification())
        self.assertEqual(checks[0]["status"], "pass")
        receipt = vc.make_receipt(self.contract, checks)
        self.assertEqual(receipt["status"], "review_required")

    def test_source_option_must_agree_with_the_classified_facts(self):
        wrong = age_classification()
        wrong["facts"]["captured_exactly"] = {
            "answer": False, "why": "only a band exists"}
        with self.assertRaisesRegex(vc.ContractError, "captured_exactly"):
            vc.validate_classification_source(self.contract, wrong)

    def test_exact_source_must_be_named_by_captured_exactly(self):
        wrong = age_classification()
        wrong["facts"]["captured_exactly"] = {
            "answer": True, "variable": "different_age"}
        with self.assertRaisesRegex(vc.ContractError,
                                    "explicitly name.*raw_age"):
            vc.validate_classification_source(self.contract, wrong)

    def test_contract_definition_cannot_skip_an_earlier_fallback(self):
        changed = copy.deepcopy(self.contract)
        changed["source_policy"]["options"][2]["fallback_after"] = [
            "exact_age_years"]
        with self.assertRaisesRegex(vc.ContractError,
                                    "every earlier option"):
            vc.validate_contract(changed)

    def test_band_source_requires_auditable_exact_age_fallback(self):
        classification = age_classification("age_band_years")
        checks = vc.validate_classification_source(
            self.contract, classification)
        self.assertIn("review_required",
                      {row["status"] for row in checks})
        missing = copy.deepcopy(classification)
        missing["contract_source"]["higher_priority"] = []
        with self.assertRaisesRegex(vc.ContractError,
                                    "missing .*exact_age_years"):
            vc.validate_classification_source(self.contract, missing)

    def test_date_source_requires_arithmetic_both_dates_and_reference_review(self):
        classification = age_classification("age_from_dates")
        checks = vc.validate_classification_source(
            self.contract, classification)
        reference = next(row for row in checks
                         if row["check"] == "source_evidence")
        self.assertEqual(reference["status"], "review_required")
        self.assertEqual(reference["requirements"],
                         ["birth_component_role",
                          "interview_component_role",
                          "date_units_and_formats",
                          "interview_reference_date",
                          "completed_years_calendar_logic"])
        for requirement in reference["requirements"]:
            self.assertIn(requirement, reference["message"])
        self.assertEqual(vc.make_receipt(self.contract, checks)["status"],
                         "review_required")

        missing_arithmetic = copy.deepcopy(classification)
        missing_arithmetic["expected_transforms"] = []
        with self.assertRaisesRegex(vc.ContractError,
                                    "requires transform.*arithmetic"):
            vc.validate_classification_source(
                self.contract, missing_arithmetic)

        answer = age_from_dates_answer()
        vc.validate_coding(self.contract, classification, answer)

        missing_date = copy.deepcopy(answer)
        missing_date["mapping"]["sources"] = [
            {"variable": "birth_date"}]
        with self.assertRaisesRegex(vc.ContractError,
                                    "mapping omits.*interview_date"):
            vc.validate_coding(self.contract, classification, missing_date)

        unused_date = copy.deepcopy(answer)
        unused_date["logic"]["stata_block"] = (
            "gen age = floor(birth_date / 365.25)\n")
        with self.assertRaisesRegex(vc.ContractError,
                                    "does not depend.*interview_date"):
            vc.validate_coding(self.contract, classification, unused_date)

        output_checks = vc.validate_source_output(
            self.contract, classification, answer,
            pd.DataFrame({
                "birth_date": [1000.0],
                "interview_date": [9000.0],
                "age": [21.0],
            }))
        semantic = next(row for row in output_checks
                        if row["check"] == "component_output_semantics")
        self.assertEqual(semantic["status"], "review_required")
        self.assertIn("did not verify birth/interview roles",
                      semantic["message"])
        self.assertIn("completed_years_calendar_logic",
                      semantic["message"])

    def test_date_source_cannot_coexist_with_an_exact_capture_claim(self):
        classification = age_classification("age_from_dates")
        classification["facts"]["captured_exactly"] = {
            "answer": True, "variable": "raw_age"}
        with self.assertRaisesRegex(
                vc.ContractError,
                "components source option requires captured_exactly to be false"):
            vc.validate_classification_source(self.contract, classification)

    def test_date_source_requires_distinct_birth_and_interview_components(self):
        classification = age_classification("age_from_dates")
        classification["facts"]["components_in_data"]["variables"] = [
            "one_date"]
        classification["contract_source"]["variables"] = ["one_date"]
        with self.assertRaisesRegex(
                vc.ContractError, "distinct birth and interview"):
            vc.validate_classification_source(self.contract, classification)

    def test_date_components_cannot_collapse_to_one_execution_column(self):
        classification = age_classification("age_from_dates")
        answer = age_from_dates_answer()
        answer["mapping"]["sources"] = [
            {"variable": "birth_date", "execution_variable": "one_date"},
            {"variable": "interview_date", "execution_variable": "one_date"},
        ]
        answer["logic"]["stata_block"] = (
            "gen age = floor(one_date / 365.25)\n")
        with self.assertRaisesRegex(
                vc.ContractError, "distinct classified component"):
            vc.validate_coding(self.contract, classification, answer)

    def test_band_coding_is_bound_to_lower_median_and_open_lower_bound(self):
        classification = age_classification("age_band_years")
        checks = vc.validate_coding(
            self.contract, classification, age_band_answer())
        self.assertEqual(checks[-1]["check"], "imputation_policy")
        self.assertEqual(checks[-1]["status"], "pass")
        with self.assertRaisesRegex(vc.ContractError,
                                    "lower_integer_median"):
            vc.validate_coding(
                self.contract, classification,
                age_band_answer(rounding="none"))
        with self.assertRaisesRegex(vc.ContractError, "top_factor 1"):
            vc.validate_coding(
                self.contract, classification,
                age_band_answer(top_factor=1.5))

    def test_selected_band_must_be_mapped_and_used_by_the_final_code(self):
        classification = age_classification("age_band_years")
        omitted = age_band_answer()
        omitted["mapping"]["sources"] = [{"variable": "other_band"}]
        with self.assertRaisesRegex(vc.ContractError, "mapping omits"):
            vc.validate_coding(self.contract, classification, omitted)
        unused = age_band_answer()
        unused["logic"]["stata_block"] = "gen age = 29\n"
        with self.assertRaisesRegex(vc.ContractError, "does not depend"):
            vc.validate_coding(self.contract, classification, unused)

    def test_assembly_renamed_source_resolves_to_its_execution_column(self):
        classification = age_classification("exact_age_years")
        classification["facts"]["components_in_data"]["variables"] = [
            "age_from_raw"]
        classification["facts"]["captured_exactly"]["variables"] = [
            "age_from_raw"]
        classification["contract_source"]["variables"] = ["age_from_raw"]
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [{
                "variable": "RAW_AGE",
                "execution_variable": "age_from_raw",
            }]},
            "logic": {"stata_block": "gen age = age_from_raw\n",
                      "missing_tokens": []},
        }
        checks = vc.validate_coding(
            self.contract, classification, answer)
        self.assertEqual(checks[-1]["check"], "source_dependencies")
        source_checks = vc.validate_source_output(
            self.contract, classification, answer,
            pd.DataFrame({"age_from_raw": [20.0, 40.0],
                          "age": [20.0, 40.0]}))
        self.assertEqual(source_checks[0]["check"], "exact_source_output")

    def test_mapping_alias_that_names_two_execution_columns_is_refused(self):
        classification = age_classification("exact_age_years")
        classification["facts"]["components_in_data"]["variables"] = [
            "shared"]
        classification["facts"]["captured_exactly"]["variables"] = [
            "shared"]
        classification["contract_source"]["variables"] = ["shared"]
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": [
                {"variable": "raw_age", "execution_variable": "shared"},
                {"variable": "shared", "execution_variable": "other_age"},
            ]},
            "logic": {"stata_block": "gen age = shared\n",
                      "missing_tokens": []},
        }
        with self.assertRaisesRegex(vc.ContractError,
                                    "shared is ambiguous"):
            vc.validate_coding(self.contract, classification, answer)

    def test_no_source_option_accepts_only_source_free_coding(self):
        classification = age_classification("no_usable_source")
        answer = {
            "variable": "age", "transforms": [],
            "mapping": {"sources": []},
            "logic": {"stata_block": "gen age = .\n"},
        }
        checks = vc.validate_coding(self.contract, classification, answer)
        self.assertTrue(any(row["check"] == "source_dependencies"
                            for row in checks))
        answer["mapping"]["sources"] = [{"variable": "raw_age"}]
        with self.assertRaisesRegex(vc.ContractError, "cannot map"):
            vc.validate_coding(self.contract, classification, answer)

    def test_age_output_is_integer_and_nonnegative(self):
        checks = vc.validate_output(
            self.contract,
            pd.DataFrame({"age": [0.0, 2.0, 29.0, 85.0, np.nan]}))
        self.assertEqual({row["check"] for row in checks}, {
            "output_present", "output_type", "output_integral",
            "output_domain", "output_value_labels", "output_range"})
        with self.assertRaisesRegex(vc.ContractError, "non-integer"):
            vc.validate_output(
                self.contract, pd.DataFrame({"age": [29.5]}))
        with self.assertRaisesRegex(vc.ContractError, "allowed range"):
            vc.validate_output(
                self.contract, pd.DataFrame({"age": [-1.0]}))
        with self.assertRaisesRegex(vc.ContractError, "non-finite"):
            vc.validate_output(
                self.contract, pd.DataFrame({"age": [float("inf")]}))
        with self.assertRaisesRegex(vc.ContractError, "boolean storage"):
            vc.validate_output(
                self.contract, pd.DataFrame({"age": [True, False]}))

    def test_no_usable_source_requires_an_all_missing_output(self):
        classification = age_classification("no_usable_source")
        vc.validate_classification_source(self.contract, classification)
        checks = vc.validate_output(
            self.contract, pd.DataFrame({"age": [np.nan, np.nan]}),
            classification=classification)
        self.assertEqual(checks[-1]["check"], "source_output")
        with self.assertRaisesRegex(vc.ContractError, "entirely missing"):
            vc.validate_output(
                self.contract, pd.DataFrame({"age": [20.0, np.nan]}),
                classification=classification)

    def test_a_selected_usable_source_cannot_produce_only_missing_age(self):
        classification = age_classification("exact_age_years")
        with self.assertRaisesRegex(vc.ContractError, "entirely missing"):
            vc.validate_output(
                self.contract, pd.DataFrame({"age": [np.nan, np.nan]}),
                classification=classification)

    def test_contract_receipt_keeps_review_required_visible(self):
        checks = vc.validate_classification_source(
            self.contract, age_classification("age_band_years"))
        receipt = vc.make_receipt(self.contract, checks)
        self.assertEqual(receipt["status"], "review_required")
        self.assertEqual(receipt["variable"], "age")
        self.assertEqual(len(receipt["contract_sha256"]), 64)

    def test_interval_recode_cannot_disguise_itself_as_exact_age(self):
        class Reader:
            @staticmethod
            def value_labels(_dataset):
                return {"age_band": {1: "0-4", 2: "85 years and older"}}

        session = SimpleNamespace(contract=self.contract, reader=Reader(),
                                  dataset="persons.dta")
        answer = {
            "transforms": [],
            "mapping": {"sources": [{"variable": "age_band"}]},
            "logic": {"response_map": [{
                "raw": 1, "raw_label": "0-4", "gld": 2,
                "gld_label": "2"}]},
        }
        with self.assertRaisesRegex(ValueError, "required imputation"):
            va.VariableSession._require_disclosed_imputation(
                session, answer, {})

    def test_interval_source_is_detected_without_a_response_map(self):
        class Reader:
            @staticmethod
            def value_labels(_dataset):
                return {"age_band": {1: "0-4", 2: "85 years and older"}}

        session = SimpleNamespace(contract=self.contract, reader=Reader(),
                                  dataset="persons.dta")
        answer = {
            "transforms": [],
            "mapping": {"sources": [{"variable": "age_band"}]},
            "logic": {"response_map": []},
        }
        with self.assertRaisesRegex(ValueError, "required imputation"):
            va.VariableSession._require_disclosed_imputation(
                session, answer, {})

        class NoLabels:
            @staticmethod
            def value_labels(_dataset):
                return {}

        session.reader = NoLabels()
        with self.assertRaisesRegex(ValueError, "required imputation"):
            va.VariableSession._require_disclosed_imputation(
                session, answer,
                {"age_band": [{"code": 1, "label": "0-4"}]})

    def test_exact_infant_code_is_not_mistaken_for_an_age_band(self):
        class Reader:
            @staticmethod
            def value_labels(_dataset):
                return {"raw_age": {0: "Under 1 year"}}

        session = SimpleNamespace(
            contract=self.contract, reader=Reader(), dataset="persons.dta",
            classification=age_classification("exact_age_years"))
        answer = {
            "transforms": [],
            "mapping": {"sources": [{"variable": "raw_age"}]},
            "logic": {"response_map": []},
        }
        va.VariableSession._require_disclosed_imputation(
            session, answer, {})

    def test_open_lower_age_band_is_refused(self):
        class Reader:
            @staticmethod
            def value_labels(_dataset):
                return {"age_band": {1: "Under 5 years"}}

        session = SimpleNamespace(contract=self.contract, reader=Reader(),
                                  dataset="persons.dta")
        answer = {
            "transforms": [],
            "mapping": {"sources": [{"variable": "age_band"}]},
            "logic": {"response_map": [{
                "raw": 1, "raw_label": "Under 5 years", "gld": 2,
                "gld_label": "2"}]},
        }
        with self.assertRaisesRegex(ValueError, "open lower"):
            va.VariableSession._require_disclosed_imputation(
                session, answer, {})


class TestCanonicalDomains(unittest.TestCase):
    def test_numeric_codes_are_closed_when_the_page_declares_them(self):
        contract = vc.compile_page(
            SCHEMA_ROOT / "DEM" / "VAR-male.md",
            source_name="DEM/VAR-male.md")
        labels = {
            "variables": {},
            "definitions": {"lblmale": {"1": "Male", "0": "Female"}},
            "values": {"male": "lblmale"},
        }
        checks = vc.validate_output(
            contract, pd.DataFrame({"male": [0.0, 1.0]}), labels=labels)
        self.assertEqual(
            next(row for row in checks
                 if row["check"] == "output_value_labels")["status"],
            "pass")
        with self.assertRaisesRegex(vc.ContractError, "canonical value"):
            vc.validate_output(
                contract, pd.DataFrame({"male": [9.0]}), labels=labels)

    def test_numeric_codes_reject_near_misses(self):
        contract = vc.compile_page(
            SCHEMA_ROOT / "DEM" / "VAR-male.md",
            source_name="DEM/VAR-male.md")
        labels = {
            "variables": {},
            "definitions": {"lblmale": {"1": "Male", "0": "Female"}},
            "values": {"male": "lblmale"},
        }
        with self.assertRaisesRegex(vc.ContractError, "canonical value"):
            vc.validate_output(
                contract,
                pd.DataFrame({"male": [0.0000000005, 0.9999999995]}),
                labels=labels)

    def test_numeric_canonical_labels_cannot_be_missing_or_reversed(self):
        contract = vc.compile_page(
            SCHEMA_ROOT / "DEM" / "VAR-male.md",
            source_name="DEM/VAR-male.md")
        frame = pd.DataFrame({"male": [0.0, 1.0]})
        missing = {
            "variables": {}, "definitions": {}, "values": {}}
        with self.assertRaisesRegex(vc.ContractError,
                                    "canonical value labels.*missing"):
            vc.validate_output(contract, frame, labels=missing)
        reversed_labels = {
            "variables": {},
            "definitions": {"lblmale": {"1": "Female", "0": "Male"}},
            "values": {"male": "lblmale"},
        }
        with self.assertRaisesRegex(vc.ContractError,
                                    "canonical value labels.*wrong label"):
            vc.validate_output(contract, frame, labels=reversed_labels)

    def test_string_code_contract_rejects_numeric_storage(self):
        contract = vc.compile_page(
            SCHEMA_ROOT / "SUR" / "VAR-isic_version.md",
            source_name="SUR/VAR-isic_version.md")
        vc.validate_output(
            contract, pd.DataFrame({"isic_version": ["isic_2", "isic_4"]}))
        with self.assertRaisesRegex(vc.ContractError, "must be string"):
            vc.validate_output(
                contract, pd.DataFrame({"isic_version": [2.0, 4.0]}))

    def test_relationcs_declares_numeric_storage_without_a_closed_domain(self):
        contract = vc.compile_page(
            SCHEMA_ROOT / "DEM" / "VAR-relationcs.md",
            source_name="DEM/VAR-relationcs.md")
        self.assertEqual(contract["output"]["storage_kind"], "numeric")
        vc.validate_output(contract, pd.DataFrame({"relationcs": [1.0, 9.0]}))
        with self.assertRaisesRegex(vc.ContractError, "must be numeric"):
            vc.validate_output(
                contract, pd.DataFrame({"relationcs": ["head", "spouse"]}))


class TestTrialContractBoundary(unittest.TestCase):
    def test_changed_preexisting_target_is_validated_during_try_block(self):
        contract = vc.compile_page(
            SCHEMA_ROOT / "DEM" / "VAR-male.md",
            source_name="DEM/VAR-male.md")
        labels = {
            "variables": {},
            "definitions": {"lblmale": {"1": "Male", "0": "Female"}},
            "values": {"male": "lblmale"},
        }
        session = object.__new__(va.VariableSession)
        session.case = "A"
        session.tool_counts = {"try_block": 0}
        session.contract = contract
        session.variable = "male"
        session.classification = None
        session._runs = {}
        session._run_block = lambda _block: {
            "refusal": "",
            "columns_created": [],
            "columns_changed": ["male"],
            "columns": pd.DataFrame({"male": [0.5]}),
            "labels": labels,
            "stats": {"male": {"n": 1, "missing": 0}},
        }
        session._count_lines = lambda _block: 1
        session._record = lambda *_args: None
        session._set_frame = lambda *_args: None
        session._stats_for_answer = lambda _name, found, _columns: found

        result = json.loads(session.try_block("replace male = 0.5\n"))
        self.assertIn("refusal", result)
        self.assertIn("binding contract", result["refusal"])


if __name__ == "__main__":
    unittest.main()

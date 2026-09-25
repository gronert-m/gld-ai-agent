"""The fourteen registry-backed variable-domain capabilities."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import variable_agent
import variable_contract
import variable_tool_registry as registry


def frame() -> pd.DataFrame:
    return pd.DataFrame({
        "age_raw": [20, 30, 40, 50], "age": [20, 30, 40, 50],
        "difficulty_raw": [1, 2, 3, 4], "difficulty": [1, 2, 3, 4],
        "hhid": ["01", "01", "02", "02"],
        "relationcs": [1, 2, 2, 3], "relationharm": [1, 2, 1, 3],
        "male": [1, 2, 2, 1], "hsize": [2, 2, 2, 2],
        "educat7": [1, 4, 5, 7], "educat5": [1, 3, 4, 5],
        "educat4": [1, 2, 3, 4], "educy": [0, 8, 10, 16],
        "work": [1, 0, 0, 1], "search": [0, 1, 0, 0],
        "available": [0, 1, 0, 0], "lstatus": [1, 2, 3, 1],
        "emp_raw": [1, np.nan, np.nan, 3], "empstat": [1, np.nan, np.nan, 3],
        "wage_exact": [100.0, np.nan, 300.0, np.nan],
        "wage_band": [1, 1, 2, 2], "occupation_cell": [1, 1, 2, 2],
        "wage_no_compen": [100.0, 100.0, 300.0, 300.0],
        "unitwage": [2, 2, 2, 2],
        "hours_raw": [40.0, 0.0, 20.0, 50.0],
        "whours": [40.0, 0.0, 20.0, 50.0],
        "industry_raw": ["0111", "4711", "0111", "4711"],
        "industrycat_isic": ["0111", "4711", "0111", "4711"],
        "industrycat10": [1, 6, 1, 6], "industrycat4": [1, 3, 1, 3],
        "isic_version": ["isic_4"] * 4,
        "occup_raw": ["1111", "5111", "1111", "5111"],
        "occup_isco": ["1111", "5111", "1111", "5111"],
        "occup": [1, 5, 1, 5], "occup_skill": [3, 2, 3, 2],
        "isco_version": ["isco_2008"] * 4,
        "weight_raw": [1.0, 2.0, 1.5, 2.5], "weight": [1.0, 2.0, 1.5, 2.5],
        "pid": ["0101", "0102", "0201", "0202"], "wave": [1, 1, 1, 1],
        "subnatid1": ["A", "A", "B", "B"],
        "subnatid2": ["A1", "A1", "B1", "B1"],
        "migrated_binary": [0, 1, 0, 1],
        "migrated_years": [np.nan, 2.0, np.nan, 5.0],
        "migrated_reason": [np.nan, 1, np.nan, 2],
    })


CASES = {
    "demography.age": ("age", {"mode": "exact", "source": "age_raw", "output": "age"}),
    "demography.functional_difficulty": (
        "eye_dsablty", {"domain": "seeing", "source": "difficulty_raw",
                        "output": "difficulty",
                        "mapping": [{"raw": n, "target": n} for n in range(1, 5)]}),
    "household.relationship": (
        "relationharm", {"hhid": "hhid", "relationcs": "relationcs",
                         "relationharm": "relationharm", "age": "age",
                         "male": "male", "hsize": "hsize",
                         "raw_head_codes": [1], "raw_spouse_codes": [2]}),
    "education.attainment": (
        "educat7", {"educat7": "educat7", "educat5": "educat5",
                    "educat4": "educat4", "educy": "educy", "age": "age"}),
    "labor.force_state": (
        "lstatus", {"output": "lstatus",
                    "employment_blocks": [{"column": "work", "values": [1]}],
                    "search": {"column": "search", "values": [1]},
                    "available": {"column": "available", "values": [1]}}),
    "labor.employment_arrangement": (
        "empstat", {"family": "empstat", "source": "emp_raw",
                    "output": "empstat",
                    "mapping": [{"raw": 1, "target": 1},
                                {"raw": 3, "target": 3}],
                    "universe": {"column": "lstatus", "values": [1]}}),
    "labor.wage_ledger": (
        "wage_no_compen", {"output": "wage_no_compen",
            "exact_source": "wage_exact", "bracket_source": "wage_band",
            "brackets": [{"code": 1, "lower": 0, "upper": 200},
                         {"code": 2, "lower": 200, "upper": 400}],
            "donor_tiers": [["occupation_cell"]], "minimum_donors": 1,
            "donor_statistic": "mean", "unit": "unitwage"}),
    "labor.work_time": (
        "whours", {"output": "whours", "direct_source": "hours_raw",
                    "period": "week"}),
    "classification.isic": (
        "industrycat_isic", {"revision": "isic_4", "source": "industry_raw",
            "output": "industrycat_isic",
            "crosswalk": [{"raw": "0111", "target": "0111"},
                          {"raw": "4711", "target": "4711"}]}),
    "classification.isco": (
        "occup_isco", {"revision": "isco_2008", "source": "occup_raw",
            "output": "occup_isco",
            "crosswalk": [{"raw": "1111", "target": "1111"},
                          {"raw": "5111", "target": "5111"}]}),
    "survey.weight_basis": (
        "weight", {"candidates": ["weight_raw"], "selected": "weight"}),
    "survey.identifier_panel": (
        "pid", {"id": "pid", "wave": "wave"}),
    "geography.hierarchy": (
        "subnatid1", {"levels": ["subnatid1", "subnatid2"], "hhid": "hhid"}),
    "migration.usual_residence": (
        "migrated_binary", {"migrated": "migrated_binary",
                            "years": "migrated_years", "reference_years": 10,
                            "followups": ["migrated_reason"]}),
}


def context(variable: str) -> dict:
    return {"variable": variable, "frame": frame(),
            "input_fingerprint": "a" * 64, "block_sha256": None}


def test_registry_has_exactly_the_fourteen_named_capabilities():
    assert len(registry.CAPABILITIES) == 14
    assert set(registry.REGISTRY) == set(CASES)
    assert len(registry.registry_manifest()) == 64


@pytest.mark.parametrize("check_id", sorted(CASES))
def test_each_capability_runs_through_the_registry(check_id):
    variable, arguments = CASES[check_id]
    plan = registry.compile_plan(variable)
    receipt = registry.run(check_id, arguments, context(variable), plan)
    assert receipt["capability"] == check_id
    assert receipt["variable"] == variable
    assert receipt["status"] in {"pass", "review_required"}
    assert receipt["registry_manifest"] == registry.registry_manifest()
    assert receipt["counts"]["rows"] == 4
    assert all(isinstance(value, int) and not isinstance(value, bool)
               for value in receipt["counts"].values())
    assert not [flag for flag in receipt["flags"] if flag["severity"] == "error"]


def test_plan_rejects_unknown_and_stale_capabilities():
    with pytest.raises(ValueError, match="unknown capability"):
        registry.compile_plan("age", [{"id": "unknown.check"}])
    plan = registry.compile_plan("age")
    plan["registry_manifest"] = "0" * 64
    with pytest.raises(ValueError, match="stale registry"):
        registry.validate_plan(plan)


def test_plan_cannot_be_reused_for_another_variable():
    plan = registry.compile_plan("age")
    with pytest.raises(ValueError, match="different variable"):
        registry.run("demography.age", CASES["demography.age"][1],
                     context("educy"), plan)


def test_page_config_is_allow_listed_and_overrides_model_arguments():
    plan = registry.compile_plan("wage_no_compen", [{
        "id": "labor.wage_ledger", "requirement": "required",
        "config": {"minimum_donors": 1, "donor_statistic": "mean"}}])
    bad = copy.deepcopy(plan)
    bad["capabilities"][0]["config"]["python_handler"] = "anything"
    with pytest.raises(ValueError, match="invalid config"):
        registry.validate_plan(bad)
    arguments = copy.deepcopy(CASES["labor.wage_ledger"][1])
    arguments["minimum_donors"] = 99
    receipt = registry.run("labor.wage_ledger", arguments,
                           context("wage_no_compen"), plan)
    assert receipt["counts"]["donor_imputed"] == 2
    assert receipt["counts"]["bracket_fallback"] == 0


def test_tool_schema_exposes_each_capability_argument_contract():
    plan = registry.compile_plan("age", [{
        "id": "demography.age", "requirement": "required",
        "config": {"mode": "exact", "output": "age"}}])
    schema = registry.tool_schema(plan)["input_schema"]["oneOf"][0]
    arguments = schema["properties"]["arguments"]
    assert arguments["required"] == []
    assert set(arguments["properties"]) >= {"mode", "source", "output", "bands"}


def test_wage_check_flags_replacement_of_an_exact_reporter():
    bad_frame = frame()
    bad_frame.loc[0, "wage_no_compen"] = 150
    variable, arguments = CASES["labor.wage_ledger"]
    ctx = context(variable)
    ctx["frame"] = bad_frame
    receipt = registry.run("labor.wage_ledger", arguments, ctx,
                           registry.compile_plan(variable))
    assert receipt["status"] == "flag"
    assert receipt["counts"]["exact_values_changed"] == 1


def test_labor_status_check_flags_overlapping_employment_routes():
    variable, arguments = CASES["labor.force_state"]
    arguments = copy.deepcopy(arguments)
    arguments["employment_blocks"].append({"column": "work", "values": [1]})
    receipt = registry.run("labor.force_state", arguments, context(variable),
                           registry.compile_plan(variable))
    assert receipt["status"] == "flag"
    assert receipt["counts"]["employment_overlap_rows"] == 2


def test_age_check_flags_a_missing_output_when_exact_age_exists():
    variable, arguments = CASES["demography.age"]
    bad_frame = frame()
    bad_frame.loc[0, "age"] = np.nan
    ctx = context(variable)
    ctx["frame"] = bad_frame
    receipt = registry.run("demography.age", arguments, ctx,
                           registry.compile_plan(variable))
    assert receipt["status"] == "flag"
    assert receipt["counts"]["missing_expected"] == 1


def test_isic_family_check_uses_the_broad_target_contract():
    variable = "industrycat10"
    arguments = {"revision": "isic_4", "source": "industrycat_isic",
                 "output": "industrycat10"}
    receipt = registry.run("classification.isic", arguments,
                           context(variable), registry.compile_plan(variable))
    assert receipt["status"] == "pass"
    assert receipt["counts"]["compared"] == 4


def test_isco_family_check_uses_the_skill_target_contract():
    variable = "occup_skill"
    arguments = {"revision": "isco_2008", "source": "occup",
                 "output": "occup_skill"}
    receipt = registry.run("classification.isco", arguments,
                           context(variable), registry.compile_plan(variable))
    assert receipt["status"] == "pass"
    assert receipt["counts"]["compared"] == 4


def test_classification_derivation_flags_unmapped_source_values():
    bad_frame = frame()
    bad_frame.loc[0, "industrycat_isic"] = "ZZZZ"
    variable = "industrycat10"
    ctx = context(variable)
    ctx["frame"] = bad_frame
    receipt = registry.run(
        "classification.isic",
        {"revision": "isic_4", "source": "industrycat_isic",
         "output": "industrycat10"}, ctx, registry.compile_plan(variable))
    assert receipt["status"] == "flag"
    assert receipt["counts"]["unmapped_source"] == 1


def test_skill_derivation_requires_missing_output_for_armed_forces():
    bad_frame = frame()
    bad_frame.loc[0, "occup"] = 10
    variable = "occup_skill"
    ctx = context(variable)
    ctx["frame"] = bad_frame
    receipt = registry.run(
        "classification.isco",
        {"revision": "isco_2008", "source": "occup",
         "output": "occup_skill"}, ctx, registry.compile_plan(variable))
    assert receipt["status"] == "flag"
    assert receipt["counts"]["unexpected_output"] == 1


def _classification_receipt(check_id, variable, local, arguments):
    ctx = context(variable)
    ctx["frame"] = local
    return registry.run(check_id, arguments, ctx,
                        registry.compile_plan(variable))


def test_isic_profiles_leading_zero_loss_against_every_revision():
    local = pd.DataFrame({"raw": [111, 4711],
                          "standard": ["0111", "4711"]})
    receipt = _classification_receipt(
        "classification.isic", "industrycat_isic", local,
        {"revision": "isic_4", "source": "raw", "output": "standard",
         "source_width": 4, "selected_format": "left_pad_4"})
    assert receipt["status"] == "review_required"
    assert receipt["counts"]["profile_pairs_tested"] == 24
    assert receipt["counts"][
        "profile__raw__isic_4__matched_rows"] == 1
    assert receipt["counts"][
        "profile__left_pad_4__isic_4__matched_rows"] == 2
    assert receipt["counts"][
        "profile__left_pad_4_first2_00__isic_4__matched_rows"] == 2
    assert receipt["counts"]["selected_format_disagreements"] == 0
    assert receipt["reference_hashes"]["isic_codes.txt"] == (
        "53b20d0b36f4a142a44c76b1e09b8d6501c85ab937440242e84edd1d64193ebb")


@pytest.mark.parametrize(
    "source,expected,source_width",
    [([214, 511], ["2140", "5110"], 3),
     ([11, 51], ["1100", "5100"], 2)],
)
def test_isco_right_pads_true_two_and_three_digit_groups(
        source, expected, source_width):
    local = pd.DataFrame({"raw": source, "standard": expected})
    receipt = _classification_receipt(
        "classification.isco", "occup_isco", local,
        {"revision": "isco_2008", "source": "raw", "output": "standard",
         "source_width": source_width, "selected_format": "right_pad_4"})
    assert receipt["status"] == "review_required"
    assert receipt["counts"]["selected_format_supported_rows"] == 2
    assert receipt["counts"]["selected_format_disagreements"] == 0
    assert receipt["counts"][
        "profile__left_pad_4__isco_2008__matched_rows"] == 0


def test_isco_can_test_and_select_a_documented_long_code_truncation():
    local = pd.DataFrame({"raw": [214012, 511099],
                          "standard": ["2140", "5110"]})
    receipt = _classification_receipt(
        "classification.isco", "occup_isco", local,
        {"revision": "isco_2008", "source": "raw", "output": "standard",
         "selected_format": "truncate_4"})
    assert receipt["counts"][
        "profile__truncate_4__isco_2008__matched_rows"] == 2
    assert receipt["counts"]["selected_format_unmatched_rows"] == 0


def test_explicit_isic_crosswalk_is_authoritative_over_format_guesses():
    local = pd.DataFrame({"raw": ["local-a", "local-b"],
                          "standard": ["0111", "4711"]})
    receipt = _classification_receipt(
        "classification.isic", "industrycat_isic", local,
        {"revision": "isic_4", "source": "raw", "output": "standard",
         "selected_format": "raw",
         "crosswalk": [{"raw": "local-a", "target": "0111"},
                       {"raw": "local-b", "target": "4711"}]})
    assert receipt["status"] == "pass"
    assert receipt["counts"]["crosswalk_used"] == 1
    assert receipt["counts"]["crosswalk_covered_rows"] == 2
    assert receipt["counts"]["crosswalk_disagreements"] == 0
    assert receipt["counts"][
        "profile__raw__isic_4__matched_rows"] == 0
    receipt_text = json.dumps(receipt)
    assert "local-a" not in receipt_text
    assert "0111" not in receipt_text


def test_materialized_crosswalk_column_avoids_sending_a_large_mapping():
    local = pd.DataFrame({"raw": ["national-1", "national-2"],
                          "official_crosswalk": ["2140", "5110"],
                          "standard": ["2140", "5110"]})
    receipt = _classification_receipt(
        "classification.isco", "occup_isco", local,
        {"revision": "isco_2008", "source": "raw", "output": "standard",
         "crosswalk_column": "official_crosswalk"})
    assert receipt["status"] == "pass"
    assert receipt["counts"]["crosswalk_used"] == 1
    assert receipt["counts"]["crosswalk_column_used"] == 1
    assert receipt["counts"]["crosswalk_covered_rows"] == 2


def test_crosswalk_targets_must_exist_in_the_declared_revision():
    local = pd.DataFrame({"raw": ["local"], "standard": [pd.NA]})
    receipt = _classification_receipt(
        "classification.isic", "industrycat_isic", local,
        {"revision": "isic_4", "source": "raw", "output": "standard",
         "crosswalk": [{"raw": "local", "target": "ZZZZ"}]})
    assert receipt["status"] == "flag"
    assert receipt["counts"]["crosswalk_invalid_target_rows"] == 1
    assert any(row["kind"] == "crosswalk_target"
               for row in receipt["flags"])


def test_classification_profile_applies_the_one_percent_review_rule():
    source = ["0111"] * 197 + ["not-a-code"] * 3
    output = ["0111"] * 197 + [pd.NA] * 3
    local = pd.DataFrame({"raw": source, "standard": output})
    receipt = _classification_receipt(
        "classification.isic", "industrycat_isic", local,
        {"revision": "isic_4", "source": "raw", "output": "standard",
         "selected_format": "raw"})
    assert receipt["status"] == "flag"
    assert receipt["counts"][
        "selected_format_unmatched_codes_over_1pct"] == 1
    assert receipt["counts"][
        "selected_format_total_unmatched_over_1pct"] == 1


def test_true_one_digit_isco_source_leaves_detailed_output_missing():
    local = pd.DataFrame({"raw": [1, 2, 5],
                          "standard": [pd.NA, pd.NA, pd.NA]})
    receipt = _classification_receipt(
        "classification.isco", "occup_isco", local,
        {"revision": "isco_2008", "source": "raw", "output": "standard",
         "source_width": 1, "selected_format": "right_pad_4"})
    assert receipt["status"] == "review_required"
    assert receipt["counts"]["one_digit_source_rows"] == 3
    assert receipt["counts"]["one_digit_output_rows"] == 0
    assert receipt["counts"]["selected_format_supported_rows"] == 0


def test_broad_classification_triangulates_but_does_not_override_detail():
    local = pd.DataFrame({"raw": ["0111", "4711"],
                          "standard": ["0111", "4711"],
                          "broad": [10, 6]})
    receipt = _classification_receipt(
        "classification.isic", "industrycat_isic", local,
        {"revision": "isic_4", "source": "raw", "output": "standard",
         "selected_format": "raw", "broad_source": "broad"})
    assert receipt["status"] == "review_required"
    assert receipt["counts"]["broad_compared"] == 2
    assert receipt["counts"]["broad_disagreements"] == 1


def test_isic_version_check_uses_the_same_full_match_matrix():
    local = pd.DataFrame({"raw": [111, 4711],
                          "version": ["isic_4", "isic_4"]})
    receipt = _classification_receipt(
        "classification.isic", "isic_version", local,
        {"revision": "isic_4", "source": "raw", "output": "version",
         "source_width": 4, "selected_format": "left_pad_4"})
    assert receipt["status"] == "review_required"
    assert receipt["counts"]["selected_format_matched_rows"] == 2
    assert receipt["counts"][
        "profile__left_pad_4__isic_3__matched_rows"] == 1
    assert receipt["counts"][
        "profile__left_pad_4__isic_4__matched_rows"] == 2


def test_one_digit_isco_source_cannot_establish_the_version():
    local = pd.DataFrame({"raw": [1, 2],
                          "version": ["isco_2008", "isco_2008"]})
    receipt = _classification_receipt(
        "classification.isco", "isco_version", local,
        {"revision": "isco_2008", "source": "raw", "output": "version",
         "source_width": 1, "selected_format": "right_pad_4"})
    assert receipt["status"] == "flag"
    assert receipt["counts"]["one_digit_version_claim"] == 1


def test_geography_allows_codes_that_restart_inside_each_parent():
    local = frame()
    local["subnatid2"] = ["01", "01", "01", "01"]
    variable, arguments = CASES["geography.hierarchy"]
    ctx = context(variable)
    ctx["frame"] = local
    receipt = registry.run("geography.hierarchy", arguments, ctx,
                           registry.compile_plan(variable))
    assert receipt["status"] == "pass"


def test_migration_followup_without_binary_status_is_flagged():
    local = frame()
    local.loc[1, "migrated_binary"] = np.nan
    variable, arguments = CASES["migration.usual_residence"]
    ctx = context(variable)
    ctx["frame"] = local
    receipt = registry.run("migration.usual_residence", arguments, ctx,
                           registry.compile_plan(variable))
    assert receipt["status"] == "flag"
    assert receipt["counts"]["followup_without_migrant_status"] == 1


def test_tool_receipts_never_return_model_arguments_or_continuous_values():
    variable, arguments = CASES["labor.wage_ledger"]
    arguments = copy.deepcopy(arguments)
    arguments["donor_tiers"] = [["occupation_cell"]]
    receipt = registry.run("labor.wage_ledger", arguments, context(variable),
                           registry.compile_plan(variable))
    text = json.dumps(receipt)
    assert "occupation_cell" not in text
    assert "wage_exact" not in text
    assert "300.0" not in text
    assert set(receipt) == {
        "schema_version", "capability", "capability_version", "variable",
        "status", "summary", "counts", "flags", "arguments_sha256",
        "input_fingerprint", "block_sha256", "registry_manifest",
        "reference_hashes"}


def test_all_gld_pages_compile_with_a_deterministic_tool_plan():
    root = Path(__file__).parents[3] / "Environment Prepping" / "GLD Schema"
    pages = list(root.rglob("VAR-*.md"))
    enabled = 0
    for page in pages:
        contract = variable_contract.compile_page(
            page, source_name=f"{page.parent.name}/{page.name}")
        registry.validate_plan(contract["tool_plan"])
        enabled += bool(contract["tool_plan"]["capabilities"])
    assert len(pages) == 176
    assert enabled == 134


def _age_page(*, required: bool = False) -> str:
    binding = "" if not required else """binding:
  checks:
    - id: demography.age
      requirement: required
      config: {}
"""
    return """---
variable_id: VAR-age
canonical_label: "Age in years"
variable_name: age
module_id: MOD-DEM
gld_version: "1.0"
schema_version: "1"
status: draft
tier: test
unit_of_analysis: individual
mapping_role: atomic
data_type: numeric_integer
value_codes: null
allowed_range: {min: 0}
derived_from: []
derives_to: []
country_parameters: []
prerequisites: []
rules: []
exceptions: []
external_standards: []
source_hints: {question_keywords: [], typical_section_names: []}
""" + binding + """---

## Definition

Age in years.
"""


class _Reader:
    def __init__(self):
        self._frame = frame()

    def frame(self, _name):
        return self._frame

    def columns(self, _name):
        return [(name, "") for name in self._frame.columns]

    def value_labels(self, _name):
        return {}


def test_variable_session_exposes_only_its_compiled_domain_check_and_keeps_receipt():
    contract = variable_contract.compile_page(_age_page(), source_name="DEM/VAR-age.md")
    brief = {"variable": "age", "survey": "TST_2024_LFS", "blocks": [
        {"name": "gld_knowledge", "contract": contract,
         "contract_sha256": variable_contract.contract_hash(contract),
         "guidance": "Age in years."},
        {"name": "survey_context", "content": {"datasets": {"D1": "person.dta"}}},
        {"name": "candidates", "section": "demography", "entry": {}},
        {"name": "evidence_pack", "questions": [], "pages": []},
    ]}
    session = variable_agent.VariableSession(brief, _Reader(), dataset="person.dta")
    tool = next(row for row in session.tool_schemas()
                if row["name"] == "run_variable_check")
    choice = tool["input_schema"]["oneOf"][0]
    assert choice["properties"]["check"]["const"] == "demography.age"
    assert choice["properties"]["arguments"]["required"] == ["mode", "output"]
    answer = json.loads(session.run_variable_check(
        "demography.age", {"mode": "exact", "source": "age_raw", "output": "age"}))
    assert answer["status"] == "pass"
    assert session.variable_tool_receipts == [answer]


def test_required_check_must_run_before_the_card_can_be_built():
    contract = variable_contract.compile_page(
        _age_page(required=True), source_name="DEM/VAR-age.md")
    brief = {"variable": "age", "survey": "TST_2024_LFS", "blocks": [
        {"name": "gld_knowledge", "contract": contract,
         "contract_sha256": variable_contract.contract_hash(contract),
         "guidance": "Age in years."},
        {"name": "survey_context", "content": {"datasets": {"D1": "person.dta"}}},
        {"name": "candidates", "section": "demography", "entry": {}},
        {"name": "evidence_pack", "questions": [], "pages": []},
    ]}
    session = variable_agent.VariableSession(brief, _Reader(), dataset="person.dta")
    with pytest.raises(ValueError, match="requires variable check"):
        session._refresh_variable_tool_receipts()


def test_called_check_is_recomputed_against_the_final_block():
    contract = variable_contract.compile_page(_age_page(), source_name="DEM/VAR-age.md")
    brief = {"variable": "age", "survey": "TST_2024_LFS", "blocks": [
        {"name": "gld_knowledge", "contract": contract,
         "contract_sha256": variable_contract.contract_hash(contract),
         "guidance": "Age in years."},
        {"name": "survey_context", "content": {"datasets": {"D1": "person.dta"}}},
        {"name": "candidates", "section": "demography", "entry": {}},
        {"name": "evidence_pack", "questions": [], "pages": []},
    ]}
    session = variable_agent.VariableSession(brief, _Reader(), dataset="person.dta")
    session.run_variable_check(
        "demography.age", {"mode": "exact", "source": "age_raw", "output": "age"})
    session._frame_block = "gen age = age_raw"
    session._refresh_variable_tool_receipts()
    assert session.variable_tool_receipts[0]["block_sha256"] == hashlib.sha256(
        session._frame_block.encode("utf-8")).hexdigest()

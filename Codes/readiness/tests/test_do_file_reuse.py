"""Reuse assessments remain scoped, cited candidates and never approvals."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from do_file_reuse import assess_reuse, MAX_RESPONSE_CHARS
import do_file_reuse


def variable(label="Age", **fields):
    record = {"label": label, "label_source": "raw", "storage_type": "double",
              "display_format": "%9.0g", "value_label_name": "age_labels", "statistics": {},
              "categories": {"1": {"code": "1", "label": "First", "label_source": "raw",
                                   "n_obs": None, "citation": "value label 1"}},
              "categories_available": True, "citation": "variable q1"}
    record.update(fields)
    return record


def profile(variables=None, kind="dataset_metadata"):
    return {"source": {"path": "/survey/Data/Stata/raw.dta", "kind": kind, "dataset": "raw.dta"},
            "variables": {"q1": variable()} if variables is None else variables,
            "category_basis": "defined_labels", "notes": []}


def output(name="educat7", inputs=None, **fields):
    record = {"variable": name, "raw_inputs": ["q1"] if inputs is None else inputs,
              "unresolved_inputs": [], "line_start": 10, "line_end": 12,
              "commands": [{"line_start": 10, "line_end": 10, "text": f"gen {name} = q1"}],
              "label": "Education level", "warnings": [], "analysis_complete": True,
              "input_occurrences": [{"name": "q1", "start": 14, "end": 16}]}
    record.update(fields)
    return record


def analysis(outputs=None, **fields):
    record = {"outputs": [output()] if outputs is None else outputs, "issues": [],
              "analysis_complete": True, "statement_count": 1, "notes": []}
    record.update(fields)
    return record


def status(result):
    return next(row["status"] for row in result["items"] if row["type"] == "output")


def bounded(result):
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
    assert len(encoded) <= MAX_RESPONSE_CHARS
    assert json.loads(encoded) == result


def test_compatible_inputs_produce_candidate_with_mandatory_checks_not_approval():
    result = assess_reuse(analysis(), profile(), profile())
    assert status(result) == "reuse_candidate"
    assert result["summary"]["candidate_statuses_are_not_approval"]
    item = result["items"][0]
    assert set(item["required_checks"]) >= {"questionnaire", "universe", "routing", "codes", "units", "construction"}
    assert "not approval" in " ".join(item["reasons"])
    dep = next(row for row in result["items"] if row["type"] == "dependency")
    assert dep["current"]["citation"] and dep["reference"]["citation"]
    assert dep["selection"] == "exact_name"
    bounded(result)


def test_explicit_rename_mapping_is_candidate_and_does_not_mutate_inputs():
    current, reference = profile({"qnew": variable()}), profile()
    before = deepcopy((current, reference))
    result = assess_reuse(analysis(), current, reference, mappings={"q1": "qnew"})
    assert status(result) == "rename_candidate"
    dep = next(row for row in result["items"] if row["type"] == "dependency")
    assert dep["selection"] == "explicit_mapping"
    assert dep["target"] == "qnew"
    assert (current, reference) == before


def test_unique_meaningful_label_match_is_unconfirmed_not_applied():
    result = assess_reuse(analysis(), profile({"age_new": variable()}), profile())
    assert status(result) == "rename_candidate"
    dep = next(row for row in result["items"] if row["type"] == "dependency")
    assert dep["selection"] == "unconfirmed_suggestion"
    assert dep["candidate_count"] == 1
    candidate = next(row for row in result["items"] if row["type"] == "rename_candidate")
    assert candidate["current"]["label_source"] == "raw"
    assert candidate["reference"]["citation"]


def test_ambiguous_rename_matches_remain_unresolved_and_all_are_paged():
    current = profile({f"age{n}": variable() for n in range(40)})
    result = assess_reuse(analysis(), current, profile(), limit=100)
    assert status(result) == "unresolved"
    dep = next(row for row in result["items"] if row["type"] == "dependency")
    assert dep["candidate_count"] == 40
    assert "target" not in dep
    seen, offset = set(), 0
    while True:
        page = assess_reuse(analysis(), current, profile(), offset=offset, limit=5)
        seen.update(row["target"] for row in page["items"] if row["type"] == "rename_candidate")
        if page["next_offset"] is None:
            break
        assert page["next_offset"] > offset
        offset = page["next_offset"]
        bounded(page)
    assert seen == {f"age{n}" for n in range(40)}


@pytest.mark.parametrize("label,source", [("Status", "raw"), ("Age", "proposed (sure)"), ("Age", "unspecified")])
def test_generic_or_unverified_labels_are_not_strong_rename_evidence(label, source):
    current = profile({"other": variable(label, label_source=source)})
    reference = profile({"q1": variable(label)})
    result = assess_reuse(analysis(), current, reference)
    assert status(result) == "input_gap"
    assert not any(row["type"] == "rename_candidate" for row in result["items"])


def test_similar_labels_with_different_family_roles_do_not_guess_a_match():
    current = profile({"school_mother": variable("Highest level of education of mother")})
    reference = profile({"q1": variable("Highest level of education")})
    result = assess_reuse(analysis(), current, reference)
    assert status(result) == "input_gap"


@pytest.mark.parametrize("changes", [{"label": "Age of youngest child"}, {"storage_type": "str2"},
                                      {"label_source": "proposed (unsure)"},
                                      {"categories": {"2": {"code": "2", "label": "Different", "label_source": "raw"}}}])
def test_same_name_changes_require_recode_and_questionnaire_review(changes):
    current = profile({"q1": variable(**changes)})
    result = assess_reuse(analysis(), current, profile())
    assert status(result) == "recode_review"
    assert result["items"][0]["required_checks"]["questionnaire"]


def test_category_basis_difference_is_unverified_not_a_claim_about_missing_codes():
    current = profile()
    current["category_basis"] = "observed_codes"
    result = assess_reuse(analysis(), current, profile())
    assert status(result) == "recode_review"
    dep = next(row for row in result["items"] if row["type"] == "dependency")
    assert dep["compatibility"]["category_comparison"] == "not_comparable"
    assert "category_codes" not in dep["compatibility"]["differences"]


def test_input_gap_is_only_selected_inventory_and_missing_reference_is_unresolved():
    result = assess_reuse(analysis(), profile({}), profile())
    assert status(result) == "input_gap"
    assert "whole survey" in " ".join(result["notes"])
    missing = assess_reuse(analysis(), profile(), profile({}))
    assert status(missing) == "unresolved"
    dep = next(row for row in missing["items"] if row["type"] == "dependency")
    assert "not evidence" in dep["reason"]


def test_explicit_derived_raw_alternative_requires_definition_checks():
    current = profile({"already_schooled": variable("Schooling category")})
    result = assess_reuse(analysis(), current, profile(), derived={"educat7": "already_schooled"})
    assert status(result) == "derived_candidate"
    alternative = next(row for row in result["items"] if row["type"] == "derived_candidate")
    assert alternative["selection"] == "explicit_derived_mapping"
    assert "universe" in " ".join(result["items"][0]["proposed_actions"])


def test_existing_raw_output_name_is_derived_hint_and_gen_collision_not_working_code():
    current = profile({"educat7": variable("Education level")})
    result = assess_reuse(analysis(), current, profile())
    assert status(result) == "derived_candidate"
    assert result["items"][0]["target_name_collision"]
    assert result["summary"]["output_name_collisions"] == 1
    assert "do not automatically drop" in " ".join(result["items"][0]["proposed_actions"])


def test_unknown_context_and_placeholder_logic_cannot_be_reuse_candidates():
    placeholder = output(inputs=[], commands=[{"line_start": 1, "line_end": 1, "text": "gen educat7 = ."}])
    result = assess_reuse(analysis([placeholder]), profile(), profile())
    assert status(result) == "unresolved"
    incomplete = output(analysis_complete=False, unresolved_inputs=["macro_or_unknown"])
    result = assess_reuse(analysis([incomplete]), profile(), profile())
    assert status(result) == "unresolved"
    assert result["summary"]["outputs_with_incomplete_analysis"] == 1
    assert not result["summary"]["analysis_complete"]


def test_later_global_issue_keeps_known_output_inventory_but_not_complete_claim():
    issue = {"line_start": 20, "line_end": 20, "text": "merge unknown", "reason": "unresolved data context"}
    result = assess_reuse(analysis(analysis_complete=False, issues=[issue]), profile(), profile())
    assert result["summary"]["recognized_outputs"] == 1
    assert result["summary"]["status_counts"]["reuse_candidate"] == 1
    assert result["summary"]["unknown_operations"] == 1
    assert not result["summary"]["analysis_complete"]
    assert result["summary"]["denominator"].startswith("recognized outputs only")
    assert any(row["type"] == "analysis_issue" for row in result["items"])


def test_special_checks_cover_ids_weights_lstatus_and_recode_carrythrough():
    outputs = [output("hhid"), output("weight"), output("lstatus"),
               output("empstat", commands=[{"line_start": 10, "line_end": 10,
                                            "text": "recode q1 (1 2=1) (5=3), gen(empstat)"}])]
    result = assess_reuse(analysis(outputs), profile(), profile(), limit=100)
    by_name = {row["output"]: row for row in result["items"] if row["type"] == "output"}
    assert "identifiers" in by_name["hhid"]["required_checks"]
    assert "weights" in by_name["weight"]["required_checks"]
    assert "labor_status" in by_name["lstatus"]["required_checks"]
    assert "carry omitted codes through unchanged" in by_name["empstat"]["required_checks"]["recode_carrythrough"]


def test_saved_snapshot_adds_availability_refresh_check():
    current = profile(kind="workbook")
    current["notes"] = ["Saved workbook snapshot; source data may have changed."]
    result = assess_reuse(analysis(), current, profile())
    assert result["availability_basis"] == "saved_profile_snapshot"
    assert "raw_availability" in result["items"][0]["required_checks"]
    assert result["context_notes"]["current"]["notes"] == current["notes"]


def test_effective_many_to_one_identity_and_explicit_map_are_flagged():
    reference = profile({"q1": variable(), "q2": variable()})
    result = assess_reuse(analysis([output(inputs=["q1", "q2"])]), profile(), reference,
                          mappings={"q2": "q1"})
    assert status(result) == "unresolved"
    assert result["items"][0]["many_to_one_targets"] == ["q1"]


@pytest.mark.parametrize("kwargs", [{"mappings": {"absent": "q1"}}, {"mappings": {"q1": "absent"}},
                                    {"mappings": {"q1;erase": "q1"}}, {"derived": {"unknown_output": "q1"}},
                                    {"derived": {"educat7": "absent"}}, {"mappings": []},
                                    {"offset": True}, {"limit": False}, {"limit": 101}, {"limit": 0},
                                    {"query": "x" * 501}])
def test_invalid_mapping_and_page_requests_are_errors(kwargs):
    assert assess_reuse(analysis(), profile(), profile(), **kwargs)["status"] == "error"


def test_explicit_many_to_one_map_is_rejected():
    reference = profile({"q1": variable(), "q2": variable()})
    result = assess_reuse(analysis(), profile(), reference, mappings={"q1": "q1", "q2": "q1"})
    assert result["status"] == "error"
    assert "many-to-one" in result["error"]


def test_full_counts_precede_query_and_pagination_all_dependency_evidence_retrievable():
    outputs = [output(f"derived{number}") for number in range(40)]
    current, reference = profile(), profile()
    seen, offset = set(), 0
    while True:
        result = assess_reuse(analysis(outputs), current, reference, offset=offset, limit=3)
        assert result["summary"]["status_counts"]["reuse_candidate"] == 40
        assert result["summary"]["recognized_outputs"] == 40
        seen.update((row["type"], row.get("output")) for row in result["items"])
        bounded(result)
        if result["next_offset"] is None:
            break
        assert result["next_offset"] > offset
        offset = result["next_offset"]
    assert len(seen) == 80
    filtered = assess_reuse(analysis(outputs), current, reference, query="derived39", limit=1)
    assert filtered["summary"]["recognized_outputs"] == 40
    assert filtered["items"][0]["output"] == "derived39"


def test_long_command_evidence_is_clipped_after_assessment_with_valid_json():
    large = output(commands=[{"line_start": 10, "line_end": 10, "text": "gen educat7 = q1 " + '"\\' * 3000}])
    result = assess_reuse(analysis([large]), profile(), profile())
    assert status(result) == "reuse_candidate"
    assert result["items"][0]["item_clipped"]
    assert result["items"][0]["clipped_fields"]
    bounded(result)


@pytest.mark.parametrize("name", ["mappings", "derived"])
def test_mapping_count_is_bounded_at_runtime(name):
    variables = {f"q{n}": variable() for n in range(101)}
    outputs = [output(f"out{n}", inputs=[f"q{n}"]) for n in range(101)]
    values = {f"q{n}" if name == "mappings" else f"out{n}": f"q{n}" for n in range(101)}
    result = assess_reuse(analysis(outputs), profile(variables), profile(variables), **{name: values})
    assert result["status"] == "error"
    assert "at most 100" in result["error"]


@pytest.mark.parametrize("commands", [
    ["gen educat7 = .", "replace educat7 = . if q1 > 0"],
    ["g educat7 = .a", "rep educat7 = . if q1 > 0"],
    ['gen str2 educat7 = ""', 'replace educat7 = "" in 1/2'],
])
def test_conditional_all_missing_initialization_is_unresolved(commands):
    item = output(commands=[{"text": text} for text in commands])
    result = assess_reuse(analysis([item]), profile(), profile())
    assert status(result) == "unresolved"
    assert "placeholder" in " ".join(result["items"][0]["reasons"])


def test_conditional_raw_replacement_is_not_placeholder_or_creation():
    item = output("q1", commands=[{"text": "rep q1 = . if q1 < 0"}], creates_output=False)
    result = assess_reuse(analysis([item]), profile(), profile())
    assert status(result) == "reuse_candidate"
    assert not result["items"][0]["target_name_collision"]


@pytest.mark.parametrize("command", ["g educat7 = q1", "rename q1 educat7", "ren q1 educat7",
                                      "recode q1 other (1=0), gen(educat7 final)"])
def test_supported_creation_forms_detect_current_raw_name_collisions(command):
    current = profile({"q1": variable(), "educat7": variable()})
    result = assess_reuse(analysis([output(commands=[{"text": command}])]), current, profile())
    assert status(result) == "recode_review"
    assert result["items"][0]["target_name_collision"]


def test_parser_creation_flag_takes_precedence_over_syntax_fallback():
    item = output(commands=[], creates_output=True)
    result = assess_reuse(analysis([item]), profile({"q1": variable(), "educat7": variable()}), profile())
    assert result["items"][0]["target_name_collision"]


def test_search_budget_never_reports_partial_unique_match_as_complete(monkeypatch):
    monkeypatch.setattr(do_file_reuse, "MAX_HEURISTIC_WORK", 1)
    current = profile({"new1": variable(), "new2": variable()})
    result = assess_reuse(analysis([output(label="")]), current, profile())
    assert status(result) == "unresolved"
    dep = next(row for row in result["items"] if row["type"] == "dependency")
    assert dep["candidate_count"] == 1
    assert not dep["candidate_count_is_complete"]
    assert "target" not in dep
    assert result["summary"]["candidate_search"]["examined"] == 1
    assert not result["summary"]["candidate_search"]["complete"]
    assert any(row["type"] == "rename_candidate" for row in result["items"])


def test_repeated_raw_dependency_search_uses_one_cached_inventory_scan(monkeypatch):
    monkeypatch.setattr(do_file_reuse, "MAX_HEURISTIC_WORK", 2)
    outputs = [output(f"out{n}", label="") for n in range(5)]
    result = assess_reuse(analysis(outputs), profile({"new1": variable(), "other": variable("Marital status")}), profile())
    assert result["summary"]["status_counts"]["rename_candidate"] == 5
    assert result["summary"]["candidate_search"]["examined"] == 2
    assert result["summary"]["candidate_search"]["complete"]


def test_derived_label_search_also_obeys_budget(monkeypatch):
    monkeypatch.setattr(do_file_reuse, "MAX_HEURISTIC_WORK", 1)
    current = profile({"one": variable("Education level"), "two": variable("Education level")})
    result = assess_reuse(analysis([output(inputs=[], commands=[])]), current, profile())
    assert status(result) == "unresolved"
    assert result["items"][0]["derived_candidate_count"] == 1
    assert not result["items"][0]["candidate_search_complete"]
    assert result["summary"]["candidate_search"]["examined"] == 1


def test_long_labels_and_low_word_overlap_skip_expensive_similarity(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("SequenceMatcher must not receive long or unrelated labels")
    monkeypatch.setattr(do_file_reuse, "SequenceMatcher", forbidden)
    assert do_file_reuse._label_match("Highest school level", "Marital household status") is None
    long_label = "Age " * 8192
    result = assess_reuse(analysis([output(label="")]), profile({"new1": variable(long_label)}),
                          profile({"q1": variable(long_label)}))
    assert status(result) == "unresolved"
    assert result["summary"]["candidate_search"]["skipped_long_labels"] == 1
    assert not result["items"][0]["candidate_search_complete"]
    bounded(result)


def test_all_category_differences_are_flat_cited_and_paginated_after_full_counts():
    def categories(label):
        return {str(n): {"code": str(n), "label": f"{label}{n}", "label_source": "raw",
                        "n_obs": None, "citation": f"category row {n + 2}"} for n in range(45)}
    current = profile({"qnew": variable(categories=categories("Current"))})
    reference = profile({"q1": variable(categories=categories("Reference"))})
    seen, offset = [], 0
    while True:
        result = assess_reuse(analysis(), current, reference, mappings={"q1": "qnew"}, offset=offset, limit=4)
        assert result["summary"]["category_difference_items"] == 45
        for row in result["items"]:
            if row["type"] == "category_difference":
                seen.append(row["canonical_code"])
                assert row["selection"] == "explicit_mapping"
                assert row["current"]["citation"] and row["reference"]["citation"]
                assert row["status"] == "changed"
        bounded(result)
        if result["next_offset"] is None:
            break
        offset = result["next_offset"]
    assert len(seen) == len(set(seen)) == 45
    assert set(seen) == {str(n) for n in range(45)}


@pytest.mark.parametrize("change", ["basis", "type", "availability"])
def test_incomparable_categories_do_not_emit_code_absence_evidence(change):
    current = profile({"q1": variable(categories={"01": {"code": "01", "label": "Different", "label_source": "raw"}})})
    if change == "basis":
        current["category_basis"] = "observed_codes"
    elif change == "type":
        current["variables"]["q1"]["storage_type"] = "str2"
    else:
        current["variables"]["q1"]["categories_available"] = False
    result = assess_reuse(analysis(), current, profile())
    assert result["summary"]["category_difference_items"] == 0
    assert not any(row["type"] == "category_difference" for row in result["items"])


def test_dropped_helper_creation_collision_is_cited_and_later_output_needs_review():
    item = output("out", line_start=3, line_end=3, commands=[{"text": "gen out=q1"}])
    parsed = analysis([item], creations=[{"variable": "temp", "line_start": 1, "line_end": 1,
                                         "text": "gen temp=1"}])
    current = profile({"q1": variable(), "temp": variable("Temporary raw field")})
    result = assess_reuse(parsed, current, profile())
    assert status(result) == "recode_review"
    assert result["summary"]["helper_creation_collisions"] == 1
    assert result["items"][0]["earlier_helper_collision_count"] == 1
    evidence = next(row for row in result["items"] if row["type"] == "creation_collision")
    assert evidence["variable"] == "temp"
    assert evidence["script_lines"] == {"start": 1, "end": 1}
    assert evidence["current"]["citation"]
    assert "may collide" in evidence["reason"]


def test_possible_cleanup_is_reviewed_without_asserting_failure_or_tainting_earlier_output():
    outputs = [output("early", line_start=1, line_end=1), output("late", line_start=4, line_end=4)]
    parsed = analysis(outputs, creations=[{"variable": "temp", "line_start": 3, "line_end": 3,
                                           "text": "gen temp=1"}],
                      notes=["line 2: capture drop temp; line 5: drop temp"])
    result = assess_reuse(parsed, profile({"q1": variable(), "temp": variable()}), profile())
    statuses = {row["output"]: row["status"] for row in result["items"] if row["type"] == "output"}
    assert statuses == {"early": "reuse_candidate", "late": "recode_review"}
    late = next(row for row in result["items"] if row.get("output") == "late" and row["type"] == "output")
    assert "prior capture drop" in " ".join(late["proposed_actions"])
    assert "may collide" in " ".join(late["reasons"])
    assert result["summary"]["helper_creation_collisions"] == 1
    bounded(result)

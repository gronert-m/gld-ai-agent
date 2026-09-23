"""Step 6 candidate selection sees all metadata and publishes grounded briefs."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import brief  # noqa: E402
import brief_fixtures  # noqa: E402
import section_agent  # noqa: E402
import section_fixtures as fx  # noqa: E402


def inventory():
    return section_agent.build_inventory(fx.InventoryContext(), fx.LEGEND)


def validate(answer=None, *, rows=None, questions=None,
             variables=("weight", "lstatus"), survey=fx.SURVEY,
             section=fx.SECTION):
    return section_agent.validate_candidate_answer(
        deepcopy(answer if answer is not None else fx.candidate_answer()),
        survey=survey,
        section=section,
        expected_variables=list(variables),
        inventory=deepcopy(rows if rows is not None else inventory()),
        question_index=deepcopy(questions if questions is not None
                                else fx.QUESTION_INDEX),
        input_revision={"input_revision": "fixture-input-revision"},
    )


def test_full_inventory_is_passed_without_a_shortlist_or_raw_rows():
    rows = inventory()
    handles = {filename: handle for handle, filename in fx.LEGEND.items()}
    expected = {(handles[source["dataset"]], source["variable"])
                for source in fx.SOURCE_INVENTORY}
    assert {(row["dataset"], row["variable"]) for row in rows} == expected
    assert len(rows) == len(fx.SOURCE_INVENTORY)
    assert sum(row["variable"] == "pid" for row in rows) == 2
    assert next(row for row in rows if row["variable"] == "xopaque")["label"] == "Form item ZX-41"
    retired = next(row for row in rows if row["variable"] == "old_status")
    assert retired["dataset"] == "D3"
    assert retired["execution_variable"] is None
    serialized = fx.dump(rows)
    assert fx.SENTINEL_TEXT not in serialized
    assert str(fx.SENTINEL_NUMBER) not in serialized


def test_blank_source_label_uses_an_explicit_groundable_absence_marker():
    context = fx.InventoryContext()
    context.source_inventory = deepcopy(fx.SOURCE_INVENTORY)
    source = next(row for row in context.source_inventory
                  if row["variable"] == "xopaque")
    source["label"] = ""
    rows = section_agent.build_inventory(context, fx.LEGEND)
    row = next(row for row in rows if row["variable"] == "xopaque")
    assert row["variable_label"] == section_agent.UNLABELLED_MARKER
    assert row["label_source"] == "missing"

    answer = fx.candidate_answer()
    answer["entries"]["weight"]["provided"].update(
        dataset="D1", variable="xopaque",
        variable_quote=section_agent.UNLABELLED_MARKER,
        question=None, question_quote=None)
    found = validate(answer, rows=rows)
    assert found["entries"]["weight"]["provided"]["variable_quote"] == \
        section_agent.UNLABELLED_MARKER


def test_approved_crosswalk_contract_is_included_once_without_rows_or_paths(
        tmp_path):
    crosswalk_path = tmp_path / "crosswalks.json"
    crosswalk_path.write_text(json.dumps({"crosswalks": [{
        "dataset": "occupation_lookup.dta",
        "classification": "occupation-lookup",
        "kinds": ["occupation-lookup"],
        "key": ["occ_code"],
        "key_status": "unique_primary_key_found",
        "duplicate_rows": 0,
        "ignored_local_path": str(tmp_path / "must-not-enter-prompt.dta"),
        "ignored_rows": [fx.SENTINEL_TEXT],
    }]}), encoding="utf-8")
    manifest = section_agent._approved_crosswalk_manifest(
        crosswalk_path, ["occupation_lookup.dta"])

    class LookupContext:
        crosswalks = ["occupation_lookup.dta"]
        source_inventory = [
            {"dataset": "occupation_lookup.dta", "variable": "occ_code",
             "label": "Survey occupation code"},
            {"dataset": "occupation_lookup.dta", "variable": "isco88",
             "label": "ISCO-88 code"},
        ]
        reader = fx._NoRowsReader()

        @staticmethod
        def resolve(dataset, variable, legend):
            assert legend[dataset] == "occupation_lookup.dta"
            return variable

    rows = section_agent.build_inventory(
        LookupContext(), {"D9": "occupation_lookup.dta"})
    assert all(row["execution_role"] == "approved_crosswalk" for row in rows)
    packet = section_agent.inventory_packet(
        rows, fx.QUESTION_INDEX, {"datasets": {"D9": "occupation_lookup.dta"}},
        manifest)
    assert packet["approved_crosswalks"] == [{
        "dataset": "occupation_lookup.dta",
        "kinds": ["occupation-lookup"],
        "key": ["occ_code"],
        "key_status": "unique_primary_key_found",
        "duplicate_rows": 0,
    }]
    serialized = fx.dump(packet)
    assert str(tmp_path) not in serialized
    assert fx.SENTINEL_TEXT not in serialized
    assert serialized.count('"key_status"') == 1


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("kinds", [], "kind metadata"),
        ("key", None, "key metadata"),
        ("key_status", "", "key_status"),
    ],
)
def test_approved_crosswalk_manifest_requires_kind_key_and_status(
        tmp_path, field, value, message):
    row = {
        "dataset": "lookup.dta", "classification": "geography-lookup",
        "kinds": ["geography-lookup"], "key": ["region"],
        "key_status": "unique_primary_key_found", "duplicate_rows": 0,
    }
    row[field] = value
    path = tmp_path / f"crosswalks-{field}.json"
    path.write_text(json.dumps({"crosswalks": [row]}), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        section_agent._approved_crosswalk_manifest(path, ["lookup.dta"])


def test_grounded_candidates_cover_the_exact_section_and_keep_brief_keys():
    found = validate()
    assert found["schema_version"] == 1
    assert found["survey"] == fx.SURVEY
    assert found["section"] == fx.SECTION
    assert found["made_by"] == "section_agent"
    assert set(found["entries"]) == {"weight", "lstatus"}
    assert found["entries"]["weight"]["provided"]["variable"] == "wt_final"
    assert [row["question"] for row in found["entries"]["lstatus"]["components"]] == [
        "B5_q1", "B5_q2"]
    assert found["question_leftovers"] == []
    serialized = fx.dump(found)
    assert fx.SENTINEL_TEXT not in serialized
    assert str(fx.SENTINEL_NUMBER) not in serialized


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda a: a["entries"]["weight"]["provided"].update(dataset="D9"),
         "dataset"),
        (lambda a: a["entries"]["weight"]["provided"].update(variable="not_real"),
         "variable"),
        (lambda a: a["entries"]["weight"]["provided"].update(
            variable_quote="A label the data never carried"), "quote"),
        (lambda a: a["entries"]["lstatus"]["components"][0].update(
            question="B99_q99"), "question"),
        (lambda a: a["entries"]["lstatus"]["components"][0].update(
            question_quote="Did you study last week?"), "quote"),
        (lambda a: a["entries"]["weight"].update(not_found=True), "not_found"),
        (lambda a: a["entries"]["weight"].update(waived=True), "additional"),
    ],
)
def test_ungrounded_or_contradictory_candidate_answers_are_refused(mutate, message):
    answer = fx.candidate_answer()
    mutate(answer)
    with pytest.raises(ValueError, match=message):
        validate(answer)


def test_a_visible_source_without_assembly_lineage_cannot_be_selected():
    answer = fx.candidate_answer()
    answer["entries"]["weight"]["provided"].update(
        dataset="D3", variable="old_status",
        variable_quote="Superseded status")
    with pytest.raises(ValueError, match="lineage|execution|assembl"):
        validate(answer)


def test_missing_or_foreign_section_variables_are_refused():
    missing = fx.candidate_answer()
    del missing["entries"]["lstatus"]
    with pytest.raises(ValueError, match="lstatus|exact|missing"):
        validate(missing)
    foreign = fx.candidate_answer()
    foreign["entries"]["bonus"] = deepcopy(foreign["entries"]["weight"])
    with pytest.raises(ValueError, match="bonus|exact|foreign|unexpected"):
        validate(foreign)


def test_continuation_entry_is_not_reported_as_an_unmapped_question():
    found = validate()
    assert "B5_q2_cont" not in found["question_leftovers"]


def test_published_candidates_feed_the_existing_brief_builder_unchanged(tmp_path):
    paths = brief_fixtures.write_survey(tmp_path)
    source = {
        "dataset": "D1", "variable": "wage_amt", "question": "B5_q3",
        "variable_quote": "Weekly wage amount",
        "question_quote": "How much was the wage last week?",
        "why": "The variable label and question both describe weekly wage.",
    }
    answer = {
        "schema_version": 1,
        "survey": brief_fixtures.SURVEY,
        "section": "labor",
        "entries": {"wage": {
            "provided": source, "components": [], "not_found": False,
            "reason": "The exact amount is present.", "rejected": [],
            "sure": True, "flags": [],
        }},
        "question_leftovers": [],
    }
    rows = [{"dataset": "D1", "source_dataset": "persons.dta",
             "variable": "wage_amt", "label": "Weekly wage amount",
             "execution_variable": "wage_amt", "execution_role": "assembled"}]
    found = validate(
        answer, rows=rows, questions=brief_fixtures.QUESTION_INDEX,
        variables=("wage",), survey=brief_fixtures.SURVEY, section="labor")
    paths["candidates"].write_text(json.dumps(found, indent=2), encoding="utf-8")
    packet = brief.build_brief("wage", paths)
    candidate_block = next(block for block in packet["blocks"]
                           if block["name"] == "candidates")
    assert candidate_block["entry"]["provided"]["dataset"] == "D1"
    assert candidate_block["entry"]["provided"]["variable"] == "wage_amt"
    evidence = next(block for block in packet["blocks"]
                    if block["name"] == "evidence_pack")
    assert [question["id"] for question in evidence["questions"]] == ["B5_q3"]

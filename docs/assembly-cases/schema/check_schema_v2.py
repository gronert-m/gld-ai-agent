"""Check merge-key.schema.v2.json against correct and wrong records.

Each record is INVENTED and follows a scenario of SCENARIOS.md. A correct
record must pass, and a wrong record must fail. The script prints one line
for each record and exits 1 when one result is not the expected one.

Usage: python3 -B check_schema_v2.py <schema file>
"""
import copy
import json
import sys

from jsonschema import Draft202012Validator

schema = json.load(open(sys.argv[1], encoding="utf-8"))
Draft202012Validator.check_schema(schema)
root = Draft202012Validator(schema)


def part(name):
    return Draft202012Validator({"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{name}"})


plan_v = part("relationship_plan")
file_v = part("file")
proposal_v = part("proposal")

# Merge key cards.
s01_card = {"node": "S01-1", "cardinality": "m:1", "using_more_distinct": False,
            "master_distinct_count": 20, "using_distinct_count": 6,
            "merge_key_source": "using", "using_merge_key": "hhid", "merge_key": "hhid"}
s04_card = {"node": "S04-2", "cardinality": "1:1", "using_more_distinct": False,
            "merge_key_source": "master", "master_merge_key": "hhid pid", "merge_key": "hhid pid"}
v1_rule = dict(s01_card, merge_key_source="master", master_merge_key="hhid pid", merge_key="hhid pid")
finer_using = dict(s01_card, using_more_distinct=True)
no_cardinality = {k: v for k, v in s01_card.items() if k != "cardinality"}

# The plan of S17: urban and rural with household 3 in both files.
s17 = {
    "id": "S17", "status": "confirmed", "code_check": "passed", "confirmed_at": "2026-11-20T10:14:00Z",
    "log": "Work/harmonization-prep/assembly/relationship-log.md",
    "append_groups": [{
        "id": "G1", "members": ["labor_urban.dta", "labor_rural.dta"], "split_by": "area",
        "overlap": {"shared_key_values": 5, "equal_rows": 5, "rows_that_differ": 0, "overlap_flagged": True},
        "number_of_rows": 25,
        "proposal": {"proposed_by": "agent", "certainty": "unsure", "reason": "The two files hold the same questions for two areas."}}],
    "nodes": [{"id": "N1", "kind": "append_group", "append_group": "G1", "level": "person", "number_of_rows": 25,
               "unique_key": "", "unique_at_key": False, "is_master": True,
               "master_reason": "stack_with_flagged_overlap", "flags": ["F1"],
               "proposal": {"proposed_by": "code", "certainty": "rule_R4", "reason": "The largest person node."}}],
    "merges": [],
    "flags": [{"id": "F1", "kind": "overlap", "files": ["labor_urban.dta", "labor_rural.dta"],
               "persons": ["hhid 3 pid 1", "hhid 3 pid 2", "hhid 3 pid 3", "hhid 3 pid 4", "hhid 3 pid 5"],
               "rows_show": "equal", "effect": {"rows_now": 25, "rows_if_copies": 20},
               "text": "Household 3 is in both files."},
              {"id": "F2", "kind": "not_unique", "text": "5 people are in the final file two times."}],
    "assembled_data": {"id": "A1", "unique_keys": "hhid pid", "unique_at_person_level": False,
                       "not_unique_flag": "F2", "number_of_rows": 25, "number_of_persons": 20,
                       "data_dictionary": "D1"},
}


def s17_with(change):
    record = copy.deepcopy(s17)
    change(record)
    return record


# The plan of S21: four quarters, a rotation panel, equal rows with no flag.
s21 = {
    "id": "S21", "status": "proposed", "code_check": "passed",
    "append_groups": [{
        "id": "G1", "members": ["labor_q1.dta", "labor_q2.dta", "labor_q3.dta", "labor_q4.dta"], "split_by": "time",
        "added_column": {"name": "slice", "role": "period", "values": ["q1", "q2", "q3", "q4"]},
        "overlap": {"shared_key_values": 8, "equal_rows": 8, "rows_that_differ": 0},
        "panel_assessment": {"verdict": "rotation_panel", "time_columns": ["slice"], "keys_include_time_variable": True},
        "number_of_rows": 30}],
    "nodes": [{"id": "N1", "kind": "append_group", "append_group": "G1", "level": "person", "number_of_rows": 30,
               "unique_key": "slice hhid pid", "unique_at_key": True, "is_master": True,
               "master_reason": "largest_unique_person_node"}],
    "merges": [],
    "assembled_data": {"id": "A1", "unique_keys": "slice hhid pid", "unique_at_person_level": True,
                       "panel_verdict": "rotation_panel", "keys_include_time_variable": True, "data_dictionary": "D1"},
}


def s21_with(change):
    record = copy.deepcopy(s21)
    change(record)
    return record


# The plan of S01: person master, household merge m:1 on hhid.
s01 = {
    "id": "S01", "status": "proposed", "code_check": "passed",
    "nodes": [{"id": "N1", "kind": "file", "file": "individual.dta", "level": "person", "number_of_rows": 20,
               "unique_key": "hhid pid", "unique_at_key": True, "is_master": True,
               "master_reason": "largest_unique_person_node"},
              {"id": "N2", "kind": "file", "file": "household.dta", "level": "household", "number_of_rows": 6,
               "unique_key": "hhid", "unique_at_key": True, "is_master": False}],
    "merges": [{"node": 1, "master": "N1", "using": "N2", "merge_key": "hhid", "cardinality": "m:1",
                "keep": "master_rows", "merge_key_source": "using", "using_merge_key": "hhid",
                "assembled_data": "A1", "data_file": "individual.dta", "data_file_2": "household.dta",
                "assembly": 1, "merge_key_2": "S01-1", "m3": 20}],
}

file_base = {"data_file_name": "prices.dta", "path": "Data/Stata", "format": "dta", "evidence": "E1",
             "dataset_bundle": "XXX_2024_LFS", "file_function": {"general_function": "lookup"},
             "source_status": {"status": "raw"}, "equivalence": "P1"}

cases = [
    ("card S01: household onto person, m:1, the using key hhid", root, s01_card, True),
    ("card S04: reshaped activity 1:1 on hhid pid", root, s04_card, True),
    ("card with the rule of version 1: m:1 with the master key hhid pid", root, v1_rule, False),
    ("card with a using node finer than the master", root, finer_using, False),
    ("card with no cardinality", root, no_cardinality, False),
    ("plan S01: person master, one m:1 merge", plan_v, s01, True),
    ("plan S01 with keep all rows", plan_v, {**s01, "merges": [dict(s01["merges"][0], keep="all")]}, False),
    ("plan S01 with a household master", plan_v,
     {**s01, "nodes": [dict(s01["nodes"][0], is_master=False), dict(s01["nodes"][1], is_master=True, master_reason="largest_unique_person_node")]}, False),
    ("plan S17: stack master with a flagged overlap", plan_v, s17, True),
    ("plan S17 with no overlap flag on the equal rows", plan_v,
     s17_with(lambda r: r["append_groups"][0]["overlap"].pop("overlap_flagged")), False),
    ("plan S17 with an overlap flag that lacks the effect", plan_v,
     s17_with(lambda r: r["flags"][0].pop("effect")), False),
    ("plan S17 with a not unique file and no R8 flag", plan_v,
     s17_with(lambda r: r["assembled_data"].pop("not_unique_flag")), False),
    ("plan S17 confirmed with a failed code check", plan_v,
     s17_with(lambda r: r.__setitem__("code_check", "failed")), False),
    ("plan S19: a file that repeats people inside itself as the master", plan_v,
     {**s01, "nodes": [dict(s01["nodes"][0], unique_at_key=False, number_of_rows=22)], "merges": []}, False),
    ("plan S20: no master, the assembly stops", plan_v,
     {"id": "S20", "status": "stopped", "code_check": "no_master",
      "nodes": [{"id": "N1", "kind": "file", "file": "person.dta", "level": "person", "number_of_rows": 23,
                 "unique_at_key": False, "is_master": False}], "merges": [],
      "flags": [{"id": "F1", "kind": "no_master", "text": "No file has one row for each person."}]}, True),
    ("plan S20 with no master that does not stop", plan_v,
     {"id": "S20", "status": "proposed", "code_check": "no_master",
      "nodes": [{"id": "N1", "kind": "file", "file": "person.dta", "level": "person", "number_of_rows": 23,
                 "unique_at_key": False, "is_master": False}], "merges": []}, False),
    ("plan S21: a rotation panel, equal rows and no flag", plan_v, s21, True),
    ("plan S21 with no panel assessment", plan_v,
     s21_with(lambda r: r["append_groups"][0].pop("panel_assessment")), False),
    ("plan S21 with the verdict time_part_not_needed and no flag", plan_v,
     s21_with(lambda r: r["append_groups"][0]["panel_assessment"].__setitem__("verdict", "time_part_not_needed")), False),
    ("plan S21 with a rotation panel and no time in the final key", plan_v,
     s21_with(lambda r: r["assembled_data"].__setitem__("keys_include_time_variable", False)), False),
    ("plan S25: time_part_not_needed and no time in the final key", plan_v,
     s21_with(lambda r: (r["append_groups"][0]["overlap"].update(shared_key_values=0, equal_rows=0),
                         r["append_groups"][0]["panel_assessment"].__setitem__("verdict", "time_part_not_needed"),
                         r["assembled_data"].update(panel_verdict="time_part_not_needed", keys_include_time_variable=False,
                                                    unique_keys="hhid pid"))), True),
    ("plan S28: B master, C merges 1:1 with only its new columns, unsure", plan_v,
     {**s01, "nodes": [dict(s01["nodes"][0], file="B.dta", number_of_rows=26),
                       {"id": "N2", "kind": "file", "file": "C.dta", "level": "person", "number_of_rows": 20,
                        "unique_key": "hhid pid", "unique_at_key": True, "is_master": False}],
      "merges": [dict(s01["merges"][0], cardinality="1:1", merge_key="hhid pid", merge_key_source="master",
                      master_merge_key="hhid pid", repeats_master_columns=True,
                      columns_taken=["job2_industry", "job2_hours"],
                      proposal={"proposed_by": "agent", "certainty": "unsure",
                                "reason": "C holds the people of B and adds the second job questions."})]}, True),
    ("plan S28 with a merge that repeats columns but shows no new columns", plan_v,
     {**s01, "merges": [dict(s01["merges"][0], cardinality="1:1", merge_key="hhid pid", merge_key_source="master",
                             master_merge_key="hhid pid", repeats_master_columns=True,
                             proposal={"proposed_by": "agent", "certainty": "sure", "reason": "x"})]}, False),
    # Changed on 2026-11-20 (second correction of the owner): a row by row check decides. Equal rows keep one copy.
    # Rows that differ keep happiness_1 and happiness_2 and raise a flag. The three records test this rule.
    ("plan S32: rows differ, keep happiness_1 and happiness_2 with a flag", plan_v,
     {**s01, "flags": [{"id": "F1", "kind": "shared_columns_disagree", "text": "happiness differs in 14 of 20 rows."}],
      "merges": [dict(s01["merges"][0], cardinality="1:1", merge_key="hhid pid", merge_key_source="master",
                      master_merge_key="hhid pid", flags=["F1"],
                      kept_copies=[{"column": "happiness", "master_copy": "happiness_1", "using_copy": "happiness_2",
                                    "why": "different_values", "rows_compared": 20, "rows_differ": 14, "labels_kept": True}])]}, True),
    ("plan S32 that keeps two copies with no flag", plan_v,
     {**s01, "merges": [dict(s01["merges"][0], cardinality="1:1", merge_key="hhid pid", merge_key_source="master",
                             master_merge_key="hhid pid",
                             kept_copies=[{"column": "happiness", "master_copy": "happiness_1", "using_copy": "happiness_2",
                                           "why": "different_values", "rows_compared": 20, "rows_differ": 14}])]}, False),
    ("plan S32 that keeps two copies only for a different label", plan_v,
     {**s01, "flags": [{"id": "F1", "kind": "shared_columns_disagree", "text": "x"}],
      "merges": [dict(s01["merges"][0], cardinality="1:1", merge_key="hhid pid", merge_key_source="master",
                      master_merge_key="hhid pid", flags=["F1"],
                      kept_copies=[{"column": "happiness", "master_copy": "happiness_1", "using_copy": "happiness_2",
                                    "why": "different_label", "rows_compared": 20, "rows_differ": 1}])]}, False),
    ("file left out with a reason (screen 4b)", file_v,
     dict(file_base, use_status="left_out", left_out_reason="A price list of the ministry, not part of this survey."), True),
    ("file left out with no reason", file_v, dict(file_base, use_status="left_out"), False),
    ("file with the old field master", file_v, dict(file_base, master=True), False),
    ("proposal with the mark rule_R4 from the agent", proposal_v,
     {"proposed_by": "agent", "certainty": "rule_R4", "reason": "x"}, False),
    ("proposal changed by a person with no log entry", proposal_v,
     {"proposed_by": "person", "certainty": "sure", "reason": "x", "changed_by_person": True}, False),
]

wrong = 0
for name, validator, record, expected in cases:
    ok = validator.is_valid(record)
    mark = "ok   " if ok == expected else "WRONG"
    if ok != expected:
        wrong += 1
    print(f"{mark} {'pass' if ok else 'fail'} (expected {'pass' if expected else 'fail'})  {name}")
print(f"\n{len(cases)} records, {wrong} with a wrong result.")
sys.exit(1 if wrong else 0)

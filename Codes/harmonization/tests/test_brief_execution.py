"""Profiles are cached, and a source hint never shrinks the execution population."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import brief
import brief_fixtures as fx
import execution_context as ec
import execution_fixtures
import assembly


def test_three_candidates_profile_one_raw_file_once(tmp_path):
    paths = fx.write_survey(tmp_path)
    pp = brief._profiles()
    with patch.object(pp, "read_dta", wraps=pp.read_dta) as reads, patch.object(pp, "_profile_frame", wraps=pp._profile_frame) as profiles:
        brief.build_brief("wage", paths)
    assert reads.call_count == 1
    assert profiles.call_count == 1


def test_candidate_counts_use_full_assembly_and_prompt_omits_inventory(tmp_path):
    paths = fx.write_survey(tmp_path)
    (paths["cards_dir"] / "age.json").unlink()
    survey = paths["data_dir"].parent.parent
    original = fx.persons_frame()
    extra = original.copy(); extra["hhid"] += 1000
    pyreadstat.write_dta(extra, str(paths["data_dir"] / "other_sample.dta"), column_labels=fx.COLUMN_LABELS, variable_value_labels=fx.VALUE_LABELS)
    combined = pd.concat([original, extra], ignore_index=True)
    execution_fixtures.bind_assembly(survey, combined, "persons.dta", ["hhid"])
    prep = ec.default_paths(survey)
    plan = json.loads(prep["assembly_plan"].read_text())
    plan["steps"] = [{"n": 1, "operation": "append", "input": "other_sample.dta", "key": []}]
    plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
    prep["assembly_plan"].write_text(json.dumps(plan))
    ctx = ec.load(survey)
    paths["execution_context"] = ctx
    pp = brief._profiles()
    with patch.object(pp, "read_dta", wraps=pp.read_dta) as reads, patch.object(pp, "_profile_frame", wraps=pp._profile_frame) as profiles:
        packet = brief.build_brief("wage", paths)
    assert reads.call_count == 0  # the already loaded assembly seeds the cache
    assert profiles.call_count == 1
    candidate = packet["blocks"][3]["entry"]["provided"]
    assert candidate["dataset"] == "D1"
    assert candidate["variable"] == "wage_amt"
    assert candidate["source_dataset"] == "persons.dta"
    assert candidate["execution_dataset"] == "assembled.dta"
    assert candidate["execution_variable"] == "wage_amt"
    assert {row["total_obs"] for row in packet["blocks"][4]["response_card"]} == {120}
    assert packet["execution_input"]["source_columns"]["other_sample.dta"]
    rendered = json.dumps(brief.prompt_parts(packet))
    assert "source_columns" not in rendered and "source_inventory" not in rendered
    assert fx.SENTINEL_TEXT not in rendered and str(fx.SENTINEL_NUMBER) not in rendered
    assert packet["blocks"][2]["content"]["execution"]["rows"] == 120


def test_cache_reprofiles_changed_input_but_reuses_same_fingerprint(tmp_path):
    paths = fx.write_survey(tmp_path)
    path = paths["data_dir"] / "persons.dta"
    cache = brief.ProfileCache()
    pp = brief._profiles()
    with patch.object(pp, "read_dta", wraps=pp.read_dta) as reads:
        first = brief.response_card_entry(path, "D1", "wage_amt", cache=cache)
        brief.response_card_entry(path, "D1", "b5_q5", cache=cache)
        pyreadstat.write_dta(fx.persons_frame().iloc[:10], str(path), column_labels=fx.COLUMN_LABELS)
        changed = brief.response_card_entry(path, "D1", "wage_amt", cache=cache)
    assert first["total_obs"] == 60 and changed["total_obs"] == 10
    assert reads.call_count == 2


def test_lookup_candidate_profile_describes_reference_rows_not_people(tmp_path):
    paths = fx.write_survey(tmp_path)
    (paths["cards_dir"] / "age.json").unlink()
    survey = paths["data_dir"].parent.parent
    lookup = pd.DataFrame({"code": [1, 2], "reference_band": [100, 200]})
    pyreadstat.write_dta(lookup, str(paths["data_dir"] / "lookup.dta"), column_labels={"reference_band": "Reference band"})
    prep = ec.default_paths(survey)
    prep["crosswalks"].parent.mkdir(parents=True, exist_ok=True)
    prep["crosswalks"].write_text(json.dumps({"crosswalks": [{"dataset": "lookup.dta"}]}))
    ctx = execution_fixtures.bind_assembly(survey, fx.persons_frame(), "persons.dta", ["hhid"])
    context = json.loads(paths["survey_context"].read_text())
    context["datasets"]["D2"] = "lookup.dta"
    paths["survey_context"].write_text(json.dumps(context))
    candidates = deepcopy(fx.CANDIDATES)
    candidates["entries"]["wage"]["components"].append({"variable": "reference_band", "dataset": "D2"})
    paths["candidates"].write_text(json.dumps(candidates))
    paths["execution_context"] = ctx
    packet = brief.build_brief("wage", paths)
    candidate = packet["blocks"][3]["entry"]["components"][-1]
    assert candidate["execution_role"] == "crosswalk"
    assert candidate["execution_dataset"] == "lookup.dta"
    response = packet["blocks"][4]["response_card"][-1]
    assert response["total_obs"] == 2 and response["execution_role"] == "crosswalk"

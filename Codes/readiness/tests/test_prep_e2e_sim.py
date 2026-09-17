"""Free full-prep simulations with real plan execution and post-assembly matching.

Only the model replies and already-tested raw profiling setup are replaced.
The planner's tools, DTA publication, per-output matching, separate workbook,
lineage and failure summaries all run for real. Socket access is forbidden.
"""
from __future__ import annotations

import hashlib
import io
import json
import socket
import sys
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pandas as pd
import pyreadstat
import pytest

CODES = Path(__file__).resolve().parents[2]
for directory in ("readiness", "varprofile", "relationships"):
    sys.path.insert(0, str(CODES / directory))
import run_harmonization_prep as prep
import relationship_agent as planner
import readiness_chat
import variable_applicability as matching

SENTINEL = 987654321.125


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_survey(tmp_path):
    survey = tmp_path / "TST_2026_LFS"
    raw = survey / "Data" / "Stata"
    raw.mkdir(parents=True)
    for sample, extra in (("men", "male_extra"), ("women", "female_extra")):
        frame = pd.DataFrame({"pid": [f"{n:03d}" for n in range(100)],
                              "hh": [float(n) for n in range(100)],
                              "age": [float(n) for n in range(100)], extra: [SENTINEL] * 100})
        pyreadstat.write_dta(frame, str(raw / f"{sample}.dta"),
                            column_labels={"age": "Age in completed years"})
    pyreadstat.write_dta(pd.DataFrame({"hh": [float(n) for n in range(100)], "region": [1.] * 100}),
                        str(raw / "household.dta"))
    schema = tmp_path / "schema"
    schema.mkdir()
    (schema / "VAR-age.md").write_text(
        "---\nvariable_name: age\nmodule_id: demography\ncanonical_label: Age in years\n"
        "mapping_role: atomic\ndata_type: numeric_continuous\n---\nAge in completed years.\n")
    files = [{"file": f"{name}.dta", "module": "roster", "observation_unit": unit,
              "population": name, "period": "2026", "disposition": "include",
              "role": "population" if unit == "person" else "module",
              "evidence": "Fixture guide identifies samples and household module",
              **({"reusable": True} if unit == "household" else {})}
             for name, unit in (("men", "person"), ("women", "person"), ("household", "household"))]
    groups = [{"id": name + "_with_household", "label": name.title() + " with household details",
               "operation": "merge", "inputs": [name + ".dta", "household.dta"],
               "observation_unit": "person", "evidence": "Documented household key",
               "left_key": ["hh"], "right_key": ["hh"], "cardinality": "m:1",
               "unmatched_policy": "master", "unmatched_reason": "Person rosters define respondent coverage"}
              for name in ("men", "women")]
    groups.append({"id": "persons", "label": "Men and women", "operation": "append",
                   "inputs": ["men_with_household", "women_with_household"],
                   "observation_unit": "person", "evidence": "Complementary samples with separate identifier namespaces",
                   "row_key": ["sample", "pid"],
                   "tags": {"sample": {"men_with_household": "men", "women_with_household": "women"}}})
    return survey, schema, {"schema_version": 2, "files": files, "groups": groups, "outputs": ["persons"],
                           "issues": [], "coverage_checks": [], "output_specs": [{
                               "output": "persons", "unit": "person", "person_key": ["sample", "pid"],
                               "time_key": [], "weight_columns": [], "design_columns": [],
                               "evidence": "Complete person rosters across both sample namespaces",
                               "population": [{"file": name + ".dta", "key": ["pid"], "output_key": ["pid"],
                                               "constants": {"sample": name}} for name in ("men", "women")]}]}


class Runner:
    def __init__(self, dispatch, plan):
        self.dispatch, self.plan = dispatch, plan
        self.requests = 0
        self.replies = []

    def run_turn(self, text):
        self.requests += 1
        self.replies.append(self.dispatch("preview_assembly_plan", {"plan": self.plan}))
        self.replies.append(self.dispatch("submit_assembly_plan", {"plan": self.plan}))
        return "Planning finished."

    def request_count(self):
        return self.requests

    def usage(self):
        return {"requests": self.requests}


class Adapter:
    def __init__(self, metadata):
        self.metadata = metadata
        self.packets = []
        self.config = SimpleNamespace(model=SimpleNamespace(id="fixture-model"))

    def classify(self, packet):
        manifest = json.loads((self.metadata.parent / "assembly" / "assembly-manifest.json").read_text())
        assert manifest["status"] == "assembled", "Matching ran before real publication"
        assert all(Path(o["path"]).is_file() for o in manifest["outputs"])
        self.packets.append(packet)
        return SimpleNamespace(valid=True, errors=(), obj={"acceptances": [
            {"concept": "age", "variable": "age", "certainty": "sure",
             "evidence": "Published output label: Age in completed years", "companions": [], "also_plausible": []}]})

    def attribution(self):
        return {"provider": "fixture"}


def run_prep(survey, schema, plan, *, flags=()):
    metadata = survey / "Work" / prep.OUT_DIRNAME / "metadata"
    adapter = Adapter(metadata)
    runners = []
    def factory(provider, system, tools, dispatch):
        assert "There is no GLD applicability input" in system
        runner = Runner(dispatch, plan)
        runners.append(runner)
        return runner
    with mock.patch.object(prep, "ensure_dependencies"), \
            mock.patch.object(prep, "last_check_state", side_effect=lambda m, w: prep.CLEAN_STATE[w]), \
            mock.patch.object(prep, "build_the_profiles"), \
            mock.patch.object(prep, "detect_model_backend", return_value="anthropic"), \
            mock.patch.object(readiness_chat, "build_runner", side_effect=factory), \
            mock.patch.object(matching, "build_adapter", return_value=adapter), \
            mock.patch.object(matching, "DEFAULT_SCHEMA_ROOT", schema), \
            mock.patch.object(prep, "applicability_sweep_pass", side_effect=AssertionError("No raw-file matching")), \
            mock.patch.object(prep, "_run_relationships", side_effect=AssertionError("No heuristic fallback after attempted planning")), \
            mock.patch.object(socket.socket, "connect", side_effect=AssertionError("No network in simulation")), \
            redirect_stdout(io.StringIO()) as screen:
        code = prep.main([str(survey), "--no-labels", "--no-chat", "--no-install", "--no-short-paths",
                          "--assemble-live", "--applicability-live", *flags])
    return SimpleNamespace(code=code, screen=screen.getvalue(), metadata=metadata,
                           adapter=adapter, runners=runners, board=list(prep._PREP_BOARD))


def test_full_prep_keeps_both_samples_and_maps_published_columns(tmp_path):
    survey, schema, plan = make_survey(tmp_path)
    raw = survey / "Data" / "Stata"
    before = {p.name: digest(p) for p in raw.glob("*.dta")}
    run = run_prep(survey, schema, plan)
    assert run.code == 0, run.screen
    assert not [r for r in run.board if r[0] == "FAIL"], run.screen
    assert len(run.adapter.packets) == 1
    assert len(run.runners) == 1
    assert before == {p.name: digest(p) for p in raw.glob("*.dta")}
    manifest = json.loads((run.metadata.parent / "assembly" / "assembly-manifest.json").read_text())
    output = manifest["outputs"][0]
    frame, _ = pyreadstat.read_dta(output["path"])
    assert len(frame) == 200
    assert frame.groupby("sample").size().to_dict() == {"men": 100, "women": 100}
    assert frame.pid.iloc[0] == "000"
    assert frame.region.eq(1).all()
    assert {"male_extra", "female_extra"} <= set(frame)
    assert digest(Path(output["path"])) == output["sha256"]
    mapping = json.loads((run.metadata / "assembled-applicability.json").read_text())
    assert mapping["status"] == "complete"
    assert Path(mapping["workbook"]).is_file()
    age = mapping["outputs"][0]["result"]["concepts"][0]["acceptance"]
    assert age["dataset"] == Path(output["path"]).name
    assert age["variable"] in frame.columns
    assert {c["dataset"] for c in age["source_contributors"]} == {"men.dta", "women.dta"}
    assert str(SENTINEL) not in json.dumps(run.adapter.packets)
    assert str(SENTINEL) not in json.dumps(run.runners[0].replies)
    assert (run.metadata / "relationship-plan.md").is_file()
    assert not (run.metadata / "variable_applicability.json").exists()


def test_separate_outputs_each_get_the_full_gld_search(tmp_path):
    survey, schema, plan = make_survey(tmp_path)
    plan["groups"].pop()
    plan["outputs"] = ["men_with_household", "women_with_household"]
    plan["output_specs"] = [{"output": name + "_with_household", "unit": "person", "person_key": ["pid"],
                            "time_key": [], "weight_columns": [], "design_columns": [],
                            "evidence": "One separate complete person roster",
                            "population": [{"file": name + ".dta", "key": ["pid"], "output_key": ["pid"],
                                            "constants": {}}]} for name in ("men", "women")]
    run = run_prep(survey, schema, plan)
    assert run.code == 0, run.screen
    assert len(run.adapter.packets) == 2
    mapping = json.loads((run.metadata / "assembled-applicability.json").read_text())
    assert [o["counts"]["closed"] for o in mapping["outputs"]] == [1, 1]


def test_unsafe_rerun_retires_success_and_does_not_match_or_fall_back(tmp_path):
    survey, schema, plan = make_survey(tmp_path)
    first = run_prep(survey, schema, plan)
    assert first.code == 0, first.screen
    # IDs repeat across men/women; dropping the sample discriminator is unsafe.
    plan["groups"][-1]["row_key"] = ["pid"]
    second = run_prep(survey, schema, plan)
    assert second.code == 1, second.screen
    assert not second.adapter.packets
    manifest = json.loads((second.metadata.parent / "assembly" / "assembly-manifest.json").read_text())
    assert manifest["status"] != "assembled"
    assert not (second.metadata / "assembled-applicability.json").exists()
    assert not list((second.metadata / "assembled-applicability").rglob("variable_applicability.json"))
    assert "GLD matching will wait" in second.screen
    assert "without failures" not in second.screen.lower()


def test_full_prep_uses_workbook_labels_without_modifying_datasets(tmp_path):
    import openpyxl

    survey, schema, plan = make_survey(tmp_path)
    raw = survey / "Data" / "Stata"
    # Source DTA metadata is intentionally blank: workbook completion is the
    # only available label source, and must flow through the assembly lineage.
    for name in ("men.dta", "women.dta"):
        frame, _ = pyreadstat.read_dta(str(raw / name))
        pyreadstat.write_dta(frame, str(raw / name))
    workbook = survey / "Work" / "varprofile" / "raw_harmonizer_workbook.xlsx"
    workbook.parent.mkdir(parents=True)
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(["source_dataset", "variable", "variable_label", "storage_type", "label_source", "harmonizer_note"])
    for name in ("men.dta", "women.dta"):
        profile.append([name, "age", "Age in completed years", "double", "proposed (unsure)", "PRIVATE REVIEW NOTE"])
    categories = book.create_sheet("categorical_values")
    categories.append(["source_dataset", "variable", "raw_value", "value_label", "value_kind"])
    book.save(workbook)
    book.close()
    before = {path.name: digest(path) for path in raw.glob("*.dta")}
    workbook_before = digest(workbook)
    run = run_prep(survey, schema, plan)
    assert run.code == 0, run.screen
    assert len(run.adapter.packets) == 1
    packet = run.adapter.packets[0]["content"]["text"]
    assert '"label": "Age in completed years"' in packet
    assert "proposed (unsure)" in packet
    assert "PRIVATE REVIEW NOTE" not in packet
    assert before == {path.name: digest(path) for path in raw.glob("*.dta")}
    assert workbook_before == digest(workbook)
    mapping = json.loads((run.metadata / "assembled-applicability.json").read_text())
    assert mapping["label_workbook"]["fingerprint"]["sha256"] == workbook_before
    age = mapping["outputs"][0]["result"]["concepts"][0]["acceptance"]
    assert age["certainty"] == "unsure"
    assert {entry["dataset"] for entry in age["label_metadata"]["age"]["sources"]} == {"men.dta", "women.dta"}
    manifest = json.loads((run.metadata.parent / "assembly" / "assembly-manifest.json").read_text())
    _, assembled_metadata = pyreadstat.read_dta(manifest["outputs"][0]["path"], metadataonly=True)
    assert not assembled_metadata.column_names_to_labels["age"]

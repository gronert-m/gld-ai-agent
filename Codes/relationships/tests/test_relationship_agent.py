"""The planner submits only measured plans; metadata never becomes row data."""
import copy
import json
from pathlib import Path
import sys
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import relationship_agent as ra


def make_tools(tmp_path):
    survey = tmp_path / "TST_2026_LFS"
    stata = survey / "Data" / "Stata"
    stata.mkdir(parents=True)
    for name in ("men.dta", "women.dta"):
        (stata / name).write_bytes(b"synthetic fixture, not read")
    metadata = survey / "Work" / "metadata"
    metadata.mkdir(parents=True)
    return ra.RelationshipTools(survey, stata, metadata)


def plan():
    return {"schema_version": 2, "files": [
        {"file": f"{sex}.dta", "module": "persons", "observation_unit": "person",
         "population": sex, "period": "2026", "disposition": "include", "role": "population", "evidence": "survey file guide"}
        for sex in ("men", "women")],
        "groups": [{"id": "all_persons", "label": "Men and women", "operation": "append",
                    "inputs": ["men.dta", "women.dta"], "observation_unit": "person",
                    "evidence": "guide identifies complementary samples", "row_key": ["sex_group", "pid"],
                    "tags": {"sex_group": {"men.dta": "men", "women.dta": "women"}}}],
        "outputs": ["all_persons"], "coverage_checks": [], "issues": [],
        "output_specs": [{"output": "all_persons", "unit": "person", "person_key": ["sex_group", "pid"],
                          "time_key": [], "weight_columns": [], "design_columns": [],
                          "evidence": "Complete complementary male and female rosters",
                          "population": [{"file": sex + ".dta", "key": ["pid"], "output_key": ["pid"],
                                          "constants": {"sex_group": sex}} for sex in ("men", "women")]}]}


def ready(*args):
    return {"status": "ready", "issues": [], "outputs": [{"id": "all_persons", "rows": 4}],
            "source_fingerprints": {"men.dta": {"size": 2, "sha256": "synthetic"}}}


def test_only_previewed_unchanged_plan_can_be_submitted(tmp_path):
    tools = make_tools(tmp_path)
    proposal = plan()
    assert "refused" in tools.dispatch("submit_assembly_plan", {"plan": proposal})
    with mock.patch.object(ra, "preview_plan", side_effect=ready):
        assert '"ready"' in tools.dispatch("preview_assembly_plan", {"plan": proposal})
    changed = copy.deepcopy(proposal)
    changed["groups"][0]["inputs"].reverse()
    assert "refused" in tools.dispatch("submit_assembly_plan", {"plan": changed})
    assert tools.submitted is None
    assert "plan_ready" in tools.dispatch("submit_assembly_plan", {"plan": proposal})
    assert tools.submitted == proposal


def test_blocked_preview_is_saved_and_cannot_be_submitted(tmp_path):
    tools = make_tools(tmp_path)
    blocked = {"status": "blocked", "issues": [{"severity": "blocking", "message": "Person keys overlap without a wave tag."}]}
    with mock.patch.object(ra, "preview_plan", return_value=blocked):
        tools.dispatch("preview_assembly_plan", {"plan": plan()})
    assert "refused" in tools.dispatch("submit_assembly_plan", {"plan": plan()})
    assert json.loads((tools.metadata_dir / ra.PLAN_JSON).read_text()) == plan()
    assert "Person keys overlap" in (tools.metadata_dir / ra.PLAN_MD).read_text()


def test_truncated_profile_and_comparison_fail_closed(tmp_path):
    tools = make_tools(tmp_path)
    sentinel = 987654321.125
    rows = [{"file": "men.dta", "sheet": str(n), "read_ok": True, "rows": 2, "columns": 60,
             "column_profiles": [{"name": f"v{i}", "kind": "numeric", "missing": 0,
                                  "mean": sentinel, "median": sentinel, "min": sentinel,
                                  "max": sentinel, "distinct": 2} for i in range(60)]}
            for n in range(3)]
    truncated = ra.legacy.survey_tools_mod._capped(json.dumps(rows, indent=2))
    assert "[truncated," in truncated
    with mock.patch.object(tools.survey, "profile_dataset", return_value=truncated):
        output = tools.dispatch("profile_dataset", {"path": "Data/Stata/men.dta"})
    assert str(sentinel) not in output
    assert "incomplete or invalid" in output
    with mock.patch.object(tools.survey, "compare_datasets", return_value=truncated):
        output = tools.dispatch("compare_datasets", {"path_a": "Data/Stata/men.dta", "path_b": "Data/Stata/women.dta"})
    assert str(sentinel) not in output
    assert str(sentinel) not in (tools.metadata_dir / ra.JOURNAL_JSON).read_text()


def test_reader_exception_text_is_not_sent_or_journaled(tmp_path):
    tools = make_tools(tmp_path)
    with mock.patch.object(tools, "_route", side_effect=ValueError("PRIVATE_PERSON_ROW")):
        output = tools.dispatch("key_profile", {"dataset": "men.dta", "columns": ["pid"]})
    assert "PRIVATE_PERSON_ROW" not in output
    assert "PRIVATE_PERSON_ROW" not in (tools.metadata_dir / ra.JOURNAL_JSON).read_text()


def test_no_legacy_mutation_submission_or_pinning_tools(tmp_path):
    names = {tool["name"] for tool in ra.tool_schemas()}
    assert not names & {"submit_relevance", "submit_assembly", "submit_pins", "assemble_and_count", "run_stata", "run_python"}
    assert {"preview_assembly_plan", "submit_assembly_plan"} <= names
    tools = make_tools(tmp_path)
    assert "could not complete" in tools.dispatch("submit_relevance", {"files": []})
    assert tools.relevance is None
    assert "There is no GLD applicability input" in ra.SYSTEM


class Runner:
    def __init__(self, dispatch, steps):
        self.dispatch = dispatch
        self.steps = iter(steps)
        self.requests = 0

    def run_turn(self, text):
        self.requests += 1
        step = next(self.steps, lambda dispatch: "No safe plan yet")
        return step(self.dispatch)

    def request_count(self):
        return self.requests

    def usage(self):
        return {"requests": self.requests}


def test_scripted_session_retains_both_population_parts(tmp_path):
    tools = make_tools(tmp_path)
    proposal = plan()
    def complete(dispatch):
        dispatch("preview_assembly_plan", {"plan": proposal})
        dispatch("submit_assembly_plan", {"plan": proposal})
        return "submitted"
    def factory(provider, system, schemas, dispatch):
        return Runner(dispatch, [complete])
    with mock.patch.object(ra, "preview_plan", side_effect=ready):
        result = ra.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                                runner_factory=factory)
    assert result["status"] == "plan_ready"
    assert [entry["file"] for entry in result["plan"]["files"]] == ["men.dta", "women.dta"]
    assert result["requests"] == 1
    assert json.loads((tools.metadata_dir / ra.AGENT_JSON).read_text())["status"] == "plan_ready"


def test_cap_without_plan_is_blocked_and_stale_plan_is_invalidated(tmp_path):
    tools = make_tools(tmp_path)
    (tools.metadata_dir / ra.PLAN_JSON).write_text('{"stale":true}')
    factory = lambda provider, system, schemas, dispatch: Runner(dispatch, [])
    result = ra.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                            runner_factory=factory, request_cap=1)
    assert result["status"] == "blocked"
    assert result["plan"] is None
    assert json.loads((tools.metadata_dir / ra.PLAN_JSON).read_text()) is None


def test_provider_failure_retains_blocked_plan_and_attempts_bounded_retries(tmp_path):
    tools = make_tools(tmp_path)
    holder = []
    def preview_then_fail(dispatch):
        dispatch("preview_assembly_plan", {"plan": plan()})
        raise RuntimeError("secret token or row must not be echoed")
    def fail(dispatch):
        raise RuntimeError("secret token or row must not be echoed")
    def factory(provider, system, schemas, dispatch):
        runner = Runner(dispatch, [preview_then_fail, fail, fail])
        holder.append(runner)
        return runner
    with mock.patch.object(ra, "preview_plan", return_value={"status": "blocked", "issues": []}):
        result = ra.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir, runner_factory=factory)
    assert result["status"] == "agent_failed"
    assert result["plan"] == plan()
    assert holder[0].requests == 3
    assert "secret token" not in json.dumps(result)


def test_preview_budget_and_document_boundary(tmp_path):
    tools = make_tools(tmp_path)
    with mock.patch.object(ra, "preview_plan", side_effect=ready) as measure:
        for _ in range(ra.PREVIEW_CAP + 1):
            output = tools.dispatch("preview_assembly_plan", {"plan": plan()})
    assert measure.call_count == ra.PREVIEW_CAP
    assert "limit reached" in output
    doc = tools.survey.root / "Doc"
    doc.mkdir()
    (doc / "questionnaire.txt").write_text("Questionnaire text")
    assert "Questionnaire text" in tools.dispatch("read_document", {"path": "Doc/questionnaire.txt"})
    (doc / "linked.txt").symlink_to(tools.stata_dir / "men.dta")
    assert "documentation folder" in tools.dispatch("read_document", {"path": "Doc/linked.txt"})


def test_real_engine_preview_covers_both_samples_and_keeps_rows_local(tmp_path):
    import pandas as pd
    import pyreadstat

    tools = make_tools(tmp_path)
    sentinel = 987654321.125
    for name in ("men.dta", "women.dta"):
        pyreadstat.write_dta(pd.DataFrame({"pid": [1, 2], "income": [sentinel, 10.5]}),
                            str(tools.stata_dir / name))
    output = tools.dispatch("preview_assembly_plan", {"plan": plan()})
    measured = json.loads(output)
    assert measured["status"] == "ready", measured
    assert measured["outputs"][0]["rows"] == 4
    assert set(measured["outputs"][0]["sources"]) == {"men.dta", "women.dta"}
    assert measured["plan_sha256"] == ra.fingerprint(plan())
    assert str(sentinel) not in output
    assert "plan_ready" in tools.dispatch("submit_assembly_plan", {"plan": plan()})


def test_reusable_bridges_are_explicit_in_tool_contract():
    schema = next(t for t in ra.tool_schemas() if t["name"] == "preview_assembly_plan")
    props = schema["input_schema"]["properties"]["plan"]["properties"]["files"]["items"]["properties"]
    assert props["reusable"] == {"type": "boolean"}
    assert "Never use reusable to bypass duplicate sample-row checks" in ra.SYSTEM


def workbook_snapshot(tools):
    import openpyxl
    module = tools._workbook_module()
    path = tools.survey.root / "Work" / "raw_harmonizer_workbook.xlsx"
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(["source_dataset", "variable", "variable_label", "storage_type", "label_source", "harmonizer_note"])
    profile.append(["men.dta", "sex", "Sex of respondent", "str2", "proposed (unsure)", "PRIVATE NOTE"])
    categories = book.create_sheet("categorical_values")
    categories.append(["source_dataset", "variable", "raw_value", "value_kind", "value_label", "label_source"])
    categories.append(["men.dta", "sex", "01", "string", "Male", "proposed (unsure)"])
    book.save(path)
    book.close()
    tools.workbook_metadata = module.load_metadata(tools.survey.root)
    return path


def test_workbook_tool_exposes_exact_labels_and_consistent_entry_lists(tmp_path):
    tools = make_tools(tmp_path)
    path = workbook_snapshot(tools)
    by_dataset = json.loads(tools.dispatch("read_workbook_metadata", {"dataset": "men.dta"}))
    by_variable = json.loads(tools.dispatch("read_workbook_metadata", {"dataset": "men.dta", "variable": "sex"}))
    assert isinstance(by_dataset["entries"], list)
    assert by_dataset["entries"][0]["variable"] == by_variable["entries"][0]["variable"] == "sex"
    assert by_dataset["entries"][0]["categories"][0]["code"] == "01"
    assert by_dataset["entries"][0]["uncertain"]
    assert "PRIVATE NOTE" not in json.dumps(by_dataset)
    assert str(path) not in json.dumps(by_dataset)
    missing = json.loads(tools.dispatch("read_workbook_metadata", {"dataset": "women.dta"}))
    assert missing["status"] == "missing"
    assert missing["entries"] == []


def test_workbook_change_between_preview_and_submission_refuses_plan(tmp_path):
    tools = make_tools(tmp_path)
    path = workbook_snapshot(tools)
    with mock.patch.object(ra, "preview_plan", side_effect=ready):
        preview = json.loads(tools.dispatch("preview_assembly_plan", {"plan": plan()}))
    assert preview["workbook_metadata"]["fingerprint"]["sha256"]
    path.write_bytes(b"Workbook changed after preview")
    assert "could not complete" in tools.dispatch("submit_assembly_plan", {"plan": plan()})
    assert tools.submitted is None


def test_stale_workbook_refuses_session_before_provider_initialization(tmp_path):
    tools = make_tools(tmp_path)
    path = workbook_snapshot(tools)
    path.write_bytes(b"Workbook changed")
    factory = mock.Mock(side_effect=AssertionError("provider should not initialize"))
    result = ra.run_session(tools.survey.root, tools.metadata_dir, stata_dir=tools.stata_dir,
                            runner_factory=factory, workbook_metadata=tools.workbook_metadata)
    assert result["status"] in {"blocked", "agent_failed"}
    factory.assert_not_called()
    assert result["requests"] == 0


def test_v1_plan_is_not_executable_through_new_agent(tmp_path):
    tools = make_tools(tmp_path)
    proposal = plan()
    proposal.pop("schema_version")
    with mock.patch.object(ra, "preview_plan") as measure:
        reply = tools.dispatch("preview_assembly_plan", {"plan": proposal})
    measure.assert_not_called()
    assert "could not complete" in reply
    assert tools.submitted is None


def test_record_and_activity_tools_measure_locally_without_values(tmp_path):
    import pandas as pd
    import pyreadstat
    tools = make_tools(tmp_path)
    secret = 987654321.125
    pyreadstat.write_dta(pd.DataFrame({"pid": [1., 1., 2.], "job": [1., 2., 1.],
                                     "income": [secret, 2., 3.]}), str(tools.stata_dir / "men.dta"))
    identity = json.loads(tools.dispatch("test_record_identity", {"dataset": "men.dta", "columns": ["pid"]}))
    assert identity["unique"] is False
    assert identity["duplicate_key_rows"] == 2
    activity = json.loads(tools.dispatch("test_activity_reshape", {"dataset": "men.dta", "id_keys": ["pid"],
                                                                  "activity_key": ["job"], "values": ["income"]}))
    assert activity["status"] == "ready", activity
    assert activity["rows"] == 2
    assert str(secret) not in json.dumps(activity)
    assert str(secret) not in (tools.metadata_dir / ra.JOURNAL_JSON).read_text()


def test_local_tools_require_valid_schema_before_measurement(tmp_path):
    tools = make_tools(tmp_path)
    for tool, args in (("test_record_identity", {"dataset": "men.dta", "columns": ["pid"], "extra": True}),
                       ("test_activity_reshape", {"dataset": "men.dta", "id_keys": [], "activity_key": ["job"], "values": ["income"]}),
                       ("check_combined_file", {"check": {"component": "men.dta"}})):
        assert "could not complete" in tools.dispatch(tool, args)


def test_profile_dispatch_uses_raw_labels_and_metadata_boundary(tmp_path):
    import pandas as pd
    import pyreadstat
    tools = make_tools(tmp_path)
    pyreadstat.write_dta(pd.DataFrame({'pid': [1., 2.], 'age': [23., 41.]}),
                        str(tools.stata_dir / 'men.dta'), column_labels={'age': 'Age in completed years'})
    with mock.patch.object(tools, '_completeness_for', return_value={
            'pid': {'proposed_variable_label': 'Unreviewed proposal'}}):
        result = json.loads(tools.dispatch('list_variable_profiles', {'dataset': 'men.dta'}))
    assert result['rows'] == 2
    assert result['variables'][0]['label'] == ''
    assert result['variables'][1]['label'] == 'Age in completed years'
    assert '23' not in json.dumps(result)
    assert 'Unreviewed proposal' not in json.dumps(result)


def measured_workbook_tools(tmp_path, *, labels=("Employment status", "Employment status"),
                            uncertain=False, category_types=False):
    """Two physically compatible modules with independently reviewed metadata."""
    import openpyxl
    import pandas as pd
    import pyreadstat

    tools = make_tools(tmp_path)
    for name in ("men.dta", "women.dta"):
        pyreadstat.write_dta(pd.DataFrame({"pid": [1., 2.], "status": [1., 2.]}),
                            str(tools.stata_dir / name))
    book = openpyxl.Workbook()
    profile = book.active
    profile.title = "raw_variable_profile"
    profile.append(["source_dataset", "variable", "variable_label", "storage_type", "label_source"])
    for index, name in enumerate(("men.dta", "women.dta")):
        profile.append([name, "status", labels[index], "str2" if category_types and index else "double",
                        "proposed (unsure)" if uncertain else "raw"])
    categories = book.create_sheet("categorical_values")
    categories.append(["source_dataset", "variable", "raw_value", "value_kind", "value_label", "label_source"])
    if category_types:
        categories.append(["men.dta", "status", 1, "numeric", "Employed", "raw"])
        categories.append(["women.dta", "status", "01", "string", "Employed", "raw"])
    path = tools.survey.root / "Work" / "raw_harmonizer_workbook.xlsx"
    book.save(path)
    book.close()
    tools.workbook_metadata = tools._workbook_module().load_metadata(tools.survey.root)
    assert tools.workbook_metadata["status"] == "ready", tools.workbook_metadata["issues"]
    return tools


def module_merge_plan():
    proposal = plan()
    proposal["files"][1]["role"] = "module"
    proposal["groups"] = [{"id": "all_persons", "label": "Persons with module information",
        "operation": "merge", "inputs": ["men.dta", "women.dta"], "observation_unit": "person",
        "evidence": "The synthetic modules describe the same people", "left_key": ["pid"],
        "right_key": ["pid"], "cardinality": "1:1", "row_key": ["pid"],
        "unmatched_policy": "all", "unmatched_reason": "Preserve all roster people"}]
    proposal["output_specs"][0].update(person_key=["pid"], population=[
        {"file": "men.dta", "key": ["pid"], "output_key": ["pid"], "constants": {}}])
    return proposal


@pytest.mark.parametrize("options, explanation", [
    ({"labels": ("Employment status", "School attendance")}, "variable labels disagree"),
    ({"category_types": True}, "category types disagree"),
])
def test_preview_dispatch_blocks_conflicting_workbook_definitions_before_submission(tmp_path, options, explanation):
    tools = measured_workbook_tools(tmp_path, **options)
    proposal = module_merge_plan()
    # Raw values, types and labels are compatible. Only the workbook guard can
    # catch this semantic disagreement between the two merged contributors.
    assert ra.assembly_plan.preview_plan(proposal, tools.stata_dir)["status"] == "ready"
    preview = json.loads(tools.dispatch("preview_assembly_plan", {"plan": proposal}))
    assert preview["status"] == "blocked", preview
    assert any(issue["severity"] == "blocking" and explanation in issue["message"]
               for issue in preview["issues"])
    assert tools.preview_hash is None
    assert json.loads(tools.dispatch("submit_assembly_plan", {"plan": proposal}))["status"] == "refused"
    assert tools.submitted is None
    assert explanation in (tools.metadata_dir / ra.PLAN_MD).read_text()


def test_preview_dispatch_retains_uncertain_matching_labels_as_review_without_blocking(tmp_path):
    tools = measured_workbook_tools(tmp_path, uncertain=True)
    proposal = module_merge_plan()
    preview = json.loads(tools.dispatch("preview_assembly_plan", {"plan": proposal}))
    assert preview["status"] == "ready", preview
    assert any(issue["severity"] == "review" and "unconfirmed proposals" in issue["message"]
               for issue in preview["issues"])
    assert not any(issue["severity"] == "blocking" for issue in preview["issues"])
    assert json.loads(tools.dispatch("submit_assembly_plan", {"plan": proposal}))["status"] == "plan_ready"
    assert tools.submitted == proposal


def test_combined_file_dispatch_blocks_workbook_conflict_even_when_raw_coverage_passes(tmp_path):
    tools = measured_workbook_tools(tmp_path, labels=("Employment status", "School attendance"))
    check = {"id": "module_coverage", "combined": "men.dta", "component": "women.dta",
             "combined_key": ["pid"], "component_key": ["pid"], "columns": {"status": "status"},
             "not_required": [], "evidence": "All synthetic raw values and respondents agree"}
    assert ra.assembly_tools.check_combined_coverage(tools.stata_dir, check)["status"] == "covered"
    result = json.loads(tools.dispatch("check_combined_file", {"check": check}))
    assert result["status"] == "blocked", result
    assert result["missing_rows"] == 0
    assert any(issue["severity"] == "blocking" and "variable labels disagree" in issue["message"]
               for issue in result["issues"])
    assert tools.submitted is None
    journal = json.loads((tools.metadata_dir / ra.JOURNAL_JSON).read_text())
    assert journal["entries"][-1]["tool"] == "check_combined_file"
    assert journal["entries"][-1]["ok"] is False

"""The planner submits only measured plans; metadata never becomes row data."""
import copy
import json
from pathlib import Path
import sys
from unittest import mock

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
    return {"files": [
        {"file": f"{sex}.dta", "module": "persons", "observation_unit": "person",
         "population": sex, "period": "2026", "disposition": "include", "evidence": "survey file guide"}
        for sex in ("men", "women")],
        "groups": [{"id": "all_persons", "label": "Men and women", "operation": "append",
                    "inputs": ["men.dta", "women.dta"], "observation_unit": "person",
                    "evidence": "guide identifies complementary samples", "row_key": ["sex_group", "pid"],
                    "tags": {"sex_group": {"men.dta": "men", "women.dta": "women"}}}],
        "outputs": ["all_persons"]}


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


def test_the_file_inspector_is_not_mounted(tmp_path):
    """inspect_file belongs to the chat, not to this agent.

    This agent sends only whitelisted metadata. A hex or strings view of a
    dataset would carry the values of real people past render_payload.
    """
    names = {tool["name"] for tool in ra.tool_schemas()}
    assert "inspect_file" not in names
    tools = make_tools(tmp_path)
    output = tools.dispatch("inspect_file", {"path": "men.dta"})
    assert "could not complete" in output
    assert "synthetic fixture" not in output
    assert "sha256" not in output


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

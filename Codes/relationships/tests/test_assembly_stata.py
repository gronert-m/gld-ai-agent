"""Run actual Stata reproductions; metadata and all observations must agree."""
from pathlib import Path
import shutil
import subprocess
import sys

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assembly_plan as engine
import assembly_stata as stata

STATA = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
if not STATA.is_file():
    STATA = Path(shutil.which("stata-mp") or shutil.which("stata-se") or "/stata-not-installed")
live = pytest.mark.skipif(not STATA.is_file(), reason="Stata console is not installed")


def write(folder, filename, values, **kwargs):
    folder.mkdir(exist_ok=True)
    pyreadstat.write_dta(pd.DataFrame(values), str(folder / filename), **kwargs)


def file(filename, **kwargs):
    return {"file": filename, "module": "survey", "observation_unit": "person",
            "population": "all respondents", "period": "2020", "disposition": "include",
            "evidence": "synthetic fixture design", **kwargs}


def append(inputs, **kwargs):
    return {"id": "persons", "label": "All persons", "operation": "append", "inputs": inputs,
            "observation_unit": "person", "evidence": "disjoint synthetic samples", "row_key": ["pid"], **kwargs}


def execute(tmp_path, p):
    raw = tmp_path / "raw"
    result = engine.execute_plan(p, raw, tmp_path / "assembly")
    assert result["status"] == "assembled", result
    return result


def verified(tmp_path, p, result):
    before = {f.name: f.read_bytes() for f in (tmp_path / "raw").glob("*.dta")}
    report = stata.verify_do(p, result, tmp_path / "raw", tmp_path / "verification", STATA)
    if report["status"] != "verified":
        logs = list((tmp_path / "verification").rglob("*.log"))
        detail = logs[0].read_text(errors="replace")[-8000:] if logs else "no log"
        pytest.fail(f"{report}\nSynthetic Stata log:\n{detail}")
    assert before == {f.name: f.read_bytes() for f in (tmp_path / "raw").glob("*.dta")}
    return report


@live
def test_real_stata_append_preserves_complementary_columns_labels_and_zeros(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "men.dta", {"pid": ["001", "002"], "sex": [1, 1], "wage": [100., 205.125]},
          column_labels={"pid": "Person ID", "sex": "Sex", "wage": "Monthly wage"},
          variable_value_labels={"sex": {1: "Male", 2: "Female"}}, variable_format={"wage": "%12.3f"})
    write(raw, "women.dta", {"pid": ["003"], "sex": [2], "extra": ["different width"]},
          column_labels={"pid": "Person ID", "sex": "Sex", "extra": "Extra module"},
          variable_value_labels={"sex": {1: "Male", 2: "Female"}})
    p = {"files": [file("men.dta"), file("women.dta")],
         "groups": [append(["men.dta", "women.dta"])], "outputs": ["persons"]}
    result = execute(tmp_path, p)
    verified(tmp_path, p, result)


@live
def test_real_stata_merge_aligns_keys_coalesces_and_retains_unmatched(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "roster.dta", {"pid": ["001", "002"], "age": [20., None], "town": ["A", ""]},
          column_labels={"age": "Age", "town": "Town"})
    write(raw, "work.dta", {"personkey": ["002", "003"], "age": [30., 40.], "town": ["Long town name", "C"], "work": [1, 0]},
          column_labels={"age": "Age", "town": "Town"}, variable_value_labels={"work": {0: "No", 1: "Yes"}})
    group = {"id": "persons", "label": "Person modules", "operation": "merge", "inputs": ["roster.dta", "work.dta"],
             "observation_unit": "person", "evidence": "documented same-person keys", "left_key": ["pid"],
             "right_key": ["personkey"], "cardinality": "1:1", "row_key": ["pid"]}
    p = {"files": [file("roster.dta"), file("work.dta")], "groups": [group], "outputs": ["persons"]}
    result = execute(tmp_path, p)
    verified(tmp_path, p, result)


@live
def test_real_stata_literal_metadata_cannot_expand_macros(tmp_path):
    raw = tmp_path / "raw"
    label = 'Dollar $name; backtick `name\'; "quoted" path \\ metadata'
    write(raw, "one.dta", {"pid": ["001"], "code": [1]}, column_labels={"code": label},
          variable_value_labels={"code": {1: label}})
    p = {"files": [file("one.dta")], "groups": [], "outputs": ["one.dta"]}
    result = execute(tmp_path, p)
    text = stata.generate_do(p, result, raw, tmp_path / "public")
    assert label not in text
    assert "001" not in text.replace("gld001", "").replace("0001", "").replace("001_one.dta", "")
    verified(tmp_path, p, result)


def test_rejects_changed_source_and_unchecked_result(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "one.dta", {"pid": [1]})
    p = {"files": [file("one.dta")], "groups": [], "outputs": ["one.dta"]}
    result = execute(tmp_path, p)
    with pytest.raises(ValueError, match="completed"):
        stata.generate_do(p, {**result, "status": "blocked"}, raw, tmp_path / "out")
    with pytest.raises(ValueError, match="unsupported"):
        stata.generate_do(p, result, raw, tmp_path / "$unsafe")
    write(raw, "one.dta", {"pid": [2]})
    with pytest.raises(ValueError, match="changed"):
        stata.generate_do(p, result, raw, tmp_path / "out")


@live
def test_same_size_value_tamper_does_not_pass_parity(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "one.dta", {"pid": [1], "age": [30]})
    p = {"files": [file("one.dta")], "groups": [], "outputs": ["one.dta"]}
    result = execute(tmp_path, p)
    output = Path(result["outputs"][0]["path"])
    write(output.parent, output.name, {"pid": [1], "age": [99]})
    result["outputs"][0]["sha256"] = stata._sha(output)
    report = stata.verify_do(p, result, raw, tmp_path / "verification", STATA)
    assert report["status"] == "failed"
    assert any("values for age" in item["message"] for item in report["issues"])


def v2(files, groups, populations, *, time=None, output="persons"):
    time = time or []
    return {"schema_version": 2, "files": files, "groups": groups, "outputs": [output],
            "issues": [], "coverage_checks": [], "output_specs": [{"output": output,
            "unit": "person_period" if time else "person", "person_key": ["pid"], "time_key": time,
            "population": populations, "weight_columns": [], "design_columns": [],
            "evidence": "Complete synthetic survey population"}]}


@live
def test_real_stata_reshape_activities_then_append_nonemployed_people(tmp_path):
    raw = tmp_path / "raw"
    hours = "h" * 32
    write(raw, "work.dta", {"pid": ["002", "001", "001"], "activity": ["B-special", "A-private", "B-special"],
                            "seq": [2, 1, 2], hours: [12., 40., 9.], "sex": [2, 1, 1]},
          column_labels={hours: "Hours per activity"}, variable_value_labels={"sex": {1: "Male", 2: "Female"}},
          variable_format={hours: "%12.2f"})
    write(raw, "not_work.dta", {"pid": ["003"], "sex": [2]}, variable_value_labels={"sex": {1: "Male", 2: "Female"}})
    group = {"id": "workers", "label": "Activities per person", "operation": "reshape", "inputs": ["work.dta"],
             "observation_unit": "person", "evidence": "Distinct activity within person",
             "id_keys": ["pid"], "activity_key": ["activity", "seq"], "values": [hours]}
    p = v2([file("work.dta", role="population", observation_unit="activity"), file("not_work.dta", role="population")],
           [group, append(["workers", "not_work.dta"])],
           [{"file": name, "key": ["pid"], "output_key": ["pid"], "constants": {}} for name in ("work.dta", "not_work.dta")])
    result = execute(tmp_path, p)
    script = stata.generate_do(p, result, raw, tmp_path / "out")
    assert "A-private" not in script and "B-special" not in script
    report = verified(tmp_path, p, result)
    actual, _ = pyreadstat.read_dta(report["outputs"][0]["path"])
    assert set(actual.pid) == {"001", "002", "003"}
    assert actual.set_index("pid").loc["003", "gld_src001"] == 1


@live
def test_real_stata_rotation_panel_reshape_preserves_person_month(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "panel.dta", {"pid": ["001", "001", "001"], "month": [1, 1, 2],
                             "activity": [2, 1, 1], "hours": [9., 40., 35.]},
          variable_value_labels={"activity": {1: "Main job", 2: "Second job"}})
    group = {"id": "persons", "label": "Person months", "operation": "reshape", "inputs": ["panel.dta"],
             "observation_unit": "person_period", "evidence": "Activities within each interview month",
             "id_keys": ["pid", "month"], "activity_key": ["activity"], "values": ["hours"]}
    p = v2([file("panel.dta", role="population", observation_unit="activity")], [group],
           [{"file": "panel.dta", "key": ["pid", "month"], "output_key": ["pid", "month"], "constants": {}}], time=["month"])
    result = execute(tmp_path, p)
    verified(tmp_path, p, result)


@live
def test_real_stata_master_policy_does_not_add_nonpopulation_records(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "roster.dta", {"pid": ["001", "002"], "hh": [1, 2]})
    write(raw, "households.dta", {"hh": [1, 2, 3], "region": [7, 8, 9]})
    group = {"id": "persons", "label": "Roster and household information", "operation": "merge",
             "inputs": ["roster.dta", "households.dta"], "observation_unit": "person",
             "evidence": "Households include a nonresponding unit", "left_key": ["hh"], "right_key": ["hh"],
             "cardinality": "m:1", "unmatched_policy": "master", "unmatched_reason": "Keep all roster persons"}
    p = v2([file("roster.dta", role="population"), file("households.dta", role="module", observation_unit="household")],
           [group], [{"file": "roster.dta", "key": ["pid"], "output_key": ["pid"], "constants": {}}])
    result = execute(tmp_path, p)
    verified(tmp_path, p, result)


def test_windows_stata_exits_without_a_confirmation_dialog():
    assert stata._batch_command("StataMP-64.exe", "verify.do", platform="nt") == ["StataMP-64.exe", "/e", "do", "verify.do"]


def test_prep_loader_can_remove_sibling_path_before_tools_and_publication(tmp_path):
    # Use a fresh interpreter: other pytest imports would otherwise hide a
    # missing deferred dependency in sys.modules.
    program = '''
from pathlib import Path
import json, sys
import pandas as pd
import pyreadstat
codes, root = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(codes / "readiness"))
import run_harmonization_prep as prep
agent, reason = prep._load_step_module("relationship_agent", "relationships")
assert agent is not None, reason
sys.path[:] = [p for p in sys.path if Path(p).resolve() != (codes / "relationships").resolve()]
assert agent.tool_schemas()
raw, metadata = root / "Data" / "Stata", root / "Work" / "metadata"
raw.mkdir(parents=True); metadata.mkdir(parents=True)
pyreadstat.write_dta(pd.DataFrame({"pid": [1, 2]}), str(raw / "one.dta"))
tools = agent.RelationshipTools(root, raw, metadata)
checked = json.loads(tools.dispatch("test_record_identity", {"dataset": "one.dta", "columns": ["pid"]}))
assert checked["unique"] is True, checked
plan = {"files": [{"file": "one.dta", "module": "roster", "observation_unit": "person", "population": "all persons", "period": "2020", "disposition": "include", "evidence": "fixture"}], "groups": [], "outputs": ["one.dta"]}
assembly = agent.assembly_plan.execute_plan(plan, raw, root / "Work" / "assembly")
assert assembly["status"] == "assembled", assembly
artifacts, reason = prep._load_step_module("assembly_artifacts", "relationships")
assert artifacts is not None, reason
sys.path[:] = [p for p in sys.path if Path(p).resolve() != (codes / "relationships").resolve()]
published = artifacts.publish(plan, assembly, raw, root / "Work" / "assembly")
assert published["status"] == "generated", published
print("temporary import paths were removed; tools and publication completed")
'''
    result = subprocess.run([sys.executable, "-c", program, str(Path(__file__).resolve().parents[2]), str(tmp_path)],
                            capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


@live
def test_real_stata_combined_shortcut_verifies_all_component_information(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "combined.dta", {"pid": ["001", "002"], "age": [20., 30.], "work": [1, 0]},
          column_labels={"age": "Age"})
    write(raw, "component.dta", {"person": ["001"], "years": [20.]}, column_labels={"years": "Age"})
    files = [file("combined.dta", role="population"),
             file("component.dta", role="population", disposition="exclude", exclusion_reason="covered_by_combined",
                  covered_by="combined.dta", coverage_check="component_coverage")]
    p = v2(files, [], [{"file": "combined.dta", "key": ["pid"], "output_key": ["pid"], "constants": {}},
                      {"file": "component.dta", "key": ["person"], "output_key": ["pid"], "constants": {}}], output="combined.dta")
    p["coverage_checks"] = [{"id": "component_coverage", "combined": "combined.dta", "component": "component.dta",
                             "combined_key": ["pid"], "component_key": ["person"], "columns": {"years": "age"},
                             "not_required": [], "evidence": "Every component row and variable checked"}]
    result = execute(tmp_path, p)
    verified(tmp_path, p, result)
    # The public do-file must recheck the shortcut when run later, even without
    # the Python verification wrapper's source-hash preflight.
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    script = runtime / "assembly.do"
    script.write_text(stata.generate_do(p, result, raw, runtime), encoding="utf-8")
    write(raw, "component.dta", {"person": ["001"], "years": [99.]}, column_labels={"years": "Age"})
    subprocess.run(stata._batch_command(STATA, script.name), cwd=runtime, timeout=30,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    assert not (runtime / "stata-reproduced" / "completed.txt").exists()
    assert "r(9)" in (runtime / "assembly.log").read_text()


@live
def test_real_stata_monthly_merges_then_append_preserves_reusable_bridge_provenance(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "jan.dta", {"pid": ["001", "002"], "hh": [1, 1], "age": [20, 30]})
    write(raw, "feb.dta", {"person": ["001", "003"], "hh": [1, 2], "age": [20, 40]})
    write(raw, "households.dta", {"hh": [1, 2], "region": [7, 8]})
    files = [file("jan.dta", role="population"), file("feb.dta", role="population"),
             file("households.dta", role="module", observation_unit="household", reusable=True)]
    groups = []
    for month in ("jan", "feb"):
        group = {"id": month, "label": month, "operation": "merge", "inputs": [month + ".dta", "households.dta"],
                 "observation_unit": "person", "evidence": "Household characteristics for roster persons", "left_key": ["hh"],
                 "right_key": ["hh"], "cardinality": "m:1", "unmatched_policy": "master",
                 "unmatched_reason": "Retain this month's roster people"}
        if month == "feb":
            group["renames"] = {"feb.dta": {"person": "pid"}}
        groups.append(group)
    groups.append(append(["jan", "feb"], tags={"month": {"jan": "January", "feb": "February"}}, row_key=["pid", "month"]))
    p = v2(files, groups, [
        {"file": "jan.dta", "key": ["pid"], "output_key": ["pid"], "constants": {"month": "January"}},
        {"file": "feb.dta", "key": ["person"], "output_key": ["pid"], "constants": {"month": "February"}}], time=["month"])
    result = execute(tmp_path, p)
    verified(tmp_path, p, result)

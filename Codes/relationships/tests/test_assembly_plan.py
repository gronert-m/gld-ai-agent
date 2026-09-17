"""Relationship-first plans preserve respondent coverage and source identities."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assembly_plan as ap
import assembly_contract


@pytest.fixture(autouse=True)
def validate_engine_result_contract(monkeypatch):
    """Every fixture result must satisfy the shared public result contract."""
    for name in ("preview_plan", "execute_plan"):
        original = getattr(ap, name)
        def validated(*args, _original=original, **kwargs):
            result = _original(*args, **kwargs)
            assembly_contract.validate("assembly-result", result)
            return result
        monkeypatch.setattr(ap, name, validated)


def write(folder, name, values, **kwargs):
    folder.mkdir(exist_ok=True)
    path = folder / name
    pyreadstat.write_dta(pd.DataFrame(values), str(path), **kwargs)
    return path


def file(name, **kwargs):
    return {"file": name, "module": "person module", "observation_unit": "person",
            "population": "survey respondents", "period": "2020", "disposition": "include",
            "evidence": "fixture documentation", **kwargs}


def merge(ident="joined", inputs=None, **kwargs):
    return {"id": ident, "label": ident, "operation": "merge", "inputs": inputs or ["a.dta", "b.dta"],
            "observation_unit": "person", "evidence": "documented module join", "left_key": ["id"],
            "right_key": ["id"], "cardinality": "1:1", **kwargs}


def append(ident="combined", inputs=None, **kwargs):
    return {"id": ident, "label": ident, "operation": "append", "inputs": inputs or ["a.dta", "b.dta"],
            "observation_unit": "person", "evidence": "complementary samples", "row_key": ["id"], **kwargs}


def plan(groups, files=None, outputs=None):
    return {"files": files or [file("a.dta"), file("b.dta")], "groups": groups,
            "outputs": outputs or [groups[-1]["id"]]}


def messages(result):
    return " ".join(i["message"] for i in result["issues"])


def test_complementary_samples_append_without_schema_similarity_gate(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": ["01", "02"], "male_module": [1, 2]})
    write(raw, "b.dta", {"id": ["03"], "female_module": [9], "additional": [8]})
    before = {p.name: p.read_bytes() for p in raw.iterdir()}
    p = plan([append()])
    preview = ap.preview_plan(p, raw)
    assert preview["status"] == "ready", preview
    assert not any("path" in o for o in preview["outputs"])
    assert set(preview["outputs"][0]["columns"]) == {"id", "male_module", "female_module", "additional"}
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    output = result["outputs"][0]
    data, _ = pyreadstat.read_dta(output["path"])
    assert list(data["id"]) == ["01", "02", "03"]
    assert output["lineage"]["id"] == [{"dataset": n, "variable": "id", "label": ""} for n in ("a.dta", "b.dta")]
    assert output["sha256"] == ap._fingerprint(Path(output["path"]))["sha256"]
    assert before == {p.name: p.read_bytes() for p in raw.iterdir()}


def test_merge_each_wave_then_append_with_reusable_household(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "jan.dta", {"id": ["01", "02"], "hh": [1, 1], "age": [20, 30]})
    write(raw, "feb.dta", {"id": ["01", "02"], "hh": [1, 1], "age": [21, 31]})
    write(raw, "hh.dta", {"hh": [1], "region": [7]})
    files = [file("jan.dta", period="January"), file("feb.dta", period="February"),
             file("hh.dta", observation_unit="household", reusable=True)]
    groups = [merge("jan", ["jan.dta", "hh.dta"], left_key=["hh"], right_key=["hh"], cardinality="m:1"),
              merge("feb", ["feb.dta", "hh.dta"], left_key=["hh"], right_key=["hh"], cardinality="m:1"),
              append(inputs=["jan", "feb"], tags={"month": {"jan": "January", "feb": "February-long-name"}}, row_key=["id", "month"])]
    result = ap.execute_plan(plan(groups, files), raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    frame, _ = pyreadstat.read_dta(result["outputs"][0]["path"])
    assert len(frame) == 4
    assert set(frame.month) == {"January", "February-long-name"}
    assert frame.region.tolist() == [7] * 4
    assert result["outputs"][0]["reusable_sources"] == ["hh.dta"]


def test_repeated_respondent_lineage_is_refused_even_with_different_tags():
    groups = [merge("x"), merge("y"), append(inputs=["x", "y"], row_key=["id", "wave"], tags={"wave": {"x": "1", "y": "2"}})]
    with pytest.raises(ValueError, match="repeats respondent"):
        ap.validate_plan(plan(groups), ["a.dta", "b.dta"])


@pytest.mark.parametrize("change", [
    lambda p: p["files"].pop(),
    lambda p: p["groups"][0].update(inputs=["later", "b.dta"]),
    lambda p: p.update(outputs=["unknown"]),
    lambda p: p["groups"][0].update(cardinality="m:m"),
    lambda p: p["files"][0].update(file="../a.dta"),
    lambda p: p["groups"][0].update(inputs=["a.dta", "a.dta"]),
    lambda p: p["groups"][0].update(renames={"a.dta": {"id": "bad name"}}),
])
def test_malformed_or_incomplete_plan_is_refused(change):
    p = plan([merge()])
    change(p)
    with pytest.raises(ValueError):
        ap.validate_plan(p, ["a.dta", "b.dta"])


def test_unresolved_file_blocks_publication(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = plan([], [file("a.dta"), file("b.dta", disposition="unresolved")], ["a.dta"])
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "blocked"
    assert "unresolved" in messages(result)
    assert not list((tmp_path / "out").rglob("*.dta"))


@pytest.mark.parametrize("left,right,card,reason", [
    ([1, 1], [1, 1], "m:1", "m:m"),
    ([1, 1], [1, 2], "1:1", "violates"),
    ([1, None], [1, 2], "1:1", "missing"),
    (["", "1"], ["1", "2"], "1:1", "missing"),
    (["01", "02"], [1, 2], "1:1", "incompatible key types"),
])
def test_merge_rejects_unsafe_keys(tmp_path, left, right, card, reason):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": left})
    write(raw, "b.dta", {"id": right})
    result = ap.preview_plan(plan([merge(cardinality=card)]), raw)
    assert result["status"] == "blocked", result
    assert reason in messages(result)


def test_equal_shared_values_coalesce_but_conflicting_values_need_rename(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, None]})
    write(raw, "b.dta", {"id": [1, 2, 3], "age": [20, 30, 40]})
    result = ap.execute_plan(plan([merge()]), raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    frame, _ = pyreadstat.read_dta(result["outputs"][0]["path"])
    assert frame.age.tolist() == [20, 30, 40]
    write(raw, "b.dta", {"id": [1, 2], "age": [21, 30]})
    assert "conflict" in messages(ap.preview_plan(plan([merge()]), raw))
    safe = plan([merge(renames={"b.dta": {"age": "age_other"}})])
    assert ap.preview_plan(safe, raw)["status"] == "ready"


def test_rename_keys_preserves_original_lineage_and_ids(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": ["01", "1"]}, column_labels={"id": "Person"})
    write(raw, "b.dta", {"other": ["01", "1"], "x": [1, 2]}, column_labels={"other": "Person"})
    result = ap.execute_plan(plan([merge(right_key=["other"])]), raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    assert result["outputs"][0]["lineage"]["id"][1]["variable"] == "other"


@pytest.mark.parametrize("case", ["types", "code_labels", "row_key", "tag_collision"])
def test_append_incompatibility_blocks(tmp_path, case):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": ["01"], "value": [1]}, variable_value_labels={"value": {1: "Yes"}})
    values = {"id": ["01" if case == "row_key" else "02"], "value": ["one" if case == "types" else 1]}
    kwargs = {} if case == "types" else {"variable_value_labels": {"value": {1: "No" if case == "code_labels" else "Yes"}}}
    write(raw, "b.dta", values, **kwargs)
    group = append()
    if case == "tag_collision":
        group["tags"] = {"id": {"a.dta": "a", "b.dta": "b"}}
    result = ap.preview_plan(plan([group]), raw)
    assert result["status"] == "blocked", result


def test_preserves_formats_labels_and_reports_mixed_source_variable_labels(tmp_path):
    raw = tmp_path / "raw"
    kwargs = {"variable_value_labels": {"sex": {1: "Male", 2: "Female"}}, "variable_format": {"date": "%td"}}
    write(raw, "a.dta", {"id": [1], "sex": [1], "date": [100]}, column_labels={"sex": "Sex"}, **kwargs)
    write(raw, "b.dta", {"id": [2], "sex": [2], "date": [101]}, column_labels={"sex": "Recorded sex"}, **kwargs)
    result = ap.execute_plan(plan([append()]), raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    _, meta = pyreadstat.read_dta(result["outputs"][0]["path"], disable_datetime_conversion=True)
    assert meta.original_variable_types["date"] == "%td"
    assert meta.variable_value_labels["sex"] == {1: "Male", 2: "Female"}
    assert "differing variable labels" in messages(result)
    assert {i["label"] for i in result["outputs"][0]["lineage"]["sex"]} == {"Sex", "Recorded sex"}


def test_duplicate_exclusion_requires_full_bytes_and_matching_scope(tmp_path):
    raw = tmp_path / "raw"
    a = write(raw, "a.dta", {"id": [1, 2], "x": [10, 20]})
    (raw / "b.dta").write_bytes(a.read_bytes())
    p = plan([], [file("a.dta"), file("b.dta", disposition="exclude", exclusion_reason="duplicate", duplicate_of="a.dta")], ["a.dta"])
    assert ap.preview_plan(p, raw)["status"] == "ready"
    p["files"][1]["period"] = "2021"
    with pytest.raises(ValueError, match="identical unit"):
        ap.validate_plan(p, ["a.dta", "b.dta"])
    p["files"][1]["period"] = "2020"
    write(raw, "b.dta", {"id": [1, 2, 3], "x": [10, 20, 30]})
    assert "full-byte equality" in messages(ap.preview_plan(p, raw))


def test_failure_invalidates_previous_completion_without_deleting_unowned_files(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    out = tmp_path / "out"
    p = plan([append()])
    first = ap.execute_plan(p, raw, out)
    assert first["status"] == "assembled", first
    generated = Path(first["outputs"][0]["path"])
    unrelated = out / "datasets" / "user.dta"
    unrelated.write_bytes(b"user content")
    ap.invalidate_outputs(out)
    assert json.loads((out / "assembly-manifest.json").read_text())["status"] == "not_run"
    assert "Status: not_run" in (out / "assembly-plan.md").read_text()
    assert not (out / "assembly-plan.json").exists()
    assert generated.exists()
    p["issues"] = [{"severity": "blocking", "message": "period unknown"}]
    result = ap.execute_plan(p, raw, out)
    assert result["status"] == "blocked"
    assert not generated.exists() and unrelated.read_bytes() == b"user content"
    assert json.loads((out / "assembly-manifest.json").read_text())["status"] == "blocked"


def test_writer_failure_replaces_prior_success_report(tmp_path, monkeypatch):
    raw, out = tmp_path / "raw", tmp_path / "out"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = plan([append()])
    assert ap.execute_plan(p, raw, out)["status"] == "assembled"
    assert "Status: assembled" in (out / "assembly-plan.md").read_text()
    def fail(table, path):
        raise OSError("writer failure")
    monkeypatch.setattr(ap, "_write_dataset", fail)
    assert ap.execute_plan(p, raw, out)["status"] == "failed"
    assert "Status: failed" in (out / "assembly-plan.md").read_text()
    assert "Status: assembled" not in (out / "assembly-plan.md").read_text()
    assert not (out / "assembly-plan.json").exists()


def test_report_without_owned_manifest_is_preserved(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    out.mkdir()
    report = out / "assembly-plan.md"
    report.write_text("User-owned report")
    result = ap.execute_plan(plan([append()]), raw, out)
    assert result["status"] == "failed"
    assert report.read_text() == "User-owned report"
    assert not (out / "assembly-manifest.json").exists()
    assert ap.execute_plan(plan([append()]), raw, out)["status"] == "failed"
    assert report.read_text() == "User-owned report"


def test_all_outputs_staged_before_any_publication(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = plan([], outputs=["a.dta", "b.dta"])
    real = ap._write_dataset
    calls = []
    def fail_second(table, path):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("fixture writer failure")
        return real(table, path)
    monkeypatch.setattr(ap, "_write_dataset", fail_second)
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "failed"
    assert not list((tmp_path / "out").rglob("*.dta"))
    assert all("path" not in o for o in result["outputs"])


def test_source_symlinks_and_output_symlinks_are_refused(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    (raw / "b.dta").symlink_to(raw / "a.dta")
    assert "unsafe raw" in messages(ap.preview_plan(plan([append()]), raw))
    out = tmp_path / "out"
    out.mkdir()
    (out / "datasets").symlink_to(raw, target_is_directory=True)
    assert ap.execute_plan(plan([append()]), raw, out)["status"] == "failed"
    assert (raw / "a.dta").exists()


def test_manifest_uses_durable_paths_and_runtime_result_retains_alias(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    out, durable = tmp_path / "out", tmp_path / "physical"
    result = ap.execute_plan(plan([append()]), raw, out, durable_output_dir=durable)
    assert result["status"] == "assembled", result
    assert Path(result["outputs"][0]["path"]).is_file()
    saved = json.loads((out / "assembly-manifest.json").read_text())
    assert saved["outputs"][0]["path"].startswith(str(durable))
    assert saved["datasets_dir"] == str(durable / "datasets")


def test_extended_missing_values_are_blocked_instead_of_lost(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "x": [1, "a"]}, missing_user_values={"x": ["a"]})
    write(raw, "b.dta", {"id": [3], "x": [1]})
    result = ap.preview_plan(plan([append()]), raw)
    assert result["status"] == "blocked"
    assert "extended missing" in messages(result)


def test_readback_detects_string_identity_loss(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": ["01"]})
    write(raw, "b.dta", {"id": ["02"]})
    original = ap.pyreadstat.write_dta
    def corrupt(frame, path, **kwargs):
        changed = frame.copy()
        changed["id"] = changed.id.str.lstrip("0")
        return original(changed, path, **kwargs)
    monkeypatch.setattr(ap.pyreadstat, "write_dta", corrupt)
    result = ap.execute_plan(plan([append()]), raw, tmp_path / "out")
    assert result["status"] == "failed"
    assert "changed values" in messages(result)
    assert not list((tmp_path / "out").rglob("*.dta"))


def test_unexpected_reader_error_cannot_echo_respondent_values(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    def fail(path):
        raise ValueError("PRIVATE_RESPONDENT_VALUE")
    monkeypatch.setattr(ap._PROFILES, "read_dta", fail)
    preview = ap.preview_plan(plan([append()]), raw)
    executed = ap.execute_plan(plan([append()]), raw, tmp_path / "out")
    assert preview["status"] == executed["status"] == "failed"
    assert "PRIVATE_RESPONDENT_VALUE" not in json.dumps([preview, executed])
    assert "PRIVATE_RESPONDENT_VALUE" not in (tmp_path / "out" / "assembly-manifest.json").read_text()


def test_changed_raw_source_prevents_publication(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    actual_write = ap._write_dataset
    def changed(table, path):
        actual_write(table, path)
        write(raw, "b.dta", {"id": [3]})
    monkeypatch.setattr(ap, "_write_dataset", changed)
    result = ap.execute_plan(plan([append()]), raw, tmp_path / "out")
    assert result["status"] == "failed"
    assert "sources changed" in messages(result)
    assert not list((tmp_path / "out").rglob("*.dta"))


def test_changed_source_since_preview_blocks_and_retires_prior_assembly(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = plan([append()])
    preview = ap.preview_plan(p, raw)
    first = ap.execute_plan(p, raw, out, expected_source_fingerprints=preview["source_fingerprints"])
    assert first["status"] == "assembled", first
    generated = Path(first["outputs"][0]["path"])
    # This is still a valid disjoint append, but its evidence is no longer the
    # source snapshot the planner saw and submitted.
    write(raw, "b.dta", {"id": [3, 4]})
    result = ap.execute_plan(p, raw, out, expected_source_fingerprints=preview["source_fingerprints"])
    assert result["status"] == "blocked", result
    assert "since the approved preview" in messages(result)
    assert result["outputs"] == []
    assert not generated.exists()
    assert json.loads((out / "assembly-manifest.json").read_text())["status"] == "blocked"


@pytest.mark.parametrize("invalid", ["missing_file", "extra_file", "wrong_size", "empty"])
def test_preview_fingerprints_require_exact_full_inventory(tmp_path, invalid):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = plan([append()])
    expected = deepcopy(ap.preview_plan(p, raw)["source_fingerprints"])
    if invalid == "missing_file":
        expected.pop("b.dta")
    elif invalid == "extra_file":
        expected["extra.dta"] = expected["a.dta"]
    elif invalid == "wrong_size":
        expected["a.dta"]["size"] += 1
    else:
        expected.clear()
    result = ap.execute_plan(p, raw, tmp_path / "out", expected_source_fingerprints=expected)
    assert result["status"] == "blocked", result
    assert not list((tmp_path / "out").rglob("*.dta"))


def test_zero_match_merge_blocks_publication(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1], "age": [20]})
    write(raw, "b.dta", {"id": [2], "sex": [1]})
    result = ap.execute_plan(plan([merge()]), raw, tmp_path / "out")
    assert result["status"] == "blocked", result
    assert "zero matched rows (1 left-only, 1 right-only)" in messages(result)
    assert not list((tmp_path / "out").rglob("*.dta"))


def test_partial_match_preserves_all_rows_and_explicitly_requires_review(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "b.dta", {"id": [2, 3], "sex": [1, 2]})
    result = ap.execute_plan(plan([merge()]), raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    assert result["outputs"][0]["rows"] == 3
    assert any(i["severity"] == "review" and "1 matched, 1 left-only and 1 right-only" in i["message"]
               for i in result["issues"])


def test_modified_prior_output_is_preserved_and_blocks_replacement(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    out = tmp_path / "out"
    initial = ap.execute_plan(plan([append()]), raw, out)
    generated = Path(initial["outputs"][0]["path"])
    generated.write_bytes(b"user edited output")
    failed = ap.execute_plan(plan([append()]), raw, out)
    assert failed["status"] == "failed"
    assert generated.read_bytes() == b"user edited output"
    assert json.loads((out / "assembly-manifest.json").read_text())["status"] == "failed"


def test_unknown_context_remains_relevant_but_blocks_complete_publication(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = plan([append()])
    p["files"][1]["period"] = "unknown"
    result = ap.preview_plan(p, raw)
    assert result["status"] == "blocked"
    assert "remains relevant" in messages(result)
    assert p["files"][1]["disposition"] == "include"


def test_append_cannot_mix_household_and_person_grains():
    p = plan([append()], [file("a.dta"), file("b.dta", observation_unit="household")])
    with pytest.raises(ValueError, match="observation units differ"):
        ap.validate_plan(p, ["a.dta", "b.dta"])


def test_malformed_values_always_raise_valueerror():
    p = plan([append()])
    p["outputs"] = [{}]
    with pytest.raises(ValueError):
        ap.validate_plan(p, ["a.dta", "b.dta"])


@pytest.mark.parametrize("rows,columns", [(ap.MAX_ROWS + 1, 1), (ap.MAX_ROWS, ap.MAX_CELLS // ap.MAX_ROWS + 1)])
def test_oversized_metadata_preflight_never_loads_source_values(tmp_path, monkeypatch, rows, columns):
    metadata_calls, full_calls = [], []
    def metadata(path, **kwargs):
        metadata_calls.append(kwargs)
        return None, SimpleNamespace(number_rows=rows, column_names=[f"v{i}" for i in range(columns)])
    def full(path):
        full_calls.append(path)
        raise AssertionError("oversized source values must not be loaded")
    monkeypatch.setattr(ap.pyreadstat, "read_dta", metadata)
    monkeypatch.setattr(ap._PROFILES, "read_dta", full)
    with pytest.raises(ap.PlanError, match="before loading"):
        ap._read(tmp_path / "large.dta")
    assert metadata_calls == [{"metadataonly": True, "disable_datetime_conversion": True}]
    assert full_calls == []


# V2 specifies the final grain and respondent universe independently of the DAG.
def v2(groups, files, output, *, person_key=None, time_key=None, populations=None):
    files = [{**row, "role": row.get("role", "population")} for row in files]
    time_key = time_key or []
    person_key = person_key or ["id"]
    for group in groups:
        if group["operation"] == "merge":
            group.setdefault("unmatched_policy", "all")
            group.setdefault("unmatched_reason", "Retain all respondent records")
    return {"schema_version": 2, "files": files, "groups": groups, "outputs": [output],
            "coverage_checks": [], "issues": [], "output_specs": [{"output": output,
            "unit": "person_period" if time_key else "person", "person_key": person_key,
            "time_key": time_key, "population": populations or [
                {"file": row["file"], "key": person_key + time_key,
                 "output_key": person_key + time_key, "constants": {}}
                for row in files if row["role"] == "population"],
            "weight_columns": [], "design_columns": [], "evidence": "complete survey roster"}]}


def reshape_group(**kwargs):
    return {"id": "persons", "label": "All activities per person", "operation": "reshape",
            "inputs": ["a.dta"], "observation_unit": "person", "evidence": "Activity serial within person",
            "id_keys": ["id"], "activity_key": ["activity"], "values": ["hours"], **kwargs}


def test_v2_reshape_preserves_activity_values_labels_and_person_identity(tmp_path):
    raw = tmp_path / "raw"
    original = write(raw, "a.dta", {"id": ["02", "01", "01"], "activity": [2, 2, 1],
                                      "hours": [12, 9, 40], "sex": [2, 1, 1]},
                     column_labels={"hours": "Weekly hours"}, variable_value_labels={"activity": {1: "Main", 2: "Other"}})
    before = original.read_bytes()
    p = v2([reshape_group()], [file("a.dta", observation_unit="activity")], "persons")
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    frame, metadata = pyreadstat.read_dta(result["outputs"][0]["path"])
    frame = frame.set_index("id")
    assert len(frame) == 2
    assert frame.loc["01", ["hours_a001", "hours_a002"]].tolist() == [40, 9]
    assert frame.loc["02", "hours_a002"] == 12
    assert pd.isna(frame.loc["02", "hours_a001"])
    assert frame.loc["01", ["activity_a001", "activity_a002"]].tolist() == [1, 2]
    assert metadata.column_names_to_labels["hours_a001"] == "Weekly hours"
    assert metadata.variable_value_labels["activity_a002"] == {1: "Main", 2: "Other"}
    assert frame.gld_src001.tolist() == [1, 1]
    assert result["groups"][0]["slot_count"] == 2
    assert result["groups"][0]["preserved_cells"] == 6
    assert result["outputs"][0]["lineage"]["hours_a002"][0]["reshape_slot"] == 2
    assert result["population_reconciliation"][0]["missing"] == 0
    assert original.read_bytes() == before


def test_v2_rotation_panel_reshape_is_unique_per_person_period(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 1, 1], "month": [1, 1, 2], "activity": [1, 2, 1], "hours": [10, 20, 30]})
    p = v2([reshape_group(id_keys=["id", "month"], observation_unit="person_period")],
           [file("a.dta", observation_unit="activity")], "persons", time_key=["month"])
    result = ap.preview_plan(p, raw)
    assert result["status"] == "ready", result
    assert result["outputs"][0]["row_key"] == ["id", "month"]
    assert result["outputs"][0]["rows"] == 2
    p["output_specs"][0].update(unit="person", time_key=[])
    p["output_specs"][0]["population"][0].update(key=["id"], output_key=["id"])
    assert "not unique" in messages(ap.preview_plan(p, raw))


@pytest.mark.parametrize("values,reason", [
    ({"id": [1, 1], "activity": [1, 1], "hours": [3, 4]}, "not unique"),
    ({"id": [1, 1], "activity": [1, None], "hours": [3, 4]}, "missing"),
    ({"id": [1, 1], "activity": [1, 2], "hours": [3, 4], "other": [5, 6]}, "non-reshaped columns vary"),
    ({"id": [1], "activity": [1], "hours": [3], "hours_a001": [7]}, "colliding"),
])
def test_v2_reshape_blocks_lossy_or_ambiguous_inputs(tmp_path, values, reason):
    raw = tmp_path / "raw"
    write(raw, "a.dta", values)
    p = v2([reshape_group()], [file("a.dta", observation_unit="activity")], "persons")
    result = ap.preview_plan(p, raw)
    assert result["status"] == "blocked", result
    assert reason in messages(result)


def test_reshape_shortens_long_names_without_colliding():
    one = ap.reshape_name("very_long_variable_name_12345678", 1)
    two = ap.reshape_name("very_long_variable_name_12345670", 1)
    assert len(one) == 32
    assert len(two) == 32
    assert one != two
    assert one.endswith("_a001")
    assert ap.reshape_name("hours", 1000) == "hours_a1000"


def test_v2_append_preserves_employed_and_nonemployed_provenance(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": ["01", "02"], "employed": [1, 1], "weight": [2, 3]})
    write(raw, "b.dta", {"id": ["03"], "employed": [0], "weight": [4]})
    p = v2([append()], [file("a.dta"), file("b.dta")], "combined")
    p["output_specs"][0]["weight_columns"] = ["weight"]
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    data, _ = pyreadstat.read_dta(result["outputs"][0]["path"])
    assert data.employed.tolist() == [1, 1, 0]
    assert data.gld_src001.tolist() == [1, 1, 0]
    assert data.gld_src002.tolist() == [0, 0, 1]
    assert data.weight.tolist() == [2, 3, 4]
    assert "No weight adjustment" in messages(result)
    assert result["population_reconciliation"][0]["expected"] == 3


def test_v2_master_policy_excludes_reference_only_rows_and_records_reason(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "b.dta", {"id": [1, 2, 3], "region": [4, 5, 6]})
    p = v2([merge(unmatched_policy="master", unmatched_reason="Reference includes out-of-scope records")],
           [file("a.dta"), file("b.dta", role="reference")], "joined")
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    assert result["outputs"][0]["rows"] == 2
    assert result["groups"][0]["excluded_right_only"] == 1
    assert result["groups"][0]["unmatched_reason"] == "Reference includes out-of-scope records"
    p["files"][1]["role"] = "population"
    p["output_specs"][0]["population"].append({"file": "b.dta", "key": ["id"], "output_key": ["id"], "constants": {}})
    blocked = ap.preview_plan(p, raw)
    assert blocked["status"] == "blocked"
    assert blocked["population_reconciliation"][0]["missing"] == 1


def test_v2_outer_merge_cannot_add_people_outside_declared_population(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [1, 2], "x": [4, 5]})
    p = v2([merge()], [file("a.dta"), file("b.dta", role="module")], "joined")
    result = ap.preview_plan(p, raw)
    assert result["status"] == "blocked", result
    assert result["population_reconciliation"][0]["extra"] == 1


def test_v2_population_constants_disambiguate_reused_monthly_identifiers(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "b.dta", {"id": [1]})
    p = v2([append(tags={"month": {"a.dta": "January", "b.dta": "February"}}, row_key=["id", "month"])],
           [file("a.dta"), file("b.dta")], "combined", time_key=["month"], populations=[
               {"file": name, "key": ["id"], "output_key": ["id"], "constants": {"month": month}}
               for name, month in [("a.dta", "January"), ("b.dta", "February")]])
    result = ap.preview_plan(p, raw)
    assert result["status"] == "ready", result
    assert result["population_reconciliation"][0]["matched"] == 2


def test_v2_identity_and_scope_fields_cannot_be_omitted(tmp_path):
    p = v2([], [file("a.dta")], "a.dta")
    del p["output_specs"]
    with pytest.raises(ValueError, match="required"):
        ap.validate_plan(p, ["a.dta"])
    p = v2([], [file("a.dta"), file("b.dta", disposition="exclude", exclusion_reason="duplicate", duplicate_of="a.dta")], "a.dta")
    p["output_specs"][0]["population"].pop()
    with pytest.raises(ValueError, match="all population files"):
        ap.validate_plan(p, ["a.dta", "b.dta"])


def test_v2_reserved_provenance_collision_blocks(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1], "gld_src001": [99]})
    result = ap.preview_plan(v2([], [file("a.dta")], "a.dta"), raw)
    assert result["status"] == "blocked"
    assert "reserved row-provenance" in messages(result)


def test_v2_provenance_numbering_includes_excluded_inventory(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1]})
    write(raw, "aa.dta", {"lookup": [1]})
    write(raw, "b.dta", {"id": [2]})
    p = v2([append()], [file("a.dta"), file("aa.dta", role="reference", disposition="exclude", exclusion_reason="reference"), file("b.dta")], "combined")
    result = ap.preview_plan(p, raw)
    assert result["status"] == "ready", result
    assert result["row_provenance"] == {"gld_src001": "a.dta", "gld_src003": "b.dta"}


def test_legal_stata_import_names_and_formats_survive_publication(tmp_path):
    from pandas.io.stata import StataWriterUTF8
    raw = tmp_path / "raw"
    raw.mkdir()
    values = pd.DataFrame({"_id": ["001", "01"], "_v1": [1., 2.], "date": [100., 101.], "code": [1., 9.]})
    writer = StataWriterUTF8(raw / "a.dta", values, write_index=False, version=118,
                            variable_labels={"_v1": "Imported field", "code": "Zero-padded category"},
                            value_labels={"_v1": {1: "Yes", 2: "No"}})
    writer.fmtlist = ["%3s", "%8.0g", "%td", "%03.0f"]
    writer.write_file()
    p = v2([], [file("a.dta")], "a.dta", person_key=["_id"])
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    frame, meta = pyreadstat.read_dta(result["outputs"][0]["path"], disable_datetime_conversion=True)
    assert frame._id.tolist() == ["001", "01"]
    assert frame._v1.tolist() == [1., 2.]
    assert meta.variable_value_labels["_v1"] == {1: "Yes", 2: "No"}
    assert meta.original_variable_types["date"] == "%td"
    assert meta.original_variable_types["code"] == "%03.0f"


def test_v2_combined_file_shortcut_is_rechecked_against_full_component(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "b.dta", {"id": [1, 2, 3], "age": [20, 30, 40], "employed": [0, 1, 0]})
    p = v2([], [file("a.dta", disposition="exclude", exclusion_reason="covered_by_combined",
                     covered_by="b.dta", coverage_check="component_check"), file("b.dta")], "b.dta")
    p["coverage_checks"] = [{"id": "component_check", "component": "a.dta", "combined": "b.dta",
        "component_key": ["id"], "combined_key": ["id"], "columns": {"age": "age"},
        "not_required": [], "evidence": "combined release carries full component"}]
    preview = ap.preview_plan(p, raw)
    assert preview["status"] == "ready", preview
    assert preview["coverage_checks"][0]["status"] == "covered"
    assert preview["row_provenance"] == {"gld_src002": "b.dta"}
    assert preview["population_reconciliation"][0]["expected"] == 3
    write(raw, "b.dta", {"id": [1, 2, 3], "age": [20, 99, 40], "employed": [0, 1, 0]})
    blocked = ap.execute_plan(p, raw, tmp_path / "out")
    assert blocked["status"] == "blocked", blocked
    assert blocked["coverage_checks"][0]["columns"][1]["mismatched_values"] == 1
    assert not list((tmp_path / "out").rglob("*.dta"))


def test_v2_coverage_exclusion_cannot_borrow_another_components_proof():
    p = v2([], [file("a.dta", disposition="exclude", exclusion_reason="covered_by_combined",
                     covered_by="b.dta", coverage_check="component_check"), file("b.dta")], "b.dta")
    p["coverage_checks"] = [{"id": "component_check", "component": "b.dta", "combined": "a.dta",
        "component_key": ["id"], "combined_key": ["id"], "columns": {},
        "not_required": [], "evidence": "wrong direction"}]
    with pytest.raises(ValueError, match="exact excluded component"):
        ap.validate_plan(p, ["a.dta", "b.dta"])


def test_v2_reshape_composite_activity_key_preserves_code_strings_without_disclosure(tmp_path):
    raw = tmp_path / "raw"
    secret = "ACTIVITY-SENTINEL-987654321"
    write(raw, "a.dta", {"id": [1, 1], "activity": [secret, secret], "day": [1, 2], "hours": [3, 4]})
    p = v2([reshape_group(activity_key=["activity", "day"])],
           [file("a.dta", observation_unit="activity")], "persons")
    preview = ap.preview_plan(p, raw)
    assert preview["status"] == "ready", preview
    assert secret not in json.dumps(preview)
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    frame, _ = pyreadstat.read_dta(result["outputs"][0]["path"])
    assert frame.activity_a001.tolist() == [secret]
    assert frame.activity_a002.tolist() == [secret]
    assert frame.day_a001.tolist() == [1]
    assert frame.day_a002.tolist() == [2]


def test_v2_merge_with_disjoint_sources_keeps_record_provenance(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "b.dta", {"id": [2, 3], "region": [5, 6]})
    p = v2([merge()], [file("a.dta"), file("b.dta")], "joined")
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    frame, _ = pyreadstat.read_dta(result["outputs"][0]["path"])
    frame = frame.sort_values("id")
    assert frame.gld_src001.tolist() == [1, 1, 0]
    assert frame.gld_src002.tolist() == [0, 1, 1]


def test_v1_provenance_like_raw_column_is_never_reinterpreted(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1], "gld_src001": [9]})
    write(raw, "b.dta", {"id": [1], "gld_src001": [4]})
    result = ap.preview_plan(plan([merge()]), raw)
    assert result["status"] == "blocked"
    assert "conflict" in messages(result)


def test_v2_population_cannot_be_excluded_by_declaring_it_unneeded():
    p = v2([], [file("a.dta"), file("b.dta", disposition="exclude", exclusion_reason="not_needed")], "a.dta")
    with pytest.raises(ValueError, match="verified duplicate or combined-file coverage"):
        ap.validate_plan(p, ["a.dta", "b.dta"])


def test_v2_duplicate_population_exclusion_proves_full_bytes(tmp_path):
    raw = tmp_path / "raw"
    first = write(raw, "a.dta", {"id": [1], "age": [20]})
    (raw / "b.dta").write_bytes(first.read_bytes())
    p = v2([], [file("a.dta"), file("b.dta", disposition="exclude", exclusion_reason="duplicate", duplicate_of="a.dta")], "a.dta")
    assert ap.preview_plan(p, raw)["status"] == "ready"
    write(raw, "b.dta", {"id": [1], "age": [30]})
    blocked = ap.preview_plan(p, raw)
    assert blocked["status"] == "blocked"
    assert "full-byte equality" in messages(blocked)


def test_distinct_population_reused_person_ids_cannot_be_merged(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "male_answers": [5, 6]})
    write(raw, "b.dta", {"id": [1, 2], "female_answers": [7, 8]})
    p = v2([merge()], [file("a.dta", population="men"), file("b.dta", population="women")], "joined")
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "blocked", result
    assert "share 2 final identities" in messages(result)
    assert "namespace" in messages(result)
    assert not list((tmp_path / "out").rglob("*.dta"))


def test_distinct_population_append_requires_person_namespace(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "male_answers": [5, 6]})
    write(raw, "b.dta", {"id": [1, 2], "female_answers": [7, 8]})
    p = v2([append(row_key=["sample", "id"], tags={"sample": {"a.dta": "men", "b.dta": "women"}})],
        [file("a.dta", population="men"), file("b.dta", population="women")], "combined",
        person_key=["sample", "id"], populations=[
            {"file": name, "key": ["id"], "output_key": ["id"], "constants": {"sample": sample}}
            for name, sample in [("a.dta", "men"), ("b.dta", "women")]])
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    assert result["outputs"][0]["rows"] == 4
    assert result["population_reconciliation"][0]["expected"] == 4


def test_same_population_modules_can_share_person_identity(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "b.dta", {"id": [1, 2], "employed": [0, 1]})
    p = v2([merge()], [file("a.dta", population="Survey  respondents"), file("b.dta", population="survey respondents")], "joined")
    assert ap.preview_plan(p, raw)["status"] == "ready"
    p["files"][1]["period"] = "2021"
    result = ap.preview_plan(p, raw)
    assert result["status"] == "blocked"
    assert "different populations or periods" in messages(result)


def test_direct_combined_coverage_preserves_component_metadata_lineage(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]})
    write(raw, "b.dta", {"id": [1, 2, 3], "age": [20, 30, 40], "sex": [2, 2, 1]})
    p = v2([], [file("a.dta", population="women", disposition="exclude", exclusion_reason="covered_by_combined",
                     covered_by="b.dta", coverage_check="women_check"), file("b.dta", population="all people")], "b.dta")
    p["coverage_checks"] = [{"id": "women_check", "component": "a.dta", "combined": "b.dta",
        "component_key": ["id"], "combined_key": ["id"], "columns": {"age": "age"}, "not_required": [], "evidence": "women in combined sample"}]
    result = ap.preview_plan(p, raw)
    assert result["status"] == "ready", result
    output = result["outputs"][0]
    assert output["sources"] == ["b.dta"]
    assert output["metadata_sources"] == ["a.dta"]
    assert output["row_provenance"] == {"gld_src002": "b.dta"}
    assert {entry["dataset"] for entry in output["lineage"]["age"]} == {"a.dta", "b.dta"}
    assert {entry["dataset"] for entry in output["lineage"]["id"]} == {"a.dta", "b.dta"}
    assert {entry["dataset"] for entry in output["lineage"]["sex"]} == {"b.dta"}


def test_shared_combined_file_cannot_excuse_collapsed_distinct_populations(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 2], "male_answers": [5, 6]})
    write(raw, "b.dta", {"id": [1, 2], "female_answers": [7, 8]})
    write(raw, "c.dta", {"id": [1, 2], "male_answers": [5, 6], "female_answers": [7, 8]})
    p = v2([], [file("a.dta", population="men", disposition="exclude", exclusion_reason="covered_by_combined", covered_by="c.dta", coverage_check="men_check"),
        file("b.dta", population="women", disposition="exclude", exclusion_reason="covered_by_combined", covered_by="c.dta", coverage_check="women_check"),
        file("c.dta", population="all people")], "c.dta")
    p["coverage_checks"] = [{"id": key, "component": component, "combined": "c.dta", "component_key": ["id"], "combined_key": ["id"],
        "columns": {column: column}, "not_required": [], "evidence": "all source cells match"}
        for key, component, column in [("men_check", "a.dta", "male_answers"), ("women_check", "b.dta", "female_answers")]]
    result = ap.preview_plan(p, raw)
    assert all(check["status"] == "covered" for check in result["coverage_checks"])
    assert result["status"] == "blocked", result
    assert "a.dta and b.dta" in messages(result)
    assert "share 2 final identities" in messages(result)


def test_verified_component_lineage_survives_reshape(tmp_path):
    raw = tmp_path / "raw"
    write(raw, "a.dta", {"id": [1, 1], "activity": [1, 2], "hours": [10, 20]})
    write(raw, "b.dta", {"id": [1, 1, 2], "activity": [1, 2, 1], "hours": [10, 20, 30], "age": [40, 40, 50]})
    p = v2([reshape_group(inputs=["b.dta"])], [file("a.dta", observation_unit="activity", disposition="exclude",
        exclusion_reason="covered_by_combined", covered_by="b.dta", coverage_check="activity_check"), file("b.dta", observation_unit="activity")], "persons")
    p["coverage_checks"] = [{"id": "activity_check", "component": "a.dta", "combined": "b.dta",
        "component_key": ["id", "activity"], "combined_key": ["id", "activity"], "columns": {"hours": "hours"},
        "not_required": [], "evidence": "complete activity module"}]
    result = ap.preview_plan(p, raw)
    assert result["status"] == "ready", result
    lineage = result["outputs"][0]["lineage"]["hours_a002"]
    assert {entry["dataset"] for entry in lineage} == {"a.dta", "b.dta"}
    assert all(entry["reshape_slot"] == 2 for entry in lineage)


def test_verified_byte_duplicate_preserves_metadata_alias_without_physical_flag(tmp_path):
    raw = tmp_path / "raw"
    original = write(raw, "a.dta", {"id": [1, 2], "age": [20, 30]}, column_labels={"age": "Age"})
    (raw / "b.dta").write_bytes(original.read_bytes())
    p = v2([], [file("a.dta"), file("b.dta", disposition="exclude", exclusion_reason="duplicate", duplicate_of="a.dta")], "a.dta")
    result = ap.execute_plan(p, raw, tmp_path / "out")
    assert result["status"] == "assembled", result
    output = result["outputs"][0]
    assert output["sources"] == ["a.dta"]
    assert output["metadata_sources"] == ["b.dta"]
    assert output["row_provenance"] == {"gld_src001": "a.dta"}
    assert {origin["dataset"] for origin in output["lineage"]["age"]} == {"a.dta", "b.dta"}
    assert {origin["dataset"] for origin in output["lineage"]["id"]} == {"a.dta", "b.dta"}
    assert result["source_fingerprints"]["a.dta"] == result["source_fingerprints"]["b.dta"]
    write(raw, "b.dta", {"id": [1, 2], "age": [20, 99]})
    changed = ap.preview_plan(p, raw)
    assert changed["status"] == "blocked"
    assert changed["outputs"] == []
    assert "full-byte equality" in messages(changed)

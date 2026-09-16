"""Small observed key graphs exercise state across successive assembly joins."""
from pathlib import Path
import json
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dataset_relationships as rel


def record(folder, name, frame):
    path = folder / name
    frame.to_stata(path, write_index=False, version=118)
    keys = {name: rel._key_profile(frame[name]) for name in frame}
    return {"name": name, "path": str(path), "size": path.stat().st_size,
            "rows": len(frame), "columns": list(frame), "key_meta": keys,
            "dtypes": {c: str(frame[c].dtype) for c in frame},
            "link_vars": {c: meta["values"] for c, meta in keys.items()}, "group_vars": {}}


def edge(a, b, left, right):
    link, reason = rel._measured_tuple_link(a, b, [left], [right], "interpretation")
    assert link is not None, reason
    return link


def assemble(tmp_path, records, links, *, appends=None):
    result = {"datasets": [{"name": r["name"], "verdict": "CONSIDER"} for r in records],
              "_records": records, "merge_sets": [{"set": "A", "members": [r["name"] for r in records],
                                                    "links": links}],
              "links": links, "issues": [], "appends": appends or []}
    path = rel.write_assembly_do(result, tmp_path, tmp_path, profile="verify")
    return result, path.read_text()


def alias_fixture(tmp_path):
    activity = record(tmp_path, "activity.dta", pd.DataFrame({
        "Key_prsn_slno": ["01", "01", "02", "02", "03", "03"], "activity_id": range(1, 7)}))
    person = record(tmp_path, "person.dta", pd.DataFrame({"Key_prsn": [1, 2, 3], "age": [20, 30, 40]}))
    status = record(tmp_path, "status.dta", pd.DataFrame({"key_Prsn": ["01", "02", "03"]}))
    second_activity = record(tmp_path, "second_activity.dta", pd.DataFrame({"PERSON": ["01", "01", "02", "02"]}))
    links = [edge(activity, person, "Key_prsn_slno", "Key_prsn"),
             edge(person, status, "Key_prsn", "key_Prsn"),
             edge(person, second_activity, "Key_prsn", "PERSON")]
    return [activity, person, status, second_activity], links


def test_transitive_aliases_share_one_name_for_every_operation(tmp_path):
    records, links = alias_fixture(tmp_path)
    result, code = assemble(tmp_path, records, links)
    assert "rename Key_prsn Key_prsn_slno" in code
    assert "rename key_Prsn Key_prsn_slno" in code
    assert "destring Key_prsn, replace" not in code
    assert "destring key_Prsn, replace" not in code
    assert "destring Key_prsn_slno, replace" in code
    merges = [line for line in code.splitlines() if line.startswith("merge ")]
    assert len(merges) == 2
    assert all(line.startswith("merge m:1 Key_prsn_slno ") for line in merges)
    assert any(entry.get("dataset") == "second_activity.dta" for entry in result["assembly_skipped"])


def test_case_only_single_key_link_records_actual_rename(tmp_path):
    a = record(tmp_path, "a.dta", pd.DataFrame({"Key": [1, 2, 3]}))
    b = record(tmp_path, "b.dta", pd.DataFrame({"key": [1, 2, 3]}))
    link, _ = rel._pair_link(a, b)
    assert link["rename"] == {"in": "a.dta", "from": "Key", "to": "key"}
    _, code = assemble(tmp_path, [a, b], [link])
    assert "rename key Key" in code
    assert "merge 1:1 Key using" in code


def test_row_expansion_cannot_borrow_original_pair_uniqueness(tmp_path):
    a = record(tmp_path, "a.dta", pd.DataFrame({"pid": [1, 2, 3, 4, 5, 6]}))
    b = record(tmp_path, "b.dta", pd.DataFrame({"pid": [1, 1, 2, 2]}))
    c = record(tmp_path, "c.dta", pd.DataFrame({"pid": [1, 1]}))
    result, code = assemble(tmp_path, [a, b, c], [edge(a, b, "pid", "pid"), edge(a, c, "pid", "pid")])
    assert code.count("merge 1:m pid using") == 1
    assert code.count('display "VERIFY set=') == 1
    assert any(e.get("dataset") == "c.dta" and "current-frame" in e["reason"] for e in result["assembly_skipped"])
    assert "m:m" in " ".join(result["issues"])


def test_outer_join_does_not_preserve_other_unique_keys(tmp_path):
    a = record(tmp_path, "a.dta", pd.DataFrame({"pid": [1, 2, 3, 4, 5, 6], "other": [11, 12, 13, 14, 15, 16]}))
    b = record(tmp_path, "b.dta", pd.DataFrame({"pid": [1, 2, 10, 11]}))
    c = record(tmp_path, "c.dta", pd.DataFrame({"other": [11, 11, 12]}))
    result, code = assemble(tmp_path, [a, b, c], [edge(a, b, "pid", "pid"), edge(a, c, "other", "other")])
    assert "merge 1:1 pid using" in code
    assert "merge 1:m other using" not in code
    assert any(e.get("dataset") == "c.dta" for e in result["assembly_skipped"])


def test_collision_omits_join_without_overwriting_existing_column(tmp_path):
    a = record(tmp_path, "a.dta", pd.DataFrame({"id": [1, 2, 3, 4]}))
    b = record(tmp_path, "b.dta", pd.DataFrame({"pid": [1, 2, 3], "id": [20, 30, 40]}))
    link = {"a": "a.dta", "b": "b.dta", "on": "id", "rename": {"in": "b.dta", "from": "pid", "to": "id"},
            "one_side": "both", "cardinality": "1:1", "overlap": 1., "sizes": [4, 3]}
    result, code = assemble(tmp_path, [a, b], [link])
    assert "rename pid id" not in code and not any(line.startswith("merge ") for line in code.splitlines())
    assert any(e["kind"] == "key_alignment" and "overwrite" in e["reason"] for e in result["assembly_skipped"])


def test_incomplete_merge_set_is_not_automatically_appended(tmp_path):
    records, links = alias_fixture(tmp_path)
    result, code = assemble(tmp_path, records, links, appends=[{"sets": ["A", "B"]}])
    assert not any(line.startswith("append ") for line in code.splitlines())
    assert any(entry["kind"] == "append" for entry in result["assembly_skipped"])


def test_transitive_numeric_alignment_does_not_collapse_another_files_codes(tmp_path):
    a = record(tmp_path, "a.dta", pd.DataFrame({"pid": [1, 2, 3]}))
    b = record(tmp_path, "b.dta", pd.DataFrame({"pid": ["01", "1", "2"]}))
    c = record(tmp_path, "c.dta", pd.DataFrame({"pid": ["001", "002", "003"]}))
    result, code = assemble(tmp_path, [a, b, c], [edge(a, b, "pid", "pid"), edge(a, c, "pid", "pid")])
    assert not any(line.startswith(("merge ", "destring ")) for line in code.splitlines())
    assert any("normalization is unsafe" in entry["reason"] for entry in result["assembly_skipped"])


def test_distinct_keys_cannot_share_a_name_in_the_assembled_frame(tmp_path):
    a = record(tmp_path, "a.dta", pd.DataFrame({"id": [1, 2, 3, 4, 5, 6]}))
    b = record(tmp_path, "b.dta", pd.DataFrame({"bid": [1, 2, 3], "hh": [10, 20, 30]}))
    c = record(tmp_path, "c.dta", pd.DataFrame({"id": [11, 12, 13, 14, 15]}))
    d = record(tmp_path, "d.dta", pd.DataFrame({"did": [11, 12], "hh": [10, 20]}))
    result, code = assemble(tmp_path, [a, b, c, d], [edge(a, b, "id", "bid"),
        edge(b, d, "hh", "hh"), edge(c, d, "id", "did")])
    assert not any(line.startswith("merge ") for line in code.splitlines())
    assert any("different measured key identities would share id" in entry["reason"] for entry in result["assembly_skipped"])


def test_cli_persists_omissions_added_by_the_emitter(tmp_path, monkeypatch):
    records, links = alias_fixture(tmp_path)
    result = {"datasets": [{"name": r["name"], "verdict": "CONSIDER", "rows": r["rows"],
                            "gld_shaped": 1, "variables": len(r["columns"]), "why": "fixture"} for r in records],
              "_records": records, "merge_sets": [{"set": "A", "members": [r["name"] for r in records], "links": links}],
              "links": links, "issues": [], "appends": [], "searched_candidates": []}
    import survey_paths
    monkeypatch.setattr(survey_paths, "find_stata_dir", lambda survey: tmp_path)
    monkeypatch.setattr(rel, "analyze", lambda *args, **kwargs: result)
    monkeypatch.setattr(rel, "terminal_report", lambda result: None)
    output = tmp_path / "reports"
    assert rel.main([str(tmp_path), "--out", str(output)]) == 0
    saved = json.loads((output / "dataset_relationships.json").read_text())
    assert len(saved["assembly_skipped"]) == 1  # both twins must not duplicate it
    assert saved["assembly_skipped"][0]["dataset"] == "second_activity.dta"
    assert "## Assembly omissions" in (output / "dataset_relationships.md").read_text()

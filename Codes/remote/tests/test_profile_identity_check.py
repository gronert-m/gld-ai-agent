"""Only a selected column and saved category identities leave the diagnostic."""
from __future__ import annotations

import csv
from functools import wraps
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from unittest import mock

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import profile_identity_check as check
import request_run
import watch_and_run as watcher

DATASET = "Block53-sch10-and-10dot1-Records-combined.dta"
VARIABLE = "B53_q3"


def csv_file(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def survey(tmp_path):
    root = tmp_path / "IND_1999_EUS"
    dataset = root / "IND_1999_EUS_V01_M" / "Data/Stata" / DATASET
    dataset.parent.mkdir(parents=True)
    frame = pd.DataFrame({VARIABLE: ["01", "1", "01", ""],
                          "unrelated_private": ["respondent-secret"] * 4})
    pyreadstat.write_dta(frame, str(dataset))
    # CHANGED (2026-09-25, fix4): the profile folder was
    # Work/harmonization-readiness/varprofile/output. The check now reads
    # the folder where harmonization-prep writes the profile.
    output = root / "IND_1999_EUS_V01_M_V06_A_GLD/Work/harmonization-prep/varprofile/output"
    profile = output / "csv/ind_1999_eus_raw_variable_profile_combined.csv"
    category = output / "categorical_csv/ind_1999_eus_raw_categorical_breakdown_combined.csv"
    csv_file(profile, ["source_dataset", "variable", "storage_type"],
             [dict(source_dataset=DATASET, variable=VARIABLE, storage_type="str2")])
    csv_file(category, ["source_dataset", "variable", "raw_value", "value_label", "n_obs"], [
        dict(source_dataset=DATASET, variable=VARIABLE, raw_value="01", value_label="first", n_obs="2"),
        dict(source_dataset=DATASET, variable=VARIABLE, raw_value="1", value_label="second", n_obs="1"),
    ])
    return root, dataset, profile, category


def test_actual_column_and_lexical_csv_explain_pandas_collision_without_writes(survey):
    root, dataset, profile, category = survey
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (dataset, profile, category)}
    result = check.collect(root, DATASET, VARIABLE)
    assert result["complete"] and result["read_only"]
    assert result["raw"]["storage_type"] == "str2"
    assert result["raw"]["rows"] == 4 and result["raw"]["missing"] == 1
    assert {c["raw"]["text"]: c["n_obs"] for c in result["raw"]["categories"]} == {"01": 2, "1": 1}
    evidence = result["csv_evidence"][0]
    assert evidence["storage_matches_raw"]
    assert evidence["pandas_column_dtype"] == "int64"
    collision = evidence["collision_groups"][0]
    assert collision["legacy_key"]["text"] == "1"
    assert collision["lexical_value_count"] == collision["typed_identity_count"] == 2
    assert [r["line_start"] for r in collision["rows"]] == [2, 3]
    assert collision["rows"][0]["raw_value"]["sha256"] == hashlib.sha256(b"01").hexdigest()
    text = check.render(result)
    assert "respondent-secret" not in text and "unrelated_private" not in text
    assert '"first"' not in text and '"second"' not in text  # no label payload
    assert before == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before}
    assert not list(root.rglob("*.xlsx"))


def test_the_check_reads_the_prep_profile_and_ignores_the_readiness_leftover(survey):
    """fix4, 2026-09-25: the profile lives in Work/harmonization-prep. A
    leftover under Work/harmonization-readiness is not read."""
    root, dataset, profile, category = survey
    _, pairs = check._paths(root, DATASET)
    assert [pair[0] for pair in pairs] == [profile]
    work = root / "IND_1999_EUS_V01_M_V06_A_GLD" / "Work"
    old = work / "harmonization-readiness" / "varprofile" / "output"
    old.parent.mkdir(parents=True)
    (work / "harmonization-prep" / "varprofile" / "output").rename(old)
    assert check._paths(root, DATASET)[1] == []


def test_pandas_inference_uses_whole_category_column_not_selected_subset(survey):
    root, _, _, category = survey
    with category.open("a", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerow(["other.dta", "other", "text", "", 1])
    evidence = check.collect(root, DATASET, VARIABLE)["csv_evidence"][0]
    assert evidence["pandas_column_dtype"] == "object"
    assert evidence["collision_groups"] == []
    assert [row["pandas_value"]["text"] for row in evidence["rows"]] == ["01", "1"]


def test_reader_requests_only_the_named_column_without_value_or_date_conversion(survey, monkeypatch):
    calls = []
    reader = pyreadstat.read_dta
    @wraps(reader)
    def read(path, **kwargs):
        calls.append(kwargs)
        return reader(path, **kwargs)
    monkeypatch.setattr(pyreadstat, "read_dta", read)
    assert check.collect(survey[0], DATASET, VARIABLE)["complete"]
    assert calls and any(c.get("metadataonly") for c in calls)
    assert any(not call.get("metadataonly") for call in calls)
    for call in calls:
        # read_file_in_chunks separately reads the file's row-count metadata.
        if call.get("metadataonly"):
            continue
        assert call["usecols"] == [VARIABLE]
        assert call["apply_value_formats"] is False
        assert call["disable_datetime_conversion"] is True


def test_large_raw_inventory_refuses_before_reading_values(survey, monkeypatch):
    monkeypatch.setattr(check, "MAX_RAW_ROWS", 1)
    monkeypatch.setattr(pyreadstat, "read_file_in_chunks", lambda *a, **k: pytest.fail("no data read"))
    with pytest.raises(ValueError, match="row read limit"):
        check.collect(survey[0], DATASET, VARIABLE)


def test_na_whitespace_and_multiline_lexemes_keep_exact_hashes_and_line_ranges(survey):
    root, _, _, category = survey
    csv_file(category, ["source_dataset", "variable", "raw_value", "n_obs"], [
        dict(source_dataset=DATASET, variable=VARIABLE, raw_value="NA", n_obs="1"),
        dict(source_dataset=DATASET, variable=VARIABLE, raw_value="nan", n_obs="1"),
        dict(source_dataset=DATASET, variable=VARIABLE, raw_value="a\nb", n_obs="1"),
        dict(source_dataset=DATASET, variable=VARIABLE, raw_value=" 1 ", n_obs="1"),
    ])
    evidence = check.collect(root, DATASET, VARIABLE)["csv_evidence"][0]
    assert [row["raw_value"]["text"] for row in evidence["rows"]] == ["NA", "nan", "a\nb", " 1 "]
    assert evidence["rows"][2]["line_start"] == 4 and evidence["rows"][2]["line_end"] == 5
    assert evidence["rows"][3]["line_start"] == 6
    assert evidence["collision_groups"][0]["legacy_key"]["text"] == ""


def test_numeric_identity_uses_exact_digits_and_normalizes_equivalent_numbers():
    assert check._typed_key("01.00", True) == check._typed_key("1", True)
    assert check._typed_key("9007199254740993", True) != check._typed_key("9007199254740992", True)
    long = "1" * 100
    assert check._typed_key(long, True) != check._typed_key(long[:-1] + "2", True)
    assert check._typed_key("1e999999", True).endswith("e999999")
    assert check._typed_key("01", False) != check._typed_key("1", False)


@pytest.mark.parametrize("dataset", ["../x.dta", "x/other.dta", "x\\other.dta", "C:x.dta", "x.dta:stream", "--x.dta", "CON.dta", "x\n.dta", "x.csv", "x.dta "])
def test_invalid_dataset_names_fail_before_reading(dataset, tmp_path, monkeypatch):
    monkeypatch.setattr(check, "_paths", lambda *a: pytest.fail("must not inspect"))
    with pytest.raises(ValueError, match="basename"):
        check.collect(tmp_path, dataset, VARIABLE)


@pytest.mark.parametrize("variable", ["../x", "x y", "x;exit", "`x'", "1age", "a" * 33])
def test_invalid_variable_names_fail_before_reading(variable, tmp_path, monkeypatch):
    monkeypatch.setattr(check, "_paths", lambda *a: pytest.fail("must not inspect"))
    with pytest.raises(ValueError, match="literal"):
        check.collect(tmp_path, DATASET, variable)


@pytest.mark.parametrize("target", ["dataset", "csv", "raw_folder", "work"])
def test_symlinks_are_never_followed(survey, tmp_path, target):
    import shutil
    root, dataset, profile, category = survey
    path = {"dataset": dataset, "csv": category, "raw_folder": dataset.parents[2],
            "work": profile.parents[4]}[target]
    external = tmp_path / ("external-" + target)
    path.rename(external)
    path.symlink_to(external, target_is_directory=external.is_dir())
    if target == "csv":
        result = check.collect(root, DATASET, VARIABLE)
        assert not result["complete"] and "symlinks" in result["issues"][0]
    else:
        with pytest.raises(ValueError, match="symlinks"):
            check.collect(root, DATASET, VARIABLE)


def test_duplicate_raw_versions_refuse_to_guess(survey):
    import shutil
    root, dataset, _, _ = survey
    second = root / "IND_1999_EUS_V02_M/Data/Stata" / DATASET
    second.parent.mkdir(parents=True)
    shutil.copyfile(dataset, second)
    with pytest.raises(ValueError, match="found 2"):
        check.collect(root, DATASET, VARIABLE)


def test_missing_csv_is_partial_and_never_creates_work(survey):
    root, dataset, profile, category = survey
    import shutil
    shutil.rmtree(profile.parents[5])
    result = check.collect(root, DATASET, VARIABLE)
    assert not result["complete"] and result["raw"]["rows"] == 4
    assert "No existing combined" in result["issues"][0]
    assert not (root / "Work").exists()


@pytest.mark.parametrize("limit,amount", [("MAX_CSV_ROWS", 1), ("MAX_CSV_BYTES", 1), ("MAX_DISTINCT", 1)])
def test_bounds_are_reported_without_claiming_complete(survey, monkeypatch, limit, amount):
    root, _, _, _ = survey
    monkeypatch.setattr(check, limit, amount)
    if limit == "MAX_DISTINCT":
        with pytest.raises(ValueError, match="distinct"):
            check.collect(root, DATASET, VARIABLE)
    else:
        result = check.collect(root, DATASET, VARIABLE)
        assert not result["complete"] and result["issues"]


def receipt_build(survey):
    root, _, profile, category = survey
    output = profile.parents[1]
    build_id = "test_build_1"
    new_profile = output / "builds" / build_id / "csv" / profile.name
    new_category = output / "builds" / build_id / "categorical_csv" / category.name
    for old, new in ((profile, new_profile), (category, new_category)):
        new.parent.mkdir(parents=True, exist_ok=True)
        old.rename(new)
    receipt = {"schema_version": 2, "state": "complete", "build_id": build_id,
               "artifacts": {path.relative_to(output.parent).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                             for path in (new_profile, new_category)}}
    receipt_path = output / "ind_1999_eus_raw_build.json"
    receipt_path.write_text(json.dumps(receipt))
    return receipt_path, new_profile, new_category


def test_complete_receipt_selects_and_verifies_only_fixed_staged_csv_paths(survey):
    receipt, profile, category = receipt_build(survey)
    result = check.collect(survey[0], DATASET, VARIABLE)
    assert result["complete"]
    evidence = result["csv_evidence"][0]
    assert evidence["receipt"]["path"] == str(receipt)
    assert evidence["profile_path"] == str(profile) and evidence["category_path"] == str(category)
    assert evidence["collision_group_count"] == 1


def test_staged_csv_changed_since_receipt_is_partial(survey):
    _, _, category = receipt_build(survey)
    with category.open("a") as handle:
        handle.write("\n")
    result = check.collect(survey[0], DATASET, VARIABLE)
    assert not result["complete"] and "receipt" in result["issues"][0]


@pytest.mark.parametrize("build", ["../outside", "x/y", "x\\y", "x:stream"])
def test_receipt_build_id_cannot_escape(survey, build):
    receipt, _, _ = receipt_build(survey)
    data = json.loads(receipt.read_text())
    data["build_id"] = build
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="supported complete build"):
        check.collect(survey[0], DATASET, VARIABLE)


def test_report_bound_keeps_valid_json_and_truthful_truncation(survey, monkeypatch):
    result = check.collect(survey[0], DATASET, VARIABLE)
    result["raw"]["categories"] *= 150
    monkeypatch.setattr(check, "MAX_REPORT_CHARS", 8000)
    text = check.render(result)
    assert len(text) <= 8000
    report = json.loads(text)
    assert report["details_truncated"] and report["omitted_detail_entries"]
    for entry in report["raw"]["categories"]:
        assert len(entry["raw"]["sha256"]) == 64


def test_mailbox_command_is_fixed_bounded_and_does_not_sweep_survey_artifacts(survey, tmp_path, monkeypatch):
    root = survey[0]
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(watcher, "_copy_artifacts", lambda *a, **k: pytest.fail("no sweep"))
    seen = {}
    def run(command, **kwargs):
        seen.update(command=command, **kwargs)
        return subprocess.CompletedProcess(command, 0, "read-only evidence", "")
    args = [f"--dataset={DATASET}", f"--variable={VARIABLE}"]
    status = watcher.run_request({"id": "check", "command": "profile-identity-check",
                                  "survey": str(root), "args": args}, runner=run)
    assert status["exit_code"] == 0
    assert Path(seen["command"][1]).name == "profile_identity_check.py"
    assert seen["command"][2:] == [str(root), *args]
    assert seen["timeout"] == 180 and seen["env"]["GLD_RUN_TIMEOUT_SECONDS"] == "180"
    assert "profile-identity-check" in request_run.COMMANDS


def test_mailbox_timeout_reports_the_diagnostic_budget(survey, tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output="partial evidence")
    status = watcher.run_request({"id": "timeout", "command": "profile-identity-check",
        "survey": str(survey[0]), "args": [f"--dataset={DATASET}", f"--variable={VARIABLE}"]}, runner=timeout)
    assert status["timed_out"] and status["timeout_seconds"] == 180
    assert "180s" in status["error"]


def test_profiles_only_is_allowed_for_prep_and_not_other_commands():
    assert "--profiles-only" in watcher._allowed_flags({"command": "harmonization-prep"})
    assert "--profiles-only" not in watcher._allowed_flags({"command": "harmonization-readiness"})


@pytest.mark.parametrize("args", [[], ["--dataset=x.dta"], ["--dataset=../x.dta", "--variable=x"],
    ["--dataset=x.dta", "--variable=x", "--variable=y"], ["--dataset=x.dta", "--variable=x;exit"],
    ["--dataset=x.dta", "--variable=x", "--live"], ["--dataset", "x.dta", "--variable=x"]])
def test_mailbox_rejects_missing_duplicate_or_unsafe_flags(survey, tmp_path, monkeypatch, args):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request({"id": "bad", "command": "profile-identity-check",
                                  "survey": str(survey[0]), "args": args},
                                 runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


def test_main_prints_bounded_json_and_clear_failure_without_a_traceback(survey, capsys):
    assert check.main([str(survey[0]), f"--dataset={DATASET}", f"--variable={VARIABLE}"]) == 0
    assert json.loads(capsys.readouterr().out)["complete"]
    assert check.main([str(survey[0]), "--dataset=../x.dta", f"--variable={VARIABLE}"]) == 1
    assert not json.loads(capsys.readouterr().out)["complete"]


def test_main_returns_failure_when_render_limit_requires_an_incomplete_fallback(survey, monkeypatch, capsys):
    monkeypatch.setattr(check, "MAX_REPORT_CHARS", 512)
    assert check.main([str(survey[0]), f"--dataset={DATASET}", f"--variable={VARIABLE}"]) == 1
    output = capsys.readouterr().out
    report = json.loads(output)
    assert report["complete"] is False and report["details_truncated"] is True
    assert len(output) <= 512

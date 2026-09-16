"""Use real small DTA files and a fake Stata process; never launch Stata."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import re
import sys
from unittest import mock

import pandas as pd
import pyreadstat
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ensure_stata_inputs as inputs
import name_lineage as lineage


@pytest.fixture
def files(tmp_path):
    survey = tmp_path / "GEO_2024_LFS"
    raw = survey / "GEO_2024_LFS_V01_M"
    original = raw / "Data/Original"
    stata = raw / "Data/Stata"
    original.mkdir(parents=True)
    stata.mkdir()
    (survey / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir()
    source = original / "people.csv"
    with source.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["A", "a", "bad name", "unchanged"])
        writer.writerow([1, 2, 3, 4])
    return survey, raw, source, stata


def converted(plans, source, stata, *, names=("a", "a2", "bad_name", "unchanged"), marker_names=None, rows=1, token=None, encoding="UTF-8"):
    target = stata / f"{source.stem}.dta"
    pyreadstat.write_dta(pd.DataFrame({name: [float(index)] * rows for index, name in enumerate(names)}), str(target))
    plan = plans[source]
    plan["marker"].write_text("\n".join(["GLD_NAMES_V1", token or plan["token"], "18.5", "16", encoding, *(marker_names or names)]) + "\n")
    return target


def test_generated_do_captures_actual_names_after_save_and_explicit_import_options(files):
    _, raw, source, stata = files
    plans = inputs._prepare_native_lineage([source], stata)
    dofile = inputs.write_conversion_dofile(raw, [source], plans)
    code = dofile.read_text()
    assert 'delimiter(",") varnames(1) case(lower) clear' in code
    assert 'local __gld_encoding "`r(encoding)\'"' in code
    assert 'encoding("UTF-8")' not in code  # actual importer chooses and reports it
    assert code.index("save ") < code.index("file open __gld_names")
    assert "c(stata_version)" in code and "c(version)" in code
    assert "unab __gld_vars : _all" in code and "foreach __gld_var" in code
    assert plans[source]["token"] in code
    assert "manual do-file run alone does not publish" in code


def test_native_finalizer_records_observed_names_without_generic_vn_prediction(files):
    _, _, source, stata = files
    plans = inputs._prepare_native_lineage([source], stata)
    target = converted(plans, source, stata)
    reports = inputs._finish_native_lineage(plans, stata, 0)
    assert reports[0]["status"] == "verified" and reports[0]["column_count"] == 4
    assert reports[0]["renamed_count"] == 3
    record = lineage.read_verified_lineage(target, source)
    assert record["status"] == "verified"
    assert [c["target_name"] for c in record["columns"]] == ["a", "a2", "bad_name", "unchanged"]
    assert record["importer"]["version"] == "18.5"
    assert not plans[source]["marker"].exists()


def test_legacy_importer_without_encoding_can_verify_entirely_ascii_source(files):
    _, _, source, stata = files
    plans = inputs._prepare_native_lineage([source], stata)
    target = converted(plans, source, stata, encoding="")
    assert inputs._finish_native_lineage(plans, stata, 0)[0]["status"] == "verified"
    options = lineage.read_verified_lineage(target, source)["importer"]["options"]
    assert options["encoding"] == "ASCII"
    assert options["encoding_evidence"] == "source_bytes_ascii"
    assert options["reported_encoding"] is None


def test_legacy_importer_without_encoding_does_not_guess_nonascii_source(files):
    _, _, source, stata = files
    source.write_text(source.read_text().replace("unchanged", "école"), encoding="utf-8")
    plans = inputs._prepare_native_lineage([source], stata)
    target = converted(plans, source, stata, encoding="")
    report = inputs._finish_native_lineage(plans, stata, 0)[0]
    assert report["status"] == "unverified" and "non-ASCII" in report["reason"]
    assert not lineage.sidecar_path(target).exists()


@pytest.mark.parametrize("failure", ["no_marker", "wrong_token", "columns", "observed", "rows", "source_changed", "nonzero"])
def test_missing_stale_partial_or_failed_conversion_never_publishes(files, failure):
    _, _, source, stata = files
    plans = inputs._prepare_native_lineage([source], stata)
    kwargs = {}
    if failure == "wrong_token":
        kwargs["token"] = "another-run"
    elif failure == "columns":
        kwargs["names"] = ("a", "a2")
    elif failure == "observed":
        kwargs["marker_names"] = ("a2", "a", "bad_name", "unchanged")
    elif failure == "rows":
        kwargs["rows"] = 2
    target = converted(plans, source, stata, **kwargs)
    if failure == "no_marker":
        plans[source]["marker"].unlink()
    elif failure == "source_changed":
        source.write_text(source.read_text() + "5,6,7,8\n")
    report = inputs._finish_native_lineage(plans, stata, 1 if failure == "nonzero" else 0)[0]
    assert report["status"] == "unverified" and report["reason"]
    assert not lineage.sidecar_path(target).exists()
    assert not plans[source]["marker"].exists()


def test_unavailable_source_inventory_reports_unverified_without_blocking_old_import(files):
    _, raw, _, stata = files
    source = raw / "Data/Original/legacy.xls"
    source.write_bytes(b"unsupported workbook")
    with mock.patch.dict(sys.modules, {"xlrd": None}):
        plans = inputs._prepare_native_lineage([source], stata)
    code = inputs.write_conversion_dofile(raw, [source], plans).read_text()
    assert "import excel" in code and "file open __gld_names" not in code
    report = inputs._finish_native_lineage(plans, stata, 0)[0]
    assert report["status"] == "unverified" and "xlrd" in report["reason"]


def test_main_fake_converter_reopens_real_dta_and_reports_lineage(files, tmp_path, monkeypatch):
    survey, raw, source, stata = files
    def fake_stata(command, **kwargs):
        code = Path(command[-1]).read_text()
        token = re.search(r'"GLD_NAMES_V1" _n "([a-f0-9]+)"', code)[1]
        plans = {source: {"token": token, "marker": stata / f".gld-names-{token}.txt"}}
        converted(plans, source, stata)
        return mock.Mock(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(inputs.subprocess, "run", fake_stata)
    metadata = tmp_path / "metadata"
    monkeypatch.setattr(sys, "argv", ["ensure_stata_inputs", str(survey), "--metadata-dir", str(metadata)])
    inputs.main()
    report = json.loads((metadata / "stata_input_preparation.json").read_text())
    assert report["name_lineage"][0]["status"] == "verified"
    assert lineage.read_verified_lineage(stata / "people.dta", source)["status"] == "verified"


def test_existing_dta_analysis_does_not_backfill_or_rewrite_lineage(files, tmp_path, monkeypatch):
    survey, _, source, stata = files
    target = stata / "people.dta"
    pyreadstat.write_dta(pd.DataFrame({"x": [1.0]}), str(target))
    before = target.read_bytes()
    monkeypatch.setattr(inputs.subprocess, "run", lambda *a, **k: pytest.fail("no conversion"))
    monkeypatch.setattr(sys, "argv", ["ensure_stata_inputs", str(survey), "--metadata-dir", str(tmp_path / "metadata")])
    inputs.main()
    assert target.read_bytes() == before and not lineage.sidecar_path(target).exists()

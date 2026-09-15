"""Offline reference discovery over small invented survey folders."""
from __future__ import annotations

import sys
import json
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_surveys as refs


@pytest.fixture
def country(tmp_path):
    root = tmp_path.resolve() / "Georgia"
    root.mkdir()
    return root


def survey(root, year, family="LFS", country="GEO", version="V01_M", container=True):
    base = f"{country}_{year}_{family}"
    folder = root / base if container else root
    raw = folder / f"{base}_{version}"
    raw.mkdir(parents=True)
    return folder if container else raw


def test_container_discovery_filters_and_sorts_nearest_years(country):
    active = survey(country, 2024)
    for year in (2020, 2023, 2025, 2022):
        survey(country, year)
    survey(country, 2023, country="USA")
    survey(country, 2023, family="HIES")
    survey(country, 2024, version="V02_M", container=False)
    manager = refs.SurveyReferences(active)
    found = manager.discover()
    assert found["reference_root"] == str(country)
    assert found["active"]["survey"] == "LFS"
    assert [entry["year"] for entry in found["surveys"]] == [2023, 2025, 2022, 2020]
    assert all(entry["status"] == "raw_only" for entry in found["surveys"])


@pytest.mark.parametrize("suffix", ["V01_M", "V01_M_V02_A_GLD"])
def test_nested_active_version_infers_container_parent(country, suffix):
    active = survey(country, 2024, version=suffix)
    other = survey(country, 2023)
    manager = refs.SurveyReferences(active / f"GEO_2024_LFS_{suffix}")
    assert manager.discover()["surveys"][0]["path"] == str(other)
    assert manager.reference_root == country


def test_standalone_versions_keep_separate_ids(country):
    active = survey(country, 2024, container=False)
    first = survey(country, 2023, container=False)
    second = survey(country, 2023, version="V02_M", container=False)
    entries = refs.SurveyReferences(active).discover()["surveys"]
    assert {entry["reference"] for entry in entries} == {first.name, second.name}
    assert all(entry["multiple_versions"] for entry in entries)


def test_container_preserves_every_raw_and_harmonized_version(country):
    active = survey(country, 2024)
    other = survey(country, 2023)
    survey(country, 2023, version="V02_M")
    survey(country, 2023, version="V01_M_V01_A_GLD")
    survey(country, 2023, version="V02_M_V02_A_GLD")
    entry = refs.SurveyReferences(active).discover()["surveys"][0]
    assert entry["reference"] == other.name
    assert len(entry["raw_paths"]) == len(entry["harmonized_paths"]) == 2
    assert entry["multiple_versions"]
    assert entry["status"] == "raw_and_harmonized"
    assert "paths_truncated" not in entry


def test_mismatched_raw_and_harmonized_master_versions_are_explicit(country):
    active = survey(country, 2024)
    survey(country, 2023)
    survey(country, 2023, version="V02_M_V01_A_GLD")
    entry = refs.SurveyReferences(active).discover()["surveys"][0]
    assert entry["multiple_versions"]


def test_explicit_root_and_year_filter(country, tmp_path):
    active = survey(country, 2024)
    archive = tmp_path.resolve() / "archive"
    survey(archive / "Georgia", 2022)
    survey(archive / "Georgia", 2023)
    manager = refs.SurveyReferences(active, archive)
    found = manager.discover(years=[2022])
    assert [entry["reference"] for entry in found["surveys"]] == ["Georgia/GEO_2022_LFS"]
    assert manager.discover(years=[])["surveys"] == []


def test_missing_reference_root_is_reported_without_creating_it(country):
    active = survey(country, 2024)
    missing = country / "missing"
    result = refs.SurveyReferences(active, missing).discover()
    assert result["surveys"] == []
    assert result["root_status"] == "missing"
    assert result["warnings"]
    assert not missing.exists()


def test_file_reference_root_is_reported(country):
    active = survey(country, 2024)
    file = country / "file.txt"
    file.write_text("fixture")
    assert refs.SurveyReferences(active, file).discover()["root_status"] == "not_directory"


def test_active_root_errors_and_configured_parent_path_are_clear(country):
    with pytest.raises(FileNotFoundError, match="Active survey"):
        refs.SurveyReferences(country / "GEO_2024_LFS")
    with pytest.raises(ValueError, match="CCC_YYYY_SURVEY"):
        refs.SurveyReferences(country)
    active = survey(country, 2024)
    manager = refs.SurveyReferences(active, country / "..")
    assert manager.reference_root == country.parent


@pytest.mark.parametrize("years", [[True], ["2023"], [23], [2023] * 21, "2023"])
def test_year_filter_validation(country, years):
    manager = refs.SurveyReferences(survey(country, 2024))
    with pytest.raises(ValueError, match="years"):
        manager.discover(years=years)


@pytest.mark.parametrize("limit", [True, 0, -1, 51, "10"])
def test_limit_validation(country, limit):
    manager = refs.SurveyReferences(survey(country, 2024))
    with pytest.raises(ValueError, match="limit"):
        manager.discover(limit=limit)


def test_resolve_only_listed_references_and_rechecks_file_paths(country):
    active = survey(country, 2024)
    other = survey(country, 2023)
    document = other / "note.txt"
    document.write_text("fixture")
    manager = refs.SurveyReferences(active)
    with pytest.raises(ValueError, match="Unknown reference"):
        manager.resolve(other.name)
    entry = manager.discover()["surveys"][0]
    resolved_entry, resolved = manager.resolve(entry["reference"], "note.txt")
    assert resolved == document
    resolved_entry["raw_paths"].clear()
    assert manager.resolve(entry["reference"])[0]["raw_paths"]
    with pytest.raises(FileNotFoundError):
        manager.resolve(entry["reference"], "missing.txt")


@pytest.mark.parametrize("value", ["../GEO_2023_LFS", "/absolute", "a/../../b", "a\\b"])
def test_traversal_and_absolute_paths_are_refused(country, value):
    active = survey(country, 2024)
    other = survey(country, 2023)
    manager = refs.SurveyReferences(active)
    manager.discover()
    with pytest.raises(ValueError):
        manager.resolve(value)
    with pytest.raises(ValueError):
        manager.resolve(other.name, value)


def test_symlinks_are_not_discovered_or_read(country, tmp_path):
    active = survey(country, 2024)
    outside = tmp_path.resolve() / "elsewhere"
    target = survey(outside, 2023)
    (country / target.name).symlink_to(target, target_is_directory=True)
    other = survey(country, 2022)
    (other / "escape").symlink_to(outside, target_is_directory=True)
    manager = refs.SurveyReferences(active)
    assert [entry["year"] for entry in manager.discover()["surveys"]] == [2022]
    with pytest.raises(ValueError, match="Symbolic links"):
        manager.resolve(other.name, "escape")
    configured_alias = refs.SurveyReferences(active, country / target.name)
    assert configured_alias.reference_root == target
    assert configured_alias.discover()["surveys"][0]["reference"] == "."


def test_configured_root_alias_is_canonical_before_resolving_model_paths(country, tmp_path):
    active = survey(country, 2024)
    other = survey(country, 2023)
    alias = tmp_path.resolve() / "country_alias"
    alias.symlink_to(country, target_is_directory=True)
    manager = refs.SurveyReferences(active, alias)
    manager.discover()
    assert manager.reference_root == country
    assert manager.resolve(other.name)[1] == other
    with pytest.raises(ValueError):
        manager.resolve(other.name, "../GEO_2024_LFS")


def test_reference_folder_swapped_to_symlink_is_refused(country, tmp_path):
    active = survey(country, 2024)
    other = survey(country, 2023)
    manager = refs.SurveyReferences(active)
    manager.discover()
    moved = tmp_path.resolve() / "moved"
    other.rename(moved)
    other.symlink_to(moved, target_is_directory=True)
    with pytest.raises(ValueError, match="Symbolic links"):
        manager.resolve(other.name)


def test_default_scope_does_not_climb_past_country(country):
    active = survey(country, 2024)
    survey(country.parent, 2023)
    assert refs.SurveyReferences(active).discover()["surveys"] == []


def test_depth_and_directory_caps_bound_discovery(country):
    active = survey(country, 2024)
    survey(country / "one" / "two" / "three", 2023)
    manager = refs.SurveyReferences(active)
    result = manager.discover()
    assert result["surveys"] == []
    assert result["truncated"]
    with mock.patch.object(refs, "MAX_DIRECTORIES", 1):
        result = manager.discover()
    assert result["surveys"] == []
    assert result["truncated"]


def test_directory_fanout_cap_does_not_return_an_arbitrary_partial_listing(country):
    active = survey(country, 2024)
    for year in (2021, 2022, 2023):
        survey(country, year)
    with mock.patch.object(refs, "MAX_DIRECTORY_ENTRIES", 2):
        result = refs.SurveyReferences(active).discover()
    assert result["surveys"] == []
    assert result["truncated"]
    assert "entry limit" in result["warnings"][0]


def test_result_cap_marks_truncation_and_does_not_register_hidden_ids(country):
    active = survey(country, 2024)
    survey(country, 2023)
    hidden = survey(country, 2022)
    manager = refs.SurveyReferences(active)
    assert manager.discover(limit=1)["truncated"]
    with pytest.raises(ValueError, match="Unknown reference"):
        manager.resolve(hidden.name)


@pytest.mark.parametrize("long_paths", [False, True])
def test_many_versions_keep_a_usable_reference_and_explicit_path_totals(country, long_paths):
    if long_paths:
        country = country / ("a" * 120) / ("b" * 120)
    active = survey(country, 2024)
    for version in range(1, 40):
        other = survey(country, 2023, version=f"V{version:02}_M")
        survey(country, 2023, version=f"V{version:02}_M_V01_A_GLD")
    manager = refs.SurveyReferences(active)
    result = manager.discover()
    encoded = json.dumps(result, ensure_ascii=False)
    assert len(encoded) <= refs.MAX_RESPONSE_CHARS
    entry = json.loads(encoded)["surveys"][0]
    assert entry["raw_paths_total"] == entry["harmonized_paths_total"] == 39
    assert len(entry["raw_paths"]) <= refs.MAX_VERSION_PATHS
    assert len(entry["harmonized_paths"]) <= refs.MAX_VERSION_PATHS
    assert len(json.dumps({key: entry[key] for key in ("raw_paths", "harmonized_paths")},
                          ensure_ascii=False)) <= refs.MAX_VERSION_PATH_CHARS
    assert entry["paths_truncated"] and entry["multiple_versions"]
    assert result["truncated"]
    assert "list_reference_files" in " ".join(result["warnings"])
    assert manager.resolve(entry["reference"])[1] == other
    assert len(list(other.iterdir())) == 78


def test_response_cap_only_registers_shown_ids_and_year_filter_recovers_omitted(country):
    family = "LFS_" + "long_survey_name_" * 8
    active = survey(country, 2024, family=family)
    for year in range(1970, 2020):
        survey(country, year, family=family)
    manager = refs.SurveyReferences(active)
    result = manager.discover(limit=50)
    encoded = json.dumps(result, ensure_ascii=False)
    assert len(encoded) <= refs.MAX_RESPONSE_CHARS
    shown = json.loads(encoded)["surveys"]
    assert 0 < len(shown) < 50
    assert [entry["year"] for entry in shown] == list(range(2019, 2019 - len(shown), -1))
    assert result["truncated"]
    assert "Filter years or lower limit" in " ".join(result["warnings"])
    for entry in shown:
        assert manager.resolve(entry["reference"])[1] == Path(entry["path"])
    omitted = f"GEO_1970_{family}"
    with pytest.raises(ValueError, match="Unknown reference"):
        manager.resolve(omitted)
    filtered = manager.discover(years=[1970])
    assert [entry["reference"] for entry in filtered["surveys"]] == [omitted]
    assert not filtered["truncated"]
    assert manager.resolve(omitted)[1] == country / omitted


def test_large_scan_errors_are_explicitly_bounded_without_hiding_all_references(country, monkeypatch):
    active = survey(country, 2024)
    for year in range(2010, 2020):
        survey(country, year)
    scandir = refs.os.scandir

    def denied_versions(path):
        if Path(path) != country:
            raise PermissionError("fixture access failure " * 300)
        return scandir(path)

    monkeypatch.setattr(refs.os, "scandir", denied_versions)
    result = refs.SurveyReferences(active).discover()
    encoded = json.dumps(result, ensure_ascii=False)
    assert len(encoded) <= refs.MAX_RESPONSE_CHARS
    assert len(json.loads(encoded)["surveys"]) == 10
    assert result["warnings_truncated"] and result["truncated"]
    assert "scan warnings were shortened or omitted" in " ".join(result["warnings"])

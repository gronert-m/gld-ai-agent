"""A semicolon CSV reads, in the data check and in the conversion to Stata.

The owner, 2026-10-26, asked that a CSV with semicolons read as a table.
The rule (name_lineage.text_delimiter): a .csv whose header gives more than
one field with a comma reads with a comma, as before. Else a header that
gives more than one field with a semicolon reads with a semicolon. Else the
file reads with a tab. A semicolon file with a decimal comma reads its
numbers with the comma. A sample that is not clear reads the column as text
and the check flags it.

Both directions are tested: a semicolon file reads, and a comma file reads
exactly as before. The data here is invented. The test of real Stata skips
when Stata is not installed. No test calls a model or the network.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_check  # noqa: E402
import dataset_profile as dp  # noqa: E402
import ensure_stata_inputs as inputs  # noqa: E402
import name_lineage as lineage  # noqa: E402

# Invented values. The hours use a decimal comma in the semicolon file.
FRAME = pd.DataFrame({"hhid": [1, 1, 2, 3, 3], "pid": [1, 2, 1, 1, 2],
                      "age": [34, 31, 45, 27, 29],
                      "hours": [40.5, 38.25, 0.0, 12.75, 45.0],
                      "sex": ["m", "f", "m", "f", "m"]})
SEMICOLON = ("hhid;pid;age;hours;sex\n1;1;34;40,5;m\n1;2;31;38,25;f\n"
             "2;1;45;0;m\n3;1;27;12,75;f\n3;2;29;45;m\n")


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def column(profile, name):
    return next(c for c in profile.columns if c.name == name)


def test_a_semicolon_csv_reads_and_records_its_delimiter(tmp_path):
    path = write(tmp_path / "members.csv", SEMICOLON)
    profile, = dp.profile_file(path)
    assert profile.read_ok, profile.error
    assert [c.name for c in profile.columns] == ["hhid", "pid", "age", "hours", "sex"]
    assert profile.n_rows == 5
    assert profile.source_selection["delimiter"] == ";"
    inventory = lineage.capture_source_inventory(path)
    assert inventory["source_selection"]["delimiter"] == ";"
    assert inventory["names"] == ["hhid", "pid", "age", "hours", "sex"]
    assert inventory["rows"] == 5
    # The reader and the conversion record the same choice, so a verified
    # conversion record matches the profile (dataset_profile._lineage_alignment).
    for key, value in profile.source_selection.items():
        assert inventory["source_selection"][key] == value, key


def test_a_semicolon_csv_compares_equal_with_a_dta_of_the_same_data(tmp_path):
    source = write(tmp_path / "members.csv", SEMICOLON)
    target = tmp_path / "members.dta"
    FRAME.to_stata(target, write_index=False)
    csv_profile, = dp.profile_file(source)
    dta_profile, = dp.profile_file(target)
    result = dp.compare_profiles(dta_profile, csv_profile)
    assert result.verdict == "agrees", result.hard_reasons


def test_a_comma_csv_reads_exactly_as_before(tmp_path):
    # Text cells that hold a semicolon do not change the comma choice.
    path = write(tmp_path / "income.csv",
                 "hhid,wage,note\n1,1200.5,a;b\n2,830.25,c;d\n3,0,e\n")
    profile, = dp.profile_file(path)
    assert profile.read_ok
    assert profile.source_selection == {"sheet": None, "header_row": 1,
                                        "delimiter": ",", "encoding": "UTF-8"}
    assert column(profile, "wage").mean == pytest.approx((1200.5 + 830.25) / 3)
    assert column(profile, "note").kind == "text"
    selection = lineage.capture_source_inventory(path)["source_selection"]
    assert selection == {"sheet": None, "header_row": 1, "delimiter": ",",
                         "encoding": "UTF-8", "full_table": True,
                         "order_preserved": True}


def test_a_decimal_comma_reads_as_numbers(tmp_path):
    path = write(tmp_path / "members.csv", SEMICOLON)
    profile, = dp.profile_file(path)
    hours = column(profile, "hours")
    assert hours.kind == "numeric"
    assert hours.mean == pytest.approx(FRAME["hours"].mean())
    assert profile.source_selection["decimal"] == ","
    assert "decimal_unclear" not in profile.source_selection


def test_a_semicolon_csv_with_a_decimal_point_keeps_the_point(tmp_path):
    path = write(tmp_path / "points.csv", "id;value\n1;2.5\n2;3.75\n")
    profile, = dp.profile_file(path)
    assert column(profile, "value").mean == pytest.approx(3.125)
    assert profile.source_selection["decimal"] == "."


def test_an_unclear_decimal_sample_reads_the_column_as_text_and_flags_it(tmp_path):
    path = write(tmp_path / "mixed.csv", "id;a;b\n1;1,5;2.5\n2;3,25;4.0\n3;2;1.75\n")
    profile, = dp.profile_file(path)
    assert profile.read_ok, "an unclear decimal mark never refuses the file"
    assert column(profile, "a").kind == "text"
    assert column(profile, "b").kind == "numeric"
    assert profile.source_selection["decimal"] == "."
    assert profile.source_selection["decimal_unclear"] == ["a"]
    assert lineage.capture_source_inventory(path)["source_selection"]["decimal_unclear"] == ["a"]


def survey(tmp_path: Path) -> tuple[Path, Path]:
    container = tmp_path / "INV_2024_LFS"
    raw = container / "INV_2024_LFS_V01_M"
    (raw / "Data" / "Original").mkdir(parents=True)
    (raw / "Data" / "Stata").mkdir(parents=True)
    (container / "INV_2024_LFS_V01_M_V01_A_GLD").mkdir()
    return container, raw


def test_the_unclear_decimal_flag_reaches_the_issue_notes(tmp_path):
    container, raw = survey(tmp_path)
    write(raw / "Data" / "Original" / "mixed.csv", "id;a;b\n1;1,5;2.5\n2;3,25;4.0\n")
    summary = data_check.run_data_check(container, tmp_path / "meta")
    note = data_check.issue_notes(summary)["mixed"]
    assert ("mixed.csv has numbers with a decimal comma and numbers with a decimal "
            "point. The check read these columns as text: a.") in note


def test_a_header_that_is_not_clear_is_not_guessed(tmp_path):
    # A .csv whose header splits at no comma, semicolon or tab is not a table.
    page = write(tmp_path / "notes.csv", "<!DOCTYPE html>\n<html><body>busy</body></html>\n")
    profile, = dp.profile_file(page)
    assert not profile.read_ok and profile.error == "content_not_tabular"
    # A .txt whose header splits at both a comma and a tab stays not guessed.
    both = write(tmp_path / "both.txt", "a,b\tc\n1,2\t3\n")
    profile, = dp.profile_file(both)
    assert not profile.read_ok
    with pytest.raises(lineage.LineageError):
        lineage.capture_source_inventory(both)
    # A .txt with a semicolon header and no comma or tab reads with the semicolon.
    semi = write(tmp_path / "semi.txt", "a;b\n1;2\n3;4\n")
    profile, = dp.profile_file(semi)
    assert profile.read_ok and profile.source_selection["delimiter"] == ";"


def test_a_lone_file_that_is_not_a_table_has_a_row_and_a_plain_note(tmp_path):
    container, raw = survey(tmp_path)
    write(raw / "Data" / "Original" / "notes.csv", "<!DOCTYPE html>\n<html></html>\n")
    summary = data_check.run_data_check(container, tmp_path / "meta")
    row, = summary["rows"]
    assert row["equivalence"] == "not compared, could not read"
    assert row["method"] == "read_failed"
    assert "notes.csv: could not read (content_not_tabular)" in row["reasons"]
    cells, notes = data_check.review_cells(summary)
    assert cells[0][2][0] == "not read" and cells[0][3] == "[1]"
    # CHANGED (2026-10-27, check audit): the note said "Conversion needed
    # for notes.csv". A source that no reader opens is a flag now, with no
    # conversion, and the state stays OK. The owner: "checks flag, never
    # block".
    assert notes == ["No .dta in Data/Stata. notes.csv is not converted. notes.csv "
                     "is not a table. Its first line does not split into columns at "
                     "a comma, a semicolon or a tab."]
    assert summary["status"] == "success"
    assert summary["flags"] == ["notes.csv: no reader opens it as a table, so it is "
                                "not converted."]


def test_a_lone_file_that_reads_keeps_single_file(tmp_path):
    container, raw = survey(tmp_path)
    write(raw / "Data" / "Original" / "members.csv", SEMICOLON)
    summary = data_check.run_data_check(container, tmp_path / "meta")
    row, = summary["rows"]
    assert row["equivalence"] == "not compared, only one file"
    assert row["method"] == "read_not_compared"
    assert data_check.issue_notes(summary)["members"] == (
        "No .dta in Data/Stata. Conversion needed for members.csv.")


def inventory_of(path: Path) -> dict:
    return lineage.capture_source_inventory(path)


def test_the_stata_import_line_of_a_semicolon_file(tmp_path):
    source = write(tmp_path / "members.csv", SEMICOLON)
    line = inputs.stata_import_lines(source, inventory_of(source))[0]
    assert line == ('import delimited using "`path_in_other\'/members.csv", '
                    'delimiter(";") varnames(1) case(lower) decimalseparator(,) clear')
    points = write(tmp_path / "points.csv", "id;value\n1;2.5\n")
    line = inputs.stata_import_lines(points, inventory_of(points))[0]
    assert line == ('import delimited using "`path_in_other\'/points.csv", '
                    'delimiter(";") varnames(1) case(lower) clear')
    comma = write(tmp_path / "income.csv", "id,value\n1,2.5\n")
    line = inputs.stata_import_lines(comma, inventory_of(comma))[0]
    assert line == ('import delimited using "`path_in_other\'/income.csv", '
                    'delimiter(",") varnames(1) case(lower) clear')


def stata_exe() -> str:
    return os.environ.get("GLD_STATA_EXE") or os.environ.get("STATA_EXE") or inputs.DEFAULT_STATA


@pytest.mark.skipif(not Path(stata_exe()).is_file(), reason="real Stata is needed")
def test_real_stata_converts_a_semicolon_csv_with_a_decimal_comma(tmp_path):
    _, raw = survey(tmp_path)
    source = write(raw / "Data" / "Original" / "members.csv", SEMICOLON)
    stata = raw / "Data" / "Stata"
    plans = inputs._prepare_native_lineage([source], stata)
    dofile = inputs.write_conversion_dofile(raw, [source], plans)
    result = subprocess.run(inputs.stata_batch_command(stata_exe(), dofile.name),
                            cwd=str(dofile.parent), text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    report, = inputs._finish_native_lineage(plans, stata, result.returncode)
    assert report["status"] == "verified", report.get("reason")
    converted = pd.read_stata(stata / "members.dta")
    assert list(converted["hours"]) == pytest.approx(list(FRAME["hours"]))
    dta_profile, = dp.profile_file(stata / "members.dta")
    csv_profile, = dp.profile_file(source)
    assert dp.compare_profiles(dta_profile, csv_profile).verdict == "agrees"

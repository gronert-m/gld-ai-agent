#!/usr/bin/env python3
"""Tests for the terminal report of data_check.py.

The contract under test: one dataset name is one line of the table, in
rich mode and in plain mode, at any console width. The words a cell cannot
hold go into numbered footnotes under the table, and the plain-mode words
are the same words a terminal shows.

The fixture scenarios under tests/fixtures/datacheck are run in-process.
The constructed surveys need pandas and pyreadstat to write a .dta, and
are skipped without them.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import data_check  # noqa: E402
import ui  # noqa: E402

FIXTURES = HERE / "fixtures" / "datacheck"
BOX_CHARS = set("─│┌┐└┘━┃╭╮╰╯═║")
LONG_NAME = "LFS_2024_Q1_household_dwelling_final_version"

try:
    import pandas as pd  # noqa: E402
    import pyreadstat  # noqa: E402

    CAN_WRITE_DTA = True
except Exception:  # pragma: no cover - depends on the machine
    CAN_WRITE_DTA = False

try:
    from rich.console import Console  # noqa: E402

    HAVE_RICH = True
except Exception:  # pragma: no cover - depends on the machine
    HAVE_RICH = False


def fixture_survey(name: str, tmp: Path) -> Path:
    """Copy one scenario folder into a GEO_2024_LFS container."""
    container = tmp / "GEO_2024_LFS"
    inner = [p for p in (FIXTURES / name).iterdir() if p.is_dir()][0]
    shutil.copytree(inner, container / inner.name)
    (container / (inner.name + "_A_GLD")).mkdir(exist_ok=True)
    return container


def raw_folder(container: Path) -> Path:
    return [p for p in container.iterdir() if p.name.endswith("_M")][0]


def empty_survey(tmp: Path) -> Path:
    container = tmp / "GEO_2024_LFS"
    raw = container / "GEO_2024_LFS_V01_M"
    (raw / "Data" / "Original").mkdir(parents=True)
    (raw / "Data" / "Stata").mkdir(parents=True)
    (container / "GEO_2024_LFS_V01_M_A_GLD").mkdir()
    return container


def two_name_survey(tmp: Path, *, same_content: bool) -> Path:
    """A .dta under one name and a spreadsheet under another name."""
    container = empty_survey(tmp)
    raw = container / "GEO_2024_LFS_V01_M"
    hh = pd.DataFrame({"hhid": [1, 2, 3, 4], "size": [3, 5, 2, 4], "region": [1, 1, 2, 2]})
    pyreadstat.write_dta(hh, str(raw / "Data" / "Stata" / "hh_roster.dta"))
    if same_content:
        hh.to_excel(raw / "Data" / "Original" / "households_2024.xlsx", index=False)
    else:
        members = pd.DataFrame({"hhid": [1, 1, 2, 3], "pid": [1, 2, 1, 1], "age": [34, 31, 60, 27]})
        members.to_excel(raw / "Data" / "Original" / "members.xlsx", index=False)
    return container


def ambiguous_survey(tmp: Path) -> Path:
    """One .sav whose content matches two .dta files of other names."""
    container = empty_survey(tmp)
    raw = container / "GEO_2024_LFS_V01_M"
    hh = pd.DataFrame({"hhid": [1, 2, 3, 4], "size": [3, 5, 2, 4]})
    pyreadstat.write_sav(hh, str(raw / "Data" / "Original" / "source.sav"))
    pyreadstat.write_dta(hh, str(raw / "Data" / "Stata" / "first.dta"))
    pyreadstat.write_dta(hh, str(raw / "Data" / "Stata" / "second.dta"))
    return container


def stale_copy_survey(tmp: Path) -> Path:
    """Stata/x.dta, a stale Original/x.dta with fewer rows, and an agreeing
    Original/x.sav. The disagreeing copy shares its extension with the good one."""
    container = empty_survey(tmp)
    raw = container / "GEO_2024_LFS_V01_M"
    good = pd.DataFrame({"hhid": [1, 2, 3, 4, 5], "size": [3, 5, 2, 4, 1]})
    pyreadstat.write_dta(good, str(raw / "Data" / "Stata" / "x.dta"))
    pyreadstat.write_dta(good.iloc[:4], str(raw / "Data" / "Original" / "x.dta"))
    pyreadstat.write_sav(good, str(raw / "Data" / "Original" / "x.sav"))
    return container


def run(container: Path) -> tuple[dict, Path]:
    meta = container.parent / "meta"
    return data_check.run_data_check(container, meta), meta


def plain(summary: dict, meta: Path) -> str:
    ui.force_plain()
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        data_check.terminal_report(summary, meta)
    return buffer.getvalue()


def rich_text(summary: dict, meta: Path, width: int) -> str:
    """The rich rendering at one console width, colour stripped.

    Only the ui-drawn parts land on the recording console; the lines the
    report prints with print() go to the captured stdout and are dropped.
    """
    console = Console(record=True, width=width, force_terminal=True,
                      color_system=None, file=io.StringIO())
    ui._console = console
    try:
        with redirect_stdout(io.StringIO()):
            data_check.terminal_report(summary, meta)
        return console.export_text()
    finally:
        ui.force_plain()


def table_body(text: str) -> list[str]:
    """The lines between the column header and the footnotes, minus the
    rule and the blank lines: one line per dataset row when correct."""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if "dataset" in ln and "issue" in ln)
    body = []
    for ln in lines[start + 1:]:
        if ln.strip().startswith(("Issues", "No issues")):
            break
        if not ln.strip() or set(ln.strip()) <= BOX_CHARS | set("- "):
            continue
        body.append(ln)
    return body


def comparison(**fields) -> dict:
    base = {"file": "x.sav", "verdict": "agrees", "reason": "", "reason_is_about": "pair",
            "noted_did_not_fail": [], "method": "profile"}
    base.update(fields)
    return base


def entry(filename: str, **fields) -> dict:
    base = {"filename": filename, "conversion_needed": [], "files": [], "comparisons": [],
            "notes": []}
    base.update(fields)
    return base


class TestFixtures(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def test_unreadable_case_does_not_skip_excel_cover_to_find_an_agreement(self):
        summary, meta = run(fixture_survey("S5_unreadable_and_unverifiable", self.tmp))
        text = plain(summary, meta)
        lines = text.splitlines()
        self.assertEqual(lines[0], "Data check for GEO_2024_LFS: REVIEW")
        self.assertIn("4 names: 1 single file, nothing to compare, 3 not checked, "
                      "1 to convert, "
                      "3 formats not read", lines)
        body = table_body(text)
        self.assertEqual(len(body), 4)
        by_name = {ln.split()[0]: ln for ln in body}
        self.assertTrue(by_name["book"].endswith("[1]"))
        self.assertTrue(by_name["fake"].endswith("[2]"))
        self.assertTrue(by_name["orphan"].endswith("[3]"))
        self.assertTrue(by_name["panel"].endswith("[4]"))
        self.assertIn("not read", by_name["fake"])
        self.assertIn("single file", by_name["orphan"])
        self.assertIn("Issues (4)", text)
        self.assertIn("[1] book.xlsx could not be read (first sheet has no data).", text)
        # CHANGED (2026-10-26, semicolon CSV): content_not_tabular is said in
        # plain words, as the owner asked. It was "could not be read
        # (content not tabular)".
        self.assertIn("[2] fake.csv is not a table. Its first line does not split into "
                      "columns at a comma, a semicolon or a tab.", text)
        self.assertIn("[3] No .dta in Data/Stata. Conversion needed for orphan.nesstar. "
                      "The Stata conversion step does not handle .nesstar, so convert it "
                      "by hand.", text)
        self.assertIn("[4] panel.nesstar is a format the check cannot open (.nesstar).", text)
        self.assertIn(f"See {meta / 'data_check.md'}", text)
        self.assertFalse(set(text) & BOX_CHARS)

    def test_a_lone_dta_is_a_single_file_with_no_issues(self):
        # The block under D1 in fixtures/datacheck/EXPECTED_OUTCOMES.md is
        # this output. Change both together.
        summary, meta = run(fixture_survey("S7_clean_stata_only", self.tmp))
        text = plain(summary, meta)
        expected = [
            "Data check for GEO_2024_LFS: OK",
            "3 file(s) in Data/Stata (3 of them .dta), 0 in Data/Original",
            "3 names: 3 single files, nothing to compare, 0 not checked, 0 to convert",
            "",
            "  dataset     formats  equivalence  issue",
            "  ----------  -------  -----------  -----",
            "  dwelling    .dta     single file",
            "  education   .dta     single file",
            "  employment  .dta     single file",
            "No issues.",
        ]
        self.assertEqual(text.splitlines()[:10], expected)
        self.assertEqual(text.splitlines()[10], f"See {meta / 'data_check.md'}")

    def test_a_real_disagreement_names_the_criteria(self):
        summary, meta = run(fixture_survey("S3_renames_and_a_real_break", self.tmp))
        text = plain(summary, meta)
        by_name = {ln.split()[0]: ln for ln in table_body(text)}
        self.assertIn("none agree", by_name["broken"])
        self.assertTrue(by_name["broken"].endswith("[1]"))
        self.assertTrue(by_name["wide"].endswith("[2]"))
        self.assertIn("not compared", by_name["wide"])
        self.assertIn("wide.sav could not be checked: variable names differ, "
                      "and their conversion mapping is unverified.", text)
        self.assertIn("[1] broken.sav disagrees on 3 criteria (row_count, numeric_summary, "
                      "text_length). First: row_count 4 vs 5.", text)

    def test_a_cross_name_duplicate_is_noted_on_both_rows(self):
        summary, meta = run(fixture_survey("S8_cross_name_duplicate", self.tmp))
        text = plain(summary, meta)
        self.assertIn("1 duplicate file groups", text)
        self.assertIn("Issues (2)", text)
        self.assertIn("[1] household_roster.dta holds the same bytes as household_rosters.dta. "
                      "One dataset delivered twice.", text)
        self.assertIn("[2] household_rosters.dta holds the same bytes as household_roster.dta. "
                      "One dataset delivered twice.", text)

    def test_two_copies_of_one_format_are_counted_not_labelled(self):
        # The same .dta in both folders is the real Georgia layout. The
        # report labels the two copies by folder; the screen counts them.
        container = fixture_survey("S7_clean_stata_only", self.tmp)
        raw = raw_folder(container)
        (raw / "Data" / "Original").mkdir(exist_ok=True)
        shutil.copy2(raw / "Data" / "Stata" / "dwelling.dta",
                     raw / "Data" / "Original" / "dwelling.dta")
        summary, meta = run(container)
        row = next(r for r in summary["rows"] if r["filename"] == "dwelling")
        self.assertIn("(Original/dwelling.dta)", row["equivalence"])
        text = plain(summary, meta)
        by_name = {ln.split()[0]: ln for ln in table_body(text)}
        self.assertIn(".dta x2", by_name["dwelling"])
        self.assertEqual(data_check.equivalence_style(row["equivalence"], row["extensions"]),
                         "green")
        self.assertNotIn("[", by_name["dwelling"])

    def test_nothing_delivered_prints_no_table(self):
        summary, meta = run(empty_survey(self.tmp))
        self.assertEqual(summary["status"], "no_source_datasets")
        text = plain(summary, meta)
        self.assertIn("Data check for GEO_2024_LFS: NOTHING DELIVERED", text)
        self.assertIn("No files have been delivered", text)
        self.assertNotIn("names:", text)
        self.assertNotIn("formats", text)
        self.assertNotIn("No issues", text)
        self.assertIn("See ", text)

    def test_a_screen_failure_never_changes_the_exit_code(self):
        container = fixture_survey("S7_clean_stata_only", self.tmp)
        meta = self.tmp / "meta"
        argv = ["data_check.py", str(container), "--metadata-dir", str(meta)]
        err = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(data_check, "terminal_report",
                                  side_effect=RuntimeError("boom")), \
                redirect_stdout(io.StringIO()), redirect_stderr(err):
            data_check.main()  # no SystemExit: the run delivered its reports
        self.assertTrue((meta / "data_check.json").exists())
        self.assertIn("The screen summary failed: RuntimeError: boom", err.getvalue())


class TestSurveyRootNormalization(unittest.TestCase):
    """main() accepts the master folder itself as the root.

    The check searches for the *_M folder BELOW its root, so a caller who
    hands over the master folder used to fail. main() now climbs to the
    parent, which is the survey folder, and says so. A survey-rooted call
    and an unrelated folder behave exactly as before.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def run_main(self, root: Path, meta: Path) -> str:
        argv = ["data_check.py", str(root), "--metadata-dir", str(meta)]
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                redirect_stdout(out), redirect_stderr(io.StringIO()):
            data_check.main()
        return out.getvalue()

    def summary(self, meta: Path) -> dict:
        data = json.loads((meta / "data_check.json").read_text(encoding="utf-8"))
        # The stamp is the run's own moment and differs between two runs
        # of the same check. Everything else must be equal.
        data.pop("created_at_utc")
        return data

    def test_a_master_rooted_call_matches_the_survey_rooted_call(self):
        container = fixture_survey("S7_clean_stata_only", self.tmp)
        raw = raw_folder(container)
        text_master = self.run_main(raw, self.tmp / "meta_master")
        text_survey = self.run_main(container, self.tmp / "meta_survey")
        self.assertIn("The given folder is the master folder; using its "
                      "parent GEO_2024_LFS as the survey folder.", text_master)
        self.assertEqual(self.summary(self.tmp / "meta_master"),
                         self.summary(self.tmp / "meta_survey"))
        self.assertIn("Data check for GEO_2024_LFS", text_master)
        self.assertIn("Data check for GEO_2024_LFS", text_survey)

    def test_a_survey_rooted_call_is_left_alone(self):
        container = fixture_survey("S7_clean_stata_only", self.tmp)
        text = self.run_main(container, self.tmp / "meta")
        self.assertNotIn("as the survey folder", text)
        self.assertIn("Data check for GEO_2024_LFS", text)

    def test_an_unrelated_folder_still_gets_the_honest_error(self):
        unrelated = self.tmp / "Unrelated"
        unrelated.mkdir()
        argv = ["data_check.py", str(unrelated)]
        with mock.patch.object(sys, "argv", argv), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as caught:
            data_check.main()
        self.assertIn("No raw *_M folder found", str(caught.exception))


@unittest.skipUnless(CAN_WRITE_DTA, "pandas and pyreadstat are needed to write a .dta")
class TestConstructedSurveys(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        ui.force_plain()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def test_different_content_is_two_rows_and_one_conversion(self):
        summary, meta = run(two_name_survey(self.tmp, same_content=False))
        text = plain(summary, meta)
        self.assertIn("2 names: 2 single files, nothing to compare, 0 not checked, "
                      "1 to convert", text)
        by_name = {ln.split()[0]: ln for ln in table_body(text)}
        self.assertEqual(set(by_name), {"hh_roster", "members"})
        self.assertIn("single file", by_name["hh_roster"])
        self.assertNotIn("[", by_name["hh_roster"])
        self.assertTrue(by_name["members"].endswith("[1]"))
        self.assertIn("[1] No .dta in Data/Stata. Conversion needed for members.xlsx.", text)

    def test_same_content_is_linked_into_one_agreeing_row(self):
        summary, meta = run(two_name_survey(self.tmp, same_content=True))
        text = plain(summary, meta)
        self.assertIn("1 names: 1 agreed, 0 disagreed, 0 not checked, 0 to convert", text)
        body = table_body(text)
        self.assertEqual(len(body), 1)
        self.assertIn("hh_roster", body[0])
        self.assertIn(".dta, .xlsx", body[0])
        self.assertTrue(body[0].endswith("[1]"))
        self.assertIn("[1] households_2024.xlsx was already converted as hh_roster.dta "
                      "(names do not match, contents do).", text)

    def test_a_stale_same_name_copy_is_named_by_folder_and_not_green(self):
        summary, meta = run(stale_copy_survey(self.tmp))
        text = plain(summary, meta)
        row = next(r for r in summary["rows"] if r["filename"] == "x")
        comps = next(e for e in summary["names"] if e["filename"] == "x")["comparisons"]
        self.assertEqual(data_check.equivalence_style(row["equivalence"], row["extensions"], comps),
                         "yellow")
        self.assertIn("[1] Original/x.dta disagrees on", text)
        self.assertIn("First: row_count 5 vs 4.", text)

    def test_an_ambiguous_content_match_does_not_say_convert(self):
        summary, meta = run(ambiguous_survey(self.tmp))
        text = plain(summary, meta)
        by_name = {ln.split()[0]: ln for ln in table_body(text)}
        # The two .dta files are also a duplicate group, so source is the
        # third footnote. The number is read off the row, never assumed.
        mark = by_name["source"].split()[-1]
        self.assertRegex(mark, r"^\[\d\]$")
        self.assertIn(f"{mark} source.sav matches 2 .dta files (first.dta, second.dta), so no "
                      "link was recorded. Decide which .dta is the conversion before "
                      "converting again.", text)
        self.assertNotIn("Conversion needed for", text)


@unittest.skipUnless(HAVE_RICH, "rich is needed for the terminal rendering")
class TestRichRendering(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ui.force_plain()

    def assert_rows_intact(self, summary: dict, text: str, width: int):
        self.assertTrue(all(len(ln) <= width for ln in text.splitlines()),
                        f"a line is wider than {width}")
        body = table_body(text)
        self.assertEqual(len(body), len(summary["rows"]))
        notes = data_check.issue_notes(summary)
        marks = 0
        for row, line in zip(summary["rows"], body):
            head = row["filename"][:4]
            self.assertTrue(line.lstrip().startswith(head), (width, line))
            if row["filename"] in notes:
                marks += 1
                self.assertTrue(line.rstrip().endswith(f"[{marks}]"), (width, line))
            else:
                self.assertNotIn("[", line)

    def test_one_dataset_is_one_line_at_every_width(self):
        summary, meta = run(fixture_survey("S5_unreadable_and_unverifiable", self.tmp))
        for width in (100, 80, 40):
            with self.subTest(width=width):
                self.assert_rows_intact(summary, rich_text(summary, meta, width), width)

    def test_nothing_is_cut_at_eighty_columns(self):
        summary, meta = run(fixture_survey("S5_unreadable_and_unverifiable", self.tmp))
        text = rich_text(summary, meta, 80)
        self.assertNotIn("…", text)
        for row in summary["rows"]:
            self.assertIn(row["filename"], text)
            self.assertIn(row["extensions"], text)

    def test_a_long_name_is_cut_and_keeps_its_issue_mark(self):
        container = fixture_survey("S3_renames_and_a_real_break", self.tmp)
        raw = raw_folder(container)
        for folder, ext in (("Stata", ".dta"), ("Original", ".sav")):
            (raw / "Data" / folder / f"broken{ext}").rename(
                raw / "Data" / folder / f"{LONG_NAME}{ext}")
        summary, meta = run(container)
        for width in (80, 60):
            with self.subTest(width=width):
                text = rich_text(summary, meta, width)
                self.assert_rows_intact(summary, text, width)
                self.assertIn("…", text)
                self.assertIn("issue", text.splitlines()[1] + text.splitlines()[2])

    def test_a_wide_character_name_is_measured_in_cells(self):
        rows = [[("住户调查数据", "bold"), ".dta, .sav", (".dta, .sav", "green"), "[1]"],
                [("plain", "bold"), ".dta", ("single file", "dim"), ""]]
        columns = ["dataset", "formats", "equivalence", "issue"]
        console = Console(record=True, width=200, force_terminal=True,
                          color_system=None, file=io.StringIO())
        ui._console = console
        ui.flat_table(columns, rows, justify={"issue": "right"})
        text = console.export_text()
        self.assertNotIn("…", text)
        self.assertIn("住户调查数据", text)
        ui.force_plain()
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            ui.flat_table(columns, rows, justify={"issue": "right"})
        plain_lines = [ln for ln in buffer.getvalue().splitlines() if ln.strip()]
        # The issue marks line up: the wide name is padded by cells, not by
        # code points, so the [1] sits under the header's "issue".
        header, wide_row = plain_lines[0], plain_lines[2]
        from rich.cells import cell_len
        self.assertEqual(cell_len(header), cell_len(wide_row))

    def test_a_long_footnote_wraps_under_its_own_text(self):
        summary, meta = run(fixture_survey("S8_cross_name_duplicate", self.tmp))
        text = rich_text(summary, meta, 80)
        lines = text.splitlines()
        first = next(i for i, ln in enumerate(lines) if ln.startswith("  [1]"))
        continuation = lines[first + 1]
        self.assertTrue(continuation.startswith("      "), repr(continuation))
        self.assertFalse(continuation.lstrip().startswith("["))
        self.assertIn("One", lines[first] + continuation)

    def test_the_footnote_title_is_a_count(self):
        summary, meta = run(fixture_survey("S3_renames_and_a_real_break", self.tmp))
        text = rich_text(summary, meta, 100)
        self.assertIn("Issues (2)", text)
        self.assertIn("[1] broken.sav disagrees on 3 criteria", text)


class TestNotes(unittest.TestCase):
    """issue_notes on hand-built summaries, one path each. Invented data."""

    def test_name_identity_reasons_explain_the_required_resolution(self):
        cases = {
            "unverified_column_identity": "conversion mapping is unverified",
            "ambiguous_column_identity": "observed conversion mapping is required",
            "lineage_profile_mismatch": "rebuild the profiles",
        }
        for reason, expected in cases.items():
            with self.subTest(reason=reason):
                text = data_check._comparison_sentence(comparison(verdict="not_checked", reason=reason))
                self.assertIn(expected, text)
                self.assertNotIn(reason, text)

    def test_an_agreeing_row_with_a_noted_difference_says_so(self):
        summary = {"names": [entry("flat", comparisons=[comparison(
            file="flat.csv", noted_did_not_fail=["missing_count: flat 1 vs 0"])])]}
        self.assertEqual(data_check.issue_notes(summary),
                         {"flat": "flat.csv agreed; noted, did not fail: missing_count: flat 1 vs 0."})

    def test_a_baseline_failure_names_the_skipped_files_once(self):
        reason = "g.dta could not be read (read_failed:ValueError)"
        summary = {"names": [entry("g", comparisons=[
            comparison(file="g.csv", verdict="not_checked", reason=reason,
                       reason_is_about="baseline", method="read_failed"),
            comparison(file="g.sav", verdict="not_checked", reason=reason,
                       reason_is_about="baseline", method="read_failed")])]}
        self.assertEqual(data_check.issue_notes(summary),
                         {"g": "g.csv, g.sav could not be checked against g.dta: g.dta could "
                               "not be read (read failed: ValueError)."})

    def test_unreadable_codes_keep_their_qualifier(self):
        cases = {
            "unreadable: read_failed:ValueError (e.sav)": "e.sav could not be read (read failed: ValueError).",
            "unreadable: reader_unavailable:pyreadstat (r.sav)":
                "r.sav could not be read (reader unavailable: pyreadstat).",
            "unreadable: RuntimeError: boom (e.sav)": "e.sav could not be read (RuntimeError: boom).",
            # CHANGED (2026-10-26, semicolon CSV): this code is said in plain
            # words. It was "could not be read (content not tabular)".
            "unreadable: content_not_tabular (fake.csv)":
                "fake.csv is not a table. Its first line does not split into columns at "
                "a comma, a semicolon or a tab.",
            "unreadable: content_not_tabular (fake.tsv)":
                "fake.tsv is not a table. Its first line does not split into columns at "
                "a tab.",
        }
        for reason, expected in cases.items():
            with self.subTest(reason=reason):
                # The sentence names the comparison's own file; the name in
                # the reason string is never parsed back out.
                file = reason.rsplit("(", 1)[1].rstrip(")")
                sentence = data_check._comparison_sentence(
                    comparison(file=file, verdict="not_checked", reason=reason))
                self.assertEqual(sentence, expected)

    def test_one_criterion_with_several_differences_says_how_many(self):
        reason = ("numeric_summary | hard: numeric_summary: age mean 37.8 vs 47.8; "
                  "numeric_summary: wage mean 1.0 vs 2.0")
        sentence = data_check._comparison_sentence(
            comparison(file="x.sav", verdict="disagrees", reason=reason))
        self.assertEqual(sentence, "x.sav disagrees on numeric_summary (2 differences). "
                                   "First: age mean 37.8 vs 47.8.")

    def test_one_failed_criterion_is_one_short_sentence(self):
        sentence = data_check._comparison_sentence(
            comparison(file="x.sav", verdict="disagrees", reason="row_count | hard: row_count: 4 vs 5"))
        self.assertEqual(sentence, "x.sav disagrees on row_count: 4 vs 5.")

    def test_an_ambiguous_sheet_match_was_read_and_says_so(self):
        reason = "ambiguous_sheet_match: 2 sheets agree (Sheet1, Copy), so none was accepted"
        comps = [comparison(file="w.xlsx", verdict="not_checked", reason=reason, method="profile")]
        self.assertEqual(data_check._comparison_sentence(comps[0]),
                         "w.xlsx could not be checked: ambiguous sheet match, 2 sheets agree "
                         "(Sheet1, Copy), so none was accepted.")
        self.assertEqual(data_check.short_equivalence("not compared, could not read", comps),
                         "not compared")
        unread = [comparison(file="w.xlsx", verdict="not_checked", reason="x", method="not_read")]
        self.assertEqual(data_check.short_equivalence("not compared, could not read", unread),
                         "not read")

    def test_a_void_attestation_reaches_the_screen(self):
        note = ("legacy.dta: attestation void: legacy.nesstar no longer hashes to the recorded "
                "value, so this .dta was made from a source that has since changed")
        summary = {"names": [entry("legacy", notes=[note, "legacy.dta: matched sheet: x"])]}
        self.assertEqual(data_check.issue_notes(summary), {"legacy": note + "."})

    def test_a_by_hand_conversion_is_said_after_the_conversion(self):
        note = ("orphan.nesstar: format .nesstar is one the Stata conversion step does not "
                "handle, so this conversion needs doing by hand")
        summary = {"names": [entry("orphan", conversion_needed=["/x/orphan.nesstar"], notes=[note])]}
        self.assertEqual(data_check.issue_notes(summary),
                         {"orphan": "No .dta in Data/Stata. Conversion needed for orphan.nesstar. "
                                    "The Stata conversion step does not handle .nesstar, so "
                                    "convert it by hand."})

    def test_a_duplicate_group_with_a_same_name_pair_says_each_name_once(self):
        summary = {
            "duplicate_files": [{"files": [{"name": "a.dta"}, {"name": "a.dta"}, {"name": "b.dta"}]}],
            "names": [entry("a", files=[{"name": "a.dta"}, {"name": "a.dta"}]),
                      entry("b", files=[{"name": "b.dta"}])],
        }
        self.assertEqual(data_check.issue_notes(summary), {
            "a": "a.dta holds the same bytes as b.dta. One dataset delivered twice.",
            "b": "b.dta holds the same bytes as a.dta. One dataset delivered twice.",
        })

    def test_a_file_name_with_a_parenthesis_is_kept_whole(self):
        cases = [
            (comparison(file="data (1).nesstar", verdict="not_checked",
                        reason="unsupported_format:.nesstar (data (1).nesstar)", method="not_read"),
             "data (1).nesstar is a format the check cannot open (.nesstar)."),
            (comparison(file="fake (1).csv", verdict="not_checked",
                        reason="unreadable: content_not_tabular (fake (1).csv)", method="read_failed"),
             # CHANGED (2026-10-26, semicolon CSV): the plain words of
             # content_not_tabular. The name stays whole, as before.
             "fake (1).csv is not a table. Its first line does not split into columns "
             "at a comma, a semicolon or a tab."),
        ]
        for comp, expected in cases:
            with self.subTest(file=comp["file"]):
                self.assertEqual(data_check._comparison_sentence(comp), expected)

    def test_a_file_without_an_extension_is_said_in_words(self):
        comp = comparison(file="notes", verdict="not_checked",
                          reason="unsupported_format:none (notes)", method="not_read")
        self.assertEqual(data_check._comparison_sentence(comp),
                         "notes has no extension, so the check cannot open it.")
        note = ("codebook: format none is one the Stata conversion step does not handle, "
                "so this conversion needs doing by hand")
        summary = {"names": [entry("codebook", conversion_needed=["/x/codebook"], notes=[note])]}
        self.assertEqual(data_check.issue_notes(summary)["codebook"],
                         "No .dta in Data/Stata. Conversion needed for codebook. The Stata "
                         "conversion step does not handle a file with no extension, so "
                         "convert codebook by hand.")

    def test_a_same_name_pair_names_the_folder(self):
        files = [{"name": "d.dta", "folder": "Stata"}, {"name": "d.dta", "folder": "Original"}]
        summary = {"names": [entry("d", files=files, comparisons=[
            comparison(file="d.dta", folder="Original", verdict="disagrees",
                       reason="row_count | hard: row_count: 5 vs 4")])]}
        self.assertEqual(data_check.issue_notes(summary),
                         {"d": "Original/d.dta disagrees on row_count: 5 vs 4."})
        alone = {"names": [entry("d", files=files[:1], comparisons=[
            comparison(file="d.sav", folder="Original", verdict="disagrees",
                       reason="row_count | hard: row_count: 5 vs 4")])]}
        self.assertEqual(data_check.issue_notes(alone), {"d": "d.sav disagrees on row_count: 5 vs 4."})

    def test_a_baseline_name_with_a_space_is_matched(self):
        reason = "survey data.dta could not be read (read_failed:ValueError)"
        summary = {"names": [entry("survey data", comparisons=[
            comparison(file="survey data.csv", verdict="not_checked", reason=reason,
                       reason_is_about="baseline", method="read_failed")])]}
        self.assertEqual(data_check.issue_notes(summary),
                         {"survey data": "survey data.csv could not be checked against survey data.dta: "
                                         "survey data.dta could not be read (read failed: ValueError)."})

    def test_a_valid_attestation_reaches_the_screen(self):
        note = "legacy.dta: human conversion attested by A. Santos on 2026-08-08, source hash verified"
        summary = {"names": [entry("legacy", notes=[note])]}
        self.assertEqual(data_check.issue_notes(summary), {"legacy": note + "."})

    def test_three_identical_files_are_delivered_three_times(self):
        group = {"files": [{"name": "a.dta"}, {"name": "b.dta"}, {"name": "c.dta"}]}
        summary = {"duplicate_files": [group],
                   "names": [entry("a", files=[{"name": "a.dta"}])]}
        self.assertEqual(data_check.issue_notes(summary),
                         {"a": "a.dta holds the same bytes as b.dta, c.dta. One dataset delivered 3 times."})

    def test_a_message_ending_in_a_period_gets_one_period(self):
        comp = comparison(file="x.sav", verdict="not_checked",
                          reason="comparison_error: ValueError: Lengths must match.")
        self.assertEqual(data_check._comparison_sentence(comp),
                         "x.sav could not be checked: comparison error, ValueError: Lengths must match.")

    def test_a_clean_row_has_no_note(self):
        summary = {"names": [entry("ok", comparisons=[comparison(file="ok.sav")],
                                   notes=["ok.sav: matched on sheet Data"])]}
        self.assertEqual(data_check.issue_notes(summary), {})


class TestWords(unittest.TestCase):
    def test_nothing_compared_does_not_read_as_a_failure(self):
        """The bug this class of test exists for.

        Twelve datasets, each delivered once. Nothing was compared, so
        nothing could agree. "0 agreed" read as twelve failures, and the
        verdict box directly underneath said "every dataset agrees".
        """
        line = data_check.counts_line({
            "names_total": 12, "names_compared": 0, "names_agreed": 0,
            "names_disagreed": 0, "names_not_checked": 0,
            "names_nothing_to_compare": 12, "conversions_needed": 0})
        self.assertIn("12 single files, nothing to compare", line)
        self.assertNotIn("agreed", line)

    def test_one_single_file_is_singular(self):
        line = data_check.counts_line({
            "names_total": 1, "names_compared": 0,
            "names_nothing_to_compare": 1})
        self.assertIn("1 single file, nothing to compare", line)

    def test_a_real_comparison_still_says_agreed(self):
        """The other direction. A line that never says agreed is no fix."""
        line = data_check.counts_line({
            "names_total": 3, "names_compared": 3, "names_agreed": 3,
            "names_disagreed": 0, "names_not_checked": 0,
            "conversions_needed": 0})
        self.assertIn("3 agreed", line)
        self.assertNotIn("nothing to compare", line)

    def test_the_parts_add_up_to_the_total(self):
        """A reader of "5 names: 3 agreed, 1 disagreed" was left hunting
        for the fifth name."""
        line = data_check.counts_line({
            "names_total": 5, "names_compared": 4, "names_agreed": 3,
            "names_disagreed": 1, "names_not_checked": 0,
            "names_nothing_to_compare": 1, "conversions_needed": 2})
        self.assertIn("3 agreed, 1 disagreed, 1 single file, 0 not checked",
                      line)

    def test_names_compared_is_derived_when_the_key_is_absent(self):
        """A report written before that key existed, or a caller passing
        only the headline counts, must not be read as "nothing compared"
        while three names plainly agreed."""
        self.assertEqual(4, data_check.names_compared(
            {"names_agreed": 3, "names_disagreed": 1}))
        self.assertIn("3 agreed", data_check.counts_line(
            {"names_total": 4, "names_agreed": 3, "names_disagreed": 1,
             "names_not_checked": 0, "conversions_needed": 0}))

    def test_an_explicit_zero_is_believed_over_the_derived_one(self):
        self.assertEqual(0, data_check.names_compared(
            {"names_compared": 0, "names_agreed": 0, "names_disagreed": 0}))

    def test_nothing_compared_and_nothing_single_still_reads(self):
        """Every name was tried and none could be checked."""
        line = data_check.counts_line({
            "names_total": 2, "names_compared": 0, "names_not_checked": 2,
            "names_nothing_to_compare": 0, "conversions_needed": 1})
        self.assertIn("nothing to compare, 2 not checked", line)

    def test_the_counts_line_adds_the_rare_counts_only_when_non_zero(self):
        base = {"names_total": 4, "names_agreed": 3, "names_disagreed": 1,
                "names_not_checked": 0, "conversions_needed": 0}
        self.assertEqual(data_check.counts_line(base),
                         "4 names: 3 agreed, 1 disagreed, 0 not checked, 0 to convert")
        self.assertEqual(data_check.counts_line(dict(base, formats_not_read=2, duplicate_file_groups=1)),
                         "4 names: 3 agreed, 1 disagreed, 0 not checked, 0 to convert, "
                         "2 formats not read, 1 duplicate file groups")

    def test_equivalence_colours(self):
        self.assertEqual(data_check.equivalence_style(".dta, .sav", ".dta, .sav"), "green")
        self.assertEqual(data_check.equivalence_style(".dta, .sav", ".dta, .sav, .csv"), "yellow")
        self.assertEqual(data_check.equivalence_style("none agree", ".dta, .sav"), "bold red")
        self.assertEqual(data_check.equivalence_style("not compared, only one file", ".dta"), "dim")
        self.assertEqual(data_check.equivalence_style(
            ".dta (Original/x.dta), .dta (Stata/x.dta), .sav", ".dta, .sav"), "green")
        stale = [comparison(file="x.dta", verdict="disagrees", reason="row_count | hard: row_count: 5 vs 4"),
                 comparison(file="x.sav")]
        self.assertEqual(data_check.equivalence_style(".dta (Stata/x.dta), .sav", ".dta, .sav", stale),
                         "yellow")

    def test_the_headline_says_a_word_not_a_json_key(self):
        # ASSERTION ADDED alongside a changed one. The three statuses are
        # JSON keys, and "completed_with_findings" was the first coloured
        # word of the whole run while doc-check printed REVIEW on the same
        # run for the same idea. The keys are untouched in the report.
        self.assertEqual(data_check.STATUS_WORDS["success"], "OK")
        self.assertEqual(data_check.STATUS_WORDS["completed_with_findings"], "REVIEW")
        self.assertEqual(data_check.STATUS_WORDS["no_source_datasets"],
                         "NOTHING DELIVERED")
        for key in data_check.STATUS_STYLES:
            self.assertIn(key, data_check.STATUS_WORDS, key)

    def test_short_words_for_the_screen(self):
        self.assertEqual(data_check.short_equivalence("not compared, only one file", []), "single file")
        self.assertEqual(data_check.short_equivalence("not compared, only one file of this name", []),
                         "single file")
        self.assertEqual(data_check.short_equivalence(".dta, .sav", []), ".dta, .sav")
        self.assertEqual(data_check.short_equivalence("none agree", []), "none agree")
        self.assertEqual(data_check.short_equivalence(
            ".dta (Original/x.dta), .dta (Stata/x.dta), .sav", []), ".dta x2, .sav")

    def test_first_error_falls_back_to_the_readers_exception(self):
        class Cache:
            def profiles(self, path):
                return []

            def error(self, path):
                return "RuntimeError: boom"

        ref = mock.Mock(path=Path("/x/e.sav"))
        self.assertEqual(data_check.first_error(Cache(), ref), "RuntimeError: boom")


class TestHistoryLines(unittest.TestCase):
    """What the data screen says about earlier runs.

    The rule these tests hold: the log explains a refusal that the disk
    cannot explain, and the disk overrules the log about what exists.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.meta = self.tmp / "meta"
        self.survey = self.tmp / "GEO_2024_LFS_V01_M"
        (self.survey / "Data" / "Stata").mkdir(parents=True)
        sys.path.insert(0, str(Path(data_check.__file__).resolve().parents[1]
                               / "readiness"))
        import runlog  # noqa: PLC0415

        self.runlog = runlog

    def log(self, run_id: str):
        return self.runlog.RunLog(self.meta, "data", "GEO_2024_LFS", run_id=run_id)

    def lines(self) -> list[str]:
        return data_check.history_lines(self.meta, self.survey)

    def test_no_log_says_nothing(self) -> None:
        self.assertEqual([], self.lines())

    def test_one_refusal_is_not_worth_a_line(self) -> None:
        """A file refused once is already explained by this run's own
        conversion plan. Only a repeat says something new."""
        self.log("r1").record("not_converted", outcome="skipped",
                              file="Data/Original/notes.xlsx", why="unsupported")
        self.assertEqual([], self.lines())

    def test_a_repeated_refusal_is_reported_with_its_reason(self) -> None:
        for run in ("r1", "r2", "r3"):
            self.log(run).record("not_converted", outcome="skipped",
                                 file="Data/Original/notes.xlsx",
                                 why="unsupported source format")
        line = self.lines()[0]
        self.assertIn("notes.xlsx", line)
        self.assertIn("3 earlier run(s)", line)
        self.assertIn("unsupported source format", line)

    def test_a_conversion_the_disk_lost_is_reported(self) -> None:
        self.log("r1").record("converted_dataset",
                              **{"from": "Data/Original/income.sav",
                                 "to": "Data/Stata/income.dta"})
        line = self.lines()[0]
        self.assertIn("Data/Stata/income.dta", line)
        self.assertIn("the disk is right", line)

    def test_a_conversion_the_disk_still_has_is_quiet(self) -> None:
        """The other direction. A check that only fires is not tested."""
        (self.survey / "Data" / "Stata" / "income.dta").write_text("x")
        self.log("r1").record("converted_dataset",
                              **{"from": "Data/Original/income.sav",
                                 "to": "Data/Stata/income.dta"})
        self.assertEqual([], self.lines())

    def test_no_survey_folder_means_no_claim_about_missing_files(self) -> None:
        self.log("r1").record("converted_dataset",
                              **{"from": "a.sav", "to": "Data/Stata/a.dta"})
        self.assertEqual([], data_check.history_lines(self.meta, None))

    def test_an_unreadable_log_never_reaches_the_screen(self) -> None:
        self.assertEqual([], data_check.history_lines(Path("/no/such/place"),
                                                      self.survey))


if __name__ == "__main__":
    unittest.main()

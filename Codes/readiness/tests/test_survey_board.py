#!/usr/bin/env python3
"""Tests for the survey board.

The board must be read-only, and it must tell the truth in both
directions. The tests here prove four properties:

  * the board writes nothing into any survey, not even a Work folder;
  * a survey with no history reads "never run", never an error;
  * a report file that does not parse reads "unreadable right now",
    because that survey has history and "never run" would deny it;
  * every recorded gate state word is rendered untouched.

Most fixtures write the log lines directly, so a test controls the "at"
stamps. One test writes through runlog.RunLog to prove the board reads
what the real writer produces.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import runlog  # noqa: E402
import survey_board  # noqa: E402


def write_jsonl(path: Path, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(e, ensure_ascii=False) for e in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_entry(check: str, at: str, **details) -> dict:
    entry = {"kind": "run", "check": check, "at": at}
    entry.update({k: v for k, v in details.items() if v is not None})
    return entry


def tree_hash(root: Path) -> str:
    """One hash over every path and every file's bytes under root."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode("utf-8"))
        digest.update(b"|dir|" if path.is_dir() else path.read_bytes())
    return digest.hexdigest()


class BoardTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    # -- fixture builders --------------------------------------------------

    def make_survey(self, name: str, root: Path | None = None,
                    harm: bool = True) -> Path:
        """A bare survey: one *_M child, and one *_A_GLD child when asked."""
        survey = (root or self.tmp) / name
        (survey / f"{name}_v01_M").mkdir(parents=True)
        if harm:
            (survey / f"{name}_v01_A_GLD").mkdir()
        return survey

    def metadata_dir(self, survey: Path) -> Path:
        work = survey_board.resolve_work_folder(survey)
        target = work / survey_board.OUT_DIRNAME / "metadata"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def prep_dir(self, survey: Path) -> Path:
        """The prep folder, where the label completeness reports are.

        CHANGED (2026-09-19, one folder for prep). The fixtures wrote the
        completeness reports into the readiness metadata folder. Prep
        writes them into Work/harmonization-prep now, and the board reads
        them there, so the fixtures write them there.
        """
        work = survey_board.resolve_work_folder(survey)
        target = work / survey_board.PREP_DIRNAME
        target.mkdir(parents=True, exist_ok=True)
        return target

    def docreview_dir(self, survey: Path) -> Path:
        work = survey_board.resolve_work_folder(survey)
        target = work / survey_board.OUT_DIRNAME / "docreview"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def full_survey(self) -> Path:
        """A survey with every report present: the strongest correct row."""
        survey = self.make_survey("THA_2003_LFS-Q1")
        metadata = self.metadata_dir(survey)
        docreview = self.docreview_dir(survey)
        write_jsonl(metadata / "data_log.jsonl", [
            run_entry("Data check", "2026-09-01T10:00:00Z",
                      state="OK", files=3),
        ])
        write_jsonl(metadata / "doc_log.jsonl", [
            run_entry("Doc check", "2026-09-02T10:00:00Z",
                      state="PROCEED", files=7, waived=3),
        ])
        (docreview / "proposed_actions.json").write_text(json.dumps({
            "survey": survey.name, "state": "REVIEW",
            "actions": [{"n": 1, "kind": "convert"},
                        {"n": 2, "kind": "rename"}],
        }), encoding="utf-8")
        (docreview / "doc_check_screen.json").write_text(json.dumps({
            "state": "PROCEED",
            "rows": [{"file": "a.pdf", "action": "HR"},
                     {"file": "b.pdf", "action": "AF"}],
        }), encoding="utf-8")
        (self.prep_dir(survey) / "variable_completeness.json").write_text(
            json.dumps({"counts": {"variables": 61, "unresolved": 5}}),
            encoding="utf-8")
        return survey

    def multi_dataset_survey(self) -> Path:
        """A survey whose completeness reports use the nested layout."""
        survey = self.make_survey("GEO_2024_LFS")
        metadata = self.metadata_dir(survey)
        write_jsonl(metadata / "data_log.jsonl", [
            run_entry("Data check", "2026-08-15T09:00:00Z",
                      state="REVIEW", files=2),
        ])
        nested = self.prep_dir(survey) / "variable_completeness"
        for stem, unresolved in (("lfs461", 27), ("lfs462", 3)):
            target = nested / "Data" / "Stata" / stem
            target.mkdir(parents=True)
            (target / "variable_completeness.json").write_text(json.dumps({
                "counts": {"unresolved": unresolved},
            }), encoding="utf-8")
        return survey

    def rows_for(self, path: Path) -> list[dict[str, str]]:
        return survey_board.build_board([path])


class TestThreeSurveys(BoardTestCase):
    """The proposal's core fixture: three states, three correct rows."""

    def test_three_surveys_render_three_correct_rows(self) -> None:
        self.full_survey()
        self.multi_dataset_survey()
        self.make_survey("ZWE_2019_LFS")  # never run
        rows = self.rows_for(self.tmp)
        self.assertEqual(3, len(rows))
        by_name = {row["survey"]: row for row in rows}

        full = by_name["THA_2003_LFS-Q1"]
        self.assertEqual("OK", full["data"])
        self.assertEqual("PROCEED", full["doc"])
        self.assertEqual("2 proposed, 1 HR", full["actions"])
        self.assertEqual("5 unresolved", full["unresolved"])
        self.assertEqual("3", full["waived"])
        self.assertEqual("2026-09-02", full["activity"])

        multi = by_name["GEO_2024_LFS"]
        self.assertEqual("REVIEW", multi["data"])
        self.assertEqual("never run", multi["doc"])
        self.assertEqual("30 unresolved across 2 datasets",
                         multi["unresolved"])

        bare = by_name["ZWE_2019_LFS"]
        self.assertEqual("never run", bare["data"])
        self.assertEqual("never run", bare["doc"])
        for key in ("actions", "unresolved", "waived", "activity"):
            self.assertEqual("-", bare[key])

    def test_the_rendered_board_carries_every_survey(self) -> None:
        self.full_survey()
        self.multi_dataset_survey()
        self.make_survey("ZWE_2019_LFS")
        text = survey_board.render_board(self.rows_for(self.tmp))
        for name in ("THA_2003_LFS-Q1", "GEO_2024_LFS", "ZWE_2019_LFS"):
            self.assertIn(name, text)
        self.assertIn("never run", text)


class TestReadOnly(BoardTestCase):
    """The board must not change one byte of any survey."""

    def test_the_board_writes_nothing_into_any_survey(self) -> None:
        self.full_survey()
        self.multi_dataset_survey()
        self.make_survey("ZWE_2019_LFS")
        before = tree_hash(self.tmp)
        out = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        with contextlib.redirect_stdout(io.StringIO()):
            code = survey_board.main([str(self.tmp), "--out", str(out)])
        self.assertEqual(0, code)
        self.assertEqual(before, tree_hash(self.tmp))

    def test_a_never_run_survey_gains_no_work_folder(self) -> None:
        # run_readiness.find_work_folder creates Work as a side effect.
        # The board's own resolver must not, or a board pass would write
        # a Work folder into every never-run survey it looks at.
        survey = self.make_survey("ZWE_2019_LFS")
        survey_board.build_board([survey])
        self.assertFalse((survey / "Work").exists())
        harm = survey / "ZWE_2019_LFS_v01_A_GLD"
        self.assertFalse((harm / "Work").exists())


class TestWorkResolver(BoardTestCase):
    """The read-only resolver must pick the folder the pipeline writes."""

    def test_the_last_a_gld_folder_wins_the_sort(self) -> None:
        # find_work_folder takes the LAST _A_GLD child in lexicographic
        # order. The board must read the same folder, so a decoy state in
        # the first folder must lose to the state in the last.
        survey = (self.tmp / "IND_2020_PLFS")
        (survey / "IND_2020_PLFS_v01_M").mkdir(parents=True)
        first = survey / "IND_2020_PLFS_v01_A_GLD"
        last = survey / "IND_2020_PLFS_v02_A_GLD"
        for harm, state in ((first, "REVIEW"), (last, "OK")):
            metadata = harm / "Work" / survey_board.OUT_DIRNAME / "metadata"
            metadata.mkdir(parents=True)
            write_jsonl(metadata / "data_log.jsonl", [
                run_entry("Data check", "2026-09-01T10:00:00Z", state=state),
            ])
        row = survey_board.read_survey(survey)
        self.assertEqual("OK", row["data"])

    def test_stale_metadata_at_the_survey_root_is_noted(self) -> None:
        survey = self.full_survey()
        old = survey / "Work" / survey_board.OUT_DIRNAME / "metadata"
        old.mkdir(parents=True)
        write_jsonl(old / "data_log.jsonl", [
            run_entry("Data check", "2020-01-01T00:00:00Z", state="REVIEW"),
        ])
        row = survey_board.read_survey(survey)
        # The current location wins; the stale one is only noted.
        self.assertEqual("OK", row["data"])
        self.assertIn("stale metadata", row["note"])
        text = survey_board.render_board([row])
        self.assertIn("stale metadata", text)


class TestLogColumns(BoardTestCase):
    """The state columns filter run entries by check name."""

    def test_a_stateless_entry_does_not_blank_the_data_state(self) -> None:
        # The data log holds run entries from more than one check, and an
        # entry can carry no state. The newest run entry without the name
        # filter would blank the data column. The stateless entry here is
        # a conversion; it used to be a Dataset relationships entry,
        # whose check no longer exists.
        survey = self.make_survey("THA_2003_LFS-Q1")
        metadata = self.metadata_dir(survey)
        write_jsonl(metadata / "data_log.jsonl", [
            run_entry("Data check", "2026-09-01T10:00:00Z", state="OK"),
            run_entry("Nesstar conversion", "2026-09-03T10:00:00Z",
                      files=2, issues=1),
        ])
        row = survey_board.read_survey(survey)
        self.assertEqual("OK", row["data"])
        self.assertEqual("2026-09-03", row["activity"])

    def test_gate_state_words_render_untouched(self) -> None:
        survey = self.make_survey("COD_2005_123")
        metadata = self.metadata_dir(survey)
        write_jsonl(metadata / "data_log.jsonl", [
            run_entry("Data check", "2026-09-01T10:00:00Z",
                      state="NOTHING DELIVERED"),
        ])
        write_jsonl(metadata / "doc_log.jsonl", [
            run_entry("Doc check", "2026-09-01T11:00:00Z", state="BLOCKED"),
        ])
        row = survey_board.read_survey(survey)
        self.assertEqual("NOTHING DELIVERED", row["data"])
        self.assertEqual("BLOCKED", row["doc"])
        text = survey_board.render_board([row])
        self.assertIn("NOTHING DELIVERED", text)
        self.assertIn("BLOCKED", text)

    def test_the_board_reads_what_the_real_writer_writes(self) -> None:
        survey = self.make_survey("PHL_2018_LFS")
        metadata = self.metadata_dir(survey)
        runlog.RunLog(metadata, "data", survey.name).record(
            "run", check="Data check", state="OK", files=4)
        runlog.RunLog(metadata, "doc", survey.name).record(
            "run", check="Doc check", state="REVIEW", files=9, waived=2)
        row = survey_board.read_survey(survey)
        self.assertEqual("OK", row["data"])
        self.assertEqual("REVIEW", row["doc"])
        self.assertEqual("2", row["waived"])

    def test_waived_defaults_to_zero_when_the_run_recorded_none(self) -> None:
        survey = self.make_survey("PHL_2018_LFS")
        metadata = self.metadata_dir(survey)
        write_jsonl(metadata / "doc_log.jsonl", [
            run_entry("Doc check", "2026-09-01T10:00:00Z", state="PROCEED"),
        ])
        row = survey_board.read_survey(survey)
        self.assertEqual("0", row["waived"])


class TestUnreadableFiles(BoardTestCase):
    """A truncated report reads "unreadable right now", not "never run"."""

    def test_a_truncated_screen_file_reads_unreadable(self) -> None:
        survey = self.make_survey("THA_2003_LFS-Q1")
        metadata = self.metadata_dir(survey)
        docreview = self.docreview_dir(survey)
        write_jsonl(metadata / "doc_log.jsonl", [
            run_entry("Doc check", "2026-09-01T10:00:00Z", state="PROCEED"),
        ])
        # doc_check_screen.json is written with a plain write_text, so a
        # board pass during a run can see a truncated file.
        (docreview / "doc_check_screen.json").write_text(
            '{"state": "PROCEED", "rows": [', encoding="utf-8")
        row = survey_board.read_survey(survey)
        self.assertEqual("unreadable right now", row["actions"])
        # The log-derived column stays truthful even then.
        self.assertEqual("PROCEED", row["doc"])

    def test_a_truncated_completeness_file_reads_unreadable(self) -> None:
        survey = self.make_survey("THA_2003_LFS-Q1")
        # CHANGED (2026-09-19): the report is in the prep folder.
        (self.prep_dir(survey) / "variable_completeness.json").write_text(
            '{"counts": {"unre', encoding="utf-8")
        row = survey_board.read_survey(survey)
        self.assertEqual("unreadable right now", row["unresolved"])

    def test_a_truncated_investigations_file_reads_unreadable(self) -> None:
        survey = self.make_survey("THA_2003_LFS-Q1")
        metadata = self.metadata_dir(survey)
        (metadata / "merge_investigations.json").write_text(
            "[1, 2", encoding="utf-8")
        row = survey_board.read_survey(survey)
        self.assertEqual("unreadable right now", row["investigations"])


class TestSurveyDetection(BoardTestCase):
    """Containers recurse; a folder that is neither renders nothing."""

    def test_a_two_level_contributor_root_finds_the_surveys(self) -> None:
        root = self.tmp / "510859_AS"
        self.make_survey("THA_2003_LFS-Q1", root=root / "THA")
        self.make_survey("GEO_2024_LFS", root=root / "GEO")
        rows = self.rows_for(root)
        self.assertEqual(["GEO_2024_LFS", "THA_2003_LFS-Q1"],
                         sorted(row["survey"] for row in rows))

    def test_a_country_folder_is_not_a_row(self) -> None:
        root = self.tmp / "510859_AS"
        self.make_survey("THA_2003_LFS-Q1", root=root / "THA")
        rows = self.rows_for(root)
        self.assertEqual(["THA_2003_LFS-Q1"],
                         [row["survey"] for row in rows])

    def test_a_folder_that_is_neither_renders_nothing(self) -> None:
        (self.tmp / "notes" / "old").mkdir(parents=True)
        (self.tmp / "notes" / "readme.txt").write_text("x", encoding="utf-8")
        rows = self.rows_for(self.tmp / "notes")
        self.assertEqual([], rows)
        text = survey_board.render_board(rows)
        self.assertIn("No surveys found", text)

    def test_a_folder_with_only_a_work_child_is_a_survey(self) -> None:
        survey = self.tmp / "half-built"
        (survey / "Work").mkdir(parents=True)
        rows = self.rows_for(survey)
        self.assertEqual(["half-built"], [row["survey"] for row in rows])

    def test_the_depth_cap_stops_the_walk(self) -> None:
        deep = self.tmp / "a" / "b" / "c" / "d"
        self.make_survey("THA_2003_LFS-Q1", root=deep)
        # The survey sits four levels down, one past the cap of three.
        self.assertEqual([], self.rows_for(self.tmp))


class TestActivity(BoardTestCase):
    def test_activity_is_the_newest_log_stamp(self) -> None:
        survey = self.make_survey("THA_2003_LFS-Q1")
        metadata = self.metadata_dir(survey)
        write_jsonl(metadata / "data_log.jsonl", [
            run_entry("Data check", "2026-07-01T10:00:00Z", state="OK"),
        ])
        write_jsonl(metadata / "doc_log.jsonl", [
            run_entry("Doc check", "2026-08-20T10:00:00Z", state="PROCEED"),
        ])
        row = survey_board.read_survey(survey)
        self.assertEqual("2026-08-20", row["activity"])

    def test_activity_falls_back_to_known_file_mtimes(self) -> None:
        survey = self.make_survey("THA_2003_LFS-Q1")
        docreview = self.docreview_dir(survey)
        (docreview / "doc_check_screen.json").write_text(
            json.dumps({"state": "PROCEED", "rows": []}), encoding="utf-8")
        row = survey_board.read_survey(survey)
        self.assertRegex(row["activity"], r"^\d{4}-\d{2}-\d{2}$")


class TestCli(BoardTestCase):
    def test_main_writes_only_board_md_into_out(self) -> None:
        self.full_survey()
        out = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        with contextlib.redirect_stdout(io.StringIO()):
            code = survey_board.main([str(self.tmp), "--out", str(out)])
        self.assertEqual(0, code)
        self.assertEqual(["board.md"], [p.name for p in out.iterdir()])
        text = (out / "board.md").read_text(encoding="utf-8")
        self.assertIn("THA_2003_LFS-Q1", text)
        self.assertIn("as of the last doc run", text)
        self.assertIn("as of the last doc run", text)

    def test_main_accepts_and_ignores_no_chat(self) -> None:
        # The mailbox watcher appends --no-chat to every command it does
        # not know. The board must not crash on it.
        self.full_survey()
        out = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        with contextlib.redirect_stdout(io.StringIO()):
            code = survey_board.main(
                [str(self.tmp), "--out", str(out), "--no-chat"])
        self.assertEqual(0, code)
        self.assertTrue((out / "board.md").is_file())

    def test_a_never_run_survey_is_not_an_error(self) -> None:
        survey = self.make_survey("ZWE_2019_LFS")
        out = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        with contextlib.redirect_stdout(io.StringIO()):
            code = survey_board.main([str(survey), "--out", str(out)])
        self.assertEqual(0, code)
        self.assertIn("never run",
                      (out / "board.md").read_text(encoding="utf-8"))


class TestInvestigationsColumn(BoardTestCase):
    """The merge inv. column counts investigation pairs additively."""

    def test_mixed_outcomes_count_per_pair(self) -> None:
        survey = self.make_survey("PRY_2020_EPH")
        metadata = self.metadata_dir(survey)
        (metadata / "merge_investigations.json").write_text(json.dumps({
            "schema": 1, "investigations": [
                {"pair": "a.dta + b.dta", "hypotheses": [
                    {"outcome": "dead_end"}, {"outcome": "verified"}]},
                {"pair": "a.dta + c.dta", "hypotheses": [
                    {"outcome": "dead_end"}]},
                {"pair": "a.dta + d.dta", "hypotheses": [
                    {"outcome": "not yet run"}]},
            ]}), encoding="utf-8")
        row = survey_board.read_survey(survey)
        self.assertEqual("1 verified, 1 dead-ended, 1 open",
                         row["investigations"])

    def test_a_missing_record_reads_dash(self) -> None:
        survey = self.make_survey("PRY_2020_EPH")
        self.metadata_dir(survey)
        row = survey_board.read_survey(survey)
        self.assertEqual("-", row["investigations"])

    def test_a_truncated_record_reads_unreadable(self) -> None:
        survey = self.make_survey("PRY_2020_EPH")
        metadata = self.metadata_dir(survey)
        (metadata / "merge_investigations.json").write_text(
            '{"investigations": [', encoding="utf-8")
        row = survey_board.read_survey(survey)
        self.assertEqual("unreadable right now", row["investigations"])

    def test_the_rendered_board_carries_the_column(self) -> None:
        survey = self.make_survey("PRY_2020_EPH")
        metadata = self.metadata_dir(survey)
        (metadata / "merge_investigations.json").write_text(json.dumps({
            "schema": 1, "investigations": [
                {"pair": "a.dta + b.dta", "hypotheses": [
                    {"outcome": "verified"}]},
            ]}), encoding="utf-8")
        text = survey_board.render_board(
            survey_board.build_board([survey]))
        self.assertIn("merge inv. [2]", text)
        self.assertIn("1 verified", text)
        self.assertIn("[2] merge investigation pairs", text)


if __name__ == "__main__":
    unittest.main()

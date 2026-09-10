#!/usr/bin/env python3
"""Building the variable profile and the categories profile.

Stata is never launched here. The runner is injected, so every path is
exercised offline, including the ones a real Stata would take minutes to
reach.

The property that matters most: success is decided by the WORKBOOK BEING
THERE, not by an exit code. Stata in batch mode reports 0 for a do-file
that stopped early, so a run that wrote nothing must not be called a
success.
"""
from __future__ import annotations

import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_profiles as bp

STATA = "/somewhere/stata-mp"


class BuildCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.survey = self.tmp / "GEO_2024_LFS"
        self.stata_dir = self.survey / "GEO_2024_LFS_V01_M" / "Data" / "Stata"
        self.stata_dir.mkdir(parents=True)
        for name in ("hh.dta", "persons.dta"):
            (self.stata_dir / name).write_bytes(b"x")
        self.out_root = (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
                         / "Work" / "harmonization-readiness")
        self.out_root.mkdir(parents=True)
        self.calls: list[dict] = []

    def runner(self, writes: bool = True, returncode: int = 0):
        """A stand-in for Stata. Writes the workbook the config asks for."""
        def run(cmd, cwd=None, **kwargs):
            self.calls.append({"cmd": cmd, "cwd": cwd})
            if writes:
                config = Path(cmd[-1]).read_text(encoding="utf-8")
                target = Path(re.search(r'GLDVP_workbook_xlsx "([^"]+)"',
                                        config).group(1))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"a workbook")
            return types.SimpleNamespace(returncode=returncode, stdout="",
                                         stderr="")
        return run

    def build(self, **kwargs):
        return bp.build(self.survey, self.out_root, STATA,
                        runner=self.runner(**kwargs))


class TestReadingTheSurvey(BuildCase):
    def test_it_finds_the_raw_stata_folder(self) -> None:
        self.assertEqual(self.stata_dir, bp.raw_stata_dir(self.survey))

    def test_a_stata_folder_with_no_dta_is_not_the_one(self) -> None:
        empty = self.survey / "other_M" / "Data" / "Stata"
        empty.mkdir(parents=True)
        self.assertEqual(self.stata_dir, bp.raw_stata_dir(self.survey))

    def test_no_datasets_anywhere_is_none(self) -> None:
        for path in self.stata_dir.glob("*.dta"):
            path.unlink()
        self.assertIsNone(bp.raw_stata_dir(self.survey))

    def test_the_file_list_is_sorted_so_a_rebuild_matches(self) -> None:
        (self.stata_dir / "add_1.dta").write_bytes(b"x")
        self.assertEqual(["add_1.dta", "hh.dta", "persons.dta"],
                         bp.raw_files(self.stata_dir))

    def test_the_stub_is_file_safe(self) -> None:
        self.assertEqual("geo_2024_lfs_raw", bp.output_stub(self.survey))
        self.assertEqual("a_b_c_raw", bp.output_stub(Path("/x/a b.c")))


class TestTheStagedCopy(BuildCase):
    def test_the_profiler_code_is_copied_into_the_survey(self) -> None:
        """Its project root is used for the CODE and for the OUTPUT both,
        so pointing it at the repo would write one survey's workbook into
        the checkout."""
        project_root = bp.stage_profiler(self.out_root)
        self.assertTrue((project_root / "do" / "run_all.do").is_file())
        self.assertTrue((project_root / "scripts").is_dir())
        self.assertIn(str(self.out_root), str(project_root))

    def test_a_rebuild_refreshes_the_code(self) -> None:
        project_root = bp.stage_profiler(self.out_root)
        stray = project_root / "do" / "left_over.do"
        stray.write_text("old")
        bp.stage_profiler(self.out_root)
        self.assertFalse(stray.exists())

    def test_a_rebuild_keeps_the_output_folder(self) -> None:
        """A refresh of the CODE must not destroy the workbook a person
        may have open."""
        project_root = bp.stage_profiler(self.out_root)
        (project_root / "output").mkdir()
        (project_root / "output" / "keep.xlsx").write_bytes(b"x")
        bp.stage_profiler(self.out_root)
        self.assertTrue((project_root / "output" / "keep.xlsx").is_file())


class TestTheConfig(BuildCase):
    def config_text(self) -> str:
        self.build()
        return (self.out_root / bp.STAGE_DIRNAME
                / bp.CONFIG_NAME).read_text(encoding="utf-8")

    def test_every_global_the_profiler_reads_is_set(self) -> None:
        text = self.config_text()
        for name in ("GLDVP_project_root", "GLDVP_raw_stata_dir",
                     "GLDVP_output_stub", "GLDVP_workbook_xlsx",
                     "GLDVP_raw_files"):
            self.assertIn(name, text)

    def test_the_paths_are_absolute_so_the_run_does_not_depend_on_cwd(self) -> None:
        for line in self.config_text().splitlines():
            if line.startswith("global GLDVP_project_root"):
                self.assertIn('"/', line)

    def test_the_paths_use_forward_slashes(self) -> None:
        """Stata takes them on Windows too, and a backslash inside a Stata
        string is an escape waiting to happen."""
        self.assertNotIn("\\", self.config_text())

    def test_every_dataset_is_listed_and_quoted(self) -> None:
        text = self.config_text()
        self.assertIn('"hh.dta"', text)
        self.assertIn('"persons.dta"', text)


class TestTheBuild(BuildCase):
    def test_a_workbook_that_appears_is_a_success(self) -> None:
        result = self.build()
        self.assertEqual("built", result["status"])
        self.assertTrue(Path(result["workbook"]).is_file())

    def test_the_workbook_lands_under_the_survey_work_folder(self) -> None:
        """Which is where the label step looks for it."""
        result = self.build()
        self.assertIn(str(self.out_root), result["workbook"])

    def test_a_clean_exit_code_with_no_workbook_is_still_a_failure(self) -> None:
        """Stata in batch mode reports 0 for a do-file that stopped early."""
        result = self.build(writes=False, returncode=0)
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, result["returncode"])

    def test_a_workbook_that_was_not_rewritten_is_reported_stale(self) -> None:
        self.build()
        result = self.build(writes=False)
        self.assertEqual("stale", result["status"])

    def test_no_stata_is_said_plainly_and_nothing_runs(self) -> None:
        result = bp.build(self.survey, self.out_root, "",
                          runner=self.runner())
        self.assertEqual("no_stata", result["status"])
        self.assertEqual([], self.calls)

    def test_no_datasets_is_said_plainly_and_nothing_runs(self) -> None:
        for path in self.stata_dir.glob("*.dta"):
            path.unlink()
        result = self.build()
        self.assertEqual("no_datasets", result["status"])
        self.assertEqual([], self.calls)

    def test_stata_runs_inside_the_staged_copy(self) -> None:
        self.build()
        self.assertEqual(str(self.out_root / bp.STAGE_DIRNAME),
                         self.calls[0]["cwd"])

    def test_it_runs_run_all_with_the_generated_config(self) -> None:
        self.build()
        cmd = self.calls[0]["cmd"]
        self.assertEqual(STATA, cmd[0])
        self.assertEqual(["-b", "do"], cmd[1:3])
        self.assertTrue(cmd[3].endswith("do/run_all.do"), cmd[3])
        self.assertTrue(cmd[4].endswith(bp.CONFIG_NAME), cmd[4])

    def test_the_raw_datasets_are_not_touched(self) -> None:
        """The profiler reads them. Nothing here writes to Data/Stata."""
        before = {p.name: p.read_bytes() for p in self.stata_dir.iterdir()}
        self.build()
        after = {p.name: p.read_bytes() for p in self.stata_dir.iterdir()}
        self.assertEqual(before, after)


class TestStagerSurvivesReadOnly(unittest.TestCase):
    def test_a_read_only_file_in_the_stage_is_replaced(self):
        import stat
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp)
            stale = out_root / build_profiles.STAGE_DIRNAME / "do" / "old"
            stale.mkdir(parents=True)
            held = stale / "readonly.do"
            held.write_text("old code")
            held.chmod(stat.S_IREAD)
            project_root = build_profiles.stage_profiler(out_root)
            self.assertFalse(held.exists(),
                             "the read-only leftover must be replaced")
            self.assertTrue((project_root / "do").is_dir())


if __name__ == "__main__":
    unittest.main()

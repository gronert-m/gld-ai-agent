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
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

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


class TestTemporaryOutputAlias(BuildCase):
    def setUp(self) -> None:
        super().setUp()
        # A separate short path stands in for the Windows drive mapping. The
        # mapper owns physical equivalence; these tests verify path ownership.
        self.alias = self.tmp / "short-output"
        self.project = self.alias / bp.STAGE_DIRNAME

    def assert_durable_config(self):
        text = (self.project / bp.CONFIG_NAME).read_text(encoding="utf-8")
        durable_project = self.out_root / bp.STAGE_DIRNAME
        self.assertIn(f'GLDVP_project_root "{durable_project.as_posix()}"', text)
        workbook = bp.workbook_path(durable_project, bp.output_stub(self.survey))
        self.assertIn(f'GLDVP_workbook_xlsx "{workbook.as_posix()}"', text)
        self.assertIn(f'GLDVP_raw_stata_dir "{self.stata_dir.as_posix()}"', text)
        self.assertNotIn(self.alias.as_posix(), text)

    def assert_runtime_config(self, command):
        runtime = Path(command[-1])
        self.assertTrue(runtime.is_file())
        self.assertTrue(runtime.name.startswith("config-runtime-"))
        self.assertEqual(self.project, runtime.parent)
        text = runtime.read_text(encoding="utf-8")
        self.assertIn(f'GLDVP_project_root "{self.project.as_posix()}"', text)
        workbook = bp.workbook_path(self.project, bp.output_stub(self.survey))
        self.assertIn(f'GLDVP_workbook_xlsx "{workbook.as_posix()}"', text)
        self.assertIn(f'GLDVP_raw_stata_dir "{self.stata_dir.as_posix()}"', text)
        self.assert_durable_config()
        return runtime

    def assert_runtime_removed(self):
        self.assertEqual([], list(self.project.glob("config-runtime-*.do")))
        self.assert_durable_config()

    def test_stata_uses_alias_during_run_and_keeps_durable_config(self):
        runtime_paths = []
        raw_before = {path.name: path.read_bytes() for path in self.stata_dir.iterdir()}

        def run(command, **kwargs):
            runtime = self.assert_runtime_config(command)
            runtime_paths.append(runtime)
            self.assertEqual(str(self.project), kwargs["cwd"])
            self.assertEqual([STATA, "-b", "do", (self.project / "do" / "run_all.do").as_posix()],
                             command[:-1])
            self.assertTrue(kwargs["text"])
            self.assertTrue(kwargs["capture_output"])
            # macOS names its batch log for the config passed to run_all.do.
            runtime.with_suffix(".log").write_text("this run")
            return self.runner()(command, **kwargs)

        result = bp.build(self.survey, self.alias, STATA, runner=run,
                          durable_out_root=self.out_root)

        self.assertEqual("built", result["status"])
        self.assertEqual(str(bp.workbook_path(self.project, bp.output_stub(self.survey))),
                         result["workbook"])
        self.assertEqual(str(runtime_paths[0].with_suffix(".log")), result["log"])
        self.assertTrue(Path(result["log"]).is_file())
        self.assert_runtime_removed()
        self.assertEqual(raw_before, {path.name: path.read_bytes() for path in self.stata_dir.iterdir()})

    def test_failed_stata_still_keeps_durable_config_and_removes_runtime(self):
        def run(command, **kwargs):
            self.assert_runtime_config(command)
            (self.project / "run_all.log").write_text("Windows batch failure")
            return self.runner(writes=False, returncode=1)(command, **kwargs)

        result = bp.build(self.survey, self.alias, STATA, runner=run,
                          durable_out_root=str(self.out_root))

        self.assertEqual("failed", result["status"])
        self.assertEqual(1, result["returncode"])
        self.assertEqual(str(self.project / "run_all.log"), result["log"])
        self.assert_runtime_removed()

    def test_runner_exception_and_timeout_remove_runtime_before_propagating(self):
        for failure in (OSError("could not launch"), subprocess.TimeoutExpired("Stata", 1)):
            with self.subTest(failure=type(failure).__name__):
                def run(command, **kwargs):
                    self.assert_runtime_config(command)
                    raise failure

                with self.assertRaises(type(failure)):
                    bp.build(self.survey, self.alias, STATA, runner=run,
                             durable_out_root=self.out_root)

                self.assert_runtime_removed()

    def test_runtime_write_error_also_removes_temporary_file(self):
        original = bp.write_config

        def write(*args, **kwargs):
            if Path(kwargs["output_path"]).name != bp.CONFIG_NAME:
                raise OSError("runtime config could not be written")
            return original(*args, **kwargs)

        runner = mock.Mock()
        with mock.patch.object(bp, "write_config", side_effect=write), \
                self.assertRaisesRegex(OSError, "runtime config"):
            bp.build(self.survey, self.alias, STATA, runner=runner,
                     durable_out_root=self.out_root)

        runner.assert_not_called()
        self.assert_runtime_removed()

    def test_python_uses_alias_paths_but_never_writes_runtime_config(self):
        def compute(project, raw, stub, workbook, files, log):
            self.assertEqual(self.project, project)
            self.assertEqual(self.stata_dir, raw)
            self.assertEqual(bp.workbook_path(self.project, stub), workbook)
            self.assertEqual(self.project / "logs" / f"{stub}_python_engine.log", log)
            self.assert_durable_config()
            self.assertEqual([], list(self.project.glob("config-runtime-*.do")))
            workbook.parent.mkdir(parents=True)
            workbook.write_bytes(b"Python workbook")
            return None

        engine = types.SimpleNamespace(build_from_datasets=compute)
        with mock.patch.dict(sys.modules, {"python_profiles": engine}):
            result = bp.build(self.survey, self.alias, "", engine="python",
                              durable_out_root=self.out_root)

        self.assertEqual("built", result["status"])
        self.assert_runtime_removed()

    def test_failed_python_keeps_saved_config_canonical(self):
        engine = types.SimpleNamespace(build_from_datasets=mock.Mock(side_effect=RuntimeError("build failed")))
        with mock.patch.dict(sys.modules, {"python_profiles": engine}):
            result = bp.build(self.survey, self.alias, "", engine="python",
                              durable_out_root=self.out_root)

        self.assertEqual("failed", result["status"])
        self.assertIn("build failed", result["reason"])
        self.assert_runtime_removed()

    def test_runtime_batch_log_search_ignores_a_previous_config_log(self):
        self.project.mkdir(parents=True)
        (self.project / "config.log").write_text("old canonical-config run")
        runtime = self.project / "config-runtime-unique.do"
        self.assertIsNone(bp._stata_batch_log(self.project, runtime))
        runtime.with_suffix(".log").write_text("current alias run")
        self.assertEqual(runtime.with_suffix(".log"), bp._stata_batch_log(self.project, runtime))


class TestStagerSurvivesReadOnly(unittest.TestCase):
    def test_a_read_only_file_in_the_stage_is_replaced(self):
        import stat
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp)
            stale = out_root / bp.STAGE_DIRNAME / "do" / "old"
            stale.mkdir(parents=True)
            held = stale / "readonly.do"
            held.write_text("old code")
            held.chmod(stat.S_IREAD)
            project_root = bp.stage_profiler(out_root)
            self.assertFalse(held.exists(),
                             "the read-only leftover must be replaced")
            self.assertTrue((project_root / "do").is_dir())


if __name__ == "__main__":
    unittest.main()

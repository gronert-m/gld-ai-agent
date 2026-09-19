#!/usr/bin/env python3
"""Building the variable profile and the categories profile.

Stata is never launched here. The runner is injected, so every path is
exercised offline, including the ones a real Stata would take minutes to
reach.

Python builds require a receipt from the current call with matching output
hashes. Tests of the retained Stata compatibility path select it explicitly.
"""
from __future__ import annotations

import hashlib
import json
import os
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
# The batch flag, stated from the platform rule itself: Windows /e exits
# unattended, and /b would stop on a dialog until a person clicks OK.
BATCH_FLAG = "/e" if os.name == "nt" else "-b"


def write_python_receipt(project, raw, stub, workbook, files, build_id, *, fresh_workbook=False):
    """A fake producer's complete artifact set for orchestration-only tests."""
    artifacts = {f"output/{workbook.name}": hashlib.sha256(workbook.read_bytes()).hexdigest()}
    for folder, name in (
        ("csv", f"{stub}_variable_profile_combined.csv"),
        ("categorical_csv", f"{stub}_categorical_breakdown_combined.csv"),
        ("candidate_csv", f"{stub}_gld_candidate_mapping.csv"),
        ("candidate_xlsx", f"{stub}_gld_candidate_mapping.xlsx"),
    ):
        relative = f"output/builds/{build_id}/{folder}/{name}"
        path = project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture artifact")
        artifacts[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = {
        "schema_version": 2, "state": "complete", "build_id": build_id,
        "fresh_workbook": fresh_workbook,
        "workbook": workbook.name,
        "workbook_sha256": artifacts[f"output/{workbook.name}"],
        "inputs": [{"name": name, "sha256": hashlib.sha256((raw / name).read_bytes()).hexdigest()}
                   for name in files],
        "artifacts": artifacts,
    }
    path = project / "output" / f"{stub}_build.json"
    path.write_text(json.dumps(receipt))
    return path, receipt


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
                        runner=self.runner(**kwargs), engine="stata")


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
                          runner=self.runner(), engine="stata")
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
        self.assertEqual([BATCH_FLAG, "do"], cmd[1:3])
        self.assertTrue(cmd[3].endswith("do/run_all.do"), cmd[3])
        self.assertTrue(cmd[4].endswith(bp.CONFIG_NAME), cmd[4])

    def test_the_run_goes_through_the_windows_batch_rule(self) -> None:
        """The call site uses the rule, not a literal: forcing the Windows
        branch makes the real build launch /e."""
        real = bp.stata_batch_command
        with mock.patch.object(
                bp, "stata_batch_command",
                side_effect=lambda exe, *a, **k: real(exe, *a, platform="nt")):
            self.build()
        self.assertEqual(["/e", "do"], self.calls[0]["cmd"][1:3])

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
            self.assertEqual([STATA, BATCH_FLAG, "do", (self.project / "do" / "run_all.do").as_posix()],
                             command[:-1])
            self.assertTrue(kwargs["text"])
            self.assertTrue(kwargs["capture_output"])
            # macOS names its batch log for the config passed to run_all.do.
            runtime.with_suffix(".log").write_text("this run")
            return self.runner()(command, **kwargs)

        result = bp.build(self.survey, self.alias, STATA, runner=run,
                          engine="stata", durable_out_root=self.out_root)

        self.assertEqual("built", result["status"])
        durable_project = self.out_root / bp.STAGE_DIRNAME
        self.assertEqual(str(bp.workbook_path(durable_project, bp.output_stub(self.survey))),
                         result["workbook"])
        self.assertEqual(str(durable_project / runtime_paths[0].with_suffix(".log").name), result["log"])
        self.assertTrue(runtime_paths[0].with_suffix(".log").is_file())
        self.assert_runtime_removed()
        self.assertEqual(raw_before, {path.name: path.read_bytes() for path in self.stata_dir.iterdir()})

    def test_failed_stata_still_keeps_durable_config_and_removes_runtime(self):
        def run(command, **kwargs):
            self.assert_runtime_config(command)
            (self.project / "run_all.log").write_text("Windows batch failure")
            return self.runner(writes=False, returncode=1)(command, **kwargs)

        result = bp.build(self.survey, self.alias, STATA, runner=run,
                          engine="stata", durable_out_root=str(self.out_root))

        self.assertEqual("failed", result["status"])
        self.assertEqual(1, result["returncode"])
        self.assertEqual(str(self.out_root / bp.STAGE_DIRNAME / "run_all.log"), result["log"])
        self.assertNotIn(str(self.alias), result["reason"])
        self.assert_runtime_removed()

    def test_runner_exception_and_timeout_remove_runtime_before_propagating(self):
        for failure in (OSError("could not launch"), subprocess.TimeoutExpired("Stata", 1)):
            with self.subTest(failure=type(failure).__name__):
                def run(command, **kwargs):
                    self.assert_runtime_config(command)
                    raise failure

                with self.assertRaises(type(failure)):
                    bp.build(self.survey, self.alias, STATA, runner=run,
                             engine="stata", durable_out_root=self.out_root)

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
                     engine="stata", durable_out_root=self.out_root)

        runner.assert_not_called()
        self.assert_runtime_removed()

    def test_python_uses_alias_paths_but_never_writes_runtime_config(self):
        def compute(project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False, public_text=str):
            self.assertEqual(self.project, project)
            self.assertEqual(self.stata_dir, raw)
            self.assertEqual(bp.workbook_path(self.project, stub), workbook)
            self.assertEqual(self.project / "logs" / f"{stub}_python_engine.log", log)
            self.assert_durable_config()
            self.assertEqual([], list(self.project.glob("config-runtime-*.do")))
            workbook.parent.mkdir(parents=True)
            workbook.write_bytes(b"Python workbook")
            write_python_receipt(project, raw, stub, workbook, files, build_id,
                             fresh_workbook=fresh_workbook)
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(public_text(f"Built {workbook}"))
            return None

        engine = types.SimpleNamespace(build_from_datasets=compute)
        with mock.patch.dict(sys.modules, {"python_profiles": engine}):
            result = bp.build(self.survey, self.alias, "", engine="python",
                              durable_out_root=self.out_root)

        self.assertEqual("built", result["status"])
        self.assertEqual(str(bp.workbook_path(self.out_root / bp.STAGE_DIRNAME, bp.output_stub(self.survey))), result["workbook"])
        for field in ("workbook", "log", "receipt"):
            self.assertTrue(Path(result[field]).is_relative_to(self.out_root))
            self.assertNotIn(str(self.alias), result[field])
        self.assert_runtime_removed()

    def test_failed_python_keeps_saved_config_canonical(self):
        engine = types.SimpleNamespace(build_from_datasets=mock.Mock(side_effect=RuntimeError(f"build failed: {self.project / 'output'}")))
        with mock.patch.dict(sys.modules, {"python_profiles": engine}):
            result = bp.build(self.survey, self.alias, "", engine="python",
                              durable_out_root=self.out_root)

        self.assertEqual("failed", result["status"])
        self.assertIn("build failed", result["reason"])
        self.assertNotIn(str(self.alias), result["reason"])
        self.assertIn(str(self.out_root), result["reason"])
        self.assert_runtime_removed()

    def test_receipt_validation_error_uses_durable_path(self):
        engine = types.SimpleNamespace(build_from_datasets=lambda *args, **kwargs: "")
        failure = OSError(f"Cannot read {self.project / 'output' / 'receipt.json'}")
        with mock.patch.dict(sys.modules, {"python_profiles": engine}), \
                mock.patch.object(bp, "_validate_python_receipt", side_effect=failure):
            result = bp.build(self.survey, self.alias, "", durable_out_root=self.out_root)
        self.assertEqual("failed", result["status"])
        self.assertIn(str(self.out_root), result["reason"])
        self.assertNotIn(str(self.alias), result["reason"])
        self.assert_runtime_removed()

    def test_runtime_batch_log_search_ignores_a_previous_config_log(self):
        self.project.mkdir(parents=True)
        (self.project / "config.log").write_text("old canonical-config run")
        runtime = self.project / "config-runtime-unique.do"
        self.assertIsNone(bp._stata_batch_log(self.project, runtime))
        runtime.with_suffix(".log").write_text("current alias run")
        self.assertEqual(runtime.with_suffix(".log"), bp._stata_batch_log(self.project, runtime))


class TestPythonBuildReceipt(BuildCase):
    def producer(self, project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False):
        workbook.parent.mkdir(parents=True, exist_ok=True)
        workbook.write_bytes(b"current workbook")
        write_python_receipt(project, raw, stub, workbook, files, build_id,
                             fresh_workbook=fresh_workbook)
        return ""

    def python_build(self, producer=None, **options):
        selected = producer or self.producer
        module = types.SimpleNamespace(build_from_datasets=selected)
        runner = mock.Mock(side_effect=AssertionError("Stata must not run"))
        with mock.patch.dict(sys.modules, {"python_profiles": module}):
            result = bp.build(self.survey, self.out_root, STATA,
                              runner=runner, **options)
        runner.assert_not_called()
        return result

    def test_default_and_auto_select_python_even_when_stata_is_available(self):
        for options in ({}, {"engine": "auto"}):
            with self.subTest(options=options):
                result = self.python_build(**options)
                self.assertEqual("built", result["status"], result["reason"])
                self.assertEqual("python", result["engine"])
                receipt = json.loads(Path(result["receipt"]).read_text())
                self.assertEqual(result["build_id"], receipt["build_id"])

    def test_default_python_build_does_not_require_a_stata_argument(self):
        module = types.SimpleNamespace(build_from_datasets=self.producer)
        with mock.patch.dict(sys.modules, {"python_profiles": module}):
            result = bp.build(self.survey, self.out_root)
        self.assertEqual("built", result["status"], result["reason"])
        self.assertEqual("python", result["engine"])

    def test_fresh_workbook_mode_is_forwarded_and_reported(self):
        producer = mock.Mock(wraps=self.producer)
        result = self.python_build(producer, fresh_workbook=True)
        self.assertEqual("built", result["status"], result["reason"])
        self.assertIs(True, producer.call_args.kwargs["fresh_workbook"])
        self.assertIs(True, result["fresh_workbook"])
        self.assertEqual("fresh", result["workbook_mode"])

    def test_receipt_must_confirm_requested_fresh_mode(self):
        def ignoring_fresh(*args, **kwargs):
            kwargs["fresh_workbook"] = False
            return self.producer(*args, **kwargs)
        result = self.python_build(ignoring_fresh, fresh_workbook=True)
        self.assertEqual("failed", result["status"])
        self.assertIn("different workbook refresh mode", result["reason"])

    def test_fresh_workbook_is_not_silently_ignored_by_legacy_stata(self):
        result = self.python_build(engine="stata", fresh_workbook=True)
        self.assertEqual("failed", result["status"])
        self.assertIn("requires the Python", result["reason"])

    def test_valid_current_receipt_does_not_depend_on_workbook_mtime(self):
        old = self.python_build()
        book = Path(old["workbook"])
        before = book.stat()

        def build_with_same_timestamp(*args, **kwargs):
            self.producer(*args, **kwargs)
            os.utime(book, ns=(before.st_atime_ns, before.st_mtime_ns))
            return ""

        current = self.python_build(build_with_same_timestamp)

        self.assertEqual("built", current["status"], current["reason"])
        self.assertNotEqual(old["build_id"], current["build_id"])

    def test_previous_workbook_and_receipt_cannot_prove_this_call_succeeded(self):
        previous = self.python_build()
        book = Path(previous["workbook"])
        old_bytes = book.read_bytes()
        old_receipt = Path(previous["receipt"]).read_bytes()

        result = self.python_build(lambda *args, **kwargs: "")

        self.assertEqual("failed", result["status"])
        self.assertIn("does not complete this build", result["reason"])
        self.assertEqual(old_bytes, book.read_bytes())
        self.assertEqual(old_receipt, Path(previous["receipt"]).read_bytes())

    def test_workbook_without_receipt_is_not_success(self):
        def write_only_workbook(project, raw, stub, workbook, files, log, **kwargs):
            workbook.parent.mkdir(parents=True, exist_ok=True)
            workbook.write_bytes(b"a workbook exists")
            return ""

        result = self.python_build(write_only_workbook)
        self.assertEqual("failed", result["status"])
        self.assertIn("no completion receipt", result["reason"])

    def test_failure_reason_is_preserved_and_does_not_fall_back(self):
        previous = self.python_build()
        before = Path(previous["workbook"]).read_bytes()
        reason = "duplicate review identity in categorical_values: ('data.dta', 'q1', '1')"

        result = self.python_build(lambda *args, **kwargs: reason)

        self.assertEqual("failed", result["status"])
        self.assertEqual(reason, result["reason"])
        self.assertEqual(before, Path(previous["workbook"]).read_bytes())

    def test_producer_exception_is_a_failed_build(self):
        result = self.python_build(mock.Mock(side_effect=OSError("workbook locked")))
        self.assertEqual("failed", result["status"])
        self.assertIn("OSError: workbook locked", result["reason"])

    def test_malformed_or_mismatched_receipts_are_refused(self):
        variants = {
            "schema": lambda receipt: receipt.update(schema_version=1),
            "state": lambda receipt: receipt.update(state="running"),
            "id": lambda receipt: receipt.update(build_id="previous-build"),
            "workbook": lambda receipt: receipt.update(workbook="other.xlsx"),
            "workbook hash": lambda receipt: receipt.update(workbook_sha256="0" * 64),
            "input omission": lambda receipt: receipt["inputs"].pop(),
            "input duplicate": lambda receipt: receipt["inputs"].__setitem__(1, receipt["inputs"][0]),
            "input hash": lambda receipt: receipt["inputs"][0].update(sha256="invalid"),
            "extra artifact": lambda receipt: receipt["artifacts"].update({"../outside.csv": "0" * 64}),
            "missing artifact": lambda receipt: receipt["artifacts"].pop(next(iter(receipt["artifacts"]))),
        }
        for name, alter in variants.items():
            with self.subTest(name=name):
                def produce(project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False):
                    self.producer(project, raw, stub, workbook, files, log, build_id=build_id)
                    path = project / "output" / f"{stub}_build.json"
                    receipt = json.loads(path.read_text())
                    alter(receipt)
                    path.write_text(json.dumps(receipt))
                    return ""

                result = self.python_build(produce)
                self.assertEqual("failed", result["status"])
                self.assertIn("could not be verified", result["reason"])

    def test_every_declared_artifact_hash_is_checked(self):
        for index in range(5):
            with self.subTest(artifact=index):
                def produce(project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False):
                    self.producer(project, raw, stub, workbook, files, log, build_id=build_id)
                    receipt = json.loads((project / "output" / f"{stub}_build.json").read_text())
                    path = project / list(receipt["artifacts"])[index]
                    path.write_bytes(b"changed after publication")
                    return ""

                result = self.python_build(produce)
                self.assertEqual("failed", result["status"])
                self.assertIn("artifact is missing or changed", result["reason"])

    def test_artifact_symlink_outside_output_is_refused(self):
        def produce(project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False):
            self.producer(project, raw, stub, workbook, files, log, build_id=build_id)
            receipt = json.loads((project / "output" / f"{stub}_build.json").read_text())
            path = project / list(receipt["artifacts"])[1]
            outside = self.tmp / "external.csv"
            outside.write_bytes(path.read_bytes())
            path.unlink()
            try:
                path.symlink_to(outside)
            except OSError:
                self.skipTest("file symlinks unavailable")
            return ""

        result = self.python_build(produce)
        self.assertEqual("failed", result["status"])
        self.assertIn("outside the output folder", result["reason"])

    def test_a_long_windows_path_is_not_read_as_outside(self):
        r"""The laptop failure of 2026-09-18 on THA_2003_LFS-Q1.

        Windows returns a resolved path longer than 260 characters with the
        \\?\ prefix when long-path support is off, and the shorter output
        folder without it. The artifacts five levels below the folder then
        read as outside it, and the build is refused although nothing is
        wrong. This makes every resolved path below the build folder come
        back with the prefix, the way the laptop does.
        """
        real_resolve = Path.resolve

        def windows_resolve(path, strict=False):
            answer = real_resolve(path, strict=strict)
            if "builds" in answer.parts or answer.name.endswith("_build.json"):
                return Path("\\\\?\\" + str(answer))
            return answer

        with mock.patch.object(Path, "resolve", windows_resolve):
            result = self.python_build()
        self.assertEqual("built", result["status"], result.get("reason"))

    def test_a_long_path_link_outside_the_output_is_still_refused(self):
        """The other direction: removing the prefix must not let a link
        that really leaves the output folder through."""
        real_resolve = Path.resolve

        def produce(project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False):
            self.producer(project, raw, stub, workbook, files, log, build_id=build_id)
            receipt = json.loads((project / "output" / f"{stub}_build.json").read_text())
            path = project / list(receipt["artifacts"])[1]
            outside = self.tmp / "external.csv"
            outside.write_bytes(path.read_bytes())
            path.unlink()
            try:
                path.symlink_to(outside)
            except OSError:
                self.skipTest("file symlinks unavailable")
            return ""

        def windows_resolve(path, strict=False):
            answer = real_resolve(path, strict=strict)
            return Path("\\\\?\\" + str(answer)) if answer.name == "external.csv" else answer

        with mock.patch.object(Path, "resolve", windows_resolve):
            result = self.python_build(produce)
        self.assertEqual("failed", result["status"])
        self.assertIn("outside the output folder", result["reason"])

    def test_receipt_symlink_outside_output_is_refused(self):
        def produce(project, raw, stub, workbook, files, log, *, build_id, fresh_workbook=False):
            self.producer(project, raw, stub, workbook, files, log, build_id=build_id)
            receipt = project / "output" / f"{stub}_build.json"
            external = self.tmp / "external-receipt.json"
            external.write_bytes(receipt.read_bytes())
            receipt.unlink()
            try:
                receipt.symlink_to(external)
            except OSError:
                self.skipTest("file symlinks unavailable")
            return ""

        result = self.python_build(produce)
        self.assertEqual("failed", result["status"])
        self.assertIn("receipt resolves outside", result["reason"])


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


class TestTheBatchCommand(unittest.TestCase):
    """Windows must never launch /b, which waits for a click."""

    def test_windows_exits_unattended(self) -> None:
        self.assertEqual(["stata.exe", "/e", "do", "a.do", "b.do"],
                         bp.stata_batch_command("stata.exe", "a.do", "b.do",
                                                platform="nt"))

    def test_other_platforms_keep_dash_b(self) -> None:
        self.assertEqual(["stata", "-b", "do", "a.do"],
                         bp.stata_batch_command("stata", "a.do",
                                                platform="posix"))


if __name__ == "__main__":
    unittest.main()

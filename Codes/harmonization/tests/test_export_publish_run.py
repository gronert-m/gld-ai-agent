"""The do-file goes to Programs, and Stata makes the harmonized data there.

Each survey, dataset, name and number in this file is INVENTED. The tests
of the class RealStataTests run real Stata, and only when GLD_STATA_EXE is
set. The other tests use a small script that plays Stata, so they run on
each machine. No test calls a model.
"""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import pandas as pd

import export_do
import export_run
import export_verify
import plan_page
import readiness_chat


def write_dta(path: Path, rows: int) -> None:
    """A small INVENTED dataset with ``rows`` rows and one column."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"invented": [float(n) for n in range(rows)]}).to_stata(
        path, write_index=False, version=118)


def said(lines) -> str:
    """The screen lines as one text, with the wrapped lines joined."""
    return " ".join(" ".join(lines).split())


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"),
                     "Set GLD_STATA_EXE for the run of the do-file in Programs")
class RealStataTests(unittest.TestCase):
    """export_run.run with real Stata on the INVENTED survey of test_export_do."""

    def setUp(self):
        from test_export_do import ExportTests
        ExportTests.setUpClass()
        self.addCleanup(ExportTests.tearDownClass)
        self.cases = ExportTests
        self.result = ExportTests.result
        self.output = Path(self.result.output_dirs[-1])
        self.data = self.output / (self.result.programs_path.stem + ".dta")

    def export(self, result=None):
        result = result or self.result
        lines = []
        screen = plan_page.Screen(say=lines.append, plain=True,
            ask=lambda _: self.fail("The export must ask no question."))
        with mock.patch.object(export_do, "export_survey", return_value=result), \
                mock.patch.object(readiness_chat, "build_runner",
                                  side_effect=AssertionError("no model request")), \
                mock.patch("builtins.input", side_effect=AssertionError("no question")):
            status = export_run.run(result.survey, screen, stata_exe=os.environ["GLD_STATA_EXE"])
        return status, lines

    def same_name(self) -> list[str]:
        return sorted(path.name for path in self.output.iterdir()
                      if path.name.casefold() == self.data.name.casefold())

    def test_the_run_makes_the_data_and_a_second_run_replaces_both_files(self):
        self.assertEqual("Data", self.output.parent.name)
        self.assertFalse(self.data.exists())
        status, lines = self.export()
        self.assertEqual(0, status, "\n".join(lines))
        program = self.result.programs_path
        self.assertEqual(self.result.path.read_bytes(), program.read_bytes())
        self.assertEqual([self.data.name], self.same_name())
        made, _ = export_verify._read(self.data)
        checked = json.loads(self.result.path.with_suffix(".verification.json").read_text())
        self.assertEqual(checked["rows"], len(made))
        # The lines of the first screen of the mockup, in their order.
        start = lines.index("Saving in Programs folder…")
        self.assertEqual(f"Do-file ready: {program}", lines[start + 1])
        self.assertEqual("Making the harmonized data in Data/Harmonized…", lines[start + 2])
        log = self.result.path.parent / export_verify.HARMONIZED_FOLDER / "run.log"
        self.assertEqual(f"Stata log: {log}", lines[start + 3])
        self.assertTrue(log.is_file())
        rows = f"{len(made):,} row" + ("" if len(made) == 1 else "s")
        columns = f"{len(made.columns):,} columns"
        self.assertEqual(f"Harmonized data ready: {self.data} ({rows}, {columns})", lines[-1])
        self.assertNotIn("flag", said(lines[start:]))
        self.assertFalse(list(program.parent.glob("*.log")))

        # The second run. Programs holds an INVENTED old program, and
        # Data/Harmonized holds an INVENTED old dataset with one row.
        program.write_text("* an invented old program\n", encoding="utf-8")
        write_dta(self.data, 1)
        status, lines = self.export()
        self.assertEqual(0, status, "\n".join(lines))
        self.assertEqual(self.result.path.read_bytes(), program.read_bytes())
        self.assertEqual([self.data.name], self.same_name())
        again, _ = export_verify._read(self.data)
        self.assertEqual(len(made), len(again))
        start = lines.index("Saving in Programs folder…")
        self.assertEqual(f"flag  Programs had {program.name}. The new do-file replaced it.",
                         lines[start + 1])
        self.assertEqual(f"Do-file ready: {program}", lines[start + 2])
        self.assertEqual("Making the harmonized data in Data/Harmonized…", lines[start + 3])
        self.assertEqual(f"flag  Data/Harmonized had {self.data.name}. The new data replaced it.",
                         lines[start + 5])
        self.assertTrue(lines[-1].startswith(f"Harmonized data ready: {self.data} ("))
        events = [json.loads(line) for line in
                  (self.result.path.parent.parent / "run.jsonl").read_text().splitlines()]
        self.assertEqual("published", events[-1]["event"])
        receipt = json.loads((log.parent / "run.json").read_text())
        self.assertEqual(("passed", [self.data.name]), (receipt["status"], receipt["replaced"]))

    def test_a_failed_stata_run_keeps_the_do_file_and_the_old_data(self):
        # Data/Harmonized and its INVENTED old dataset are read-only, so the
        # save of the do-file fails in Stata.
        write_dta(self.data, 1)
        old = self.data.read_bytes()
        modes = [(path, stat.S_IMODE(path.stat().st_mode)) for path in (self.data, self.output)]
        for path, mode in modes:
            os.chmod(path, mode & ~0o222)
            self.addCleanup(os.chmod, path, mode)
        status, lines = self.export()
        self.assertEqual(2, status, "\n".join(lines))
        self.assertEqual(self.result.path.read_bytes(), self.result.programs_path.read_bytes())
        self.assertEqual(old, self.data.read_bytes())
        self.assertIn("Making the harmonized data in Data/Harmonized…", lines)
        text = said(lines)
        self.assertRegex(text, r"flag Stata stopped with r\(\d+\) in the do-file in Programs, so no "
                               r"new harmonized data was made\. The do-file stays in Programs\. "
                               r"The log names the line\.$")
        self.assertNotIn("Harmonized data ready", text)

    def test_a_draft_and_a_fallback_name_stay_in_work(self):
        draft = replace(self.result, status="draft")
        status, lines = self.export(draft)
        self.assertEqual(2, status, "\n".join(lines))
        self.assertIn("The draft stays in Work", said(lines))
        from test_export_do import no_standard_name
        with no_standard_name():
            fallback = export_do.export_survey(self.cases.fixture.survey)
        self.assertTrue(fallback.name_flag)
        status, lines = self.export(fallback)
        self.assertEqual(2, status, "\n".join(lines))
        self.assertIn("flag " + export_run.NAME_STAYS, said(lines))
        for text in ("Saving in Programs folder", "Making the harmonized data"):
            self.assertNotIn(text, said(lines))
        programs = self.result.programs_path.parent
        self.assertFalse(programs.exists() and any(programs.iterdir()))
        self.assertFalse(self.data.exists())


FAKE_STATA = """#!{python} -B
# A script that plays Stata for the tests. It writes run.log in its folder
# and, when FAKE_STATA_SAVE names a file, copies FAKE_STATA_FROM there.
import os
import shutil
with open("run.log", "w") as log:
    log.write(os.environ.get("FAKE_STATA_LOG", "end of do-file") + "\\n")
target = os.environ.get("FAKE_STATA_SAVE")
if target:
    shutil.copyfile(os.environ["FAKE_STATA_FROM"], target)
"""


class MadeDataTests(unittest.TestCase):
    """export_verify.make_harmonized with the script that plays Stata."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.survey = root / "TST_2026_LFS" / "TST_2026_LFS_V01_M_V01_A_GLD"
        self.output = self.survey / "Data" / "Harmonized"
        iteration = self.survey / "Work" / "harmonization" / "full-test-run" / "run" / "iteration-001"
        iteration.mkdir(parents=True)
        self.output.mkdir(parents=True)
        name = "TST_2026_LFS_V01_M_V01_A_GLD_ALL"
        self.program = self.survey / "Programs" / f"{name}.do"
        self.program.parent.mkdir()
        self.program.write_text("\n".join([
            "clear", f'local path_output "{self.output.as_posix()}"',
            f'local out_file "{name}.dta"', ""]), encoding="utf-8")
        candidate = iteration / self.program.name
        candidate.write_bytes(self.program.read_bytes())
        candidate.with_suffix(".verification.json").write_text(json.dumps(
            {"status": "passed",
             "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest()}))
        self.result = SimpleNamespace(path=candidate, survey=self.survey)
        self.new = root / "new.dta"
        write_dta(self.new, 4)
        self.exe = root / "fake-stata"
        self.exe.write_text(FAKE_STATA.format(python=sys.executable), encoding="utf-8")
        self.exe.chmod(0o755)
        self.folder = iteration / export_verify.HARMONIZED_FOLDER

    def make(self, log="end of do-file", save: Path | None = None) -> dict:
        settings = {"FAKE_STATA_LOG": log, "FAKE_STATA_FROM": str(self.new),
                    "FAKE_STATA_SAVE": str(save) if save else ""}
        seen = []
        with mock.patch.dict(os.environ, settings):
            made = export_verify.make_harmonized(self.result, self.program, str(self.exe),
                                                 before_stata=seen.append)
        made["seen"] = seen
        return made

    def test_the_new_data_passes_with_its_counts(self):
        made = self.make(save=self.output / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta")
        self.assertEqual("passed", made["status"], made)
        self.assertEqual((4, 1, []), (made["rows"], made["columns"], made["replaced"]))
        self.assertEqual([str(self.folder / "run.log")], [info["log_path"] for info in made["seen"]])
        self.assertEqual(f'do "{self.program.as_posix()}"\n', (self.folder / "run.do").read_text())

    def test_an_old_file_in_another_letter_case_is_replaced_and_one_file_stays(self):
        old = self.output / "tst_2026_lfs_v01_m_v01_a_gld_all.dta"
        write_dta(old, 1)
        made = self.make(save=self.output / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta")
        self.assertEqual("passed", made["status"], made)
        self.assertEqual([old.name], made["replaced"])
        names = [path.name for path in self.output.iterdir()]
        self.assertEqual(1, len(names))
        self.assertEqual(old.name.casefold(), names[0].casefold())
        self.assertEqual(4, made["rows"])

    def test_a_stata_error_is_a_flag_and_the_old_data_stays(self):
        old = self.output / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta"
        write_dta(old, 1)
        before = old.read_bytes()
        made = self.make(log="file not found\nr(601);\n\nend of do-file\nr(601);")
        self.assertEqual("failed", made["status"])
        self.assertEqual(export_verify.STATA_STOPPED_FLAG.format(code=601), made["flag"])
        self.assertEqual(before, old.read_bytes())
        self.assertTrue(self.program.is_file())

    def test_no_new_file_is_a_flag(self):
        # The old file stays the same, so it is not the new data.
        write_dta(self.output / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta", 1)
        made = self.make()
        self.assertEqual(export_verify.NO_DATA_FLAG.format(
            name="TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta"), made["flag"])
        made = self.make(save=self.output / "other.dta")
        self.assertEqual("failed", made["status"])

    def test_changed_bytes_or_an_outside_folder_start_no_stata(self):
        checked = self.program.read_text()
        self.program.write_text(checked + "* an invented change\n")
        made = self.make(save=self.output / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta")
        self.assertEqual(export_verify.CHANGED_FLAG, made["flag"])
        self.assertEqual([], made["seen"])
        outside = self.survey.parent / "Elsewhere"
        text = checked.replace(self.output.as_posix(), outside.as_posix())
        self.program.write_text(text)
        self.result.path.write_text(text)
        self.result.path.with_suffix(".verification.json").write_text(json.dumps(
            {"candidate_sha256": hashlib.sha256(text.encode()).hexdigest()}))
        made = self.make(save=outside / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta")
        self.assertEqual(export_verify.OUTSIDE_FLAG, made["flag"])
        self.assertEqual([], made["seen"])
        self.assertFalse(outside.exists())

    def test_a_link_in_the_output_folder_starts_no_stata(self):
        target = self.survey / "Data" / "Elsewhere"
        target.mkdir()
        self.output.rmdir()
        self.output.symlink_to(target, target_is_directory=True)
        made = self.make(save=self.output / "TST_2026_LFS_V01_M_V01_A_GLD_ALL.dta")
        self.assertEqual(export_verify.OUTSIDE_FLAG, made["flag"])
        self.assertEqual([], list(target.iterdir()))

    def test_a_missing_stata_is_a_flag(self):
        made = export_verify.make_harmonized(self.result, self.program,
                                             str(self.survey / "no-stata"))
        self.assertEqual(export_verify.NOT_STARTED_FLAG, made["flag"])


class ScreenTests(unittest.TestCase):
    """The lines of export_run for a failed run of the do-file in Programs."""

    def test_a_failed_run_shows_one_flag_and_gives_2(self):
        lines = []
        screen = plan_page.Screen(say=lines.append, plain=True)
        failed = {"status": "failed", "flag": export_verify.STATA_STOPPED_FLAG.format(code=601)}

        def make(_result, _program, **options):
            options["before_stata"]({"log_path": "/invented/run.log"})
            return failed
        with mock.patch.object(export_verify, "make_harmonized", side_effect=make):
            code = export_run._harmonized_data(screen, SimpleNamespace(), Path("/invented/X.do"), None)
        self.assertEqual(2, code)
        self.assertEqual(["Making the harmonized data in Data/Harmonized…",
                          "Stata log: /invented/run.log"], lines[:2])
        self.assertEqual("flag Stata stopped with r(601) in the do-file in Programs, so no new "
                         "harmonized data was made. The do-file stays in Programs. The log "
                         "names the line.", said(lines[2:]))
        self.assertTrue(all(len(line) <= export_run.LINE_LIMIT for line in lines))


if __name__ == "__main__":
    unittest.main()

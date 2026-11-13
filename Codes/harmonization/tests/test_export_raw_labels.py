"""The label step of the export: raw value labels that have a GLD label name.

The step is in the do-file only when assembled.dta holds a value label with
the name of a GLD value label. Every dataset here is invented.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import export_do  # noqa: E402
import template_adapter  # noqa: E402

STATA = os.environ.get("GLD_STATA_EXE", "")


def write_data(path: Path, *, clash: bool) -> None:
    """A tiny dataset. pyreadstat names a value label after its column, with
    a 0 at the end. So with ``clash``, the column lblindustrycat1 gets a
    value label with the GLD name lblindustrycat10."""
    name = "lblindustrycat1" if clash else "area"
    frame = pd.DataFrame({name: [1, 2, 1], "age": [20, 31, 44]})
    pyreadstat.write_dta(frame, str(path),
                         variable_value_labels={name: {1: "Town", 2: "Village"}})


class LabelStepTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)
        self.template = template_adapter.Template.from_path()

    def test_a_dataset_with_no_gld_label_name_gets_no_step(self):
        path = self.folder / "plain.dta"
        write_data(path, clash=False)
        names = export_do.dataset_label_names(path)
        self.assertEqual({"area0"}, names)
        self.assertEqual([], export_do._raw_labels(self.template, names))

    def test_a_clash_gets_the_step_for_that_label_only(self):
        path = self.folder / "clash.dta"
        write_data(path, clash=True)
        lines = export_do._raw_labels(self.template, export_do.dataset_label_names(path))
        self.assertEqual(export_do.RAW_LABELS_COMMENT, lines[0])
        self.assertEqual("foreach gld_export_label in lblindustrycat10 {", lines[1])

    def test_an_unreadable_header_keeps_the_step_for_every_gld_label(self):
        broken = self.folder / "broken.dta"
        broken.write_bytes(b"not a Stata file")
        self.assertIsNone(export_do.dataset_label_names(broken))
        lines = export_do._raw_labels(self.template, None)
        self.assertIn("lblurban", lines[1])
        self.assertIn("lblempstat", lines[1])
        self.assertEqual(lines, export_do._raw_labels(self.template))

    @unittest.skipUnless(STATA and Path(STATA).is_file(), "Stata is not on this computer.")
    def test_stata_needs_the_step_only_for_a_clash(self):
        """With a clash, the label definition of the template stops Stata
        when the step is not there, and it runs with the step. With no
        clash, it runs with no step."""
        define = 'label define lblindustrycat10 1 "Agriculture" 2 "Mining"'

        def run(name: str, clash: bool, with_step: bool) -> str:
            data = self.folder / f"{name}.dta"
            write_data(data, clash=clash)
            present = export_do.dataset_label_names(data)
            step = export_do._raw_labels(self.template, present) if with_step else []
            if with_step:
                self.assertEqual(bool(step), clash)
            do_file = self.folder / f"{name}.do"
            do_file.write_text("\n".join([f'use "{data.as_posix()}", clear', *step, define,
                                          'display "REACHED_THE_END"']) + "\n",
                               encoding="utf-8")
            subprocess.run([STATA, "-b", "do", do_file.name], cwd=str(self.folder),
                           check=False, timeout=120)
            return (self.folder / f"{name}.log").read_text(encoding="utf-8", errors="replace")

        self.assertIn("REACHED_THE_END\n", run("plain", clash=False, with_step=True))
        self.assertIn("REACHED_THE_END\n", run("moved", clash=True, with_step=True))
        stopped = run("stopped", clash=True, with_step=False)
        self.assertIn("r(110)", stopped)
        self.assertNotIn("REACHED_THE_END\n", stopped)


if __name__ == "__main__":
    unittest.main()

"""The converter's names sidecar is not a dataset (2026-10-02).

The converter writes "<file>.dta.names.json" next to each .dta it makes
(name_lineage.sidecar_path). data-check listed that sidecar as a dataset
with no .dta, so a survey read REVIEW after every conversion, and
harmonization-prep refused it. The owner chose to convert data files in
place of waiving them (2026-10-01: "ok it should be able to move it
Data/Archive on option A"), so a conversion must be able to end clean.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import data_check  # noqa: E402
import name_lineage  # noqa: E402

pd = None
try:
    import pandas as pd  # noqa: F811
except ImportError:  # pragma: no cover
    pass


def _survey(root: Path) -> Path:
    survey = root / "TST_2024_LFS"
    master = survey / "TST_2024_LFS_V01_M"
    (master / "Data" / "Stata").mkdir(parents=True)
    (master / "Data" / "Original").mkdir(parents=True)
    (master / "Doc").mkdir(parents=True)
    (survey / "TST_2024_LFS_V01_M_V01_A_GLD" / "Work").mkdir(parents=True)
    frame = pd.DataFrame({"hhid": [1, 2, 3], "x": [1, 2, 1]})
    frame.to_csv(master / "Data" / "Original" / "a.csv", index=False)
    frame.to_stata(master / "Data" / "Stata" / "a.dta", write_index=False)
    return survey


def _run(survey: Path, metadata: Path) -> dict:
    metadata.mkdir()
    subprocess.run(
        [sys.executable, str(HERE.parent / "data_check.py"), str(survey),
         "--metadata-dir", str(metadata)],
        capture_output=True, text=True, check=False)
    return json.loads((metadata / "data_check.json").read_text())


@unittest.skipIf(pd is None, "pandas is required")
class TheSidecarIsNotADataset(unittest.TestCase):

    def test_the_suffix_is_the_converter_suffix(self):
        self.assertTrue(str(name_lineage.sidecar_path(Path("a.dta")))
                        .endswith(data_check.CONVERTER_SIDECAR_SUFFIX))

    def test_a_converted_survey_with_its_sidecar_reads_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = _survey(Path(tmp))
            stata = survey / "TST_2024_LFS_V01_M" / "Data" / "Stata"
            name_lineage.sidecar_path(stata / "a.dta").write_text(
                json.dumps({"schema_version": 1, "columns": []}))
            self.assertEqual([p.name for p in data_check.list_top_level(stata)],
                             ["a.dta"])
            report = _run(survey, Path(tmp) / "meta")
            self.assertEqual(report["status"], "success")
            self.assertEqual(report["counts"]["conversions_needed"], 0)

    def test_a_real_json_data_file_is_still_listed(self):
        # The other direction: the rule hides only the converter's sidecar.
        with tempfile.TemporaryDirectory() as tmp:
            survey = _survey(Path(tmp))
            stata = survey / "TST_2024_LFS_V01_M" / "Data" / "Stata"
            (stata / "people.json").write_text(json.dumps([{"hhid": 1}]))
            self.assertIn("people.json",
                          [p.name for p in data_check.list_top_level(stata)])
            report = _run(survey, Path(tmp) / "meta")
            self.assertEqual(report["status"], "completed_with_findings")


if __name__ == "__main__":
    unittest.main()

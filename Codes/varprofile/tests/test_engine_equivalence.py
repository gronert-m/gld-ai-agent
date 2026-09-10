#!/usr/bin/env python3
"""The two profiler engines must produce the same workbook.

Stata is the primary engine. The Python twin (python_profiles.py)
exists for machines without Stata, and its promise is cell-for-cell
equality: same sheets, same headers, same row order, same cell values
AND the same cell types, because an int 1 and a text "1" mean
different things to workbook_labels.

Three comparisons, per the design of record:

  twin vs golden    always runs. The golden workbook under
                    fixtures/golden was built by Stata 19.0 and is
                    committed. A manifest pins the profiler tree and
                    the fixture datasets; when either changed, the
                    test FAILS with "golden is stale" instead of
                    passing against dead code.
  stata vs twin     runs where Stata is installed, on fresh builds.
  stata vs golden   same condition; catches a drifted golden too.

The comparison never rounds and never normalizes. A cell that cannot
match has a KNOWN_DIVERGENCES entry in python_profiles.py, and the
failure message points there; nothing is silently tolerated.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_profiles as bp  # noqa: E402
import python_profiles  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN_DIR = FIXTURES / "golden"
MANIFEST = GOLDEN_DIR / "manifest.json"

# One survey name per fixture folder. The name drives the stub and so
# the workbook name; fixture A's name must match the golden manifest.
SURVEYS = {
    "A": "TWINFIX_2021_LFS",
    "B": "TWINB_2022_TEST",
    "C": "TWINC_2023_TEST",
    "D": "TWIND_2024_TEST",
}


def find_stata() -> str | None:
    """The same lookup order run_readiness.find_stata uses: the
    STATA_EXE setting first, then the macOS default install path. A
    STATA_EXE that points nowhere means "no Stata", exactly as the
    real function reads it; that is also the lever to run this suite
    Stata-less on a Stata machine: STATA_EXE=/nonexistent."""
    exe = os.environ.get("STATA_EXE")
    if exe:
        return exe if Path(exe).exists() else None
    mac = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
    return str(mac) if mac.exists() else None


STATA = find_stata()


def make_survey(tmp: Path, letter: str) -> Path:
    survey = tmp / SURVEYS[letter]
    stata_dir = survey / "Data" / "Stata"
    stata_dir.mkdir(parents=True)
    for dta in sorted((FIXTURES / "dta" / letter).glob("*.dta")):
        shutil.copy2(dta, stata_dir / dta.name)
    return survey


def build(survey: Path, out_root: Path, engine: str) -> dict:
    stata_exe = STATA if engine == "stata" else ""
    return bp.build(survey, out_root, stata_exe or "", engine=engine)


def workbook_cells(path: Path) -> tuple[list[str], dict]:
    """(sheet names in order, {sheet: rows of (value, type name)}).

    None and "" are kept strictly distinct: a blank cell is None, and
    only None. Types ride along because pandas dtype inference is part
    of the contract (int cells vs text cells).
    """
    from openpyxl import load_workbook
    book = load_workbook(path)
    sheets = {}
    for name in book.sheetnames:
        rows = []
        for row in book[name].iter_rows():
            rows.append([(cell.value, type(cell.value).__name__)
                         for cell in row])
        sheets[name] = rows
    return book.sheetnames, sheets


def workbook_diffs(a_path: Path, b_path: Path) -> list[str]:
    """Every difference between two workbooks, as readable lines."""
    a_names, a_sheets = workbook_cells(a_path)
    b_names, b_sheets = workbook_cells(b_path)
    if a_names != b_names:
        return [f"sheet names differ: {a_names} vs {b_names}"]
    diffs: list[str] = []
    for name in a_names:
        a_rows, b_rows = a_sheets[name], b_sheets[name]
        if len(a_rows) != len(b_rows):
            diffs.append(f"{name}: {len(a_rows)} rows vs {len(b_rows)}")
            continue
        for i, (ra, rb) in enumerate(zip(a_rows, b_rows), start=1):
            if len(ra) != len(rb):
                diffs.append(f"{name} row {i}: {len(ra)} cells "
                             f"vs {len(rb)}")
                continue
            for j, (ca, cb) in enumerate(zip(ra, rb), start=1):
                if ca != cb:
                    diffs.append(f"{name} row {i} col {j}: "
                                 f"{ca!r} vs {cb!r}")
    return diffs


def parsed_csv(path: Path) -> list[list[str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def divergence_note() -> str:
    names = ", ".join(d["name"] for d in python_profiles.KNOWN_DIVERGENCES)
    return (f"If a difference is expected, it must match a "
            f"KNOWN_DIVERGENCES entry in python_profiles.py ({names}); "
            "nothing else is tolerated.")


class TestGoldenFreshness(unittest.TestCase):
    """The golden must pin the profiler that is in the tree NOW."""

    def test_the_manifest_exists_beside_the_golden(self) -> None:
        self.assertTrue(MANIFEST.is_file(),
                        "golden/manifest.json is missing; run "
                        "tests/fixtures/build_golden.py on a Stata machine")

    def test_the_golden_is_not_stale(self) -> None:
        """FAILS, not skips, when the profiler or the fixtures moved on.

        A skip here would let every Stata-less machine keep passing
        against a workbook the current code no longer produces.
        """
        sys.path.insert(0, str(FIXTURES))
        import build_golden  # noqa: PLC0415
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        stale = []
        if manifest["profiler_tree_sha256"] != \
                build_golden.profiler_tree_hash():
            stale.append("the profiler do/ or scripts/ tree changed")
        if manifest["fixtures_tree_sha256"] != \
                build_golden.fixtures_tree_hash():
            stale.append("the fixture datasets changed")
        self.assertFalse(
            stale,
            "the golden workbook is stale (" + "; ".join(stale) + "); "
            "rebuild it on a Stata machine with "
            "tests/fixtures/build_golden.py and commit golden/ with "
            "the change")

    def test_version_skew_is_reported(self) -> None:
        """Not a failure: pandas and openpyxl typing is part of the
        pipeline in BOTH engines, so a skew deserves a loud note
        before anyone chases phantom cell diffs."""
        import openpyxl
        import pandas
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        skew = [f"{name}: golden built with {manifest[name]}, "
                f"this machine runs {current}"
                for name, current in (("pandas", pandas.__version__),
                                      ("openpyxl", openpyxl.__version__))
                if manifest.get(name) != current]
        if skew:
            print("\nVERSION SKEW against the golden manifest: "
                  + "; ".join(skew))


class TestTwinAgainstGolden(unittest.TestCase):
    """The Stata-less pin: the twin must reproduce the committed
    Stata-built workbook cell for cell."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmp.name)
        cls.result = build(make_survey(tmp, "A"), tmp / "out", "python")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_the_twin_builds(self) -> None:
        self.assertEqual("built", self.result["status"],
                         self.result["reason"])
        self.assertEqual("python", self.result["engine"])

    def test_the_twin_matches_the_golden_cell_for_cell(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        golden = GOLDEN_DIR / manifest["workbook"]
        diffs = workbook_diffs(golden, Path(self.result["workbook"]))
        self.assertEqual([], diffs,
                         "twin differs from the golden:\n"
                         + "\n".join(diffs[:20]) + "\n" + divergence_note())


@unittest.skipUnless(STATA, "Stata is not installed on this machine; "
                     "the dual-engine comparison ran nowhere. The twin "
                     "is still pinned by TestTwinAgainstGolden.")
class TestBothEnginesOnTheRichFixture(unittest.TestCase):
    """Fixture A holds every classification branch, special missings,
    control characters, quotes, truncations, and a string categorical
    (so the workbook's raw_value column is TEXT cells)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmp.name)
        survey = make_survey(tmp, "A")
        cls.stata = build(survey, tmp / "outS", "stata")
        cls.twin = build(survey, tmp / "outP", "python")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_both_engines_build(self) -> None:
        self.assertEqual("built", self.stata["status"],
                         self.stata["reason"])
        self.assertEqual("built", self.twin["status"], self.twin["reason"])
        self.assertEqual("stata", self.stata["engine"])
        self.assertEqual("python", self.twin["engine"])

    def test_stata_vs_twin_cell_for_cell(self) -> None:
        diffs = workbook_diffs(Path(self.stata["workbook"]),
                               Path(self.twin["workbook"]))
        self.assertEqual([], diffs,
                         "the engines disagree:\n" + "\n".join(diffs[:20])
                         + "\n" + divergence_note())

    def test_stata_vs_golden_cell_for_cell(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        golden = GOLDEN_DIR / manifest["workbook"]
        diffs = workbook_diffs(golden, Path(self.stata["workbook"]))
        self.assertEqual([], diffs,
                         "a fresh Stata build differs from the golden; "
                         "rebuild the golden:\n" + "\n".join(diffs[:20]))

    def test_the_intermediate_csvs_agree(self) -> None:
        """Compared parsed, so a mismatch localizes to the CSV layer
        instead of being debugged through workbook cells."""
        for rel in (
            "output/csv/twinfix_2021_lfs_raw_variable_profile_combined.csv",
            "output/categorical_csv/"
            "twinfix_2021_lfs_raw_categorical_breakdown_combined.csv",
            "output/candidate_csv/"
            "twinfix_2021_lfs_raw_gld_candidate_mapping.csv",
        ):
            with self.subTest(csv=rel):
                a = parsed_csv(Path(self.stata["workbook"]).parents[1]
                               / rel)
                b = parsed_csv(Path(self.twin["workbook"]).parents[1]
                               / rel)
                self.assertEqual(a, b)

    def test_the_stata_log_is_found(self) -> None:
        """build() must point at the log Stata actually wrote. On
        macOS the batch log is named after the LAST do-argument, so it
        is config.log, not the run_all.log the code once looked for."""
        self.assertIsNotNone(self.stata["log"])
        self.assertTrue(Path(self.stata["log"]).is_file())


@unittest.skipUnless(STATA, "Stata is not installed on this machine")
class TestBothEnginesOnTheOtherBranches(unittest.TestCase):
    """Fixture B pins the other pandas dtype branch (no string
    categorical, so raw_value cells are INT). Fixture D pins the
    degraded column order (no strong or moderate candidates). Fixture
    C pins the refusal: no categorical family, no workbook."""

    def dual_build(self, letter: str) -> tuple[dict, dict, Path]:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        survey = make_survey(tmp, letter)
        return (build(survey, tmp / "outS", "stata"),
                build(survey, tmp / "outP", "python"), tmp)

    def test_fixture_b_matches_cell_for_cell(self) -> None:
        stata, twin, _ = self.dual_build("B")
        self.assertEqual("built", stata["status"], stata["reason"])
        self.assertEqual("built", twin["status"], twin["reason"])
        diffs = workbook_diffs(Path(stata["workbook"]),
                               Path(twin["workbook"]))
        self.assertEqual([], diffs, "\n".join(diffs[:20]))

    def test_fixture_d_matches_cell_for_cell(self) -> None:
        stata, twin, _ = self.dual_build("D")
        self.assertEqual("built", stata["status"], stata["reason"])
        self.assertEqual("built", twin["status"], twin["reason"])
        diffs = workbook_diffs(Path(stata["workbook"]),
                               Path(twin["workbook"]))
        self.assertEqual([], diffs, "\n".join(diffs[:20]))

    def test_fixture_c_builds_no_workbook_on_either_engine(self) -> None:
        """Stata stops with error 498; the twin must refuse the same
        survey the same way, with no workbook from either engine."""
        stata, twin, _ = self.dual_build("C")
        self.assertEqual("failed", stata["status"])
        self.assertEqual("failed", twin["status"])
        self.assertFalse(Path(stata["workbook"]).exists())
        self.assertFalse(Path(twin["workbook"]).exists())
        self.assertIn("498", twin["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

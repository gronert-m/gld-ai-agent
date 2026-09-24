#!/usr/bin/env python3
"""Tests for variable label preservation and repair in the conversion.

The owner's ruling of 2026-09-24: a converted variable label must never
be cut inside a character, the full original label must be preserved,
and a broken label must be repaired loudly.

The measured fault (GEO 2024): import spss cuts a variable label at 80
bytes. When byte 80 falls inside a multi-byte character, the saved .dta
holds invalid UTF-8 and a strict reader crashes with UnicodeDecodeError.

Tests that need real Stata skip when no Stata executable is present.
No test makes a model call or a network call.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ensure_stata_inputs

# 78 ASCII characters, then a curly apostrophe (3 bytes, e2 80 99) that
# straddles byte 80, then a tail. 150 characters, 152 bytes.
FULL_LABEL = ("x" * 78 + "’tail more text here to exceed the limit "
              "clearly, total well over eighty")
SAFE_CUT = FULL_LABEL[:80]


def stata_exe() -> str:
    return os.environ.get("STATA_EXE", ensure_stata_inputs.DEFAULT_STATA)


def have_stata() -> bool:
    return Path(stata_exe()).is_file()


def have_pyreadstat() -> bool:
    try:
        import pyreadstat  # noqa: F401, PLC0415
        import pandas  # noqa: F401, PLC0415
        return True
    except Exception:
        return False


def write_fixture_sav(path: Path, label: str = FULL_LABEL) -> None:
    import pandas as pd  # noqa: PLC0415
    import pyreadstat  # noqa: PLC0415
    df = pd.DataFrame({"b36": [1.0, 2.0], "short": [3.0, 4.0]})
    pyreadstat.write_sav(df, str(path),
                         column_labels={"b36": label, "short": "ok"})


def write_broken_dta(path: Path) -> None:
    """A .dta whose one variable label holds invalid UTF-8 bytes.

    pyreadstat refuses to write invalid UTF-8, so the test writes a
    valid file whose label ends in the two filler bytes "AB", then
    patches those two bytes to e2 80, the first two bytes of a curly
    apostrophe. The byte count is unchanged, so the file structure
    stays valid. This is the exact byte state import spss leaves
    behind (measured on GEO 2024 and again on this machine).
    """
    import pandas as pd  # noqa: PLC0415
    import pyreadstat  # noqa: PLC0415
    df = pd.DataFrame({"b36": [1.0, 2.0]})
    pyreadstat.write_dta(df, str(path),
                         column_labels={"b36": "x" * 78 + "AB"})
    data = path.read_bytes()
    marker = b"x" * 78 + b"AB"
    assert data.count(marker) == 1
    path.write_bytes(data.replace(marker, b"x" * 78 + b"\xe2\x80"))


class TestGeneratedDo(unittest.TestCase):
    """The .sav do-file carries the safe-label walk and the notes."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_the_scrub_runs_for_every_sav(self):
        # The path does not exist: the scrub must still be emitted.
        lines = ensure_stata_inputs.stata_import_lines(
            Path("/x/LFS_ECSTAT_ENG_2024.sav"))
        text = "\n".join(lines)
        self.assertIn("ustrfix", text)
        self.assertIn("st_varlabel", text)
        # The scrub sits before the save.
        self.assertLess(text.index("ustrfix"), text.index("save "))
        # The label-set rename from the earlier fix is untouched.
        self.assertIn("label copy `__gld_lab' LLFSECSTA_`__gld_lab'", text)

    def test_a_long_label_gets_the_cut_and_the_note(self):
        if not have_pyreadstat():
            self.skipTest("pandas and pyreadstat are needed")
        source = self.tmp / "fixture.sav"
        write_fixture_sav(source)
        text = "\n".join(ensure_stata_inputs.stata_import_lines(source))
        self.assertIn(f'label variable b36 `"{SAFE_CUT}"\'', text)
        self.assertIn(f"notes b36: {FULL_LABEL}", text)
        # The short label needs no rewrite and no note.
        self.assertNotIn("label variable short", text)
        self.assertNotIn("notes short", text)

    def test_two_file_prefixes_stay_distinct(self):
        first = "\n".join(ensure_stata_inputs.stata_import_lines(
            Path("/x/LFS_ECSTAT_ENG_2024.sav")))
        second = "\n".join(ensure_stata_inputs.stata_import_lines(
            Path("/x/LFS_Demographic_ENG_2024.sav")))
        self.assertIn("LLFSECSTA_", first)
        self.assertIn("LLFSDemog_", second)
        self.assertNotIn("LLFSDemog_", first)

    def test_an_unsafe_label_gets_the_scrub_only(self):
        if not have_pyreadstat():
            self.skipTest("pandas and pyreadstat are needed")
        source = self.tmp / "hazard.sav"
        # A backquote in a label would start a macro expansion on the
        # command line, so no explicit rewrite is emitted for it.
        write_fixture_sav(source, label="`x" * 60)
        text = "\n".join(ensure_stata_inputs.stata_import_lines(source))
        self.assertIn("ustrfix", text)
        self.assertNotIn("label variable b36", text)
        self.assertNotIn("notes b36", text)


@unittest.skipUnless(have_stata(), "real Stata is needed")
@unittest.skipUnless(have_pyreadstat(), "pandas and pyreadstat are needed")
class TestRealStataConversion(unittest.TestCase):
    """The generated do keeps a straddling label whole and valid."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_straddling_label_is_cut_at_a_character(self):
        import pyreadstat  # noqa: PLC0415
        raw = self.tmp / "RAW"
        original = raw / "Data" / "Original"
        original.mkdir(parents=True)
        write_fixture_sav(original / "fixture.sav")
        dofile = ensure_stata_inputs.write_conversion_dofile(
            raw, [original / "fixture.sav"])
        result = subprocess.run(
            ensure_stata_inputs.stata_batch_command(stata_exe(), dofile.name),
            cwd=str(dofile.parent), text=True, capture_output=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        target = raw / "Data" / "Stata" / "fixture.dta"
        # The strict read succeeds: no UnicodeDecodeError.
        _, meta = pyreadstat.read_dta(str(target), metadataonly=True)
        label = meta.column_names_to_labels["b36"]
        self.assertEqual(SAFE_CUT, label)
        # note 1 of the variable holds the whole sentence.
        self.assertIn(FULL_LABEL.encode("utf-8"), target.read_bytes())

    def test_repair_fixes_a_broken_dta_and_keeps_the_values(self):
        import pyreadstat  # noqa: PLC0415
        # Reproduce the measured fault: a plain import spss cuts the
        # label at 80 bytes and saves invalid UTF-8.
        write_fixture_sav(self.tmp / "fixture.sav")
        target = self.tmp / "fixture.dta"
        plain = self.tmp / "plain.do"
        plain.write_text(
            "version 16.0\nclear all\n"
            f'import spss using "{self.tmp.as_posix()}/fixture.sav", clear\n'
            f'save "{target.as_posix()}", replace\n', encoding="utf-8")
        result = subprocess.run(
            ensure_stata_inputs.stata_batch_command(stata_exe(), plain.name),
            cwd=str(self.tmp), text=True, capture_output=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        with self.assertRaises(Exception):
            pyreadstat.read_dta(str(target), metadataonly=True)

        report = ensure_stata_inputs.repair_dta_variable_labels(target)
        self.assertEqual(1, report["count"])
        self.assertEqual(["b36"], report["names"])
        df, meta = pyreadstat.read_dta(str(target))
        # import spss kept 80 bytes; the repair trims the two dangling
        # bytes, so 78 whole characters remain.
        self.assertEqual("x" * 78, meta.column_names_to_labels["b36"])
        self.assertEqual([1.0, 2.0], list(df["b36"]))
        self.assertEqual([3.0, 4.0], list(df["short"]))


class TestRepairFailsLoudly(unittest.TestCase):
    """A verifier that cannot repair must fail the conversion."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_no_stata_names_the_file_and_the_label(self):
        if not have_pyreadstat():
            self.skipTest("pandas and pyreadstat are needed")
        target = self.tmp / "broken.dta"
        write_broken_dta(target)
        with mock.patch.dict(os.environ,
                             {"STATA_EXE": str(self.tmp / "no-stata")}):
            with self.assertRaises(ValueError) as caught:
                ensure_stata_inputs.repair_dta_variable_labels(target)
        message = str(caught.exception)
        self.assertIn("broken.dta", message)
        self.assertIn("b36", message)
        self.assertIn("cut inside a character", message)

    def test_a_failed_repair_fails_the_conversion_status(self):
        lineage = [{"status": "unverified",
                    "label_repair_failed": "cannot repair broken.dta"}]
        self.assertEqual(
            "conversion_failed",
            ensure_stata_inputs.apply_label_repair_outcome(
                "stata_created", lineage))

    def test_a_healthy_run_keeps_its_status(self):
        lineage = [{"status": "verified"},
                   {"status": "verified",
                    "label_repair": {"count": 1, "names": ["b36"]}}]
        self.assertEqual(
            "stata_created",
            ensure_stata_inputs.apply_label_repair_outcome(
                "stata_created", lineage))


class TestVerifierWiring(unittest.TestCase):
    """_finish_native_lineage repairs on a UnicodeDecodeError and
    records the repair; a failed repair lands in the report."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def build_plan(self, source: Path) -> dict:
        token = "a" * 32
        marker = self.tmp / f".gld-names-{token}.txt"
        marker.write_text("GLD_NAMES_V1\n" + token + "\n18\n16.0\n\n"
                          "b36\nshort\n", encoding="utf-8")
        inventory = {"names": ["b36", "short"], "rows": 2,
                     "fingerprint": {"name": source.name, "size_bytes": 1,
                                     "sha256": "0" * 64},
                     "source_selection": {"full_table": True,
                                          "order_preserved": True}}
        return {source: {"token": token, "marker": marker,
                         "inventory": inventory}}

    def run_finish(self, repair_side_effect):
        import name_lineage
        source = self.tmp / "person.sav"
        plans = self.build_plan(source)
        crash = name_lineage.LineageError(
            "cannot reopen DTA metadata: UnicodeDecodeError: 'utf-8' codec "
            "can't decode bytes in position 78-79: unexpected end of data")
        good = {"names": ["b36", "short"], "rows": 2}
        with mock.patch.object(name_lineage, "read_dta_metadata",
                               side_effect=[crash, good]), \
             mock.patch.object(ensure_stata_inputs,
                               "repair_dta_variable_labels",
                               side_effect=repair_side_effect), \
             mock.patch.object(name_lineage, "write_name_lineage",
                               return_value=self.tmp / "sidecar.json"):
            reports = ensure_stata_inputs._finish_native_lineage(
                plans, self.tmp, 0)
        return reports[0]

    def test_a_successful_repair_verifies_and_is_recorded(self):
        report = self.run_finish([{"count": 1, "names": ["b36"]}])
        self.assertEqual("verified", report["status"])
        self.assertEqual({"count": 1, "names": ["b36"]},
                         report["label_repair"])

    def test_a_failed_repair_is_loud_in_the_report(self):
        sentence = ("cannot repair person.dta: no Stata at /none; the label "
                    "of b36 stays cut inside a character")
        report = self.run_finish(ValueError(sentence))
        self.assertEqual("unverified", report["status"])
        self.assertEqual(sentence, report["label_repair_failed"])
        self.assertEqual(sentence, report["reason"])


class TestReportAndHistory(unittest.TestCase):
    """The repair shows in the markdown report and in the history."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def summary(self, lineage):
        return {"survey_id": "GEO_2024_LFS", "status": "stata_created",
                "created_at_utc": "2026-09-24T00:00:00+00:00",
                "returncode": 0, "stata_files_before": 0,
                "stata_files_after": 1, "converted_count": 1,
                "skipped_count": 0, "held_back_count": 0,
                "name_lineage": lineage}

    def test_the_markdown_numbers_the_repair_line(self):
        lineage = [{"source": "/x/a.sav", "target": "/x/a.dta",
                    "status": "verified", "sidecar": "/x/s.json",
                    "column_count": 2,
                    "label_repair": {"count": 1, "names": ["b36"]}}]
        path = self.tmp / "report.md"
        ensure_stata_inputs.write_markdown(path, self.summary(lineage), [])
        text = path.read_text(encoding="utf-8")
        self.assertIn("1. repaired 1 broken variable label(s): b36", text)

    def test_the_markdown_numbers_the_failure_line(self):
        lineage = [{"source": "/x/a.sav", "target": "/x/a.dta",
                    "status": "unverified", "reason": "r",
                    "label_repair_failed": "cannot repair a.dta"}]
        path = self.tmp / "report.md"
        ensure_stata_inputs.write_markdown(path, self.summary(lineage), [])
        self.assertIn("1. FAILED: cannot repair a.dta",
                      path.read_text(encoding="utf-8"))

    def test_the_history_records_count_and_names(self):
        lineage = [{"source": "/x/a.sav", "target": "/x/a.dta",
                    "status": "verified", "sidecar": "/x/s.json",
                    "column_count": 2,
                    "label_repair": {"count": 1, "names": ["b36"]}}]
        path = ensure_stata_inputs.append_conversion_history(
            self.tmp, self.summary(lineage), [], self.tmp)
        import json
        entry = json.loads(path.read_text(encoding="utf-8"))["runs"][-1]
        self.assertEqual([{"target": "/x/a.dta", "count": 1,
                           "names": ["b36"]}], entry["label_repairs"])


if __name__ == "__main__":
    unittest.main()

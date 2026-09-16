#!/usr/bin/env python3
"""The two places the Nesstar converter has to agree with data-check.

The converter in Codes/tools writes a provenance entry and marks a container
as unconvertible-by-Stata. Neither is useful unless the readers here accept
it, so these tests drive the real readers over the real writer's output.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tools"))

import data_check  # noqa: E402
import ensure_stata_inputs  # noqa: E402

DDI_XML = (
    '<codeBook><fileDscr ID="F1"><fileTxt /></fileDscr>'
    '<var name="person_id" files="F1"><labl>Person ID</labl></var>'
    '<var name="weight" files="F1"><labl>Sampling weight</labl></var>'
    "</codeBook>"
)


def yes_gate(name: str, args: dict) -> bool:
    return True


class ProvenanceReadBackTests(unittest.TestCase):
    """A conversion's own record, read by data-check's reader."""

    def setUp(self) -> None:
        import importlib.util

        if any(importlib.util.find_spec(name) is None
               for name in ("pandas", "pyarrow")):
            self.skipTest("pandas and pyarrow are needed for this test")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.container = Path(self._tmp.name) / "GEO_2024_LFS"
        self.master = self.container / "GEO_2024_LFS_V01_M"
        original = self.master / "Data" / "Original"
        original.mkdir(parents=True)
        (self.container / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
        self.source = original / "survey.Nesstar"
        self.source.write_bytes(b"NESSTARTsource data")
        (original / "ddi.xml").write_text(DDI_XML, encoding="utf-8")
        self.metadata = (self.container / "GEO_2024_LFS_V01_M_V01_A_GLD"
                         / "Work" / "harmonization-readiness" / "metadata")
        self.convert()

    def convert(self) -> dict:
        import nesstar
        from packs import nesstar_pack
        from registry import ToolRegistry

        def converter(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path, options
            import pandas as pd

            out = Path(output_dir) / "level_01.parquet"
            pd.DataFrame({"person_id": ["001", "002"],
                          "weight": ["1.5", "2.5"]}).to_parquet(out)
            return {"errors": [], "blocks": {"level_01": {
                "fid": "F1", "rows": 2, "columns": 2,
                "validation": {"passed": True},
                "files": {"parquet": {"path": str(out)}}}}}

        registry = ToolRegistry(gate=yes_gate)
        nesstar_pack(registry, self.container, recorded_by="wb510859")
        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(converter, "1.0.7")):
            result = json.loads(registry.execute("convert_nesstar_to_dta", {
                "input_path": "GEO_2024_LFS_V01_M/Data/Original/survey.Nesstar",
            }))
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["records"]["ok"], result["records"])
        return result

    def test_data_check_reads_the_entry_and_names_the_tool(self) -> None:
        entries = data_check.load_manual_conversions(self.metadata, self.metadata)
        self.assertEqual(len(entries), 1)

        dta = data_check.build_file_ref(
            self.master / "Data" / "Stata" / "level_01.dta", "stata")
        status, note = data_check.attestation_for(
            dta, entries, self.master, data_check.ProfileCache())

        self.assertEqual(status, "valid")
        self.assertIn("conversion by nesstar-converter 1.0.7", note)
        self.assertIn("recorded by wb510859", note)
        self.assertIn("source hash verified", note)
        self.assertNotIn("human conversion", note)

    def test_a_replaced_container_voids_the_entry_by_itself(self) -> None:
        self.source.write_bytes(b"NESSTARTa corrected delivery")

        entries = data_check.load_manual_conversions(self.metadata, self.metadata)
        dta = data_check.build_file_ref(
            self.master / "Data" / "Stata" / "level_01.dta", "stata")
        status, note = data_check.attestation_for(
            dta, entries, self.master, data_check.ProfileCache())

        self.assertEqual(status, "void")
        self.assertIn("no longer hashes to the recorded value", note)

    def test_a_hand_written_entry_still_reads_as_a_human_one(self) -> None:
        entries = [{"stem": "level_01",
                    "produced": "Data/Stata/level_01.dta",
                    "source_file": "Data/Original/survey.Nesstar",
                    "source_sha256": data_check.ProfileCache().digest(self.source),
                    "converted_by": "A. Santos",
                    "converted_on": "2026-01-01"}]

        dta = data_check.build_file_ref(
            self.master / "Data" / "Stata" / "level_01.dta", "stata")
        status, note = data_check.attestation_for(
            dta, entries, self.master, data_check.ProfileCache())

        self.assertEqual(status, "valid")
        self.assertIn("human conversion attested by A. Santos", note)

    def test_a_control_character_in_a_record_cannot_rewrite_a_line(self) -> None:
        entries = [{"stem": "level_01",
                    "produced": "Data/Stata/level_01.dta",
                    "source_file": "Data/Original/survey.Nesstar",
                    "source_sha256": data_check.ProfileCache().digest(self.source),
                    "tool": "nesstar\x1b[2K\nWIPED",
                    "converted_by": "x" * 400,
                    "converted_on": "2026-01-01"}]

        dta = data_check.build_file_ref(
            self.master / "Data" / "Stata" / "level_01.dta", "stata")
        status, note = data_check.attestation_for(
            dta, entries, self.master, data_check.ProfileCache())

        self.assertEqual(status, "valid")
        self.assertNotIn("\x1b", note)
        self.assertNotIn("\n", note)
        self.assertIn("nesstar[2K WIPED", note)
        self.assertLess(len(note), 400)


class UnconvertibleHintTests(unittest.TestCase):
    def test_the_report_points_at_the_tool_instead_of_only_saying_by_hand(self) -> None:
        self.assertIn(".nesstar", data_check.UNCONVERTIBLE_HINTS)
        self.assertIn("convert_nesstar_to_dta",
                      data_check.UNCONVERTIBLE_HINTS[".nesstar"])

    def test_a_format_with_no_tool_keeps_the_plain_message(self) -> None:
        self.assertNotIn(".por", data_check.UNCONVERTIBLE_HINTS)
        self.assertEqual(data_check.UNCONVERTIBLE_HINTS.get(".por", ""), "")


class NesstarIsNamedNotIgnoredTests(unittest.TestCase):
    """A container in Data/Original has to appear in the Stata step's report."""

    def build(self, tmp: Path, names: list[str], dtas: list[str] = ()) -> Path:
        """A survey where nothing needs converting, so Stata is never called.

        Every supported source is given its .dta up front. The container is
        the only thing left, and no Stata command can import one, which is
        the whole point of the test.
        """
        survey = tmp / "GEO_2024_LFS"
        raw = survey / "GEO_2024_LFS_V01_M"
        (raw / "Data" / "Original").mkdir(parents=True)
        (raw / "Data" / "Stata").mkdir(parents=True)
        (survey / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
        for name in names:
            (raw / "Data" / "Original" / name).write_bytes(b"x")
        for name in dtas:
            (raw / "Data" / "Stata" / name).write_bytes(b"x")
        return survey

    @staticmethod
    def refuse_subprocess(*args, **kwargs):
        raise AssertionError(
            "this test must never launch Stata; the plan should be empty")

    def test_the_container_is_listed_as_unsupported_with_what_to_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            survey = self.build(Path(tmp), ["survey.Nesstar", "extra.csv"],
                                ["extra.dta"])
            metadata = Path(tmp) / "metadata"
            metadata.mkdir()

            # The parser package decides the route: WITHOUT it a
            # container is unsupported with the install remedy as its
            # note. With it installed the container is planned like any
            # other source, which the pipeline tests cover.
            with mock.patch.object(sys, "argv", [
                "ensure_stata_inputs.py", str(survey),
                "--metadata-dir", str(metadata),
            ]), mock.patch.object(ensure_stata_inputs.subprocess, "run",
                                  self.refuse_subprocess), \
                    mock.patch.object(ensure_stata_inputs,
                                      "nesstar_available", lambda: False):
                ensure_stata_inputs.main()

            summary = json.loads(
                (metadata / "stata_input_preparation.json").read_text())
            self.assertEqual(summary["unsupported_source_count"], 1)
            self.assertEqual(
                [Path(p).name for p in summary["held_back_files"]], [])
            rows = (metadata / "stata_input_preparation.csv").read_text()
            self.assertIn("survey.Nesstar", rows)
            self.assertIn("unsupported_manual_conversion", rows)
            self.assertIn("pip install", rows)
            # the .csv beside it is still handled the normal way
            self.assertIn("extra.csv", rows)
            self.assertEqual(summary["converted_count"], 0)
            self.assertEqual(summary["skipped_count"], 1)
            self.assertEqual(summary["conversion_dofile"], "")

    def test_a_container_is_never_written_into_the_do_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            survey = self.build(Path(tmp), ["survey.Nesstar"])

            self.assertEqual(
                ensure_stata_inputs.stata_import_lines(
                    survey / "GEO_2024_LFS_V01_M" / "Data" / "Original"
                    / "survey.Nesstar"),
                [])
            self.assertNotIn(
                ".nesstar", ensure_stata_inputs.SUPPORTED_EXTENSIONS)
            self.assertIn(".nesstar", ensure_stata_inputs.DATA_EXTENSIONS)


if __name__ == "__main__":
    unittest.main()


class PipelineConvertsNesstarTests(unittest.TestCase):
    """The container is planned, converted, and logged like any other
    source. The executor is Python (the nesstar-converter package), not
    the do-file, and nothing else about the flow is special. The parser
    and the two pandas-dependent helpers are faked the same way the
    tool's own tests fake them."""

    DDI = (
        '<codeBook><fileDscr ID="F1"><fileTxt /></fileDscr>'
        '<var name="person_id" files="F1"><labl>Person ID</labl></var>'
        '<var name="weight" files="F1"><labl>Sampling weight</labl></var>'
        "</codeBook>"
    )

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.survey = tmp / "GEO_2024_LFS"
        self.raw = self.survey / "GEO_2024_LFS_V01_M"
        self.original = self.raw / "Data" / "Original"
        self.stata = self.raw / "Data" / "Stata"
        self.original.mkdir(parents=True)
        self.stata.mkdir(parents=True)
        (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD").mkdir(parents=True)
        (self.original / "survey.Nesstar").write_bytes(b"NESSTARTdata")
        (self.original / "ddi.xml").write_text(self.DDI, encoding="utf-8")
        # Inside the survey, like production's Work/.../metadata: the
        # converter's receipt writer confines itself to the workspace.
        self.metadata = (self.survey / "GEO_2024_LFS_V01_M_V01_A_GLD"
                         / "Work" / "harmonization-readiness" / "metadata")
        self.metadata.mkdir(parents=True)
        import nesstar  # noqa: PLC0415
        self.nesstar = nesstar

    @staticmethod
    def fake_converter(nesstar_path, ddi_path, output_dir, **options):
        del nesstar_path, ddi_path
        output = Path(output_dir) / "level_01.parquet"
        output.write_bytes(b"converted parquet")
        return {"errors": [], "blocks": {
            "level_01": {"fid": "F1", "rows": 2, "columns": 2,
                         "validation": {"passed": True},
                         "files": {"parquet": {"path": str(output)}}}}}

    @staticmethod
    def fake_stata_writer(parquet_path, stata_path, labels, **counts):
        del parquet_path, labels, counts
        import pandas as pd

        pd.DataFrame({"person_id": ["001", "002"], "weight": ["1.5", "2.5"]}).to_stata(
            stata_path, write_index=False, version=118)
        return [{"source_ordinal": ordinal, "source_name": name, "target_name": name}
                for ordinal, name in enumerate(("person_id", "weight"), 1)]

    def run_main(self, fail=False):
        def broken(*a, **k):
            raise RuntimeError("the parser choked on the container")

        patches = [
            mock.patch.object(ensure_stata_inputs, "nesstar_available",
                              lambda: True),
            mock.patch.object(
                self.nesstar, "_load_nesstar_converter",
                return_value=(broken if fail else self.fake_converter,
                              "1.0.7-test")),
            mock.patch.object(self.nesstar, "_write_unicode_stata",
                              side_effect=self.fake_stata_writer),
            mock.patch.object(self.nesstar, "_reopen_stata_output",
                              return_value=["person_id", "weight"]),
            mock.patch.object(sys, "argv", [
                "ensure_stata_inputs.py", str(self.survey),
                "--metadata-dir", str(self.metadata)]),
            mock.patch.object(
                ensure_stata_inputs.subprocess, "run",
                NesstarIsNamedNotIgnoredTests.refuse_subprocess),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        ensure_stata_inputs.main()

    def entries(self):
        path = self.metadata / "data_log.jsonl"
        return [json.loads(line) for line
                in path.read_text().splitlines() if "kind" in line]

    def test_the_container_converts_and_is_logged_like_any_source(self):
        self.run_main()
        # The dataset is in Data/Stata; Stata itself was never launched
        # (refuse_subprocess proves it); the receipt is in metadata.
        self.assertEqual(["person_id", "weight"],
                         self.nesstar._reopen_stata_output(self.stata / "level_01.dta", 2, 2))
        self.assertTrue((self.stata / "level_01.dta.names.json").is_file())
        self.assertTrue((self.metadata / "nesstar_conversion.json").is_file())
        summary = json.loads(
            (self.metadata / "stata_input_preparation.json").read_text())
        self.assertEqual("stata_created", summary["status"])
        self.assertEqual(1, len(summary["nesstar_converted"]))
        entry = [e for e in self.entries()
                 if e["kind"] == "converted_dataset"][0]
        self.assertEqual("nesstar", entry["converter"])
        self.assertIn("survey.Nesstar", entry["from"])
        self.assertIn("level_01.dta", entry["to"])

    def test_a_second_run_skips_on_the_receipt(self):
        self.run_main()
        first = len([e for e in self.entries()
                     if e["kind"] == "converted_dataset"])
        self.run_main()
        summary = json.loads(
            (self.metadata / "stata_input_preparation.json").read_text())
        self.assertEqual("already_stata_available", summary["status"])
        rows = (self.metadata / "stata_input_preparation.csv").read_text()
        self.assertIn("already_converted_from_nesstar", rows)
        # No second conversion, no second log entry.
        self.assertEqual(first, len([e for e in self.entries()
                                     if e["kind"] == "converted_dataset"]))

    def test_a_changed_container_is_offered_again(self):
        self.run_main()
        (self.original / "survey.Nesstar").write_bytes(b"NESSTARTnew data")
        plan = ensure_stata_inputs.plan_nesstar(
            [self.original / "survey.Nesstar"], self.metadata, self.survey)
        self.assertEqual(ensure_stata_inputs.ACTION_CONVERT_NESSTAR,
                         plan[0].action)

    def test_a_failed_container_is_a_logged_failure_and_a_nonzero_exit(self):
        with self.assertRaises(SystemExit) as caught:
            self.run_main(fail=True)
        self.assertEqual(1, caught.exception.code)
        summary = json.loads(
            (self.metadata / "stata_input_preparation.json").read_text())
        self.assertEqual("conversion_failed", summary["status"])
        entry = [e for e in self.entries()
                 if e["kind"] == "conversion_failed"][0]
        self.assertEqual("nesstar", entry["converter"])
        self.assertIn("survey.Nesstar", entry["why"])
        self.assertFalse((self.stata / "level_01.dta").exists())


class OverwriteRefusalIsHeldNotFailedTests(PipelineConvertsNesstarTests):
    """A container whose receipt no longer covers it re-offers, and the
    converter refuses to overwrite. That is a person's decision, not a
    failed run: the run must not exit nonzero, and the log must say who
    decides what next."""

    def test_a_refused_overwrite_holds_the_container(self):
        self.run_main()
        # The receipt dies with the container's bytes; the outputs stay.
        (self.original / "survey.Nesstar").write_bytes(b"NESSTARTcorrected")
        self.run_main()  # no SystemExit: held, not failed
        summary = json.loads(
            (self.metadata / "stata_input_preparation.json").read_text())
        self.assertEqual("conversion_held_back", summary["status"])
        self.assertEqual(1, len(summary["nesstar_held"]))
        entry = [e for e in self.entries()
                 if e["kind"] == "not_converted"
                 and "overwrite=true" in str(e.get("why"))][0]
        self.assertEqual("skipped", entry["outcome"])
        # The first conversion's output is untouched.
        self.assertEqual(["person_id", "weight"],
                         self.nesstar._reopen_stata_output(self.stata / "level_01.dta", 2, 2))

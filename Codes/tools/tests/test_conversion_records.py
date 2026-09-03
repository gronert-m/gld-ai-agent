"""Tests for what a conversion leaves behind.

The proprietary parser is not installed here, so a fake returns the report
shape the real package documents. Everything else runs for real: the parquet
is real, the .dta is real, the generated script is compiled and run as a
subprocess, and the receipts are read back with the readers that consume them.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import conversion_records as records  # noqa: E402
import nesstar  # noqa: E402
from packs import nesstar_pack  # noqa: E402
from registry import ToolRegistry  # noqa: E402

DDI_XML = (
    '<codeBook><fileDscr ID="F1"><fileTxt /></fileDscr>'
    '<var name="person_id" files="F1"><labl>Person ID</labl></var>'
    '<var name="weight" files="F1"><labl>Sampling weight</labl></var>'
    "</codeBook>"
)


def yes_gate(name: str, args: dict) -> bool:
    return True


class RecordsFixture(unittest.TestCase):
    """A real GLD container, converted for real except for the parser."""

    def setUp(self) -> None:
        if any(importlib.util.find_spec(name) is None
               for name in ("pandas", "pyarrow")):
            self.skipTest("pandas and pyarrow are needed for these tests")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.workspace = Path(self._tmp.name) / "GEO_2024_LFS"
        self.master = self.workspace / "GEO_2024_LFS_V01_M"
        self.harmonized = self.workspace / "GEO_2024_LFS_V01_M_V01_A_GLD"
        self.original = self.master / "Data" / "Original"
        self.original.mkdir(parents=True)
        self.harmonized.mkdir(parents=True)
        self.output = self.master / "Data" / "Stata"
        self.source = self.original / "survey.Nesstar"
        self.source.write_bytes(b"NESSTARTsource data")
        self.ddi = self.original / "ddi.xml"
        self.ddi.write_text(DDI_XML, encoding="utf-8")
        self.metadata = (self.harmonized / "Work" / "harmonization-readiness"
                         / "metadata")
        self.script = self.master / "Programs" / "GEO_2024_LFS_V01_M_nesstar_to_stata.py"

    def rel(self, path: Path) -> str:
        return path.relative_to(self.workspace).as_posix()

    @staticmethod
    def converter(rows: int = 2, names=("person_id", "weight"), datasets=("level_01",)):
        def convert(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path, options
            import pandas as pd

            blocks = {}
            for name in datasets:
                out = Path(output_dir) / f"{name}.parquet"
                frame = pd.DataFrame(
                    {names[0]: ["001", "002", "003"][:rows],
                     names[1]: ["1.5", "2.5", "3.5"][:rows]}
                )
                frame.to_parquet(out)
                blocks[name] = {
                    "fid": "F1", "rows": rows, "columns": 2,
                    "validation": {"passed": True},
                    "files": {"parquet": {"path": str(out)}},
                }
            return {"errors": [], "blocks": blocks}

        return convert

    def convert(self, metadata_dir=None, recorded_by="wb510859",
                converter=None, **args):
        registry = ToolRegistry(gate=yes_gate)
        nesstar_pack(registry, self.workspace,
                     metadata_dir=metadata_dir, recorded_by=recorded_by)
        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(converter or self.converter(),
                                             "1.0.7-test")):
            return json.loads(registry.execute(
                "convert_nesstar_to_dta",
                {"input_path": self.rel(self.source), **args},
            ))


class RecordWritingTests(RecordsFixture):
    def test_a_conversion_writes_the_script_the_report_and_both_receipts(self) -> None:
        result = self.convert()

        self.assertTrue(result["ok"], result)
        written = result["records"]["written"]
        self.assertTrue(result["records"]["ok"], result["records"])
        self.assertEqual(result["records"]["errors"], [])
        self.assertEqual(
            written["script"],
            "GEO_2024_LFS_V01_M/Programs/GEO_2024_LFS_V01_M_nesstar_to_stata.py")
        self.assertTrue(self.script.is_file())
        for name in ("nesstar_conversion.json", "nesstar_conversion.md",
                     "conversion_history.json", "manual_conversions.json"):
            self.assertTrue((self.metadata / name).is_file(), name)

    def test_the_report_names_the_script_and_the_two_limits(self) -> None:
        self.convert()

        report = json.loads((self.metadata / "nesstar_conversion.json").read_text())
        self.assertEqual(report["record"]["recorded_by"], "wb510859")
        self.assertEqual(report["record"]["datasets"][0]["rows"], 2)
        self.assertTrue(report["script"].endswith("_nesstar_to_stata.py"))
        text = (self.metadata / "nesstar_conversion.md").read_text()
        self.assertIn("keeps its leading", text)
        self.assertIn("Value labels do not", text)
        self.assertIn("--verify-only", text)

    def test_the_record_holds_paths_relative_to_the_survey_folder(self) -> None:
        self.convert()

        record = json.loads(
            (self.metadata / "nesstar_conversion.json").read_text())["record"]
        for value in (record["input_path"], record["ddi_path"],
                      record["output_directory"],
                      record["datasets"][0]["path"]):
            self.assertFalse(Path(value).is_absolute(), value)
            self.assertNotIn(str(self.workspace), value)
        self.assertEqual(record["base_from_script"], "../..")
        self.assertEqual(record["workspace_name"], "GEO_2024_LFS")

    def test_the_history_entry_has_the_keys_the_pipeline_reads(self) -> None:
        self.convert()

        blob = json.loads((self.metadata / "conversion_history.json").read_text())
        entry = blob["runs"][-1]
        self.assertEqual(entry["converter"], "nesstar")
        self.assertEqual(entry["status"], "nesstar_converted")
        self.assertEqual(entry["returncode"], 0)
        self.assertTrue(entry["at_utc"])
        self.assertTrue(entry["converted"][0]["target_exists"])
        self.assertGreater(entry["converted"][0]["target_size_bytes"], 0)

    def test_an_existing_history_is_appended_to_not_replaced(self) -> None:
        self.metadata.mkdir(parents=True)
        (self.metadata / "conversion_history.json").write_text(json.dumps(
            {"runs": [{"at_utc": "2026-01-01T00:00:00+00:00",
                       "status": "stata_created", "converted": []}]}))

        self.convert()

        runs = json.loads(
            (self.metadata / "conversion_history.json").read_text())["runs"]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["status"], "stata_created")
        self.assertEqual(runs[1]["status"], "nesstar_converted")

    def test_the_provenance_entry_is_written_where_data_check_reads_it(self) -> None:
        self.convert()

        blob = json.loads((self.metadata / "manual_conversions.json").read_text())
        entry = blob["manual_conversions"][0]
        # data_check resolves these against the raw _M folder, not the metadata
        self.assertEqual(entry["produced"], "Data/Stata/level_01.dta")
        self.assertEqual(entry["source_file"], "Data/Original/survey.Nesstar")
        self.assertEqual(entry["stem"], "level_01")
        self.assertEqual(entry["converted_by"], "wb510859")
        self.assertIn("nesstar-converter", entry["tool"])
        self.assertEqual(entry["recorded_by_tool"], "convert_nesstar_to_dta")
        self.assertEqual(
            entry["source_sha256"], records.sha256_of(self.source))

    def test_a_persons_own_entry_is_kept_and_flagged_not_overwritten(self) -> None:
        self.metadata.mkdir(parents=True)
        mine = {"stem": "level_01", "produced": "Data/Stata/level_01.dta",
                "source_file": "Data/Original/survey.Nesstar",
                "source_sha256": "abc", "converted_by": "A. Santos",
                "converted_on": "2026-01-01"}
        (self.metadata / "manual_conversions.json").write_text(
            json.dumps({"manual_conversions": [mine]}))

        result = self.convert()

        entries = json.loads(
            (self.metadata / "manual_conversions.json").read_text()
        )["manual_conversions"]
        self.assertIn(mine, entries)
        self.assertEqual(len(entries), 2)
        self.assertTrue(any("a person had already recorded" in note
                            for note in result["records"]["notes"]),
                        result["records"]["notes"])

    def test_our_own_earlier_entry_is_replaced_not_duplicated(self) -> None:
        self.convert()
        first = json.loads(
            (self.metadata / "manual_conversions.json").read_text()
        )["manual_conversions"]
        self.assertEqual(len(first), 1)

        self.convert(overwrite=True)

        second = json.loads(
            (self.metadata / "manual_conversions.json").read_text()
        )["manual_conversions"]
        self.assertEqual(len(second), 1)
        self.assertNotEqual(first[0]["converted_on"] + first[0]["source_sha256"],
                            "")

    def test_a_corrupt_receipt_is_kept_aside_not_overwritten(self) -> None:
        self.metadata.mkdir(parents=True)
        (self.metadata / "conversion_history.json").write_text("{ not json")

        result = self.convert()

        self.assertTrue(result["records"]["ok"], result["records"])
        kept = sorted((self.metadata / ".replaced").glob(
            "conversion_history.json.*"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_text(), "{ not json")
        self.assertTrue(any("could not be read" in note
                            for note in result["records"]["notes"]))
        runs = json.loads(
            (self.metadata / "conversion_history.json").read_text())["runs"]
        self.assertEqual(len(runs), 1)

    def test_a_rerun_refreshes_our_own_script_without_piling_up_copies(self) -> None:
        # Each run stamps a new time and new output hashes, so the text always
        # differs. A generated file is ours to rewrite; a copy per run would
        # just fill .replaced/.
        self.convert()
        self.convert(overwrite=True)
        result = self.convert(overwrite=True)

        self.assertFalse((self.master / "Programs" / ".replaced").exists())
        self.assertTrue(any("was rewritten for this run" in note
                            for note in result["records"]["notes"]))

    def test_a_file_we_did_not_write_is_kept_before_the_script_lands(self) -> None:
        (self.master / "Programs").mkdir(parents=True)
        self.script.write_text("* somebody put a do-file here\n", encoding="utf-8")

        result = self.convert()

        kept = sorted((self.master / "Programs" / ".replaced").glob(
            "*_nesstar_to_stata.py.*"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_text(), "* somebody put a do-file here\n")
        self.assertIn("was not written by this tool",
                      " ".join(result["records"]["notes"]))
        self.assertIn("GENERATED_BY", self.script.read_text())


class RecordSkipTests(RecordsFixture):
    def test_a_folder_outside_the_gld_layout_gets_no_script_and_says_why(self) -> None:
        loose = self.workspace / "loose"
        loose.mkdir()
        source = loose / "survey.Nesstar"
        source.write_bytes(b"NESSTARTsource data")
        (loose / "ddi.xml").write_text(DDI_XML, encoding="utf-8")

        registry = ToolRegistry(gate=yes_gate)
        nesstar_pack(registry, self.workspace)
        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(self.converter(), "1.0.7-test")):
            result = json.loads(registry.execute("convert_nesstar_to_dta", {
                "input_path": "loose/survey.Nesstar",
                "output_directory": "loose/out",
            }))

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["records"]["written"], {})
        self.assertEqual(len(result["records"]["skipped"]), 2)
        joined = " ".join(result["records"]["skipped"])
        self.assertIn("no conversion script", joined)
        self.assertIn("no metadata folder was given", joined)
        self.assertTrue((self.workspace / "loose" / "out" / "level_01.dta").is_file())

    def test_a_container_with_no_harmonized_folder_writes_the_script_only(self) -> None:
        import shutil
        shutil.rmtree(self.harmonized)

        result = self.convert()

        self.assertTrue(result["ok"], result)
        self.assertIn("script", result["records"]["written"])
        self.assertNotIn("history", result["records"]["written"])
        self.assertTrue(any("no metadata folder" in reason
                            for reason in result["records"]["skipped"]))

    def test_a_failed_record_does_not_fail_a_finished_conversion(self) -> None:
        self.metadata.mkdir(parents=True)
        os.chmod(self.metadata, 0o500)
        self.addCleanup(os.chmod, self.metadata, 0o700)
        if os.access(self.metadata, os.W_OK):
            self.skipTest("this user can write into a read-only folder")

        result = self.convert()

        self.assertTrue(result["ok"], result)
        self.assertTrue((self.output / "level_01.dta").is_file())
        self.assertFalse(result["records"]["ok"])
        self.assertTrue(result["records"]["errors"])

    def test_a_symlinked_programs_folder_is_refused_without_naming_it(self) -> None:
        outside = Path(self._tmp.name) / "OUTSIDE-FOLDER-NAME"
        outside.mkdir()
        (self.master / "Programs").symlink_to(outside)

        result = self.convert()

        self.assertTrue(result["ok"], result)
        self.assertFalse(result["records"]["ok"])
        error = " ".join(result["records"]["errors"])
        self.assertIn("resolves outside the workspace", error)
        # the refusal names neither path
        self.assertNotIn("OUTSIDE-FOLDER-NAME", error)
        self.assertNotIn(str(self.workspace), error)
        self.assertNotIn("/private", error)
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_symlinked_metadata_folder_is_refused_without_naming_it(self) -> None:
        outside = Path(self._tmp.name) / "OUTSIDE-FOLDER-NAME"
        outside.mkdir()
        parent = self.harmonized / "Work" / "harmonization-readiness"
        parent.mkdir(parents=True)
        (parent / "metadata").symlink_to(outside)

        result = self.convert()

        self.assertTrue(result["ok"], result)
        self.assertFalse(result["records"]["ok"])
        error = " ".join(result["records"]["errors"])
        self.assertIn("outside the workspace", error)
        self.assertNotIn("OUTSIDE-FOLDER-NAME", error)
        self.assertNotIn("/private", error)
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_receipt_symlinked_out_never_writes_through_it(self) -> None:
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()
        victim = outside / "victim.json"
        victim.write_text('{"keep": "me"}')
        self.metadata.mkdir(parents=True)
        (self.metadata / "manual_conversions.json").symlink_to(victim)

        result = self.convert()

        self.assertTrue(result["ok"], result)
        self.assertFalse(result["records"]["ok"])
        self.assertIn("symlink", " ".join(result["records"]["errors"]))
        self.assertEqual(victim.read_text(), '{"keep": "me"}')

    def test_an_unforeseen_error_reaches_the_model_without_a_path(self) -> None:
        with mock.patch.object(
            records, "_append_history",
            side_effect=OSError(f"disk trouble at {self.metadata}/x.json"),
        ):
            result = self.convert()

        self.assertTrue(result["ok"], result)
        error = " ".join(result["records"]["errors"])
        self.assertIn("history: OSError", error)
        self.assertNotIn(str(self.metadata), error)
        self.assertNotIn("/private", error)
        self.assertIn("<", error)

    def test_the_model_cannot_redirect_the_records(self) -> None:
        registry = ToolRegistry(gate=yes_gate)
        nesstar_pack(registry, self.workspace, metadata_dir=self.metadata)
        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(self.converter(), "1.0.7-test")):
            result = json.loads(registry.execute("convert_nesstar_to_dta", {
                "input_path": self.rel(self.source),
                "metadata_dir": "elsewhere",
            }))

        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "TypeError")
        self.assertFalse((self.workspace / "elsewhere").exists())

    def test_a_metadata_folder_outside_the_workspace_is_refused(self) -> None:
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()

        result = self.convert(metadata_dir=outside)

        self.assertTrue(result["ok"], result)
        self.assertFalse(result["records"]["ok"])
        self.assertIn("outside the workspace", " ".join(result["records"]["errors"]))
        self.assertEqual(list(outside.iterdir()), [])


class GeneratedScriptTests(RecordsFixture):
    def script_run(self, *flags, cwd=None):
        return subprocess.run(
            [sys.executable, str(self.script), *flags],
            capture_output=True, text=True, timeout=180,
            cwd=str(cwd or self.workspace),
            env={**os.environ, "GLD_TOOLS_DIR": str(TOOLS)},
        )

    def test_the_script_is_valid_python_and_embeds_the_record_as_data(self) -> None:
        self.convert()
        text = self.script.read_text(encoding="utf-8")

        compile(text, str(self.script), "exec")
        self.assertIn("NESSTART signature", text)
        self.assertIn("keeps any leading zero", text)
        self.assertIn("--verify-only", text)
        self.assertIn('pip install "nesstar-converter>=1.0.7,<2"', text)
        # the facts live on comment lines, which no value can end
        facts = {line.split(None, 2)[1]: line.split(None, 2)[2]
                 for line in text.splitlines()
                 if line.startswith("#   ") and len(line.split(None, 2)) == 3}
        self.assertEqual(facts["container"],
                         "GEO_2024_LFS_V01_M/Data/Original/survey.Nesstar")
        self.assertEqual(facts["confirmed"], "by  wb510859")
        self.assertIn("#   level_01  (2 rows, 2 columns)", text)

    def test_verify_only_passes_on_the_files_it_just_made(self) -> None:
        self.convert()

        done = self.script_run("--verify-only")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        report = json.loads(done.stdout)
        self.assertTrue(report["ok"])
        self.assertEqual(report["checked"], 1)
        self.assertTrue(report["source_unchanged"])
        entry = report["datasets"][0]
        self.assertTrue(entry["rows_match"])
        self.assertTrue(entry["columns_match"])
        self.assertTrue(entry["unchanged_since_conversion"])
        self.assertEqual(entry["labels_present"], 2)

    def test_verify_only_fails_when_an_output_is_gone(self) -> None:
        self.convert()
        (self.output / "level_01.dta").unlink()

        done = self.script_run("--verify-only")

        self.assertEqual(done.returncode, 1)
        report = json.loads(done.stdout)
        self.assertFalse(report["ok"])
        self.assertIn("not there", " ".join(report["problems"]))

    def test_verify_only_fails_when_the_container_was_replaced(self) -> None:
        self.convert()
        self.source.write_bytes(b"NESSTARTdifferent data entirely")

        done = self.script_run("--verify-only")

        self.assertEqual(done.returncode, 1)
        report = json.loads(done.stdout)
        self.assertFalse(report["source_unchanged"])
        self.assertIn("no longer matches the hash", " ".join(report["problems"]))

    def test_verify_only_notices_a_file_edited_after_the_conversion(self) -> None:
        self.convert()
        import pandas as pd
        pd.DataFrame({"person_id": ["001", "002"], "weight": ["9", "9"]}).to_stata(
            self.output / "level_01.dta", write_index=False, version=118)

        done = self.script_run("--verify-only")

        report = json.loads(done.stdout)
        entry = report["datasets"][0]
        self.assertFalse(entry["unchanged_since_conversion"])
        self.assertTrue(entry["rows_match"])
        self.assertEqual(entry["labels_present"], 0)

    def test_the_script_refuses_to_run_from_a_renamed_folder(self) -> None:
        self.convert()
        moved = self.workspace.parent / "SOMETHING_ELSE"
        self.workspace.rename(moved)
        self.addCleanup(lambda: moved.exists() and moved.rename(self.workspace))
        script = moved / self.script.relative_to(self.workspace)

        done = subprocess.run(
            [sys.executable, str(script), "--verify-only"],
            capture_output=True, text=True, timeout=180,
            env={**os.environ, "GLD_TOOLS_DIR": str(TOOLS)},
        )

        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("expects to sit inside GEO_2024_LFS", done.stderr)
        self.assertIn("--base", done.stderr)

    def test_the_script_accepts_a_renamed_folder_when_told(self) -> None:
        self.convert()
        moved = self.workspace.parent / "SOMETHING_ELSE"
        self.workspace.rename(moved)
        self.addCleanup(lambda: moved.exists() and moved.rename(self.workspace))
        script = moved / self.script.relative_to(self.workspace)

        done = subprocess.run(
            [sys.executable, str(script), "--verify-only", "--base", str(moved)],
            capture_output=True, text=True, timeout=180,
            env={**os.environ, "GLD_TOOLS_DIR": str(TOOLS)},
        )

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(json.loads(done.stdout)["ok"])

    def test_the_script_says_what_to_do_when_the_tools_are_missing(self) -> None:
        # The recorded folder is real on this machine, so the test rewrites it
        # to prove the message a colleague sees on a machine where it is not.
        self.convert()
        text = self.script.read_text(encoding="utf-8")
        moved = Path(self._tmp.name) / "copy.py"
        moved.write_text(
            text.replace(f"RECORDED_TOOLS_DIR = {str(TOOLS)!r}",
                         "RECORDED_TOOLS_DIR = '/nowhere/gld/tools'"),
            encoding="utf-8")

        done = subprocess.run(
            [sys.executable, str(moved), "--verify-only",
             "--base", str(self.workspace)],
            capture_output=True, text=True, timeout=180,
            env={key: value for key, value in os.environ.items()
                 if key != "GLD_TOOLS_DIR"},
        )

        self.assertEqual(done.returncode, 1)
        self.assertIn("Cannot find the GLD tools folder", done.stderr)
        self.assertIn("/nowhere/gld/tools", done.stderr)
        self.assertIn("GLD_TOOLS_DIR", done.stderr)

    def test_a_hostile_dataset_name_cannot_put_code_in_the_script(self) -> None:
        # A name that is legal as a filename, so it reaches the generator.
        nasty = 'x"""; import os; os.system("id") #'
        self.convert(converter=self.converter(datasets=(nasty,)))
        text = self.script.read_text(encoding="utf-8")

        compile(text, str(self.script), "exec")
        # the record cannot end the raw string it sits in
        embedded = text.split('json.loads(r"""', 1)[1].split('""")', 1)[0]
        self.assertNotIn('"""', embedded)
        self.assertIn('\\"\\"\\"', embedded)
        # running it does what it always does, and nothing else
        done = self.script_run("--verify-only")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(json.loads(done.stdout)["ok"])
        # the name survives as data, on one printable line
        record = json.loads(
            (self.metadata / "nesstar_conversion.json").read_text())["record"]
        self.assertEqual(record["datasets"][0]["dataset"], nasty)


class GeneratorSafetyTests(unittest.TestCase):
    """The renderer alone, against values no filesystem would allow."""

    def config(self, dataset: str) -> dict:
        return {
            "record_version": 1, "tool": "convert_nesstar_to_dta",
            "created_at_utc": "2026-09-02T00:00:00+00:00",
            "recorded_by": "wb510859", "workspace_name": "GEO_2024_LFS",
            "base_from_script": "../..", "input_path": "a/b.Nesstar",
            "ddi_path": "a/ddi.xml", "output_directory": "a/Stata",
            "source_sha256": "0" * 64, "ddi_sha256": "1" * 64,
            "parser": "nesstar-converter", "parser_version": "1.0.7",
            "stata_format_version": 118,
            "datasets": [{"dataset": dataset, "path": "a/Stata/x.dta",
                          "rows": 1, "columns": 1, "sha256": "2" * 64,
                          "column_names": [dataset], "column_names_truncated": False}],
        }

    def test_a_triple_quote_and_a_newline_stay_inside_the_data(self) -> None:
        text = records.render_script(
            self.config('a"""\nimport os\nos.system("id")\n#'),
            Path("/opt/gld/tools"), "x_nesstar_to_stata.py")

        compile(text, "generated", "exec")
        namespace: dict = {}
        exec(compile(text.split("def find_tools")[0], "generated", "exec"), namespace)
        self.assertEqual(namespace["GENERATED_BY"], "convert_nesstar_to_dta")
        self.assertIn("import os", namespace["RECORD"]["datasets"][0]["dataset"])
        self.assertEqual(namespace["RECORDED_TOOLS_DIR"], "/opt/gld/tools")
        # the name reached a comment line, and ended nothing
        self.assertTrue(any(line.startswith("#   a\"\"\"")
                            for line in text.splitlines()), text[:2000])

    def test_a_backslash_ending_and_unicode_survive(self) -> None:
        text = records.render_script(
            self.config("ա" * 30 + "\\"), Path("C:\\GLD\\tools"),
            "x_nesstar_to_stata.py")

        compile(text, "generated", "exec")
        namespace: dict = {}
        exec(compile(text.split("def find_tools")[0], "generated", "exec"), namespace)
        self.assertTrue(namespace["RECORD"]["datasets"][0]["dataset"].endswith("\\"))
        self.assertEqual(namespace["RECORDED_TOOLS_DIR"], "C:\\GLD\\tools")

    def test_a_record_that_cannot_be_embedded_is_refused(self) -> None:
        with mock.patch.object(records.json, "dumps",
                               return_value='{"x": """}'):
            with self.assertRaises(RuntimeError):
                records.render_script(self.config("x"), Path("/t"), "s.py")


class ParserFailureTests(RecordsFixture):
    def test_a_parser_error_reaches_the_model_without_any_path(self) -> None:
        secret = self.workspace / "GEO_2024_LFS_V01_M" / "Data" / "Stata"

        def exploding(nesstar_path, ddi_path, output_dir, **options):
            raise OSError(
                f"Cannot save file into a non-existent directory: '{output_dir}'")

        result = self.convert(converter=exploding)

        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "RuntimeError")
        self.assertIn("The Nesstar parser failed on", result["error"])
        self.assertIn("GEO_2024_LFS_V01_M/Data/Original/survey.Nesstar",
                      result["error"])
        self.assertNotIn(str(secret), result["error"])
        self.assertNotIn(str(self.workspace), result["error"])
        self.assertNotIn("/var/folders", result["error"])
        self.assertNotIn("/private", result["error"])

    def test_the_detail_helper_hides_windows_and_posix_paths(self) -> None:
        exc = OSError(r"failed on C:\Users\wb510859\OneDrive\GLD\x.dta and /home/a/b")

        detail = records.safe_detail(exc)

        self.assertNotIn("wb510859", detail)
        self.assertNotIn("/home/a/b", detail)
        self.assertIn("OSError", detail)
        self.assertIn("<path>", detail)


class RerunTests(RecordsFixture):
    def record(self) -> dict:
        return json.loads(
            (self.metadata / "nesstar_conversion.json").read_text())["record"]

    def test_a_rerun_that_agrees_with_the_record_passes(self) -> None:
        self.convert()

        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(self.converter(), "1.0.7-test")):
            result = nesstar.rerun_from_record(
                self.workspace, self.record(), overwrite=True)

        self.assertTrue(result["ok"], result)
        self.assertTrue(result["matches_record"])
        self.assertEqual(result["differences"], [])
        self.assertTrue(result["source_unchanged"])

    def test_a_rerun_that_produces_different_counts_fails_loudly(self) -> None:
        self.convert()

        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(self.converter(rows=3), "1.0.7-test")):
            result = nesstar.rerun_from_record(
                self.workspace, self.record(), overwrite=True)

        self.assertFalse(result["ok"])
        self.assertFalse(result["matches_record"])
        self.assertIn("2 rows and 2 columns when recorded, 3 and 2 now",
                      " ".join(result["differences"]))

    def test_a_rerun_reports_a_dataset_that_is_no_longer_there(self) -> None:
        self.convert()

        with mock.patch.object(
            nesstar, "_load_nesstar_converter",
            return_value=(self.converter(datasets=("level_02",)), "1.0.7-test"),
        ):
            result = nesstar.rerun_from_record(
                self.workspace, self.record(), overwrite=True)

        self.assertFalse(result["ok"])
        joined = " ".join(result["differences"])
        self.assertIn("level_01: in the record, not in the container now", joined)
        self.assertIn("level_02: in the container now, not in the record", joined)

    def test_a_rerun_refuses_to_replace_a_file_by_default(self) -> None:
        self.convert()

        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(self.converter(), "1.0.7-test")):
            with self.assertRaises(FileExistsError):
                nesstar.rerun_from_record(self.workspace, self.record())


class ReportTableSafetyTests(RecordsFixture):
    """A name from inside the container cannot forge a row in the report."""

    def test_pipes_and_backticks_in_a_name_cannot_add_columns(self) -> None:
        import re

        nasty = "a | b | 999 | 999 | yes` and `x"
        self.convert(converter=self.converter(datasets=(nasty,)))

        md = (self.metadata / "nesstar_conversion.md").read_text()
        rows = [line for line in md.splitlines() if line.startswith("| ")]
        header = next(line for line in rows if "Dataset" in line)
        expected = len(re.findall(r"(?<!\\)\|", header)) - 1
        for row in rows:
            if row.startswith("|---") or "Dataset" in row:
                continue
            self.assertEqual(len(re.findall(r"(?<!\\)\|", row)) - 1, expected, row)
        self.assertNotIn("`` and ``", md)
        # the exact name is still recorded, unescaped, as data
        record = json.loads(
            (self.metadata / "nesstar_conversion.json").read_text())["record"]
        self.assertEqual(record["datasets"][0]["dataset"], nasty)


class VerifyRecordSafetyTests(RecordsFixture):
    """The record travels in an editable file, so verify never trusts it."""

    def test_a_recorded_path_outside_the_survey_is_refused_not_read(self) -> None:
        secret = Path(self._tmp.name) / "secret.dta"
        secret.write_bytes(b"not yours")

        result = nesstar.verify_from_record(self.workspace, {
            "datasets": [{"dataset": "d", "path": f"../{secret.name}",
                          "rows": 1, "columns": 1, "sha256": "x" * 64}],
        })

        self.assertFalse(result["ok"])
        self.assertIn("outside the survey folder", " ".join(result["problems"]))
        entry = result["datasets"][0]
        self.assertFalse(entry["exists"])
        self.assertIsNone(entry["unchanged_since_conversion"])

    def test_a_malformed_record_says_so_instead_of_crashing(self) -> None:
        for bad in ({}, {"datasets": "nope"}, {"datasets": 3}):
            result = nesstar.verify_from_record(self.workspace, bad)
            self.assertFalse(result["ok"])
            self.assertIn("holds no list of datasets", " ".join(result["problems"]))

        result = nesstar.verify_from_record(
            self.workspace, {"datasets": ["a string", 7]})
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["problems"]), 2)
        self.assertIn("not an object", result["problems"][0])

    def test_a_record_with_no_datasets_at_all_is_not_a_pass(self) -> None:
        result = nesstar.verify_from_record(self.workspace, {"datasets": []})

        self.assertFalse(result["ok"])
        self.assertEqual(result["checked"], 0)


class HelperTests(unittest.TestCase):
    def test_clean_text_drops_control_characters_and_folds_lines(self) -> None:
        self.assertEqual(records.clean_text("a\x1b[2Kb\nc"), "a[2Kb c")
        self.assertEqual(records.clean_text("x" * 400, 10), "x" * 10)
        self.assertEqual(records.clean_text(None), "None")

    def test_relative_to_workspace_refuses_an_outside_path_without_naming_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            workspace.mkdir()
            outside = Path(tmp) / "secret-folder-name"
            outside.mkdir()
            with self.assertRaises(ValueError) as caught:
                records.relative_to_workspace(outside, workspace)
            self.assertNotIn("secret-folder-name", str(caught.exception))

    def test_the_walk_up_is_exact_for_every_depth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "ws"
            (workspace / "a" / "b").mkdir(parents=True)
            self.assertEqual(records._relative_walk_up(workspace, workspace), ".")
            self.assertEqual(
                records._relative_walk_up(workspace / "a", workspace), "..")
            self.assertEqual(
                records._relative_walk_up(workspace / "a" / "b", workspace),
                "../..")


if __name__ == "__main__":
    unittest.main()

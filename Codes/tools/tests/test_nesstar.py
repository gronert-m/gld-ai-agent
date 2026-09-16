"""Tests for the Nesstar conversion tool.

The proprietary parser is not installed here, so every test that needs it
substitutes a fake that returns the report shape the real package documents.
Everything downstream of the parser - the DDI reading, the Stata writing, the
reopen check, the publish step, and the confinement rules - runs for real.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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


def no_gate(name: str, args: dict) -> bool:
    return False


class NesstarFixture(unittest.TestCase):
    """A workspace holding one GLD raw master folder with a Nesstar source."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.workspace = Path(self._tmp.name) / "ws"
        self.workspace.mkdir()
        self.outside = Path(self._tmp.name) / "outside"
        self.outside.mkdir()
        self.original = (
            self.workspace / "GFFS" / "ARM" / "ARM_2024_LFS"
            / "ARM_2024_LFS_V01_M" / "Data" / "Original"
        )
        self.original.mkdir(parents=True)
        self.source = self.original / "survey.Nesstar"
        self.source.write_bytes(b"NESSTARTsource data")
        self.ddi = self.original / "ddi.xml"
        self.ddi.write_text(DDI_XML, encoding="utf-8")
        self.output = self.original.parent / "Stata"
        self.registry = ToolRegistry(gate=yes_gate)
        nesstar_pack(self.registry, self.workspace)

    def rel(self, path: Path) -> str:
        return path.relative_to(self.workspace).as_posix()

    def call(self, args: dict, registry=None) -> dict:
        registry = registry or self.registry
        return json.loads(registry.execute("convert_nesstar_to_dta", args))

    @staticmethod
    def fake_converter(errors=None, rows=2, columns=2, real_parquet=False):
        """Stand in for nesstar_converter.convert_nesstar."""

        def convert(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path
            if options.get("formats") != ["parquet"]:
                raise AssertionError("Wrapper must request a lossless intermediate")
            output = Path(output_dir) / "level_01.parquet"
            if real_parquet:
                import pandas as pd

                pd.DataFrame(
                    {"person_id": ["001", "002"], "weight": ["1.5", "2.5"]}
                ).head(rows).to_parquet(output)
            else:
                output.write_bytes(b"converted parquet")
            return {
                "errors": errors or [],
                "blocks": {
                    "level_01": {
                        "fid": "F1",
                        "rows": rows,
                        "columns": columns,
                        "validation": {"passed": True},
                        "files": {"parquet": {"path": str(output)}},
                    }
                },
            }

        return convert

    @staticmethod
    def fake_multi_converter(blocks_and_files, real_parquet=False, subfolders=False):
        """A parser reporting several blocks.

        Each entry is (block name, staged file stem), so a test can make two
        differently-named blocks stage onto one filename.
        """

        def convert(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path, options
            blocks = {}
            for index, (name, stem) in enumerate(blocks_and_files, 1):
                folder = Path(output_dir)
                if subfolders:
                    folder = folder / f"b{index}"
                    folder.mkdir(parents=True, exist_ok=True)
                output = folder / f"{stem}.parquet"
                if real_parquet:
                    import pandas as pd

                    pd.DataFrame({"person_id": ["001", "002"],
                                  "weight": ["1.5", "2.5"]}).to_parquet(output)
                else:
                    output.write_bytes(b"converted parquet")
                blocks[name] = {
                    "fid": "F1", "rows": 2, "columns": 2,
                    "validation": {"passed": True},
                    "files": {"parquet": {"path": str(output)}},
                }
            return {"errors": [], "blocks": blocks}

        return convert

    @staticmethod
    def fake_stata_writer(parquet_path, stata_path, labels, **counts):
        if parquet_path.read_bytes() != b"converted parquet":
            raise AssertionError("Unexpected intermediate content")
        if counts != {"expected_rows": 2, "expected_columns": 2}:
            raise AssertionError("Unexpected conversion metadata")
        import pandas as pd

        pd.DataFrame({"person_id": ["001", "002"], "weight": ["1.5", "2.5"]}).to_stata(
            stata_path, write_index=False, version=118)
        return [{"source_ordinal": ordinal, "source_name": name, "target_name": name}
                for ordinal, name in enumerate(("person_id", "weight"), 1)]

    def patched(self, converter=None):
        """Patch the parser and the two pandas-dependent helpers."""
        return (
            mock.patch.object(
                nesstar, "_load_nesstar_converter",
                return_value=(converter or self.fake_converter(), "1.0.7-test"),
            ),
            mock.patch.object(
                nesstar, "_write_unicode_stata",
                side_effect=self.fake_stata_writer,
            ),
            mock.patch.object(
                nesstar, "_reopen_stata_output",
                return_value=["person_id", "weight"],
            ),
        )


class NesstarPackTests(NesstarFixture):
    def test_the_tool_is_registered_and_gated(self) -> None:
        schemas = {tool["name"]: tool for tool in self.registry.schemas()}

        self.assertIn("convert_nesstar_to_dta", schemas)
        self.assertEqual(
            schemas["convert_nesstar_to_dta"]["input_schema"]["required"],
            ["input_path"],
        )
        self.assertTrue(self.registry._tools["convert_nesstar_to_dta"].gated)

    def test_nothing_runs_and_nothing_is_written_without_a_typed_yes(self) -> None:
        refusing = ToolRegistry(gate=no_gate)
        nesstar_pack(refusing, self.workspace)

        with mock.patch.object(nesstar, "_load_nesstar_converter") as loader:
            result = self.call({"input_path": self.rel(self.source)}, refusing)

        self.assertFalse(result["ok"])
        self.assertIn("did not confirm", result["error"])
        loader.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_the_gate_sees_the_real_arguments(self) -> None:
        seen: list[tuple[str, dict]] = []

        def recording_gate(name: str, args: dict) -> bool:
            seen.append((name, dict(args)))
            return False

        registry = ToolRegistry(gate=recording_gate)
        nesstar_pack(registry, self.workspace)
        self.call({"input_path": self.rel(self.source), "overwrite": True}, registry)

        self.assertEqual(seen[0][0], "convert_nesstar_to_dta")
        self.assertTrue(seen[0][1]["overwrite"])
        self.assertEqual(seen[0][1]["input_path"], self.rel(self.source))


class NesstarConversionTests(NesstarFixture):
    def test_converts_into_the_inferred_gld_stata_folder(self) -> None:
        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertTrue(result["ok"], result)
        published = self.output / "level_01.dta"
        self.assertTrue(published.is_file())
        self.assertEqual(self.source.read_bytes(), b"NESSTARTsource data")
        self.assertEqual(result["datasets_converted"], 1)
        self.assertEqual(result["total_rows"], 2)
        self.assertEqual(result["parser_version"], "1.0.7-test")
        self.assertEqual(result["stata_format_version"], 118)
        self.assertEqual(result["outputs"][0]["path"], self.rel(published))
        self.assertFalse(result["outputs"][0]["replaced_existing_file"])
        self.assertIn("leading zeros", result["metadata"]["value_types"])

    def test_an_existing_output_is_kept_unless_overwrite_is_asked_for(self) -> None:
        self.output.mkdir(parents=True)
        existing = self.output / "level_01.dta"
        existing.write_bytes(b"original output")

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "FileExistsError")
        self.assertEqual(existing.read_bytes(), b"original output")

    def test_overwrite_keeps_the_replaced_file_and_says_where(self) -> None:
        self.output.mkdir(parents=True)
        (self.output / "level_01.dta").write_bytes(b"original output")

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call(
                {"input_path": self.rel(self.source), "overwrite": True}
            )

        self.assertTrue(result["ok"], result)
        self.assertEqual(nesstar._reopen_stata_output(self.output / "level_01.dta", 2, 2),
                         ["person_id", "weight"])
        self.assertTrue(result["outputs"][0]["replaced_existing_file"])
        # nothing is destroyed: the old file is kept, and the report says where
        kept = self.workspace / result["outputs"][0]["replaced_file_kept_at"]
        self.assertEqual(kept.read_bytes(), b"original output")
        self.assertEqual(kept.parent.name, ".replaced")

    def test_a_first_conversion_reports_no_replaced_file(self) -> None:
        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertIsNone(result["outputs"][0]["replaced_file_kept_at"])
        self.assertFalse((self.output / ".replaced").exists())

    def test_a_partial_parser_result_publishes_nothing(self) -> None:
        converter = self.fake_converter(errors=["Block F2 could not be extracted"])
        loader, writer, reopen = self.patched(converter)
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("conversion was incomplete", result["error"])
        self.assertFalse((self.output / "level_01.dta").exists())
        self.assertEqual(list(self.output.glob(".nesstar-conversion-*")), [])

    def test_a_file_without_the_signature_is_refused(self) -> None:
        self.source.write_bytes(b"not a Nesstar file")

        result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("NESSTART signature", result["error"])

    def test_a_missing_parser_package_names_the_pip_command(self) -> None:
        with mock.patch.object(
            nesstar.importlib, "import_module", side_effect=ImportError("nope")
        ):
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn('pip install "nesstar-converter>=1.0.7,<2"', result["error"])

    def test_a_source_outside_the_survey_layout_needs_an_output_folder(self) -> None:
        loose = self.workspace / "loose.Nesstar"
        loose.write_bytes(b"NESSTARTsource data")
        (self.workspace / "ddi.xml").write_text(DDI_XML, encoding="utf-8")

        result = self.call({"input_path": "loose.Nesstar"})

        self.assertFalse(result["ok"])
        self.assertIn("output_directory is required", result["error"])


class NesstarConfinementTests(NesstarFixture):
    def test_an_output_folder_outside_the_workspace_is_refused(self) -> None:
        result = self.call({
            "input_path": self.rel(self.source),
            "output_directory": "../outside",
        })

        self.assertFalse(result["ok"])
        self.assertIn("outside workspace", result["error"])
        self.assertNotIn(str(self.outside), result["error"])

    def test_a_symlinked_stata_folder_does_not_carry_the_write_outside(self) -> None:
        try:
            self.output.symlink_to(self.outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("outside the workspace", result["error"])
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_a_symlinked_ddi_is_not_discovered(self) -> None:
        self.ddi.unlink()
        secret = self.outside / "secret.xml"
        secret.write_text(DDI_XML.replace("Person ID", "OUTSIDE"), encoding="utf-8")
        try:
            (self.original / "ddi.xml").symlink_to(secret)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")

        result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("No companion DDI XML", result["error"])

    def test_a_ddi_that_declares_entities_is_refused(self) -> None:
        self.ddi.write_text(
            '<?xml version="1.0"?><!DOCTYPE codeBook ['
            '<!ENTITY lol "haha"><!ENTITY lol2 "&lol;&lol;">'
            ']><codeBook><fileDscr ID="F1"/></codeBook>',
            encoding="utf-8",
        )

        result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("declares XML entities", result["error"])

    def test_an_oversized_ddi_is_refused(self) -> None:
        with mock.patch.object(nesstar, "MAX_DDI_BYTES", 10):
            result = self.call({
                "input_path": self.rel(self.source),
                "ddi_path": self.rel(self.ddi),
            })

        self.assertFalse(result["ok"])
        self.assertIn("larger than", result["error"])

    def test_an_entity_declaration_is_caught_in_utf16_too(self) -> None:
        self.ddi.write_bytes(
            ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE codeBook ['
             '<!ENTITY lol "haha">]><codeBook><fileDscr ID="F1"/></codeBook>')
            .encode("utf-16")
        )

        result = self.call({
            "input_path": self.rel(self.source),
            "ddi_path": self.rel(self.ddi),
        })

        self.assertFalse(result["ok"])
        self.assertIn("declares XML entities", result["error"])

    def test_a_hostile_xml_is_refused_before_discovery_parses_it(self) -> None:
        # auto-discovery must apply the guard, not only the named-file path
        self.ddi.rename(self.original / "codebook.xml")
        (self.original / "hostile.xml").write_text(
            '<?xml version="1.0"?><!DOCTYPE codeBook [<!ENTITY lol "haha">]>'
            '<codeBook><fileDscr ID="F1"/></codeBook>',
            encoding="utf-8",
        )

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        # the hostile file was skipped, so the good one is the single candidate
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["ddi"], self.rel(self.original / "codebook.xml"))

    def test_an_xml_without_dataset_descriptions_is_refused(self) -> None:
        self.ddi.write_text("<codeBook><stdyDscr /></codeBook>", encoding="utf-8")

        result = self.call({
            "input_path": self.rel(self.source),
            "ddi_path": self.rel(self.ddi),
        })

        self.assertFalse(result["ok"])
        self.assertIn("no fileDscr", result["error"])

    def test_two_candidate_ddi_files_ask_for_one_to_be_named(self) -> None:
        (self.original / "other.xml").write_text(DDI_XML, encoding="utf-8")
        self.ddi.rename(self.original / "first.xml")

        result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("Multiple companion DDI XML files", result["error"])

    def test_an_error_names_the_path_as_given_not_the_resolved_one(self) -> None:
        result = self.call({"input_path": "GFFS/nowhere.Nesstar"})

        self.assertFalse(result["ok"])
        self.assertIn("GFFS/nowhere.Nesstar", result["error"])
        self.assertNotIn(str(self.workspace), result["error"])


class NesstarPublishSafetyTests(NesstarFixture):
    """The review findings about the write path, one test each."""

    def _existing_output(self) -> Path:
        self.output.mkdir(parents=True)
        target = self.output / "level_01.dta"
        target.write_bytes(b"THE ONLY COPY OF THE SURVEY FILE")
        return target

    def test_a_symlinked_replaced_folder_cannot_carry_a_file_outside(self) -> None:
        self._existing_output()
        try:
            (self.output / ".replaced").symlink_to(self.outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call(
                {"input_path": self.rel(self.source), "overwrite": True}
            )

        self.assertFalse(result["ok"])
        self.assertIn("backup folder", result["error"])
        # the survey file never moved, and nothing reached the outside folder
        self.assertEqual((self.output / "level_01.dta").read_bytes(),
                         b"THE ONLY COPY OF THE SURVEY FILE")
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_a_replaced_path_that_is_a_file_is_refused(self) -> None:
        self._existing_output()
        (self.output / ".replaced").write_text("not a folder")

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call(
                {"input_path": self.rel(self.source), "overwrite": True}
            )

        self.assertFalse(result["ok"])
        self.assertIn("not a plain directory", result["error"])
        self.assertEqual((self.output / "level_01.dta").read_bytes(),
                         b"THE ONLY COPY OF THE SURVEY FILE")

    def test_two_datasets_wanting_one_filename_are_refused_before_any_move(self) -> None:
        converter = self.fake_multi_converter(
            [("first", "level_01"), ("second", "level_01")], subfolders=True)
        loader, writer, reopen = self.patched(converter)
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("same file", result["error"])
        self.assertFalse((self.output / "level_01.dta").exists())

    def test_two_block_names_differing_only_in_case_are_refused(self) -> None:
        converter = self.fake_multi_converter(
            [("first", "level_01"), ("second", "LEVEL_01")], subfolders=True)
        loader, writer, reopen = self.patched(converter)
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertFalse((self.output / "level_01.dta").exists())
        self.assertFalse((self.output / "LEVEL_01.dta").exists())

    def test_two_real_datasets_still_publish(self) -> None:
        converter = self.fake_multi_converter(
            [("level_01", "level_01"), ("level_02", "level_02")])
        loader, writer, reopen = self.patched(converter)
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["datasets_converted"], 2)
        self.assertTrue((self.output / "level_01.dta").is_file())
        self.assertTrue((self.output / "level_02.dta").is_file())

    def test_a_parser_written_stata_file_is_ignored(self) -> None:
        # The parser may write .dta itself. Only our own write casts to text,
        # attaches labels, and checks the rows, so its file must not be used.
        def converter(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path, options
            folder = Path(output_dir)
            (folder / "level_01.parquet").write_bytes(b"converted parquet")
            planted = folder / "planted.dta"
            planted.write_bytes(b"PARSER WROTE THIS, UNVALIDATED")
            return {"errors": [], "blocks": {"level_01": {
                "fid": "F1", "rows": 2, "columns": 2,
                "validation": {"passed": True},
                "files": {"parquet": {"path": str(folder / "level_01.parquet")},
                          "stata": {"path": str(planted)}}}}}

        loader, writer, reopen = self.patched(converter)
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertTrue(result["ok"], result)
        # our own write won: the published file is the one we wrote
        self.assertEqual(nesstar._reopen_stata_output(self.output / "level_01.dta", 2, 2),
                         ["person_id", "weight"])
        self.assertFalse((self.output / "planted.dta").exists())

    def test_source_or_ddi_changed_during_conversion_publishes_nothing(self):
        for changed in (self.source, self.ddi):
            with self.subTest(changed=changed.name):
                before = changed.read_bytes()
                original = self.fake_converter()

                def converter(*args, **kwargs):
                    result = original(*args, **kwargs)
                    changed.write_bytes(before + b" ")
                    return result

                loader, writer, reopen = self.patched(converter)
                with loader, writer, reopen:
                    result = self.call({"input_path": self.rel(self.source)})
                changed.write_bytes(before)
                self.assertFalse(result["ok"], result)
                self.assertIn("changed", result["error"])
                self.assertFalse((self.output / "level_01.dta").exists())
                self.assertFalse((self.output / "level_01.dta.names.json").exists())

    def test_existing_or_symlinked_sidecar_is_refused_before_publication(self):
        self.output.mkdir(parents=True)
        sidecar = self.output / "level_01.dta.names.json"
        sidecar.write_text("old mapping")
        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})
        self.assertFalse(result["ok"], result)
        self.assertEqual("old mapping", sidecar.read_text())
        self.assertFalse((self.output / "level_01.dta").exists())
        sidecar.unlink()
        try:
            sidecar.symlink_to(self.outside / "not-created.json")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks not available here")
        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source), "overwrite": True})
        self.assertFalse(result["ok"], result)
        self.assertIn("Unsafe existing output", result["error"])
        self.assertFalse((self.output / "level_01.dta").exists())
        self.assertFalse((self.outside / "not-created.json").exists())

    def test_sidecar_publish_failure_restores_both_previous_files(self):
        import os

        target = self._existing_output()
        sidecar = self.output / "level_01.dta.names.json"
        sidecar.write_text("previous mapping")
        before = target.read_bytes()
        replace = os.replace

        def fail_map(source, destination):
            if Path(destination).resolve() == sidecar.resolve() and ".nesstar-conversion-" in str(source):
                raise PermissionError("sidecar locked")
            return replace(source, destination)

        loader, writer, reopen = self.patched()
        with loader, writer, reopen, mock.patch.object(nesstar.os, "replace", fail_map):
            result = self.call({"input_path": self.rel(self.source), "overwrite": True})
        self.assertFalse(result["ok"], result)
        self.assertEqual(before, target.read_bytes())
        self.assertEqual("previous mapping", sidecar.read_text())

    def test_sidecar_write_failure_does_not_publish_data(self):
        loader, writer, reopen = self.patched()
        with loader, writer, reopen, mock.patch.object(
                nesstar, "write_name_lineage", side_effect=OSError("cannot save mapping")):
            result = self.call({"input_path": self.rel(self.source)})
        self.assertFalse(result["ok"], result)
        self.assertFalse((self.output / "level_01.dta").exists())

    def test_an_unwritable_output_folder_does_not_leak_the_host_path(self) -> None:
        import os as _os

        self.output.mkdir(parents=True)
        _os.chmod(self.output, 0o555)
        self.addCleanup(_os.chmod, self.output, 0o755)
        if _os.access(self.output, _os.W_OK):
            self.skipTest("this user can write through a read-only folder")

        loader, writer, reopen = self.patched()
        with loader, writer, reopen:
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("Cannot write into", result["error"])
        self.assertNotIn(str(self.workspace), result["error"])


class StataVariableNameTests(unittest.TestCase):
    def test_names_are_made_legal_without_collisions(self) -> None:
        names = nesstar._stata_variable_names(
            ["1 bad-name", "duplicate", "DUPLICATE", "x" * 40]
        )

        self.assertEqual(names[0], "_1_bad_name")
        self.assertEqual(names[1:3], ["duplicate", "DUPLICATE_2"])
        self.assertEqual(len(names[3]), 32)

    def test_a_stata_reserved_word_is_renamed(self) -> None:
        names = nesstar._stata_variable_names(["if", "in", "_n", "byte", "keep"])

        self.assertEqual(names[:4], ["if_2", "in_2", "_n_2", "byte_2"])
        self.assertEqual(names[4], "keep")  # not reserved, left alone

    def test_by_is_a_legal_variable_name_and_is_left_alone(self) -> None:
        self.assertEqual(nesstar._stata_variable_names(["by"]), ["by"])

    def test_every_generated_name_is_one_pandas_accepts(self) -> None:
        import importlib.util

        if importlib.util.find_spec("pandas") is None:
            self.skipTest("pandas is needed")
        import pandas as pd

        # pandas holds many more reserved words than the fallback constant;
        # a name it renames itself would silently lose its DDI label.
        raw = ["if", "in", "byte", "double", "class", "global", "local",
               "function", "export", "end", "do", "case", "_n", "NULL",
               "1 bad-name", "duplicate", "DUPLICATE", "x" * 40, "año"]
        names = nesstar._stata_variable_names(raw)
        frame = pd.DataFrame({name: ["a"] for name in names})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.dta"
            frame.to_stata(path, write_index=False, version=118)
            written = list(pd.read_stata(path).columns)
        self.assertEqual(written, names)


class RealStataRoundTripTests(NesstarFixture):
    """Everything except the proprietary parser, run for real through pandas."""

    def setUp(self) -> None:
        super().setUp()
        import importlib.util

        if any(importlib.util.find_spec(name) is None
               for name in ("pandas", "pyarrow")):
            self.skipTest("pandas and pyarrow are needed for the round trip")

    def convert_frame(self, frame):
        def converter(nesstar_path, ddi_path, output_dir, **options):
            output = Path(output_dir) / "level_01.parquet"
            frame.to_parquet(output)
            return {"errors": [], "blocks": {"level_01": {
                "fid": "F1", "rows": len(frame), "columns": len(frame.columns),
                "validation": {"passed": True},
                "files": {"parquet": {"path": str(output)}}}}}

        with mock.patch.object(nesstar, "_load_nesstar_converter",
                               return_value=(converter, "1.0.7-test")):
            registry = ToolRegistry(gate=yes_gate)
            nesstar_pack(registry, self.workspace, metadata_dir=self.workspace / "metadata")
            return self.call({"input_path": self.rel(self.source)}, registry)

    def test_full_lineage_keeps_unchanged_and_more_than_fifty_renames(self):
        import pandas as pd
        from name_lineage import read_verified_lineage

        original = ["stable", "if", "a b", "a-b", "año", "1 field"] + [
            f"question {i}" for i in range(60)]
        result = self.convert_frame(pd.DataFrame({name: ["01", "02"] for name in original}))
        self.assertTrue(result["ok"], result)
        output = result["outputs"][0]
        target = self.workspace / output["path"]
        manifest = self.workspace / output["name_lineage"]
        self.assertTrue(manifest.is_file())
        record = read_verified_lineage(target, source_path=self.source)
        self.assertEqual("verified", record["status"], record)
        self.assertEqual(original, [c["source_name"] for c in record["columns"]])
        self.assertEqual(list(range(1, len(original) + 1)),
                         [c["source_ordinal"] for c in record["columns"]])
        actual = list(pd.read_stata(target).columns)
        self.assertEqual(actual, [c["target_name"] for c in record["columns"]])
        self.assertEqual("stable", record["columns"][0]["target_name"])
        self.assertEqual(len(original) - 1, len(output["renamed_columns"]))
        self.assertTrue(output["column_names_truncated"])
        document = json.loads(manifest.read_text())
        self.assertEqual("nesstar-converter", document["importer"]["name"])
        self.assertEqual("1.0.7-test", document["importer"]["version"])
        self.assertEqual(pd.__version__, document["importer"]["pandas_version"])
        self.assertEqual(nesstar.fingerprint_file(self.ddi), document["source_selection"]["ddi"])
        self.assertEqual("level_01", document["source_selection"]["dataset_id"])
        report_path = self.workspace / result["records"]["written"]["report_json"]
        saved = json.loads(report_path.read_text())
        self.assertEqual(output["name_lineage"], saved["outputs"][0]["name_lineage"])
        self.assertEqual(output["renamed_columns"], saved["outputs"][0]["renamed_columns"])

    def test_manifest_uses_reopened_names_after_writer_adjustment(self):
        import pandas as pd
        from name_lineage import read_verified_lineage

        # Stand in for a future pandas release rejecting a previously valid
        # sanitizer output. The manifest must follow what was actually written.
        with mock.patch.object(nesstar, "_stata_variable_names", return_value=["if"]), \
                self.assertWarns(pd.errors.InvalidColumnName):
            result = self.convert_frame(pd.DataFrame({"original": ["01", "02"]}))
        self.assertTrue(result["ok"], result)
        target = self.workspace / result["outputs"][0]["path"]
        actual = list(pd.read_stata(target).columns)[0]
        self.assertNotEqual("if", actual)
        record = read_verified_lineage(target, source_path=self.source)
        self.assertEqual("verified", record["status"], record)
        self.assertEqual([{"source_ordinal": 1, "source_name": "original", "target_name": actual}],
                         record["columns"])

    def test_duplicate_original_names_fail_before_writing(self):
        import pandas as pd

        with mock.patch.object(pd, "read_parquet", return_value=pd.DataFrame(
                [["01", "02"]], columns=["same", "same"])):
            with self.assertRaisesRegex(RuntimeError, "Duplicate original column names"):
                nesstar._write_unicode_stata(self.original / "part.parquet",
                                            self.original / "out.dta", {"same": "Ambiguous"},
                                            expected_rows=1, expected_columns=2)
        self.assertFalse((self.original / "out.dta").exists())

    def test_changed_source_or_target_invalidates_saved_lineage(self):
        import pandas as pd
        from name_lineage import read_verified_lineage

        result = self.convert_frame(pd.DataFrame({"stable": ["01", "02"]}))
        self.assertTrue(result["ok"], result)
        target = self.workspace / result["outputs"][0]["path"]
        original_source = self.source.read_bytes()
        self.source.write_bytes(original_source + b"changed")
        self.assertEqual("stale", read_verified_lineage(target, source_path=self.source)["status"])
        self.source.write_bytes(original_source)
        target.write_bytes(target.read_bytes() + b"changed")
        self.assertEqual("stale", read_verified_lineage(target, source_path=self.source)["status"])

    def test_a_real_parquet_becomes_a_readable_dta_with_labels(self) -> None:
        converter = self.fake_converter(real_parquet=True)
        with mock.patch.object(
            nesstar, "_load_nesstar_converter", return_value=(converter, "1.0.7-test")
        ):
            result = self.call({"input_path": self.rel(self.source)})

        self.assertTrue(result["ok"], result)
        published = self.output / "level_01.dta"
        self.assertTrue(published.is_file())

        import pandas as pd

        frame = pd.read_stata(published)
        self.assertEqual(list(frame.columns), ["person_id", "weight"])
        # the whole point: a code keeps its leading zeros
        self.assertEqual(list(frame["person_id"]), ["001", "002"])
        self.assertEqual(result["outputs"][0]["rows"], 2)
        self.assertEqual(result["outputs"][0]["column_names"], ["person_id", "weight"])

        with pd.io.stata.StataReader(published) as reader:
            labels = reader.variable_labels()
        self.assertEqual(labels["person_id"], "Person ID")
        self.assertEqual(labels["weight"], "Sampling weight")

    def test_a_dataset_with_no_rows_still_converts(self) -> None:
        def converter(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path, options
            import pandas as pd

            output = Path(output_dir) / "level_01.parquet"
            pd.DataFrame({"person_id": pd.Series([], dtype=str),
                          "weight": pd.Series([], dtype=str)}).to_parquet(output)
            return {"errors": [], "blocks": {"level_01": {
                "fid": "F1", "rows": 0, "columns": 2,
                "validation": {"passed": True},
                "files": {"parquet": {"path": str(output)}}}}}

        with mock.patch.object(
            nesstar, "_load_nesstar_converter", return_value=(converter, "test")
        ):
            result = self.call({"input_path": self.rel(self.source)})

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["outputs"][0]["rows"], 0)
        self.assertTrue((self.output / "level_01.dta").is_file())

    def test_a_long_non_latin_value_is_written_not_refused(self) -> None:
        def converter(nesstar_path, ddi_path, output_dir, **options):
            del nesstar_path, ddi_path, options
            import pandas as pd

            output = Path(output_dir) / "level_01.parquet"
            # 1200 Armenian characters: under Stata's 2045-character limit,
            # over its 2045-byte one, which is where pandas used to raise.
            pd.DataFrame({"person_id": ["001", "002"],
                          "note": ["ա" * 1200, "b"]}).to_parquet(output)
            return {"errors": [], "blocks": {"level_01": {
                "fid": "F1", "rows": 2, "columns": 2,
                "validation": {"passed": True},
                "files": {"parquet": {"path": str(output)}}}}}

        with mock.patch.object(
            nesstar, "_load_nesstar_converter", return_value=(converter, "test")
        ):
            result = self.call({"input_path": self.rel(self.source)})

        self.assertTrue(result["ok"], result)
        import pandas as pd

        frame = pd.read_stata(self.output / "level_01.dta")
        self.assertEqual(frame["note"][0], "ա" * 1200)
        self.assertEqual(list(frame["person_id"]), ["001", "002"])

    def test_a_row_count_that_disagrees_with_the_parser_publishes_nothing(self) -> None:
        # the parser claims 5 rows, the intermediate holds 2
        converter = self.fake_converter(real_parquet=True, rows=5)
        with mock.patch.object(
            nesstar, "_load_nesstar_converter", return_value=(converter, "test")
        ):
            result = self.call({"input_path": self.rel(self.source)})

        self.assertFalse(result["ok"])
        self.assertIn("row or column count disagrees", result["error"])
        self.assertFalse((self.output / "level_01.dta").exists())


if __name__ == "__main__":
    unittest.main()

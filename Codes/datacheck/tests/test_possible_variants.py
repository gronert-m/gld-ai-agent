#!/usr/bin/env python3
"""Tests for possible alternate representations of one dataset.

Three parts. The comparison itself, on profiles. The conversion hold in
ensure_stata_inputs.py, on small files in a survey folder. The groups in
data_check.py, on small .dta files in Data/Stata. The data are invented
(see variant_fixtures.py), and no test needs Stata, a model or a network.
"""
from __future__ import annotations

import ast
import contextlib
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "readiness"))

import data_check  # noqa: E402
import dataset_profile as dp  # noqa: E402
import ensure_stata_inputs as esi  # noqa: E402
import ui  # noqa: E402
import variant_fixtures as vf  # noqa: E402

REPO = HERE.parents[2]
# The commit this work started from. compare_profiles must be byte for
# byte the function it was there.
BASE_COMMIT = "eaa827b"



def column(name, kind="numeric", *, n_missing=0, mean=None, median=None, vmin=None,
           vmax=None, lengths=(1.0, 1.0, 1.0), n_distinct=3):
    """One hand-built column profile."""
    return dp.ColumnProfile(
        name=name, key=dp.normalize_name(name), kind=kind, n_missing=n_missing,
        mean=mean, median=median, vmin=vmin, vmax=vmax,
        len_p25=lengths[0], len_p50=lengths[1], len_p75=lengths[2], n_distinct=n_distinct)


def numeric(name, base=10.0, **over):
    values = dict(mean=base, median=base, vmin=base - 5, vmax=base + 5)
    values.update(over)
    return column(name, "numeric", **values)


def profile(columns, rows=40, ext=".dta", name="x"):
    return dp.DatasetProfile(path=Path(f"/nowhere/{name}{ext}"), ext=ext, sheet=None,
                             n_rows=rows, n_cols=len(columns), columns=list(columns))


def six_numeric(first="HOGAR"):
    return [numeric(first, 5.5), numeric("PERSONA", 2.5), numeric("EDAD", 40.0),
            numeric("HORAS", 20.0), numeric("INGRESO", 1500.0), numeric("FACTOR", 125.0)]


class TestTheComparison(unittest.TestCase):
    """compare_possible_variants on hand-built profiles."""

    def test_codes_against_labels_is_a_possible_variant_with_value_free_differences(self):
        codes = six_numeric() + [numeric("SEXO", 1.5, vmin=1, vmax=2)]
        labels = six_numeric() + [column("SEXO", "text", lengths=(5, 5, 6), n_distinct=3)]
        result = dp.compare_possible_variants(profile(codes), profile(labels))
        self.assertTrue(result["is_possible_variant"])
        self.assertEqual({"codes_vs_labels"}, {d["kind"] for d in result["differences"]})
        self.assertIn("7 of 7 variables correspond after safe name normalization",
                      result["evidence"])
        self.assertIn("6 of 6 comparable numeric variables agree on mean, median, min, max "
                      "and missing count", result["evidence"])

    def test_the_result_never_says_agrees_and_has_no_verdict(self):
        result = dp.compare_possible_variants(profile(six_numeric()), profile(six_numeric()))
        self.assertEqual({"is_possible_variant", "evidence", "differences", "measures"},
                         set(result))
        self.assertNotIn("agrees", json.dumps(result))

    def test_case_and_surrounding_whitespace_do_not_prevent_a_match(self):
        upper = six_numeric()
        lower = [numeric(f"  {c.name.lower()} ", c.mean) for c in six_numeric()]
        result = dp.compare_possible_variants(profile(upper), profile(lower))
        self.assertTrue(result["is_possible_variant"])
        self.assertEqual(6, result["measures"]["corresponding"])

    def test_the_byte_order_mark_forms_in_the_first_name_do_not_prevent_a_match(self):
        for first in ("\ufeffHOGAR", "\u00ef\u00bb\u00bfHOGAR", "\u00efHOGAR"):
            with self.subTest(first=repr(first)):
                result = dp.compare_possible_variants(
                    profile(six_numeric(first)), profile(six_numeric()))
                self.assertTrue(result["is_possible_variant"])
                self.assertEqual(6, result["measures"]["corresponding"])

    def test_the_artifact_is_removed_from_the_first_name_only(self):
        names = [c.name for c in six_numeric()]
        moved = names[1:] + ["\u00ef\u00bb\u00bfHOGAR"]
        pairs = dp.variant_name_pairs(moved, names)
        self.assertEqual(5, len(pairs), "the artifact on a later name is not removed")

    def test_the_short_form_is_removed_only_when_the_rest_matches_one_name(self):
        # "ïtem" stays when the other file holds "ïtem" too.
        self.assertEqual([(0, 0)], dp.variant_name_pairs(["\u00eftem"], ["\u00eftem"]))
        # "ïa" stays when the other file holds "a" twice, since the rest
        # then matches no single name.
        self.assertEqual([], dp.variant_name_pairs(["\u00efa", "b"], ["a", "A"]))
        # "ïa" stays when its own file already holds "a".
        self.assertEqual([(1, 0)], dp.variant_name_pairs(["\u00efa", "a"], ["a", "c"]))

    def test_a_name_that_maps_to_two_columns_is_unmatched(self):
        a = six_numeric() + [numeric("Sexo"), numeric("SEXO")]
        b = six_numeric() + [numeric("sexo"), numeric("RAMA")]
        pairs, unmatched_a, unmatched_b = dp._variant_alignment(profile(a), profile(b))
        self.assertEqual(6, len(pairs))
        self.assertEqual(["Sexo", "SEXO"], unmatched_a)
        self.assertEqual(["sexo", "RAMA"], unmatched_b)

    def test_no_fuzzy_matching_or_stripping_of_meaningful_characters(self):
        self.assertEqual([], dp.variant_name_pairs(["P01_A"], ["P01A"]))
        self.assertEqual([], dp.variant_name_pairs(["ingreso"], ["ingresos"]))

    def test_matching_dimensions_alone_are_not_enough(self):
        other_names = [numeric(f"V{i}", c.mean) for i, c in enumerate(six_numeric())]
        result = dp.compare_possible_variants(profile(six_numeric()), profile(other_names))
        self.assertFalse(result["is_possible_variant"])
        other_numbers = [numeric(c.name, c.mean * 3 + 17) for c in six_numeric()]
        result = dp.compare_possible_variants(profile(six_numeric()), profile(other_numbers))
        self.assertFalse(result["is_possible_variant"])

    def test_each_threshold_holds(self):
        # Row and column counts.
        self.assertFalse(dp.compare_possible_variants(
            profile(six_numeric(), rows=40), profile(six_numeric(), rows=41))["is_possible_variant"])
        # Fewer than five comparable numeric columns.
        four = six_numeric()[:4] + [column("A", "text"), column("B", "text")]
        self.assertFalse(dp.compare_possible_variants(
            profile(four), profile(four))["is_possible_variant"])
        # 4 of 6 agree is under 80%; 5 of 6 is over it.
        for changed, expected in ((2, False), (1, True)):
            other = [numeric(c.name, c.mean + (100 if i < changed else 0))
                     for i, c in enumerate(six_numeric())]
            self.assertEqual(expected, dp.compare_possible_variants(
                profile(six_numeric()), profile(other))["is_possible_variant"])
        # Under 95% of the names correspond: 18 of 20 is 90%.
        many = [numeric(f"N{i}", float(i)) for i in range(20)]
        renamed = many[:18] + [numeric("X1", 18.0), numeric("X2", 19.0)]
        self.assertFalse(dp.compare_possible_variants(
            profile(many), profile(renamed))["is_possible_variant"])

    def test_the_strict_tolerances_are_reused(self):
        close = [numeric(c.name, c.mean * (1 + 5e-5)) for c in six_numeric()]
        far = [numeric(c.name, c.mean * (1 + 5e-3)) for c in six_numeric()]
        self.assertTrue(dp.compare_possible_variants(
            profile(six_numeric()), profile(close))["is_possible_variant"])
        self.assertFalse(dp.compare_possible_variants(
            profile(six_numeric()), profile(far))["is_possible_variant"])

    def test_compare_profiles_is_byte_for_byte_the_function_it_was(self):
        try:
            before = subprocess.run(
                ["git", "-C", str(REPO), "show",
                 f"{BASE_COMMIT}:Codes/datacheck/dataset_profile.py"],
                capture_output=True, check=True, timeout=60).stdout.decode("utf-8")
        except (OSError, subprocess.SubprocessError):
            self.skipTest(f"git show {BASE_COMMIT} is not available here")
        now = Path(dp.__file__).read_text(encoding="utf-8")

        def body(source, name):
            tree = ast.parse(source)
            node = next(n for n in tree.body
                        if isinstance(n, ast.FunctionDef) and n.name == name)
            return ast.get_source_segment(source, node)

        for name in ("compare_profiles", "numbers_agree", "_column_alignment"):
            self.assertEqual(body(before, name), body(now, name), name)


class ConversionCase(unittest.TestCase):
    """A survey folder with a source in Data/Original and .dta files."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folders = vf.build_survey(Path(self._tmp.name))
        self.data = vf.frame()

    def decide(self):
        sources = sorted(self.folders["original"].iterdir())
        dtas = sorted(p for p in self.folders["stata"].iterdir() if p.suffix == ".dta")
        return {d.source.name: d for d in esi.plan_conversions(sources, dtas)}

    def source(self, data=None, name=vf.RAW_SOURCE):
        return vf.write_csv(self.data if data is None else data, self.folders["original"] / name)

    def dta(self, data, name, **options):
        return vf.write_dta(data, self.folders["stata"] / name, **options)

    def assert_value_free(self, text):
        for leak in vf.leak_strings():
            self.assertNotIn(leak, text)


class TestTheConversionHold(ConversionCase):
    """Conversion tests 1 to 6 of the task, and the old hold without pandas."""

    def test_1_a_raw_source_and_a_value_labelled_dta_are_held_back(self):
        self.source()
        self.dta(vf.lower_names(self.data), vf.VALUE_LABELLED, value_labels=True)
        decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_POSSIBLE_VARIANT, decision.action)
        self.assertIsNone(decision.matched)
        self.assertIn(f"may already be represented by {vf.VALUE_LABELLED}.", decision.note)
        self.assertIn("the same 40 rows and 12 corresponding variables", decision.note)
        self.assertIn("Review the representations before conversion.", decision.note)
        self.assertIn("not a claim that the files are identical", decision.note)
        self.assert_value_free(decision.note)

    def test_2_a_raw_source_and_a_text_labelled_dta_are_held_back(self):
        self.source()
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_POSSIBLE_VARIANT, decision.action)
        self.assertIn("These measurements differ: category storage.", decision.note)
        self.assert_value_free(decision.note)

    def test_3_every_plausible_candidate_is_named_and_the_conversion_is_held(self):
        self.source()
        self.dta(vf.split_household(self.data), vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        self.dta(vf.unrelated(self.data), "otro modulo.dta")
        decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_POSSIBLE_VARIANT, decision.action)
        self.assertIn("any of 2 .dta files", decision.note)
        self.assertIn(vf.VALUE_LABELLED, decision.note)
        self.assertIn(vf.TEXT_LABELLED, decision.note)
        self.assertNotIn("otro modulo.dta", decision.note)
        self.assertIn("numeric summaries and distinct counts", decision.note)
        self.assert_value_free(decision.note)

    def test_4_same_dimensions_with_other_numbers_still_convert(self):
        self.source()
        self.dta(vf.other_numbers(self.data), "otro.dta")
        self.dta(vf.unrelated(self.data), "otro modulo.dta")
        decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_CONVERT, decision.action)

    def test_5_name_and_strict_content_matches_are_unchanged(self):
        # A name match settles the source before any file is opened.
        self.source(name="EPHPM JDULIO 2025.csv")
        self.dta(vf.as_text_labels(self.data), vf.VALUE_LABELLED)
        with mock.patch.object(esi, "load_profiler", side_effect=AssertionError("opened")):
            decision = self.decide()["EPHPM JDULIO 2025.csv"]
        self.assertEqual(esi.ACTION_NAME_MATCH, decision.action)
        # A strict content match wins over a possible variant beside it.
        (self.folders["original"] / "EPHPM JDULIO 2025.csv").unlink()
        (self.folders["stata"] / vf.VALUE_LABELLED).unlink()
        self.source()
        self.dta(self.data, "add1.dta")
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_CONTENT_MATCH, decision.action)
        self.assertEqual("add1.dta", decision.matched.name)

    def test_6_a_genuinely_new_source_still_converts(self):
        self.source()
        small = self.data.head(10)
        self.dta(small, "otra encuesta.dta")
        decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_CONVERT, decision.action)

    def test_without_the_profiler_the_old_hold_applies(self):
        self.source()
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        with mock.patch.object(esi, "load_profiler", return_value=None):
            decision = self.decide()[vf.RAW_SOURCE]
        self.assertEqual(esi.ACTION_HELD_BACK, decision.action)
        self.assertIn("the profiler (pandas) is unavailable", decision.note)


class TestTheHoldCountsEverywhere(ConversionCase):
    """The hold counts where every other held-back action counts."""

    def setUp(self):
        super().setUp()
        self.source()
        self.dta(vf.split_household(self.data), vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        self.meta = self.folders["metadata"]

    def run_main(self, *extra):
        output = io.StringIO()
        argv = ["ensure_stata_inputs.py", str(self.folders["survey"]),
                "--metadata-dir", str(self.meta), *extra]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(esi.subprocess, "run",
                                  side_effect=AssertionError("Stata was started")), \
                contextlib.redirect_stdout(output):
            esi.main()
        return output.getvalue()

    def test_the_plan_json_counts_the_hold(self):
        plan_path = self.meta / "conversion_plan.json"
        screen = self.run_main("--dry-run", "--plan-json", str(plan_path))
        plan = json.loads(plan_path.read_text())
        self.assertEqual("conversion_held_back", plan["status_if_run"])
        self.assertEqual([], plan["to_convert"])
        self.assertEqual([vf.RAW_SOURCE], [Path(p).name for p in plan["held_back"]])
        actions = {Path(d["source_file"]).name: d["action"] for d in plan["decisions"]}
        self.assertEqual(esi.ACTION_POSSIBLE_VARIANT, actions[vf.RAW_SOURCE])
        self.assertIn(f"hold back  {vf.RAW_SOURCE}: Held back:", screen)
        self.assertIn("hold back 1", screen)
        self.assert_value_free(plan_path.read_text())

    def test_a_real_run_converts_nothing_and_records_the_hold(self):
        before = sorted(p.name for p in self.folders["stata"].iterdir())
        screen = self.run_main()
        self.assertEqual(before, sorted(p.name for p in self.folders["stata"].iterdir()),
                         "no third .dta")
        self.assertIn("conversion_held_back", screen)
        history = json.loads((self.meta / "conversion_history.json").read_text())
        self.assertEqual(1, history["runs"][-1]["held_back_count"])
        self.assertEqual([], history["runs"][-1]["converted"])
        prep = json.loads((self.meta / "stata_input_preparation.json").read_text())
        self.assertEqual(1, prep["held_back_count"])
        self.assertEqual([vf.RAW_SOURCE], [Path(p).name for p in prep["held_back_files"]])
        with (self.meta / "stata_input_preparation.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([esi.ACTION_POSSIBLE_VARIANT], [r["action"] for r in rows])
        log = [json.loads(line) for line in
               (self.meta / "data_log.jsonl").read_text().splitlines() if '"kind"' in line]
        refused = [e for e in log if e["kind"] == "not_converted"]
        self.assertEqual(1, len(refused))
        self.assertIn("may already be represented by", refused[0]["why"])
        for name in ("stata_input_preparation.json", "stata_input_preparation.md",
                     "stata_input_preparation.csv", "conversion_history.json",
                     "data_log.jsonl", "data_log.md"):
            self.assert_value_free((self.meta / name).read_text())


class DataCheckCase(unittest.TestCase):
    """A survey with .dta files in Data/Stata and nothing in Data/Original."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folders = vf.build_survey(Path(self._tmp.name))
        self.meta = Path(self._tmp.name) / "metadata"
        self.data = vf.frame()

    def dta(self, data, name, **options):
        return vf.write_dta(data, self.folders["stata"] / name, **options)

    def check(self):
        return data_check.run_data_check(self.folders["survey"], self.meta)

    def groups(self, summary):
        return [[entry["name"] for entry in group["files"]]
                for group in summary.get("possible_variant_groups", [])]

    def screen(self, summary):
        ui.force_plain()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            data_check.terminal_report(summary, self.meta)
        return buffer.getvalue()


class TestTheGroupsInDataStata(DataCheckCase):
    """Data-check tests 1 to 7 of the task."""

    def test_1_codes_and_labels_under_other_names_form_a_group(self):
        labelled = self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        if vf.VALUE_LABELS_WRITTEN:
            with dp.pd.io.stata.StataReader(str(labelled)) as reader:
                self.assertEqual(4, len(reader.value_labels()), "real Stata value labels")
        summary = self.check()
        self.assertEqual([[vf.TEXT_LABELLED, vf.VALUE_LABELLED]], self.groups(summary))
        self.assertEqual(1, summary["counts"]["possible_variant_groups"])
        self.assertEqual("completed_with_findings", summary["status"])
        group = summary["possible_variant_groups"][0]
        self.assertEqual(data_check.VARIANT_NEXT_ACTION, group["next_action"])
        self.assertEqual({"codes_vs_labels"}, {d["kind"] for d in group["differences"]})
        self.assertEqual(["SEXO", "RAMA", "ESTADO", "DEPTO"],
                         [d["variable"] for d in group["differences"]])

    def test_1b_connected_pairs_form_one_group(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        self.dta(vf.lower_names(self.data), "EPHPM JULIO 2025.dta")
        summary = self.check()
        self.assertEqual([["EPHPM JDULIO 2025 ETIQUETAS.dta", "EPHPM JDULIO 2025.dta",
                           "EPHPM JULIO 2025.dta"]], self.groups(summary))
        self.assertEqual(3, len(summary["possible_variant_groups"][0]["pairs"]))

    def test_2_case_only_name_differences_contribute(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.lower_names(vf.as_text_labels(self.data)), vf.TEXT_LABELLED)
        summary = self.check()
        self.assertEqual(1, len(self.groups(summary)))
        evidence = summary["possible_variant_groups"][0]["evidence"]
        self.assertTrue(any("12 of 12 variables correspond" in item for item in evidence))

    def test_3_a_byte_order_mark_in_the_first_name_does_not_prevent_matching(self):
        forms = {
            # pandas keeps a leading U+FEFF and the short form.
            "\ufeffHOGAR": vf.write_dta,
            "\u00efHOGAR": vf.write_dta,
            # pandas turns the artifact into underscores, so pyreadstat
            # writes this file. See variant_fixtures.write_dta_with_raw_names.
            "\u00ef\u00bb\u00bfHOGAR": vf.write_dta_with_raw_names,
        }
        for first, writer in forms.items():
            with self.subTest(first=repr(first)):
                for path in self.folders["stata"].iterdir():
                    path.unlink()
                self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
                marked = self.data.rename(columns={"HOGAR": first})
                writer(marked, self.folders["stata"] / "EPHPM BOM.dta")
                header = dp.stata_header(self.folders["stata"] / "EPHPM BOM.dta")
                self.assertEqual(first, header[1][0], "the name was written as given")
                summary = self.check()
                self.assertEqual([["EPHPM BOM.dta", vf.VALUE_LABELLED]], self.groups(summary))

    def test_4_same_dimensions_alone_give_no_group(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.unrelated(self.data), "otro modulo.dta")
        self.dta(vf.other_numbers(self.data), "otro.dta")
        summary = self.check()
        self.assertNotIn("possible_variant_groups", summary)
        self.assertNotIn("possible_variant_groups", summary["counts"])
        self.assertEqual("success", summary["status"])
        # The unrelated names were refused on the header, so that file was
        # never profiled.
        profiled = json.loads((self.meta / "dataset_profiles.json").read_text())["profiles"]
        self.assertFalse(any(path.endswith("otro modulo.dta") for path in profiled))

    def test_5_identical_bytes_remain_a_duplicate_finding(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        shutil.copy(self.folders["stata"] / vf.VALUE_LABELLED,
                    self.folders["stata"] / "EPHPM COPIA.dta")
        summary = self.check()
        self.assertEqual(1, summary["counts"]["duplicate_file_groups"])
        self.assertNotIn("possible_variant_groups", summary)
        # A byte copy beside a real variant: the copy stays a duplicate,
        # and only the variant pairs are in the group.
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        summary = self.check()
        self.assertEqual(1, summary["counts"]["duplicate_file_groups"])
        pairs = summary["possible_variant_groups"][0]["pairs"]
        self.assertNotIn(sorted(["EPHPM COPIA.dta", vf.VALUE_LABELLED]),
                         [sorted(pair) for pair in pairs])

    def test_6_an_identifier_discrepancy_is_a_difference_and_no_equivalence_is_claimed(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.split_household(self.data), "EPHPM JDULIO 2025 B.dta", value_labels=True)
        summary = self.check()
        group = summary["possible_variant_groups"][0]
        hogar = [d for d in group["differences"] if d["variable"] == "HOGAR"]
        self.assertIn({"files": ["EPHPM JDULIO 2025 B.dta", vf.VALUE_LABELLED],
                       "kind": "distinct_count", "variable": "HOGAR", "a": 11, "b": 10}, hogar)
        self.assertIn(["mean", "max"], [d.get("statistics") for d in hogar])
        # The strict comparison of the pair disagrees, and nothing in the
        # report says the two files agree or are identical.
        a, b = (dp.profile_file(self.folders["stata"] / name)[0]
                for name in (vf.VALUE_LABELLED, "EPHPM JDULIO 2025 B.dta"))
        self.assertEqual("disagrees", dp.compare_profiles(a, b).verdict)
        text = json.dumps(group)
        for claim in ("agrees", "identical", "equivalent"):
            self.assertNotIn(claim, text)
        rows = {row["filename"]: row for row in summary["rows"]}
        for name in (vf.VALUE_LABELLED, "EPHPM JDULIO 2025 B.dta"):
            self.assertEqual("not compared, only one file of this name",
                             rows[Path(name).stem]["equivalence"])
        self.assertIn("distinct counts: 1 variable(s): HOGAR (11 in EPHPM JDULIO 2025 B.dta, "
                      "10 in EPHPM JDULIO 2025.dta)", self.screen(summary))

    def test_7_files_under_data_archive_are_ignored(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        vf.write_dta(vf.as_text_labels(self.data), self.folders["archive"] / vf.TEXT_LABELLED)
        misplaced = self.folders["stata"] / "archive"
        vf.write_dta(vf.lower_names(self.data), misplaced / "EPHPM VIEJO.dta")
        summary = self.check()
        self.assertNotIn("possible_variant_groups", summary)
        self.assertEqual("success", summary["status"])
        self.assertEqual(1, summary["archived_data"]["files"])


class TestTheShortlist(DataCheckCase):
    """The header shortlist never hides a group and never opens a file that
    cannot be read."""

    def test_without_the_row_count_in_the_header_the_profile_decides(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        real = dp.stata_header

        def no_rows(path):
            header = real(path)
            return None if header is None else (None, header[1])

        with mock.patch.object(data_check, "stata_header", side_effect=no_rows):
            summary = self.check()
        self.assertEqual([[vf.TEXT_LABELLED, vf.VALUE_LABELLED]], self.groups(summary))

    def test_a_dta_that_cannot_be_read_is_left_to_the_ordinary_check(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        (self.folders["stata"] / "roto.dta").write_bytes(b"not a stata file")
        summary = self.check()
        self.assertNotIn("possible_variant_groups", summary)
        rows = {row["filename"]: row for row in summary["rows"]}
        self.assertEqual("not_read", rows["roto"]["method"])


class TestTheReportAndTheScreen(DataCheckCase):
    """What a person reads: files, evidence, differences, the next action,
    and never a data value."""

    def setUp(self):
        super().setUp()
        self.dta(vf.split_household(self.data), vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)

    def test_the_screen_lists_the_group(self):
        text = self.screen(self.check())
        self.assertIn("Data check for HND_2025_EPHPM: REVIEW", text)
        self.assertIn("1 possible alternate representation group(s)", text)
        self.assertIn(f"{data_check.VARIANT_TITLE} (1 group)", text)
        self.assertIn(f"Group 1: {vf.TEXT_LABELLED}, {vf.VALUE_LABELLED}", text)
        self.assertIn(f"Evidence for {vf.TEXT_LABELLED} and {vf.VALUE_LABELLED}:", text)
        self.assertIn("7 of 8 comparable numeric variables agree", text)
        self.assertIn("category storage (codes in one file, text labels in the other): "
                      "4 variable(s): SEXO, RAMA, ESTADO, and 1 more", text)
        self.assertIn(f"Next action: {data_check.VARIANT_NEXT_ACTION}", text)
        self.assertIn(f"{vf.VALUE_LABELLED} may be an alternate representation of "
                      f"{vf.TEXT_LABELLED}.", text)

    def test_no_report_holds_a_data_value(self):
        summary = self.check()
        data_check.write_csv(self.meta / "data_check.csv", summary)
        data_check.write_markdown(self.meta / "data_check.md", summary)
        data_check._record_run(self.meta, summary)
        texts = {
            "json": json.dumps(summary),
            "screen": self.screen(summary),
            **{name: (self.meta / name).read_text()
               for name in ("data_check.csv", "data_check.md", "data_log.jsonl", "data_log.md")},
        }
        self.assertIn(data_check.VARIANT_TITLE, texts["data_check.md"])
        self.assertIn("possible alternate representation of", texts["data_check.csv"])
        for where, text in texts.items():
            for leak in vf.leak_strings():
                self.assertNotIn(leak, text, where)

    def test_a_profile_is_built_once(self):
        calls = []
        real = data_check.profile_file

        def counted(path):
            calls.append(Path(path).name)
            return real(path)

        with mock.patch.object(data_check, "profile_file", side_effect=counted):
            self.check()
        self.assertEqual(sorted(calls), sorted(set(calls)))
        self.assertEqual({vf.TEXT_LABELLED, vf.VALUE_LABELLED}, set(calls))


class TestTheCopyCounts(DataCheckCase):
    """Added 2026-10-28 (the stop for two copies). copy_counts gives the
    two counts of two copies of one dataset that the whole check gives,
    with no report and no record. The courtesy check of prep uses it when
    data-check left no record that the readiness rule can read."""

    KEYS = ("duplicate_file_groups", "possible_variant_groups")

    def counts_of_the_check(self):
        counts = self.check()["counts"]
        return {key: int(counts.get(key) or 0) for key in self.KEYS}

    def assert_same_counts(self):
        counts = data_check.copy_counts(self.folders["survey"])
        self.assertEqual(self.counts_of_the_check(), counts)
        return counts

    def test_copies_give_the_counts_of_the_whole_check(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.dta(vf.as_text_labels(self.data), vf.TEXT_LABELLED)
        shutil.copy(self.folders["stata"] / vf.VALUE_LABELLED,
                    self.folders["stata"] / "EPHPM COPIA.dta")
        # A raw source in Data/Original that the rescue merges can reach.
        vf.write_csv(self.data, self.folders["original"] / vf.RAW_SOURCE)
        counts = self.assert_same_counts()
        self.assertEqual({"duplicate_file_groups": 1,
                          "possible_variant_groups": 1}, counts)

    def test_one_dataset_or_unrelated_files_give_zero(self):
        # The other direction: correct folders give no count.
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        self.assertEqual({"duplicate_file_groups": 0,
                          "possible_variant_groups": 0}, self.assert_same_counts())
        self.dta(vf.unrelated(self.data), "otro modulo.dta")
        self.dta(vf.other_numbers(self.data), "otro.dta")
        self.assertEqual({"duplicate_file_groups": 0,
                          "possible_variant_groups": 0}, self.assert_same_counts())

    def test_it_writes_nothing_and_skips_the_comparison_of_each_name(self):
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        shutil.copy(self.folders["stata"] / vf.VALUE_LABELLED,
                    self.folders["stata"] / "EPHPM COPIA.dta")
        before = sorted(path for path in Path(self._tmp.name).rglob("*"))
        with mock.patch.object(data_check, "process_stem",
                               side_effect=AssertionError("no comparison")):
            counts = data_check.copy_counts(self.folders["survey"])
        self.assertEqual(1, counts["duplicate_file_groups"])
        self.assertEqual(before, sorted(path for path in Path(self._tmp.name).rglob("*")))
        self.assertFalse(self.meta.exists())

    def test_nothing_delivered_gives_zero(self):
        self.assertEqual({"duplicate_file_groups": 0, "possible_variant_groups": 0},
                         data_check.copy_counts(self.folders["survey"]))

    def copy_counts_child(self) -> subprocess.CompletedProcess:
        """data_check.py --copy-counts in a child, as the courtesy check runs
        it (added 2026-10-28, copy count limit)."""
        return subprocess.run(
            [sys.executable, str(Path(data_check.__file__).resolve()),
             str(self.folders["survey"]), "--copy-counts"],
            capture_output=True, text=True, timeout=300,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})

    def test_the_child_prints_the_counts_and_writes_nothing(self):
        # Added 2026-10-28 (copy count limit). Both directions: a copy gives
        # its count, and one dataset gives zero.
        self.dta(self.data, vf.VALUE_LABELLED, value_labels=True)
        for copy in (False, True):
            with self.subTest(copy=copy):
                if copy:
                    shutil.copy(self.folders["stata"] / vf.VALUE_LABELLED,
                                self.folders["stata"] / "EPHPM COPIA.dta")
                before = sorted(Path(self._tmp.name).rglob("*"))
                done = self.copy_counts_child()
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertEqual({"duplicate_file_groups": int(copy),
                                  "possible_variant_groups": 0},
                                 json.loads(done.stdout.splitlines()[-1]))
                self.assertEqual(before, sorted(Path(self._tmp.name).rglob("*")))
                self.assertFalse(self.meta.exists())


if __name__ == "__main__":
    unittest.main()

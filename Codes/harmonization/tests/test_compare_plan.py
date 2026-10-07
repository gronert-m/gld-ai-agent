"""The GLD classes of harmonize-compare (compare_plan.py) and the do-file
reader (compare_logic.py), in both directions.

Every survey, name and number here is invented (compare_fixtures.py).
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import compare_fixtures as fx  # noqa: E402
import compare_logic  # noqa: E402
import compare_plan  # noqa: E402

AGENT_FILLED = 38


class PlanCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def compare(self, change=None, **options):
        return fx.run_compare(fx.make_pair(self.root, change, **options))


class ClassTests(PlanCase):

    def test_a_stable_pair_reuses_every_variable_with_a_source(self):
        result = self.compare()
        held = fx.classes(result)
        self.assertEqual(51, len(held))
        self.assertEqual(13, sum(1 for name in held.values()
                                 if name == "built_by_code"))
        self.assertEqual({"school": "review"},
                         {name: kind for name, kind in held.items()
                          if kind not in ("reuse", "built_by_code")})
        self.assertEqual(["X3"], fx.reasons(result, "school"))
        # Added (2026-10-07, check round 1): with no rename, a reused
        # variable has no reason.
        self.assertEqual([], [entry["variable"] for entry in result.variables
                              if entry["class"] == "reuse" and entry["reasons"]])
        counts = result.counts()
        self.assertEqual((37, 0, 1, 0, AGENT_FILLED),
                         (counts["reuse"], counts["reuse_renamed"],
                          counts["review"], counts["redo"],
                          counts["card_by_agent"]))

    def test_a_rename_gives_reuse_renamed_with_the_mapping(self):
        def change(frame, labels, values):
            labels["Edu_level"] = labels.pop("Education")
            values["Edu_level"] = values.pop("Education")
            return frame.rename(columns={"Education": "Edu_level"})
        result = self.compare(change)
        held = fx.classes(result)
        for name in ("educat7", "educat_orig", "literacy"):
            self.assertEqual("reuse_renamed", held[name], name)
        entry = next(item for item in result.variables
                     if item["variable"] == "educat7")
        self.assertEqual([{"from": "Education", "to": "Edu_level", "by": "nso"}],
                         entry["renames"])
        self.assertEqual("Edu_level", entry["inputs"][0]["new_name"])
        # Added (2026-10-07, check round 1): a rename is a flag with a
        # reason. The class stays reuse_renamed.
        for name in ("educat7", "educat_orig", "literacy"):
            self.assertEqual(["SR"], fx.reasons(result, name), name)
        self.assertEqual("The NSO renamed Education to Edu_level in XYZ 2031.",
                         entry["reasons"][0]["text"])
        self.assertEqual("flag", entry["inputs"][0]["severity"])

    def test_a_reused_name_makes_its_users_redo(self):
        def change(frame, labels, values):
            frame["Region"] = frame["Urban_Rural"]
            labels["Region"] = labels["Urban_Rural"]
            values["Region"] = dict(values["Urban_Rural"])
            return frame
        result = self.compare(change)
        self.assertEqual("redo", fx.classes(result)["subnatid1"])
        self.assertEqual(["NS"], fx.reasons(result, "subnatid1"))
        self.assertEqual("reuse", fx.classes(result)["urban"])

    def test_a_dropped_input_makes_redo_and_an_added_one_changes_nothing(self):
        def change(frame, labels, values):
            frame = frame.drop(columns=["Hours"])
            frame["New_q"] = 1.0
            return frame
        result = self.compare(change)
        held = fx.classes(result)
        self.assertEqual("redo", held["whours"])
        self.assertEqual(["DR"], fx.reasons(result, "whours"))
        self.assertEqual(["school", "whours"],
                         sorted(name for name, kind in held.items()
                                if kind not in ("reuse", "built_by_code")))

    def test_a_changed_code_list_makes_review_with_the_literal_code_test(self):
        def change(frame, labels, values):
            frame.loc[frame.index[:100], "Firm_size"] = 6.0
            return frame
        result = self.compare(change)
        held = fx.classes(result)
        self.assertEqual("review", held["firmsize_l"])
        self.assertEqual("review", held["firmsize_u"])
        self.assertIn("C1", fx.reasons(result, "firmsize_l"))
        self.assertIn("L2", fx.reasons(result, "firmsize_l"))

    def test_a_sharp_share_change_makes_its_users_review(self):
        def change(frame, labels, values):
            frame.loc[frame.index[:400], "Education"] = 6.0
            return frame
        result = self.compare(change)
        held = fx.classes(result)
        for name in ("educat7", "educat_orig", "literacy"):
            self.assertEqual("review", held[name], name)
            self.assertIn("C4", fx.reasons(result, name))

    def test_a_code_swap_is_reused(self):
        """The declared limit: a swap that keeps the labels is not caught."""
        def change(frame, labels, values):
            frame["Sex"] = frame["Sex"].map({1.0: 2.0, 2.0: 1.0})
            return frame
        self.assertEqual("reuse", fx.classes(self.compare(change))["male"])

    def test_quarter_codes_that_moved_make_wave_review_by_l1(self):
        def change(frame, labels, values):
            frame["Quarter"] = frame["Quarter"] + 4
            return frame
        result = self.compare(change)
        self.assertEqual("review", fx.classes(result)["wave"])
        self.assertEqual(["L1", "L2"], fx.reasons(result, "wave"))
        self.assertEqual([], fx.record(result, "Quarter").changes)

    def test_months_recoded_make_int_month_review(self):
        def change(frame, labels, values):
            frame["Month"] = (frame["Month"] - 1) % 3 + 1
            return frame
        self.assertEqual("review", fx.classes(self.compare(change))["int_month"])

    def test_a_tripled_weight_total_makes_both_weights_review(self):
        def change(frame, labels, values):
            frame["Weight"] = frame["Weight"] * 3
            return frame
        held = fx.classes(self.compare(change))
        self.assertEqual("review", held["weight"])
        self.assertEqual("review", held["weight_q"])

    def test_a_partner_of_a_redo_variable_is_review(self):
        """The skeptic's point 11: unitwage reads no raw input, but it gives
        the unit of wage_no_compen."""
        def change(frame, labels, values):
            return frame.drop(columns=["Wage"])
        result = self.compare(change)
        held = fx.classes(result)
        self.assertEqual("redo", held["wage_no_compen"])
        self.assertEqual("review", held["unitwage"])
        self.assertEqual(["P1"], fx.reasons(result, "unitwage"))

    def test_a_helper_from_a_redo_block_makes_review(self):
        """potential_lf reads the helper seek of the lstatus block. Its own
        raw input Seeking is stable, but lstatus is redo."""
        def change(frame, labels, values):
            return frame.drop(columns=["Employed"])
        result = self.compare(change)
        held = fx.classes(result)
        self.assertEqual("redo", held["lstatus"])
        self.assertEqual("review", held["potential_lf"])
        self.assertEqual(["H1"], fx.reasons(result, "potential_lf"))
        self.assertEqual("review", held["icls_v"])
        self.assertEqual(["P1"], fx.reasons(result, "icls_v"))

    def test_a_label_change_on_a_used_input_is_review(self):
        """The skeptic's point 3."""
        def change(frame, labels, values):
            labels["Status"] = "Status in the main job, ILO definition"
            return frame
        result = self.compare(change)
        self.assertEqual("review", fx.classes(result)["empstat"])
        self.assertEqual(["C5"], fx.reasons(result, "empstat"))

    def test_a_flag_on_an_unused_variable_changes_no_class(self):
        """Only the raw inputs that the logic uses drive the classes."""
        def add(frame, labels, values):
            frame["Unused_q"] = (frame.index % 2 + 1).astype(float)
            labels["Unused_q"] = "A question no block reads"
            return frame

        def change(frame, labels, values):
            frame["Unused_q"] = 1.0
            labels["Unused_q"] = "A question no block reads"
            return frame
        result = self.compare(change, ref_change=add)
        self.assertTrue(fx.record(result, "Unused_q").changes)
        self.assertEqual([], fx.record(result, "Unused_q").used_by)
        self.assertEqual(["school"],
                         sorted(name for name, kind in fx.classes(result).items()
                                if kind not in ("reuse", "built_by_code")))

    def test_an_assembly_line_that_reads_a_dropped_input(self):
        result = self.compare(extra_file=True)
        self.assertEqual(1, len(result.assembly))
        note = result.assembly[0]
        self.assertEqual(["Old_q"], note["reads"])
        self.assertIn("XYZ 2031 has no Old_q", note["text"])
        self.assertEqual("DR", fx.record(result, "Old_q").match)

    def test_a_variable_with_no_block_is_redo(self):
        text = fx.DO_FILE.replace("*<_whours_>", "*<_whours_old_>").replace(
            "*</_whours_>", "*</_whours_old_>")
        result = self.compare(do_text=text)
        self.assertEqual("redo", fx.classes(result)["whours"])
        self.assertEqual(["X1"], fx.reasons(result, "whours"))

    def test_an_unknown_name_or_a_macro_is_review(self):
        text = fx.DO_FILE.replace("gen whours = Hours",
                                  "gen whours = Hours * `factor' + not_a_column")
        result = self.compare(do_text=text)
        self.assertEqual("review", fx.classes(result)["whours"])
        self.assertEqual(["X2"], fx.reasons(result, "whours"))

    def test_a_do_file_that_loads_no_known_file_uses_data_stata(self):
        text = fx.DO_FILE.replace('use "`path_in_stata\'/person_2030.dta"',
                                  'use "`path_in_stata\'/elsewhere.dta"')
        result = self.compare(do_text=text)
        self.assertTrue(result.logic.fallback)
        self.assertEqual(["elsewhere.dta"],
                         [Path(item).name for item in result.unloaded])
        self.assertEqual({"school": "review"},
                         {name: kind for name, kind in fx.classes(result).items()
                          if kind not in ("reuse", "built_by_code")})

    def test_each_entry_holds_its_block_and_a_hash(self):
        result = self.compare()
        entry = next(item for item in result.variables
                     if item["variable"] == "firmsize_l")
        logic = entry["reference_logic"]
        self.assertEqual("do_file_block", logic["kind"])
        self.assertIn("recode firmsize_l (2=2) (3=10)", logic["text"])
        self.assertEqual(64, len(logic["sha256"]))
        self.assertEqual(64, len(entry["entry_sha256"]))
        # CHANGED (2026-10-07, part B): the card of a reusable variable. Part
        # A gave every one the text "Code does not build reused cards yet".
        # Now the translator gives firmsize_l a draft, and the gate cannot
        # run, because this fixture has no reference harmonized file. So the
        # variable still goes to its agent, and the card says why.
        card = entry["card"]
        self.assertEqual("agent", card["source"])
        self.assertEqual("The fidelity gate cannot run: XYZ 2030 has no "
                         "harmonized file named "
                         "XYZ_2030_LFS_V01_M_V02_A_GLD_ALL.dta.", card["why"])
        self.assertIsNone(card["gate"])
        self.assertEqual("recode", card["draft"]["form"])
        # recode firmsize_l (2=2) (3=10) (4=50) (5=100): code 1 keeps 1.
        self.assertEqual([{"source_codes": [1], "target": 1},
                          {"source_codes": [2], "target": 2},
                          {"source_codes": [3], "target": 10},
                          {"source_codes": [4], "target": 50},
                          {"source_codes": [5], "target": 100}],
                         card["draft"]["mapping"])
        self.assertEqual(["lstatus"], entry["depends_on"])
        self.assertEqual(["2", "3", "4", "5"],
                         entry["inputs"][0]["literal_codes"])
        self.assertEqual([[1.0, 5.0]], entry["inputs"][0]["literal_ranges"])


class ConverterNameTests(unittest.TestCase):
    """A .dta beside its .sav: import spss gives a long name the name _v1.
    The bridge maps it by position, and a block that reads _v1 is review
    (the skeptic's point 1)."""

    def test_a_block_that_reads_a_converter_name_is_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            long_name = "G11_The_reasons_for_not_starting_work_in_a_job"
            text = fx.DO_FILE.replace(
                "replace potential_lf = 1 if seek == 1",
                "replace potential_lf = 1 if _v1 == 1")

            def ref_change(frame, labels, values):
                frame[long_name] = (frame.index % 2 + 1).astype(float)
                labels[long_name] = "Reasons for not starting work"
                return frame
            pair = fx.make_pair(root, lambda f, l, v: f, ref_change=ref_change,
                                do_text=text)
            # Both years get Data/Original; the reference .dta names it _v1.
            import pyreadstat
            for master, year in ((pair.ref_master, fx.REF_YEAR),
                                 (pair.new_master, fx.NEW_YEAR)):
                dta = master / "Data" / "Stata" / f"person_{year}.dta"
                frame, meta = pyreadstat.read_dta(str(dta))
                if long_name not in frame.columns:
                    frame[long_name] = (frame.index % 2 + 1).astype(float)
                labels = dict(meta.column_names_to_labels)
                labels[long_name] = "Reasons for not starting work"
                fx.write_sav(frame, master / "Data" / "Original"
                             / f"person_{year}.sav", labels,
                             meta.variable_value_labels)
                if master == pair.ref_master:
                    # pyreadstat does not write a name that starts with
                    # "_". The test writes Zv1 and puts _v1 in its place in
                    # the name table of the file.
                    frame = frame.rename(columns={long_name: "Zv1"})
                    labels["Zv1"] = labels.pop(long_name)
                    fx.write_dta(frame, dta, labels, meta.variable_value_labels)
                    data = dta.read_bytes()
                    self.assertEqual(1, data.count(b"Zv1\x00"))
                    dta.write_bytes(data.replace(b"Zv1\x00", b"_v1\x00"))
            result = fx.run_compare(pair)
            self.assertEqual(("Original", "Original"), result.compared)
            self.assertEqual("review", fx.classes(result)["potential_lf"])
            entry = next(item for item in result.variables
                         if item["variable"] == "potential_lf")
            x4 = [item for item in entry["reasons"] if item["code"] == "X4"]
            self.assertEqual(1, len(x4))
            self.assertIn(long_name, x4[0]["text"])
            bridge = next(item for item in result.bridges
                          if item.source.path.suffix == ".dta")
            self.assertEqual("by position", bridge.method)
            self.assertEqual(long_name, bridge.names["_v1"])


class ReaderTests(unittest.TestCase):
    """compare_logic on do-file text alone."""

    TEXT = "\n".join([
        "use \"`p'/main.dta\"",
        "drop if mi(Q1)",
        "*<_lstatus_>",
        "/*<_lstatus_note_>",
        "a note that says gen lstatus = Fake",
        "*<_lstatus_note_>*/",
        "\tgen byte lstatus = .",
        "\tegen seeking = rowtotal(G3_1-G3_3), missing",
        "\treplace lstatus = 1 if Q1 == 1 | ///",
        "\t\tinlist(Q2, 3, 4)",
        "\treplace lstatus = 2 if seeking > 0 & lstatus != 1",
        "*</_lstatus_>",
        "*<_relationharm_>",
        "\tgen count = _n",
        "\tgen relationharm = Q4",
        "*<_relationharm_>",
        "*<_potential_lf_>",
        "\tgen potential_lf = .",
        "\treplace potential_lf = 1 if seeking == 1",
        "*</_potential_lf_>",
        "*<_school_>",
        "\tgen school = .",
        "*</_school_>",
        "*<_industrycat_isic_>",
        "\ttostring Q5, gen(nace2_code) format(%04.0f)",
        "\tmerge m:1 nace2_code using \"`p'/crosswalk.dta\", keepusing(isic4) nogen",
        "\trename isic4 industrycat_isic",
        "*</_industrycat_isic_>",
        "local lab lstatus school",
        "foreach v of local lab {",
        "\treplace `v' = . if age < 15",
        "}",
    ])

    def logic(self, root: Path) -> compare_logic.Logic:
        import pandas as pd

        main = pd.DataFrame({name: [1.0, 2.0] for name in
                             ("Q1", "Q2", "G3_1", "G3_2", "G3_3", "Q4", "Q5")})
        crosswalk = pd.DataFrame({"nace2_code": ["0111", "0112"],
                                  "isic4": ["0111", "0112"]})
        stata = root / "M" / "Data" / "Stata"
        fx.write_dta(main, stata / "main.dta", {}, {})
        fx.write_dta(crosswalk, stata / "crosswalk.dta", {}, {})
        import compare_inventory
        return compare_logic.Logic(
            self.TEXT, root / "x.do", root / "M",
            lambda path: compare_inventory.read_dataset(path, "Stata"),
            compare_plan.gld_names())

    def test_the_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            logic = self.logic(Path(tmp))
            lstatus = logic.variable("lstatus")
            self.assertEqual(["G3_1", "G3_2", "G3_3", "Q1", "Q2"],
                             sorted(lstatus.inputs))
            self.assertEqual({3.0, 4.0}, lstatus.inputs["Q2"].codes)
            self.assertEqual([], lstatus.unknown)
            self.assertEqual(1, len(lstatus.later), "the loop line")
            # The note comment is not code.
            self.assertNotIn("Fake", lstatus.inputs)
            # The typo close tag ends the relationharm block.
            self.assertEqual([(13, 16)], logic.blocks["relationharm"])
            # A helper of another block: its raw inputs and its block.
            potential = logic.variable("potential_lf")
            self.assertEqual("helper", potential.inputs["G3_2"].role)
            self.assertEqual(["lstatus"], potential.helper_blocks)
            # The reference leaves school missing, the loop too.
            self.assertTrue(logic.variable("school").missing_only)
            self.assertFalse(lstatus.missing_only)
            # A lookup merge: its columns are not raw inputs.
            isic = logic.variable("industrycat_isic")
            self.assertEqual(["Q5"], sorted(isic.inputs))
            self.assertEqual(["isic4"], isic.lookups)
            self.assertEqual({"Q5"}, logic.classification_names())
            self.assertEqual([(2, "drop if mi(Q1)", ["Q1"])],
                             logic.assembly_lines())


if __name__ == "__main__":
    unittest.main()

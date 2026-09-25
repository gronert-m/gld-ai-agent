"""The engine's numbers: stats, crosstab, sensitivity, universe
counts, the run wrapper and the card fill helper.

Every expected number is computed by hand in a comment next to its
assertion. The purity tests prove the engine writes no file and
mutates nothing, and the planted-value test proves the aggregate
boundary: a raw value reaches no stats output beyond its own category
code.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import engine  # noqa: E402

N = np.nan


def stats_frame() -> pd.DataFrame:
    # By hand: y will be 1, 1, 2, ., .a after the block below.
    return pd.DataFrame({"id": [1, 2, 3, 4, 5],
                         "x": [1, 1, 2, N, 5],
                         "w": [2, 1, 1, 3, 1]})


STATS_BLOCK = ["gen y = x",
               "replace y = .a if id == 5",
               'label define ylab 1 "one" 2 "two"',
               "label values y ylab"]


class TestStats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ran = engine.execute(stats_frame(), STATS_BLOCK)
        cls.frame = cls.ran["frame"]

    def test_unweighted(self):
        # y: 1, 1, 2, ., .a -> n 3, missing 2, split . 1 and .a 1;
        # min 1, max 2, mean 4/3.
        found = engine.stats(self.frame, "y", categorical=False)
        self.assertFalse(found["weighted"])
        self.assertEqual(3, found["n"])
        self.assertEqual(2, found["missing"])
        self.assertEqual({".": 1, ".a": 1}, found["missing_codes"])
        self.assertEqual(1.0, found["min"])
        self.assertEqual(2.0, found["max"])
        self.assertAlmostEqual(4 / 3, found["mean"])

    def test_categorical_with_labels(self):
        # The labels map attaches ylab to y, so y is categorical
        # without being told: codes 1 (2 rows) and 2 (1 row).
        found = engine.stats(self.frame, "y", labels=self.ran["labels"])
        self.assertEqual({"1": 2, "2": 1}, found["by_category"])
        self.assertEqual({"1": "one", "2": "two"}, found["labels"])
        self.assertNotIn("mean", found)

    def test_weighted(self):
        # Weights 2, 1, 1, 3, 1: n = 2+1+1 = 4, missing = 3+1 = 4,
        # by_category 1 -> 3, 2 -> 1, mean = (1*2 + 1*1 + 2*1)/4 = 1.25.
        found = engine.stats(self.frame, "y", weight="w",
                             categorical=False)
        self.assertTrue(found["weighted"])
        self.assertEqual("w", found["weight"])
        self.assertEqual(4.0, found["n"])
        self.assertEqual(4.0, found["missing"])
        self.assertEqual({".": 3.0, ".a": 1.0}, found["missing_codes"])
        self.assertAlmostEqual(1.25, found["mean"])
        weighted = engine.stats(self.frame, "y", weight="w",
                                categorical=True)
        self.assertEqual({"1": 3.0, "2": 1.0}, weighted["by_category"])

    def test_a_string_variable_is_always_categorical(self):
        # name: ann, "", ann -> n 2, missing 1, by_category ann -> 2.
        frame = pd.DataFrame({"name": ["ann", "", "ann"]})
        found = engine.stats(frame, "name")
        self.assertEqual(2, found["n"])
        self.assertEqual(1, found["missing"])
        self.assertEqual({"ann": 2}, found["by_category"])

    def test_engine_numbers_fits_the_card_schema(self):
        import jsonschema  # noqa: PLC0415

        sys.path.insert(0, str(CODES / "harmonization"))
        import card as card_mod  # noqa: PLC0415

        found = engine.stats(self.frame, "y", categorical=False)
        shaped = engine.engine_numbers(found)
        self.assertEqual({"statistics_version": 2, "kind": "numeric",
                          "rows": 5, "scope": "all_assembled_rows",
                          "n": 3, "missing": 2, "by_category": {},
                          "missing_codes": {".": 1, ".a": 1},
                          "min": 1.0, "max": 2.0, "mean": 4 / 3}, shaped)
        schema = card_mod.load_card_schema()
        engine_schema = schema["properties"]["numbers"]["properties"][
            "engine"]
        jsonschema.validate(shaped, engine_schema)

    def test_weight_sums_cannot_be_mislabeled_as_card_row_counts(self):
        found = engine.stats(self.frame, "y", weight="w")
        with self.assertRaisesRegex(engine.Refusal, "unweighted statistics"):
            engine.engine_numbers(found)

    def test_a_missing_weight_leaves_the_row_out(self):
        # x: 1, 2, 3 with weights 1, ., 2 -> n = 3, mean = (1+6)/3.
        frame = pd.DataFrame({"x": [1, 2, 3], "w": [1, N, 2]})
        found = engine.stats(frame, "x", weight="w", categorical=False)
        self.assertEqual(3.0, found["n"])
        self.assertAlmostEqual(7 / 3, found["mean"])

    def test_negative_analytic_weights_are_refused(self):
        frame = pd.DataFrame({"x": [1, 2], "w": [1, -1]})
        with self.assertRaisesRegex(engine.Refusal, "negative weights"):
            engine.stats(frame, "x", weight="w", categorical=False)


class TestCrosstab(unittest.TestCase):
    def test_the_cross_table_and_the_agreement_share(self):
        # a: 1, 1, 2, 2, .   b: 1, 2, 2, 2, 1
        # Both nonmissing on rows 1-4. Equal on rows 1, 3, 4 -> 3/4.
        # The one disagreeing cell: a=1 with b=2, 1 row.
        frame = pd.DataFrame({"a": [1, 1, 2, 2, N],
                              "b": [1, 2, 2, 2, 1]})
        found = engine.crosstab(frame, "a", "b")
        self.assertEqual(5, found["rows"])
        self.assertEqual(4, found["both_nonmissing"])
        self.assertEqual(3, found["equal_rows"])
        self.assertAlmostEqual(0.75, found["agreement_share"])
        self.assertEqual([{"a": "1", "b": "2", "rows": 1}],
                         found["who_differs"])
        self.assertEqual({"1": {"1": 1, "2": 1},
                          "2": {"2": 2},
                          ".": {"1": 1}}, found["table"])

    def test_twins_that_agree_everywhere(self):
        frame = pd.DataFrame({"a": [1, 2], "b": [1, 2]})
        found = engine.crosstab(frame, "a", "b")
        self.assertEqual(1.0, found["agreement_share"])
        self.assertEqual([], found["who_differs"])


class TestSensitivity(unittest.TestCase):
    BRACKETS = {1: [20, 100], 2: [100, 200], 3: [200, None]}

    def test_unweighted_by_hand(self):
        # Codes 1, 2, 3, 1 and one missing row. Top factor 1.5, so the
        # top bracket is 1.5 * 200 = 300 under every rule.
        # lower:    (20 + 100 + 300 + 20) / 4  = 110
        # midpoint: (60 + 150 + 300 + 60) / 4  = 142.5
        # upper:    (100 + 200 + 300 + 100) / 4 = 175
        # top-bracket share: 1 of 4 rows = 0.25
        frame = pd.DataFrame({"band": [1, 2, 3, 1, N]})
        found = engine.sensitivity(frame, "band", self.BRACKETS)
        self.assertEqual("mean", found["statistic"])
        self.assertAlmostEqual(110.0, found["lower"])
        self.assertAlmostEqual(142.5, found["midpoint"])
        self.assertAlmostEqual(175.0, found["upper"])
        self.assertEqual("1.5 x lower bound",
                         found["top_bracket"]["rule"])
        self.assertAlmostEqual(0.25, found["top_bracket"]["share"])
        self.assertEqual(4, found["rows"])
        self.assertFalse(found["weighted"])

    def test_weighted_by_hand(self):
        # Same codes with weights 1, 1, 2, 1 (the missing row's 5
        # weight is left out). In-weight 5, top weight 2.
        # lower:    (20*1 + 100*1 + 300*2 + 20*1) / 5 = 148
        # midpoint: (60*1 + 150*1 + 300*2 + 60*1) / 5 = 174
        # upper:    (100*1 + 200*1 + 300*2 + 100*1) / 5 = 200
        # top-bracket share: 2 / 5 = 0.4
        frame = pd.DataFrame({"band": [1, 2, 3, 1, N],
                              "w": [1, 1, 2, 1, 5]})
        found = engine.sensitivity(frame, "band", self.BRACKETS,
                                   weight="w")
        self.assertAlmostEqual(148.0, found["lower"])
        self.assertAlmostEqual(174.0, found["midpoint"])
        self.assertAlmostEqual(200.0, found["upper"])
        self.assertAlmostEqual(0.4, found["top_bracket"]["share"])
        self.assertTrue(found["weighted"])

    def test_the_top_factor_rule_is_settable(self):
        # Factor 2: the top bracket is 400. lower: (20 + 400) / 2.
        frame = pd.DataFrame({"band": [1, 3]})
        found = engine.sensitivity(frame, "band", self.BRACKETS,
                                   rules={"top_factor": 2})
        self.assertAlmostEqual(210.0, found["lower"])
        self.assertEqual("2 x lower bound", found["top_bracket"]["rule"])

    def test_lower_integer_median_and_open_lower_bound_share_one_rule(self):
        frame = pd.DataFrame({"band": [1, 2, 3]})
        brackets = {"1": [0, 4], "2": [25, 34], "3": [85, None]}
        found = engine.sensitivity(
            frame, "band", brackets,
            rules={"top_factor": 1, "rounding": "floor_if_fractional"})
        # The selected middle scenario is 2, 29 and 85. The 25-34
        # midpoint is 29.5, so the integer contract chooses its lower
        # median, 29.
        self.assertAlmostEqual((2 + 29 + 85) / 3,
                               found["midpoint"])
        self.assertEqual("1 x lower bound", found["top_bracket"]["rule"])

    def test_the_result_fits_the_imputation_duty(self):
        sys.path.insert(0, str(CODES / "harmonization"))
        import card as card_mod  # noqa: PLC0415

        frame = pd.DataFrame({"band": [1, 2, 3]})
        found = engine.sensitivity(frame, "band", self.BRACKETS)
        transform = {"type": "imputation", "component": "brackets",
                     "detail": {"assumption": "bracket midpoint",
                                "sensitivity": {
                                    "statistic": found["statistic"],
                                    "lower": found["lower"],
                                    "midpoint": found["midpoint"],
                                    "upper": found["upper"]},
                                "top_bracket": found["top_bracket"]}}
        card_mod.check_transform_duties({"transforms": [transform]})


class TestUniverseCounts(unittest.TestCase):
    def test_the_split_by_hand(self):
        # age: 10, 20, . and y: 1, ., 2. "age >= 15" takes rows 2 and
        # 3, because the missing age compares high. Inside: 2 rows,
        # 1 missing y. Outside: 1 row, 0 missing y.
        frame = pd.DataFrame({"age": [10, 20, N], "y": [1, N, 2]})
        found = engine.universe_counts(frame, "age >= 15", "y")
        self.assertEqual({"rows": 2, "missing": 1, "nonmissing": 1},
                         found["inside"])
        self.assertEqual({"rows": 1, "missing": 0, "nonmissing": 1},
                         found["outside"])
        self.assertEqual("age >= 15", found["universe"])

    def test_a_bad_expression_refuses_plainly(self):
        frame = pd.DataFrame({"age": [10]})
        with self.assertRaises(engine.Refusal) as caught:
            engine.universe_counts(frame, "height >= 15", "age")
        self.assertIn("height", caught.exception.sentence)


class TestTheRunWrapper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import key_tools  # noqa: PLC0415

        cls._tmp = tempfile.TemporaryDirectory()
        cls.stata_dir = Path(cls._tmp.name)
        cls.master = pd.DataFrame({"B4_q6": [1, 1, 2, 9],
                                   "code": [1, 2, 3, 3]})
        pyreadstat.write_dta(cls.master, str(cls.stata_dir / "master.dta"))
        pyreadstat.write_dta(pd.DataFrame({"code": [1, 2, 3],
                                           "grp": [10, 20, 30]}),
                             str(cls.stata_dir / "cw.dta"))
        cls.reader = key_tools.DatasetReader(cls.stata_dir)
        cls.block = ("gen marital = B4_q6\n"
                     "replace marital = . if B4_q6 == 9\n"
                     'merge m:1 code using "`path_in_stata\'/cw.dta", '
                     "keep(master match) nogen\n")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def files_now(self) -> dict[str, float]:
        return {path.name: path.stat().st_mtime_ns
                for path in self.stata_dir.iterdir()}

    def test_run_coding_runs_and_mutates_nothing(self):
        before_files = self.files_now()
        before_hash = pd.util.hash_pandas_object(
            self.reader.frame("master.dta")).sum()
        first = engine.run_coding(self.reader, "master.dta", self.block)
        second = engine.run_coding(self.reader, "master.dta", self.block)
        self.assertIsNone(first["refusal"])
        self.assertEqual(["marital", "grp"], first["columns_created"])
        self.assertEqual(["marital"], first["columns_changed"])
        # marital: 1, 1, 2, . -> n 3, missing 1.
        self.assertEqual(3, first["stats"]["marital"]["n"])
        self.assertEqual(1, first["stats"]["marital"]["missing"])
        # The engine writes no file and the reader's cached frame
        # never changes: two runs, the same input hash, the same
        # output.
        self.assertEqual(before_files, self.files_now())
        self.assertEqual(before_hash, pd.util.hash_pandas_object(
            self.reader.frame("master.dta")).sum())
        self.assertEqual(first["stats"], second["stats"])
        self.assertTrue(first["columns"].equals(second["columns"]))

    def test_a_refused_block_reports_its_line(self):
        found = engine.run_coding(self.reader, "master.dta",
                                  "gen x = 1\nkeep if x == 1\n")
        self.assertIn("line 2", found["refusal"])
        self.assertIn("row set", found["refusal"])
        self.assertEqual([], found["columns_created"])
        self.assertEqual({}, found["stats"])

    def test_card_numbers_fills_the_engine_member(self):
        ran = engine.execute(self.master, self.block,
                             using={"cw.dta": pd.DataFrame(
                                 {"code": [1, 2, 3], "grp": [10, 20, 30]})})
        answer = {"variable": "marital",
                  "mapping": {"sources": [{"variable": "B4_q6",
                                           "dataset": "D1",
                                           "question": None, "note": ""}],
                              "evidence": "", "alternatives_rejected": []},
                  "logic": {"response_map": [
                      {"raw": "1", "raw_label": "never", "gld": 1,
                       "gld_label": "Never married"},
                      {"raw": "2", "raw_label": "married", "gld": 2,
                       "gld_label": "Married"},
                      {"raw": "9", "raw_label": "not recorded",
                       "gld": ".", "gld_label": "(missing)"}]}}
        numbers = engine.card_numbers(answer, ran["frame"])
        # marital: 1, 1, 2, . and the raw B4_q6 codes 1, 1, 2, 9.
        self.assertEqual({"statistics_version": 2, "kind": "numeric",
                          "rows": 4, "scope": "all_assembled_rows",
                          "n": 3, "missing": 1,
                          "by_category": {"1": 2, "2": 1},
                          "missing_codes": {".": 1}}, numbers["engine"])
        self.assertEqual({"variable": "B4_q6", "dataset": "D1",
                          "by_category": {"1": 2, "2": 1, "9": 1},
                          "missing_codes": {}}, numbers["source_counts"])
        self.assertIsNone(numbers["stata_agrees"])

    def test_the_filled_numbers_build_a_real_card(self):
        sys.path.insert(0, str(CODES / "harmonization"))
        import card as card_mod  # noqa: PLC0415
        import card_fixtures as fx  # noqa: PLC0415

        ran = engine.execute(self.master, ["gen marital = B4_q6",
                                           "replace marital = . "
                                           "if B4_q6 == 9"])
        parts = fx.marital_parts()
        parts["numbers"] = engine.card_numbers(
            {"variable": "marital", "mapping": parts["mapping"],
             "logic": parts["logic"]}, ran["frame"])
        card = card_mod.build_card(**parts)
        self.assertEqual({"1": 2, "2": 1},
                         card["numbers"]["engine"]["by_category"])
        self.assertEqual({"1": 2, "2": 1, "9": 1},
                         card["numbers"]["source_counts"]["by_category"])


class TestTheAggregateBoundary(unittest.TestCase):
    def test_a_planted_raw_value_reaches_no_stats_output(self):
        # The planted values: one distinctive text and one distinctive
        # number, both invented. Stats are counts, min, max and mean,
        # and by_category keys are the codes the data holds, so the
        # planted text must not appear anywhere in the serialized
        # stats of the coded variable.
        sentinel_text = "SENTINEL_REMARK_93186"
        frame = pd.DataFrame({"code": [1, 2, 2, 1],
                              "remark": [sentinel_text, "r2", "r3", "r4"],
                              "wage": [100, 200, 300, 987654.25]})
        ran = engine.execute(frame, ["gen band = cond(code == 1, 1, 2)",
                                     'label define blab 1 "low" 2 "high"',
                                     "label values band blab"])
        found = engine.stats(ran["frame"], "band", labels=ran["labels"])
        text = json.dumps(found)
        self.assertNotIn(sentinel_text, text)
        self.assertNotIn("987654", text)
        self.assertEqual({"1": 2, "2": 2}, found["by_category"])
        self.assertEqual(set(found["by_category"]),
                         set(found.get("labels", {})) | {"1", "2"})

    def test_card_numbers_withholds_a_string_outputs_raw_values(self):
        # The card is a persisted output. A string output enumerates
        # every distinct raw text in stats, so card_numbers must
        # persist the withheld form instead: the distinct count and
        # the reason, never the values.
        sentinel_text = "SENTINEL_REMARK_93186"
        frame = pd.DataFrame({"remark": [sentinel_text, "r2", "r3", ""]})
        ran = engine.execute(frame, ["gen note_copy = remark"])
        answer = {"variable": "note_copy",
                  "mapping": {"sources": [{"variable": "remark",
                                           "dataset": "D1",
                                           "question": None, "note": ""}]},
                  "logic": {"response_map": []}}
        numbers = engine.card_numbers(answer, ran["frame"])
        text = json.dumps(numbers)
        self.assertNotIn(sentinel_text, text)
        self.assertNotIn("by_category", numbers["engine"])
        withheld = numbers["engine"]["categories_withheld"]
        self.assertEqual(3, withheld["distinct_values"])
        self.assertIn("not integer codes", withheld["reason"])
        # The counts stay: n and missing are aggregates, not values.
        self.assertEqual(3, numbers["engine"]["n"])
        self.assertEqual(1, numbers["engine"]["missing"])

    def test_a_dirty_old_card_still_renders_without_its_raw_values(self):
        # The renderer is a persisted-output path too. A card written
        # before the allow-list existed may hold raw values; the
        # screen passes them through the allow-list again.
        sys.path.insert(0, str(CODES / "harmonization"))
        import card as card_mod  # noqa: PLC0415
        import card_fixtures as fx  # noqa: PLC0415

        sentinel_text = "SENTINEL_REMARK_93186"
        card = card_mod.build_card(**fx.marital_parts())
        card["numbers"]["source_counts"] = {
            "variable": "B4_q6", "dataset": "D1",
            "by_category": {sentinel_text: 3, "free text two": 1},
            "missing_codes": {}}
        drawn = card_mod.render_card(card, {}, fx.MARITAL_PLACE)
        self.assertNotIn(sentinel_text, drawn)

    def test_execute_leaves_the_input_frame_alone(self):
        frame = pd.DataFrame({"x": [1.0, np.nan, 3.0]})
        before = frame.copy(deep=True)
        engine.execute(frame, ["gen y = x + 1", "replace x = 0 if x > 1"])
        self.assertTrue(frame.equals(before))


if __name__ == "__main__":
    unittest.main()

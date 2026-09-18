"""Tests for the three measurements. Counts only, and no model anywhere.

The point of these tools is that they answer a key question without ever
handing a value to anything. So the first test greps every answer for the
fixture's sentinels, and the rest prove the counts are the real ones.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import agent_fakes as fakes  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import key_agent  # noqa: E402
import key_columns as kc  # noqa: E402
import key_tools  # noqa: E402


class TestMeasureKey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))
        cls.reader = key_tools.DatasetReader(fixtures.stata_dir(cls.survey))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def measure(self, dataset, columns):
        return key_tools.measure_key(self.reader, dataset, columns)

    def test_a_unique_key_reports_no_duplicate(self):
        found = self.measure("hh.dta", ["hhid"])
        self.assertTrue(found["unique"])
        self.assertEqual(50, found["rows"])
        self.assertEqual(50, found["distinct"])
        self.assertEqual(0, found["duplicates"])

    def test_a_key_that_is_not_unique_counts_the_repeats(self):
        found = self.measure("persons_jan.dta", ["hhid"])
        self.assertFalse(found["unique"])
        self.assertEqual(150, found["rows"])
        self.assertEqual(60, found["distinct"])
        self.assertEqual(90, found["duplicates"])

    def test_two_columns_make_the_person_file_unique(self):
        found = self.measure("persons_jan.dta", ["hhid", "pid"])
        self.assertTrue(found["unique"])
        self.assertEqual(0, found["duplicates"])

    def test_the_answer_carries_no_value_at_all(self):
        """Every field is a count, a name or a type. A leak here would
        put survey data into a model request."""
        text = json.dumps(self.measure("persons_jan.dta", ["hhid", "pid"]))
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)
        self.assertNotIn("1001", text)
        self.assertEqual({"dataset", "key", "rows", "distinct", "duplicates",
                          "rows_with_a_missing_key_value", "unique",
                          "dtypes"},
                         set(self.measure("hh.dta", ["hhid"])))

    def test_a_missing_key_value_is_counted(self):
        import pandas as pd

        frame = pd.DataFrame({"hhid": [1, 2, None, 4],
                              "pid": [1, 1, 1, None]})
        found = key_tools.measure_frame(frame, ["hhid", "pid"])
        self.assertEqual(2, found["rows_with_a_missing_key_value"])

    def test_a_blank_string_counts_as_missing(self):
        """A text key delivered with "" matches nothing on a merge, and
        a count that calls it present hides the loss."""
        import pandas as pd

        frame = pd.DataFrame({"hhid": ["01", "  ", "03", ""]})
        found = key_tools.measure_frame(frame, ["hhid"])
        self.assertEqual(2, found["rows_with_a_missing_key_value"])

    def test_a_column_the_dataset_does_not_hold_is_named(self):
        with self.assertRaises(KeyError) as caught:
            self.measure("hh.dta", ["hhid", "ghost"])
        self.assertIn("ghost", str(caught.exception))

    def test_the_reader_opens_each_dataset_once(self):
        reader = key_tools.DatasetReader(fixtures.stata_dir(self.survey))
        opened = []
        real = key_tools._read_dta

        def counted(path):
            opened.append(Path(path).name)
            return real(path)

        key_tools._read_dta = counted
        try:
            key_tools.measure_key(reader, "hh.dta", ["hhid"])
            key_tools.measure_key(reader, "hh.dta", ["hhid", "psu"])
            key_tools.measure_key(reader, "hh.dta", ["psu"])
        finally:
            key_tools._read_dta = real
        self.assertEqual(["hh.dta"], opened)


class TestCompareColumns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.plain = fixtures.build(Path(cls._tmp.name))
        cls.mixed = fixtures.build_type_mismatch(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_two_columns_that_line_up_say_so(self):
        reader = key_tools.DatasetReader(fixtures.stata_dir(self.plain))
        found = key_tools.compare_columns(reader, "persons_jan.dta",
                                          "hh.dta", "hhid")
        self.assertFalse(found["one_side_is_text_and_the_other_a_number"])
        self.assertFalse(found["leading_zeros_a"])
        self.assertEqual(50, found["distinct_values_shared"])

    def test_text_against_a_number_is_named_and_the_overlap_is_shown(self):
        """The whole reason this tool exists. The raw overlap is zero and
        the merge would report every row unmatched, while the codes are
        the same on both sides."""
        stata = (self.mixed / "TYP_2026_LFS_V01_M" / "Data" / "Stata")
        reader = key_tools.DatasetReader(stata)
        found = key_tools.compare_columns(reader, "hh.dta", "persons.dta",
                                          "hhid")
        self.assertTrue(found["one_side_is_text_and_the_other_a_number"])
        self.assertTrue(found["leading_zeros_b"])
        self.assertFalse(found["leading_zeros_a"])
        self.assertEqual(5, found["leading_zero_width"])
        self.assertEqual(0, found["distinct_values_shared"])
        self.assertEqual(20, found["distinct_values_shared_as_text"])

    def test_the_answer_carries_no_value(self):
        stata = (self.mixed / "TYP_2026_LFS_V01_M" / "Data" / "Stata")
        reader = key_tools.DatasetReader(stata)
        text = json.dumps(key_tools.compare_columns(reader, "hh.dta",
                                                    "persons.dta", "hhid"))
        for value in ("1001", "01001"):
            self.assertNotIn(value, text)


class TestExplainDuplicates(unittest.TestCase):
    """explain_duplicates looks into the duplicates a key leaves.

    The roster of ``fixtures.build_explained`` holds 60 rows unique on
    psu hhno line, 36 whole copies of the first 36 of them, and 5 rows of
    one unit and line 1 with no hhno. So psu hhno line leaves 40
    duplicates: 36 copies and 4 missing-key collisions.

    CHANGED, for the class. ``explain`` passes the universe the scripted
    agent submits for the roster (psu, hhno, line, month, region), as the
    key session does. At 1b1a186 the allow list chose those columns
    inside the tool. The counts the tests assert are the same.
    """

    FULL = ["psu", "hhno", "line"]
    SHORT = ["psu", "hhno"]

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        survey = fixtures.build_explained(Path(cls._tmp.name))
        cls.reader = key_tools.DatasetReader(
            survey / "EXP_2026_LFS_V01_M" / "Data" / "Stata")
        session = key_agent.KeySession(cls.reader, cls.reader.names())
        session.dispatch("submit_universe", {
            "dataset": "roster.dta",
            "variables": fakes.careful_universe(session, "roster.dta")})
        cls.universe = session.candidates("roster.dta")[0]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def explain(self, key):
        return key_tools.explain_duplicates(self.reader, "roster.dta", key,
                                            allowed=self.universe)

    # -- part 1: the group sizes -------------------------------------------

    def test_the_group_sizes_are_counted(self):
        found = self.explain(self.FULL)
        self.assertEqual({"duplicate_groups": 37, "groups_of_2_rows": 36,
                          "groups_of_3_rows": 0,
                          "groups_of_4_or_more_rows": 1,
                          "largest_group": 5}, found["group_sizes"])

    def test_the_duplicates_are_the_ones_measure_key_counts(self):
        for key in (self.FULL, self.SHORT, ["psu"], ["hhno", "line"]):
            measured = key_tools.measure_key(self.reader, "roster.dta", key)
            found = self.explain(key)
            self.assertEqual(measured["duplicates"], found["duplicates"], key)
            self.assertEqual(measured["rows"], found["rows"], key)

    # -- part 2: the exact copies ------------------------------------------

    def test_exact_copies_are_counted_as_copies(self):
        found = self.explain(self.FULL)
        self.assertEqual(fixtures.EXPLAINED_COPIES, found["exact_copies"])
        self.assertEqual(0, found["other_collisions"])

    def test_a_real_key_collision_is_not_a_copy(self):
        """On psu hhno the three persons of a household collide. They
        differ in line and in age, so they are real collisions and not
        copies. The copy count stays 36."""
        found = self.explain(self.SHORT)
        self.assertEqual(80, found["duplicates"])
        self.assertEqual(fixtures.EXPLAINED_COPIES, found["exact_copies"])
        self.assertEqual(40, found["other_collisions"])

    def test_two_rows_that_differ_in_one_refused_column_are_not_copies(self):
        """A copy must repeat the WHOLE row, the refused columns too."""
        import pandas as pd

        frame = pd.DataFrame({"hhid": [1, 1, 2, 2], "age": [30, 31, 40, 40]})
        found = key_tools.explain_frame(frame, ["hhid"])
        self.assertEqual(2, found["duplicates"])
        self.assertEqual(1, found["exact_copies"])
        self.assertEqual(1, found["other_collisions"])

    # -- part 3: the missing-key collisions --------------------------------

    def test_missing_key_collisions_are_counted(self):
        found = self.explain(self.FULL)
        self.assertEqual(4, found["missing_key_collisions"])
        self.assertEqual({"hhno": 4},
                         found["missing_key_collisions_by_column"])

    def test_a_blank_text_key_counts_as_missing(self):
        """Two rows with "" in a text key collide because the code is
        blank, and two rows with the same real code collide for real."""
        import pandas as pd

        frame = pd.DataFrame({"hhid": ["", "", "01", "01"],
                              "age": [20, 21, 30, 31]})
        found = key_tools.explain_frame(frame, ["hhid"])
        self.assertEqual(1, found["missing_key_collisions"])
        self.assertEqual(1, found["other_collisions"])
        self.assertEqual(0, found["exact_copies"])

    def test_the_three_kinds_add_up_to_the_duplicates(self):
        for key in (self.FULL, self.SHORT, ["psu"]):
            found = self.explain(key)
            self.assertEqual(found["duplicates"],
                             found["exact_copies"]
                             + found["missing_key_collisions"]
                             + found["other_collisions"], key)

    def test_the_reason_names_the_copies_and_the_missing_column(self):
        self.assertEqual(
            "40 duplicate row(s) left: 36 row(s) repeat another row whole, "
            "and 4 row(s) have no value in hhno.",
            self.explain(self.FULL)["reason"])

    # -- part 4: which column would split them -----------------------------

    def test_the_column_that_splits_the_groups_ranks_first(self):
        found = self.explain(self.SHORT)
        first = found["columns_that_would_split_them"][0]
        self.assertEqual("line", first["column"])
        self.assertEqual("person line", first["role"])
        # 20 households vary in line. The group with no hhno is all line
        # 1, so line cannot split it.
        self.assertEqual(20, first["varies_in_groups"])
        # What stays is the 36 copies and the 4 missing-key collisions.
        self.assertEqual(40, first["duplicates_left_if_added"])

    def test_a_column_that_splits_nothing_leaves_every_duplicate(self):
        found = self.explain(self.SHORT)
        by_name = {entry["column"]: entry
                   for entry in found["columns_that_would_split_them"]}
        for column in ("region", "month"):
            self.assertEqual(0, by_name[column]["varies_in_groups"], column)
            self.assertEqual(found["duplicates"],
                             by_name[column]["duplicates_left_if_added"],
                             column)

    def test_the_count_left_is_what_measure_key_says_for_the_wider_key(self):
        for key in (self.SHORT, ["psu"], ["hhno"]):
            for entry in self.explain(key)["columns_that_would_split_them"]:
                wider = key_tools.measure_key(self.reader, "roster.dta",
                                              key + [entry["column"]])
                self.assertEqual(wider["duplicates"],
                                 entry["duplicates_left_if_added"],
                                 (key, entry["column"]))

    def test_only_allowed_columns_outside_the_key_are_ranked(self):
        found = self.explain(["psu"])
        names = [entry["column"]
                 for entry in found["columns_that_would_split_them"]]
        self.assertEqual({"hhno", "line", "month", "region"}, set(names))
        self.assertEqual(4, found["candidate_columns_measured"])
        for refused in ("age", "wage", "note", "psu"):
            self.assertNotIn(refused, names)

    def test_at_most_ten_columns_come_back(self):
        import pandas as pd

        columns = {"hhid": [1, 1, 2, 2]}
        for number in range(1, 15):
            columns[f"visit{number}"] = [1, number, 1, 1]
        found = key_tools.explain_frame(pd.DataFrame(columns), ["hhid"])
        self.assertEqual(14, found["candidate_columns_measured"])
        self.assertEqual(key_tools.MAX_SPLIT_COLUMNS,
                         len(found["columns_that_would_split_them"]))

    def test_part_4_never_measures_the_frame_again(self):
        """The ranking comes from grouped counts over the duplicate rows.
        A loop that called drop_duplicates once per column would re-read
        the whole frame for every candidate."""
        from unittest import mock

        import pandas as pd

        with mock.patch.object(pd.DataFrame, "drop_duplicates",
                               side_effect=AssertionError("re-read")), \
                mock.patch.object(key_tools, "measure_frame",
                                  side_effect=AssertionError("re-read")):
            found = self.explain(self.SHORT)
        self.assertEqual("line",
                         found["columns_that_would_split_them"][0]["column"])

    # -- part 5: where they sit --------------------------------------------

    def test_the_units_are_counted_and_never_named(self):
        found = self.explain(self.FULL)
        self.assertEqual({"sampling_unit_column": "psu",
                          "units_with_duplicates": 3, "units": 5,
                          "duplicate_rows_with_no_unit_value": 0},
                         found["where_they_sit"])
        text = json.dumps(found)
        for code in fixtures.EXPLAINED_UNITS:
            self.assertNotIn(str(code), text)

    def test_a_dataset_with_no_sampling_unit_says_so(self):
        import pandas as pd

        frame = pd.DataFrame({"hhid": [1, 1, 2], "line": [1, 1, 1]})
        found = key_tools.explain_frame(frame, ["hhid"])
        self.assertIsNone(found["where_they_sit"]["sampling_unit_column"])
        self.assertIn("sampling-unit role", found["where_they_sit"]["note"])

    # -- the rule and the boundary -----------------------------------------

    def test_a_refused_key_column_is_refused(self):
        for column in ("age", "wage", "note"):
            with self.assertRaises(ValueError) as caught:
                self.explain(["psu", column])
            self.assertIn(f"{column} is refused as a key column",
                          str(caught.exception))

    def test_without_a_universe_no_unit_is_named_and_no_block_is_passed(self):
        """The prep chat calls the tool without a universe. Then no role
        is known, so part 5 names no sampling unit, and part 4 ranks every
        column no block stops. A blocked column is still refused.

        CHANGED (2026-09-18, flags). Was
        test_without_a_universe_no_unit_is_named_and_no_veto_is_passed.
        It asserted that age and wage were not ranked and that a key with
        age was refused. Their words are flags now, which never stop a
        column: both are ranked with their flags (this roster's wage holds
        whole numbers), and a key with age is measured and names the
        flag. The refusal is asserted on a column with fractional values,
        the one block the tool keeps, in a small file of its own."""
        import pandas as pd
        import pyreadstat

        found = key_tools.explain_duplicates(self.reader, "roster.dta",
                                             self.SHORT)
        self.assertIsNone(found["where_they_sit"]["sampling_unit_column"])
        ranked = {entry["column"]: entry
                  for entry in found["columns_that_would_split_them"]}
        self.assertIn("the name says it is the age of the person",
                      ranked["age"]["flags"])
        self.assertIn("the name says it is a wage, a payment or an income",
                      ranked["wage"]["flags"])
        with_age = key_tools.explain_duplicates(self.reader, "roster.dta",
                                                ["psu", "age"])
        self.assertEqual(["age"], [row["column"] for row
                                   in with_age["flagged_columns"]])
        folder = Path(self._tmp.name) / "decimals"
        folder.mkdir()
        pyreadstat.write_dta(pd.DataFrame({"hhid": [1, 1, 2],
                                           "share": [0.5, 1.0, 2.0]}),
                             str(folder / "d.dta"))
        reader = key_tools.DatasetReader(folder)
        ranked = key_tools.explain_duplicates(reader, "d.dta", ["hhid"])[
            "columns_that_would_split_them"]
        self.assertEqual([], [e for e in ranked if e["column"] == "share"])
        with self.assertRaises(ValueError) as caught:
            key_tools.explain_duplicates(reader, "d.dta", ["hhid", "share"])
        self.assertIn("fractional part", str(caught.exception))

    def test_a_key_column_outside_the_universe_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            self.explain(["psu", "note"])
        self.assertIn("not a usable column of the identification universe",
                      str(caught.exception))

    def test_a_unique_key_has_nothing_to_explain(self):
        """CHANGED. The sampling unit came from the label "Primary
        sampling unit" through the allow list. It comes from the role the
        model gives in its universe now, so the test hands that role in.
        The counts asserted are the same."""
        import pandas as pd

        frame = pd.DataFrame({"hhid": [1, 2, 3], "psu": [7, 7, 8]})
        found = key_tools.explain_frame(
            frame, ["hhid"], {"psu": "Primary sampling unit"},
            allowed=[kc.Decision("psu", True, kc.SAMPLING_UNIT, "model")])
        self.assertTrue(found["unique"])
        self.assertEqual(0, found["duplicates"])
        self.assertEqual(2, found["where_they_sit"]["units"])
        self.assertIn("unique", found["reason"])

    def test_no_sentinel_reaches_the_answer(self):
        # The guard is worth nothing if the fixture lost the sentinels.
        frame = self.reader.frame("roster.dta")
        self.assertIn(fixtures.SENTINEL_TEXT, set(frame["note"]))
        self.assertEqual(float(fixtures.SENTINEL_NUMBER),
                         float(frame["wage"].max()))
        text = json.dumps([self.explain(key) for key in
                           (self.FULL, self.SHORT, ["psu"], ["hhno"],
                            ["line"], ["region"], ["month"])])
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)


class TestTheVariableView(unittest.TestCase):
    """What the model reads before it submits a universe. Metadata and
    counts only."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))
        cls.reader = key_tools.DatasetReader(fixtures.stata_dir(cls.survey))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def view(self, dataset):
        return {entry["variable"]: entry
                for entry in key_tools.variable_view(self.reader, dataset)}

    def test_every_variable_is_in_the_view_in_file_order(self):
        found = key_tools.variable_view(self.reader, "persons_jan.dta")
        self.assertEqual(list(self.reader.frame("persons_jan.dta").columns),
                         [entry["variable"] for entry in found])

    def test_the_view_holds_the_metadata_and_the_counts(self):
        view = self.view("persons_jan.dta")
        self.assertEqual("Sex of the person", view["sex"]["label"])
        self.assertEqual(["1 = Male", "2 = Female"], view["sex"]["categories"])
        self.assertEqual(0, view["sex"]["categories_cut"])
        self.assertEqual(2, view["sex"]["distinct"])
        self.assertEqual(0, view["sex"]["missing"])
        self.assertTrue(view["sex"]["whole_numbers"])
        self.assertFalse(view["wage"]["whole_numbers"])
        self.assertIsNone(view["contact"]["whole_numbers"])
        self.assertFalse(view["contact"]["numeric"])
        self.assertEqual(60, view["hhid"]["distinct"])
        self.assertTrue(view["contact"]["storage_type"].startswith("str"))

    def test_the_categories_are_capped_with_a_note(self):
        import pandas as pd
        import pyreadstat

        folder = Path(self._tmp.name) / "wide"
        folder.mkdir()
        labels = {code: f"Category {code}" for code in range(1, 31)}
        pyreadstat.write_dta(pd.DataFrame({"q": list(range(1, 31))}),
                             str(folder / "a.dta"),
                             variable_value_labels={"q": labels})
        entry = key_tools.variable_view(key_tools.DatasetReader(folder),
                                        "a.dta")[0]
        self.assertEqual(key_tools.MAX_CATEGORIES_SHOWN,
                         len(entry["categories"]))
        self.assertEqual(30 - key_tools.MAX_CATEGORIES_SHOWN,
                         entry["categories_cut"])

    def test_the_view_carries_no_value(self):
        text = json.dumps([key_tools.variable_view(self.reader, name)
                           for name in self.reader.names()])
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)
        # A household identifier is a value. Its count is not.
        self.assertNotIn("1001", text)

    def test_a_missing_value_is_counted_for_numbers_and_text(self):
        import pandas as pd

        frame = pd.DataFrame({"a": [1.0, None, 3.0], "b": ["x", " ", None]})
        self.assertEqual(1, key_tools.column_profile(frame, "a")["missing"])
        self.assertEqual(2, key_tools.column_profile(frame, "b")["missing"])


if __name__ == "__main__":
    unittest.main()

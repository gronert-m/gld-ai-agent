"""The steps of reference_reader: the reference do-file into one record for each block.

Every survey, file, column, label, line and number in these tests is invented.
The do-files are invented text, and a fake open_dataset gives names and
storage only. No model call and no network call happen, and no test writes a
file.

Each step is tested in both directions. A correct do-file gives the right
fields, and a changed do-file gives the flag or the field that the rule names.

The last tests read three real GLD do-files of this computer, when they are
there. They read code only. The raw columns of those tests are invented from
the do-file, because the raw files are not on this computer.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import reference_reader as reference  # noqa: E402
import reference_reader_fixtures as fx  # noqa: E402

READ_TEXT = fx.text(
    'use "LFS_2019.dta", clear',
    "gen nace2 = string(q30)",
    'merge m:1 nace2 using "nace_isic.dta", keep(master match) nogen',
    "drop if q21 == 9",
    "keep if region == 4",
    "*<_year_>",
    "\tgen int year = 2019",
    "*</_year_>",
    "*<_lstatus_>",
    "\tgen byte lstatus = 1 if q21 == 1",
    "\treplace lstatus = 2 if q22 == 1 & `labour_ok' == 1",
    "\tkeep if q23 != 7",
    '\tlabel var lstatus "Labor status in 2019"',
    "*</_lstatus_>",
    "*<_industrycat_isic_>",
    "\tgen industrycat_isic = isic4 if q21 == 1",
    "\treplace industrycat_isic = q31x if q24 == 1",
    "*</_industrycat_isic_>",
    "*<_unitwage_>",
    "\tgen unitwage = .",
    "*</_unitwage_>")
READ_GLD = ["year", "lstatus", "industrycat_isic", "unitwage", "empstat"]
READ_COLUMNS = ["q21", "q22", "q23", "q24", "q30", "region"]
READ_FILES = [fx.data_file(fx.RAW_FILE), fx.data_file("nace_isic.dta", 3, "merge")]
READ_RAW = {fx.RAW_FILE: READ_COLUMNS, "nace_isic.dta": ["nace2", "isic4"]}
READ_HARMONIZED = {"year": "number", "lstatus": "number", "industrycat_isic": "text",
                   "unitwage": "number", "empstat": "number", "region_local": "number"}


class TestReadDoFile(unittest.TestCase):
    """intake.read_reference_do_file"""

    def _pairs(self, files=None):
        folder, reader, fake = fx.build(READ_TEXT, READ_COLUMNS, READ_GLD, READ_HARMONIZED,
                                        files=files or READ_FILES, raw=READ_RAW)
        return reference.read_do_file(folder, reader=reader), fake

    def test_each_block_gets_its_lines_inputs_and_facts(self):
        pairs, _ = self._pairs()
        self.assertEqual([pair["gld_variable"] for pair in pairs],
                         ["year", "lstatus", "industrycat_isic", "unitwage", "empstat"])
        lstatus = fx.pair_of(pairs, "lstatus")
        start = fx.at(READ_TEXT, "*<_lstatus_>")
        self.assertEqual(lstatus["block_lines"], [[start, start + 5]])
        rows = {row["name"]: row for row in lstatus["source_variables"]}
        self.assertEqual(set(rows), {"q21", "q22", "q23"})
        self.assertEqual((rows["q21"]["role"], rows["q22"]["role"], rows["q23"]["role"]),
                         ("value", "value", "condition"))
        self.assertEqual(rows["q21"]["data_file"], fx.RAW_FILE)
        self.assertEqual(lstatus["macros"], ["labour_ok"])
        self.assertEqual(lstatus["row_filter_lines"], [fx.at(READ_TEXT, "keep if q23")])
        self.assertEqual(lstatus["sample_rule_lines"], [fx.at(READ_TEXT, "drop if q21")])
        # The year in the label line is text, so it is no reference-year line.
        self.assertEqual(lstatus["reference_year_lines"], [])
        self.assertEqual(lstatus["flags"], [])
        self.assertFalse(lstatus["missing_only"])
        self.assertEqual(fx.pair_of(pairs, "year")["reference_year_lines"],
                         [fx.at(READ_TEXT, "gen int year = 2019")])
        isic = fx.pair_of(pairs, "industrycat_isic")
        self.assertEqual(isic["lookups"], ["isic4"])
        self.assertEqual(isic["unknown_names"], ["q31x"])
        self.assertTrue(fx.pair_of(pairs, "unitwage")["missing_only"])

    def test_a_harmonized_gld_variable_with_no_block_gets_a_flag(self):
        pairs, fake = self._pairs()
        empstat = fx.pair_of(pairs, "empstat")
        self.assertFalse(empstat["has_block"])
        self.assertNotIn("block_lines", empstat)
        self.assertEqual(empstat["flags"], [
            "The reference harmonized .dta has empstat, but the reference do-file has "
            "no block for it."])
        # A harmonized column that is not a GLD variable gets no pair, and a
        # variable with a block gets no flag.
        self.assertNotIn("region_local", [pair["gld_variable"] for pair in pairs])
        self.assertTrue(all(pair["flags"] == [] for pair in pairs if pair["has_block"]))
        self.assertIn(fx.HARMONIZED, fake.opened)

    def test_a_raw_file_that_code_did_not_find_leaves_its_names_unplaced(self):
        files = [fx.data_file(fx.RAW_FILE, found=False), READ_FILES[1]]
        pairs, _ = self._pairs(files)
        lstatus = fx.pair_of(pairs, "lstatus")
        self.assertEqual(lstatus["source_variables"], [])
        self.assertEqual(set(lstatus["unknown_names"]), {"q21", "q22", "q23"})


PLACE_TEXT = fx.text(
    'use "LFS_2019.dta", clear',
    "gen teen = age < 20",
    "*<_wave_>",
    "\tgen wave = 1 if age >= 0",
    "*</_wave_>",
    "*<_age_>",
    "\treplace age = . if age > 98",
    "*</_age_>",
    "gen adult = age >= 15",
    "*<_lstatus_>",
    "\tgen byte lstatus = 1 if q21 == 1 & adult == 1",
    "\treplace lstatus = 2 if age < 15",
    "*</_lstatus_>",
    "*<_empstat_>",
    "\tgen byte empstat = 1 if teen == 0 & q25 == 1",
    "*</_empstat_>")
PLACE_GLD = ["wave", "age", "lstatus", "empstat"]


class TestPlaceNames(unittest.TestCase):
    """intake.place_names_by_position"""

    def setUp(self):
        self.folder, self.reader, _ = fx.build(
            PLACE_TEXT, ["age", "q21", "q25"], PLACE_GLD,
            {name: "number" for name in PLACE_GLD})
        self.read = reference.read_do_file(self.folder, reader=self.reader)
        self.placed = reference.place_names(self.read, self.folder, reader=self.reader)

    def test_a_name_that_an_earlier_block_made_is_a_gld_parent(self):
        before = fx.pair_of(self.read, "lstatus")
        # Before this step a raw column won, and lstatus lost its GLD parent.
        self.assertIn("age", [row["name"] for row in before["source_variables"]])
        self.assertEqual(before["gld_parents"], [])
        after = fx.pair_of(self.placed, "lstatus")
        self.assertEqual([row["name"] for row in after["source_variables"]], ["q21"])
        self.assertEqual(after["gld_parents"], ["age"])

    def test_a_name_read_before_the_block_that_made_it_stays_raw(self):
        wave = fx.pair_of(self.placed, "wave")
        self.assertEqual([row["name"] for row in wave["source_variables"]], ["age"])
        self.assertEqual(wave["gld_parents"], [])
        # teen is made before the age block, so it reads the raw age.
        empstat = fx.pair_of(self.placed, "empstat")
        rows = {row["name"]: row for row in empstat["source_variables"]}
        self.assertEqual(rows["age"]["role"], "helper")
        self.assertEqual(rows["age"]["via"], "teen")
        self.assertEqual(empstat["gld_parents"], [])

    def test_the_step_does_not_change_its_input(self):
        self.assertIn("age", [row["name"] for row in
                              fx.pair_of(self.read, "lstatus")["source_variables"]])


class TestOwnNameInput(unittest.TestCase):
    """intake.place_names_by_position: a raw column with the name of its own
    GLD variable, for example a raw age read by the age block."""

    def pairs(self, block: list[str], columns: list[str], gld=("age",), before=(),
              upto="place_names"):
        variable = gld[-1]
        do_text = fx.text('use "LFS_2019.dta", clear', *before, f"*<_{variable}_>",
                          *[f"\t{line}" for line in block], f"*</_{variable}_>")
        folder, reader, _ = fx.build(do_text, columns, list(gld),
                                     {name: "number" for name in gld})
        return do_text, fx.run(folder, reader, upto)

    def own(self, pairs, variable):
        rows = fx.pair_of(pairs, variable)["source_variables"]
        return next((row for row in rows if row["name"] == variable), None)

    def test_a_block_that_cleans_its_own_raw_column_reads_it_as_a_value(self):
        _text, pairs = self.pairs(["replace age = . if age > 98"], ["age"])
        self.assertEqual(self.own(pairs, "age"),
                         {"name": "age", "role": "value", "main": True,
                          "data_file": fx.RAW_FILE})
        # The block keeps the raw values of the other rows, so it sets more
        # than missing values.
        self.assertFalse(fx.pair_of(pairs, "age")["missing_only"])

    def test_the_first_step_still_leaves_the_name_out(self):
        _text, pairs = self.pairs(["replace age = . if age > 98"], ["age"],
                                  upto="read_do_file")
        self.assertIsNone(self.own(pairs, "age"))

    def test_a_rename_and_a_recode_read_the_own_raw_column(self):
        for block in (["rename age age_raw", "gen age = age_raw"],
                      ["recode age (99 = .)"], ["destring age, replace"],
                      ["mvdecode age, mv(99)"]):
            with self.subTest(block=block):
                _text, pairs = self.pairs(block, ["age"])
                self.assertEqual(self.own(pairs, "age")["role"], "value")

    def test_the_role_comes_from_the_line_that_reads_it_first(self):
        _text, pairs = self.pairs(["gen byte too_old = 1 if age > 98", "drop age",
                                   "gen age = Age_years if too_old != 1"],
                                  ["age", "Age_years"])
        self.assertEqual(self.own(pairs, "age")["role"], "condition")
        self.assertFalse(fx.pair_of(pairs, "age")["missing_only"])
        # A condition read alone does not give the value, so a block that
        # then sets only missing values stays missing_only.
        _text, pairs = self.pairs(["gen byte too_old = 1 if age > 98", "drop age",
                                   "gen age = ."], ["age"])
        self.assertEqual(self.own(pairs, "age")["role"], "condition")
        self.assertTrue(fx.pair_of(pairs, "age")["missing_only"])

    def test_a_block_that_makes_the_column_first_has_no_own_input(self):
        _text, pairs = self.pairs(["capture drop age", "gen age = Age_years",
                                   "replace age = . if age > 98"], ["age", "Age_years"])
        self.assertIsNone(self.own(pairs, "age"))
        self.assertEqual([row["name"] for row in
                          fx.pair_of(pairs, "age")["source_variables"]], ["Age_years"])

    def test_a_name_that_no_raw_file_holds_is_no_input(self):
        _text, pairs = self.pairs(["gen age = Age_years", "replace age = . if age > 98"],
                                  ["Age_years"])
        self.assertIsNone(self.own(pairs, "age"))

    def test_a_name_that_an_earlier_block_made_is_no_raw_input(self):
        _text, pairs = self.pairs(["replace age = . if age > 98"], ["age", "Age_years"],
                                  gld=("wave", "age"),
                                  before=["*<_wave_>", "\tgen wave = 1",
                                          "\tgen age = Age_years", "*</_wave_>"])
        self.assertIsNone(self.own(pairs, "age"))

    def test_a_block_that_keeps_its_own_raw_column_reads_it_as_a_value(self):
        # A block with only label lines, or with no line, keeps the raw
        # column as the GLD value. No line of the block makes the column.
        for block in (['label var age "Age of the person"'],
                      ['label define lblage 99 "Not stated"', "label values age lblage"],
                      []):
            with self.subTest(block=block):
                _text, pairs = self.pairs(block, ["age"])
                pair = fx.pair_of(pairs, "age")
                self.assertEqual(pair["source_variables"],
                                 [{"name": "age", "role": "value", "main": True,
                                   "data_file": fx.RAW_FILE}])
                self.assertFalse(pair["missing_only"])

    def test_a_block_that_keeps_a_name_that_no_raw_file_holds_has_no_input(self):
        # A line outside the blocks makes year and weight, and no raw file
        # holds them. The blocks only label them, so they keep no input.
        for variable, before in (("year", "gen int year = 2019"),
                                 ("weight", "gen weight = wgt")):
            for block in ([f'label var {variable} "Invented label"'], []):
                with self.subTest(variable=variable, block=block):
                    _text, pairs = self.pairs(block, ["wgt"], gld=(variable,),
                                              before=[before], upto="find_input_changes")
                    pair = fx.pair_of(pairs, variable)
                    self.assertEqual(pair["source_variables"], [])
                    self.assertEqual(pair["input_change_lines"], [])

    def test_a_line_before_the_block_that_changes_the_own_column_is_carried(self):
        do_text, pairs = self.pairs(["replace age = . if age > 98"], ["age"],
                                    before=["replace age = . if age == 999"],
                                    upto="find_input_changes")
        self.assertEqual(fx.pair_of(pairs, "age")["input_change_lines"],
                         [{"line": fx.at(do_text, "age == 999"), "input": "age",
                           "command": "replace"}])


LATER_TEXT = fx.text(
    'use "LFS_2019.dta", clear',
    "*<_minlaborage_>",
    "\tgen minlaborage = 15",
    "*</_minlaborage_>",
    "*<_lstatus_>",
    "\tgen byte lstatus = 1 if q21 == 1",
    "*</_lstatus_>",
    "*<_industry_orig_>",
    "\tgen industry_orig = q30",
    "*</_industry_orig_>",
    "*<_nlfreason_>",
    "\tgen byte nlfreason = q40 if lstatus == 3",
    "*</_nlfreason_>",
    "replace lstatus = 3 if missing(lstatus) & q22 == 2",
    'local lab_vars "lstatus industry_orig nlfreason"',
    "foreach v of local lab_vars {",
    "\tcap confirm numeric variable `v'",
    "\tif _rc == 0 { // is indeed numeric",
    "\t\treplace `v' = . if ( age < minlaborage & !missing(age) )",
    "\t}",
    "\telse { // is not",
    '\t\treplace `v\' = "" if ( age < minlaborage & !missing(age) )',
    "\t}",
    "}")
LATER_GLD = ["minlaborage", "lstatus", "industry_orig", "nlfreason"]


class TestLaterLines(unittest.TestCase):
    """intake.keep_cleanup_branch"""

    def setUp(self):
        storage = {"minlaborage": "number", "lstatus": "number", "industry_orig": "text"}
        self.folder, self.reader, _ = fx.build(LATER_TEXT, ["q21", "q22", "q30", "q40", "age"],
                                               LATER_GLD, storage)
        self.pairs = fx.run(self.folder, self.reader, "later_lines")
        self.number = fx.at(LATER_TEXT, "replace `v' = . if")
        self.text = fx.at(LATER_TEXT, 'replace `v\' = "" if')

    def test_a_numeric_variable_keeps_the_numeric_branch(self):
        lstatus = fx.pair_of(self.pairs, "lstatus")
        self.assertEqual(lstatus["later_lines"],
                         [fx.at(LATER_TEXT, "replace lstatus = 3"), self.number])
        self.assertEqual(lstatus["left_out_cleanup_lines"], [self.text])
        self.assertEqual(lstatus["flags"], [])

    def test_a_text_variable_keeps_the_string_branch(self):
        industry = fx.pair_of(self.pairs, "industry_orig")
        self.assertEqual(industry["later_lines"], [self.text])
        self.assertEqual(industry["left_out_cleanup_lines"], [self.number])

    def test_a_variable_with_no_storage_leaves_out_both_branches_with_a_flag(self):
        nlfreason = fx.pair_of(self.pairs, "nlfreason")
        self.assertEqual(nlfreason["later_lines"], [])
        self.assertEqual(nlfreason["left_out_cleanup_lines"], [self.number, self.text])
        self.assertEqual(nlfreason["flags"], [
            f"The reference harmonized .dta does not have nlfreason, so code leaves out "
            f"both branches of the cleanup loop at lines {self.number} and {self.text}. The "
            "target template runs its own cleanup."])

    def test_an_all_missing_variable_with_no_storage_gets_no_flag(self):
        do_text = LATER_TEXT.replace("gen byte nlfreason = q40 if lstatus == 3",
                                     "gen byte nlfreason = .")
        folder, reader, _ = fx.build(do_text, ["q21", "q22", "q30", "age"], LATER_GLD,
                                     {"lstatus": "number", "industry_orig": "text"})
        nlfreason = fx.pair_of(fx.run(folder, reader, "later_lines"), "nlfreason")
        self.assertTrue(nlfreason["missing_only"])
        self.assertEqual(nlfreason["left_out_cleanup_lines"], [self.number, self.text])
        self.assertEqual(nlfreason["flags"], [])

    def test_a_variable_with_no_later_line_has_empty_lists(self):
        minlaborage = fx.pair_of(self.pairs, "minlaborage")
        self.assertEqual((minlaborage["later_lines"], minlaborage["left_out_cleanup_lines"]),
                         ([], []))

    def test_the_old_reader_keeps_both_branches(self):
        """The evidence for the step: Logic.later_lines gives both branches."""
        numbers = [line.number for line in self.reader.later_lines("lstatus")]
        self.assertIn(self.number, numbers)
        self.assertIn(self.text, numbers)


CROSS_TEXT = fx.text(
    'use "LFS_2019.dta", clear',
    "*<_hhid_>",
    "\tgen hhid = string(hh_no)",
    "\treplace weight = weight * 4",
    "*</_hhid_>",
    "*<_weight_>",
    "\treplace weight = weight / 4",
    "*</_weight_>",
    "*<_lstatus_>",
    "\tgen byte lstatus = 1 if q21 == 1",
    "\treplace lstatus = 2 if q21 == 2",
    "*</_lstatus_>",
    "*<_empstat_>",
    "\treplace q25 = q25 + 1 if q25 >= 3",
    "\tgen byte empstat = q25 if lstatus == 1",
    "\tgen tmp_emp = q26",
    "*</_empstat_>",
    "*<_nlfreason_>",
    "\tgen byte nlfreason = q40 if lstatus == 3",
    "\treplace lstatus = 3 if q40 == 5",
    "\treplace lstatus = . if q40 == 9",
    "\treplace weight = . if q40 == 8",
    "\tgen lstatus_year = .",
    "\tforeach v in empstat ocusec {",
    "\t\treplace `v' = . if q40 == 7",
    "\t}",
    "*</_nlfreason_>",
    "*<_ocusec_>",
    "\tgen byte ocusec = 1 if q25 == 5",
    "*</_ocusec_>",
    "replace empstat = 5 if q27 == 1",
    "recode empstat q27 (9 = .)")
CROSS_GLD = ["hhid", "weight", "lstatus", "empstat", "nlfreason", "lstatus_year", "ocusec"]


class TestFindCrossWrites(unittest.TestCase):
    """intake.find_cross_writes"""

    def setUp(self):
        storage = {name: "number" for name in CROSS_GLD if name not in ("hhid", "lstatus_year")}
        self.folder, self.reader, _ = fx.build(
            CROSS_TEXT, ["hh_no", "weight", "q21", "q25", "q26", "q27", "q40"], CROSS_GLD,
            storage)
        self.pairs = fx.run(self.folder, self.reader, "find_cross_writes")

    def line(self, piece):
        return fx.at(CROSS_TEXT, piece)

    def test_a_block_line_that_writes_another_gld_variable_is_recorded_both_ways(self):
        loop = self.line("replace `v' = . if q40 == 7")
        nlfreason = fx.pair_of(self.pairs, "nlfreason")
        self.assertEqual(nlfreason["cross_writes"], [
            {"line": self.line("replace lstatus = 3"), "gld_variable": "lstatus"},
            {"line": self.line("replace lstatus = ."), "gld_variable": "lstatus"},
            {"line": self.line("replace weight = ."), "gld_variable": "weight"},
            {"line": self.line("gen lstatus_year"), "gld_variable": "lstatus_year"},
            {"line": loop, "gld_variable": "empstat"},
            {"line": loop, "gld_variable": "ocusec"}])
        self.assertEqual(fx.pair_of(self.pairs, "lstatus")["cross_writers"], [
            {"line": self.line("replace lstatus = 3"), "writer": "nlfreason"},
            {"line": self.line("replace lstatus = ."), "writer": "nlfreason"}])
        self.assertEqual(fx.pair_of(self.pairs, "weight")["cross_writers"],
                         [{"line": self.line("replace weight = ."), "writer": "nlfreason"}])
        self.assertEqual(fx.pair_of(self.pairs, "ocusec")["cross_writers"],
                         [{"line": loop, "writer": "nlfreason"}])

    def test_a_line_that_writes_only_a_missing_value_is_a_cross_write(self):
        """compare_logic._fills is False for this line, but it changes lstatus."""
        import compare_logic

        item = self.reader.by_number[self.line("replace lstatus = .")]
        self.assertFalse(compare_logic._fills(item, "lstatus"))
        self.assertIn({"line": item.line.number, "writer": "nlfreason"},
                      fx.pair_of(self.pairs, "lstatus")["cross_writers"])

    def test_a_written_gld_variable_with_no_block_gets_a_pair_and_a_flag(self):
        year = fx.pair_of(self.pairs, "lstatus_year")
        self.assertFalse(year["has_block"])
        self.assertEqual(year["cross_writers"],
                         [{"line": self.line("gen lstatus_year"), "writer": "nlfreason"}])
        self.assertEqual(len(year["flags"]), 1)

    def test_raw_writes_hold_the_block_lines_and_kept_later_lines(self):
        self.assertEqual(fx.pair_of(self.pairs, "hhid")["raw_writes"],
                         [{"line": self.line("replace weight = weight * 4"), "column": "weight"}])
        self.assertEqual(fx.pair_of(self.pairs, "hhid")["cross_writes"], [])
        self.assertEqual(fx.pair_of(self.pairs, "empstat")["raw_writes"], [
            {"line": self.line("replace q25 = q25 + 1"), "column": "q25"},
            {"line": self.line("recode empstat q27"), "column": "q27"}])

    def test_lines_that_are_no_cross_write(self):
        # A block writes its own variable, a helper, or a line outside every block.
        self.assertEqual(fx.pair_of(self.pairs, "weight")["cross_writes"], [])
        self.assertEqual(fx.pair_of(self.pairs, "weight")["raw_writes"], [])
        self.assertEqual(fx.pair_of(self.pairs, "empstat")["cross_writes"], [])
        writers = [row["writer"] for row in fx.pair_of(self.pairs, "empstat")["cross_writers"]]
        self.assertEqual(writers, ["nlfreason"])
        self.assertEqual(fx.pair_of(self.pairs, "lstatus")["cross_writes"], [])


CHANGE_TEXT = fx.text(
    'use "LFS_2019.dta", clear',
    "mvdecode q41 q42, mv(99)",
    "replace d_mes = . if d_mes == 4 | d_mes == 5 | d_mes == 12",
    "drop if q25 == 9",
    "replace q99 = 0",
    "*<_int_month_>",
    "\tgen int_month = d_mes",
    "*</_int_month_>",
    "recode q28 (7 = 1)",
    "replace q26 = 2 if q28 == 1 & q29 != 2019 & `wave_ok'",
    "recode q25 (3=2)",
    "destring q26, replace",
    "rename q27 q27b",
    "foreach v in q41 q43 {",
    "\treplace `v' = . if `v' == 98",
    "}",
    "*<_empstat_>",
    "\tgen byte empstat = 1 if q25 == 1",
    "\treplace empstat = 2 if q26 == 1 | q27b == 1",
    "\treplace empstat = 3 if q41 == 1",
    "\treplace q30 = 0 if missing(q30)",
    "*</_empstat_>",
    "*<_ocusec_>",
    "\tgen byte ocusec = 1 if q30 == 1",
    "*</_ocusec_>",
    "*<_whours_>",
    "\tgen whours = q32 if q31 != 2",
    "*</_whours_>",
    "recode q31 (9 = .)",
    "recode q32 (9 = .)",
    "replace whours = . if q31 == 2")
CHANGE_GLD = ["int_month", "empstat", "ocusec", "whours"]
CHANGE_COLUMNS = ["d_mes", "q25", "q26", "q27", "q28", "q29", "q30", "q31", "q32", "q41",
                  "q42", "q43", "q99"]


class TestFindInputChanges(unittest.TestCase):
    """intake.find_input_change_lines"""

    def setUp(self):
        self.folder, self.reader, _ = fx.build(CHANGE_TEXT, CHANGE_COLUMNS, CHANGE_GLD,
                                               {name: "number" for name in CHANGE_GLD})
        self.pairs = fx.run(self.folder, self.reader, "find_input_changes")

    def line(self, piece):
        return fx.at(CHANGE_TEXT, piece)

    def test_a_line_before_the_block_that_changes_an_input(self):
        self.assertEqual(fx.pair_of(self.pairs, "int_month")["input_change_lines"], [
            {"line": self.line("replace d_mes"), "input": "d_mes", "command": "replace"}])

    def test_each_kind_of_line_that_changes_an_input_of_empstat(self):
        rows = fx.pair_of(self.pairs, "empstat")["input_change_lines"]
        self.assertEqual(rows, [
            {"line": self.line("mvdecode"), "input": "q41", "command": "mvdecode"},
            {"line": self.line("recode q28"), "input": "q28", "command": "recode"},
            {"line": self.line("replace q26 = 2"), "input": "q26", "command": "replace"},
            {"line": self.line("recode q25"), "input": "q25", "command": "recode"},
            {"line": self.line("destring q26"), "input": "q26", "command": "destring"},
            {"line": self.line("replace `v' = ."), "input": "q41", "command": "replace"}])

    def test_the_names_of_an_added_line_join_the_pair(self):
        empstat = fx.pair_of(self.pairs, "empstat")
        rows = {row["name"]: row for row in empstat["source_variables"]}
        self.assertEqual((rows["q28"]["role"], rows["q28"]["main"]), ("condition", True))
        self.assertEqual(rows["q29"]["data_file"], fx.RAW_FILE)
        self.assertIn("wave_ok", empstat["macros"])
        self.assertEqual(empstat["reference_year_lines"], [self.line("replace q26 = 2")])
        self.assertEqual(empstat["sample_rule_lines"], [self.line("drop if q25")])

    def test_a_line_inside_another_block_counts_with_its_block(self):
        self.assertEqual(fx.pair_of(self.pairs, "ocusec")["input_change_lines"], [
            {"line": self.line("replace q30 = 0"), "input": "q30", "command": "replace",
             "in_block": "empstat"}])

    def test_a_line_after_the_block_counts_only_before_a_later_line_that_reads_it(self):
        whours = fx.pair_of(self.pairs, "whours")
        self.assertEqual(whours["later_lines"], [self.line("replace whours = .")])
        self.assertEqual(whours["input_change_lines"], [
            {"line": self.line("recode q31"), "input": "q31", "command": "recode"}])

    def test_lines_that_change_no_input(self):
        lines = {row["line"] for pair in self.pairs for row in pair.get("input_change_lines", [])}
        # A sample rule, a rename to a new name, a column that no block reads,
        # a loop member that no block reads and a line after the block that
        # no later line needs.
        for piece in ("drop if q25", "rename q27", "replace q99", "recode q32"):
            with self.subTest(line=piece):
                self.assertNotIn(self.line(piece), lines)


HELPER_TEXT = fx.text(
    'use "LFS_2019.dta", clear',
    "gen worked = q21 == 1 | q22 == 1",
    "replace worked = 0 if q23 == `no_work'",
    "*<_age_>",
    "\tgen age = s1q3",
    "*</_age_>",
    "gen adult = age >= 15 if q24 != 2019",
    "*<_lstatus_>",
    "\tgen byte active = q21 == 1",
    "\tgen byte lstatus = 1 if worked == 1 & adult == 1",
    "*</_lstatus_>",
    "*<_potential_lf_>",
    "\tgen byte potential_lf = 1 if active == 0 & q50 == 1",
    "*</_potential_lf_>",
    "gen inq = q60 == 1",
    "replace q61 = 2 if inq == 1",
    "*<_nlfreason_>",
    "\tgen byte nlfreason = q61",
    "*</_nlfreason_>")
HELPER_GLD = ["age", "lstatus", "potential_lf", "nlfreason"]


class TestPlaceHelpers(unittest.TestCase):
    """intake.place_helpers"""

    def setUp(self):
        self.folder, self.reader, _ = fx.build(
            HELPER_TEXT, ["q21", "q22", "q23", "q24", "s1q3", "q50", "q60", "q61"],
            HELPER_GLD, {name: "number" for name in HELPER_GLD})
        self.pairs = fx.run(self.folder, self.reader)

    def line(self, piece):
        return fx.at(HELPER_TEXT, piece)

    def test_a_helper_made_outside_every_block(self):
        lstatus = fx.pair_of(self.pairs, "lstatus")
        self.assertEqual(lstatus["helpers"], [
            {"name": "worked", "lines": [self.line("gen worked"), self.line("replace worked")],
             "position": "outside_blocks", "reads_gld": []},
            {"name": "adult", "lines": [self.line("gen adult")],
             "position": "outside_blocks", "reads_gld": ["age"]}])
        # The copied text carries the helper lines, so their macro and year
        # literal join the pair.
        self.assertIn("no_work", lstatus["macros"])
        self.assertEqual(lstatus["reference_year_lines"], [self.line("gen adult")])

    def test_a_helper_made_inside_another_block(self):
        self.assertEqual(fx.pair_of(self.pairs, "potential_lf")["helpers"], [
            {"name": "active", "lines": [self.line("gen byte active")],
             "position": "inside_block", "made_in_block": "lstatus", "reads_gld": []}])

    def test_a_helper_that_an_input_change_line_reads(self):
        nlfreason = fx.pair_of(self.pairs, "nlfreason")
        self.assertEqual(nlfreason["input_change_lines"], [
            {"line": self.line("replace q61"), "input": "q61", "command": "replace"}])
        self.assertEqual(nlfreason["helpers"], [
            {"name": "inq", "lines": [self.line("gen inq")], "position": "outside_blocks",
             "reads_gld": []}])
        rows = {row["name"]: row for row in nlfreason["source_variables"]}
        self.assertEqual((rows["q60"]["role"], rows["q60"]["via"]), ("helper", "inq"))

    def test_a_pair_with_no_helper(self):
        # active is made in the lstatus block itself, so it is no helper there.
        self.assertEqual(fx.pair_of(self.pairs, "age")["helpers"], [])
        self.assertNotIn("active", [row["name"] for row in
                                    fx.pair_of(self.pairs, "lstatus")["helpers"]])


@unittest.skipUnless(fx.GMB_2018.is_file() and fx.GMB_2023.is_file(),
                     "The GMB do-files are not on this computer.")
class TestRealGambiaFiles(unittest.TestCase):
    """The GMB 2018 and 2023 do-files, read as text only."""

    def test_both_files_read_into_valid_pairs(self):
        for path, year in ((fx.GMB_2018, 2018), (fx.GMB_2023, 2023)):
            with self.subTest(year=year):
                folder, reader = fx.real_folder(path, year)
                pairs = fx.run(folder, reader)
                self.assertEqual(sum(pair["has_block"] for pair in pairs), len(reader.blocks))
                lstatus = fx.pair_of(pairs, "lstatus")
                industry = fx.pair_of(pairs, "industry_orig")
                self.assertEqual(len(lstatus["left_out_cleanup_lines"]), 1)
                self.assertEqual(lstatus["left_out_cleanup_lines"], industry["later_lines"])
                self.assertEqual(industry["left_out_cleanup_lines"], lstatus["later_lines"][-1:])
                self.assertIn(fx.at(path.read_text(encoding="utf-8", errors="replace"),
                                    "gen int year = "),
                              fx.pair_of(pairs, "year")["reference_year_lines"])

    def test_a_raw_age_column_does_not_hide_the_gld_parent(self):
        folder, reader = fx.real_folder(fx.GMB_2018, 2018, extra_columns=("age",))
        pairs = reference.read_do_file(folder, reader=reader)
        self.assertIn("age", [row["name"] for row in
                              fx.pair_of(pairs, "lstatus")["source_variables"]])
        placed = reference.place_names(pairs, folder, reader=reader)
        lstatus = fx.pair_of(placed, "lstatus")
        self.assertNotIn("age", [row["name"] for row in lstatus["source_variables"]])
        self.assertIn("age", lstatus["gld_parents"])

    def test_with_no_raw_file_every_raw_name_is_unplaced(self):
        folder, reader = fx.real_folder(fx.GMB_2018, 2018, with_columns=False)
        pairs = fx.run(folder, reader)
        self.assertTrue(all(pair.get("source_variables", []) == [] for pair in pairs))
        self.assertTrue(any(pair.get("unknown_names") for pair in pairs))


@unittest.skipUnless(fx.MEX_2005.is_file(), "The MEX 2005 do-file is not on this computer.")
class TestRealMexicoFile(unittest.TestCase):
    """The MEX 2005 do-file, read as text only. Line 150 sets d_mes to missing
    for the codes 4, 5 and 12, and the int_month block reads d_mes."""

    @classmethod
    def setUpClass(cls):
        cls.text = fx.MEX_2005.read_text(encoding="utf-8", errors="replace")
        folder, reader = fx.real_folder(fx.MEX_2005, 2005)
        cls.pairs = fx.run(folder, reader)

    def test_the_month_line_is_an_input_change_line_of_int_month(self):
        line = fx.at(self.text, "replace d_mes=. if d_mes == 4")
        self.assertEqual(line, 150)
        self.assertEqual(fx.pair_of(self.pairs, "int_month")["input_change_lines"],
                         [{"line": 150, "input": "d_mes", "command": "replace"}])

    def test_the_wmonths_block_writes_two_other_gld_variables(self):
        wmonths = fx.pair_of(self.pairs, "wmonths")
        self.assertEqual(wmonths["cross_writes"], [
            {"line": fx.at(self.text, "replace wage_no_compen=. if wmonths==0"),
             "gld_variable": "wage_no_compen"},
            {"line": fx.at(self.text, "replace unitwage=. if wmonths==."),
             "gld_variable": "unitwage"}])
        self.assertEqual(fx.pair_of(self.pairs, "unitwage")["cross_writers"],
                         [{"line": wmonths["cross_writes"][1]["line"], "writer": "wmonths"}])


if __name__ == "__main__":
    unittest.main()

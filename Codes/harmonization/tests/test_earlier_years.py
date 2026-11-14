"""Tests of the earlier GLD years in the [s] card agent (earlier_years.py).

Added (2026-10-06, earlier years). Owner, 2026-10-06: "we need to have an
agent that can look at previous GLD years for that country, and so if we
ask, how did it harmonize in that year, then we can determine... so we can
look at the do file, and it can run a variable profile to determine waht
the variable is...". The cases are the seven of section 5.4 of
earlier-years-DESIGN.md.

Every folder, do-file, column, code, label and count in here is invented
and modeled on the GEO folders. No model call and no network call happen:
the runners are scripted. (C) marks a test that a check stops a fault, (W)
a test that correct work gets through.

CHANGED (2026-10-08, no word triggers). Owner, 2026-10-08: "Agree let th
emodel judge by meaning not word rules. please no word triggers...". Code
reads no word of the person's message: EarlierYears.asks, first_call,
named_variable, the field earlier_year (ey.PART) and the refusal
NOT_ASKED_EARLIER are gone. [s] offers the tool on every message when a
year is in reach, and the agent calls it. Each changed test says what it
asserted before.
"""
from __future__ import annotations

import itertools
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any
import unittest
from unittest import mock

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import earlier_years as ey  # noqa: E402
import readiness_chat  # noqa: E402
import section_session  # noqa: E402
import stored_compare  # noqa: E402
import test_card_conversation as conversation_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402

CURRENT = "TST_2024_LFS"
RULES = conversation_tests.RULES
# CHANGED (2026-10-08, no word triggers): ey.PART is gone. The tests use its
# old value to assert that no opening holds the first look-up now.
OLD_PART = "earlier_year"


# ---------------------------------------------------------------------------
# the invented folders
# ---------------------------------------------------------------------------


def write_dta(path: Path, columns: dict, *, labels=None, value_labels=None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(pd.DataFrame(columns), str(path),
                         column_labels=labels or {},
                         variable_value_labels=value_labels or {})
    return path


def make_year(root: Path, name: str, *, versions=("V01",), do_text: str | None = None,
              data: dict[str, dict] | None = None, master: str = "V01") -> Path:
    """One survey folder: the raw master with its Data/Stata files, and one
    GLD folder for each version. The do-file goes into the newest one;
    the older ones get an invented do-file that says OLD VERSION."""
    container = root / name
    stata = container / f"{name}_{master}_M" / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    for file_name, columns in (data or {}).items():
        write_dta(stata / file_name, columns.get("columns", columns),
                  labels=columns.get("labels") if "columns" in columns else None,
                  value_labels=columns.get("value_labels") if "columns" in columns else None)
    for index, version in enumerate(versions):
        harmonized = container / f"{name}_{master}_M_{version}_A_GLD"
        programs = harmonized / "Programs"
        programs.mkdir(parents=True, exist_ok=True)
        newest = index == len(versions) - 1
        text = do_text if newest else "* OLD VERSION\n"
        if text is not None:
            (programs / f"{harmonized.name}_ALL.do").write_text(text, encoding="utf-8")
    return container


SIMPLE_DO = """* Invented do-file of {name} for the tests.
local path_in_stata "C:/invented/Data/Stata"
use "`path_in_stata'/TST_MAIN.dta", clear

*<_lstatus_>
	gen byte lstatus=.
	replace lstatus=1 if A1==1
	replace lstatus=3 if lstatus==.
*</_lstatus_>
"""

MAIN = {"columns": {"UID": [1, 2, 3, 4], "A1": [1, 2, 1, 2]},
        "labels": {"A1": "Worked last week"},
        "value_labels": {"A1": {1: "Yes", 2: "No"}}}


def country(root: Path) -> Path:
    """The invented country folder of test 1: TST 2024 (today), TST 2023
    with two GLD versions, TST 2022, TST 2021, a link to a TST 2020 folder,
    a hidden TST 2019 folder, the HIES survey of 2021 and a GEO survey."""
    current = make_year(root, CURRENT, do_text="* ANSWER KEY OF 2024\n",
                        data={"TST_MAIN.dta": MAIN})
    for year in (2023, 2022, 2021):
        make_year(root, f"TST_{year}_LFS", do_text=SIMPLE_DO.format(name=year),
                  data={"TST_MAIN.dta": MAIN},
                  versions=("V01", "V02") if year == 2023 else ("V01",))
    elsewhere = root.parent / f"{root.name}-elsewhere"
    make_year(elsewhere, "TST_2020_LFS", do_text=SIMPLE_DO.format(name=2020),
              data={"TST_MAIN.dta": MAIN})
    os.symlink(elsewhere / "TST_2020_LFS", root / "TST_2020_LFS")
    make_year(root / ".hidden", "TST_2019_LFS", do_text=SIMPLE_DO.format(name=2019))
    make_year(root, ".TST_2018_LFS", do_text=SIMPLE_DO.format(name=2018))
    make_year(root, "TST_2021_HIES", do_text=SIMPLE_DO.format(name="HIES 2021"),
              data={"TST_MAIN.dta": MAIN})
    make_year(root, "GEO_2022_LFS", do_text=SIMPLE_DO.format(name="GEO 2022"))
    return current


class Store:
    """The stand-in of section_session.ColumnProfileStore: today's columns
    with their labels and categorical rows."""

    def __init__(self, columns: dict[str, str], categories: dict | None = None):
        self.columns = columns
        self.categories = categories or {}

    @property
    def names(self):
        return tuple(self.columns)

    def read(self, names):
        return {"columns": [{"variable": name, "variable_label": self.columns[name]}
                            for name in names],
                "categories": {name: self.categories[name] for name in names
                               if name in self.categories}}


class Folders(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.root = self.base / "TST"
        self.root.mkdir()
        # A run of the owner can set GLD_EARLIER_ROOT; the tests set it
        # only where they say so.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(ey.ROOT_ENV, None)


# ---------------------------------------------------------------------------
# 1. the walk
# ---------------------------------------------------------------------------


class WalkTests(Folders):
    def test_the_nearest_earlier_year_comes_first_with_its_newest_version(self):
        # (W) and (C): 2023, 2022, 2021 of LFS; no link, no hidden folder,
        # no other country, and HIES only in the list of other surveys.
        current = country(self.root)
        provider = ey.EarlierYears(current)
        self.assertEqual(self.root, provider.root)
        same, other = provider._years()
        self.assertEqual([2023, 2022, 2021], [entry.year for entry in same])
        self.assertEqual("V01_M_V02_A", same[0].version)
        self.assertTrue(same[0].do_file.name.startswith("TST_2023_LFS_V01_M_V02_A_GLD"))
        self.assertEqual(["HIES"], provider.surveys())
        self.assertEqual([("HIES", 2021)], [(entry.survey, entry.year) for entry in other])
        self.assertNotIn(2020, provider.reach())
        self.assertNotIn(2019, provider.reach())
        self.assertNotIn(2018, provider.reach())
        self.assertNotIn(2024, provider.reach())
        # The reply names the years with the version, the do-file and the data.
        reply = provider.lookup(variable="lstatus").reply
        self.assertEqual(2023, reply["source"]["year"])
        self.assertEqual(["2023: V01_M_V02_A, do-file yes, raw data yes",
                          "2022: V01_M_V01_A, do-file yes, raw data yes",
                          "2021: V01_M_V01_A, do-file yes, raw data yes",
                          "HIES 2021: V01_M_V01_A, do-file yes, raw data yes"],
                         reply["other_years"])
        self.assertNotIn("OLD VERSION", ey.to_json(reply))

    def test_the_current_survey_folder_is_never_read(self):
        # (C) The current folder holds the answer key of its own year. The
        # walk never lists it, and a call for 2024 is refused.
        current = country(self.root)
        listed: list[Path] = []
        real_scandir, real_iterdir = os.scandir, Path.iterdir

        def scandir(path):
            listed.append(Path(path))
            return real_scandir(path)

        def iterdir(self_path):
            listed.append(Path(self_path))
            return real_iterdir(self_path)

        with mock.patch.object(ey.os, "scandir", scandir), \
                mock.patch.object(Path, "iterdir", iterdir):
            provider = ey.EarlierYears(current)
            answers = [provider.lookup(variable="lstatus", year=year)
                       for year in (2023, 2022, 2021, 2024)]
        self.assertTrue(listed)
        self.assertEqual([], [path for path in listed if ey._inside(path, current)])
        self.assertEqual("refused", answers[-1].reply["status"])
        self.assertIn("The years in reach are 2023, 2022, 2021",
                      answers[-1].reply["reason"])
        for answer in answers:
            self.assertNotIn("ANSWER KEY", answer.text)

    def test_another_root_comes_from_the_environment(self):
        # (W) GLD_EARLIER_ROOT replaces the country folder. (C) A copy of the
        # current year in that folder (the GitHub clone holds the do-file of
        # every year) is never in reach.
        current = make_year(self.root, CURRENT, do_text="* ANSWER KEY\n")
        clone = self.base / "clone"
        make_year(clone / "TST", "TST_2022_LFS", do_text=SIMPLE_DO.format(name=2022))
        make_year(clone / "TST", CURRENT, do_text="* ANSWER KEY OF THE CLONE\n")
        self.assertEqual(frozenset(), ey.EarlierYears(current).reach())
        os.environ[ey.ROOT_ENV] = str(clone)
        provider = ey.EarlierYears(current)
        self.assertEqual(clone.resolve(), provider.root)
        self.assertEqual(frozenset({2022}), provider.reach())
        answer = provider.lookup(variable="lstatus", year=2022)
        self.assertEqual(2022, answer.reply["source"]["year"])
        self.assertEqual("TST/TST_2022_LFS/TST_2022_LFS_V01_M_V01_A_GLD/Programs/"
                         "TST_2022_LFS_V01_M_V01_A_GLD_ALL.do",
                         answer.reply["source"]["do_file"])
        self.assertNotIn("ANSWER KEY", answer.text)
        # No raw data in the clone: the block shows, nothing is profiled.
        self.assertEqual([], answer.reply["profiles"])
        self.assertIn("No raw data of 2022 is in reach", " ".join(answer.reply["notes"]))

    def test_a_name_that_gives_no_country_and_year_has_no_provider(self):
        self.assertIsNone(ey.EarlierYears.for_survey(self.base / "invented-survey"))
        self.assertIsNotNone(ey.EarlierYears.for_survey(self.root / CURRENT))


# ---------------------------------------------------------------------------
# 2. the missing parts
# ---------------------------------------------------------------------------


class MissingTests(Folders):
    def test_a_year_with_no_do_file_names_the_nearest_year_with_one(self):
        current = make_year(self.root, CURRENT)
        make_year(self.root, "TST_2023_LFS", do_text=None, data={"TST_MAIN.dta": MAIN})
        make_year(self.root, "TST_2022_LFS", do_text=SIMPLE_DO.format(name=2022),
                  data={"TST_MAIN.dta": MAIN})
        provider = ey.EarlierYears(current)
        answer = provider.lookup(variable="lstatus", year=2023)
        programs = (self.root / "TST_2023_LFS" / "TST_2023_LFS_V01_M_V01_A_GLD"
                    / "Programs")
        self.assertEqual(str(programs), answer.reply["looked_in"])
        self.assertIn(f"TST LFS 2023 has no GLD do-file in {programs}.",
                      answer.reply["notes"][0])
        self.assertIn("The nearest year with a do-file is 2022.", answer.reply["notes"][0])
        self.assertIsNotNone(answer.key)
        self.assertIn("Earlier year: TST 2023, no GLD do-file", answer.line)
        # Without a year, code takes the nearest earlier year with a do-file.
        default = provider.lookup(variable="lstatus")
        self.assertEqual(2022, default.reply["source"]["year"])
        self.assertEqual([5, 9], default.reply["source"]["lines"])

    def test_no_other_year_names_the_folder_and_the_other_surveys(self):
        current = make_year(self.root, CURRENT)
        make_year(self.root, "TST_2021_HIES", do_text=SIMPLE_DO.format(name=2021))
        provider = ey.EarlierYears(current)
        self.assertFalse(provider._years()[0])
        # CHANGED (2026-10-08, no word triggers): first_call is gone. The
        # test called first_call("How did the previous year code
        # lstatus?", "lstatus"); it calls the look-up of the agent.
        answer = provider.dispatch({"variable": "lstatus"})
        self.assertEqual("no_other_year", answer.reply["status"])
        self.assertEqual(str(self.root), answer.reply["looked_in"])
        self.assertEqual([f"No other year of TST LFS is in {self.root}. Set "
                          "GLD_EARLIER_ROOT to look in another folder.",
                          "Other surveys of TST in reach: HIES 2021."],
                         answer.reply["notes"])
        self.assertIn(str(self.root), answer.line)
        # The other survey answers when the agent names it. CHANGED
        # (2026-10-08, no word triggers): it was first_call("How did the
        # HIES 2021 code lstatus?", "lstatus"), which read the survey and
        # the year from the message.
        named = provider.dispatch({"variable": "lstatus", "survey": "HIES",
                                   "year": 2021})
        self.assertEqual(("HIES", 2021), (named.reply["source"]["survey"],
                                          named.reply["source"]["year"]))
        self.assertIn("Earlier year: TST HIES 2021", named.line)

    def test_a_tree_with_no_survey_has_no_year_and_no_tool(self):
        current = make_year(self.root, CURRENT)
        provider = ey.EarlierYears(current)
        self.assertFalse(provider.offered())
        # CHANGED (2026-10-08, no word triggers): asks() is gone. The test
        # also asserted asks("How did GLD code lstatus in 2022?") False
        # and asks("Show me the do-file of the previous year.") True.
        self.assertFalse(hasattr(provider, "asks"))


# ---------------------------------------------------------------------------
# 3. the block, 4. no marker
# ---------------------------------------------------------------------------

BLOCK_DO = """* Invented do-file modeled on GEO 2022.
clear
local path_in_stata "C:/invented/Data/Stata"
use "`path_in_stata'/TST_OLD.dta", clear
keep if Year == 2022
rename (OLD_ID) (UID)
tempfile old
save `old'
use "`path_in_stata'/TST_MAIN", clear
merge 1:1 UID using "`path_in_stata'/TST_LABOR.dta", keepusing(A1 A2 A9 G3_1 G3_2 G3_3 G3_97 Brunch) nogen
merge 1:1 UID using "`old'", nogen
gen age=Age
drop age
gen age=Age_years
tostring Brunch, gen(nace2_code) format(%04.0f)
replace nace2_code = "" if nace2_code == "."
merge m:1 nace2_code using "`path_in_stata'/TST_LOOKUP.dta", nogen
gen byte minlaborage=10
replace minlaborage=15
*<_lstatus_>
/*<_lstatus_note_>
The invented note says why A2 is used. Its table has totals only.
   A2 |  Freq.
    1 |    10
*<_lstatus_note_>*/
	gen byte lstatus=.
	egen seeking=rowtotal(G3_1-G3_97), missing
	replace lstatus=1 if A1==1 | A2==1
	replace lstatus=2 if seeking>0 & lstatus!=1 & nace2_code!=""
	bys UID: egen workers=total(lstatus==1)
	gen str4 kind = "A9"
	replace lstatus=. if age<minlaborage
	label var lstatus "Labor status"
	la de lbllstatus 1 "Employed A9" 2 "Unemployed" 3 "Non-LF"
	label values lstatus lbllstatus
*</_lstatus_>
"""


def block_year(root: Path) -> Path:
    """TST 2022 with the do-file BLOCK_DO and its four raw files."""
    return make_year(root, "TST_2022_LFS", do_text=BLOCK_DO, data={
        "TST_OLD.dta": {"OLD_ID": [1, 2, 3, 4], "A1": [9, 9, 9, 9],
                        "Year": [2021, 2022, 2022, 2022],
                        "OLD_CODE": [1, 2, 2, 1]},
        "TST_MAIN.dta": {"columns": {"UID": [1, 2, 3, 4], "Age": [30, 40, 50, 9],
                                     "Age_years": [30, 40, 50, 9]},
                         "labels": {"Age_years": "Age in years"}},
        "TST_LABOR.dta": {"columns": {"UID": [1, 2, 3, 4], "A1": [1, 2, 2, 1],
                                      "A2": [2, 1, 2, 2], "A9": [1, 1, 2, 2],
                                      "G3_1": [0, 1, 0, 0], "G3_2": [0, 0, 1, 0],
                                      "G3_3": [0, 0, 0, 0], "G3_97": [1, 0, 0, 0],
                                      "Brunch": [111, 4520, 8510, 111],
                                      "Q_OTHER": [1, 1, 1, 1]},
                          "labels": {"A1": "Worked for pay last week"},
                          "value_labels": {"A1": {1: "Yes", 2: "No"}}},
        "TST_LOOKUP.dta": {"nace2_code": ["0111", "4520", "8510"],
                           "isic4": ["0111", "4520", "8510"]},
    })


class BlockTests(Folders):
    def setUp(self):
        super().setUp()
        self.current = make_year(self.root, CURRENT)
        block_year(self.root)
        self.provider = ey.EarlierYears(self.current)
        self.answer = self.provider.lookup(variable="lstatus", year=2022)
        self.reply = self.answer.reply

    def test_the_block_has_its_line_numbers_and_its_note(self):
        lines = BLOCK_DO.splitlines()
        first = lines.index("*<_lstatus_>") + 1
        last = lines.index("*</_lstatus_>") + 1
        self.assertEqual([first, last], self.reply["source"]["lines"])
        self.assertEqual(last - first + 1, len(self.reply["block"]))
        self.assertEqual(f"{first}: *<_lstatus_>", self.reply["block"][0])
        self.assertIn(f"{first + 2}: The invented note says why A2 is used. Its "
                      "table has totals only.", self.reply["block"])
        self.assertEqual(f"Earlier year: TST 2022, TST_2022_LFS_V01_M_V01_A_GLD_ALL.do, "
                         f"lines {first} to {last}", self.answer.line)
        self.assertEqual(list(self.reply)[0], "source")

    def test_the_raw_inputs_hold_the_columns_and_no_quoted_word(self):
        raw = self.reply["raw_inputs"]
        self.assertEqual({"TST_LABOR.dta", "TST_MAIN.dta"}, set(raw))
        labor, main = raw["TST_LABOR.dta"], raw["TST_MAIN.dta"]
        # (C) A9 is only in quoted text and in a label line.
        self.assertNotIn("A9", labor)
        self.assertIn("A1", labor)
        self.assertIn("A2", labor)
        # The range expands to its 4 columns of TST_LABOR.dta.
        self.assertIn("G3_1-G3_97 (4 columns)", labor)
        # UID comes from the by prefix. Its rename on the old file does not
        # count, because the use of TST_MAIN came later (the last definition
        # before the block counts).
        self.assertIn("UID", main)
        # The raw input of a helper.
        self.assertIn("Brunch (in helper nace2_code)", labor)
        self.assertIn("Age_years (in helper age)", main)
        # (C) The file of the last use comes first: A1 of the old file (a
        # tempfile that the do-file merged) is not the A1 of the block.
        # CHANGED (2026-10-07, check round 1): the tempfile of TST_OLD now
        # comes at its merge line, after TST_LABOR and before TST_LOOKUP,
        # as in Stata. Before, it came last.
        self.assertEqual(["TST_MAIN.dta", "TST_LABOR.dta", "TST_OLD.dta", "TST_LOOKUP.dta"],
                         self.reply["source"]["raw_files"])
        self.assertEqual(["seeking", "workers", "kind"], self.reply["other_names"])

    def test_the_helpers_have_their_last_definition_before_the_block(self):
        lines = BLOCK_DO.splitlines()
        helpers = {item["name"]: item["lines"] for item in self.reply["helpers"]}
        self.assertEqual({"nace2_code", "age", "minlaborage"}, set(helpers))
        number = lines.index("gen age=Age_years") + 1
        self.assertEqual([f"{number}: gen age=Age_years"], helpers["age"])
        number = lines.index("gen byte minlaborage=10") + 1
        self.assertEqual([f"{number}: gen byte minlaborage=10",
                          f"{number + 1}: replace minlaborage=15"], helpers["minlaborage"])
        # (C) The lookup file has a column nace2_code, but the merge uses it
        # as its key, so nace2_code stays a helper built by tostring.
        number = lines.index("tostring Brunch, gen(nace2_code) format(%04.0f)") + 1
        self.assertEqual(f"{number}: tostring Brunch, gen(nace2_code) format(%04.0f)",
                         helpers["nace2_code"][0])
        items = [item for names in self.reply["raw_inputs"].values() for item in names]
        self.assertNotIn("nace2_code", items)
        self.assertIn("Brunch (in helper nace2_code)", items)

    def test_the_profiles_follow_the_block_and_the_gate(self):
        columns = [item["column"] for item in self.reply["profiles"]]
        self.assertEqual(["A1", "A2", "UID", "Brunch", "Age_years",
                          "G3_1", "G3_2", "G3_3", "G3_97"], columns)
        a1 = self.reply["profiles"][0]
        self.assertEqual("TST_LABOR.dta", a1["file"])
        self.assertEqual("Worked for pay last week", a1["label"])
        self.assertEqual([[1, "Yes", 2], [2, "No", 2]], a1["codes"])
        uid = self.reply["profiles"][2]
        self.assertEqual("it identifies rows", uid["codes_withheld"])
        for part in ("codes", "mean", "min", "max"):
            self.assertNotIn(part, uid)
        self.assertEqual({}, self.reply["cut"])

    def test_a_tostring_or_decode_helper_wins_over_an_earlier_load(self):
        # (C) and (W): y comes from a file, then decode builds it again
        # before the block. The last definition counts, so y is a helper.
        # z comes from a file after its gen, so z is a raw input.
        text = """use "`p'/TST_MAIN.dta", clear
gen z = 1
merge 1:1 UID using "`p'/TST_EXTRA.dta", keepusing(y z) nogen
decode code, gen(y)
*<_educat7_>
	gen educat7 = y + z
*</_educat7_>
"""
        make_year(self.root, "TST_2021_LFS", do_text=text, data={
            "TST_MAIN.dta": {"UID": [1, 2], "code": [1, 2]},
            "TST_EXTRA.dta": {"UID": [1, 2], "y": ["a", "b"], "z": [3, 4]}})
        provider = ey.EarlierYears(self.current)
        reply = provider.lookup(variable="educat7", year=2021).reply
        self.assertEqual(["y"], [item["name"] for item in reply["helpers"]])
        self.assertEqual(["4: decode code, gen(y)"], reply["helpers"][0]["lines"])
        self.assertEqual({"TST_EXTRA.dta": ["z"], "TST_MAIN.dta": ["code (in helper y)"]},
                         reply["raw_inputs"])

    def test_a_keep_if_year_rule_counts_only_the_rows_of_that_year(self):
        # (C) A raw file of several years: the do-file keeps Year == 2022,
        # so the profile does too.
        answer = self.provider.lookup(variable="lstatus", year=2022,
                                      columns=["OLD_CODE", "A1"])
        old = answer.reply["profiles"][0]
        self.assertEqual("TST_OLD.dta", old["file"])
        self.assertEqual("Year == 2022", old["rows"])
        self.assertEqual(3, old["nonmissing"])
        self.assertEqual([[1, "", 1], [2, "", 2]], old["codes"])
        self.assertNotIn("rows", answer.reply["profiles"][1])

    def test_named_columns_and_a_column_that_is_not_there(self):
        answer = self.provider.lookup(variable="lstatus", year=2022, columns=["Q_OTHER"])
        self.assertEqual(["Q_OTHER"], [item["column"] for item in answer.reply["profiles"]])
        self.assertNotEqual(self.answer.key, answer.key)
        refused = self.provider.lookup(variable="lstatus", year=2022,
                                       columns=["Q_OTHER", "NOT_THERE"])
        self.assertEqual("refused", refused.reply["status"])
        self.assertEqual("NOT_THERE is not in the 2022 data of TST LFS.",
                         refused.reply["reason"])
        self.assertIsNone(refused.key)

    def test_a_do_file_that_names_no_file_reads_the_top_level_files(self):
        # (W) The do-file loads a macro path only, so the names come from the
        # top-level files of Data/Stata. (C) A file of Data/Stata/Archive is
        # never read.
        text = ("use \"`main_file'\", clear\n*<_lstatus_>\n"
                "\tgen lstatus = A1 + OLD_ONLY\n*</_lstatus_>\n")
        container = make_year(self.root, "TST_2021_LFS", do_text=text, data={
            "TST_MAIN.dta": MAIN, "TST_B.dta": {"A2": [1, 2]}})
        write_dta(container / "TST_2021_LFS_V01_M" / "Data" / "Stata" / "Archive"
                  / "TST_OLD.dta", {"OLD_ONLY": [1, 2]})
        reply = ey.EarlierYears(self.current).lookup(variable="lstatus", year=2021).reply
        self.assertIn(ey.FALLBACK.format(count=2), reply["notes"])
        self.assertEqual(["TST_B.dta", "TST_MAIN.dta"], reply["source"]["raw_files"])
        self.assertEqual({"TST_MAIN.dta": ["A1"]}, reply["raw_inputs"])
        self.assertEqual(["OLD_ONLY"], reply["other_names"])

    def test_only_the_profiled_columns_are_read(self):
        # (C) Every data read names its columns (usecols); every other read
        # is a metadata read.
        real = pyreadstat.read_dta
        calls: list[tuple[str, Any, bool]] = []

        def read_dta(path, *args, **options):
            calls.append((Path(path).name, options.get("usecols"),
                          bool(options.get("metadataonly"))))
            return real(path, *args, **options)

        with mock.patch.object(pyreadstat, "read_dta", read_dta):
            reply = ey.EarlierYears(self.current).lookup(variable="lstatus",
                                                         year=2022).reply
        profiled = {item["column"] for item in reply["profiles"]}
        reads = [(name, usecols) for name, usecols, meta in calls if not meta]
        self.assertTrue(reads)
        for name, usecols in reads:
            with self.subTest(file=name):
                self.assertIsNotNone(usecols)
                self.assertLessEqual(set(usecols) - {"Year"}, profiled)

    def test_a_do_file_with_no_marker_gives_the_lines_that_build_it(self):
        text = """use "`p'/TST_MAIN.dta", clear
gen byte lstatus = .
* a comment
replace lstatus = 1 if A1 == 1
replace lstatus = 2 if A1 == 2
"""
        make_year(self.root, "TST_2021_LFS", do_text=text, data={"TST_MAIN.dta": MAIN})
        answer = ey.EarlierYears(self.current).lookup(variable="lstatus", year=2021)
        reply = answer.reply
        self.assertEqual("missing", reply["source"]["block"])
        self.assertEqual([2, 5], reply["source"]["lines"])
        self.assertEqual(["2: gen byte lstatus = .",
                          "4: replace lstatus = 1 if A1 == 1",
                          "5: replace lstatus = 2 if A1 == 2"], reply["block"])
        self.assertIn("The 2021 do-file has no *<_lstatus_> block.", reply["notes"][0])
        self.assertEqual({"TST_MAIN.dta": ["A1"]}, reply["raw_inputs"])
        self.assertIn("no block; lines 2 to 5", answer.line)
        # A variable that the do-file never builds.
        missing = ey.EarlierYears(self.current).lookup(variable="wage_no_compen",
                                                       year=2021)
        self.assertEqual(["The 2021 do-file has no block and no line that builds "
                          "wage_no_compen."], missing.reply["notes"])

    def test_a_close_marker_with_no_slash_ends_at_the_next_open_marker(self):
        # Added (2026-10-07, check round 1). (C) Modeled on relationharm of
        # GEO 2017 to 2023: the close marker has no slash. The block holds
        # the recode that sets the codes, and no note says that the block
        # is missing.
        text = """use "`p'/TST_MAIN.dta", clear
*<_relationharm_>
	gen byte relationharm=Relationship
	recode relationharm (4 8=3) (5 6=4)
	replace relationharm=1 if relationharm==2 & Head==0
*<_relationharm_>

*<_relationcs_>
	gen relationcs=Relationship
*</_relationcs_>
"""
        make_year(self.root, "TST_2021_LFS", do_text=text, data={
            "TST_MAIN.dta": {"Relationship": [1, 2, 4], "Head": [1, 0, 0]}})
        answer = ey.EarlierYears(self.current).lookup(variable="relationharm", year=2021)
        reply = answer.reply
        self.assertEqual([2, 6], reply["source"]["lines"])
        self.assertNotIn("block", reply["source"])
        self.assertNotIn("notes", reply)
        self.assertEqual(5, len(reply["block"]))
        self.assertIn("4:   recode relationharm (4 8=3) (5 6=4)", reply["block"])
        self.assertIn("lines 2 to 6", answer.line)
        # (W) A doubled open line before a close marker keeps the close
        # marker (lstatus of RWA 2017 to 2019 in the GLD clone).
        text = """use "`p'/TST_MAIN.dta", clear
*<_lstatus_>
*<_lstatus_>
	gen lstatus = A1
*</_lstatus_>
"""
        make_year(self.root, "TST_2020_LFS", do_text=text, data={"TST_MAIN.dta": MAIN})
        reply = ey.EarlierYears(self.current).lookup(variable="lstatus", year=2020).reply
        self.assertEqual([2, 5], reply["source"]["lines"])
        self.assertIn("4:   gen lstatus = A1", reply["block"])

    def test_the_lines_that_build_it_hold_an_in_place_recode(self):
        # Added (2026-10-07, check round 1). (C) One open marker and no
        # close: the lines that build the variable hold the in-place recode
        # and mvdecode lines, because they set the codes. (W) A recode with
        # gen() into another name does not change the variable.
        text = """use "`p'/TST_MAIN.dta", clear
*<_lstatus_>
gen byte lstatus = A1
recode lstatus (2=3)
recode lstatus (3=4), gen(other)
mvdecode lstatus, mv(9)
replace lstatus = 1 if A1 == 1
"""
        make_year(self.root, "TST_2021_LFS", do_text=text, data={"TST_MAIN.dta": MAIN})
        reply = ey.EarlierYears(self.current).lookup(variable="lstatus", year=2021).reply
        self.assertEqual("missing", reply["source"]["block"])
        self.assertEqual([3, 7], reply["source"]["lines"])
        self.assertEqual(["3: gen byte lstatus = A1", "4: recode lstatus (2=3)",
                          "6: mvdecode lstatus, mv(9)",
                          "7: replace lstatus = 1 if A1 == 1"], reply["block"])
        self.assertEqual({"TST_MAIN.dta": ["A1"]}, reply["raw_inputs"])

    def test_a_tempfile_merge_brings_its_files_at_its_merge_line(self):
        # Added (2026-10-07, check round 1). (C) Modeled on GEO 2017 to
        # 2019: TST_OLD is saved as a tempfile and merged before TST_ID, so
        # Stata takes Region from TST_OLD (the master keeps its own column
        # at a merge). The profile counts the kept year only. A later save
        # and merge of the same data brings no file again.
        text = """use "`p'/TST_OLD.dta", clear
keep if Year == 2021
tempfile old
save `old'
use "`p'/TST_MAIN.dta", clear
{merges}
preserve
keep UID
save "`old'", replace
restore
merge 1:1 UID using "`old'", nogen
*<_subnatid1_>
	gen subnatid1 = Region
*</_subnatid1_>
"""
        old = 'merge 1:1 UID using "`old\'", nogen'
        index = 'merge m:1 UID using "`p\'/TST_ID.dta", nogen'
        data = {"TST_MAIN.dta": {"UID": [1, 2, 3, 4]},
                "TST_OLD.dta": {"UID": [1, 2, 3, 4, 5], "Year": [2021] * 4 + [2020],
                                "Region": [11, 11, 15, 15, 99]},
                "TST_ID.dta": {"UID": [1, 2, 3, 4], "Region": [1, 1, 2, 2]}}
        make_year(self.root, "TST_2021_LFS", data=data,
                  do_text=text.replace("{merges}", f"{old}\n{index}"))
        # (W) The tempfile merged after TST_ID: Region comes from TST_ID.
        make_year(self.root, "TST_2020_LFS", data=data,
                  do_text=text.replace("{merges}", f"{index}\n{old}"))
        provider = ey.EarlierYears(self.current)
        reply = provider.lookup(variable="subnatid1", year=2021).reply
        self.assertEqual({"TST_OLD.dta": ["Region"]}, reply["raw_inputs"])
        self.assertEqual(["TST_MAIN.dta", "TST_OLD.dta", "TST_ID.dta"],
                         reply["source"]["raw_files"])
        region = reply["profiles"][0]
        self.assertEqual(("Region", "TST_OLD.dta", "Year == 2021"),
                         (region["column"], region["file"], region["rows"]))
        self.assertEqual([[11, "", 2], [15, "", 2]], region["codes"])
        reply = provider.lookup(variable="subnatid1", year=2020).reply
        self.assertEqual({"TST_ID.dta": ["Region"]}, reply["raw_inputs"])
        self.assertEqual(["TST_MAIN.dta", "TST_ID.dta", "TST_OLD.dta"],
                         reply["source"]["raw_files"])
        self.assertNotIn("rows", reply["profiles"][0])
        self.assertEqual([[1, "", 2], [2, "", 2]], reply["profiles"][0]["codes"])

    def test_the_varlist_of_a_recode_is_a_raw_input(self):
        # Added (2026-10-07, check round 2). (C) Modeled on IDN 2021
        # SAKERNAS educat7 (r6a) and male (k4), and on PAK 1999 LFS
        # nlfreason (q39): the raw column of "recode <col> (...), gen(<var>)"
        # comes right before "(". Before, the reply gave no raw input and no
        # profile. The helper male of such a recode gives its raw column.
        # (W) A function name in an if of a varlist command is no name, and
        # the variable itself is no input.
        text = """use "`p'/TST_MAIN.dta", clear
recode k4 (2=0), gen(male)
*<_educat7_>
	recode r6a (1=2) (2=3) (3=4), gen(educat7)
	mvdecode q39 if inlist(q40, 1, 2), mv(9)
	replace educat7 = . if male == 0
	recode educat7 (4=3)
*</_educat7_>
"""
        make_year(self.root, "TST_2021_LFS", do_text=text, data={
            "TST_MAIN.dta": {"UID": [1, 2, 3], "r6a": [1, 2, 3], "k4": [1, 2, 2],
                             "q39": [1, 9, 2], "q40": [1, 2, 3]}})
        reply = ey.EarlierYears(self.current).lookup(variable="educat7", year=2021).reply
        self.assertEqual({"TST_MAIN.dta": ["r6a", "q39", "q40", "k4 (in helper male)"]},
                         reply["raw_inputs"])
        self.assertEqual(["r6a", "q39", "q40", "k4"],
                         [item["column"] for item in reply["profiles"]])
        self.assertEqual([], reply["other_names"])
        self.assertEqual([{"name": "male", "lines": ["2: recode k4 (2=0), gen(male)"]}],
                         reply["helpers"])

    def test_a_helper_shows_its_in_place_recode(self):
        # Added (2026-10-07, check round 2). (C) Modeled on GEO 2022
        # industrycat4: the helper industrycat10 has an in-place recode
        # between its gen and its replace. Before, the reply left it out, so
        # the helper looked like NACE divisions. The lines go in line order
        # under the cap of 3, and more_lines counts the rest. (W) An
        # in-place recode before the last definition or after the block,
        # and a recode with gen() into another name, are no lines of it.
        text = """use "`p'/TST_MAIN.dta", clear
recode industrycat10 (1=1)
gen industrycat10=floor(nace/100)
recode industrycat10 (1/3=1) (5/9=2), gen(other)
recode industrycat10 (1/3=1) (5/9=2) (10/33=3)
replace industrycat10=. if work!=1
gen byte educat5=educ
recode educat5 (4=3)
replace educat5=. if age<15
replace educat5=. if age>99
mvdecode educat5, mv(9)
*<_industrycat4_>
	gen byte industrycat4=industrycat10 + educat5
*</_industrycat4_>
recode industrycat10 (2=5)
"""
        make_year(self.root, "TST_2021_LFS", do_text=text, data={
            "TST_MAIN.dta": {"nace": [111, 520, 1010], "work": [1, 1, 2],
                             "educ": [1, 4, 5], "age": [20, 30, 40]}})
        reply = ey.EarlierYears(self.current).lookup(variable="industrycat4",
                                                     year=2021).reply
        helpers = {item["name"]: item for item in reply["helpers"]}
        self.assertEqual({"name": "industrycat10", "lines": [
            "3: gen industrycat10=floor(nace/100)",
            "5: recode industrycat10 (1/3=1) (5/9=2) (10/33=3)",
            "6: replace industrycat10=. if work!=1"]}, helpers["industrycat10"])
        self.assertEqual({"name": "educat5", "lines": [
            "7: gen byte educat5=educ", "8: recode educat5 (4=3)",
            "9: replace educat5=. if age<15"], "more_lines": 2}, helpers["educat5"])
        self.assertEqual({"TST_MAIN.dta": ["nace (in helper industrycat10)",
                                           "educ (in helper educat5)"]},
                         reply["raw_inputs"])


# ---------------------------------------------------------------------------
# 5. the gate
# ---------------------------------------------------------------------------


class GateTests(Folders):
    def test_identifiers_wide_columns_and_free_text_send_no_value(self):
        # WIDE has a value label set, so the profiler calls it categorical.
        wide_labels = {"WIDE": {100: "First code"}}
        path = write_dta(self.base / "gate.dta", {
            "UID": list(range(1, 83)),
            "WIDE": list(range(100, 141)) * 2,
            "TEXT": ["Alice", "Bob", "Carol"] * 27 + ["Dan"],
            "MONEY": [1.5 + index for index in range(82)],
            "CODE": [1, 2] * 41,
        }, value_labels=wide_labels)
        profiles = {item["column"]: item for item in ey.profile_columns(
            [(name, path) for name in ("UID", "WIDE", "TEXT", "MONEY", "CODE")])}
        uid = profiles["UID"]
        self.assertEqual(82, uid["nonmissing"])
        for part in ("codes", "mean", "min", "max"):
            self.assertNotIn(part, uid)
        self.assertEqual("categorical", profiles["WIDE"]["type"])
        self.assertNotIn("codes", profiles["WIDE"])
        self.assertEqual("it has more than 40 distinct values",
                         profiles["WIDE"]["codes_withheld"])
        self.assertNotIn("codes", profiles["TEXT"])
        self.assertNotIn("Alice", ey.to_json(profiles))
        self.assertEqual("it holds free text", profiles["TEXT"]["codes_withheld"])
        self.assertEqual(82, profiles["MONEY"]["distinct"])
        self.assertEqual([1.5, 82.5], [profiles["MONEY"]["min"], profiles["MONEY"]["max"]])
        # (W) A safe code column lists its codes.
        self.assertEqual([[1, "", 41], [2, "", 41]], profiles["CODE"]["codes"])
        # The WIDE column has 41 codes; one code less lists them.
        narrow = write_dta(self.base / "narrow.dta", {"WIDE": list(range(100, 140)) * 2},
                           value_labels=wide_labels)
        listed = ey.profile_columns([("WIDE", narrow)])[0]
        self.assertEqual(40, len(listed["codes"]))

    def test_a_windows_1252_file_opens(self):
        path = write_dta(self.base / "encoded.dta", {"A6": [1, 2, 1]},
                         labels={"A6": "Cafe XQ"},
                         value_labels={"A6": {1: "Oui XQ", 2: "Non"}})
        data = path.read_bytes().replace(b"XQ", b"\xe9X")
        path.write_bytes(data)
        with self.assertRaises(UnicodeDecodeError):
            pyreadstat.read_dta(str(path), metadataonly=True)
        profile = ey.profile_columns([("A6", path)])[0]
        self.assertEqual("Cafe \u00e9X", profile["label"])
        self.assertEqual([[1, "Oui \u00e9X", 2], [2, "Non", 1]], profile["codes"])
        self.assertEqual("Cafe \u00e9X", ey._read_meta(path).column_names_to_labels["A6"])


# ---------------------------------------------------------------------------
# 6. the caps
# ---------------------------------------------------------------------------


class CapTests(Folders):
    def test_a_long_block_keeps_its_code_lines_and_the_reply_its_cap(self):
        current = make_year(self.root, CURRENT)
        note = "\n".join(f"* An invented note line {index:03d} that explains the "
                         "coding of the variable at some length." for index in range(150))
        code = "\n".join(f"\treplace lstatus = {index % 3 + 1} if A1 == {index} & A1 != ."
                         for index in range(40))
        text = ("use \"`p'/TST_MAIN.dta\", clear\n*<_lstatus_>\n" + note
                + "\n\tgen byte lstatus = .\n" + code + "\n*</_lstatus_>\n")
        make_year(self.root, "TST_2022_LFS", do_text=text, data={"TST_MAIN.dta": MAIN})
        many = {f"A1_{index}": f"An invented label of today number {index} " * 2
                for index in range(1)}
        store = Store({"A1": "Worked last week", **many},
                      {"A1": {"status": "enumerated", "values": [
                          {"raw_value": str(float(code)), "value_label": "x" * 60,
                           "n_obs": 5} for code in range(40)]}})
        answer = ey.EarlierYears(current).lookup(variable="lstatus", year=2022,
                                                 today=store)
        reply = answer.reply
        self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        codes = [line for line in reply["block"] if "replace lstatus" in line]
        self.assertEqual(40, len(codes))
        self.assertIn("gen byte lstatus", " ".join(reply["block"]))
        self.assertGreater(reply["cut"]["block_comment_lines"], 0)
        # Today's codes go first.
        self.assertEqual(["A1"], reply["cut"]["today_codes"])
        self.assertEqual({"column": "A1", "present": True, "label": "Worked last week"},
                         reply["today"][0])
        self.assertEqual("A1", reply["profiles"][0]["column"])

    def test_a_block_of_only_long_code_stays_under_the_cap(self):
        current = make_year(self.root, CURRENT)
        code = "\n".join(f"\treplace lstatus = 1 if A1 == {index} & "
                         + " & ".join(f"A1 != {other}" for other in range(30))
                         for index in range(60))
        text = "use \"`p'/TST_MAIN.dta\", clear\n*<_lstatus_>\n" + code + "\n*</_lstatus_>\n"
        make_year(self.root, "TST_2022_LFS", do_text=text, data={"TST_MAIN.dta": MAIN})
        answer = ey.EarlierYears(current).lookup(variable="lstatus", year=2022)
        self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        self.assertGreater(answer.reply["cut"]["block_code_lines"], 0)
        # The marker lines are comment lines, so they go first; the code
        # lines go from the end.
        self.assertEqual(2, answer.reply["cut"]["block_comment_lines"])
        self.assertTrue(answer.reply["block"][0].startswith(
            "3:   replace lstatus = 1 if A1 == 0 & "))

    def test_many_helpers_and_long_names_keep_the_cap(self):
        # Added (2026-10-07, check round 1). (C) 600 helpers of 24
        # characters broke the cap: the reply had 16,683 characters. "cut"
        # now lists 12 helper names and counts the rest. (W) The block and
        # the 8 shown helpers stay.
        current = make_year(self.root, CURRENT)
        names = [f"h{index:023d}" for index in range(600)]
        lines = ["use \"`p'/TST_MAIN.dta\", clear", *(f"gen {name}=A1" for name in names),
                 "*<_lstatus_>", "\tgen lstatus=" + "+".join(names), "*</_lstatus_>"]
        make_year(self.root, "TST_2022_LFS", do_text="\n".join(lines) + "\n",
                  data={"TST_MAIN.dta": MAIN})
        answer = ey.EarlierYears(current).lookup(variable="lstatus", year=2022)
        self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        cut = answer.reply["cut"]
        self.assertEqual(names[8:20], cut["helpers"])
        self.assertEqual(580, cut["helpers_more"])
        self.assertEqual(names[:8], [item["name"] for item in answer.reply["helpers"]])
        self.assertEqual(3, len(answer.reply["block"]))
        self.assertNotIn("block_code_lines", cut)
        # (C) Names that no real do-file holds: 20 helpers of 2,000
        # characters and 20 raw files with names of 201 characters. The
        # source lists 15 files, and the cap holds.
        long = [f"g{index:02d}" + "x" * 1997 for index in range(20)]
        files = [f"TST_{index:02d}_" + "f" * 190 + ".dta" for index in range(20)]
        lines = ["use \"`p'/TST_MAIN.dta\", clear",
                 *(f"merge 1:1 UID using \"`p'/{name}\", nogen" for name in files),
                 *(f"gen {name}=A1" for name in long),
                 "*<_lstatus_>", "\tgen lstatus=" + "+".join(long), "*</_lstatus_>"]
        data = {"TST_MAIN.dta": {"UID": [1, 2], "A1": [1, 2]},
                **{name: {"UID": [1, 2], f"C{index}": [1, 2]}
                   for index, name in enumerate(files)}}
        make_year(self.root, "TST_2021_LFS", do_text="\n".join(lines) + "\n", data=data)
        answer = ey.EarlierYears(current).lookup(variable="lstatus", year=2021)
        self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        cut = answer.reply["cut"]
        self.assertLessEqual(len(cut["helpers"]), ey.MAX_CUT_NAMES)
        self.assertGreater(cut["helpers_more"], 0)
        self.assertGreaterEqual(cut["raw_files_more"], 5)
        self.assertLessEqual(len(answer.reply["source"]["raw_files"]), ey.MAX_RAW_FILES)

    def test_every_reply_and_refusal_goes_through_the_cap(self):
        # Added (2026-10-07, check round 3). (C) A refusal, and a reply that
        # _read does not build, skipped _fit. Now _answer sends each one
        # through it. (W) A reply under the cap does not change.
        normal = ey._refused(ey.BAD_VARIABLE)
        self.assertEqual({"status": "refused", "reason": ey.BAD_VARIABLE}, normal.reply)
        small = {"source": {"country": "TST", "year": 2023}, "looked_in": "L" * 100,
                 "notes": ["N" * 100], "other_years": ["Y" * 30] * 20}
        kept = ey._answer(json.loads(json.dumps(small)), ("key",), "line")
        self.assertEqual(small, kept.reply)
        self.assertEqual(ey.to_json(small), kept.text)
        # (C) A refusal of 20,000 characters keeps its form and loses its end.
        long = ey._refused("R" * 20_000)
        self.assertLessEqual(len(long.text), ey.MAX_REPLY_CHARS)
        self.assertEqual(["status", "reason"], list(long.reply))
        self.assertEqual("refused", long.reply["status"])
        self.assertTrue(long.reply["reason"].startswith("R" * 7_000))
        self.assertTrue(long.reply["reason"].endswith("R..."))
        # (C) A reply of the no-do-file form: the far year lines go first
        # and cut counts them, then the longest text loses its end.
        reply = {"source": {"country": "TST", "year": 2023}, "looked_in": "L" * 3_000,
                 "notes": ["N" * 5_000], "other_years": ["Y" * 300] * 20}
        answer = ey._answer(reply, ("key",), "line")
        self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        self.assertEqual((("key",), "line"), (answer.key, answer.line))
        self.assertEqual(["Y" * 300], answer.reply["other_years"])
        self.assertEqual({"other_years": 19}, answer.reply["cut"])
        self.assertEqual("L" * 3_000, answer.reply["looked_in"])
        self.assertTrue(answer.reply["notes"][0].endswith("N..."))
        self.assertGreater(len(answer.reply["notes"][0]), 4_000)
        # (C) A reply of many short texts that nothing can shorten gives
        # one short refusal. No reply of the module has this form.
        crowd = ey._answer({"status": "x", "items": ["ab"] * 3_000})
        self.assertEqual({"status": "refused", "reason": ey.TOO_LONG}, crowd.reply)
        self.assertLessEqual(len(crowd.text), ey.MAX_REPLY_CHARS)

    def test_at_most_12_columns_are_profiled_in_the_order_of_the_block(self):
        current = make_year(self.root, CURRENT)
        names = [f"Q{index}" for index in range(15)]
        text = ("use \"`p'/TST_MAIN.dta\", clear\n*<_lstatus_>\n\tgen lstatus = "
                + " + ".join(names) + "\n*</_lstatus_>\n")
        make_year(self.root, "TST_2022_LFS", do_text=text,
                  data={"TST_MAIN.dta": {name: [1, 2] for name in names}})
        reply = ey.EarlierYears(current).lookup(variable="lstatus", year=2022).reply
        self.assertEqual(names[:12], [item["column"] for item in reply["profiles"]])
        self.assertEqual(names[12:], reply["cut"]["not_profiled"])

    def test_the_description_and_the_schema(self):
        current = country(self.root)
        schema = ey.EarlierYears(current).schema()
        self.assertEqual(ey.TOOL, schema["name"])
        self.assertLessEqual(len(schema["description"]), ey.MAX_DESCRIPTION_CHARS)
        properties = schema["input_schema"]["properties"]
        self.assertEqual([2021, 2022, 2023], properties["year"]["enum"])
        self.assertEqual(["LFS", "HIES"], properties["survey"]["enum"])
        self.assertEqual(["variable"], schema["input_schema"]["required"])
        self.assertNotIn(ey.TOOL, readiness_chat.GATED_TOOLS)
        self.assertNotIn("\u2014", ey.DESCRIPTION)


# ---------------------------------------------------------------------------
# the calls of the agent
# ---------------------------------------------------------------------------


class WordTests(Folders):
    # CHANGED (2026-10-08, no word triggers): the class tested the words of
    # a message. test_a_message_asks_by_a_word_or_a_year_in_reach is gone
    # with EarlierYears.asks and EARLIER_WORDS: it asserted that seven
    # messages with a word or a year in reach asked about another year and
    # that six messages did not. The owner removed the rule ("please no word
    # triggers"). test_the_first_call_takes_the_named_variable_and_year is
    # now test_the_key_of_a_call_and_its_repeat: named_variable and
    # first_call are gone, and the key and the repeat are the same for a
    # call of the agent.

    def test_the_module_has_no_word_rule_of_a_message(self):
        # (C) No name of the word gate is left.
        for name in ("EARLIER_WORDS", "PART", "named_variable", "_WORDS", "_YEAR",
                     "_PLAIN"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(ey, name))
        for name in ("asks", "first_call", "_named_survey"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(ey.EarlierYears, name))
        # (W) The word lists of the do-file stay.
        self.assertIn("replace", ey.STATA_WORDS)

    def test_the_key_of_a_call_and_its_repeat(self):
        current = make_year(self.root, CURRENT)
        block_year(self.root)
        provider = ey.EarlierYears(current)
        answer = provider.dispatch({"variable": "lstatus", "year": 2022})
        self.assertEqual(("LFS", "lstatus"), (answer.key[1], answer.key[3]))
        self.assertEqual(2022, answer.key[2])
        # A repeat is one short line and no key.
        again = provider.dispatch({"variable": "lstatus", "year": 2022},
                                  seen={answer.key})
        self.assertEqual("repeat", again.reply["status"])
        self.assertIsNone(again.key)
        self.assertIsNone(again.line)

    def test_the_description_names_no_first_look_up(self):
        # (C) The tool description said that code already ran one look-up
        # and put it in earlier_year.
        self.assertNotIn("earlier_year", ey.DESCRIPTION)
        self.assertNotIn("already ran", ey.DESCRIPTION)
        self.assertIn("helps to answer", ey.DESCRIPTION)

    def test_the_tool_arguments_are_checked(self):
        provider = ey.EarlierYears(country(self.root))
        for arguments in ({}, {"variable": "1bad"}, {"variable": "x" * 33},
                          {"variable": "lstatus", "year": "2022"},
                          {"variable": "lstatus", "year": True},
                          {"variable": "lstatus", "columns": []},
                          {"variable": "lstatus", "columns": ["A1", "A1"]},
                          {"variable": "lstatus", "columns": [f"Q{i}" for i in range(13)]},
                          {"variable": "lstatus", "survey": "DHS"},
                          {"variable": "lstatus", "year": 2016}):
            with self.subTest(arguments=arguments):
                answer = provider.dispatch(arguments)
                self.assertEqual("refused", answer.reply["status"])
                self.assertIsNone(answer.key)
        self.assertIsNotNone(provider.dispatch({"variable": "lstatus", "year": 2022}).key)

    def test_a_refused_survey_shows_at_most_32_characters_of_it(self):
        # Added (2026-10-07, check round 2). (C) A survey argument of
        # 20,000 characters gave a refusal of 20,095 characters, and a list
        # of 3,000 items one of 15,095 characters. (W) A short name shows in
        # full, and a known survey name in any case still runs.
        provider = ey.EarlierYears(country(self.root))
        tail = " is not a survey of TST in reach. The surveys in reach are LFS, HIES."
        for survey, shown in (("S" * 20_000, "S" * 29 + "..."),
                              (["HIES"] * 3_000, "The survey argument"),
                              ({"name": "x" * 9_000}, "The survey argument"),
                              (2021, "The survey argument"), ("DHS", "DHS"),
                              ("D" * 32, "D" * 32)):
            with self.subTest(kind=type(survey).__name__, size=len(str(survey))):
                answer = provider.dispatch({"variable": "lstatus", "survey": survey})
                self.assertEqual({"status": "refused", "reason": shown + tail},
                                 answer.reply)
                self.assertIsNone(answer.key)
                self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        self.assertIsNotNone(provider.dispatch({"variable": "lstatus", "survey": "hies"}).key)

    def test_a_refusal_lists_at_most_20_survey_names(self):
        # Added (2026-10-07, check round 3). (C) A country folder with 40
        # other survey names of 220 characters gave a refusal of 8,979
        # characters, over the cap. The refusal now lists 20 names and
        # counts the rest. (W) A known long name still runs, and a list of
        # 20 names shows in full, as before.
        current = make_year(self.root, CURRENT)
        surveys = [f"S{index:02d}" + "Y" * 217 for index in range(40)]
        for survey in surveys:
            make_year(self.root, f"TST_2023_{survey}", do_text=None)
        provider = ey.EarlierYears(current)
        self.assertEqual(sorted(surveys), sorted(provider.surveys()))
        names = ["LFS", *provider.surveys()]
        # The old refusal of this tree breaks the cap, so the tree tests it.
        self.assertGreater(len(ey.to_json({"status": "refused", "reason": ey.NO_SURVEY.format(
            survey="NOPE", country="TST", names=", ".join(names))})), ey.MAX_REPLY_CHARS)
        answer = provider.dispatch({"variable": "lstatus", "survey": "NOPE"})
        self.assertLessEqual(len(answer.text), ey.MAX_REPLY_CHARS)
        self.assertIsNone(answer.key)
        self.assertEqual({"status": "refused", "reason": ey.NO_SURVEY.format(
            survey="NOPE", country="TST",
            names=", ".join(names[:20]) + " and 21 more")}, answer.reply)
        self.assertIn(names[1], answer.reply["reason"])
        self.assertNotIn(names[20], answer.reply["reason"])
        # (W) A long survey name that the person names still runs. Its year
        # has no do-file, and the reply under the cap gets no cut.
        named = provider.dispatch({"variable": "lstatus", "survey": surveys[5].lower()})
        self.assertIsNotNone(named.key)
        self.assertEqual(surveys[5], named.reply["source"]["survey"])
        self.assertLessEqual(len(named.text), ey.MAX_REPLY_CHARS)
        self.assertNotIn("cut", named.reply)
        # (W) 20 names: the refusal lists all of them, as before.
        root = self.base / "twenty" / "TST"
        current = make_year(root, CURRENT)
        for index in range(19):
            make_year(root, f"TST_2023_S{index:02d}", do_text=None)
        provider = ey.EarlierYears(current)
        names = ["LFS", *provider.surveys()]
        self.assertEqual(20, len(names))
        answer = provider.dispatch({"variable": "lstatus", "survey": "NOPE"})
        self.assertEqual({"status": "refused", "reason": ey.NO_SURVEY.format(
            survey="NOPE", country="TST", names=", ".join(names))}, answer.reply)
        self.assertNotIn("more", answer.reply["reason"])


# ---------------------------------------------------------------------------
# 7. the tool in [s], in both directions
# ---------------------------------------------------------------------------

SUBNATID1_DO = """* Invented do-file of TST 2022 for the tests.
local path_in_stata "C:/invented/Data/Stata"
use "`path_in_stata'/TST_LFS_2022.dta", clear

*<_subnatid1_>
	gen subnatid1 = ""
	replace subnatid1 = "1 - Alpha" if Region == 1
	replace subnatid1 = "2 - Beta" if Region == 2
	label var subnatid1 "Region at 1 digit (ADMN1)"
*</_subnatid1_>
"""
ASKED = "How did GLD harmonize subnatid1 in 2022?"
PLAIN = "Why is this 3?"
# Added (2026-10-08, no word triggers): the call of the agent.
CALL = (ey.TOOL, {"variable": "subnatid1", "year": 2022})
COMPARE = "Compare subnatid1 with 2022"
SOURCE = "Compare subnatid1 2022 with ILOSTAT"
# Added (2026-10-07, earlier years in both modes): a change that names
# another year opens change mode.
CHANGE = "Use the 2022 do-file for subnatid1."
LINE = ("Earlier year: TST 2022, TST_2022_LFS_V01_M_V01_A_GLD_ALL.do, "
        "lines 5 to 10")


class SpyScript(run_tests.Script):
    """The GEO script that keeps the tools of each turn of a conversation
    and the tools of every other session."""

    def __init__(self, calls=None):
        super().__init__()
        self.offered: list[list[str]] = []
        self.other_tools: list[list[str]] = []
        self.turns = list(calls or [])
        self.talk_reply = "An invented reply."
        self._tools = None
        self.talk_with = self._turn

    def _turn(self, opening, first):
        self.offered.append([tool["name"] for tool in self._tools])
        return self.turns.pop(0) if self.turns else []

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if RULES in system:
            self._tools = tools
        else:
            self.other_tools.append([tool["name"] for tool in tools])
        return super().factory(provider, system, tools, dispatch, observer=observer)


class RepeatScript(run_tests.Script):
    """A conversation whose runner repeats a request while the session
    lets it (conversation_tests.LoopRunner). ``calls`` gives the calls of
    each request; the last one repeats."""

    def __init__(self, calls):
        super().__init__()
        self.calls = list(calls)
        self.runner = None

    def loop_calls(self, runner):
        return self.calls.pop(0) if len(self.calls) > 1 else self.calls[0]

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if RULES not in system:
            return super().factory(provider, system, tools, dispatch, observer=observer)
        self.runner = conversation_tests.LoopRunner(self, dispatch, observer, [])
        return self.runner


class ConversationGateTests(unittest.TestCase):
    """[s] on the subnatid1 card of the GEO fixture, with an invented TST
    2022 beside the survey folder."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(ey.ROOT_ENV, None)
        make_year(self.case.survey.parent, "TST_2022_LFS", do_text=SUBNATID1_DO, data={
            "TST_LFS_2022.dta": {"columns": {"hhid": [1, 1, 2], "pid": [1, 2, 1],
                                             "Region": [1, 2, 2]},
                                 "labels": {"Region": "Region of residence"},
                                 "value_labels": {"Region": {1: "Alpha", 2: "Beta"}}}})

    def run_talk(self, script, *messages, extra=()):
        code, lines = self.case.front_door(script, "yes", "s", *messages, "", *extra,
                                           "a", "a")
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        return code, lines, "\n".join(lines), talks

    def test_a_year_question_offers_the_tool_and_runs_no_look_up(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_year_question_offers_the_tool_and_runs_the_first_call. It
        # asserted that the opening ended with the field earlier_year (the
        # look-up of code, source first), and the source line under the
        # reply, and that TALK_HELP named each word of EARLIER_WORDS. Code
        # runs no look-up now, so the opening ends with the message, and no
        # source line comes without a call of the agent.
        # (W) The tool and the change request are offered.
        script = SpyScript()
        code, lines, text, talks = self.run_talk(script, ASKED)
        self.assertEqual(0, code, text)
        self.assertEqual(1, talks[0]["requests"])
        self.assertIn(ey.TOOL, script.offered[0])
        # CHANGED (2026-10-27, the card agent): the one session has no mode,
        # no request_change, and the submit tool in every message. The
        # opening ends with person_message_number. The test asserted the
        # mode "question", request_change, no submit tool and person_message
        # last. Owner, 2026-10-26: "Yes please" (one session).
        self.assertNotIn("mode", talks[0]["opening"])
        self.assertFalse(hasattr(card_conversation, "CHANGE_TOOL"))
        self.assertIn("submit_variable_proposal", script.offered[0])
        # (C) No look-up by code.
        # CHANGED (2026-11-14, card procedure): the key "reminder" follows
        # the message. The test asserted ["person_message",
        # "person_message_number"] as the last two keys.
        self.assertEqual(["person_message", "person_message_number",
                          "reminder"],
                         list(talks[0]["opening"])[-3:])
        self.assertNotIn(OLD_PART, talks[0]["opening"])
        self.assertEqual([], talks[0]["replies"])
        self.assertNotIn("Earlier year:", text)
        # The help line names no word, and the fill never gets the tool.
        for word in ("do-file", "previous year", "compare", "look up"):
            self.assertNotIn(word, card_conversation.TALK_HELP)
        self.assertIn(card_conversation.TALK_HELP, lines)
        self.assertTrue(script.other_tools)
        for names in script.other_tools:
            self.assertNotIn(ey.TOOL, names)

    def test_the_call_of_the_agent_gives_the_look_up_and_its_line(self):
        # Added (2026-10-08, no word triggers). (W) The agent calls the tool,
        # and the reply holds the block, the raw inputs and the profiles, as
        # the look-up of code did. The source line comes under the reply.
        script = SpyScript([[CALL]])
        code, lines, text, talks = self.run_talk(script, ASKED)
        self.assertEqual(0, code, text)
        earlier = talks[0]["replies"][0]
        self.assertEqual("source", list(earlier)[0])
        self.assertEqual([2022, [5, 10]], [earlier["source"]["year"],
                                           earlier["source"]["lines"]])
        self.assertEqual({"TST_LFS_2022.dta": ["Region"]}, earlier["raw_inputs"])
        self.assertEqual([[1, "Alpha", 1], [2, "Beta", 2]],
                         earlier["profiles"][0]["codes"])
        today = earlier["today"][0]
        self.assertEqual(("Region", True), (today["column"], today["present"]))
        self.assertEqual(["Alpha", "Beta", "Gamma"], [code[1] for code in today["codes"]])
        self.assertIn(LINE, text)
        self.assertLess(text.index("An invented reply."), text.index(LINE))

    def test_a_plain_question_offers_the_tool_and_adds_no_text(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_plain_question_offers_nothing_and_adds_no_text, and it
        # asserted assertNotIn(ey.TOOL, script.offered[0]). (W) A message
        # with no special word now gets the tool. (C) It still gets no
        # field and no source line when the agent does not call the tool.
        script = SpyScript()
        code, _lines, text, talks = self.run_talk(script, PLAIN)
        self.assertEqual(0, code, text)
        self.assertIn(ey.TOOL, script.offered[0])
        self.assertNotIn(OLD_PART, talks[0]["opening"])
        self.assertNotIn("Earlier year:", text)

    def test_a_later_message_gets_the_tool_and_no_field(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_later_message_gets_the_look_up_as_a_field. It asserted that
        # only the second message got the tool ([False, True]) and that the
        # second message held the look-up as the field earlier_year. Both
        # messages now get the tool, and no message holds the field.
        script = SpyScript()
        code, _lines, text, talks = self.run_talk(script, PLAIN, ASKED)
        self.assertEqual(0, code, text)
        self.assertEqual([True, True], [ey.TOOL in names for names in script.offered])
        second = talks[0]["openings"][1]
        # CHANGED (2026-10-27, the card agent): a later message holds its
        # number. Owner, 2026-10-26: "Yes please".
        # CHANGED (2026-11-14, card procedure): the later message has the
        # key "reminder", the short note of the card procedure.
        self.assertEqual({"message_type": "person_message", "number": 2,
                          "text": ASKED,
                          "reminder": card_conversation.REMINDER_NOTE}, second)
        self.assertEqual(0, text.count(LINE))

    def test_compare_with_a_year_offers_every_tool_and_asks_nothing(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_compare_with_a_year_is_no_comparison. It asserted that
        # "Compare subnatid1 with 2022" got no comparison tool, no submit
        # tool and no request_change (earlier_only). No word takes a tool
        # away now: the message gets the tool of another year, the search
        # tools and request_change. (C) No token question comes, because
        # the agent calls no comparison tool.
        script = SpyScript()
        code, _lines, text, talks = self.run_talk(script, COMPARE)
        self.assertEqual(0, code, text)
        offered = script.offered[0]
        self.assertIn(ey.TOOL, offered)
        for name in (section_session.benchmark_tools.SEARCH_ILOSTAT_TOOL,
                     section_session.benchmark_tools.SEARCH_WDI_TOOL):
            self.assertIn(name, offered)
        # CHANGED (2026-10-27, the card agent): no mode, no request_change,
        # and the submit tool in every message. It asserted the mode
        # "question", request_change and no submit tool. Owner, 2026-10-26:
        # "Yes please" (one session).
        self.assertNotIn("mode", talks[0]["opening"])
        self.assertIn("submit_variable_proposal", offered)
        self.assertNotIn(stored_compare.QUESTION, text)
        self.assertNotIn(stored_compare.NOT_STORED, text)
        self.assertEqual(1, talks[0]["requests"])

    def test_a_source_asks_the_token_question_only_at_the_call(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_compare_with_a_year_and_a_source_still_asks_the_token_question.
        # It asserted that the words of SOURCE brought NOT_STORED and the
        # token question before the message, and that Enter sent nothing
        # ([] talks). The question now comes at the first comparison tool.
        # (C) With no call, no question, and the message is sent.
        script = SpyScript()
        code, _lines, text, talks = self.run_talk(script, SOURCE)
        self.assertEqual(0, code, text)
        self.assertNotIn(stored_compare.QUESTION, text)
        self.assertEqual(1, len(talks))

    def test_a_comparison_call_asks_the_token_question(self):
        # Added (2026-10-08, no word triggers): the other direction of the
        # test above, on a new run. (W) With a call, the question comes, and
        # Enter refuses the tool.
        search = (section_session.benchmark_tools.SEARCH_ILOSTAT_TOOL,
                  {"words": "subnatid1 region"})
        script = SpyScript([[search]])
        # The empty line after SOURCE answers the token question.
        code, _lines, text, talks = self.run_talk(script, SOURCE, "")
        self.assertEqual(0, code, text)
        self.assertIn(stored_compare.CALL_LEAD, text)
        self.assertIn(stored_compare.QUESTION, text)
        self.assertIn(stored_compare.CALL_SKIPPED, text)
        self.assertEqual({"status": "refused",
                          "reason": card_conversation.COMPARE_DECLINED},
                         talks[0]["replies"][0])

    def test_a_change_with_a_year_starts_in_question_mode(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_change_with_a_year_opens_change_mode_with_the_look_up. It
        # asserted message_mode(CHANGE) == CHANGE_MODE, one change session
        # with the full context, the look-up as the last part of its
        # opening and one source line. No word picks the mode now: the
        # message opens question mode, and the agent that finds a change
        # calls request_change. (C) With no request_change, no change
        # session starts and no look-up runs.
        self.assertFalse(hasattr(card_conversation, "message_mode"))
        script = SpyScript()
        code, _lines, text, talks = self.run_talk(script, CHANGE)
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(talks))
        opening = talks[0]["opening"]
        # CHANGED (2026-10-27, the card agent): the one session has no mode,
        # and CHANGE_SENT is gone. It asserted the mode "question" and no
        # CHANGE_SENT. Owner, 2026-10-26: "Yes please" (one session).
        self.assertNotIn("mode", opening)
        self.assertNotIn(OLD_PART, opening)
        self.assertIn(ey.TOOL, script.offered[0])
        self.assertFalse(hasattr(card_conversation, "CHANGE_SENT"))
        self.assertEqual(0, text.count(LINE))

    def test_a_change_request_keeps_the_tool_in_the_change_session(self):
        # Added (2026-10-07, earlier years in both modes). (W) The agent of
        # question mode asks for a change, and code sends the same message
        # in change mode. Both sessions get the tool.
        # CHANGED (2026-10-08): no typed yes ("just send it!!!"). The test
        # typed "yes" and asserted CHANGE_YES + "yes"; it now types nothing
        # and asserts the CHANGE_SENT line.
        # CHANGED (2026-10-08, no word triggers): the test was
        # test_a_change_request_keeps_the_look_up_in_the_change_session. It
        # asserted the look-up of code (the field earlier_year, year 2022)
        # in both openings and two source lines. The change session now
        # calls the tool itself, and its call gives the one source line.
        # CHANGED (2026-10-27, the card agent): one session, so the agent
        # calls the tool in the one session of the change, which has the
        # tool and the submit tool. The test asserted a question session
        # with request_change, then a change session, and CHANGE_SENT.
        # Owner, 2026-10-26: "Yes please" (one session).
        script = SpyScript([[CALL]])
        code, lines, text, talks = self.run_talk(script, CHANGE)
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(talks))
        change = talks[0]["opening"]
        self.assertNotIn("mode", change)
        self.assertEqual(CHANGE, change["person_message"])
        self.assertNotIn(OLD_PART, change)
        self.assertEqual([True], [ey.TOOL in names for names in script.offered])
        self.assertIn("submit_variable_proposal", script.offered[0])
        self.assertEqual(2022, talks[0]["replies"][0]["source"]["year"])
        self.assertEqual(1, text.count(LINE))

    def test_a_call_in_a_message_with_no_year_word_is_answered(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_call_in_a_message_that_did_not_ask_is_refused. It asserted
        # the refusal NOT_ASKED_EARLIER and no source line. The agent judges
        # when another year helps, so (W) the call is answered and its
        # source line shows.
        self.assertFalse(hasattr(card_conversation, "NOT_ASKED_EARLIER"))
        script = SpyScript([[CALL]])
        code, _lines, text, talks = self.run_talk(script, PLAIN)
        self.assertEqual(0, code, text)
        self.assertEqual(2022, talks[0]["replies"][0]["source"]["year"])
        self.assertIn(LINE, text)

    def test_a_long_survey_argument_keeps_the_reply_cap(self):
        # Added (2026-10-07, check round 2). (C) The fixture has no other
        # survey, so the schema has no survey input, but the agent can still
        # send one. A survey argument of 20,000 characters gave a tool reply
        # of 20,095 characters.
        script = SpyScript([[(ey.TOOL, {"variable": "subnatid1", "year": 2022,
                                        "survey": "S" * 20_000})]])
        code, _lines, text, talks = self.run_talk(script, ASKED)
        self.assertEqual(0, code, text)
        reply = talks[0]["replies"][0]
        self.assertEqual("refused", reply["status"])
        self.assertLessEqual(len(ey.to_json(reply)), 200)

    def test_a_repeat_call_is_no_progress(self):
        # (C) The agent asks again for the same look-up. Each repeat is no
        # progress, so the message stops 3 requests after the first call.
        # CHANGED (2026-10-08, no word triggers): the first call of the agent
        # is new now, because code runs no look-up before it. The test
        # asserted 3 requests and three repeats; it asserts 4 requests, one
        # answer and three repeats.
        repeat = [(ey.TOOL, {"variable": "subnatid1", "year": 2022})]
        script = RepeatScript([repeat])
        code, _lines, text, _talks = self.run_talk(script, ASKED)
        self.assertEqual(0, code, text)
        self.assertEqual(4, script.runner.record["requests"])
        statuses = [reply.get("status") for reply in script.runner.record["replies"]]
        self.assertEqual(["repeat"] * 3, statuses[1:])
        self.assertEqual(2022, script.runner.record["replies"][0]["source"]["year"])
        self.assertIn(card_conversation.STALL_LINE.format(stalls=3), text)

    def test_a_new_look_up_is_progress(self):
        # (W) The other direction: a look-up of another variable is
        # progress, so the stall comes one request later.
        # CHANGED (2026-10-08, no word triggers): the look-up of subnatid1
        # is new too now (code runs no first look-up), so the stall comes
        # after 5 requests. The test asserted 4.
        repeat = [(ey.TOOL, {"variable": "subnatid1", "year": 2022})]
        script = RepeatScript([[(ey.TOOL, {"variable": "urban", "year": 2022})], repeat])
        code, _lines, text, _talks = self.run_talk(script, ASKED)
        self.assertEqual(0, code, text)
        self.assertEqual(5, script.runner.record["requests"])
        first = script.runner.record["replies"][0]
        self.assertEqual(["The 2022 do-file has no block and no line that builds urban."],
                         first["notes"])
        self.assertIn("no line builds urban", text)


class FunctionTests(unittest.TestCase):
    # CHANGED (2026-10-08, no word triggers): test_names_source is gone with
    # names_source, asks_earlier and earlier_only. It asserted the source
    # words of five messages. The test below asserts that the functions are
    # gone.
    def test_the_word_functions_are_gone(self):
        for name in ("names_source", "asks_earlier", "earlier_only",
                     "EARLIER_WORDS"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(card_conversation, name))


if __name__ == "__main__":
    unittest.main()

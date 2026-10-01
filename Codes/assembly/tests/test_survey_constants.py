"""The survey constants from the folder names (build B2, spec S1).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S1: "Code fills harmonization ("GLD"),
countrycode, year, survname, vermast and veralt from the folder names, with
Codes/assembly/template_locals.py, which the assembly do-file already uses."
B2 plan decision B2-D28: the constants come from template_locals._Layout
with the Stata folder of the data, the same reading as the assembly.do
locals. Decision B2-D22: a value comes only from a folder name that fits,
with no upper-casing and no default V01 for veralt.

Each test compares template_locals.survey_constants with the locals that
template_locals.lines writes for the same folders, in both directions: a
folder that fits gives the local, and a folder that does not fit gives
None. The folders are invented layouts of test_template_locals.py. No
model, no network and no Stata.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness",
                CODES / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import stata_run  # noqa: E402
import template_locals  # noqa: E402
from survey_paths import find_stata_dir  # noqa: E402
from test_template_locals import LAYOUTS, make_layout  # noqa: E402

# The local of each constant in section 1.2 of the template.
LOCAL = {"countrycode": "country", "year": "year", "survname": "survey",
         "vermast": "vermast", "veralt": "veralt"}


def constants_and_locals(survey: Path) -> tuple[dict, dict]:
    """(survey_constants, the expanded locals of lines) for one survey."""
    stata = find_stata_dir(survey)
    save = stata_run.durable_save_dir(survey)
    found = template_locals.survey_constants(stata, save.parent)
    section, prep, _work = template_locals.lines(stata, save)
    known, problem = template_locals.folders("\n".join(section + prep))
    assert problem == "", problem
    return found, known


class TestTheConstantsEqualTheLocals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        cls.found = {kind: constants_and_locals(make_layout(cls.root / kind, kind))
                     for kind in LAYOUTS}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_pattern_gives_every_value_of_the_locals(self):
        found, known = self.found["pattern"]
        self.assertEqual({"countrycode": "THA", "year": 2004, "survname": "LFS",
                          "vermast": "V01", "veralt": "V02"},
                         {name: value for name, (value, _basis) in found.items()})
        for name, local in LOCAL.items():
            self.assertEqual(known[local], str(found[name][0]), name)
        self.assertIsInstance(found["year"][0], int)
        self.assertEqual("from the folder name THA_2004_LFS", found["year"][1])
        self.assertEqual("from the folder name THA_2004_LFS_V01_M",
                         found["vermast"][1])
        self.assertEqual("from the folder name THA_2004_LFS_V01_M_V02_A_GLD",
                         found["veralt"][1])

    def test_each_value_that_is_found_equals_its_local(self):
        for kind, (found, known) in self.found.items():
            for name, local in LOCAL.items():
                value = found[name][0]
                if value is None:
                    continue
                with self.subTest(kind=kind, name=name):
                    self.assertEqual(known[local], str(value))

    def test_a_name_that_does_not_fit_gives_no_value(self):
        # The survey folder THAILAND-LFS does not split into CCC_YYYY_SURV.
        found, known = self.found["name_does_not_split"]
        for name in ("countrycode", "year", "survname"):
            self.assertIsNone(found[name][0], name)
            self.assertEqual("", known[LOCAL[name]])
        # The master folder still reads as the folder name and _V01_M.
        self.assertEqual("V01", found["vermast"][0])

    def test_no_a_gld_folder_gives_no_veralt_and_no_default(self):
        # lines() writes the first version V01 for veralt; the constant
        # stays None (decision B2-D22).
        found, known = self.found["no_a_gld_folder"]
        self.assertEqual("V01", known["veralt"])
        self.assertEqual((None, "no _A_GLD folder"), found["veralt"])
        self.assertEqual("ASM", found["countrycode"][0])

    def test_no_master_folder_gives_no_versions(self):
        found, _known = self.found["no_master_folder"]
        self.assertEqual((None, "no master folder"), found["vermast"])
        self.assertIsNone(found["veralt"][0])
        self.assertEqual(("GEO", 2024, "LFS"), tuple(
            found[name][0] for name in ("countrycode", "year", "survname")))


class TestTwoMasterFolders(unittest.TestCase):
    """A survey folder with V01_M and V02_M: the folder of the data decides
    (B2 plan, C10). The plan's own scan of the survey folder is dropped."""

    def test_the_values_come_from_the_master_folder_of_the_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp).resolve() / "GLD" / "THA" / "THA_2004_LFS"
            (survey / "THA_2004_LFS_V01_M").mkdir(parents=True)
            stata = survey / "THA_2004_LFS_V02_M" / "Data" / "Stata"
            stata.mkdir(parents=True)
            (survey / "THA_2004_LFS_V02_M_V03_A_GLD" / "Work").mkdir(parents=True)
            pd.DataFrame({"hhid": [1, 2]}).to_stata(stata / "people.dta",
                                                    write_index=False, version=118)
            found, known = constants_and_locals(survey)
            self.assertEqual(("V02", "V03"), (found["vermast"][0], found["veralt"][0]))
            self.assertEqual(("V02", "V03"), (known["vermast"], known["veralt"]))

    def test_a_lower_case_code_is_not_upper_cased(self):
        # The other direction of decision B2-D22: a folder name with a lower
        # case code gives the code as it is written.
        found = template_locals.survey_constants(
            "/x/tha_2004_LFS/tha_2004_LFS_V01_M/Data/Stata",
            "/x/tha_2004_LFS/tha_2004_LFS_V01_M_V01_A_GLD/Work/harmonization-prep")
        self.assertEqual("tha", found["countrycode"][0])


if __name__ == "__main__":
    unittest.main()

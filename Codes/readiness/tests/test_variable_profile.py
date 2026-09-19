"""variable_profile: what the harmonizer workbook held, on demand.

The owner removed the workbook step on 2026-09-18 ("No we dont need it.
Just give the agent a tool to do this"). These tests prove that the tool
gives the numbers the workbook gave, in the readiness chat, the prep chat
and wba, and that it says what it sends and what it cut.

Two references pin the numbers. workbook_at_2537883.json holds the two
sheets of the workbook that prep built with the Python engine at commit
2537883, for fixture survey A. The Stata-built golden workbook of
2026-09-13 pins the statistics the historical Stata profiler gave. Both
references were built from the same fixture datasets.

The tests prove both directions: a correct call gives every number, and a
wrong call (not a .dta, an unknown variable, a path outside the survey)
gets a plain refusal. Every value in the fixtures is made up.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
READINESS = HERE.parents[1]
CODES = HERE.parents[2]
REPO = HERE.parents[3]
for folder in (READINESS, CODES / "assembly", CODES / "varprofile",
               REPO / "wba"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402

FIXTURES = CODES / "varprofile" / "tests" / "fixtures"
AT_2537883 = FIXTURES / "golden" / "workbook_at_2537883.json"
STATA_GOLDEN = FIXTURES / "golden" / "twinfix_2021_lfs_raw_harmonizer_workbook.xlsx"
DATASETS = ("B_upper.dta", "a_lower.dta")
COUNTS = ("total_obs", "nonmissing", "missing", "distinct_nonmissing")
NUMBERS = ("mean", "min", "max")
TEXTS = ("storage_type", "variable_label", "display_format",
         "value_label_name", "rule_based_type", "classification_reason",
         "review_flag")


def text(value) -> str:
    """An empty workbook cell reads back as None; the tool says ""."""
    return "" if value is None else str(value)


def tree(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


class ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "TWINFIX_2021_LFS"
        self.stata = self.survey / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        for name in DATASETS:
            shutil.copy2(FIXTURES / "dta" / "A" / name, self.stata / name)
        self.tools = survey_tools.SurveyTools(self.survey)

    def profile(self, dataset: str, variables=None) -> dict:
        return json.loads(self.tools.variable_profile(
            f"Data/Stata/{dataset}", variables))


class TestTheNumbersAreTheWorkbooksNumbers(ProfileCase):
    def test_every_variable_matches_the_workbook_of_2537883(self):
        pinned = json.loads(AT_2537883.read_text(encoding="utf-8"))
        rows = {(r["source_dataset"], r["variable"]): r
                for r in pinned["raw_variable_profile"]}
        seen = set()
        for dataset in DATASETS:
            for entry in self.profile(dataset)["variables"]:
                key = (dataset, entry["variable"])
                seen.add(key)
                old = rows[key]
                for field in TEXTS:
                    self.assertEqual(text(old[field]), entry[field], (key, field))
                for field in COUNTS + NUMBERS:
                    self.assertEqual(old[field], entry[field], (key, field))
        self.assertEqual(set(rows), seen, "every workbook row, no other")

    def test_every_category_matches_the_workbook_of_2537883(self):
        pinned = json.loads(AT_2537883.read_text(encoding="utf-8"))
        old = sorted((r["source_dataset"], r["variable"], r["raw_value"],
                      text(r["value_label"]), r["n_obs"], r["value_kind"])
                     for r in pinned["categorical_values"])
        new = []
        for dataset in DATASETS:
            for entry in self.profile(dataset)["variables"]:
                for code in entry.get("categorical_values", []):
                    new.append((dataset, entry["variable"], code["raw_value"],
                                code["value_label"], code["n_obs"],
                                entry["value_kind"]))
        self.assertEqual(old, sorted(new))
        self.assertTrue(old, "the fixture has categorical variables")

    def test_the_statistics_match_the_stata_golden(self):
        import openpyxl

        book = openpyxl.load_workbook(STATA_GOLDEN, read_only=True)
        try:
            values = iter(book["raw_variable_profile"].values)
            head = next(values)
            golden = {(r["source_dataset"], r["variable"]): r
                      for r in (dict(zip(head, row)) for row in values)}
        finally:
            book.close()
        fields = ("storage_type", "display_format", "value_label_name",
                  "rule_based_type", "classification_reason", "review_flag")
        for dataset in DATASETS:
            for entry in self.profile(dataset)["variables"]:
                old = golden[(dataset, entry["variable"])]
                for field in fields:
                    self.assertEqual(text(old[field]), entry[field],
                                     (entry["variable"], field))
                for field in COUNTS + NUMBERS:
                    self.assertEqual(old[field], entry[field],
                                     (entry["variable"], field))

    def test_the_tool_uses_the_profiler_code_itself(self):
        import python_profiles as pp

        path = self.stata / "B_upper.dta"
        frame, meta = pp.read_dta(path)
        rows = pp._profile_frame(frame, meta, path, path.name)
        answer = self.profile("B_upper.dta")
        self.assertEqual([r["variable"] for r in rows],
                         [e["variable"] for e in answer["variables"]])
        for row, entry in zip(rows, answer["variables"]):
            self.assertEqual(pp.g16(row["mean"]),
                             pp.g16(entry["mean"]) if entry["mean"] is not None
                             else "", row["variable"])
        self.assertEqual(24, answer["rows"])
        self.assertEqual(15, answer["variables_in_file"])


class TestNarrowingAndCaps(ProfileCase):
    def test_variables_narrows_the_answer_in_the_order_asked(self):
        answer = self.profile("B_upper.dta", ["sex", "age"])
        self.assertEqual(["sex", "age"],
                         [e["variable"] for e in answer["variables"]])
        self.assertNotIn("not_shown", answer)
        # A text list works too, split on commas and spaces.
        self.assertEqual(answer, self.profile("B_upper.dta", "sex, age"))

    def test_the_answer_says_it_sends_values(self):
        answer = self.profile("B_upper.dta")
        self.assertIn("mean", answer["sends"])
        self.assertIn("codes", answer["sends"])

    def test_without_variables_the_answer_is_capped_and_says_what_was_cut(self):
        tools = self.tools
        tools.PROFILE_MAX_VARIABLES = 4
        tools.PROFILE_MAX_CODES = 1
        answer = json.loads(tools.variable_profile("Data/Stata/B_upper.dta"))
        self.assertEqual(4, len(answer["variables"]))
        self.assertIn("11 variable(s) not shown", answer["not_shown"])
        self.assertIn("longcat", answer["not_shown"])
        sex = next(e for e in answer["variables"] if e["variable"] == "sex")
        self.assertEqual(1, len(sex["categorical_values"]))
        self.assertGreater(sex["codes_not_shown"], 0)
        self.assertIn("codes_cut", answer)
        # Named, the same variable shows every code.
        named = json.loads(tools.variable_profile("Data/Stata/B_upper.dta",
                                                  ["sex"]))
        self.assertNotIn("codes_not_shown", named["variables"][0])

    def test_the_size_cap_keeps_the_answer_valid_json(self):
        original = survey_tools.MAX_TEXT_CHARS
        survey_tools.MAX_TEXT_CHARS = 3000
        self.addCleanup(setattr, survey_tools, "MAX_TEXT_CHARS", original)
        text_answer = self.tools.variable_profile("Data/Stata/B_upper.dta")
        answer = json.loads(text_answer)
        self.assertLess(len(text_answer), 3000)
        self.assertLess(len(answer["variables"]), 15)
        self.assertIn("not shown", answer["not_shown"])


class TestRefusals(ProfileCase):
    def test_a_file_that_is_not_a_dta_is_refused_plainly(self):
        (self.stata / "extra.csv").write_text("a,b\n1,2\n")
        answer = self.tools.variable_profile("Data/Stata/extra.csv")
        self.assertIn("is not a .dta", answer)

    def test_an_unknown_variable_is_named_with_the_real_ones(self):
        answer = self.tools.variable_profile("Data/Stata/B_upper.dta",
                                             ["nope"])
        self.assertIn("no variable 'nope'", answer)
        self.assertIn("hhid", answer)

    def test_a_path_outside_the_survey_is_refused(self):
        with self.assertRaises(PermissionError):
            self.tools.variable_profile(str(FIXTURES / "dta" / "A"
                                            / "B_upper.dta"))

    def test_it_writes_nothing(self):
        before = tree(self.survey)
        self.tools.variable_profile("Data/Stata/B_upper.dta")
        self.assertEqual(before, tree(self.survey))


class TestInAllThreeAgents(ProfileCase):
    def expected(self) -> str:
        return self.tools.variable_profile("Data/Stata/B_upper.dta", ["sex"])

    def test_the_readiness_and_the_prep_chat_mount_and_run_it(self):
        for stage in ("readiness", "prep"):
            tools, dispatch = rc.build_tools(None, None,
                                             survey_root=self.survey,
                                             stage=stage)
            names = [t["name"] for t in tools]
            self.assertEqual(1, names.count("variable_profile"), stage)
            self.assertEqual(self.expected(), dispatch(
                "variable_profile", {"path": "Data/Stata/B_upper.dta",
                                     "variables": ["sex"]}), stage)

    def test_wba_mounts_and_runs_it(self):
        import wba

        names = [t["name"] for t in wba.tool_schemas()]
        self.assertEqual(1, names.count("variable_profile"))
        dispatch = wba.build_dispatch(wba.WorkspaceTools(self.survey))
        self.assertEqual(self.expected(), dispatch(
            "variable_profile", {"path": "Data/Stata/B_upper.dta",
                                 "variables": ["sex"]}))

    def test_it_is_a_read_tool_with_no_gate(self):
        self.assertNotIn("variable_profile", rc.GATED_TOOLS)
        # A headless mount accepts it.
        rc.assert_no_gated_tools(["variable_profile"])

    def test_the_description_says_it_sends_values(self):
        described = {s["name"]: s["description"]
                     for s in survey_tools.tool_schemas()}
        folded = " ".join(described["variable_profile"].split())
        self.assertIn("It sends values", folded)
        self.assertIn("says what was cut", folded)


if __name__ == "__main__":
    unittest.main()

"""The self-test for the prep fixtures.

It proves the four builders in both directions. The fixtures carry
what the boundary and behavior tests need: the sentinels sit in data
cells, the merge and the append qualify under the real analyzer, the
completeness reports carry the real field set, and the workbook holds
a protected human decision beside every machine state. And the
fixtures block nothing: the real analyzer and the real pipeline
readers accept them without a special case.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyreadstat

TESTS = Path(__file__).resolve().parent
CODES = TESTS.parents[1]
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import prep_fixtures as pf  # noqa: E402


def load(name: str):
    """Import a pipeline module at call time, path re-inserted first.

    run_harmonization_prep removes the relationships and varprofile
    folders from sys.path after its own imports, and other tests in
    this folder run that code. An import that trusts a module-level
    insertion fails when those tests run first, so every test imports
    through this helper instead.
    """
    import importlib  # noqa: PLC0415

    for folder in (CODES / "relationships", CODES / "varprofile"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    return importlib.import_module(name)


def read_all(fx: dict) -> dict[str, pd.DataFrame]:
    return {path.name: pd.read_stata(path, convert_categoricals=False)
            for path in fx["datasets"]}


class TestMiniSurvey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.fx = pf.make_mini_survey(Path(cls._tmp.name))
        cls.frames = read_all(cls.fx)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_dataset_reads_back_with_pandas(self):
        self.assertEqual(
            ["household.dta", "persons_visit1.dta", "persons_visit2.dta"],
            sorted(self.frames))
        self.assertEqual((60, 5), self.frames["household.dta"].shape)
        self.assertEqual((180, 9), self.frames["persons_visit1.dta"].shape)
        self.assertEqual((150, 9), self.frames["persons_visit2.dta"].shape)

    def test_the_keys_carry_the_designed_shapes(self):
        household = self.frames["household.dta"]
        visit1 = self.frames["persons_visit1.dta"]
        visit2 = self.frames["persons_visit2.dta"]
        self.assertEqual(60, household["hhid"].nunique())
        self.assertEqual(60, len(household))
        self.assertEqual(set(household["hhid"]), set(visit1["hhid"]))
        self.assertFalse(set(household["hhid"]) & set(visit2["hhid"]))
        for visits in (visit1, visit2):
            pairs = visits[["hhid", "pid"]].drop_duplicates()
            self.assertEqual(len(visits), len(pairs))
        self.assertFalse(set(visit1["persid"]) & set(visit2["persid"]))

    def test_sentinels_sit_in_data_cells_only(self):
        text_columns = {"household.dta": "hh_note",
                        "persons_visit1.dta": "contact",
                        "persons_visit2.dta": "contact"}
        number_columns = {"household.dta": "income",
                          "persons_visit1.dta": "wage",
                          "persons_visit2.dta": "wage"}
        for name, frame in self.frames.items():
            self.assertIn(pf.SENTINEL_TEXT,
                          set(frame[text_columns[name]]), name)
            column = frame[number_columns[name]]
            self.assertEqual(float(pf.SENTINEL_NUMBER),
                             float(column.max()), name)
        for path in self.fx["datasets"]:
            _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
            label_text = " ".join(
                str(value) for value in
                (meta.column_names_to_labels or {}).values())
            for mapping in (meta.variable_value_labels or {}).values():
                label_text += " " + " ".join(str(v) for v in mapping.values())
            self.assertNotIn(pf.SENTINEL_TEXT, label_text, path.name)
            self.assertNotIn(str(pf.SENTINEL_NUMBER), label_text, path.name)

    def test_completeness_reports_carry_the_real_field_set(self):
        import json

        self.assertEqual(3, len(self.fx["completeness"]))
        for path in self.fx["completeness"]:
            self.assertTrue(path.is_file(), path)
            report = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(pf.REAL_TOP_KEYS), set(report), path)
            self.assertEqual(set(pf.REAL_COUNT_KEYS),
                             set(report["counts"]), path)
            self.assertTrue(report["variables"], path)
            for entry in report["variables"]:
                self.assertEqual(set(pf.REAL_VARIABLE_KEYS), set(entry), path)

    def test_the_pipeline_reader_finds_every_report(self):
        interpret_datasets = load("interpret_datasets")
        summaries = interpret_datasets.load_completeness(
            self.fx["metadata_dir"])
        self.assertEqual(3, len(summaries))
        names = {Path(str(s["dataset"]).replace("\\", "/")).name
                 for s in summaries}
        self.assertEqual({"household.dta", "persons_visit1.dta",
                          "persons_visit2.dta"}, names)

    def test_the_real_analyzer_proves_the_merge_and_the_append(self):
        dr = load("dataset_relationships")
        report = dr.analyze(self.fx["stata_dir"])
        verdicts = {d["name"]: d["verdict"] for d in report["datasets"]}
        self.assertEqual({"household.dta": "CONSIDER",
                          "persons_visit1.dta": "CONSIDER",
                          "persons_visit2.dta": "CONSIDER"}, verdicts)
        links = [link for link in report["links"]
                 if {link["a"], link["b"]} == {"household.dta",
                                               "persons_visit1.dta"}]
        self.assertEqual(1, len(links), report["links"])
        link = links[0]
        self.assertEqual("hhid", link["on"])
        self.assertEqual("1:m", link["cardinality"])
        self.assertEqual("household.dta",
                         link["a"] if link["one_side"] == "a" else link["b"])
        self.assertGreaterEqual(link["overlap"], 0.5)
        merged_set = next(s for s in report["merge_sets"]
                          if "persons_visit1.dta" in s["members"])
        self.assertIn("household.dta", merged_set["members"])
        self.assertEqual(1, len(report["appends"]), report["appends"])
        self.assertEqual(sorted([merged_set["set"], "persons_visit2.dta"]),
                         sorted(report["appends"][0]["sets"]))

    def test_the_schema_tree_holds_six_concepts_with_one_derived(self):
        files = sorted(self.fx["schema_root"].rglob("VAR-*.md"))
        self.assertEqual(6, len(files))
        self.assertEqual(self.fx["schema_root"],
                         Path(self._tmp.name) / "GLD Schema")
        roles = []
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), path)
            self.assertIn("variable_id: VAR-", text)
            self.assertIn("question_keywords:", text)
            self.assertIn("## Definition", text)
            roles.append("derived_preferred" in text)
        self.assertEqual(1, sum(roles))
        wage = next(p for p in files if p.name == "VAR-wage_no_compen.md")
        self.assertIn("data_type: numeric_continuous",
                      wage.read_text(encoding="utf-8"))
        lstatus = next(p for p in files if p.name == "VAR-lstatus.md")
        self.assertIn('label: "Unemployed"',
                      lstatus.read_text(encoding="utf-8"))


class TestMiniSurveyVariants(unittest.TestCase):
    def test_the_schema_root_is_injectable(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "elsewhere" / "schema"
            fx = pf.make_mini_survey(Path(tmp) / "build", schema_root=custom)
            self.assertEqual(custom, fx["schema_root"])
            self.assertEqual(6, len(list(custom.rglob("VAR-*.md"))))

    def test_the_running_id_variant_adds_the_hazard_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            fx = pf.make_mini_survey(Path(tmp), with_running_id=True)
            frames = read_all(fx)
            self.assertNotIn("rowno", frames["household.dta"].columns)
            for name, count in (("persons_visit1.dta", 180),
                                ("persons_visit2.dta", 150)):
                rowno = frames[name]["rowno"]
                self.assertEqual(list(range(1, count + 1)),
                                 [int(v) for v in rowno])


class TestLoneSurvey(unittest.TestCase):
    def test_one_dataset_with_the_flat_completeness_layout(self):
        interpret_datasets = load("interpret_datasets")
        with tempfile.TemporaryDirectory() as tmp:
            fx = pf.make_lone_survey(Path(tmp))
            self.assertEqual(1, len(fx["datasets"]))
            frame = pd.read_stata(fx["datasets"][0],
                                  convert_categoricals=False)
            self.assertEqual((60, 5), frame.shape)
            flat = fx["metadata_dir"] / "variable_completeness.json"
            self.assertEqual([flat], fx["completeness"])
            self.assertTrue(flat.is_file())
            summaries = interpret_datasets.load_completeness(
                fx["metadata_dir"])
            self.assertEqual(1, len(summaries))
            self.assertIn(pf.SENTINEL_TEXT, set(frame["hh_note"]))
            self.assertEqual(float(pf.SENTINEL_NUMBER),
                             float(frame["income"].max()))


class TestUnlabelledSurvey(unittest.TestCase):
    def test_no_labels_anywhere_and_the_report_says_so(self):
        import json

        with tempfile.TemporaryDirectory() as tmp:
            fx = pf.make_unlabelled_survey(Path(tmp))
            self.assertEqual(2, len(fx["datasets"]))
            for path in fx["datasets"]:
                _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
                labels = [value for value in
                          (meta.column_names_to_labels or {}).values()
                          if value]
                self.assertEqual([], labels, path.name)
                self.assertEqual({}, dict(meta.variable_value_labels or {}),
                                 path.name)
            for path in fx["completeness"]:
                report = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(set(pf.REAL_TOP_KEYS), set(report))
                self.assertGreater(report["counts"]["no_variable_label"], 0)
                self.assertGreater(report["counts"]["unresolved"], 0)
            frames = read_all(fx)
            self.assertIn(pf.SENTINEL_TEXT,
                          set(frames["persons_visit1.dta"]["contact"]))


class TestMappedSurvey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.fx = pf.make_mapped_survey(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _profile_rows(self):
        import openpyxl

        book = openpyxl.load_workbook(self.fx["workbook"])
        self.addCleanup(book.close)
        rows = list(book["raw_variable_profile"].values)
        header = list(rows[0])
        return book, [dict(zip(header, row)) for row in rows[1:]]

    def test_the_workbook_sits_where_the_pipeline_looks(self):
        wl = load("workbook_labels")
        self.assertEqual([self.fx["workbook"]],
                         wl.find_workbooks(self.fx["survey"]))

    def test_every_review_state_is_present_and_the_human_row_is_marked(self):
        book, rows = self._profile_rows()
        states = {(row["harmonizer_review_status"] or "") for row in rows}
        self.assertEqual({"", "not_reviewed", "machine_proposed",
                          "needs_review", "approved"}, states)
        by_var = {(r["source_dataset"], r["variable"]): r for r in rows}
        human = by_var[("persons_visit1.dta", "age")]
        self.assertEqual("approved", human["harmonizer_review_status"])
        self.assertEqual("age", human["selected_gld_target"])
        flagged = by_var[("persons_visit1.dta", "empstat")]
        self.assertEqual("needs_review",
                         flagged["harmonizer_review_status"])
        self.assertEqual("a data refresh flagged this row",
                         flagged["harmonizer_note"])
        wage = by_var[("persons_visit1.dta", "wage")]
        self.assertEqual(float(pf.SENTINEL_NUMBER), float(wage["max"]))
        values = list(book["categorical_values"].values)
        header = list(values[0])
        value_rows = [dict(zip(header, row)) for row in values[1:]]
        self.assertTrue(any(r["variable"] == "sex"
                            and r["value_label"] == "Male"
                            for r in value_rows))

    def test_the_mapped_survey_still_carries_the_mini_datasets(self):
        frames = read_all(self.fx)
        self.assertEqual(3, len(frames))
        self.assertEqual((180, 9), frames["persons_visit1.dta"].shape)


if __name__ == "__main__":
    unittest.main()

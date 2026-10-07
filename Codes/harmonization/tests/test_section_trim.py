"""Tests of the trim before the fill session (B3).

Added (2026-09-30, GEO section run). The fill sees the profiles of the
shortlisted columns and the listed questions only, but its tools keep every
column name. No model call happens.

CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey, so
the no_source cases mark urban no_source.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import section_session  # noqa: E402
import test_section_session as session_tests  # noqa: E402


class SectionTrimTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.shared = geo.geo_shared(self)
        self.categories = geo.geo_categories()

    def trim(self, find=None, variables=geo.GEO):
        return section_session.trim_evidence(
            self.shared, self.categories, find or geo.good_find(), variables)

    def test_only_the_shortlisted_columns_and_questions_are_kept(self):
        evidence = self.trim()
        names = [column["variable"] for column in evidence["columns"]]
        self.assertEqual(["Region", "Urban_Rural"], names)
        # A shortlisted column keeps its full profile entry.
        self.assertEqual(geo.geo_columns()[2], evidence["columns"][0])
        self.assertEqual(["Alpha", "Beta", "Gamma"],
                         [value["value_label"] for value in
                          evidence["categories"]["Region"]["values"]])
        self.assertNotIn("district_name", evidence["categories"])
        self.assertNotIn(geo.CATEGORY_SENTINEL, json.dumps(evidence))
        self.assertNotIn(str(geo.MEAN_SENTINEL), json.dumps(evidence))
        self.assertEqual(["Q10", "Q11"],
                         [question["id"] for question in evidence["questions"]])
        find = geo.good_find()
        find["questions"].append(geo.question("Q99"))
        self.assertNotIn("Q99", [question["id"] for question in
                                 self.trim(find)["questions"]])

    def test_the_count_line_names_k_of_n(self):
        self.assertEqual("columns shown: 2 of 6", self.trim()["columns_shown"])
        find = geo.good_find()
        find["shortlist"]["urban"]["columns"] = ["Urban_Rural", "income"]
        self.assertEqual("columns shown: 3 of 6",
                         self.trim(find)["columns_shown"])

    def test_a_no_source_variable_adds_nothing(self):
        evidence = self.trim(geo.no_source(geo.good_find()), variables=["urban"])
        self.assertEqual([], evidence["columns"])
        self.assertEqual({}, evidence["categories"])
        self.assertEqual([], evidence["questions"])
        self.assertTrue(evidence["shortlist"]["urban"]["no_source"])

    def test_the_slice_of_one_variable(self):
        evidence = self.trim(variables=["urban"])
        self.assertEqual(["Urban_Rural"],
                         [column["variable"] for column in evidence["columns"]])
        self.assertEqual(["Q11"],
                         [question["id"] for question in evidence["questions"]])
        self.assertEqual(["urban"], list(evidence["shortlist"]))
        self.assertEqual("columns shown: 1 of 6", evidence["columns_shown"])

    def test_an_empty_slice_reads_no_profile(self):
        with mock.patch.object(section_session.ColumnProfileStore, "read",
                               side_effect=AssertionError("read")) as read:
            evidence = self.trim(geo.no_source(geo.good_find()),
                                 variables=["urban"])
        read.assert_not_called()
        self.assertEqual("columns shown: 0 of 6", evidence["columns_shown"])

    def test_a_column_in_two_shortlists_is_read_once(self):
        find = geo.good_find()
        find["shortlist"]["urban"] = {"columns": ["Region", "Urban_Rural"],
                                      "question_ids": ["Q10", "Q11"]}
        evidence = self.trim(find)
        self.assertEqual(["Region", "Urban_Rural"],
                         [column["variable"] for column in evidence["columns"]])
        self.assertEqual(["Q10", "Q11"],
                         [question["id"] for question in evidence["questions"]])
        self.assertEqual("columns shown: 2 of 6", evidence["columns_shown"])

    def test_more_than_fifty_columns_are_read_in_parts(self):
        self.shared["columns"] = [
            dict(geo.geo_columns()[5], variable=f"c{index:02d}")
            for index in range(60)]
        shortlist = {f"v{number}": {
            "columns": [f"c{number * 5 + index:02d}" for index in range(5)],
            "question_ids": []} for number in range(12)}
        find = {"questions": [], "shortlist": shortlist}
        evidence = section_session.trim_evidence(
            self.shared, self.categories, find, list(shortlist))
        self.assertEqual(60, len(evidence["columns"]))
        self.assertEqual("columns shown: 60 of 60", evidence["columns_shown"])

    def test_a_missing_entry_is_refused(self):
        find = geo.good_find()
        del find["shortlist"]["urban"]
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "no entry for urban"):
            self.trim(find)


class FillToolTests(unittest.TestCase):
    """The trim inside the fill session: the tools keep every column."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.build = geo.write_geo_payload(self)

    def test_the_tools_keep_every_column_name(self):
        runners = []
        section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["urban"],
            find=geo.good_find(), batch_id="b1",
            column_loader=lambda: {},
            runner_factory=geo.factory(runners, [
                [("read_column_profiles", {"columns": ["income"]}),
                 geo.call("urban", geo.urban_recode())]]))
        runner = runners[0]
        tools = {tool["name"]: tool for tool in runner.tools}
        names = [column["variable"] for column in geo.geo_columns()]
        # CHANGED (2026-10-07, small [s] context): the two tools accept every
        # column name with no list of allowed values. A column item is a
        # string with the short description; the first message lists the
        # names once in "column_names". The test asserted that the enum of
        # read_column_profiles and the first "anyOf" branch of the cross-tab
        # (CHANGED 2026-10-04, temporary variables) each held every column
        # name. The rule of the test stays: the tools keep every column
        # name, and a column outside the shortlist answers with its profile
        # (below). Owner, 2026-10-06: "no thats fine... we need
        # descriptions".
        for name in ("read_column_profiles", "cross_tabulate_columns"):
            items = tools[name]["input_schema"]["properties"]["columns"]["items"]
            self.assertEqual("string", items["type"])
            self.assertNotIn("enum", json.dumps(items))
            self.assertIn("A column name of the assembled dataset",
                          items["description"])
        opening = json.loads(runner.texts[0])
        self.assertEqual(names, opening["column_names"])
        self.assertEqual("columns shown: 1 of 6",
                         opening["evidence"]["columns_shown"])
        # A column outside the shortlist answers with its profile.
        answer = runner.replies[0][0]
        self.assertEqual(["income"], [column["variable"]
                                      for column in answer["columns"]])
        self.assertEqual("accepted", runner.replies[0][1]["status"])

    def test_a_find_without_the_entry_is_refused_before_any_folder(self):
        find = geo.good_find()
        del find["shortlist"]["urban"]
        paid = mock.Mock(side_effect=AssertionError("paid"))
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "no shortlist entry"):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=["urban"],
                find=find, batch_id="b1", runner_factory=paid)
        paid.assert_not_called()
        self.assertFalse((self.root / "Work" / "harmonization"
                          / "variables").exists())

    def test_a_changed_shared_payload_is_refused_before_any_request(self):
        path = self.build.shared_path
        original = path.read_bytes()
        path.write_bytes(original.replace(b'"Region of residence"',
                                          b'"Region of residenceX"', 1))
        self.assertNotEqual(original, path.read_bytes())
        paid = mock.Mock(side_effect=AssertionError("paid"))
        with self.assertRaises(section_session.SectionSessionError):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=["urban"],
                find=geo.good_find(), batch_id="b1", runner_factory=paid)
        paid.assert_not_called()
        self.assertFalse((self.root / "Work" / "harmonization"
                          / "variables").exists())
        path.write_bytes(original)
        runners = []
        result = section_session.run_section_fill(
            self.root, self.build, section="GEO", variables=["urban"],
            find=geo.good_find(), batch_id="b1",
            runner_factory=geo.factory(runners, [
                [geo.call("urban", geo.urban_recode())]]))
        self.assertEqual(["urban"], list(result.accepted))
        # A changed categorical profile stops the slot before a request.
        categories = self.build.categorical_profiles_path
        original = categories.read_bytes()
        categories.write_bytes(original.replace(b'"Alpha"', b'"Alphx"', 1))
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "categorical profile"):
            section_session.run_section_fill(
                self.root, self.build, section="GEO", variables=["urban"],
                find=geo.good_find(), batch_id="b2", runner_factory=paid)
        paid.assert_not_called()
        self.assertFalse((self.root / "Work" / "harmonization" / "variables"
                          / "urban" / "attempts" / "b2-urban").exists())


if __name__ == "__main__":
    unittest.main()

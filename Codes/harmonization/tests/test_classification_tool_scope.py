"""The classification tool takes industry and occupation columns only (B3, R7).

Added (2026-10-01, build B3). Owner: "Yes it should accept only industry and
occupation..." The tool analyze_gld_classification accepts only a column
that the find shortlisted for industry_orig, industrycat_isic,
industrycat10, occup_orig, occup_isco or occup. Any other column gets a
refusal with the reason, before any data read, and the refusal counts as no
progress.

Every column, code and value in here is invented (the GEO fixture of the
section session tests). A scripted runner answers the fill, so no model call
and no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import section_session  # noqa: E402
import test_section_session as session_tests  # noqa: E402

TOOL = section_session.CLASSIFICATION_TOOL
REFUSED = "the find did not shortlist it for an industry or occupation variable"


class TheToolScopeTests(unittest.TestCase):
    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)
        self.columns = {"hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2],
                        "Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                        "district_name": ["Northside", "Southside", "Northside", ""],
                        "income": [111.0, 4510.0, float("nan"), 111.0]}
        self.loads = 0

    def loader(self):
        self.loads += 1
        return self.columns

    def fill(self, requests, *, extra=None, batch="b1"):
        """A fill of industrycat_isic and urban. The find shortlists income
        for industrycat_isic and Urban_Rural for urban. ``extra`` adds
        shortlist entries of variables outside the batch."""
        variables = ("industrycat_isic", "urban")
        build = geo.write_geo_payload(self, variables=variables)
        find = geo.batch_find()
        find["shortlist"]["industrycat_isic"] = {"columns": ["income"],
                                                 "question_ids": []}
        find["shortlist"] = {name: find["shortlist"][name] for name in variables}
        find["shortlist"].update(extra or {})
        runners: list = []
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(variables), find=find,
            batch_id=batch, runner_factory=geo.factory(runners, requests),
            column_loader=self.loader)
        return runners[0]

    @staticmethod
    def call(column):
        return (TOOL, {"classification": "isic", "column": column, "width": 4,
                       "documented_version": "isic_4"})

    def test_a_column_of_the_industry_shortlist_runs_the_tool(self):
        runner = self.fill([[self.call("income")]])
        reply = runner.replies[0][0]
        self.assertNotEqual("refused", reply.get("status"))
        self.assertEqual(4, reply["width"])
        self.assertEqual(1, self.loads)
        self.assertEqual(0, runner.dispatch.__self__.consecutive_no_progress)

    def test_the_whole_find_counts_also_a_sibling_outside_the_batch(self):
        # Region is on the shortlist of industry_orig only. industry_orig is
        # not in the batch, but the whole find of the agent counts.
        runner = self.fill([[self.call("Region")]], extra={
            "industry_orig": {"columns": ["Region"], "question_ids": []}})
        reply = runner.replies[0][0]
        self.assertNotEqual("refused", reply.get("status"))
        self.assertEqual({"nonmissing_cases": 4, "distinct_codes": 3,
                          "observed_lengths": [1], "minimum_code": "1",
                          "maximum_code": "3"}, reply["code_shape"])
        # The other direction: with no industry_orig entry, Region is refused.
        self.loads = 0
        runner = self.fill([[self.call("Region")]], batch="b2")
        self.assertEqual("refused", runner.replies[0][0]["status"])
        self.assertEqual(0, self.loads)

    def test_another_column_is_refused_with_the_reason_and_reads_no_data(self):
        # Urban_Rural is on the shortlist of urban only. hhid and
        # district_name are on no shortlist. district_name holds names, so
        # the refusal of R7 comes before the code guard.
        runner = self.fill([[self.call("Urban_Rural")], [self.call("hhid")],
                            [self.call("district_name")]])
        for request, column in zip(runner.replies, ("Urban_Rural", "hhid",
                                                    "district_name")):
            with self.subTest(column=column):
                reply = request[0]
                self.assertEqual("refused", reply["status"])
                self.assertIn(f"{column} is refused: {REFUSED}", reply["reason"])
                self.assertNotIn("not classification codes", reply["reason"])
        self.assertEqual(0, self.loads)
        # Each refusal counts as no progress.
        self.assertEqual(3, runner.dispatch.__self__.consecutive_no_progress)

    def test_the_accepted_columns_come_from_the_six_variables(self):
        find = {"shortlist": {
            "industry_orig": {"columns": ["A"], "question_ids": []},
            "industrycat_isic": {"columns": ["B"], "question_ids": []},
            "industrycat10": {"columns": ["C"], "question_ids": []},
            "occup_orig": {"columns": ["D"], "question_ids": []},
            "occup_isco": {"columns": ["E", "B"], "question_ids": []},
            "occup": {"columns": ["F"], "question_ids": []},
            "urban": {"columns": ["G"], "question_ids": []},
        }}
        self.assertEqual(frozenset("ABCDEF"),
                         section_session.classification_columns(find))
        # A no_source entry adds no column, also when it holds a column list
        # (invented). A missing shortlist gives no column.
        find["shortlist"]["occup"] = {"no_source": True, "reason": "No column.",
                                      "columns": ["F"]}
        self.assertEqual(frozenset("ABCDE"),
                         section_session.classification_columns(find))
        self.assertEqual(frozenset(), section_session.classification_columns({}))
        self.assertEqual(frozenset(), section_session.classification_columns(None))

    def test_a_no_source_entry_gives_no_column_to_the_tool(self):
        runner = self.fill([[self.call("Region")]], extra={
            "industry_orig": {"no_source": True, "reason": "No column."}})
        self.assertEqual("refused", runner.replies[0][0]["status"])
        self.assertIn(REFUSED, runner.replies[0][0]["reason"])
        self.assertEqual(0, self.loads)


if __name__ == "__main__":
    unittest.main()

"""The GEO checks (2026-09-30, GEO section run). All data here is invented.

CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
"I think we should leave subnatidsurvey missing for now because that
requires looking into the official report to determine how they
disaggregated the results." The deferred rule now checks it.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer  # noqa: E402
import payload_builder  # noqa: E402
import proposal_executor as executor  # noqa: E402
import schema_catalog  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
from test_variable_executor import (  # noqa: E402
    TYPES, columns, copy_proposal,
)


def findings(proposal, before=None, *, after_values=None, outside=False):
    """The checker findings by check name, for the executor's result.

    CHANGED (2026-10-02, lighter checks, verifier round 2): with ``outside``
    the context holds outside_executor=True, as the runtime sets it for an
    outside executor, so the checker replays the mapping."""
    before = columns() if before is None else before
    result = executor.execute_variable(proposal, before, column_types=TYPES)
    after = dict(result.result.after)
    if after_values is not None:
        after[proposal["variable"]] = after_values
    context = {"expected_revision": copy.deepcopy(proposal["input_revision"]),
               "actual_revision": copy.deepcopy(proposal["input_revision"])}
    if outside:
        context["outside_executor"] = True
    report = checker_layer.check_result(
        proposal["variable"], before, after, proposal=proposal, context=context)
    found: dict[str, list[dict]] = {}
    for item in report["findings"]:
        found.setdefault(item["check"], []).append(item)
    return found


def all_mapped():
    """A subnatid1 recode that maps every stored Region code (99 too)."""
    proposal = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gamma"))
    proposal["construction"]["mapping"].append(
        {"source_codes": [99], "target": "99 - Other", "evidence_refs": ["e1"]})
    return proposal


class GeoCheckTests(unittest.TestCase):
    def test_every_mapped_code_passes_the_coverage_check(self):
        found = findings(all_mapped())["geography_code_coverage"]
        self.assertEqual("pass", found[0]["status"])
        self.assertEqual(0, found[0]["metrics"]["affected_rows"])
        self.assertEqual("pass", findings(geo.urban_recode())[
            "geography_code_coverage"][0]["status"])

    # CHANGED (2026-10-27, check audit): the test asserted "fail". The check
    # gives review with the count of the rows and the column (item CF-01,
    # owner: "checks flag, never block"), so [a] stays open. The count, the
    # column and the pass of a full recode (the test above) do not change.
    def test_an_unmapped_code_gives_a_review_with_its_count(self):
        # The recode has no row for the stored code 99.
        found = findings(geo.subnatid1_recode())["geography_code_coverage"][0]
        self.assertEqual("review", found["status"])
        self.assertEqual({"affected_rows": 1, "source": "Region"}, found["metrics"])
        urban = geo.urban_recode()
        urban["construction"]["mapping"].pop()
        self.assertEqual("review", findings(urban)[
            "geography_code_coverage"][0]["status"])

    def test_a_declared_missing_code_is_not_counted(self):
        proposal = geo.subnatid1_recode()
        proposal["sources"][0]["missing_codes"] = [99]
        found = findings(proposal)["geography_code_coverage"][0]
        self.assertEqual("pass", found["status"])

    def test_a_copy_gets_no_coverage_check(self):
        # CHANGED (2026-09-30, household fill): the fixed-value assertion is
        # gone. No active GEO variable allows a fixed value now, and the
        # survey fixed value is outside the geography group, so the
        # assertion would pass without a test.
        self.assertNotIn("geography_code_coverage", findings(copy_proposal()))

    def test_an_empty_proposal_gets_no_coverage_check(self):
        self.assertNotIn("geography_code_coverage", findings(unresolved("urban")))
        # No proposal at all: the scope states are None.
        before = columns()
        report = checker_layer.check_result(
            "urban", before, {**before, "urban": [None] * 5}, proposal=None,
            context={})
        self.assertNotIn("geography_code_coverage",
                         {item["check"] for item in report["findings"]})

    def test_the_executor_value_holds_and_an_outside_replay_catches_a_change(self):
        # CHANGED (2026-10-02, lighter checks, verifier round 2): the name
        # was test_the_mapping_replay_catches_a_changed_value. The test
        # asserts the executor and the replay of an outside executor now,
        # and the new name says both. The rename weakens no assertion.
        # The checker does not replay the recode (the mapping replay) for
        # the trusted in-process executor of the run. The approved plan of
        # the lighter checks (owner: "Ok") removes that second computation,
        # so the trusted path asserts the executor values: the changed value
        # of row 2 cannot come from it. An outside executor (context key
        # outside_executor=True) keeps the replay, so the test also asserts
        # the replay verdicts of 50e84e0 on that path.
        self.assertEqual("pass", findings(all_mapped())["mapping"][0]["status"])
        result = executor.execute_variable(all_mapped(), columns(), column_types=TYPES)
        values = list(result.result.after["subnatid1"])
        self.assertEqual(["1 - Alpha", "2 - Beta", "3 - Gamma", "99 - Other", None], values)
        self.assertNotEqual("3 - Gamma", values[1])
        self.assertEqual("pass", findings(all_mapped(), outside=True)[
            "mapping"][0]["status"])
        changed = ["1 - Alpha", "3 - Gamma", "3 - Gamma", "99 - Other", None]
        self.assertEqual("fail", findings(all_mapped(), after_values=changed,
                                          outside=True)["mapping"][0]["status"])


class DeferredSubnatidsurveyTests(unittest.TestCase):
    """CHANGED (2026-09-30, household fill): this class replaces
    test_subnatidsurvey_is_blocked_without_a_trusted_design. The owner
    deferred subnatidsurvey, so the run checks it with the deferred rule."""

    def test_the_deferred_rule_checks_subnatidsurvey(self):
        self.assertEqual("deferred",
                         checker_layer.REGISTRY["subnatidsurvey"]["scope"])
        self.assertNotIn("subnatidsurvey", checker_layer.GROUPS["geography"].split())
        before = columns()

        def report(values):
            return checker_layer.check_result(
                "subnatidsurvey", before, {**before, "subnatidsurvey": values},
                context={"row_ids_before": list(range(5)),
                         "row_ids_after": list(range(5))})

        blank = report([None] * 5)
        self.assertEqual("pass", blank["status"])
        self.assertEqual("deferred", blank["scope"])
        one = report([None, None, "1 - Alpha", None, None])
        self.assertEqual("fail", one["status"])
        deferred = next(item for item in one["findings"]
                        if item["check"] == "deferred")
        self.assertEqual(1, deferred["metrics"]["affected_rows"])
        self.assertNotIn("1 - Alpha", str(one))

    def test_a_subnatidsurvey_proposal_is_refused_everywhere(self):
        proposal = unresolved("urban")
        proposal["variable"] = "subnatidsurvey"
        with self.assertRaisesRegex(ValueError, "Unknown GLD variable"):
            schema_catalog.validate_proposal(proposal)
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "active catalog variable only"):
            executor.execute_variable(proposal, columns(), column_types=TYPES)
        with self.assertRaisesRegex(payload_builder.PayloadBuildError,
                                    "not active: subnatidsurvey"):
            payload_builder._schema_packet("subnatidsurvey")
        # The two active GEO variables pass the same three steps.
        for variable in geo.GEO:
            with self.subTest(variable=variable):
                schema_catalog.validate_proposal(unresolved(variable))
                executor.execute_variable(unresolved(variable), columns(),
                                          column_types=TYPES)
                payload_builder._schema_packet(variable)
        self.assertEqual(geo.GEO, schema_catalog.section_variables("GEO"))

if __name__ == "__main__":
    unittest.main()

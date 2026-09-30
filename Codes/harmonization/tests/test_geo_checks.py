"""The GEO checks (2026-09-30, GEO section run). All data here is invented."""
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
import proposal_executor as executor  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
from test_variable_executor import (  # noqa: E402
    TYPES, columns, copy_proposal, fixed_proposal,
)


def findings(proposal, before=None, *, after_values=None):
    """The checker findings by check name, for the executor's result."""
    before = columns() if before is None else before
    result = executor.execute_variable(proposal, before, column_types=TYPES)
    after = dict(result.result.after)
    if after_values is not None:
        after[proposal["variable"]] = after_values
    report = checker_layer.check_result(
        proposal["variable"], before, after, proposal=proposal,
        context={"expected_revision": copy.deepcopy(proposal["input_revision"]),
                 "actual_revision": copy.deepcopy(proposal["input_revision"])})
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

    def test_an_unmapped_code_fails_the_coverage_check(self):
        # The recode has no row for the stored code 99.
        found = findings(geo.subnatid1_recode())["geography_code_coverage"][0]
        self.assertEqual("fail", found["status"])
        self.assertEqual({"affected_rows": 1, "source": "Region"}, found["metrics"])
        urban = geo.urban_recode()
        urban["construction"]["mapping"].pop()
        self.assertEqual("fail", findings(urban)[
            "geography_code_coverage"][0]["status"])

    def test_a_declared_missing_code_is_not_counted(self):
        proposal = geo.subnatid1_recode()
        proposal["sources"][0]["missing_codes"] = [99]
        found = findings(proposal)["geography_code_coverage"][0]
        self.assertEqual("pass", found["status"])

    def test_a_copy_gets_no_coverage_check(self):
        self.assertNotIn("geography_code_coverage", findings(copy_proposal()))
        self.assertNotIn("geography_code_coverage", findings(fixed_proposal()))

    def test_an_empty_proposal_gets_no_coverage_check(self):
        self.assertNotIn("geography_code_coverage", findings(unresolved("urban")))
        # No proposal at all: the scope states are None.
        before = columns()
        report = checker_layer.check_result(
            "urban", before, {**before, "urban": [None] * 5}, proposal=None,
            context={})
        self.assertNotIn("geography_code_coverage",
                         {item["check"] for item in report["findings"]})

    def test_the_mapping_replay_catches_a_changed_value(self):
        self.assertEqual("pass", findings(all_mapped())["mapping"][0]["status"])
        changed = ["1 - Alpha", "3 - Gamma", "3 - Gamma", "99 - Other", None]
        self.assertEqual("fail", findings(all_mapped(), after_values=changed)[
            "mapping"][0]["status"])

    def test_subnatidsurvey_is_blocked_without_a_trusted_design(self):
        found = findings(fixed_proposal())["subnatidsurvey_design"][0]
        self.assertEqual("blocked", found["status"])


if __name__ == "__main__":
    unittest.main()

"""The hhid contract rule for a file that pools periods (build B2, spec S2).

Added (2026-10-01, B2 new constructions). Spec S2: "Change the hhid contract
rule panel_identity through schema-policies.json and the generator: for a
file that pools periods, the period goes into hhid. Owner: "Yes it should go
for now for hhid"." Decision B2-D7: the new rule carries source_heading
"User decision", which the contract precedence puts above the pinned
guidance text that says the opposite. No model call and no survey file.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import schema_catalog as catalog  # noqa: E402

STATEMENT = ('For a file that pools periods, add the period to hhid: hhid is the '
             'household parts, then the period part, each padded on the left to '
             'its widest value and joined with "-". Keep wave as its own variable.')
OLD = "rather than appending wave to hhid"


def rule(requirements):
    return next(item for item in requirements if item["id"] == "panel_identity")


class TheHhidRuleTests(unittest.TestCase):
    def test_the_policy_names_the_period_as_a_user_decision(self):
        policies = json.loads((catalog.ROOT / "schema-policies.json").read_text())
        found = rule(policies["hhid"]["requirements"])
        self.assertEqual({"id": "panel_identity", "statement": STATEMENT,
                          "source_heading": "User decision"}, found)

    def test_the_generated_contract_holds_the_rule(self):
        contract = json.loads((catalog.ROOT / "contract schema"
                               / "contract_hhid.json").read_text())
        found = rule(contract["x-gld"]["semantic_requirements"])
        self.assertEqual((STATEMENT, "User decision"),
                         (found["statement"], found["source_heading"]))
        self.assertIn("User decision record current session overrides",
                      contract["x-gld"]["policy_precedence"])
        self.assertNotIn(OLD, json.dumps(contract))

    def test_no_other_schema_file_changed_its_rule(self):
        # The other direction: pid keeps its own panel_identity rule, and no
        # other contract or output schema holds the new hhid text. The output
        # schema of hhid has no requirement text.
        for folder in ("contract schema", "output schema"):
            for path in (catalog.ROOT / folder).glob("*.json"):
                if path.name == "contract_hhid.json":
                    continue
                with self.subTest(file=path.name):
                    self.assertNotIn("add the period to hhid", path.read_text())
        pid = json.loads((catalog.ROOT / "contract schema" / "contract_pid.json").read_text())
        self.assertNotEqual(STATEMENT, rule(pid["x-gld"]["semantic_requirements"])["statement"])
        output = (catalog.ROOT / "output schema" / "output_hhid.json").read_text()
        self.assertNotIn("panel_identity", output)


if __name__ == "__main__":
    unittest.main()

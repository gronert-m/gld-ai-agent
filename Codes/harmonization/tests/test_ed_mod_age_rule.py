"""The rule for ed_mod_age (build B4b, item 18).

Added (2026-10-01, B4b item 18). The owner approved the B4b spec on
2026-10-01: "yes approve". Owner, 2026-10-01: "can the minimum education
question be based on what is the minimum age asked for school i..e,
currently attending school not educational attainment? if no attending
school source var, then lets use educ attainment." SPEC.md item 18: "The
policy statement and the VAR page change together."

The tests read the policy, the generated contract, the VAR page and the
fill prompt. No model call and no network call happen. Each rule is tested
in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402

RULE = ("ed_mod_age is the minimum age at which the questionnaire asks the school "
        "attendance question. With no attendance question, it is the minimum age at "
        "which the questionnaire asks the educational attainment question.")


def contract(variable):
    return json.loads((catalog.ROOT / "contract schema"
                       / f"contract_{variable}.json").read_text())


def flat(text):
    return " ".join(text.split())


class TheRuleTests(unittest.TestCase):

    def test_the_contract_holds_the_rule(self):
        requirements = {item["id"]: item for item in
                        contract("ed_mod_age")["x-gld"]["semantic_requirements"]}
        self.assertIn(RULE, requirements["attendance_age"]["statement"])
        self.assertEqual("User decision", requirements["attendance_age"]["source_heading"])
        self.assertIn("survey_constant", requirements)
        # The two old statements are gone.
        self.assertNotIn("questionnaire_age", requirements)
        self.assertNotIn("different_routes", requirements)

    def test_the_page_holds_the_rule(self):
        page = (catalog.ROOT / "EDU" / "VAR-ed_mod_age.md").read_text(encoding="utf-8")
        definition = page.split("## Definition", 1)[1].split("##", 1)[0]
        self.assertIn(RULE, flat(definition))
        self.assertIn("| 2026-10-01 | 0.3 |", page)
        # The old paragraph and the old trigger are gone (CHECKER K14).
        self.assertNotIn("common education-module threshold", page)
        self.assertNotIn("Education questions use different thresholds", page)

    def test_the_prompt_holds_the_rule(self):
        text = flat(section_session.FILL_PROMPT.read_text(encoding="utf-8"))
        self.assertIn("the minimum age at which the questionnaire asks the school "
                      "attendance question", text)
        self.assertIn("With no attendance question, use the educational attainment "
                      "question.", text)

    def test_other_education_contracts_do_not_hold_the_rule(self):
        for variable in ("school", "literacy"):
            with self.subTest(variable=variable):
                self.assertNotIn("attendance_age", json.dumps(contract(variable)))


if __name__ == "__main__":
    unittest.main()

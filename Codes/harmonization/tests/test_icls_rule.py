"""The icls_v rule (build B4b, item 25).

Added (2026-10-01, B4b item 25). The owner approved the B4b spec on
2026-10-01: "yes approve". Owner, 2026-10-01: "lets use ICLS-13 by
default,... if it has a module excluding people for own consumption in the
employment, then it is ICLS-19, if not excluded in employment just
flagging, then still ICLS-13". SPEC.md item 25: change the policy
statements, the same text in SUR/VAR-icls_v.md and the fill prompt line.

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

RULE = ('icls_v is "ICLS-13" by default. It is "ICLS-19" when the questionnaire has '
        "questions that exclude the people who produce only for their own consumption "
        "from employment. When the questionnaire only identifies own-use producers but "
        'still counts them as employed, icls_v stays "ICLS-13".')


def contract(variable):
    return json.loads((catalog.ROOT / "contract schema"
                       / f"contract_{variable}.json").read_text())


def flat(text):
    return " ".join(text.split())


class TheRuleTests(unittest.TestCase):

    def test_the_contract_holds_the_rule(self):
        requirements = {item["id"]: item for item in
                        contract("icls_v")["x-gld"]["semantic_requirements"]}
        self.assertEqual(RULE + " Cite the questions that decide it.",
                         requirements["icls_rule"]["statement"])
        self.assertEqual("User decision", requirements["icls_rule"]["source_heading"])
        self.assertIn("status_presence", requirements)
        # Today's order of evidence and the own-use diagnostic are gone.
        self.assertNotIn("evidence_order", requirements)
        self.assertNotIn("own_use", requirements)

    def test_the_page_holds_the_rule(self):
        page = (catalog.ROOT / "SUR" / "VAR-icls_v.md").read_text(encoding="utf-8")
        notes = page.split("## Construction notes", 1)[1].split("## ", 1)[0]
        self.assertIn(RULE, flat(notes))
        self.assertIn("| 2026-10-01 | 0.3 | ICLS-13 by default;", page)
        self.assertNotIn("Use evidence in this order", page)
        # The paragraph on lstatus and lstatus_year and the template stay.
        self.assertIn("If both `lstatus` and `lstatus_year` are entirely missing", page)
        self.assertIn('gen icls_v = "ICLS-[##]"', page)

    def test_the_prompt_holds_the_rule(self):
        text = flat(section_session.FILL_PROMPT.read_text(encoding="utf-8"))
        self.assertIn('icls_v is "ICLS-13" by default. Use "ICLS-19" only when the '
                      "questionnaire has questions that exclude the people who produce "
                      "only for their own consumption from employment. When the "
                      "questionnaire only identifies own-use producers but still counts "
                      'them as employed, icls_v stays "ICLS-13". Cite the questions '
                      "that decide it.", text)

    def test_other_contracts_do_not_hold_the_rule(self):
        for variable in ("lstatus", "minlaborage"):
            with self.subTest(variable=variable):
                self.assertNotIn("icls_rule", json.dumps(contract(variable)))
        # The prompt keeps the ed_mod_age sentence of item 18.
        text = flat(section_session.FILL_PROMPT.read_text(encoding="utf-8"))
        self.assertIn("ed_mod_age is the minimum age at which the questionnaire asks "
                      "the school attendance question.", text)


if __name__ == "__main__":
    unittest.main()

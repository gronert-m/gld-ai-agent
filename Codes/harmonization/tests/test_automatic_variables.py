"""The four automatic variables (build B2, S4, stage 1: the library).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S4: "Code computes educat4 and educat5 from
the approved educat7, industrycat4 from the approved industrycat10, and
occup_skill from the approved occup, with the recodes of the official
template ... Each gets the normal card, marked "computed by code", after the
card of its parent. A parent that is skipped or unresolved makes it
unresolved ("waits for educat7")."

Stage 1 builds the library and the cards; stage 2 wires them into the run.
Every row, code and revision in here is invented, except the template
blocks and the contract labels. No model call and no network call happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import code_cards  # noqa: E402
import constructions  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import template_adapter  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
from test_schema_catalog import SHARED_PAYLOAD_SHA256, input_revision  # noqa: E402

SURVEY = "TST_2024_LFS"
NAN = float("nan")
CODES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, None, NAN, 99]


def identity(revision="d" * 64):
    """An invented complete approval identity of a parent."""
    return {"survey_id": SURVEY, "input_revision": input_revision(),
            "shared_payload_sha256": SHARED_PAYLOAD_SHA256,
            "result_revision": revision, "approval_scope": "complete"}


def inputs(n):
    return code_cards.AutomaticInputs(
        survey_id=SURVEY, input_revision=input_revision(), row_keys=("hhid", "pid"),
        key_columns={"hhid": [1 + row // 2 for row in range(n)],
                     "pid": [1 + row % 2 for row in range(n)]},
        row_count=n)


def approved(name="educat7", values=(1, 2, 3, 4, 5, 6, 7, None), revision="d" * 64,
             attempt="parent-attempt-1"):
    return code_cards.ParentState(
        name=name, decision="approved", attempt=attempt, values=list(values),
        identity=identity(revision),
        proposal={"scope": {"row_unit": "person", "applies_if": {"always": True}}},
        diagnostics={"out_of_scope_rows": 0, "scope_unknown_rows": 0})


def screen(*answers):
    lines = []
    held = list(answers)

    def ask(prompt):
        answer = held.pop(0) if held else None
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask), lines


class FormulaTests(unittest.TestCase):
    """The parsed pinned formula and the hand maps are two independent forms."""

    def test_the_parsed_formula_equals_the_hand_map_for_every_code(self):
        registry = template_adapter.automatic_derivatives()
        self.assertEqual(set(constructions.AUTOMATIC_PARENT), set(registry))
        for variable, parent in constructions.AUTOMATIC_PARENT.items():
            with self.subTest(variable=variable):
                record = registry[variable]
                self.assertEqual([parent], record["parents"])
                parsed = constructions.automatic_values(variable, CODES, record["formula"])
                self.assertEqual(constructions.automatic_expected(variable, CODES), parsed)
                self.assertEqual([None, None], parsed[10:12])

    def test_the_template_recodes(self):
        record = template_adapter.automatic_derivatives()
        values = {name: constructions.automatic_values(name, CODES, record[name]["formula"])
                  for name in constructions.AUTOMATIC_PARENT}
        self.assertEqual([1, 2, 3, 3, 4, 5, 5], values["educat5"][:7])
        self.assertEqual([1, 2, 2, 2, 3, 4, 4], values["educat4"][:7])
        self.assertEqual([1, 2, 2, 2, 2, 3, 3, 3, 3, 4], values["industrycat4"][:10])
        self.assertEqual([3, 3, 3, 2, 2, 2, 2, 2, 1, None], values["occup_skill"][:10])
        # Stata's recode keeps an unlisted code; occup_skill starts missing.
        self.assertEqual(99, values["educat5"][12])
        self.assertIsNone(values["occup_skill"][12])

    def test_a_formula_line_outside_the_four_forms_refuses(self):
        formula = template_adapter.automatic_derivatives()["educat5"]["formula"]
        for extra in ("replace educat5 = 9 if educat7 > 5",
                      "gen educat5 = educat7 * 2",
                      "recode educat5 (4/5 = 3)",
                      "replace educat5 = 1 if inrange(educat4, 1, 2)",
                      "egen educat5 = rowmax(educat7)"):
            with self.subTest(extra=extra):
                with self.assertRaises(constructions.OperationError):
                    constructions.automatic_values("educat5", [1], formula + extra + "\n")
        with self.assertRaises(constructions.OperationError):
            constructions.automatic_values("educat7", [1], formula)

    def test_the_labels_come_from_the_block(self):
        self.assertEqual({1: "Low skill", 2: "Medium skill", 3: "High skill"},
                         code_cards.template_labels("occup_skill"))
        self.assertEqual({1: "Agriculture", 2: "Industry", 3: "Services", 4: "Other"},
                         code_cards.template_labels("industrycat4"))
        self.assertEqual("Level of education 2", code_cards.variable_label("educat5"))
        with self.assertRaises(constructions.OperationError):
            constructions.automatic_labels("gen x = .\n")


class AutomaticCheckTests(unittest.TestCase):
    def test_the_check_passes_with_the_trusted_context(self):
        computed = code_cards.compute("educat5", approved(), inputs(8))
        self.assertEqual([1, 2, 3, 3, 4, 5, 5, None], computed["values"])
        report = computed["report"]
        self.assertEqual("pass", report["status"],
                         [item for item in report["findings"] if item["status"] != "pass"])
        names = {item["check"] for item in report["findings"]}
        self.assertTrue({"automatic_formula", "mapping", "trusted_universe",
                         "type_domain", "dependencies", "row_stability"} <= names)
        self.assertEqual({"form": "codes", "total_rows": 8, "unexpected_rows": 0},
                         {key: computed["summary"][key]
                          for key in ("form", "total_rows", "unexpected_rows")})

    def test_a_value_outside_the_template_codes_fails_the_domain(self):
        # The other direction: an invented parent code 8 stays 8 in educat5
        # (Stata's recode keeps it), and 8 is not a code of the block.
        report = code_cards.compute("educat5", approved(values=(1, 8)), inputs(2))["report"]
        domain = next(item for item in report["findings"] if item["check"] == "type_domain")
        self.assertEqual(("fail", 1), (domain["status"], domain["metrics"]["affected_rows"]))

    def test_without_the_codes_the_domain_stays_a_review_line(self):
        # The B1 rule for an automatic result without the trusted codes.
        before = {"educat7": [3]}
        report = checks.check_result("educat5", before, {**before, "educat5": [3]},
                                     context={"row_ids_before": [0], "row_ids_after": [0]})
        domain = next(item for item in report["findings"] if item["check"] == "type_domain")
        self.assertEqual("review", domain["status"])
        # CHANGED (2026-10-27, check audit): the finding evidence is gone, so
        # an automatic result has no evidence pass line. The assertion was
        # that its status is "pass".
        self.assertNotIn("evidence", [item["check"] for item in report["findings"]])

    def test_a_value_outside_the_parent_universe_fails(self):
        record = template_adapter.automatic_derivatives()["educat5"]
        parent = [1, None]
        before = {"hhid": [1, 1], "pid": [1, 2], "educat7": parent}
        context = {"row_ids_before": [0, 1], "row_ids_after": [0, 1],
                   "universe_mask": [True, False], "automatic_codes": [1, 2, 3, 4, 5],
                   "derivation": record, "trusted_derivation_registry": {"educat5": record},
                   "expected_values": [1, None]}
        report = checks.check_result("educat5", before, {**before, "educat5": [1, 2]},
                                     context=context)
        universe = next(item for item in report["findings"]
                        if item["check"] == "trusted_universe")
        self.assertEqual("fail", universe["status"])


class AutomaticCardTests(unittest.TestCase):
    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant()
        self.survey = self.case.survey.resolve()

    def step(self, parent, *answers, variable="educat5"):
        shown, lines = screen(*answers)
        result = code_cards.automatic_step(self.survey, variable, parent,
                                           inputs=inputs(len(parent.values or [1] * 8)),
                                           screen=shown)
        return result, lines

    def test_the_card_is_computed_by_code_and_has_no_spawn_key(self):
        parent = approved()
        result, lines = self.step(parent, "s", "c", "a")
        text = "\n".join(lines)
        self.assertEqual("done", result, text)
        self.assertIn("computed by code from the approved educat7", " ".join(text.split()))
        # CHANGED (2026-10-26, set to missing): [m] follows [k]. Owner,
        # 2026-10-26: "a s k c and m for missing".
        self.assertIn("[a] approve   [k] skip   [m] set to missing   "
                      "[c] show the harmonization code", text)
        self.assertNotIn("spawn agent", text)
        self.assertIn(review.CODE_BUILT_NO_SPAWN, text)
        # [c] shows the template block.
        self.assertIn("recode educat5 (4 = 3) (5 = 4) (6 7 = 5)", text)
        # LOGIC: each educat7 code with its contract label, to the GLD code.
        self.assertIn('-> 3 (Primary complete but secondary incomplete)', text)
        self.assertIn("educat5 approved", text)
        folder = code_cards.record_folder(self.survey, "educat5", parent)
        self.assertEqual("approve", code_cards.decision(folder))
        self.assertEqual("approved", code_cards.automatic_outcome(self.survey, "educat5", parent))
        approval = json.loads((folder / code_cards.APPROVAL).read_text())
        self.assertEqual(("pass", False), (approval["checker_status"],
                                           approval["review_acknowledged"]))

    def test_the_records_hold_codes_and_counts_only(self):
        parent = approved(values=(1, 2, 3, 4, 5, 6, 7, None))
        self.step(parent, "k")
        folder = code_cards.record_folder(self.survey, "educat5", parent)
        self.assertEqual({"derivation.json", "rendered-block.do", "result.json",
                          "checker.json", "skip.json"},
                         {path.name for path in folder.iterdir()})
        result = json.loads((folder / code_cards.RESULT).read_text())
        rows = [(item["code"], item["rows"]) for item in result["summary"]["distribution"]]
        self.assertEqual([(1, 1), (2, 1), (3, 2), (4, 1), (5, 2), (None, 1)], rows)
        self.assertNotIn("values", result)
        self.assertEqual("skipped", code_cards.automatic_outcome(self.survey, "educat5", parent))

    def test_a_rerun_shows_no_card_and_a_new_parent_result_reopens_it(self):
        parent = approved()
        self.assertEqual("done", self.step(parent, "a")[0])
        result, lines = self.step(parent)
        self.assertEqual(("done", []), (result, lines))
        changed = approved(values=(1, 1, 1, 1, 1, 1, 1, 1), revision="e" * 64)
        self.assertEqual("open", code_cards.automatic_outcome(self.survey, "educat5", changed))
        result, lines = self.step(changed, None)
        self.assertEqual("paused", result)
        self.assertTrue(any(line.startswith("GLD HARMONIZATION") for line in lines))

    def test_a_skipped_parent_gives_the_waits_card(self):
        parent = code_cards.ParentState(name="educat7", decision="skipped",
                                        attempt="parent-attempt-2")
        result, lines = self.step(parent, "a", "c", "k")
        text = "\n".join(lines)
        self.assertEqual("done", result, text)
        self.assertIn("waits for educat7", text)
        self.assertIn("proposal: unresolved", text)
        self.assertIn(review.UNRESOLVED_FLAG, text)
        self.assertIn("[k] skip", text)
        self.assertNotIn("[a]", text)
        self.assertNotIn("[s]", text)
        self.assertIn("An unresolved card cannot be approved.", text)
        self.assertEqual("unresolved",
                         code_cards.automatic_outcome(self.survey, "educat5", parent))
        # A rerun with the same parent decision shows no card.
        self.assertEqual(("done", []), self.step(parent))
        # The parent is approved on a later run: the automatic card opens.
        later = approved(attempt="parent-attempt-3")
        self.assertEqual("open", code_cards.automatic_outcome(self.survey, "educat5", later))
        self.assertEqual("paused", self.step(later, None)[0])

    def test_end_of_input_saves_nothing(self):
        parent = approved()
        self.assertEqual("paused", self.step(parent, None)[0])
        self.assertEqual("open", code_cards.automatic_outcome(self.survey, "educat5", parent))
        unresolved = code_cards.ParentState(name="educat7", decision="unresolved")
        self.assertEqual("paused", self.step(unresolved, None)[0])
        self.assertEqual("open",
                         code_cards.automatic_outcome(self.survey, "educat5", unresolved))

    def test_a_paused_card_opens_again_with_other_parent_diagnostics(self):
        # The records depend on the parent result and the formula only, so a
        # later run with other universe counts of the parent shows the card.
        parent = approved()
        self.assertEqual("paused", self.step(parent, None)[0])
        later = code_cards.ParentState(
            name="educat7", decision="approved", attempt=parent.attempt,
            values=parent.values, identity=parent.identity, proposal=None,
            diagnostics={"out_of_scope_rows": 1, "scope_unknown_rows": 0})
        result, lines = self.step(later, "a")
        self.assertEqual("done", result, "\n".join(lines))
        self.assertIn("not asked (outside the universe)       1", "\n".join(lines))

    def test_another_parent_or_an_open_parent_is_refused(self):
        with self.assertRaises(code_cards.CodeCardsError):
            self.step(approved(name="occup"))
        with self.assertRaises(code_cards.CodeCardsError):
            self.step(code_cards.ParentState(name="educat7", decision="open"))

    def test_each_automatic_variable_has_its_card(self):
        for variable, parent_name, values in (
                ("educat4", "educat7", (1, 4, 7, None)),
                ("industrycat4", "industrycat10", (1, 5, 9, 10)),
                ("occup_skill", "occup", (1, 5, 9, 10))):
            with self.subTest(variable=variable):
                parent = approved(name=parent_name, values=values)
                result, lines = self.step(parent, "a", variable=variable)
                self.assertEqual("done", result, "\n".join(lines))
                self.assertIn(f"{variable} approved", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()

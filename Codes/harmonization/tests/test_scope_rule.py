"""The scope rule (build B4b, item 19).

Added (2026-10-01, B4b item 19). The owner approved the scope rule on
2026-10-01: "yes aprpove" (decision 5). SPEC.md item 19: "the scope holds
only the universe that the questionnaire prints; a data condition goes into
the construction, so the people it excludes show as blank inside the
universe. The fill prompt states it, and the checker flags a scope that
tests an answer column instead of a printed filter."

Every column, code, question and value in here is invented. The run tests
use the invented survey of the whole run (run_fixtures.py), and one
scripted runner answers every session, so no model call and no network
call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import checker_layer as checks  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
from test_checker_layer import context, proposal as fixture_proposal  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402

EDUCATION = {"input": {"source_id": "Education"}, "operator": "in", "value": [1, 2]}
BEFORE = {"lit": [1, 0, 1, None], "Education": [1, 2, 3, 1], "Q1col": [1, 1, 2, 1]}


def literacy(scope=EDUCATION, questions=(), bindings=()):
    """An invented literacy copy with the given scope and questions."""
    proposal = base("literacy")
    proposal["sources"] = [source("lit"), source("Education"), source("Q1col")]
    proposal["construction"]["source_id"] = "lit"
    proposal["domain"] = {}
    proposal["scope"]["applies_if"] = copy.deepcopy(scope)
    if questions:
        proposal["evidence"].append({"id": "e2", "kind": "questionnaire",
                                     "reference": "form:Q2", "page": 1,
                                     "quote": None})
    proposal["questions"] = [copy.deepcopy(item) for item in questions]
    proposal["bindings"] = [copy.deepcopy(item) for item in bindings]
    return proposal


def question(qid, applies_if):
    return {"id": qid, "document_id": "form", "printed_id": qid, "page": 1,
            "text_en": "Can you read and write?", "wording": "original_english",
            "response_type": "single_choice",
            "options": [{"code": 1, "text_en": "Yes"}, {"code": 2, "text_en": "No"}],
            "universe": "People in school", "routing": None,
            "applies_if": applies_if, "reference_period": None,
            "evidence_refs": ["e2"]}


def bound(qid, status="matched"):
    return {"question_id": qid, "status": status,
            "source_ids": ["Q1col"] if status == "matched" else [],
            "code_map": ([{"question_code": 1, "source_id": "Q1col", "stored_codes": [1]},
                          {"question_code": 2, "source_id": "Q1col", "stored_codes": [2]}]
                         if status == "matched" else []),
            "explanation": "The invented column stores the printed answers."}


def scope_findings(proposal, variable="literacy", before=BEFORE):
    after = {**before, variable: [1, 0, None, None]}
    result = checks.check_result(variable, before, after, proposal=proposal,
                                 context=context(4))
    self_check = [item for item in result["findings"] if item["check"] == "proposal"]
    assert self_check and self_check[0]["status"] == "pass", result["findings"][:4]
    return [item for item in result["findings"] if item["check"] == "scope_printed"]


class TheCheckTests(unittest.TestCase):

    def test_a_data_scope_gives_the_review(self):
        found = scope_findings(literacy())
        self.assertEqual(1, len(found))
        self.assertEqual("review", found[0]["status"])
        self.assertEqual(["Education"], found[0]["metrics"]["columns"])
        self.assertEqual(checks.SCOPE_PRINTED_MESSAGE, found[0]["message"])

    def test_a_printed_filter_of_the_column_gives_no_finding(self):
        printed = question("Q2", copy.deepcopy(EDUCATION))
        self.assertEqual([], scope_findings(literacy(questions=[printed])))

    def test_a_printed_filter_through_a_matched_binding_gives_no_finding(self):
        # The scope tests Q1col; Q2 is asked when Q1 is 1, and Q1 is bound
        # to Q1col.
        scope = {"input": {"source_id": "Q1col"}, "operator": "eq", "value": 1}
        routed = question("Q2", {"input": {"question_id": "Q1"}, "operator": "eq",
                                 "value": 1})
        first = question("Q1", {"always": True})
        proposal = literacy(scope, questions=[first, routed], bindings=[bound("Q1")])
        self.assertEqual([], scope_findings(proposal))
        # The other direction: an uncertain binding binds no column.
        proposal = literacy(scope, questions=[first, routed],
                            bindings=[bound("Q1", "uncertain")])
        found = scope_findings(proposal)
        self.assertEqual(["Q1col"], found[0]["metrics"]["columns"])

    def test_a_gld_variable_scope_and_the_always_scope_give_no_finding(self):
        self.assertEqual(set(), checks.scope_columns(
            {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1}, []))
        self.assertEqual([], scope_findings(literacy({"always": True})))

    def test_lstatus_is_skipped(self):
        proposal = fixture_proposal("lstatus-routing")
        proposal["scope"]["applies_if"] = {"input": {"source_id": "work"},
                                           "operator": "in", "value": [1, 2]}
        run = checks.Run("lstatus", {"work": [1, 2]}, {"work": [1, 2], "lstatus": [1, 2]},
                         proposal, {})
        checks._scope_printed(run, proposal)
        self.assertEqual([], run.findings)
        # The same scope on literacy gives the finding.
        run = checks.Run("literacy", {"work": [1, 2]}, {"work": [1, 2]},
                         {**proposal, "variable": "literacy"}, {})
        checks._scope_printed(run, run.proposal)
        self.assertEqual(["scope_printed"], [item["check"] for item in run.findings])

    def test_the_columns_of_a_condition(self):
        condition = {"all": [EDUCATION, {"not": {"input": {"question_id": "Q1"},
                                                  "operator": "eq", "value": 2}},
                             {"left": {"source_id": "a"}, "operator": "eq",
                              "right": {"gld_variable": "age"}}]}
        self.assertEqual({"Education", "Q1col", "a"},
                         checks.scope_columns(condition, [bound("Q1")]))


def flagged_recode(scope):
    def build(_opening):
        proposal = geo.subnatid1_recode()
        proposal["sources"].append(source("Urban_Rural"))
        proposal["scope"]["applies_if"] = copy.deepcopy(scope)
        return proposal
    return build


def printed_recode(opening):
    document = opening["shared_payload"]["questionnaires"]["documents"][0]["id"]
    proposal = flagged_recode(URBAN)(opening)
    proposal["evidence"].append({"id": "e2", "kind": "questionnaire",
                                 "reference": f"{document}:Q10", "page": 1,
                                 "quote": None})
    item = question("Q10", copy.deepcopy(URBAN))
    item["document_id"] = document
    proposal["questions"] = [item]
    return proposal


URBAN = {"input": {"source_id": "Urban_Rural"}, "operator": "in", "value": [1, 2]}
REGION = {"input": {"source_id": "Region"}, "operator": "in", "value": [1, 2, 3]}


class TheCardTests(rf.RunCase):
    """The flag line on the card of a GEO run of the invented survey."""

    def run_geo(self, build, *answers):
        script = rf.RunScript()
        script.proposals["subnatid1"] = build
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held, text)
        start = next(index for index, line in enumerate(lines)
                     if line.endswith(" - subnatid1"))
        end = next(index for index, line in enumerate(lines)
                   if line.startswith("subnatid1 >"))
        return "\n".join(lines[start:end]), text

    def test_one_column_gives_the_flag_and_a_approves(self):
        card, text = self.run_geo(flagged_recode(URBAN), "a", "k")
        # The flag folds as the scope line folds, so the test reads the
        # words of LOGIC.
        logic = " ".join(card.split("LOGIC", 1)[1].split())
        scope_at = logic.index("scope:")
        flag_at = logic.index("The scope tests Urban_Rural, which no printed filter "
                              "of the cited questions tests.")
        self.assertLess(scope_at, flag_at)
        self.assertIn("[a] approve", card + text)
        self.assertIn("subnatid1 approved", text)

    def test_two_columns_give_the_second_text(self):
        card, _text = self.run_geo(flagged_recode({"all": [URBAN, REGION]}), "a", "k")
        self.assertIn("The scope tests Region and Urban_Rural, which no printed filter "
                      "of the cited questions tests.", " ".join(card.split()))

    def test_a_printed_scope_has_no_flag(self):
        card, text = self.run_geo(printed_recode, "a", "k")
        self.assertIn("scope:", card)
        self.assertNotIn("The scope tests", card)
        self.assertIn("subnatid1 approved", text)


class TheTextTests(unittest.TestCase):

    def test_the_flag_texts_and_no_flag_without_the_finding(self):
        self.assertEqual("The scope tests A, which no printed filter of the cited "
                         "questions tests.", review.scope_flag_text(["A"]))
        self.assertEqual("The scope tests A, B and C, which no printed filter of the "
                         "cited questions tests.", review.scope_flag_text(["A", "B", "C"]))
        screen = plan_page.Screen(say=lambda _line: None)
        finding = {"check": "scope_printed", "status": "review", "message": "x",
                   "metrics": {"columns": ["A"]}}
        self.assertEqual(1, len(review._scope_flag_lines(
            screen, {"report": {"findings": [finding]}})))
        self.assertEqual([], review._scope_flag_lines(screen, {"report": {"findings": []}}))

    def test_the_prompt_states_the_rule(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(encoding="utf-8").split())
        for sentence in ("The scope holds only the universe that the questionnaire "
                         "prints",
                         "A data condition never goes into the scope.",
                         "The condition that runs on the data uses columns only.",
                         "A question that is missing from the data never blocks a "
                         "proposal."):
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, text)


if __name__ == "__main__":
    unittest.main()

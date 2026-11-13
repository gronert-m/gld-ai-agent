"""The checks of a card flag and no longer refuse [a] (2026-10-27, check audit).

Added (2026-10-27, check audit, the build "blocks become flags" of the card
checks). Owner, 2026-10-26: "I really think we have a lot of checkers that
don't make sense ... Stop being so anal." His rules: "checks flag, never
block" and "Override that! I'm already telling you what to do." Each class
covers one group of audit items, and each one tests both directions: the
new flag, and the guard next to it that still holds. Every row, code, id
and survey value here is invented.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import checker_layer  # noqa: E402
import code_cards  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport as transport  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import route_chain  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import specialized_checks  # noqa: E402
import test_data_logic as data_logic  # noqa: E402
import test_short_fixes as short_fixes  # noqa: E402
from test_card_layout import theme_env  # noqa: E402
from test_checker_layer import finding, handler_result, proposal, result  # noqa: E402
from test_person_marks import WHOLE, mark  # noqa: E402
from test_route_classify_chain import data_chain_proposal  # noqa: E402
from test_schema_catalog import age_exact, base  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def plain_screen() -> plan_page.Screen:
    return plan_page.Screen(say=lambda _line: None)


def styled_lines(make) -> list[str]:
    """The lines that ``make`` gives on a styled screen."""
    with mock.patch.dict(os.environ, theme_env(), clear=True):
        shown = plan_page.Screen(stream=fx.Capture(tty=True), ask=lambda _prompt: None)
        assert shown.styled
        return make(shown)


def review_finding(check, **metrics):
    return {"check": check, "status": "review", "message": "Invented message.",
            "metrics": metrics}


def checker_of(*findings):
    return {"status": "review", "report": {"findings": list(findings)}}


PERSON = {"scope": {"row_unit": "person"}}


# ---------------------------------------------------------------------------
# CF-01, CF-02, CF-07 to CF-11: the content checks give review with a count
# ---------------------------------------------------------------------------


class TheContentReviewTests(unittest.TestCase):
    def test_each_content_check_gives_review_with_its_count(self):
        # CF-09: two heads in one household, and a household size that
        # differs inside one household.
        def heads(values, hhid):
            run = checker_layer.Run('relationharm', {}, {'relationharm': values, 'hhid': hhid},
                                    {}, {'approved_columns': ['hhid']})
            specialized_checks._household(run)
            return finding({'findings': run.findings}, 'household_heads')
        self.assertEqual(("review", 1), (heads([1, 1, 2], ['h', 'h', 'h'])["status"],
                                          heads([1, 1, 2], ['h', 'h', 'h'])["metrics"][
                                              "affected_households"]))
        self.assertEqual("pass", heads([1, 2, 1], ['h', 'h', 'k'])["status"])
        size = finding(result('hsize', [4, 3], columns={'hhid': ['h', 'h']}),
                       'household_size_consistency')
        self.assertEqual(("review", 1), (size["status"], size["metrics"]["affected_households"]))
        # CF-11: a survey constant that differs from its documented value.
        expected = {"metadata_expected": {"isic_version": "isic_4"}}
        value = finding(result("isic_version", ["isic_4", "isic_3"], ctx=expected),
                        "metadata_value")
        self.assertEqual(("review", 1, "isic_4"), (value["status"],
                                                   value["metrics"]["affected_rows"],
                                                   value["metrics"]["documented"]))
        same = finding(result("isic_version", ["isic_4", "isic_4"], ctx=expected),
                       "metadata_value")
        self.assertEqual("pass", same["status"])

    def test_a_value_that_the_person_directed_gives_no_metadata_line(self):
        # CF-11: "give no line when the person directed the value". The
        # content view of the checker blanks the rows of a directed part.
        p = copy.deepcopy(base("isic_version"))
        p["sources"] = []
        p["construction"] = {"strategy": "fixed_value_or_metadata", "value": "isic_3",
                             "context_basis": "The invented person said isic_3.",
                             "evidence_refs": ["e1"], "explanation": "A fixed value."}
        expected = {"metadata_expected": {"isic_version": "isic_4"}}
        plain = finding(result("isic_version", ["isic_3", "isic_3"], p=p, ctx=expected),
                        "metadata_value")
        self.assertEqual(("review", 2), (plain["status"], plain["metrics"]["affected_rows"]))
        directed = finding(result("isic_version", ["isic_3", "isic_3"], p=mark(p, WHOLE),
                                  ctx=expected), "metadata_value")
        self.assertEqual(("pass", 0), (directed["status"],
                                       directed["metrics"]["affected_rows"]))

    def test_a_review_keeps_a_open(self):
        # The verdict of a review result is "Ready for your decision", with no
        # check line. A fail keeps "Approval is unavailable".
        lines: list[str] = []
        review._verdict(plan_page.Screen(say=lines.append), checker_of(
            review_finding("household_heads", affected_households=2)))
        self.assertIn("Ready for your decision", "\n".join(lines))
        self.assertNotIn("Approval is unavailable", "\n".join(lines))
        lines = []
        review._verdict(plan_page.Screen(say=lines.append), {
            "status": "fail", "report": {"findings": [{
                "check": "paired_interval", "status": "fail",
                "message": "Lower bounds cannot exceed upper bounds.",
                "metrics": {"affected_rows": 1}}]}})
        self.assertIn("Approval is unavailable for this result", "\n".join(lines))

    def test_the_guards_next_to_them_keep_their_fail(self):
        # CF-03 and CF-06 wait for the owner, and CF-12 and the integrity
        # checks stay: their fail still refuses [a].
        p = proposal('isco-recode')
        revision = p['domain']['target_revision']
        found = result('occup_isco', ['1234', '9999'], columns={'lstatus': [1, 1]}, p=p,
                       ctx={'classification_reference': {'revision': revision,
                                                         'codes': ['1234']}})
        self.assertEqual('fail', finding(found, 'classification_reference')['status'])
        self.assertEqual('fail', found['status'])
        interval = handler_result('firmsize_u', 'interval_bounds', {
            'firmsize_l': [9, 1], 'firmsize_u': [5, 4], 'lstatus': [1, 1]})
        self.assertEqual(('fail', 1), (finding(interval, 'paired_interval')['status'],
                                       finding(interval, 'paired_interval')['metrics']
                                       ['affected_rows']))


class TheCardLineTests(unittest.TestCase):
    """The card shows one flag line for each review of a content check."""

    CASES = (
        (review_finding("geography_code_coverage", affected_rows=3, source="Region"),
         "a stored code of Region that the recode does not map: 3 people"),
        (review_finding("blank_part", affected_rows=1),
         "a code that needs a blank answer: 1 person"),
        (review_finding("labor_age_universe", affected_rows=4),
         "a labor status below minlaborage or with a blank age: 4 people"),
        (review_finding("employment_priority", affected_rows=2),
         "confirmed work, but the status is not employed: 2 people"),
        (review_finding("unknown_labor_routes", affected_rows=2),
         "unemployed or outside the labor force, but a route of work or of job "
         "search is unknown: 2 people"),
        (review_finding("household_identifiers", affected_rows=2),
         "a blank household or period id: 2 people"),
        (review_finding("hhid_household", affected_rows=3),
         "two hhid values in one household, or one hhid in two households: 3 people"),
        (review_finding("identifier_blank", affected_rows=1), "a blank identifier: 1 person"),
        (review_finding("pid_unique", affected_rows=1), "a pid that repeats: 1 person"),
        (review_finding("person_key", affected_rows=2),
         "a person key that is incomplete or repeats: 2 people"),
        (review_finding("metadata_value", affected_rows=4, documented=2023),
         "differs from the documented value 2023: 4 people"),
        (review_finding("original_industry_zero", affected_rows=5),
         "a zero code that the result loses or changes: 5 people"),
        (review_finding("household_heads", affected_households=3),
         "no head, or more than one head: 3 households"),
        (review_finding("household_size_consistency", affected_households=1),
         "two or more sizes in one household: 1 household"),
        (review_finding("classification_inventory", missing_candidates=["ind2", "ind3"]),
         "the candidates leave out columns of the find: ind2, ind3"),
        ({"check": "weight_rule", "status": "review",
          "message": "wgt is an annual weight: weight is a copy of wgt.",
          "metrics": {"differs": True, "verdict": "annual"}},
         "the construction differs from the weight rule: wgt is an annual weight: "
         "weight is a copy of wgt"),
    )

    def test_each_review_gives_its_line_with_its_count(self):
        for item, text in self.CASES:
            with self.subTest(check=item["check"]):
                self.assertEqual(text, review.content_review_text(item, PERSON))
                lines = review.check_flag_lines(plain_screen(), PERSON, checker_of(item))
                self.assertEqual("flag " + text, " ".join(line.strip() for line in lines))

    def test_no_line_for_a_pass_a_count_of_0_or_another_review(self):
        self.assertIsNone(review.content_review_text(
            {"check": "household_heads", "status": "pass",
             "metrics": {"affected_households": 0}}, PERSON))
        self.assertIsNone(review.content_review_text(
            review_finding("identifier_blank", affected_rows=0), PERSON))
        # A weight rule that cannot run (no population) keeps its rule line
        # in NUMBERS and gets no flag line here.
        self.assertIsNone(review.content_review_text(
            {"check": "weight_rule", "status": "review", "message": "No population.",
             "metrics": {"verdict": None}}, PERSON))
        self.assertIsNone(review.content_review_text(
            review_finding("classification_inventory", missing_candidates=[]), PERSON))
        # A fail of the same check keeps the fail line of the verdict.
        failed = {"check": "household_heads", "status": "fail", "message": "Old fail.",
                  "metrics": {"affected_households": 2}}
        self.assertIsNone(review.content_review_text(failed, PERSON))
        self.assertEqual(["household heads: Old fail."], review.check_line_texts(
            {"report": {"findings": [failed]}}))

    def test_the_talk_gets_the_reviews_that_the_card_shows(self):
        shown = review.card_findings(checker_of(
            review_finding("identifier_blank", affected_rows=1),
            review_finding("classification_inventory", missing_candidates=["ind2"]),
            review_finding("some_hidden_check", affected_rows=1)))
        self.assertEqual(["identifier_blank", "classification_inventory"],
                         [item["check"] for item in shown])

    def test_the_layout_of_the_line_in_both_forms(self):
        item = review_finding(
            "unknown_labor_routes", affected_rows=12)
        long = {"scope": {"row_unit": "person"}}
        plain = review.check_flag_lines(plain_screen(), long, checker_of(item))
        styled = styled_lines(lambda screen: review.check_flag_lines(
            screen, long, checker_of(item)))
        # The plain form has no escape code, the same words and the same
        # line breaks as the styled form.
        self.assertFalse(any("\x1b" in line for line in plain))
        self.assertTrue(any("\x1b" in line for line in styled))
        self.assertEqual(len(plain), len(styled))
        self.assertGreater(len(plain), 1)
        for line in plain + [ESCAPE.sub("", line) for line in styled]:
            self.assertNotIn("...", line)
        # A wrapped line starts under the first letter of the text.
        indent = len(plain_screen().marks["flag"]) + 1
        self.assertTrue(plain[0].startswith("flag "))
        self.assertEqual(" " * indent, plain[1][:indent])
        self.assertNotEqual(" ", plain[1][indent])


class TheGroupCardTests(unittest.TestCase):
    def test_a_member_review_gives_a_line_with_the_member_name(self):
        records = [("year", Path("."), {"scope": {"row_unit": "person"}}, {},
                    checker_of(review_finding("metadata_value", affected_rows=4,
                                              documented=2023))),
                   ("pid", Path("."), {"scope": {"row_unit": "person"}}, {},
                    checker_of(review_finding("pid_unique", affected_rows=1)))]
        lines = code_cards._review_flag_lines(plain_screen(), records)
        self.assertEqual(["flag year: differs from the documented value 2023: 4 people",
                          "flag pid: a pid that repeats: 1 person"],
                         [" ".join(line.split()) for line in lines])
        # The keys card shows pid_unique in its own line, so it skips it.
        lines = code_cards._review_flag_lines(plain_screen(), records, skip=("pid_unique",))
        self.assertEqual(1, len(lines))


# ---------------------------------------------------------------------------
# PC-03, PC-10, PC-11: the rules of the fill give flags
# ---------------------------------------------------------------------------


def ed_mod_age_session(*, person=False):
    fixed = short_fixes.ed_mod_age_fixed([])
    session = transport.ProposalDraftSession(
        expected_variable="ed_mod_age",
        proposal_schema=transport.load_output_schema("ed_mod_age"),
        available_columns=["raw_value"],
        expected_input_revision=fixed["input_revision"],
        expected_shared_payload_sha256=fixed["shared_payload_sha256"],
        expected_survey_id=fixed["survey_id"], expected_row_unit="person",
        questionnaire_documents={"synthetic-form": 1},
        require_questionnaire_evidence=True)
    session.person_basis = person
    return session


def fill_flags(proposal):
    return [item["issue"] for item in proposal["limitations"]
            if item["needed_evidence"] == catalog.FILL_FLAG_EVIDENCE]


class TheQuestionFlagTests(unittest.TestCase):
    def test_a_proposal_with_no_question_is_accepted_with_a_flag(self):
        session = ed_mod_age_session()
        accepted, _validation = session.submit(
            {"variable": "ed_mod_age", "proposal": short_fixes.ed_mod_age_fixed([])})
        self.assertEqual([transport.NO_QUESTION_FLAG], fill_flags(accepted))
        # The same session with a cited question: the flag goes.
        accepted, _validation = session.submit({"variable": "ed_mod_age", "proposal": (
            short_fixes.ed_mod_age_fixed([dict(short_fixes.INVENTED_QUESTION)]))})
        self.assertEqual([], fill_flags(accepted))
        # The talk with the person gets no flag.
        session = ed_mod_age_session(person=True)
        accepted, _validation = session.submit(
            {"variable": "ed_mod_age", "proposal": short_fixes.ed_mod_age_fixed([])})
        self.assertEqual([], fill_flags(accepted))

    def test_a_data_condition_still_needs_its_binding(self):
        # The binding rule of a data condition stays, because the do-file runs
        # the condition.
        p = data_logic.routes_proposal()
        p['bindings'] = []
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            data_logic.session(p).submit(data_logic.envelope(p))
        self.assertIn('without a matched binding', str(caught.exception))
        # The other direction: the bound routes are accepted.
        p = data_logic.routes_proposal()
        accepted, _validation = data_logic.session(p).submit(data_logic.envelope(p))
        self.assertEqual([], fill_flags(accepted))

    def test_the_card_shows_a_fill_flag_with_the_flag_mark(self):
        proposal_ = {"limitations": [
            {"affected_refs": [], "issue": transport.NO_QUESTION_FLAG,
             "needed_evidence": catalog.FILL_FLAG_EVIDENCE},
            {"affected_refs": [], "issue": "An invented limit of the agent.",
             "needed_evidence": "A document."}]}
        notes = review._note_lines(proposal_)
        self.assertIsInstance(notes[0], review.FlagNote)
        self.assertEqual("limit: An invented limit of the agent.", notes[1])
        text = " ".join(" ".join(review.notes_lines(plain_screen(), notes)).split())
        self.assertIn("flag The proposal cites no question", text)
        self.assertNotIn("limit The proposal cites", text)


class TheRouteFlagTests(unittest.TestCase):
    NO_RULE = {"source": route_chain.DATA}

    def test_the_route_rules_give_flags_and_skip_what_the_person_directed(self):
        import test_category_routes as routes_tests

        printed = routes_tests.mockup_proposal()
        found = route_chain.route_problems(printed, kind=route_chain.ONE,
                                           chain=self.NO_RULE)
        self.assertEqual(route_chain.ONE_QUESTION_FLAG.format(variable="educat7"),
                         found[0][0])
        self.assertTrue(any("comes from the questionnaire" in text for text, _ in found))
        # A construction that the person directed gets no flag at all.
        directed = mark(routes_tests.mockup_proposal(), WHOLE)
        self.assertEqual([], route_chain.route_problems(
            directed, kind=route_chain.ONE, chain=self.NO_RULE))
        # The data chain with its steps gets no flag.
        self.assertEqual([], route_chain.route_problems(
            data_chain_proposal(), kind=route_chain.SEVERAL, chain=self.NO_RULE))


# ---------------------------------------------------------------------------
# B2 leftover: dependencies is optional, and code derives the list
# ---------------------------------------------------------------------------


class TheDependencyListTests(unittest.TestCase):
    def test_every_output_schema_makes_dependencies_optional(self):
        folder = catalog.ROOT / "output schema"
        # CHANGED (2026-11-12, section 10): 62 output schemas. It was 51.
        paths = sorted(folder.glob("output_*.json"))
        self.assertEqual(62, len(paths))
        for path in paths:
            schema = json.loads(path.read_text(encoding="utf-8"))
            with self.subTest(schema=path.name):
                self.assertNotIn("dependencies", schema["required"])
                self.assertIn("dependency_revisions", schema["required"])
                self.assertIn("dependencies", schema["properties"])

    def test_a_submission_with_no_list_gets_the_list_from_code(self):
        p = age_exact()
        del p["dependencies"]
        del p["dependency_revisions"]
        session = transport.ProposalDraftSession(
            expected_variable="age", proposal_schema=transport.load_output_schema("age"),
            available_columns=["raw_value"], expected_input_revision=p["input_revision"],
            expected_shared_payload_sha256=p["shared_payload_sha256"],
            expected_survey_id=p["survey_id"], expected_row_unit="person")
        accepted, _validation = session.submit({"variable": "age", "proposal": p})
        self.assertEqual(([], {}), (accepted["dependencies"],
                                    accepted["dependency_revisions"]))

    def test_a_used_result_with_no_approval_is_still_refused(self):
        p = data_logic.routes_proposal()
        p["construction"]["routes"][0]["when"] = {
            "input": {"gld_variable": "empstat"}, "operator": "eq", "value": 1}
        del p["dependencies"]
        del p["dependency_revisions"]
        with self.assertRaises(transport.ProposalRepairRequired) as caught:
            data_logic.session(p).submit(data_logic.envelope(p))
        self.assertIn(transport._UNAPPROVED_DEPENDENCY, str(caught.exception))


# ---------------------------------------------------------------------------
# FD-01: one bad item no longer refuses the whole find
# ---------------------------------------------------------------------------


def invented_find():
    return {"questions": [{"id": "Q10"}, {"id": "Q10"}, {"id": "Q11"}],
            "shortlist": {"urban": {"columns": ["Urban_Rural", "Invented"],
                                    "question_ids": ["Q10", "Q12"]},
                          "subnatid1": {"columns": [], "question_ids": ["Q11"]}},
            "layout_variables": [{"name": "a", "codes": [{"code": 1}, {"code": 1}],
                                  "column_matches": []},
                                 {"name": "b", "codes": [], "column_matches": []}]}


class TheFindItemTests(unittest.TestCase):
    def test_the_bad_items_leave_and_the_rest_stays(self):
        errors = ["/questions/1/id (repeated id)",
                  "/shortlist/urban/columns/1 (unknown column)",
                  "/shortlist/urban/question_ids/1 (unknown question id)",
                  "/layout_variables/0/codes/1/code (repeated code)",
                  "/layout_variables/1/page (page outside 1-2)"]
        cleaned, dropped = qx.drop_bad_items(invented_find(), errors, ["urban", "subnatid1"])
        self.assertEqual([{"id": "Q10"}, {"id": "Q11"}], cleaned["questions"])
        self.assertEqual({"columns": ["Urban_Rural"], "question_ids": ["Q10"]},
                         cleaned["shortlist"]["urban"])
        self.assertEqual([{"name": "a", "codes": [{"code": 1}], "column_matches": []}],
                         cleaned["layout_variables"])
        self.assertEqual("The GEO find gave 5 items that the check cannot use, so the "
                         "check drops them: 1 question, 1 layout entry, 1 code of a "
                         "layout entry, 1 column of urban and 1 question id of urban.",
                         qx.left_out_line("GEO", dropped))
        # The input is not changed.
        self.assertEqual(3, len(invented_find()["questions"]))

    def test_an_entry_keeps_its_last_column_and_a_schema_error_stays(self):
        find = invented_find()
        self.assertIsNone(qx.drop_bad_items(
            find, ["/shortlist/urban/columns/0 (unknown column)",
                   "/shortlist/urban/columns/1 (unknown column)"], ["urban"]))
        # The last question id of an entry with no column stays too.
        self.assertIsNone(qx.drop_bad_items(
            find, ["/shortlist/subnatid1/question_ids/0 (unknown question id)"],
            ["subnatid1"]))
        # A fault that is no item gets the repair as before.
        self.assertIsNone(qx.drop_bad_items(find, ["/shortlist (additionalProperties)"],
                                            ["urban"]))
        self.assertIsNone(qx.drop_bad_items(
            find, ["/shortlist/hhid/columns/0 (unknown column)"], ["urban"]))

    def test_one_item_gives_the_singular_line(self):
        self.assertEqual("The GEO find gave 1 item that the check cannot use, so the "
                         "check drops it: 1 printed labor filter.",
                         qx.left_out_line("GEO", [("labor_universe", None)]))
        cleaned, dropped = qx.drop_bad_items(
            {"questions": [], "labor_universe": {"page": 9}, "shortlist": {}},
            ["/labor_universe/page (page outside 1-2)"], [])
        self.assertIsNone(cleaned["labor_universe"])
        self.assertEqual([("labor_universe", None)], dropped)


if __name__ == "__main__":
    unittest.main()

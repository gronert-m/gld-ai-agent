"""The data minimum takes a candidate column when the proposal names none
(2026-10-08).

Added (2026-10-08, the data-minimum candidates). Owner, 2026-10-08, after a
run: "ok so whty edmodage still missing? I thought I already said to take
the minimum age of the attenance... then it says no column of the school
attendance question is named... so it needs to identfiy out of all the
candidates it addressed during the fill, it will check the minimum age, it
should just present that". The owner chose "School's question first" and
"Yes, both" (minlaborage too).

When a minlaborage or ed_mod_age proposal names no column, code picks the
candidate columns itself, in this order:
- ed_mod_age: the raw_answer sources of the current school proposal, the
  columns of the find shortlist of school, then the columns of the find
  shortlist of ed_mod_age. A column that an educat7 or educat_orig proposal
  lists and the school proposal does not is left out.
- minlaborage: the columns of the find shortlist of minlaborage, then the
  first raw_answer source of the current lstatus proposal.

The value is the youngest approved age of the first candidate with an
answer. The card names the column and its place, lists the other
candidates and flags a different youngest age. A documented age still wins,
and a proposal that names its own column keeps the rule of before.

Each rule is tested in both directions. Every column, code, label and value
is invented. No model call and no network call happen.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import ls_fixtures as lf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import route_fixtures as rf  # noqa: E402
import run_fixtures  # noqa: E402
import section_run  # noqa: E402
from test_category_routes import RouteCase  # noqa: E402
from test_minimum_ages import (  # noqa: E402
    FromTheDataCase, fixed_age, from_data, no_stated_age, rows, unresolved_minimum)

NAN = rf.NAN
SCHOOL = "the school proposal"
SCHOOL_LIST = "the find shortlist of school"
OWN_LIST = "the find shortlist of ed_mod_age"
LABOR_LIST = "the find shortlist of minlaborage"
LSTATUS = "the lstatus proposal"


def listing(variable, columns, *, missing=None):
    """An unresolved proposal of ``variable`` that lists ``columns`` as
    raw_answer sources, with the missing codes of ``missing``."""
    proposal = unresolved_minimum(variable, columns, missing=missing)
    proposal["limitations"] = [{"affected_refs": [], "issue": "Invented: not built.",
                                "needed_evidence": "None."}]
    return proposal


def entry(*columns):
    return {"columns": list(columns), "question_ids": []}


def candidate(column, origin, missing=()):
    return {"column": column, "origin": origin, "missing_codes": list(missing)}


def flat(lines):
    return " ".join("\n".join(lines).split())


class TheCandidateTests(unittest.TestCase):

    def test_ed_mod_age_reads_school_first_then_the_shortlists(self):
        others = {"school": listing("school", ["s1", "s4"], missing={"s1": [9]})}
        shortlist = {"school": entry("s2", "s1"), "ed_mod_age": entry("s3", "s2")}
        self.assertEqual(
            [candidate("s1", SCHOOL, [9]), candidate("s4", SCHOOL),
             candidate("s2", SCHOOL_LIST), candidate("s3", OWN_LIST)],
            executor.data_minimum_candidates("ed_mod_age", others, shortlist))
        # With no school proposal, the shortlist of school comes first.
        self.assertEqual(
            [candidate("s2", SCHOOL_LIST), candidate("s1", SCHOOL_LIST),
             candidate("s3", OWN_LIST)],
            executor.data_minimum_candidates("ed_mod_age", {}, shortlist))

    def test_an_attainment_only_column_is_left_out(self):
        others = {"educat7": listing("educat7", ["e3"]),
                  "school": listing("school", ["s1"])}
        shortlist = {"ed_mod_age": entry("e3", "s3")}
        self.assertEqual([candidate("s1", SCHOOL), candidate("s3", OWN_LIST)],
                         executor.data_minimum_candidates("ed_mod_age", others,
                                                          shortlist))
        others = {"educat_orig": listing("educat_orig", ["e3"])}
        self.assertEqual([candidate("s3", OWN_LIST)],
                         executor.data_minimum_candidates("ed_mod_age", others,
                                                          shortlist))
        # The other direction: a column that school lists too stays.
        others = {"educat7": listing("educat7", ["e3"]),
                  "school": listing("school", ["e3"])}
        self.assertEqual([candidate("e3", SCHOOL), candidate("s3", OWN_LIST)],
                         executor.data_minimum_candidates("ed_mod_age", others,
                                                          shortlist))

    def test_the_variable_age_and_an_entry_with_no_source_give_nothing(self):
        shortlist = {"school": {"no_source": True, "reason": "Invented."},
                     "ed_mod_age": entry("ed_mod_age", "age")}
        self.assertEqual([], executor.data_minimum_candidates("ed_mod_age", {},
                                                              shortlist))
        self.assertEqual([], executor.data_minimum_candidates("ed_mod_age", None, None))
        self.assertEqual([], executor.data_minimum_candidates("school", {}, {
            "school": entry("s1")}))

    def test_minlaborage_reads_its_shortlist_then_lstatus(self):
        others = {"lstatus": listing("lstatus", ["q_work", "q_search"],
                                     missing={"q_work": [7]})}
        self.assertEqual(
            [candidate("q_avail", LABOR_LIST), candidate("q_work", LSTATUS, [7])],
            executor.data_minimum_candidates(
                "minlaborage", others, {"minlaborage": entry("q_avail")}))
        # Only the first raw_answer source of lstatus is a candidate.
        self.assertEqual([candidate("q_work", LSTATUS, [7])],
                         executor.data_minimum_candidates("minlaborage", others, {}))
        # ed_mod_age reads no lstatus proposal, and minlaborage no school one.
        self.assertEqual([], executor.data_minimum_candidates("ed_mod_age", others, {}))
        self.assertEqual([], executor.data_minimum_candidates(
            "minlaborage", {"school": listing("school", ["s1"])}, {}))

    def test_at_most_five_candidates(self):
        shortlist = {"ed_mod_age": entry(*[f"c{index}" for index in range(8)])}
        found = executor.data_minimum_candidates("ed_mod_age", {}, shortlist)
        self.assertEqual(["c0", "c1", "c2", "c3", "c4"],
                         [item["column"] for item in found])

    def test_the_origins_agree_in_the_two_modules(self):
        for variable in executor.MINIMUM_AGE_VARIABLES:
            self.assertEqual(executor.candidate_origins(variable),
                             review.DATA_MINIMUM_ORIGINS[variable])
        self.assertEqual(executor.CANDIDATE_LIMIT, review.DATA_MINIMUM_CANDIDATES)


def candidate_rows():
    """rows() of test_minimum_ages with two more invented columns: s2 has
    answers from age 3, and blank has none."""
    return {**rows(), "s2": [NAN, 1.0, 1.0, NAN, NAN, NAN, NAN, NAN],
            "blank": [NAN] * 8}


CANDIDATES = [candidate("blank", SCHOOL), candidate("s1", SCHOOL, [9]),
              candidate("s2", SCHOOL_LIST), candidate("gone", OWN_LIST)]


class TheRecordTests(unittest.TestCase):

    def test_no_column_takes_the_first_candidate_with_an_answer(self):
        columns = candidate_rows()
        proposal = no_stated_age("ed_mod_age", sources=())
        found = executor.data_minimum(proposal, columns, columns["age"],
                                      candidates=CANDIDATES)
        self.assertEqual({
            "status": "counted", "column": "s1", "question": None, "origin": SCHOOL,
            "youngest": [{"age": 6, "rows": 2}, {"age": 7, "rows": 1},
                         {"age": 9, "rows": 1}],
            "candidates": [
                {"column": "blank", "origin": SCHOOL, "status": "no_answer",
                 "age": None},
                {"column": "s2", "origin": SCHOOL_LIST, "status": "counted", "age": 3},
                {"column": "gone", "origin": OWN_LIST, "status": "absent",
                 "age": None}]}, found)
        review._check_data_minimum({"data_minimum": found}, "ed_mod_age")

    def test_a_proposal_that_names_its_own_column_is_unchanged(self):
        # The other direction: the candidates do not change the record of a
        # proposal that names its column, with or without a value.
        columns = candidate_rows()
        for proposal in (fixed_age("ed_mod_age", 6), no_stated_age("ed_mod_age")):
            with self.subTest(status=proposal["status"]):
                before = executor.data_minimum(proposal, columns, columns["age"])
                self.assertEqual(before, executor.data_minimum(
                    proposal, columns, columns["age"], candidates=CANDIDATES))
                self.assertNotIn("origin", before)
                self.assertNotIn("candidates", before)

    def test_no_answer_no_age_and_no_candidate(self):
        columns = candidate_rows()
        proposal = no_stated_age("ed_mod_age", sources=())
        nothing = executor.data_minimum(
            proposal, columns, columns["age"],
            candidates=[candidate("blank", SCHOOL), candidate("gone", OWN_LIST)])
        self.assertEqual(("no_answer", "blank", SCHOOL),
                         (nothing["status"], nothing["column"], nothing["origin"]))
        self.assertEqual([{"column": "gone", "origin": OWN_LIST, "status": "absent",
                           "age": None}], nothing["candidates"])
        no_age = executor.data_minimum(proposal, columns, None, candidates=CANDIDATES)
        self.assertEqual(("no_age", "blank"), (no_age["status"], no_age["column"]))
        self.assertEqual({"no_age"}, {item["status"] for item in no_age["candidates"]})
        self.assertEqual({"status": "no_column", "column": None, "question": None,
                          "candidates": []},
                         executor.data_minimum(proposal, columns, columns["age"],
                                               candidates=[]))
        for record in (nothing, no_age):
            review._check_data_minimum({"data_minimum": record}, "ed_mod_age")

    def test_a_code_attempt_from_a_candidate_lists_the_others(self):
        columns = candidate_rows()
        proposal = from_data(column="s1", missing=[9])
        found = executor.data_minimum(proposal, columns, columns["age"],
                                      candidates=CANDIDATES, origin=SCHOOL)
        self.assertEqual(("counted", "s1", SCHOOL),
                         (found["status"], found["column"], found["origin"]))
        self.assertEqual(["blank", "s2", "gone"],
                         [item["column"] for item in found["candidates"]])
        # The other direction: with no origin (the agent named the column),
        # or an origin of another variable, the record is the one of before.
        plain = executor.data_minimum(proposal, columns, columns["age"])
        self.assertEqual(plain, executor.data_minimum(
            proposal, columns, columns["age"], candidates=CANDIDATES))
        self.assertEqual(plain, executor.data_minimum(
            proposal, columns, columns["age"], candidates=CANDIDATES, origin=LSTATUS))

    def test_the_review_refuses_a_bad_record(self):
        columns = candidate_rows()
        good = executor.data_minimum(no_stated_age("ed_mod_age", sources=()), columns,
                                     columns["age"], candidates=CANDIDATES)
        review._check_data_minimum({"data_minimum": good}, "ed_mod_age")
        other = copy.deepcopy(good["candidates"][1])
        bad = [
            ("minlaborage", good),
            ("ed_mod_age", {**good, "origin": LSTATUS}),
            ("ed_mod_age", {key: value for key, value in good.items()
                            if key != "candidates"}),
            ("ed_mod_age", {**good, "candidates": good["candidates"] * 2}),
            ("ed_mod_age", {**good, "candidates": [{**other, "age": None}]}),
            ("ed_mod_age", {**good, "candidates": [{**other, "value": 1}]}),
            ("ed_mod_age", {**good, "candidates": [{**other, "column": "s1"}]}),
            ("ed_mod_age", {"status": "no_column", "column": None, "question": None,
                            "candidates": [other]}),
            ("ed_mod_age", {"status": "no_column", "column": None, "question": None,
                            "origin": SCHOOL, "candidates": []}),
        ]
        for variable, record in bad:
            with self.subTest(variable=variable, record=record):
                with self.assertRaises(review.ProposalReviewError):
                    review._check_data_minimum({"data_minimum": record}, variable)


class TheCardTests(RouteCase):
    def attempt_with(self, proposal, *, candidates=CANDIDATES, age=True, name="a-1"):
        columns = candidate_rows()

        def add(display):
            return {**display, "data_minimum": executor.data_minimum(
                proposal, columns, columns["age"] if age else None,
                candidates=candidates)}

        return self.attempt(proposal, rows(), display=add, name=name)

    def test_a_documented_age_keeps_its_cross_check(self):
        # A resolved proposal with no column: the cross-check comes from
        # the candidate, and its place is named.
        text = flat(self.card(self.attempt_with(
            fixed_age("ed_mod_age", 15, sources=(), bound=False))))
        self.assertIn("every row in scope gets 15", text)
        self.assertIn("youngest age with an answer to s1 (from the school proposal): 6",
                      text)
        self.assertIn("other candidates: blank (the school proposal): nobody has an "
                      "answer; s2 (the find shortlist of school): 3; gone (the find "
                      "shortlist of ed_mod_age): not in the data", text)
        self.assertIn("The candidates give other youngest ages: s1 6, s2 3", text)
        self.assertIn("The proposed ed_mod_age 15 differs from the data minimum 6", text)
        self.assertNotIn("no column of the school attendance question", text)

    def test_candidates_that_agree_give_no_flag(self):
        text = flat(self.card(self.attempt_with(
            fixed_age("ed_mod_age", 6, sources=(), bound=False),
            candidates=[candidate("s1", SCHOOL, [9]), candidate("blank", OWN_LIST)])))
        self.assertIn("other candidates: blank (the find shortlist of ed_mod_age): "
                      "nobody has an answer", text)
        self.assertNotIn("The candidates give other youngest ages", text)
        self.assertNotIn("differs", text)

    def unresolved(self):
        proposal = no_stated_age("ed_mod_age")
        proposal.update(sources=[], questions=[], bindings=[])
        return proposal

    def test_no_candidate_with_an_answer_names_the_candidates(self):
        text = flat(self.card(self.attempt_with(
            self.unresolved(),
            candidates=[candidate("blank", SCHOOL), candidate("gone", OWN_LIST)])))
        self.assertIn("data minimum: no candidate column has an answer, so code cannot "
                      "take the youngest age with an answer", text)
        self.assertIn("candidates tried: blank (the school proposal): nobody has an "
                      "answer; gone (the find shortlist of ed_mod_age): not in the "
                      "data", text)
        self.assertIn("Unresolved: approval is unavailable", text)

    def test_no_approved_age_names_the_candidates(self):
        text = flat(self.card(self.attempt_with(self.unresolved(), age=False)))
        self.assertIn("data minimum: age is not approved, so code cannot take the "
                      "youngest age with an answer", text)
        self.assertIn("candidates tried: blank (the school proposal); s1 (the school "
                      "proposal); s2 (the find shortlist of school); gone (the find "
                      "shortlist of ed_mod_age)", text)

    def test_no_candidate_names_the_places(self):
        text = flat(self.card(self.attempt_with(self.unresolved(), candidates=[])))
        self.assertIn("data minimum: no column of the school attendance question is "
                      "named, and the school proposal, the find shortlist of school "
                      "and the find shortlist of ed_mod_age name no other column, so "
                      "code cannot take the youngest age with an answer", text)
        # The other direction: a record from before the candidates keeps
        # its line.
        text = flat(self.card(self.attempt_with(self.unresolved(), candidates=None,
                                                name="a-2")))
        self.assertIn("data minimum: no column of the school attendance question is "
                      "named, so code cannot take the youngest age with an answer", text)


class EducationCandidateTests(FromTheDataCase):
    """ed_mod_age in the EDU run. The invented ages are 4, 6, 9 and 40. s1
    (attending school now) has the declared missing code 9 at age 4, so its
    answers are at 6, 9 and 40. s2 (attended school ever) has a blank at age
    4 and answers from age 6. s5 has answers at every age, from 4. e3 (the
    highest level attained) has an answer at every age, and the educat7
    proposal lists it. s0 holds only the code 9.

    The scripted find gives a variable its listed columns, and no_source
    for a variable that it does not list. A variable with no_source gets the
    no-source card of code and no fill, so a school proposal needs a
    shortlist of school too."""

    EXTRA = {"age": [4, 6, 9, 40], "s1": [9, 1, 2, 1], "e3": [1, 1, 2, 3],
             "s2": [NAN, 1.0, 1.0, 2.0], "s5": [1, 1, 2, 2], "s0": [9, 9, 9, 9]}
    LABELS = {"s1": "Attending school now", "e3": "Highest level attained",
              "s2": "Attended school ever", "s5": "Invented school column",
              "s0": "Invented column of codes 9"}
    VALUE_LABELS = {"s1": {1: "Yes", 2: "No", 9: "Don't know"}}
    TITLE = "Education (EDU) 1/"

    def run_education(self, proposal, *, school=None, find=None, approve=True,
                      answers=("a",)):
        if approve:
            run_fixtures.approve_age(self)
        script = run_fixtures.RunScript()
        script.find_columns = {"age": ["age"], "educat7": ["e3"], **(find or {})}
        script.proposals["ed_mod_age"] = lambda _opening: copy.deepcopy(proposal)
        script.proposals["educat7"] = lambda _opening: listing("educat7", ["e3"])
        if school is not None:
            script.proposals["school"] = lambda _opening: copy.deepcopy(school)
        code, text, _held = self.run_section("EDU", script, *answers, *["k"] * 8)
        card = " ".join(self.card(text, self.TITLE, "ed_mod_age").split())
        return code, text, card

    def test_no_column_gets_the_value_from_the_school_proposal(self):
        code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []),
            school=listing("school", ["s1"], missing={"s1": [9]}),
            find={"school": ["s1", "s5"], "ed_mod_age": ["e3", "s2"]})
        self.assertEqual(0, code, text)
        self.assertIn("computed by code", card)
        self.assertIn("from the data: every row gets the youngest approved age with "
                      "an answer to s1", card)
        self.assertIn("youngest age with an answer to s1 (from the school proposal): 6",
                      card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the questionnaire states no minimum age, so code took "
                      "the youngest approved age with an answer to s1, a column from "
                      "the school proposal", card)
        self.assertIn("other candidates: s5 (the find shortlist of school): 4; s2 (the "
                      "find shortlist of ed_mod_age): 6", card)
        self.assertIn("The candidates give other youngest ages: s1 6, s5 4", card)
        # e3 is the attainment question: educat7 lists it, school does not.
        self.assertNotIn("e3 (", card)
        attempt = self.current("ed_mod_age")
        self.assertEqual("approved", review.outcome(attempt))
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual(("code_built", SCHOOL),
                         (task["origin"], task["data_minimum_origin"]))
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual("s1", proposal["construction"]["source_id"])
        self.assertEqual({"id": "s1", "kind": "raw_answer", "missing_codes": [9]},
                         proposal["sources"][0])
        result = json.loads((attempt / review.RESULT_RECORD).read_text())
        held = result["diagnostics"]["data_minimum"]
        self.assertEqual((6, SCHOOL), (held["youngest"][0]["age"], held["origin"]))
        block = (attempt / review.RENDERED_BLOCK).read_text()
        self.assertIn("capture confirm string variable s1", block)

    def test_with_no_school_proposal_the_shortlist_of_school_gives_it(self):
        code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []),
            find={"school": ["s2"], "ed_mod_age": ["s5"]})
        self.assertEqual(0, code, text)
        self.assertIn("youngest age with an answer to s2 (from the find shortlist of "
                      "school): 6", card)
        self.assertIn("other candidates: s5 (the find shortlist of ed_mod_age): 4",
                      card)
        self.assertEqual("approved", review.outcome(self.current("ed_mod_age")))

    def test_an_attainment_only_column_is_skipped(self):
        # e3 comes first in the shortlist of ed_mod_age, but educat7 lists
        # it and no school proposal does. So s2 gives the value, not e3.
        code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []), find={"ed_mod_age": ["e3", "s2"]})
        self.assertEqual(0, code, text)
        self.assertIn("youngest age with an answer to s2 (from the find shortlist of "
                      "ed_mod_age): 6", card)
        self.assertNotIn("e3", card)

    def test_a_proposal_that_names_its_own_column_is_unchanged(self):
        # The other direction: the agent named s2. Code keeps it, and the
        # card shows no place and no other candidate.
        code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", ["s2"]),
            school=listing("school", ["s5"]),
            find={"school": ["s5"], "ed_mod_age": ["s2"]})
        self.assertEqual(0, code, text)
        self.assertIn("youngest age with an answer to s2: 6", card)
        self.assertNotIn("other candidates", card)
        self.assertNotIn("a column from", card)
        task = json.loads((self.current("ed_mod_age") / "task.json").read_text())
        self.assertNotIn("data_minimum_origin", task)

    def test_the_no_source_card_gets_the_value_too(self):
        # The find lists no column for ed_mod_age, so no fill runs for it,
        # and code writes its no-source card. That proposal names no column
        # either, so code takes the value from the school proposal.
        code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []),
            school=listing("school", ["s1"], missing={"s1": [9]}),
            find={"school": ["s1"]})
        self.assertEqual(0, code, text)
        self.assertIn("youngest age with an answer to s1 (from the school proposal): 6",
                      card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the proposal gives no minimum age, so code took the "
                      "youngest approved age with an answer to s1, a column from the "
                      "school proposal", card)
        attempt = self.current("ed_mod_age")
        task = json.loads((attempt / "task.json").read_text())
        model = json.loads((attempt.parent / task["model_attempt"] / "task.json")
                           .read_text())
        self.assertEqual("no_source", model["origin"])
        self.assertEqual("approved", review.outcome(attempt))

    def test_no_candidate_keeps_the_card_unresolved_and_says_why(self):
        # The fill runs (the shortlist of ed_mod_age names e3), but e3 is
        # the attainment question, and no school proposal or shortlist names
        # a column.
        _code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []), find={"ed_mod_age": ["e3"]},
            answers=())
        self.assertIn("data minimum: no column of the school attendance question is "
                      "named, and the school proposal, the find shortlist of school "
                      "and the find shortlist of ed_mod_age name no other column, so "
                      "code cannot take the youngest age with an answer", card)
        self.assertIn("Unresolved: approval is unavailable", card)
        self.assertEqual([], self.code_attempts("ed_mod_age"))

    def test_no_candidate_with_an_answer_keeps_the_card_unresolved(self):
        _code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []),
            school=listing("school", ["s0"], missing={"s0": [9]}),
            find={"school": ["s0"], "ed_mod_age": ["e3"]}, answers=())
        self.assertIn("data minimum: no candidate column has an answer, so code cannot "
                      "take the youngest age with an answer", card)
        self.assertIn("candidates tried: s0 (the school proposal): nobody has an "
                      "answer", card)
        self.assertIn("Unresolved: approval is unavailable", card)
        self.assertEqual([], self.code_attempts("ed_mod_age"))

    def test_no_approved_age_keeps_the_card_unresolved(self):
        _code, text, card = self.run_education(
            unresolved_minimum("ed_mod_age", []),
            school=listing("school", ["s1"], missing={"s1": [9]}),
            find={"school": ["s1"], "ed_mod_age": ["e3"]}, approve=False, answers=())
        self.assertIn("data minimum: age is not approved, so code cannot take the "
                      "youngest age with an answer", card)
        self.assertIn("candidates tried: s1 (the school proposal)", card)
        self.assertIn("Unresolved: approval is unavailable", card)
        self.assertEqual([], self.code_attempts("ed_mod_age"))


class LabourCandidateTests(FromTheDataCase):
    """minlaborage in the LS run, as in FromTheDataRunTests: the invented
    ages are 12, 15, 30 and 48. The LS find of this survey comes from the
    questionnaire extract, so its shortlist holds no column, and the lstatus
    proposal of the fixture names q_work first, with no declared missing
    code. A documented age is tested in a run here: the ed_mod_age contract
    needs verified questionnaire evidence, which the invented EDU survey
    does not hold, so TheCardTests tests the documented ed_mod_age."""

    EXTRA = {"age": [12, 15, 30, 48]}
    TITLE = "Labour (LS) 1/3 - minlaborage"

    def test_a_documented_age_gets_the_cross_check_from_lstatus(self):
        run_fixtures.approve_age(self)
        script = run_fixtures.RunScript()
        script.proposals["minlaborage"] = \
            lambda _opening: run_fixtures.fixed_value("minlaborage", 20)
        code, text, held = self.run_section("LS", script, "a", "a", "k")
        self.assertEqual((0, []), (code, held), text)
        card = " ".join(self.card(text, self.TITLE, "minlaborage").split())
        self.assertIn("every row in scope gets 20", card)
        self.assertIn("youngest age with an answer to q_work (from the lstatus "
                      "proposal): 12", card)
        self.assertIn("The proposed minlaborage 20 differs from the data minimum 12",
                      card)
        self.assertEqual([], self.code_attempts("minlaborage"))


class LabourShortlistTests(lf.ParityCase):
    """minlaborage in the LS run of a survey with no document (the fixture
    of test_ls_normal_path.NoDocumentTests). The LS find is a model find:
    here the shortlist of minlaborage names q_search, and the lstatus
    proposal names q_work first. The invented ages are 12, 35, 48 and 8."""

    def setUp(self):
        super().setUp()
        for pdf in (self.case.master / "Doc" / "Questionnaires").glob("*.pdf"):
            pdf.unlink()
        script = run_fixtures.RunScript()
        script.find = lf.no_document_find
        ask, lines, held = self.answers("a", "k", "k", "k", "k", "k")
        code = section_run.run(self.survey, section="DEM", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual((0, []), (code, held), "\n".join(lines))

    def run_ls(self, shortlisted):
        script = lf.no_document_script()

        def find(opening):
            calls = lf.no_document_find(opening)
            shortlist = calls[0][1]["shortlist"]
            if "minlaborage" in shortlist:
                shortlist["minlaborage"] = (
                    {**shortlist["minlaborage"], "columns": list(shortlisted)}
                    if shortlisted else {"no_source": True,
                                        "reason": run_fixtures.NO_SOURCE})
            return calls

        def minimum(opening):
            proposal = lf.no_document_minimum(opening)
            proposal["sources"] = []
            return proposal

        script.find = find
        script.proposals["minlaborage"] = minimum
        ask, lines, _held = self.answers()
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        return " ".join(text[text.index("Labour (LS) 1/3 - minlaborage"):
                             text.index("minlaborage >")].split())

    def test_the_shortlist_of_minlaborage_comes_first(self):
        card = self.run_ls(["q_search"])
        self.assertIn("youngest age with an answer to q_search (from the find "
                      "shortlist of minlaborage): 8", card)
        self.assertIn("other candidates: q_work (the lstatus proposal): 8", card)
        self.assertNotIn("The candidates give other youngest ages", card)
        task = json.loads((lf.current_attempt(self, "minlaborage") / "task.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(LABOR_LIST, task["data_minimum_origin"])

    def test_with_no_shortlisted_column_lstatus_gives_it(self):
        # The other direction: an empty shortlist of minlaborage leaves the
        # lstatus proposal.
        card = self.run_ls([])
        self.assertIn("youngest age with an answer to q_work (from the lstatus "
                      "proposal): 8", card)
        self.assertNotIn("other candidates", card)


if __name__ == "__main__":
    unittest.main()

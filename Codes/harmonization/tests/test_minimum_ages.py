"""The minimum ages minlaborage and ed_mod_age (2026-10-04).

Owner, 2026-10-04: "so when minlaborage or educat minimum age, or any minimum
age is not shown... it should still show unresolved, BUT somewhere it should
show the minimum age with non-missing values... It should not look so hard
in the questionnaire, like go multiple times if it is not there bec i dont
want to waste token on something so simple... just use the minimum age with
nonmissing value.. understand? for minimum education that should be based
on school attendance, not educational attainment".

Each rule is tested in both directions. Every column, code, label and value
is invented. No model call and no network call happen.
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

import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import route_fixtures as rf  # noqa: E402
import run_fixtures  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
from test_category_routes import RouteCase  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402

NAN = rf.NAN
NO_AGE = "the questionnaire states no minimum age"


def attendance_question():
    return rf.question("S1", "Are you attending school now?", rf.YES_NO, page=7)


def fixed_age(variable, value, *, sources=("s1",), bound=True):
    """A fixed minimum age that names its column first in sources."""
    proposal = base(variable)
    proposal["sources"] = [source(name) for name in sources]
    proposal["questions"] = [attendance_question()] if bound else []
    proposal["bindings"] = [rf.binding("S1", "s1", (1, 2))] if bound else []
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": value,
        "context_basis": "The invented questionnaire prints the filter.",
        "evidence_refs": ["e1"], "explanation": "One value for every row."}
    return proposal


def no_stated_age(variable, *, sources=("s1",)):
    """The unresolved proposal of a questionnaire with no stated age."""
    proposal = fixed_age(variable, 0, sources=sources)
    proposal.update(status="unresolved", construction=None, domain=None,
                    limitations=[{"affected_refs": [], "issue": NO_AGE,
                                  "needed_evidence": "A printed age filter."}])
    return proposal


def rows():
    """s1 (attendance) has answers from age 6, e3 (attainment) from age 3,
    and s1 holds the declared missing code 9 at age 2."""
    return {
        "s1":  [9.0, NAN, 1.0, 2.0, 1.0, 1.0, 2.0, 1.0],
        "e3":  [1.0, 1.0, 2.0, NAN, 3.0, 4.0, 5.0, NAN],
        "age": [2.0, 3.0, 6.0, 6.0, 7.0, 9.0, 40.0, NAN],
    }


def with_missing_code(proposal):
    for item in proposal["sources"]:
        if item["id"] == "s1":
            item["missing_codes"] = [9]
    return proposal


class DataMinimumTests(unittest.TestCase):
    def test_the_youngest_ages_with_an_answer(self):
        proposal = with_missing_code(fixed_age("ed_mod_age", 6))
        found = executor.data_minimum(proposal, rows(), rows()["age"])
        self.assertEqual({"status": "counted", "column": "s1", "question": "S1",
                          "youngest": [{"age": 6, "rows": 2}, {"age": 7, "rows": 1},
                                       {"age": 9, "rows": 1}]}, found)

    def test_the_attendance_column_is_used_not_attainment(self):
        # The attainment column e3 has answers from age 2. The proposal
        # names the attendance column s1 first, so the minimum is 6.
        proposal = with_missing_code(fixed_age("ed_mod_age", 6, sources=("s1", "e3")))
        found = executor.data_minimum(proposal, rows(), rows()["age"])
        self.assertEqual(6, found["youngest"][0]["age"])
        # The other direction: a proposal that names e3 first gets 2.
        other = fixed_age("ed_mod_age", 6, sources=("e3", "s1"), bound=False)
        self.assertEqual(2, executor.data_minimum(
            other, rows(), rows()["age"])["youngest"][0]["age"])

    def test_no_column_no_age_and_no_answer(self):
        self.assertEqual({"status": "no_column", "column": None, "question": None},
                         executor.data_minimum(fixed_age("minlaborage", 15, sources=()),
                                               rows(), rows()["age"]))
        self.assertEqual("no_age", executor.data_minimum(
            fixed_age("minlaborage", 15), rows(), None)["status"])
        # A retained column with the name of the variable names no question.
        retained = fixed_age("ed_mod_age", 6, sources=("ed_mod_age",), bound=False)
        self.assertEqual("no_column", executor.data_minimum(
            retained, {**rows(), "ed_mod_age": [6.0] * 8}, rows()["age"])["status"])
        empty = {**rows(), "s1": [NAN] * 8}
        self.assertEqual("no_answer", executor.data_minimum(
            fixed_age("minlaborage", 15), empty, rows()["age"])["status"])


class DataMinimumCardTests(RouteCase):
    def attempt_with_minimum(self, proposal, *, age=True):
        columns = rows()

        def add(display):
            return {**display, "data_minimum": executor.data_minimum(
                proposal, columns, columns["age"] if age else None)}

        return self.attempt(proposal, columns, display=add)

    def test_a_stated_age_shows_the_data_minimum_as_a_cross_check(self):
        lines = self.card(self.attempt_with_minimum(
            with_missing_code(fixed_age("ed_mod_age", 6))))
        text = "\n".join(lines)
        self.assertIn("every row in scope gets 6", text)
        self.assertIn("youngest age with an answer to s1 (S1): 6", text)
        self.assertIn("three youngest ages: 6 (2 people), 7 (1 person), 9 (1 person)",
                      text)
        self.assertNotIn("differs", text)
        self.assertIn("Ready for your decision", text)

    def test_a_value_that_differs_gives_a_flag_with_both_numbers(self):
        text = "\n".join(self.card(self.attempt_with_minimum(
            with_missing_code(fixed_age("ed_mod_age", 15)))))
        self.assertIn("The proposed ed_mod_age 15 differs from the data minimum 6", text)

    def test_no_stated_age_is_unresolved_and_shows_the_data_minimum(self):
        root = self.attempt_with_minimum(with_missing_code(no_stated_age("minlaborage")))
        text = "\n".join(self.card(root))
        self.assertIn("LOGIC      " + NO_AGE, text)
        self.assertIn("youngest age with an answer to s1 (S1): 6", text)
        self.assertIn("Unresolved: approval is unavailable", text)
        self.assertNotIn("differs", text)

    def test_no_column_says_so(self):
        text = "\n".join(self.card(self.attempt_with_minimum(
            fixed_age("ed_mod_age", 6, sources=(), bound=False))))
        self.assertIn("data minimum: no column of the school attendance question is "
                      "named, so code cannot show the youngest age with an answer",
                      " ".join(text.split()))

    def test_no_approved_age_says_so(self):
        text = "\n".join(self.card(self.attempt_with_minimum(
            fixed_age("minlaborage", 15), age=False)))
        self.assertIn("data minimum: age is not approved", text)

    def test_another_variable_cannot_save_a_data_minimum(self):
        proposal = rf.school_universe_routes()

        def add(display):
            return {**display, "data_minimum": {"status": "no_column",
                                                "column": None, "question": None}}

        with self.assertRaises(review.ProposalReviewError):
            self.attempt(proposal, rf.school_rows(10), display=add)


class LookOnceTests(unittest.TestCase):
    def requirements(self, variable):
        contract = json.loads((catalog.ROOT / "contract schema"
                               / f"contract_{variable}.json").read_text())
        return {item["id"]: item for item in contract["x-gld"]["semantic_requirements"]}

    def test_the_contracts_state_the_rules(self):
        for variable in ("minlaborage", "ed_mod_age"):
            with self.subTest(variable=variable):
                held = self.requirements(variable)
                self.assertIn("at most one search", held["look_once"]["statement"])
                self.assertIn(f'"{NO_AGE}"', held["look_once"]["statement"])
                self.assertIn("Do not read further", held["look_once"]["statement"])
                self.assertIn("never the value", held["data_minimum"]["statement"])
                for name in ("look_once", "data_minimum"):
                    self.assertEqual("User decision", held[name]["source_heading"])
        self.assertIn("the school attendance question",
                      self.requirements("ed_mod_age")["data_minimum"]["statement"])
        self.assertIn("the first question of the labour module",
                      self.requirements("minlaborage")["data_minimum"]["statement"])
        # The other direction: no other contract holds the rules.
        self.assertNotIn("look_once", self.requirements("school"))
        self.assertNotIn("data_minimum", self.requirements("icls_v"))

    def test_the_fill_prompt_states_the_rules(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(
            encoding="utf-8").split())
        self.assertIn("minlaborage and ed_mod_age: look for the minimum age once. Use "
                      "the find's shortlist and at most one search.", text)
        self.assertIn(f'the limitation issue "{NO_AGE}", and read no more', text)
        self.assertIn("Never take the value from the data.", text)


class TheRunTests(run_fixtures.RunCase):
    """The data minimum in the labor-status run: minlaborage names the
    invented column q_work (worked for pay last week; ages 20 to 62)."""

    def script(self, value=15, sources=("q_work",)):
        script = run_fixtures.RunScript()

        def minimum(_opening):
            proposal = run_fixtures.fixed_value("minlaborage", value)
            proposal["sources"] = [source(name) for name in sources]
            return proposal

        script.proposals["minlaborage"] = minimum
        return script

    def test_the_card_shows_the_youngest_age_with_an_answer(self):
        run_fixtures.approve_age(self)
        script = self.script()
        ask, lines, _held = self.answers("a", "k", "k")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("youngest age with an answer to q_work: 20", text)
        self.assertIn("three youngest ages: 20 (1 person), 35 (1 person), "
                      "48 (1 person)", text)
        self.assertIn("The proposed minlaborage 15 differs from the data minimum 20",
                      text)
        attempts = self.work / "variables" / "minlaborage" / "attempts"
        result = json.loads((sorted(attempts.iterdir())[-1] / "result.json").read_text())
        self.assertEqual("counted", result["diagnostics"]["data_minimum"]["status"])
        # The result is the stated value, not the data minimum.
        self.assertEqual("approved", review.outcome(sorted(attempts.iterdir())[-1]))

    def test_with_no_approved_age_the_card_says_so_and_waits_for_nothing(self):
        script = self.script()
        ask, lines, _held = self.answers("a", "k", "k")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("data minimum: age is not approved, so code cannot show the "
                      "youngest age with an answer to q_work", " ".join(text.split()))
        self.assertNotIn("waits for age", text.split("lstatus")[0])

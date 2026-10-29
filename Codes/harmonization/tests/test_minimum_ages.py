"""The minimum ages minlaborage and ed_mod_age (2026-10-04).

Owner, 2026-10-04: "so when minlaborage or educat minimum age, or any minimum
age is not shown... it should still show unresolved, BUT somewhere it should
show the minimum age with non-missing values... It should not look so hard
in the questionnaire, like go multiple times if it is not there bec i dont
want to waste token on something so simple... just use the minimum age with
nonmissing value.. understand? for minimum education that should be based
on school attendance, not educational attainment".

CHANGED (2026-10-05, the minimum ages from the data): the data minimum is
the value when no document states the minimum age. Owner, 2026-10-05: "how
about the PART WITH THE minimum age values? like if its not in the
quesitonnaire in one go, we just look at the minimum value where the
education or labor questona are non missing", and the choice "Use the data
minimum". The agent still sends an unresolved proposal that names the
column. Code then writes a code attempt with the operation data_minimum, and
every row gets the youngest approved age with an answer in that column. A
documented age wins, and the data minimum stays a cross-check. The tests of
this change are DataMinimumOperationTests, the new tests of
DataMinimumCardTests, FromTheDataRunTests, EducationRunTests and
DataMinimumStataTests. Each assertion that changed has a CHANGED note.

Each rule is tested in both directions. Every column, code, label and value
is invented. No model call and no network call happen.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import route_fixtures as rf  # noqa: E402
import run_fixtures  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import template_adapter  # noqa: E402
from test_category_routes import RouteCase, profile_columns  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402
from test_variable_card import pointer, write_json  # noqa: E402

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


DATA_EVIDENCE = "e-data-minimum"


def from_data(variable="ed_mod_age", column="s1", *, missing=(), bound=False):
    """The code proposal of a minimum age from the data (the operation
    data_minimum), as code_built.data_minimum_proposal writes it. With
    ``bound`` the invented question S1 is bound to s1."""
    proposal = base(variable)
    proposal["sources"] = [{"id": column, "kind": "raw_answer",
                            "missing_codes": list(missing)}]
    proposal["questions"] = [attendance_question()] if bound else []
    proposal["bindings"] = [rf.binding("S1", "s1", (1, 2))] if bound else []
    proposal["evidence"] = proposal["evidence"] + [
        {"id": DATA_EVIDENCE, "kind": "profile", "reference": column, "page": None,
         "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "operation": "data_minimum",
        "source_id": column, "age_variable": "age", "evidence_refs": [DATA_EVIDENCE],
        "explanation": "Invented: code takes the youngest age with an answer."}
    return proposal


def without_age(columns):
    """The columns without age: the run gives the approved age apart."""
    return {name: values for name, values in columns.items() if name != "age"}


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
    def attempt_with_minimum(self, proposal, *, age=True, name="a-1"):
        columns = rows()

        def add(display):
            return {**display, "data_minimum": executor.data_minimum(
                proposal, columns, columns["age"] if age else None)}

        return self.attempt(proposal, columns, display=add, name=name)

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
        # This is the card of the model attempt alone. Since 2026-10-05 the
        # run takes the value from the data before this card shows, when
        # age is approved (FromTheDataRunTests). The assertions do not
        # change.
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

    def test_an_unresolved_card_says_that_code_cannot_take_the_value(self):
        # Added (2026-10-05, the minimum ages from the data). With no column
        # or with no approved age, the run keeps the unresolved card of the
        # model, and the line says why code cannot take the value.
        nothing = no_stated_age("minlaborage")
        nothing.update(sources=[], questions=[], bindings=[])
        text = " ".join("\n".join(self.card(self.attempt_with_minimum(nothing))).split())
        self.assertIn("data minimum: no column of the first question of the labour "
                      "module is named, so code cannot take the youngest age with an "
                      "answer", text)
        self.assertIn("Unresolved: approval is unavailable", text)
        root = self.attempt_with_minimum(
            with_missing_code(no_stated_age("ed_mod_age")), age=False)
        text = " ".join("\n".join(self.card(root)).split())
        self.assertIn("data minimum: age is not approved, so code cannot take the "
                      "youngest age with an answer to s1 (S1)", text)
        # The other direction: a card with a stated age keeps "show"
        # (test_no_column_says_so and test_no_approved_age_says_so).
        resolved = " ".join("\n".join(self.card(self.attempt_with_minimum(
            fixed_age("minlaborage", 15), age=False, name="a-2"))).split())
        self.assertIn("so code cannot show the youngest age", resolved)
        self.assertNotIn("cannot take", resolved)

    def attempt_from_data(self, proposal, before, age, *, name="a-1"):
        """One checked attempt of the operation data_minimum, as the run
        writes it: the origin code_built with a basis, the approved age as
        an approved column, and the data minimum of the card."""
        variable = proposal["variable"]
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix()),
            "origin": "code_built",
            "basis": "the questionnaire states no minimum age, so code took the "
                     "youngest approved age with an answer to s1 (S1)"})
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-05T12:00:00+00:00"})
        rows_count = len(age)
        before = {**before, "hhid": list(range(rows_count)), "pid": [1] * rows_count}
        types = {**rf.TYPES, "hhid": "numeric", "pid": "numeric"}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=types,
            categorical_profiles=profile_columns(), approved_columns={"age": age})
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"], expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable), approved_dependencies={},
            questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": rows_count},
                "approved_columns": ["age"]},
            executor=runtime_executor, column_types=types)
        shown = {**runtime_executor.last_execution.display,
                 "data_minimum": executor.data_minimum(proposal, before, age)}
        review.persist_checked_attempt(root, checked, execution_display=shown)
        self.checked = checked
        return root

    def test_the_card_of_a_value_from_the_data(self):
        # Added (2026-10-05, the minimum ages from the data). Owner,
        # 2026-10-05: "Use the data minimum". The card says "from the data",
        # shows the three youngest ages with their people, and [a] can
        # approve it (Ready for your decision).
        columns = rows()
        root = self.attempt_from_data(from_data(missing=[9], bound=True),
                                      without_age(columns), columns["age"])
        text = "\n".join(self.card(root))
        flat = " ".join(text.split())
        self.assertIn("computed by code", text)
        self.assertIn("from the data: every row gets the youngest approved age with "
                      "an answer to s1", flat)
        self.assertIn("youngest age with an answer to s1 (S1): 6", text)
        self.assertIn("three youngest ages: 6 (2 people), 7 (1 person), 9 (1 person)",
                      text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the questionnaire states no minimum age, so code took "
                      "the youngest approved age with an answer to s1 (S1)", flat)
        self.assertNotIn("differs", text)
        self.assertNotIn("Unresolved", text)
        self.assertIn("Ready for your decision", text)
        result = json.loads((root / "result.json").read_text())
        self.assertEqual("counted", result["diagnostics"]["data_minimum"]["status"])

    def test_s_on_the_card_from_the_data_opens_the_conversation(self):
        # Added (2026-10-05, the minimum ages from the data). The person can
        # give a documented age, which wins. Another card from code keeps no
        # [s] (test_card_conversation.py,
        # test_a_card_built_by_code_never_calls_the_callback).
        columns = rows()
        root = self.attempt_from_data(from_data(missing=[9]), without_age(columns),
                                      columns["age"])
        calls = []

        def converse(card):
            calls.append(card)
            return True

        screen, lines = self.screen("s")
        decision = review.review_attempt(root, screen=screen, converse=converse)
        self.assertEqual(("revised", [root]), (decision.decision, calls))
        self.assertIn("[s] spawn agent (billable)", " ".join(lines))
        # The other direction: with no conversation, [s] says that no agent
        # can be spawned, as on every card from code.
        screen, lines = self.screen("s", "k")
        decision = review.review_attempt(root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertIn(review.CODE_BUILT_NO_SPAWN, " ".join(lines))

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
                # CHANGED (2026-10-05, the minimum ages from the data): the
                # statement said "The data minimum is a cross-check, never
                # the value", and this test asserted "never the value".
                # Owner, 2026-10-05: "Use the data minimum". The statement
                # now says that code sets the value when no document states
                # the age, and that a documented age wins.
                statement = held["data_minimum"]["statement"]
                self.assertIn(f"code sets {variable} on every row to the youngest "
                              "approved age with an answer in that column", statement)
                self.assertIn("Do not write that value yourself.", statement)
                self.assertIn("A documented age wins", statement)
                self.assertNotIn("never the value", statement)
                self.assertIn("Code then takes the value from the data",
                              held["look_once"]["statement"])
                for name in ("look_once", "data_minimum"):
                    self.assertEqual("User decision", held[name]["source_heading"])
        self.assertIn("the school attendance question",
                      self.requirements("ed_mod_age")["data_minimum"]["statement"])
        self.assertIn("the first question of the labour module",
                      self.requirements("minlaborage")["data_minimum"]["statement"])
        # Added (2026-10-05, the minimum ages from the data): ed_mod_age never
        # takes the attainment question, and the rule of attendance no longer
        # forbids the youngest respondent that code takes.
        self.assertIn("Never use the educational attainment question.",
                      self.requirements("ed_mod_age")["data_minimum"]["statement"])
        attendance = self.requirements("ed_mod_age")["attendance_age"]["statement"]
        self.assertIn("Do not use the educational attainment question", attendance)
        self.assertIn("the data_minimum rule says when code does", attendance)
        for variable in ("minlaborage", "ed_mod_age"):
            contract = json.loads((catalog.ROOT / "contract schema"
                                   / f"contract_{variable}.json").read_text())
            # rc5 added shared arithmetic to every active numeric output;
            # the minimum-age operation remains available alongside it.
            self.assertEqual(["data_minimum", "arithmetic"],
                             contract["x-gld"]["operations"])
        # The other direction: no other contract holds the rules.
        self.assertNotIn("look_once", self.requirements("school"))
        self.assertNotIn("data_minimum", self.requirements("icls_v"))

    def test_the_fill_prompt_states_the_rules(self):
        text = " ".join(section_session.FILL_PROMPT.read_text(
            encoding="utf-8").split())
        self.assertIn("minlaborage and ed_mod_age: look for the minimum age once. Use "
                      "the find's shortlist and at most one search.", text)
        self.assertIn(f'the limitation issue "{NO_AGE}", and read no more', text)
        # CHANGED (2026-10-05, the minimum ages from the data): this test
        # asserted "Never take the value from the data." Owner, 2026-10-05:
        # "Use the data minimum". Code now sets the value, and the agent
        # never writes it.
        self.assertIn("Code then sets the value to the youngest approved age with "
                      'an answer in that column, and the card says "from the data". '
                      "Do not write that value yourself.", text)
        self.assertIn("(never the educational attainment question)", text)
        self.assertIn("A documented age wins", text)
        self.assertNotIn("Never take the value from the data.", text)

    def test_the_find_prompt_says_that_code_sets_the_value(self):
        """Added (2026-10-07, later list): the LS passage of the find
        prompt said that code "shows" the youngest age on the card. Since
        024e274, code sets the value when no document states the age, as
        the fill prompt says. Only an LS find gets the passage."""
        text = (HERE.parent / "prompts" / "section-find.md").read_text(
            encoding="utf-8")
        ls = " ".join(section_session.prompt_for_section(text, "LS").split())
        geo = " ".join(section_session.prompt_for_section(text, "GEO").split())
        rule = ("When no document states the age, code sets minlaborage to the "
                "youngest approved age with an answer in that column, and the "
                'card says "from the data".')
        self.assertIn(rule, ls)
        self.assertNotIn("Code shows on the card", ls)
        self.assertNotIn(rule, geo)
        self.assertNotIn("minlaborage with no listed document", geo)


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


# ---------------------------------------------------------------------------
# the minimum ages from the data (2026-10-05)
# ---------------------------------------------------------------------------

class DataMinimumOperationTests(unittest.TestCase):
    """The operation data_minimum in Python (Added 2026-10-05). Owner,
    2026-10-05: "we just look at the minimum value where the education or
    labor questona are non missing"."""

    def run_minimum(self, proposal, columns, age):
        execution = executor.execute_variable(
            proposal, columns, approved_columns={"age": age},
            column_types={name: ("string" if any(isinstance(value, str)
                                                 for value in values) else "numeric")
                          for name, values in columns.items()})
        return execution.result.after[proposal["variable"]]

    def test_every_row_gets_the_youngest_age_with_an_answer(self):
        columns = rows()
        values = self.run_minimum(from_data(missing=[9]), without_age(columns),
                                  columns["age"])
        # s1 has the declared missing code 9 at age 2 and a blank at age 3.
        self.assertEqual([6] * 8, values)
        # The other direction: with no declared code, age 2 has an answer.
        values = self.run_minimum(from_data(), without_age(columns), columns["age"])
        self.assertEqual([2] * 8, values)

    def test_ed_mod_age_takes_the_named_attendance_column(self):
        # The attainment column e3 has answers from age 2. The proposal names
        # the attendance column s1, so the value is 6.
        columns = rows()
        proposal = from_data(missing=[9])
        proposal["sources"].append(source("e3"))
        self.assertEqual([6] * 8, self.run_minimum(proposal, without_age(columns),
                                                    columns["age"]))
        # The other direction: the attainment column alone gives 2.
        self.assertEqual([2] * 8, self.run_minimum(from_data(column="e3"),
                                                    without_age(columns),
                                                    columns["age"]))

    def test_a_text_of_spaces_and_a_declared_text_code_are_no_answer(self):
        columns = {"t1": ["X", "  ", "", "yes", "no", "yes"]}
        age = [3.0, 4.0, 5.0, 7.0, 8.0, rf.NAN]
        values = self.run_minimum(from_data("minlaborage", "t1", missing=["X"]),
                                  columns, age)
        self.assertEqual([7] * 6, values)
        # The other direction: without the declared code, age 3 answered.
        self.assertEqual([3] * 6, self.run_minimum(from_data("minlaborage", "t1"),
                                                    columns, age))

    def test_the_card_and_the_value_agree(self):
        columns = rows()
        proposal = from_data(missing=[9])
        found = executor.data_minimum(proposal, without_age(columns), columns["age"])
        values = self.run_minimum(proposal, without_age(columns), columns["age"])
        self.assertEqual(found["youngest"][0]["age"], values[0])

    def test_no_answer_and_no_approved_age_stop_the_execution(self):
        columns = {"s1": [rf.NAN, 9.0, rf.NAN]}
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "Nobody has an answer to s1"):
            self.run_minimum(from_data(missing=[9]), columns, [6.0, 7.0, 8.0])
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "The approved age column is unavailable"):
            executor.execute_variable(from_data(), {"s1": [1.0, 2.0, 1.0]},
                                      column_types={"s1": "numeric"})

    def test_the_operation_reads_the_approved_age(self):
        # A skipped age gives "waits for age", and the result pins age.
        self.assertEqual(["age"], approved_columns.code_inputs("ed_mod_age",
                                                               from_data()))
        # The other direction: a documented age reads no approved column, so
        # it never waits for age.
        self.assertEqual([], approved_columns.code_inputs(
            "ed_mod_age", fixed_age("ed_mod_age", 6)))
        self.assertEqual(("age",), catalog.operation_reads(from_data()))

    def test_only_code_writes_the_operation(self):
        operation = catalog.OPERATIONS["data_minimum"]
        self.assertEqual(("fixed_value_or_metadata", ("minlaborage", "ed_mod_age"),
                          True),
                         (operation.strategy, operation.variables, operation.code_only))
        self.assertNotIn("data_minimum", section_session.EXECUTABLE_OPERATIONS)
        full = output_schema("minlaborage")["properties"]["construction"]["oneOf"]
        shown = section_session.model_schema(output_schema("minlaborage"))[
            "properties"]["construction"]["oneOf"]
        self.assertTrue(any(item.get("x-code-only") for item in full))
        self.assertFalse(any(item.get("x-code-only") for item in shown))
        # A model proposal with the operation gets the unresolved card.
        with tempfile.TemporaryDirectory() as folder:
            attempt = Path(folder)
            write_json(attempt / "proposal.json", from_data())
            write_json(attempt / "task.json", {"variable": "ed_mod_age"})
            self.assertEqual("the operation data_minimum is built by code only",
                             section_run._cannot_run(attempt)[2])
            write_json(attempt / "task.json", {"variable": "ed_mod_age",
                                               "origin": "code_built"})
            self.assertIsNone(section_run._cannot_run(attempt))


def unresolved_minimum(variable, columns, *, missing=None):
    """The unresolved proposal of an agent whose questionnaire states no
    minimum age. It names its columns in order; ``missing`` gives the
    declared missing codes of a column."""
    proposal = base(variable)
    proposal["sources"] = [{"id": name, "kind": "raw_answer",
                            "missing_codes": list((missing or {}).get(name, []))}
                           for name in columns]
    proposal["questions"] = []
    proposal["bindings"] = []
    proposal.update(status="unresolved", construction=None, domain=None,
                    limitations=[{"affected_refs": [], "issue": NO_AGE,
                                  "needed_evidence": "A printed age filter."}])
    return proposal


class FromTheDataCase(run_fixtures.RunCase):
    """The run fixture with invented extra columns."""

    EXTRA = {}
    LABELS = {}
    VALUE_LABELS = {}

    def setUp(self):
        self.case = run_fixtures.payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                           **self.EXTRA},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement", **self.LABELS},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"},
                                **self.VALUE_LABELS})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / run_fixtures.payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")

    def current(self, variable):
        pointer_file = self.work / "variables" / variable / "current.json"
        return self.work / json.loads(pointer_file.read_text())["attempt_ref"]

    def code_attempts(self, variable):
        folder = self.work / "variables" / variable / "attempts"
        return [item.name for item in folder.iterdir() if "-code-built-" in item.name]

    def run_section(self, section, script, *answers):
        ask, lines, held = self.answers(*answers)
        code = section_run.run(self.survey, section=section, say=lines.append,
                               ask=ask, runner_factory=script.factory)
        return code, "\n".join(lines), held

    @staticmethod
    def card(text, title, variable):
        start = text.index(title)
        return text[start:text.index(f"{variable} >", start)]


class FromTheDataRunTests(FromTheDataCase):
    """minlaborage in the LS run (Added 2026-10-05). The invented ages are 12,
    15, 30 and 48. q_work (worked for pay last week) has the declared
    missing code 1 here, so the people with an answer are aged 15 and 48.
    The questionnaire of the fixture states no minimum age."""

    EXTRA = {"age": [12, 15, 30, 48]}
    TITLE = "Labour (LS) 1/3 - minlaborage"

    def script(self, proposal):
        script = run_fixtures.RunScript()
        script.proposals["minlaborage"] = lambda _opening: copy.deepcopy(proposal)
        return script

    def test_no_stated_age_gives_the_data_minimum_as_the_value(self):
        run_fixtures.approve_age(self)
        script = self.script(unresolved_minimum("minlaborage", ["q_work"],
                                                missing={"q_work": [1]}))
        code, text, held = self.run_section("LS", script, "a", "a", "k")
        self.assertEqual((0, []), (code, held), text)
        card = self.card(text, self.TITLE, "minlaborage")
        flat = " ".join(card.split())
        self.assertIn("computed by code", card)
        self.assertIn("from the data: every row gets the youngest approved age with "
                      "an answer to q_work", flat)
        self.assertIn("youngest age with an answer to q_work: 15", card)
        self.assertIn("three youngest ages: 15 (1 person), 48 (1 person)", card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the questionnaire states no minimum age, so code took "
                      "the youngest approved age with an answer to q_work", flat)
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip", card)
        self.assertNotIn("Unresolved", card)
        self.assertNotIn("differs", card)
        # One read and one fill: code took the value with no model call.
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        attempt = self.current("minlaborage")
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual("code_built", task["origin"])
        model = json.loads((attempt.parent / task["model_attempt"]
                            / "proposal.json").read_text())
        self.assertEqual("unresolved", model["status"])
        self.assertEqual("approved", review.outcome(attempt))
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual(("data_minimum", "q_work"),
                         (proposal["construction"]["operation"],
                          proposal["construction"]["source_id"]))
        block = (attempt / review.RENDERED_BLOCK).read_text()
        self.assertIn("quietly summarize age if", block)
        result = json.loads((attempt / review.RESULT_RECORD).read_text())
        self.assertEqual(["age"], sorted(result["approved_inputs"]))
        # The labor-age rule reads the approved value 15: the person aged 12
        # has no labor status.
        self.assertIn("labor-age rule missing when approved age < minlaborage or "
                      "blank: 1 person", text)

    def test_a_documented_age_wins(self):
        # The other direction: a stated age is the value, and the data
        # minimum is a cross-check with its flag.
        run_fixtures.approve_age(self)
        proposal = run_fixtures.fixed_value("minlaborage", 20)
        proposal["sources"] = [{"id": "q_work", "kind": "raw_answer",
                                "missing_codes": [1]}]
        code, text, held = self.run_section("LS", self.script(proposal), "a", "a", "k")
        self.assertEqual((0, []), (code, held), text)
        card = self.card(text, self.TITLE, "minlaborage")
        self.assertIn("every row in scope gets 20", card)
        self.assertIn("The proposed minlaborage 20 differs from the data minimum 15",
                      " ".join(card.split()))
        self.assertNotIn("from the data:", card)
        self.assertNotIn("computed by code", card)
        self.assertEqual([], self.code_attempts("minlaborage"))
        attempt = self.current("minlaborage")
        self.assertNotIn("origin", json.loads((attempt / "task.json").read_text()))
        self.assertEqual("approved", review.outcome(attempt))
        # The labor-age rule reads 20: the people aged 12 and 15.
        self.assertIn("labor-age rule missing when approved age < minlaborage or "
                      "blank: 2 people", text)

    def test_no_approved_age_gives_an_unresolved_card_that_says_why(self):
        script = self.script(unresolved_minimum("minlaborage", ["q_work"],
                                                missing={"q_work": [1]}))
        code, text, _held = self.run_section("LS", script)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        card = self.card(text, self.TITLE, "minlaborage")
        self.assertIn("LOGIC      " + NO_AGE, card)
        self.assertIn("data minimum: age is not approved, so code cannot take the "
                      "youngest age with an answer to q_work", " ".join(card.split()))
        self.assertIn("Unresolved: approval is unavailable", card)
        self.assertEqual([], self.code_attempts("minlaborage"))
        # The saved proposal with no decision gets its value from the data
        # in the next run, once age is approved. No fill runs again. The run
        # stops at the next card (the lstatus card that waits for age, which
        # this change does not touch).
        run_fixtures.approve_age(self)
        again = run_fixtures.RunScript()
        code, text, held = self.run_section("LS", again, "a")
        self.assertEqual((section_run.REVIEW_PENDING, []), (code, held), text)
        self.assertEqual([], again.kinds())
        self.assertIn("youngest age with an answer to q_work: 15",
                      self.card(text, self.TITLE, "minlaborage"))
        self.assertEqual(1, len(self.code_attempts("minlaborage")))
        self.assertEqual("approved", review.outcome(self.current("minlaborage")))

    def test_no_column_named_gives_an_unresolved_card_that_says_why(self):
        # CHANGED (2026-10-08, the data-minimum candidates): this test
        # asserted the unresolved card "no column of the first question of
        # the labour module is named, so code cannot take the youngest age
        # with an answer", and no code attempt. Owner, 2026-10-08: "it needs
        # to identfiy out of all the candidates it addressed during the
        # fill, it will check the minimum age, it should just present that",
        # and "Yes, both" (minlaborage too). The lstatus proposal of the
        # fixture names q_work, with no declared missing code, so code now
        # takes 12 from it. The direction with no candidate at all is
        # test_minimum_age_candidates.py,
        # test_no_candidate_keeps_the_card_unresolved_and_says_why.
        run_fixtures.approve_age(self)
        script = self.script(unresolved_minimum("minlaborage", []))
        code, text, _held = self.run_section("LS", script, "k", "k", "k", "k")
        card = self.card(text, self.TITLE, "minlaborage")
        flat = " ".join(card.split())
        self.assertIn("youngest age with an answer to q_work (from the lstatus "
                      "proposal): 12", flat)
        self.assertIn("a column from the lstatus proposal", flat)
        self.assertNotIn("Unresolved: approval is unavailable", card)
        self.assertEqual(1, len(self.code_attempts("minlaborage")))


class EducationRunTests(FromTheDataCase):
    """ed_mod_age in the EDU run (Added 2026-10-05). The invented ages are 4,
    6, 9 and 40. s1 (attending school now) has the declared missing code 9
    at age 4, so the people with an answer are aged 6, 9 and 40. e3 (the
    highest level attained) has an answer at every age."""

    EXTRA = {"age": [4, 6, 9, 40], "s1": [9, 1, 2, 1], "e3": [1, 1, 2, 3]}
    LABELS = {"s1": "Attending school now", "e3": "Highest level attained"}
    VALUE_LABELS = {"s1": {1: "Yes", 2: "No", 9: "Don't know"}}
    TITLE = "Education (EDU) 1/"

    def run_education(self, proposal):
        run_fixtures.approve_age(self)
        script = run_fixtures.RunScript()
        script.find_columns = {"age": ["age"], "ed_mod_age": ["s1", "e3"]}
        script.proposals["ed_mod_age"] = lambda _opening: copy.deepcopy(proposal)
        code, text, _held = self.run_section("EDU", script, "a", *["k"] * 8)
        self.assertEqual(0, code, text)
        return text

    def test_ed_mod_age_comes_from_the_attendance_question(self):
        text = self.run_education(unresolved_minimum(
            "ed_mod_age", ["s1", "e3"], missing={"s1": [9]}))
        card = self.card(text, self.TITLE, "ed_mod_age")
        self.assertIn("from the data: every row gets the youngest approved age with "
                      "an answer to s1", " ".join(card.split()))
        self.assertIn("youngest age with an answer to s1: 6", card)
        self.assertIn("three youngest ages: 6 (1 person), 9 (1 person), 40 (1 person)",
                      card)
        attempt = self.current("ed_mod_age")
        self.assertEqual("approved", review.outcome(attempt))
        result = json.loads((attempt / review.RESULT_RECORD).read_text())
        self.assertEqual(6, result["diagnostics"]["data_minimum"]["youngest"][0]["age"])
        block = (attempt / review.RENDERED_BLOCK).read_text()
        self.assertIn("capture confirm string variable s1", block)
        self.assertNotIn("e3", block)

    def test_the_other_direction_the_attainment_column_gives_another_value(self):
        # The agent names the column. Named first, the attainment column
        # gives 4. So the contract and the prompt hold the rule "never the
        # educational attainment question" (LookOnceTests).
        text = self.run_education(unresolved_minimum("ed_mod_age", ["e3", "s1"],
                                                     missing={"s1": [9]}))
        card = self.card(text, self.TITLE, "ed_mod_age")
        self.assertIn("youngest age with an answer to e3: 4", card)


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class DataMinimumStataTests(unittest.TestCase):
    """Python and Stata give the same minimum age, and the education
    universe of the do-file reads the approved value (Added 2026-10-05)."""

    def test_python_and_stata_give_the_same_value(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415

        text, _counted = parity.case_text(parity.MINIMUM_CASES)
        text.append(f'display "{parity.PASSED}"')
        output = parity.run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{parity.PASSED}\n", output, output[-6000:])

    def test_a_python_value_that_differs_fails_in_stata(self):
        import test_construction_stata_parity as parity  # noqa: PLC0415

        for case in parity.MINIMUM_CASES:
            with self.subTest(case=case[0]):
                text, _counted = parity.case_text([case], wrong=True)
                text.append(f'display "{parity.PASSED}"')
                output = parity.run_stata("\n".join(text) + "\n")
                self.assertNotIn(f"\n{parity.PASSED}\n", output)
                self.assertIn("assertion is false", output)

    def test_the_education_universe_uses_the_approved_value(self):
        # The ed_mod_age block, then the correction lines of the template
        # ("Correction min age"): an education variable is cleared below the
        # approved ed_mod_age. From the data the value is 6, so the person
        # aged 4 loses school. With a documented 4, nobody does.
        import test_construction_stata_parity as parity  # noqa: PLC0415
        from test_template_adapter import render  # noqa: PLC0415

        template = (Path(template_adapter.__file__).parent / "templates"
                    / "GLD_Harmonization_Template.do").read_text(encoding="utf-8")
        start = template.index("*<_% Correction min age_>")
        end = template.index("*</_% Correction min age_>")
        correction = template[start:end].splitlines()
        columns = {"s1": [9.0, 1.0, 2.0, 1.0], "school": [1.0, 1.0, 0.0, 0.0]}
        age = [4.0, 6.0, 9.0, 40.0]
        documented = fixed_age("ed_mod_age", 4, sources=("s1",))
        for proposal, school in ((from_data(missing=[9]), [None, 1, 0, 0]),
                                 (documented, [1, 1, 0, 0])):
            with self.subTest(construction=proposal["construction"].get("operation")
                              or "documented"):
                values = executor.execute_variable(
                    proposal, {"s1": columns["s1"]}, approved_columns={"age": age},
                    column_types={"s1": "numeric"}).result.after["ed_mod_age"]
                block = render(proposal, column_types={"s1": "numeric"},
                               available_columns={"s1"})
                text = ["clear all", "set more off",
                        *parity.setup_lines({**columns, "age": age},
                                            {"s1": "numeric", "school": "numeric",
                                             "age": "numeric"}),
                        block.rstrip("\n"),
                        "gen byte literacy = .", "gen byte educy = .",
                        "gen byte educat7 = .", "gen byte educat5 = .",
                        "gen byte educat4 = .", 'gen educat_orig = ""',
                        "gen educat_isced = .",
                        *correction,
                        *parity.assertion_lines("ed_mod_age", values),
                        *parity.assertion_lines("school", school),
                        f'display "{parity.PASSED}"']
                output = parity.run_stata("\n".join(text) + "\n")
                self.assertIn(f"\n{parity.PASSED}\n", output, output[-6000:])

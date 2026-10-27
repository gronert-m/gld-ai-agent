"""[s] answers data questions with the data tools (2026-10-04).

On the minlaborage card the owner asked "what is the minimum value of age
who responded to s4aq1". The agent answered that the card does not report
it. The owner: "NO i am just asking, i want you to summarize the data".
card-conversation.md now says that a question about the data is answered
with the data tools (summarize_by, cross_tabulate_columns, make_variable,
read_column_profiles), that the agent never answers "the card does not
report it" when a tool can compute it, that a question keeps the proposal,
and that the agent names a missing tool in one line.

The [s] conversation also offers make_variable. Owner, 2026-10-04: "also,
it should be able to create a temporary variable, say i asked the agent to
crate an age variable by 0 - 14, 15 - 19 and 20 and above, but it cannot do
that". The variable lives in the memory of one conversation.

A scripted stand-in answers for the model. The tests check what the code
decides: the prompt, the tools of the message, the tool answers, the
screen, the request log and the attempts. Every column, code and value in
here is invented. No model call and no network call happen.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

import pandas as pd

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import test_section_run as run_tests  # noqa: E402

MAKE = section_session.MAKE_TOOL
CROSSTAB = section_session.CROSSTAB_TOOL
SUMMARY = section_session.SUMMARY_TOOL
NAN = float("nan")
# The owner's message on the minlaborage card, word for word.
OWNER_QUESTION = "what is the minimum value of age who responded to s4aq1"
DATA_TOOLS = {SUMMARY, CROSSTAB, MAKE, "read_column_profiles"}

# The invented labor survey of 30 people. s4aq1 is answered Yes by 12
# people aged 15 to 63 and No by 10 people aged 17 to 70. 8 children aged 3
# to 14 have no answer. Some ages repeat, as in a survey, so the profiler
# does not take age for an identifier.
YES_AGES = [15, 15, 18, 22, 22, 30, 30, 41, 45, 45, 57, 63]
NO_AGES = [17, 17, 19, 24, 24, 33, 39, 39, 52, 70]
CHILD_AGES = [3, 5, 5, 8, 9, 9, 12, 14]


def labor_frame(*, duplicate_key: bool = False) -> pd.DataFrame:
    """The 30 rows of the invented survey, in place of the 4 rows of the
    payload fixture. The columns of the fixture keep their kinds."""
    del duplicate_key
    return pd.DataFrame({
        "hhid": [float(1 + index // 2) for index in range(30)],
        "pid": [float(1 + index % 2) for index in range(30)],
        "respondent_name": ["Alice", "Bob"] * 15,
        "digit_code": ["01", "02"] * 15,
        "q_work": [1.0, 2.0] * 15,
        "age": [float(age) for age in [*YES_AGES, *NO_AGES, *CHILD_AGES]],
        "weight": [1.0] * 30,
        "s4aq1": [1.0] * 12 + [2.0] * 10 + [NAN] * 8,
    })


class _RecordingScript(rf.RunScript):
    """The run script that also keeps the tools, the system prompt and the
    session of each runner."""

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        runner = super().factory(_provider, system, tools, dispatch,
                                 observer=observer)
        runner.record["tools"] = tools
        runner.record["system"] = system
        runner.record["session"] = getattr(dispatch, "__self__", None)
        return runner


class TheMinlaborageQuestionTests(unittest.TestCase):
    """The owner's exact message on the minlaborage card of LS."""

    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        with mock.patch.object(payload_fixtures.PayloadBuilderTests, "frame",
                               lambda _self, **options: labor_frame(**options)):
            self.case.plant(
                extra_columns={"Region": [1, 2, 3] * 10,
                               "Urban_Rural": [1, 2] * 15},
                extra_labels={"Region": "Region of residence",
                              "Urban_Rural": "Type of settlement",
                              "s4aq1": "Did you do any work last week?"},
                extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                    "Urban_Rural": {1: "Urban", 2: "Rural"},
                                    "s4aq1": {1: "Yes", 2: "No"}})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")
        rf.approve_age(self)

    def answers(self, *answers):
        return rf.RunCase.answers(self, *answers)

    def test_the_question_gets_a_summary_of_the_data_and_keeps_the_proposal(self):
        script = _RecordingScript()
        script.talk_with = lambda opening, first: [
            (SUMMARY, {"column": "age", "by": "s4aq1"})]
        script.talk_reply = ("The youngest person who answered s4aq1 is 15 "
                             "(Yes). The youngest who answered No is 17.")
        ask, lines, held = self.answers("s", OWNER_QUESTION, "", "a", "a", "a")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        talk = next(item for item in script.sessions
                    if item.get("kind") == "card_conversation_task")
        self.assertEqual(OWNER_QUESTION, talk["opening"]["person_message"])
        # CHANGED (2026-10-07, small [s] context): the question opens
        # question mode, whose first message names the variable in the card
        # facts and holds no tasks. The assertion read the variable of the
        # tasks (["minlaborage"]). Owner, 2026-10-06: "yes, we need to fix
        # that [s] code".
        # CHANGED (2026-10-27, the card agent): one session with the full
        # context, so the opening has no mode and holds the tasks. The test
        # asserted the mode "question" and no tasks. Owner, 2026-10-26: "Yes
        # please" (one session).
        self.assertNotIn("mode", talk["opening"])
        self.assertEqual("minlaborage", talk["opening"]["card"]["variable"])
        self.assertEqual(["minlaborage"], [task["variable"] for task
                                           in talk["opening"]["tasks"]["variables"]])
        # The prompt holds the rule of a data question.
        system = " ".join(talk["system"].split())
        for rule in (
            "A question about the data asks for a number of the data, for "
            "example \"what is the minimum value of age who responded to "
            "s4aq1\".",
            # CHANGED (2026-10-27, the card agent): the one session revises
            # a proposal that its findings show is wrong, so the rule reads
            # so. It was "A question is not a change request: keep the
            # proposal as it is."
            "A question alone asks for no change: answer it, and keep the "
            "proposal unless your findings show that it is wrong.",
            "Never answer that the card does not report a number when a tool "
            "can compute it.",
            "use age as the column and s4aq1 as `by`, and give the minimum of "
            "each group that answered.",
            "When no tool can answer a question about the data, say in one "
            "line which tool is missing.",
        ):
            self.assertIn(rule, system)
        # The message offers the data tools. CHANGED (2026-10-08, no word
        # triggers): it offers the document tools too, and the agent that
        # summarizes the data reads none (the request log row below holds
        # summarize_by only). The test asserted that the message offered no
        # document tool.
        offered = {tool["name"] for tool in talk["tools"]}
        self.assertLessEqual(DATA_TOOLS, offered)
        self.assertTrue(offered & set(card_conversation.DOCUMENT_TOOLS))
        # The answer: the minimum age of each group that answered.
        answer = talk["replies"][0]
        self.assertEqual(("age", "s4aq1"), (answer["column"], answer["by"]))
        groups = {group["label"]: group for group in answer["groups"]}
        self.assertEqual((12, 15, 63), (groups["Yes"]["rows"],
                                        groups["Yes"]["min"],
                                        groups["Yes"]["max"]))
        self.assertEqual((10, 17, 70), (groups["No"]["rows"],
                                        groups["No"]["min"],
                                        groups["No"]["max"]))
        # The 8 children have no answer. Their group gets its statistics
        # too, because the owner removed the 10-person rule on 2026-10-04
        # ("yes remove that binding"). The line of all rows keeps its
        # minimum, the youngest child (3).
        self.assertEqual((8, 0, 3, 14), tuple(groups["missing"][key] for key in
                                              ("rows", "missing", "min", "max")))
        self.assertEqual((30, 3, 70), (answer["all_rows"]["rows"],
                                       answer["all_rows"]["min"],
                                       answer["all_rows"]["max"]))
        self.assertIn("  │ The youngest person who answered s4aq1 is 15 "
                      "(Yes). The youngest who answered No is 17.", lines)
        # A question is not a change: no revised proposal, and the request
        # log row names the tool only.
        self.assertNotIn("Revised minlaborage proposal received", text)
        attempts = sorted((self.work / "variables" / "minlaborage"
                           / "attempts").iterdir())
        self.assertEqual(1, len(attempts))
        rows = [json.loads(line) for path in
                sorted((self.work / "request-log").glob("*.jsonl"))
                for line in path.read_text().splitlines()]
        talk_rows = [row for row in rows if row["agent"] == "card-conversation"]
        self.assertEqual([[SUMMARY]], [row["tool_calls"] for row in talk_rows])
        self.assertNotIn(OWNER_QUESTION, json.dumps(rows))

    def test_the_document_tool_refusal_is_gone(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_document_tool_refusal_names_the_data_tools. It asserted that
        # the refusal NOT_ASKED named the data tools. The refusal is gone,
        # because every message offers the document tools. The prompt names
        # the data tools (the test above).
        self.assertFalse(hasattr(card_conversation, "NOT_ASKED"))


class TheGeoConversationTests(unittest.TestCase):
    """[s] on the GEO cards of the planted survey (4 rows).

    The profiler takes the 4 distinct ages of this survey for an
    identifier, so make_variable refuses age here, and the tests group the
    invented weights 1.25, 1.5, 0.75 and 2.0."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def script(self, turns):
        script = run_tests.Script()
        recorded = []

        def factory(_provider, system, tools, dispatch, *, observer=None):
            runner = run_tests.ScriptedRunner(script, dispatch, observer)
            runner.record.update(tools=tools, system=system,
                                 session=getattr(dispatch, "__self__", None))
            recorded.append(runner.record)
            return runner

        script.factory = factory
        script.talk_with = lambda opening, first: turns.pop(0)
        script.talk_reply = "Done with the groups."
        return script

    def test_s_makes_the_variable_and_a_new_conversation_has_none(self):
        turns = [
            [(MAKE, {"name": "agegroup", "from": "age", "bands": [15, 20]}),
             (MAKE, {"name": "weightgroup", "from": "weight", "bands": [1, 1.5]}),
             (CROSSTAB, {"columns": ["tmp_weightgroup", "q_work"]})],
            [(CROSSTAB, {"columns": ["tmp_weightgroup", "q_work"]})],
        ]
        script = self.script(turns)
        code, lines = self.case.front_door(
            script, "yes", "s", "Make weight below 1, 1 to 1.5 and 1.5 and over "
            "by q_work", "", "a", "s", "Cross-tab the weight groups by q_work "
            "again", "", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], turns)
        first, second = [item for item in script.sessions
                         if item.get("kind") == "card_conversation_task"]
        self.assertIn(MAKE, {tool["name"] for tool in first["tools"]})
        self.assertIn("make them with `make_variable`",
                      " ".join(first["system"].split()))
        refused, made, table = first["replies"]
        # The privacy rule stays: an identifier is never a source.
        self.assertEqual({"status": "refused",
                          "reason": "age is refused: it identifies rows."},
                         refused)
        # The weights 0.75, 1.25, 1.5 and 2.0. The minimum 0.75 is 0 or
        # more, so the first band starts at it. The numbers are not whole,
        # so a band is "to below".
        self.assertEqual([("0.75 to below 1", 1), ("1 to below 1.5", 1),
                          ("1.5 and over", 2), ("missing", 0)],
                         [(line["label"], line["rows"])
                          for line in made["categories"]])
        # q_work is 1, 2, 1, 2 for the weights 1.25, 1.5, 0.75 and 2.0.
        self.assertEqual({("0.75 to below 1", "Yes"): 1,
                          ("1 to below 1.5", "Yes"): 1,
                          ("1.5 and over", "No"): 2},
                         {tuple(cell["labels"]): cell["rows"]
                          for cell in table["cells"]})
        # The second [s] is a new conversation: the variable is gone.
        self.assertEqual(
            [{"status": "refused", "reason": "tmp_weightgroup does not exist "
              "in this session. Make it with make_variable first."}],
            second["replies"])
        self.assertIsNot(first["session"], second["session"])
        # No file of the survey holds the variable or its labels.
        harmonized = self.case.survey / payload_fixtures.HARMONIZED
        for path in harmonized.rglob("*"):
            if path.is_file() and path.suffix in {".json", ".jsonl", ".txt",
                                                  ".do", ".md"}:
                with self.subTest(path=path.name):
                    content = path.read_text(encoding="utf-8", errors="replace")
                    self.assertNotIn("tmp_weightgroup", content)
                    self.assertNotIn("1 to below 1.5", content)

    def test_a_cut_message_gives_back_the_variables_before_it(self):
        turns = [[(MAKE, {"name": "weightgroup", "from": "weight", "bands": [1]})]]
        script = self.script(turns)
        code, lines = self.case.front_door(
            script, "yes", "s", "Make weight below 1 and 1 and over", "",
            "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        session = next(item for item in script.sessions
                       if item.get("kind") == "card_conversation_task")["session"]
        self.assertEqual(["tmp_weightgroup"], list(session.crosstab.temporary))
        saved = session._saved_state()
        section_session.make_temporary(
            session.crosstab, {"name": "later", "from": "weight", "bands": [2]})
        self.assertEqual(["tmp_later", "tmp_weightgroup"],
                         sorted(session.crosstab.temporary))
        session._restore(saved)
        self.assertEqual(["tmp_weightgroup"], list(session.crosstab.temporary))


if __name__ == "__main__":
    unittest.main()

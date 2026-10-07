"""The two modes of [s] and the tool definitions with no column list.

Added (2026-10-07, small [s] context). Owner, 2026-10-06, on the idea
"question first, full context only for a change": "yes, we need to fix that
[s] code". On the column lists in the tool definitions: "no thats fine...
we need descriptions".

The tests use the GEO section run of test_section_run.py by module import.
Every message, reply, column and value is invented. A scripted runner
answers each turn, so no model call and no network call happen. Each rule
is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import route_chain  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

TALK = "card_conversation_task"
ASK = card_conversation.TALK_QUESTION
QUESTION = "Which column gives the region, and how many codes does it have?"
NOTE = run_tests.NOTE
# A message with no change word: question mode. The scripted agent finds
# that it asks for a change.
HIDDEN = "Region code 3 is Gamma South in the report, not Gamma."
REPLY = "The column Region gives the region. It has 3 codes."
FULL_KEYS = ["message_type", "agent", "section", "shared_payload", "tasks",
             "runtime", "column_names", "evidence", "card", "person_message"]
QUESTION_KEYS = ["message_type", "agent", "section", "mode", "column_names",
                 "documents", "runtime", "card", "person_message"]
COLUMNS = [column["variable"] for column in geo.geo_columns()]


def column_lists(tools, names):
    """The places of each tool definition whose allowed values (an enum)
    hold a column name of ``names``."""
    found = []

    def walk(value, where):
        if isinstance(value, dict):
            listed = value.get("enum")
            if isinstance(listed, list) and set(map(str, listed)) & set(names):
                found.append(where)
            for key, item in value.items():
                walk(item, f"{where}/{key}")
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{where}/{index}")

    for tool in tools:
        walk(tool, str(tool.get("name")))
    return found


class Runner(run_tests.ScriptedRunner):
    """The GEO runner that also keeps the system text and the names of the
    tools of each turn."""

    def __init__(self, script, system, tools, dispatch, observer):
        super().__init__(script, dispatch, observer)
        self.tools = tools
        self.record["system"] = system
        self.record["tools"] = [dict(tool) for tool in tools]
        self.record["offered"] = []

    def run_turn(self, text, *, retry_text=None):
        self.record["offered"].append([tool["name"] for tool in self.tools])
        return super().run_turn(text, retry_text=retry_text)


class Script(run_tests.Script):
    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return Runner(self, system, tools, dispatch, observer)


class ModeCase(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work

    def run_geo(self, script, *answers):
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = self.case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def talks(self, script):
        return [item for item in script.sessions if item.get("kind") == TALK]

    def run_columns(self):
        """The column names of the assembled dataset of the GEO run."""
        shared = json.loads(Path(self.case.payload().shared_path).read_text())
        return [column["variable"] for column in shared["columns"]]

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())


class TheWordSortingTests(unittest.TestCase):
    def test_a_change_word_opens_change_mode(self):
        for message in (NOTE, "Set subnatid1 to the region labels.",
                        "Build hhid from the invented household column.",
                        "Please recode 1 to 2.", "Can you set code 9 to missing?",
                        "The scope is wrong. Use age 15 and over.",
                        "I think code 4 should be missing.",
                        "Use Q1 for the employed route and keep the rest.",
                        # A look-up or a named source keeps change mode.
                        "Look up the questionnaire and set the codes.",
                        "Recode urban as WDI defines it."):
            with self.subTest(message=message):
                self.assertEqual(card_conversation.CHANGE_MODE,
                                 card_conversation.message_mode(message))

    def test_a_question_a_look_up_and_a_doubt_open_question_mode(self):
        for message in (QUESTION, HIDDEN, "Why does route 1 give employed?",
                        "what is the minimum value of age who responded to s4aq1",
                        "Which column do you use for age?",
                        "What should be the scope?",
                        "make an age variable 0-14, 15-19 and 20 and above",
                        "Please keep a note that Region gives subnatid1.",
                        # A comparison request is a question, also with a
                        # change word.
                        "Compare the urban share with WDI and use it.",
                        "Benchmark it, then set the scope."):
            with self.subTest(message=message):
                self.assertEqual(card_conversation.QUESTION_MODE,
                                 card_conversation.message_mode(message))


class TheQuestionModeTests(ModeCase):
    def test_a_question_opens_question_mode_with_no_schema_and_no_contract(self):
        script = Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = REPLY
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "", "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        opening = talk["opening"]
        self.assertEqual(QUESTION_KEYS, list(opening))
        self.assertEqual("question", opening["mode"])
        self.assertEqual(QUESTION, opening["person_message"])
        self.assertEqual("subnatid1", opening["card"]["variable"])
        self.assertEqual(self.run_columns(), opening["column_names"])
        self.assertIn("Region", opening["column_names"])
        sent = json.dumps(opening)
        for absent in ("output_schemas", "contract", "packing_rule",
                       "knowledge", "executable_strategies"):
            self.assertNotIn(f'"{absent}"', sent)
        for absent in ("evidence", "shared_payload", "tasks"):
            self.assertNotIn(absent, opening)
        # The short prompt, and no fill rule.
        system = talk["system"]
        self.assertIn("You cannot change the proposal.", system)
        self.assertNotIn(section_session.FILL_PROMPT.read_text(
            encoding="utf-8").splitlines()[0], system)
        self.assertIn("`request_change`", system)
        # The data tools and request_change; no submit and no repair tool.
        names = [tool["name"] for tool in talk["tools"]]
        self.assertIn(card_conversation.CHANGE_TOOL, names)
        self.assertIn("read_column_profiles", names)
        self.assertIn(section_session.SUMMARY_TOOL, names)
        self.assertFalse(set(names) & card_conversation.CHANGE_TOOLS)
        self.assertEqual([], column_lists(talk["tools"], self.run_columns()))
        self.assertEqual(1, len(self.attempts("subnatid1")))

    def test_a_change_opens_change_mode_with_the_full_context(self):
        script = Script()
        code, lines, text = self.run_geo(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, text)
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        opening = talks[0]["opening"]
        self.assertEqual(FULL_KEYS, list(opening))
        self.assertIn("output_schemas", opening["tasks"])
        self.assertIsNotNone(opening["tasks"]["variables"][0]["contract"])
        self.assertIn("columns", opening["evidence"])
        self.assertNotIn("mode", opening)
        self.assertNotIn("You cannot change the proposal.", talks[0]["system"])
        names = [tool["name"] for tool in talks[0]["tools"]]
        self.assertTrue(card_conversation.CHANGE_TOOLS <= set(names))
        self.assertNotIn(card_conversation.CHANGE_TOOL, names)
        self.assertEqual([], column_lists(talks[0]["tools"], self.run_columns()))
        self.assertEqual(self.run_columns(), opening["column_names"])
        self.assertIn("Revised subnatid1 proposal received", text)


class TheChangeRequestTests(ModeCase):
    def script(self):
        script = Script()

        def turns(opening, first):
            if first.get("mode") == "question":
                return [(card_conversation.CHANGE_TOOL,
                         {"reason": "code 3 gets the label Gamma South"})]
            return [("submit_variable_proposal",
                     {"variable": "subnatid1",
                      "proposal": geo.subnatid1_recode()})]

        script.talk_with = turns
        return script

    def test_yes_opens_change_mode_with_the_same_message(self):
        script = self.script()
        code, lines, text = self.run_geo(script, "yes", "s", HIDDEN, "yes",
                                         "a", "a")
        self.assertEqual(0, code, text)
        question, change = self.talks(script)
        self.assertEqual("question", question["opening"]["mode"])
        self.assertEqual(1, question["requests"])
        self.assertEqual("noted", question["replies"][0]["status"])
        self.assertIn(card_conversation.CHANGE_LINE, lines)
        token_line = next(line for line in lines
                          if line.startswith("A change sends the full context"))
        self.assertRegex(token_line, r"about [\d,]+ tokens a request")
        self.assertIn(card_conversation.CHANGE_YES + "yes", lines)
        # The change session: the full context and the same message once.
        opening = change["opening"]
        self.assertEqual(FULL_KEYS, list(opening))
        self.assertEqual(HIDDEN, opening["person_message"])
        self.assertNotIn("earlier_messages", opening)
        self.assertIn("Revised subnatid1 proposal received", text)
        task = json.loads((self.case.current("subnatid1") / "task.json").read_text())
        self.assertEqual(HIDDEN, task["human_review_feedback"])
        # The message was asked once: the yes sends it again by itself.
        self.assertEqual(1, sum(line == ASK + HIDDEN for line in lines))

    def test_enter_sends_nothing_and_the_question_comes_again(self):
        script = self.script()
        code, lines, text = self.run_geo(script, "yes", "s", HIDDEN, "", "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        self.assertEqual("question", talks[0]["opening"]["mode"])
        self.assertIn(card_conversation.CHANGE_YES, lines)
        self.assertIn("No request was sent.", text)
        self.assertNotIn("Revised subnatid1 proposal received", text)
        self.assertEqual(1, len(self.attempts("subnatid1")))
        # The talk question came again, and the empty line ended the talk.
        self.assertEqual([ASK + HIDDEN, ASK],
                         [line for line in lines if line.startswith(ASK)])

    def test_a_question_with_no_change_request_asks_no_yes(self):
        script = Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = REPLY
        code, lines, text = self.run_geo(script, "yes", "s", HIDDEN, "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn(card_conversation.CHANGE_LINE, lines)
        self.assertFalse(any(card_conversation.CHANGE_YES in line for line in lines))
        self.assertEqual(1, len(self.talks(script)))

    def test_each_mode_offers_its_own_change_tools(self):
        session = object.__new__(card_conversation.CardConversation)
        submit = "submit_variable_proposal"
        for mode, compare, request, submits in (
                (card_conversation.QUESTION_MODE, False, True, False),
                (card_conversation.QUESTION_MODE, True, False, False),
                (card_conversation.CHANGE_MODE, False, False, True),
                (card_conversation.CHANGE_MODE, True, False, False)):
            with self.subTest(mode=mode, compare=compare):
                session.mode = mode
                session._compare_only = compare
                self.assertEqual(request,
                                 session._offers(card_conversation.CHANGE_TOOL))
                self.assertEqual(submits, session._offers(submit))

    def test_question_mode_refuses_a_submission_and_saves_nothing(self):
        script = Script()
        script.talk_with = lambda opening, first: [
            ("submit_variable_proposal", {"variable": "subnatid1",
                                          "proposal": geo.subnatid1_recode()})]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual({"status": "refused",
                          "reason": card_conversation.QUESTION_ONLY},
                         talk["replies"][0])
        self.assertNotIn("Revised subnatid1 proposal received", text)
        self.assertEqual(1, len(self.attempts("subnatid1")))


class TheSwitchTests(ModeCase):
    def test_a_change_after_a_question_gets_the_earlier_messages_and_variables(self):
        script = Script()

        def turns(opening, first):
            if first.get("mode") == "question":
                return [(section_session.MAKE_TOOL,
                         {"name": "north", "from": "Region",
                          "groups": [{"codes": [1, 2], "label": "north"}]})]
            # The change session can use the temporary variable of the
            # question session.
            return [(section_session.CROSSTAB_TOOL,
                     {"columns": ["tmp_north", "Urban_Rural"]}),
                    ("submit_variable_proposal",
                     {"variable": "subnatid1",
                      "proposal": geo.subnatid1_recode()})]

        script.talk_with = turns
        script.talk_reply = REPLY
        message = "Make a group of the regions 1 and 2."
        code, lines, text = self.run_geo(script, "yes", "s", message, NOTE,
                                         "a", "a")
        self.assertEqual(0, code, text)
        question, change = self.talks(script)
        self.assertEqual("made", question["replies"][0]["status"],
                         question["replies"][0])
        opening = change["opening"]
        self.assertEqual([*FULL_KEYS[:-1], "earlier_messages", "person_message"],
                         list(opening))
        self.assertEqual([{"person_message": message, "reply": REPLY}],
                         opening["earlier_messages"])
        self.assertEqual(NOTE, opening["person_message"])
        table = change["replies"][0]
        self.assertNotEqual("refused", table.get("status"), table)
        self.assertEqual(["tmp_north", "Urban_Rural"], table["columns"])
        self.assertIn("Revised subnatid1 proposal received", text)

    def test_a_question_after_a_change_stays_in_the_change_session(self):
        script = Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = REPLY
        code, lines, text = self.run_geo(script, "yes", "s", NOTE, QUESTION,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        self.assertEqual(FULL_KEYS, list(talks[0]["opening"]))
        self.assertEqual({"message_type": "person_message", "text": QUESTION},
                         talks[0]["openings"][1])


class TheColumnListTests(unittest.TestCase):
    """No tool definition holds the list of column names."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    def test_no_schema_builder_lists_the_columns(self):
        tools = [
            section_session._read_profile_schema(COLUMNS),
            section_session._crosstab_schema(COLUMNS),
            section_session._summary_schema(COLUMNS),
            section_session._make_schema(COLUMNS),
            section_session._classification_schema(COLUMNS),
            route_chain.tool_schema(COLUMNS),
            benchmark_tools.shares_schema(["urban"], COLUMNS),
        ]
        self.assertEqual([], column_lists(tools, COLUMNS))
        for tool in tools:
            with self.subTest(tool=tool["name"]):
                self.assertTrue(tool["description"].strip())
                self.assertNotIn(json.dumps(COLUMNS[2]), json.dumps(tool))
        # The other direction: the check finds a list of column names.
        listed = {"name": "x", "input_schema": {"properties": {
            "column": {"type": "string", "enum": COLUMNS}}}}
        self.assertEqual(["x/input_schema/properties/column"],
                         column_lists([listed], COLUMNS))

    def test_the_fill_and_the_find_send_no_column_list(self):
        fills = []
        build = geo.write_geo_payload(self, variables=geo.BATCH)
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.BATCH),
            find=geo.batch_find(), batch_id="b1", column_loader=lambda: {},
            runner_factory=geo.factory(fills, [[
                geo.call("subnatid1", geo.subnatid1_recode()),
                geo.call("survey", geo.survey_unresolved()),
                geo.call("urban", geo.urban_recode())]]))
        names = [tool["name"] for tool in fills[0].tools]
        for name in ("read_column_profiles", section_session.CROSSTAB_TOOL,
                     section_session.SUMMARY_TOOL, section_session.MAKE_TOOL,
                     route_chain.SKIP_TOOL):
            self.assertIn(name, names)
        self.assertEqual([], column_lists(fills[0].tools, COLUMNS))
        # The first message lists the column names once.
        opening = json.loads(fills[0].texts[0])
        self.assertEqual(COLUMNS, opening["column_names"])
        self.assertEqual(1, fills[0].texts[0].count('"district_name"'))
        finds = []
        qx.find_or_load(self.root, geo.write_geo_payload(self), section="GEO",
                        runner_factory=geo.factory(
                            finds, [[(qx.FIND_TOOL, geo.good_find())]]))
        self.assertEqual([], column_lists(finds[0].tools, COLUMNS))


class TheWrongColumnTests(unittest.TestCase):
    """A wrong column name still gets its refusal, and a right one works."""

    def setUp(self):
        session_tests.SectionSessionCase.setUp(self)

    def fill(self, calls):
        runners = []
        columns = {"hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2],
                   "Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                   "district_name": ["a", "b", "a", "b"],
                   "income": [100.0, 200.0, 300.0, 400.0]}
        build = geo.write_geo_payload(self)
        section_session.run_section_fill(
            self.root, build, section="GEO", variables=list(geo.GEO),
            find=geo.good_find(), batch_id="b1",
            column_loader=lambda: columns,
            runner_factory=geo.factory(runners, [
                calls, [geo.call("subnatid1", geo.subnatid1_recode()),
                        geo.call("urban", geo.urban_recode())]]))
        return runners[0].replies[0]

    def test_each_tool_refuses_a_name_that_is_no_column(self):
        replies = self.fill([
            ("read_column_profiles", {"columns": ["Regoin"]}),
            (section_session.CROSSTAB_TOOL, {"columns": ["Regoin", "Urban_Rural"]}),
            (section_session.SUMMARY_TOOL, {"column": "incom"}),
            (section_session.MAKE_TOOL, {"name": "x", "from": "incom",
                                         "bands": [5]}),
            (route_chain.SKIP_TOOL, {"question": "incom", "given": "Region"}),
        ])
        self.assertEqual({"status": "failed", "error": "SectionSessionError"},
                         replies[0])
        self.assertEqual({"status": "refused",
                          "reason": "Regoin is refused: it is not a categorical "
                                    "column."}, replies[1])
        self.assertEqual("Name one column of the assembled dataset.",
                         replies[2]["reason"])
        self.assertEqual("Name one column of the assembled dataset.",
                         replies[3]["reason"])
        self.assertEqual("Name two different columns of the assembled dataset.",
                         replies[4]["reason"])
        # The refusal of the profile tool names the column and the list.
        store = section_session.ColumnProfileStore(geo.geo_columns(),
                                                   geo.geo_categories())
        with self.assertRaisesRegex(section_session.SectionSessionError,
                                    "unknown assembled column: Regoin. Use a "
                                    "name of the column list"):
            store.read(["Region", "Regoin"])

    def test_each_tool_answers_a_right_name(self):
        replies = self.fill([
            ("read_column_profiles", {"columns": ["Region"]}),
            (section_session.CROSSTAB_TOOL, {"columns": ["Region", "Urban_Rural"]}),
            (section_session.SUMMARY_TOOL, {"column": "income", "by": "Region"}),
            (section_session.MAKE_TOOL, {"name": "x", "from": "income",
                                         "bands": [250]}),
            (route_chain.SKIP_TOOL, {"question": "income", "given": "Region"}),
        ])
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertNotIn(reply.get("status"), ("refused", "failed"))
        self.assertEqual(["Region"], [column["variable"]
                                      for column in replies[0]["columns"]])


if __name__ == "__main__":
    unittest.main()

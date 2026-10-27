"""The two modes of [s] and the tool definitions with no column list.

Added (2026-10-07, small [s] context). Owner, 2026-10-06, on the idea
"question first, full context only for a change": "yes, we need to fix that
[s] code". On the column lists in the tool definitions: "no thats fine...
we need descriptions".

The tests use the GEO section run of test_section_run.py by module import.
Every message, reply, column and value is invented. A scripted runner
answers each turn, so no model call and no network call happen. Each rule
is tested in both directions.

CHANGED (2026-10-08, no word triggers). Owner, 2026-10-08: "Agree let th
emodel judge by meaning not word rules. please no word triggers...". No
word of a message picks the mode: every talk starts in question mode, and
the agent calls request_change for a change. TheWordSortingTests tested
message_mode, which is gone; TheStartTests replaces it. Each changed test
says what it asserted before.

CHANGED (2026-10-27, the card agent). Owner, 2026-10-26: "Yes please" to
one session with no modes. The 11 tests of the two modes are gone (the
notes in their place name them). The file keeps the test of the word
rules, the 3 tests of the token question and the 4 tests of the column
names. test_card_agent.py tests the one session.
"""
from __future__ import annotations

import json
from pathlib import Path
import socket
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
import stored_compare  # noqa: E402
import test_compare_requests as compare_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

TALK = "card_conversation_task"
ASK = card_conversation.TALK_QUESTION
QUESTION = "Which column gives the region, and how many codes does it have?"
NOTE = run_tests.NOTE
# A message with no change word: question mode. The scripted agent finds
# that it asks for a change.
HIDDEN = "Region code 3 is Gamma South in the report, not Gamma."
# Added (2026-10-08, no word triggers): a message with no special word, and
# a question that holds the old change words.
NO_WORDS = "Tell me about this card."
WORDY_QUESTION = ("What should be set for code 9, and why do you use "
                  "Region? Compare it with ILOSTAT if that helps.")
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

    def fresh_geo(self, script, *answers):
        """run_geo on a new GEO run, for a test with several runs (Added
        2026-10-08, no word triggers)."""
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(card_conversation, "KEYS", lambda: None):
            code, lines = case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def talks(self, script):
        return [item for item in script.sessions if item.get("kind") == TALK]

    def run_columns(self):
        """The column names of the assembled dataset of the GEO run."""
        shared = json.loads(Path(self.case.payload().shared_path).read_text())
        return [column["variable"] for column in shared["columns"]]

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())


class TheStartTests(ModeCase):
    # CHANGED (2026-10-08, no word triggers): this class was
    # TheWordSortingTests. test_a_change_word_opens_change_mode asserted
    # that message_mode gave change mode for ten messages with a change
    # word, and test_a_question_a_look_up_and_a_doubt_open_question_mode
    # asserted question mode for ten other messages. The owner removed the
    # rule, so message_mode, CHANGE_VERBS and CHANGE_PHRASES are gone.

    def test_the_word_rules_are_gone(self):
        # (C) No name of the word rules is left.
        for name in ("message_mode", "asks_change", "CHANGE_VERBS",
                     "CHANGE_PHRASES", "_CHANGE_VERB", "_CHANGE_PHRASE",
                     "_QUESTION_START", "asks_compare", "compare_only",
                     "COMPARE_WORDS", "COMPARE_ONLY", "NOT_ASKED_COMPARE"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(card_conversation, name))
        for name in ("asks_compare", "compare_only", "COMPARE_WORDS"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(benchmark_tools, name))

    # CHANGED (2026-10-27, the card agent): the tests
    # test_every_message_starts_in_question_mode,
    # test_a_message_with_no_special_word_gets_every_tool and
    # test_a_question_with_change_words_does_not_change_the_card are gone.
    # They tested question mode and request_change, which the owner
    # removed with the one session ("Yes please"). test_card_agent.py
    # tests that every message gets every tool and that a question keeps
    # the card.


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a mode test opened a network socket")


class TheTokenQuestionTests(ModeCase):
    """Added (2026-10-08, no word triggers): the token question of a
    comparison comes at the first comparison tool of a message, once, and
    its answer holds for the rest of the message. The web is the fake opener
    of test_compare_requests, and a network socket fails the test."""

    SEARCHES = [(benchmark_tools.SEARCH_ILOSTAT_TOOL, {"words": "unemployment rate"}),
                (benchmark_tools.SEARCH_ILOSTAT_TOOL, {"words": "labour force"})]

    def setUp(self):
        super().setUp()
        self.opener = compare_tests.Opener(wdi={"SP.POP.TOTL": [(2024, 1000.0)]})
        for target, name, value in ((benchmark_tools, "OPENER", self.opener),
                                    (socket, "socket", _NoNetwork)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_searches(self, answer):
        script = Script()
        script.talk_with = lambda opening, first: list(self.SEARCHES)
        script.talk_reply = REPLY
        code, lines, text = self.fresh_geo(script, "yes", "s", NO_WORDS, answer,
                                           "", "a", "a")
        self.assertEqual(0, code, text)
        return self.talks(script)[0], text

    def test_a_no_refuses_each_comparison_tool_of_the_message(self):
        # (C) One question for two calls, and Enter refuses both.
        talk, text = self.run_searches("")
        self.assertEqual(1, text.count(stored_compare.CALL_LEAD))
        self.assertEqual(1, text.count(stored_compare.CALL_SKIPPED))
        self.assertEqual([{"status": "refused",
                           "reason": card_conversation.COMPARE_DECLINED}] * 2,
                         talk["replies"])

    def test_a_yes_runs_each_comparison_tool_of_the_message(self):
        # (W) One question for two calls, and a yes runs both.
        talk, text = self.run_searches("yes")
        self.assertEqual(1, text.count(stored_compare.CALL_LEAD))
        self.assertNotIn(stored_compare.CALL_SKIPPED, text)
        self.assertEqual(2, len(talk["replies"]))
        for reply in talk["replies"]:
            self.assertNotEqual(card_conversation.COMPARE_DECLINED,
                                reply.get("reason"), reply)

    def test_a_tool_that_is_no_comparison_asks_nothing(self):
        # (C) lookup_benchmark and the data tools ask no token question.
        script = Script()
        script.talk_with = lambda opening, first: [
            (benchmark_tools.LOOKUP_TOOL, {"variable": "subnatid1",
                                          "indicator": "SP.POP.TOTL"}),
            (section_session.SUMMARY_TOOL, {"column": "Region"})]
        script.talk_reply = REPLY
        code, lines, text = self.fresh_geo(script, "yes", "s", NO_WORDS, "",
                                           "a", "a")
        self.assertEqual(0, code, text)
        self.assertNotIn(stored_compare.QUESTION, text)
        found = self.talks(script)[0]["replies"][0]
        self.assertEqual("found", found.get("status"), found)


# CHANGED (2026-10-27, the card agent): the classes TheQuestionModeTests,
# TheChangeRequestTests and TheSwitchTests are gone (8 tests). They tested
# the short opening of question mode, the full opening of change mode,
# request_change, QUESTION_ONLY, CHANGE_SENT and the switch from a
# question session to a change session. The owner chose one session
# ("Yes please"). test_card_agent.py tests the one opening, the question
# and the change in one turn, and the earlier turns of a later talk.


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

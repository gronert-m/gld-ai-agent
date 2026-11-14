"""The GEO section run from yes to the last card (2026-09-30).

The tests use the synthetic approved assembly of the payload-builder tests
with invented Region and Urban_Rural columns. A scripted runner answers the
find task and the fill task, so no model call and no network call happen.
Payload construction, the find, the trim, the fill, the executor, the
Stata render, the checks, the cards and the decisions all stay real.

CHANGED (2026-09-30, household fill): the owner deferred subnatidsurvey:
"I think we should leave subnatidsurvey missing for now because that
requires looking into the official report to determine how they
disaggregated the results." GEO has two variables, so each answer list
loses the answer of the subnatidsurvey card and each end line counts two
variables. The no_source and unresolved cases use urban (Script.no_source).

CHANGED (2026-09-30, B1 run loop): the owner removed the two review lines
"geography codes" and "geography representativeness": "Yes, remove that its
useless". The GEO cards of the fixture now pass, so [a] saves at once and
asks no "reviewed". Every "reviewed" answer of a GEO card is gone from the
answer lists of this file, and an approval has review_acknowledged false.

CHANGED (2026-10-01, B4b item 13): [s] on a model card opens a conversation
with the variable's agent (card_conversation.talk). Owner, 2026-10-01:
"lets just do A... then that convesatoin agent can also revise the
proposal". The scripted runner answers the message types
"card_conversation_task" and "person_message" with Script.talk. By default
a turn submits the proposal of the card's variable (a change), so an "s"
and a note give a revised card. ``record["openings"]`` keeps every turn;
``record["opening"]`` and ``record["kind"]`` keep the first.
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_values  # noqa: E402
import benchmark_tools  # noqa: E402
import harmonize  # noqa: E402
import run_common  # noqa: E402
import payload_builder  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import questionnaire_extract  # noqa: E402
import resume_scan  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_household_fill import with_fill  # noqa: E402
from test_schema_catalog import source  # noqa: E402
from test_variable_executor import copy_proposal  # noqa: E402

GEO = ("subnatid1", "urban")
NOTE = "Use the region labels of the dataset."
# Added (2026-10-08, no word triggers): the call of the scripted agent of
# question mode for a message that asks for a change.
CHANGE_REQUEST = ("request_change", {"reason": "the person asks for a change"})


def change_then(turns):
    """The talk turns of a test of the change session: the agent of
    question mode calls request_change, and ``turns(opening, first)`` gives
    the calls of the change session (Added 2026-10-08, no word triggers:
    every talk starts in question mode).

    CHANGED (2026-10-27, the card agent): the talk has one session with no
    modes, so the helper loses the step of request_change and gives the
    calls of ``turns`` for every turn. The tests that use it keep their
    assertions. Owner, 2026-10-26: "Yes please"."""
    return turns


def change_talks(script):
    """The card conversations in change mode: their opening has no mode
    (Added 2026-10-08, no word triggers). CHANGED (2026-10-27, the card
    agent): no opening has a mode now, so this is every conversation."""
    return [item for item in script.sessions
            if item.get("kind") == "card_conversation_task"
            and "mode" not in (item.get("opening") or {})]
# Added (2026-10-03, compare): a question of the person, with no look-up word.
ASKED = "Which column gives the region?"
# CHANGED (2026-10-02, card titles): the plain card titles of the two GEO
# variables. They were "GLD HARMONIZATION - TST_2024_LFS - <variable>". Owner,
# 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
# variable? Because we just want that at the very first...".
TITLES = {"subnatid1": "Geography (GEO) 1/2 - subnatid1",
          "urban": "Geography (GEO) 2/2 - urban"}
SURVEY_BOX = "GLD HARMONIZATION - TST_2024_LFS"


def benchmark_answers(survey) -> tuple[str, ...]:
    """The answers of the benchmark questions of the start check: "no" to
    the fetch question when it comes.

    Added (2026-10-02, benchmarks). CHANGED (2026-10-03, compare): the
    lookup question is gone, so its "no" is gone. Owner, 2026-10-03: "ok pls
    remove the part where it asys "agents may look up WDI and ILOSTAT values
    for GHA" we dont care no need for permission". It returned ("no", "no")
    or ("no",). This is an input change only; no assertion changed."""
    return ("no",) if benchmark_tools.needs_fetch(survey) else ()


def retry_answers(survey, codes=("GEO",)) -> tuple[str, ...]:
    """The answer of the retry question of the start check: an empty line
    (Enter skips) when the question comes.

    Added (2026-10-03, retry question). Owner, 2026-10-03, to the question
    "should a run ask 'The DEM find failed. Run it again? (billable)' at the
    start?": "yes". A rerun after a failed find with no saved find now asks
    the question before the cards. The empty line runs no find, so the
    answers of the cards stay as they were. This is an input change only; no
    assertion changed."""
    try:
        found = resume_scan.scan(survey, codes=codes)
    except Exception:  # noqa: BLE001 - no saved run asks nothing
        return ()
    return ("",) if resume_scan.failed_finds(survey, found) else ()


class Script:
    """What the scripted model answers, and the record of each session."""

    def __init__(self, *, tokens=(1000, 200)):
        self.tokens = tokens
        self.sessions: list[dict] = []
        self.find_calls = None
        self.skip_fill: set[str] = set()
        # The variables that the find marks no_source.
        self.no_source: set[str] = set()
        self.stop_fill_with = None
        self.proposals = {
            "subnatid1": geo.subnatid1_recode,
            "urban": geo.urban_recode,
        }
        # CHANGED (2026-10-01, B4b item 13): the turns of a card
        # conversation. ``talk_with(opening, first)`` gives the calls of one
        # turn (None: the default change), and ``talk_reply`` is the text of
        # each reply.
        self.talk_with = None
        self.talk_reply = "I changed the proposal as you asked."
        # Added (2026-11-14, change result): the reply to the request after
        # an accepted change, which holds the new result.
        self.check_reply = "The new numbers match the request."

    def talk(self, opening, first):
        """One turn of a card conversation. ``first`` is its opening. By
        default the turn submits the proposal of the card's variable."""
        if self.talk_with is not None:
            return self.talk_with(opening, first)
        # CHANGED (2026-10-07, small [s] context): the variable comes from
        # the card facts, which both modes of the conversation hold. It came
        # from the tasks, which question mode does not hold. Owner,
        # 2026-10-06: "yes, we need to fix that [s] code".
        # CHANGED (2026-10-08, no word triggers): every conversation starts
        # in question mode, so by default the scripted agent of question
        # mode calls request_change, and the agent of change mode submits.
        # Before, the words of the note opened change mode at once. Owner,
        # 2026-10-08: "please no word triggers...".
        # CHANGED (2026-10-27, the card agent): the talk has one session
        # with no modes, so the scripted agent submits at once. The step of
        # request_change is gone. Owner, 2026-10-26: "Yes please".
        variable = first["card"]["variable"]
        return [("submit_variable_proposal",
                 {"variable": variable, "proposal": self.proposals[variable]()})]

    def find(self, opening):
        if self.find_calls is not None:
            return self.find_calls(opening)
        document = opening["questionnaires"][0]["document_id"]
        find = geo.good_find(document)
        for variable in sorted(self.no_source):
            geo.no_source(find, variable)
        return [("submit_section_find", find)]

    def fill(self, opening):
        if self.stop_fill_with is not None \
                and opening.get("human_review_feedback") is not None:
            raise self.stop_fill_with
        return [("submit_variable_proposal",
                 {"variable": task["variable"],
                  "proposal": self.proposals[task["variable"]]()})
                for task in opening["tasks"]["variables"]
                if task["variable"] not in self.skip_fill]

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return ScriptedRunner(self, dispatch, observer)


class ScriptedRunner:
    """One request per turn, through the real dispatch and observer."""

    def __init__(self, script, dispatch, observer):
        self.script = script
        self.dispatch = dispatch
        self.observer = observer
        self.record = {"documents": [], "requests": 0, "opening": None,
                       "cache_key": None, "replies": [], "openings": []}
        script.sessions.append(self.record)

    def set_prompt_cache_key(self, key):
        self.record["cache_key"] = key

    def configure_limits(self, *, max_requests, should_stop):
        self.should_stop = should_stop

    def queue_documents(self, documents):
        self.record["documents"].extend(dict(item) for item in documents)
        return len(documents)

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        # CHANGED (2026-10-01, B4b item 13): a conversation has several
        # turns. The first one names the session.
        self.record["openings"].append(opening)
        if self.record["opening"] is None:
            self.record["opening"] = opening
            self.record["kind"] = opening["message_type"]
        first = self.record["opening"]
        kind = opening["message_type"]
        if kind == "section_find_task":
            calls = self.script.find(opening)
        elif kind in {"card_conversation_task", "person_message"}:
            calls = self.script.talk(opening, first)
        elif kind == "change_result":
            # Added (2026-11-14, change result): the request after an
            # accepted change calls no tool.
            calls = []
        else:
            calls = self.script.fill(opening)
        self.record["requests"] += 1
        outcomes = []
        for name, arguments in calls:
            self.record["replies"].append(json.loads(str(self.dispatch(name, arguments))))
            outcomes.append("dispatched")
        self.observer({"request_no": self.record["requests"], "status": "completed",
                       "input_tokens": self.script.tokens[0],
                       "output_tokens": self.script.tokens[1],
                       "tool_calls": [name for name, _ in calls],
                       "outcomes": outcomes, "empty_reply": False,
                       "elapsed_seconds": 0.1})
        if kind == "change_result":
            return self.script.check_reply
        if first["message_type"] == "card_conversation_task":
            return self.script.talk_reply
        return "done"

    def usage(self):
        return {"requests": self.record["requests"]}


def refuse(*_args, **_kwargs):
    raise AssertionError("a model runner was built")


class SectionRunTests(unittest.TestCase):
    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        # The run resolves the survey path, so the tests use the same form.
        self.survey = self.case.survey.resolve()
        self.work = self.survey / payload_fixtures.HARMONIZED / "Work" / "harmonization"

    # -- helpers ---------------------------------------------------------

    def answers(self, *answers):
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return ask, lines

    def front_door(self, script, *answers):
        # CHANGED (2026-10-01, B4a item 6): the fixture has two questionnaire
        # files (Labor Form.pdf and ISIC Questionnaire.pdf), so after the yes
        # of the page the run asks the questionnaire question. Before, the
        # answers went to the cards right after the page's yes. Now a second
        # "yes" answers the questionnaire question, and the answers of the
        # cards stay as they were. Owner, 2026-10-01: "separate prompt".
        if answers and answers[0] == "yes":
            answers = ("yes", "yes", *answers[1:])
            # CHANGED (2026-10-02, benchmarks): after the questionnaire
            # question the run asks the benchmark fetch question (when
            # benchmarks.json holds no population) and the lookup question.
            # A "no" answers each one, so no fetch runs, no lookup tool is
            # offered, and the answers of the cards stay as they were. Owner,
            # 2026-10-02: "we need to give the agent a WDI agent tool" and
            # "ok do it"; the brief: "the run asks once (the consent text of
            # benchmarks.fetch_consent_lines)" and the lookup question "asked
            # before the first paid step with the other start questions".
            # CHANGED (2026-10-03, retry question): then the retry question
            # of a failed find, when it comes (retry_answers: an Enter).
            answers = (*answers[:2], *benchmark_answers(self.survey),
                       *retry_answers(self.survey), *answers[2:])
        ask, lines = self.answers(*answers)
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append,
                after_confirmation=functools.partial(
                    harmonize.continue_with_section, section="GEO"),
                section="GEO")
        return code, lines

    def run_section(self, script, *answers, **options):
        ask, lines = self.answers(*answers)
        factory = refuse if script is None else script.factory
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=factory, **options)
        return code, lines

    def payload(self):
        return payload_builder.load_current_payload(self.survey, section="GEO")

    def current(self, variable):
        return run_common._current_attempt(self.survey, self.payload(),
                                           variable=variable)

    def payload_attempts(self, variable):
        """The attempt folders of one variable, oldest first."""
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def fills(self, script):
        return [item for item in script.sessions
                if item.get("kind") == "section_fill_task"]

    def talks(self, script):
        """The card conversations (B4b item 13)."""
        return [item for item in script.sessions
                if item.get("kind") == "card_conversation_task"]

    # CHANGED (2026-09-30, B1 run loop): no "reviewed" answer. Owner: "Yes,
    # remove that its useless" (see the module note).
    FULL = ("yes", "a", "a")

    # -- the whole run ---------------------------------------------------

    def test_yes_runs_find_fill_and_two_cards(self):
        script = Script()
        code, lines = self.front_door(script, *self.FULL)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        kinds = [item.get("kind") for item in script.sessions]
        self.assertEqual(["section_find_task", "section_fill_task"], kinds)
        self.assertTrue(script.sessions[0]["documents"])
        self.assertEqual([], script.sessions[1]["documents"])
        # CHANGED (2026-10-02, card titles): the new titles (TITLES), and the
        # survey box once before the first card.
        for variable in GEO:
            self.assertIn(TITLES[variable], lines)
        self.assertEqual(1, lines.count(SURVEY_BOX))
        self.assertLess(lines.index(SURVEY_BOX), lines.index(TITLES["subnatid1"]))
        self.assertNotIn("TST_2024_LFS - subnatid1", text)
        self.assertIn("subnatid1 approved", text)
        self.assertIn("urban approved", text)
        self.assertNotIn("subnatidsurvey", text)
        # CHANGED (2026-09-30, B1 run loop): the end line counts unresolved
        # apart. Spec R6: "The counts keep unresolved apart from skipped."
        self.assertIn("GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, 2 requests, "
                      "2,400 tokens", text)
        approval = json.loads((self.current("subnatid1")
                               / proposal_review.APPROVAL_RECORD).read_text())
        self.assertEqual("complete_result", approval["approval_scope"])
        # CHANGED (2026-09-30, B1 run loop): the card passes, so the approval
        # needs no "reviewed". Owner: "Yes, remove that its useless".
        self.assertFalse(approval["review_acknowledged"])
        # The LAB pointer is untouched: the section has its own pointer.
        self.assertFalse((self.work / "payloads" / "current.json").exists())
        self.assertTrue((self.work / "payloads" / "current-GEO.json").is_file())

    def test_the_geo_run_has_no_subnatidsurvey_task(self):
        # Added (2026-09-30, household fill): the owner deferred
        # subnatidsurvey, so no find entry, fill task or attempt names it.
        script = Script()
        code, lines = self.front_door(script, *self.FULL)
        self.assertEqual(0, code, "\n".join(lines))
        find = script.sessions[0]["opening"]
        fill = self.fills(script)[0]["opening"]
        self.assertEqual(list(GEO), [entry["variable"]
                                     for entry in find["section_brief"]])
        self.assertEqual(list(GEO), [task["variable"]
                                     for task in fill["tasks"]["variables"]])
        self.assertEqual(sorted(GEO),
                         sorted(fill["tasks"]["output_schemas"]["own"]))
        self.assertFalse((self.work / "variables" / "subnatidsurvey").exists())
        self.assertEqual(list(GEO), sorted(self.payload().task_paths))

    def test_a_rerun_makes_no_request_and_prints_the_end_line(self):
        code, _ = self.front_door(Script(), *self.FULL)
        self.assertEqual(0, code)
        code, lines = self.run_section(None)
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-09-30, B1 run loop): the end line counts unresolved
        # apart. Spec R6: "The counts keep unresolved apart from skipped."
        # CHANGED (2026-10-20, the earlier decisions): the list of the cards
        # that an earlier run decided comes before the end line, with its
        # question; the end of input goes on. The test asserted the end line
        # alone. Owner, 2026-10-20, issue 3, design B.
        today = section_run.datetime.now().astimezone().strftime("%Y-%m-%d")
        self.assertEqual(["", "2 cards were kept from earlier runs:",
                          f"  1 subnatid1   approved, GEO run, {today}",
                          f"  2 urban       approved, GEO run, {today}",
                          section_run.EARLIER_QUESTION,
                          "ok    GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, "
                          "0 requests, "
                          "0 tokens"], lines)

    def test_a_rerun_starts_at_the_first_open_variable(self):
        code, _ = self.front_door(Script(), "yes", "a", None)
        self.assertEqual(2, code)
        code, lines = self.run_section(None, "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-02, card titles): the new titles (TITLES). The
        # rerun is a new command, so it shows the survey box again.
        self.assertNotIn(TITLES["subnatid1"], lines)
        self.assertIn(TITLES["urban"], lines)
        self.assertEqual(1, lines.count(SURVEY_BOX))

    def test_end_of_input_pauses_with_exit_2(self):
        code, lines = self.front_door(Script(), "yes", None)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("The GEO review is waiting for your decision.", text)
        # CHANGED (2026-09-30, B1 run loop): the end line counts unresolved
        # apart. Spec R6: "The counts keep unresolved apart from skipped."
        self.assertIn("GEO: 0 approved, 0 skipped, 0 unresolved, 2 open", text)

    # -- [s], no_source and failures ---------------------------------------

    # CHANGED (2026-10-01, B4b item 13): the test was
    # test_s_runs_one_small_fill_with_the_note, and [s] ran a second fill
    # whose opening held the note as human_review_feedback. Now [s] opens a
    # conversation: one conversation session and no second fill. Its
    # opening holds the note as person_message, the card facts and the same
    # trimmed evidence; the new task.json holds the note, the agent
    # card-conversation and conversation_of. Owner, 2026-10-01: "lets just do
    # A... then that convesatoin agent can also revise the proposal". The
    # assertions of the evidence, the task note, revision_of and the
    # "Revised" line stay.
    def test_s_opens_a_conversation_and_a_change_gives_the_new_card(self):
        # CHANGED (2026-10-08, no word triggers): NOTE opened change mode by
        # its words, and the test asserted one conversation. Now the talk
        # starts in question mode, the agent calls request_change, and the
        # change session follows: two conversations. The assertions on the
        # change session are as before.
        # CHANGED (2026-10-27, the card agent): one session again, so one
        # conversation with the full opening. The test asserted two, the
        # first in question mode. Owner, 2026-10-26: "Yes please".
        script = Script()
        code, lines = self.front_door(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        first = self.payload_attempts("subnatid1")[0]
        self.assertEqual(1, len(self.fills(script)))
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        self.assertNotIn("mode", talks[0]["opening"])
        small = talks[0]["opening"]
        self.assertEqual(NOTE, small["person_message"])
        self.assertNotIn("human_review_feedback", small)
        self.assertEqual("subnatid1", small["card"]["variable"])
        self.assertEqual("pass", small["card"]["checker_status"])
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in small["tasks"]["variables"]])
        self.assertEqual(["Region"], [column["variable"] for column
                                      in small["evidence"]["columns"]])
        task = json.loads((self.current("subnatid1") / "task.json").read_text())
        self.assertEqual(NOTE, task["human_review_feedback"])
        self.assertEqual("card-conversation", task["agent"])
        self.assertEqual(first.name, task["conversation_of"])
        self.assertNotIn("revision_of", task)
        self.assertFalse((first / proposal_review.RETRY_RECORD).exists())
        self.assertIn(section_run.card_conversation.REVISED, "\n".join(lines))
        self.assertIn("subnatid1 approved", "\n".join(lines))

    def test_s_on_a_no_source_card_runs_with_an_empty_slice(self):
        # CHANGED (2026-10-01, B4b item 13): the empty slice is the evidence
        # of the conversation of urban, not of a second fill (it read
        # self.fills(script)[1]). Owner, 2026-10-01: "lets just do A... then
        # that convesatoin agent can also revise the proposal". The
        # assertions of the slice stay, and the test also asserts that no
        # second fill ran and that the card facts name the no_source origin.
        # CHANGED (2026-10-08, no word triggers): the change session is the
        # second conversation now; the first is the question session whose
        # agent calls request_change. It read self.talks(script)[0].
        # CHANGED (2026-10-27, the card agent): the no_source card is an
        # unresolved card, so [s] starts the resolve turn at once, with no
        # typed message: one conversation, whose opening holds ``resolve``
        # with the reason of the card. The scripted agent submits the urban
        # recode, and [k] skips the revised card. The test typed NOTE and
        # read the second conversation. The checks of the slice are as
        # before. Owner, 2026-10-26: "Yes please" (on an unresolved card [s]
        # resolves it).
        script = Script()
        script.no_source = {"urban"}
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The checks are
        # as before. Owner, 2026-11-12: "it doesnt let me ask a question...
        # it just auto-prompts for me".
        code, lines = self.front_door(script, "yes", "a", "s", "", "k")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(self.fills(script)))
        self.assertEqual(1, len(self.talks(script)))
        small = change_talks(script)[0]["opening"]
        self.assertNotIn("person_message", small)
        self.assertIn(geo.NO_SOURCE_REASON, small["resolve"]["issues"])
        self.assertEqual(["urban"],
                         [task["variable"] for task in small["tasks"]["variables"]])
        self.assertEqual([], small["evidence"]["columns"])
        self.assertTrue(small["evidence"]["columns_shown"].startswith(
            "columns shown: 0 of "))
        self.assertEqual("no_source", small["card"]["origin"])
        self.assertEqual(geo.NO_SOURCE_REASON, small["card"]["reason"])

    def test_a_no_source_variable_gets_no_model_call(self):
        script = Script()
        script.no_source = {"urban"}
        code, lines = self.front_door(script, "yes", "a", "k")
        self.assertEqual(0, code)
        batch = self.fills(script)[0]["opening"]
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in batch["tasks"]["variables"]])
        attempt = self.current("urban")
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual("no_source", task["origin"])
        self.assertTrue((attempt / proposal_review.SKIP_RECORD).is_file())
        proposal = json.loads((attempt / "proposal.json").read_text())
        self.assertEqual("unresolved", proposal["status"])
        self.assertEqual(geo.NO_SOURCE_REASON,
                         proposal["limitations"][0]["issue"])

    def test_a_failed_fill_variable_gets_an_unresolved_card(self):
        script = Script()
        script.skip_fill = {"urban"}
        code, lines = self.front_door(script, "yes", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("GEO proposals received: 1 of 2", text)
        attempt = self.current("urban")
        self.assertEqual("fill_failed", json.loads(
            (attempt / "task.json").read_text())["origin"])
        self.assertIn("The agent sent no proposal for this variable.", text)
        # The model attempt keeps its failure receipt with the reason.
        model = [path for path in attempt.parent.iterdir()
                 if (path / "failure.json").is_file()]
        self.assertEqual(1, len(model))
        self.assertIn("reason", json.loads((model[0] / "failure.json").read_text()))

    # CHANGED (2026-09-30, B1 run loop): the test was
    # test_a_failed_find_stops_the_run, and the run ended with exit 1. Spec
    # decision D5: "A failed find makes that agent's variables unresolved,
    # and the run goes on." The run now gives each GEO variable an unresolved
    # card with the origin find_failed, and no fill runs.
    def test_a_failed_find_gives_unresolved_cards_and_no_fill(self):
        script = Script()
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        # CHANGED (2026-10-27, check audit): the failed find asks the retry
        # question at once, and Enter ("") skips it. The answers were "yes",
        # "k", "k". Owner, 2026-10-26: "Stop being so anal".
        code, lines = self.front_door(script, "yes", "", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("The GEO find gave no valid result. Its variables get "
                      "unresolved cards.", text)
        self.assertIn(section_run.FIND_AGAIN_PROMPT.format(agent="GEO"), lines)
        self.assertEqual([], self.fills(script))
        for variable in GEO:
            task = json.loads((self.current(variable) / "task.json").read_text())
            self.assertEqual("find_failed", task["origin"])
        self.assertIn("the find failed, so no fill ran", text)
        self.assertIn("GEO: 0 approved, 0 skipped, 2 unresolved, 0 open", text)

    def test_s_on_a_find_failed_card_runs_no_find_and_talks_from_the_card(self):
        # Added (2026-09-30, B1 run loop) as
        # test_s_on_a_find_failed_card_runs_the_find_again. The first find
        # fails, and [s] on the first card ran the find again.
        # CHANGED (2026-10-01, B4b item 13): after the second find the
        # conversation runs, not a fill: no fill session, one conversation
        # with the note as person_message (the test asserted one fill with
        # the note as human_review_feedback). Owner, 2026-10-01: "lets just
        # do A... then that convesatoin agent can also revise the proposal".
        # CHANGED (2026-10-03, hotfix): [s] runs no find. The test asserted 2
        # finds; it asserts 1 find, the dim line of a missing find, and an
        # opening with no question. Owner, 2026-10-03: "when i spawned an
        # agent, it just started readin g the questionnaire files and
        # started doing the find again? Thats wrong".
        script = Script()
        finds = []

        def find(opening):
            finds.append(opening)
            return [("submit_section_find", {"questions": [], "shortlist": {}})]

        script.find_calls = find
        # CHANGED (2026-10-27, the card agent): the find_failed card is an
        # unresolved card, so [s] starts the resolve turn at once, with no
        # typed message, and the scripted agent submits. The test typed NOTE
        # and asserted two conversations, the second with NOTE as
        # person_message. One conversation now holds ``resolve`` and no
        # person_message. The other checks are as before. Owner, 2026-10-26:
        # "Yes please" (on an unresolved card [s] resolves it).
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed find first, so one find runs. Owner,
        # 2026-10-26: "Stop being so anal".
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The checks are
        # as before. Owner, 2026-11-12: "it doesnt let me ask a question...
        # it just auto-prompts for me".
        code, lines = self.front_door(script, "yes", "", "s", "", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(finds))
        self.assertEqual(1, text.count(section_run.NO_SAVED_FIND.format(
            agent="GEO")))
        self.assertEqual([], self.fills(script))
        talks = self.talks(script)
        self.assertEqual(1, len(talks))
        self.assertNotIn("person_message", talks[0]["opening"])
        self.assertTrue(talks[0]["opening"]["resolve"]["issues"])
        self.assertEqual("find_failed", talks[0]["opening"]["card"]["origin"])
        self.assertEqual([], talks[0]["opening"]["evidence"]["questions"])
        self.assertIn("subnatid1 approved", text)
        task = json.loads((self.current("urban") / "task.json").read_text())
        self.assertEqual("find_failed", task["origin"])

    def test_s_and_an_empty_line_on_a_find_failed_card_keep_the_card(self):
        # Added (2026-09-30, B1 run loop) as
        # test_a_second_failed_find_gives_a_new_find_failed_card: [s] ran the
        # find again, it failed again, and the card was a new find_failed
        # card (2 flag lines, 2 attempts).
        # CHANGED (2026-10-03, hotfix): [s] runs no find, so no second
        # find_failed card comes. The test asserts 1 find, 1 flag line, the
        # dim line, no conversation request after the empty line, and 1
        # attempt. Owner, 2026-10-03: "when i spawned an agent, it just
        # started readin g the questionnaire files and started doing the
        # find again? Thats wrong".
        # CHANGED (2026-10-27, the card agent): [s] on the unresolved card
        # starts the resolve turn at once. Its scripted agent sends no
        # proposal here, so the talk prints RESOLVE_KEPT, and the empty line
        # ends the talk. The card stays. The test asserted no conversation
        # request ("section_find_task" only); the resolve turn is one
        # request now. Owner, 2026-10-26: "Yes please" (on an unresolved
        # card [s] resolves it).
        script = Script()
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        script.talk_with = lambda opening, first: []
        script.talk_reply = "No source in the data measures the region."
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed find first. Owner, 2026-10-26: "Stop being
        # so anal".
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The second ""
        # ends the talk, as before, and the checks are as before. Owner,
        # 2026-11-12: "it doesnt let me ask a question... it just
        # auto-prompts for me".
        code, lines = self.front_door(script, "yes", "", "s", "", "", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count("The GEO find gave no valid result."
                                       " Its variables get unresolved cards."))
        self.assertEqual(1, text.count(section_run.NO_SAVED_FIND.format(
            agent="GEO")))
        self.assertIn(section_run.card_conversation.RESOLVE_KEPT, text)
        kinds = [item.get("kind") for item in script.sessions]
        self.assertEqual(["section_find_task", "card_conversation_task"], kinds)
        self.assertEqual(1, script.sessions[1]["requests"])
        attempts = sorted((self.work / "variables" / "subnatid1" / "attempts")
                          .iterdir())
        self.assertEqual(1, len(attempts))
        self.assertTrue(all("find-failed" in path.name for path in attempts))

    def test_s_uses_the_held_and_the_saved_find(self):
        # Added (2026-10-03, compare). Owner, 2026-10-03: "when i spawned an
        # agent, it just started readin g the questionnaire files and started
        # doing the find again? Thats wrong".
        # The compare build made this test from
        # test_a_second_failed_find_gives_a_new_find_failed_card. In the
        # stack, the hotfix keeps that old test as
        # test_s_and_an_empty_line_on_a_find_failed_card_keep_the_card above,
        # so this test is a new test. It proves the other direction of the
        # find_failed tests above: a held find (this run) and a saved find (a
        # rerun) go into the conversation for free, with no find request and
        # no dim line.
        script = Script()
        # CHANGED (2026-10-08, no word triggers): NOTE opened change mode by
        # its words. Now the agent of question mode calls request_change
        # (change_then), and the test reads the change session. It read
        # self.talks(script)[0].
        script.talk_with = change_then(lambda opening, first: [])
        # CHANGED (2026-10-07, small [s] context): the message is NOTE, a
        # change request, here and in the rerun below. It was ASKED, a
        # question, which now opens question mode with no find evidence.
        # The find goes into the evidence of change mode, which this test
        # checks. Owner, 2026-10-06: "yes, we need to fix that [s] code".
        # The end of input at the card after the talk pauses the run (2), so
        # the rerun shows the card again.
        code, lines = self.front_door(script, "yes", "s", NOTE, "")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual(1, [item.get("kind") for item in script.sessions]
                         .count("section_find_task"))
        self.assertNotIn(section_run.NO_SAVED_FIND.format(agent="GEO"), text)
        talk = change_talks(script)[0]
        self.assertTrue(talk["opening"]["evidence"]["questions"])
        self.assertNotIn("note", talk["opening"]["evidence"]["shortlist"]["subnatid1"])
        # The rerun shows the skipped cards again; [s] loads the saved find.
        rerun = Script()
        rerun.talk_with = change_then(lambda opening, first: [])
        ask, lines = self.answers("s", NOTE, "", "k", "k")
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=rerun.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(0, [item.get("kind") for item in rerun.sessions]
                         .count("section_find_task"))
        self.assertNotIn(section_run.NO_SAVED_FIND.format(agent="GEO"), text)
        talk = change_talks(rerun)[0]
        self.assertTrue(talk["opening"]["evidence"]["questions"])

    def test_a_skipped_failure_card_counts_as_a_decision(self):
        script = Script()
        bad = geo.urban_recode()
        # A retained column that the data does not hold: the Stata template
        # cannot write it, so the local check gives the failure card.
        bad["sources"] = [source("Urban_Rural", "provided_classification")]
        bad["construction"] = {
            "strategy": "verified_gld_variable_retained", "source_id": "Urban_Rural",
            "alignment": {name: {"evidence_refs": ["e1"], "finding": "Aligned."}
                          for name in ("definition", "universe",
                                       "reference_period", "codes_and_units")},
            "evidence_refs": ["e1"], "explanation": "Invented.",
        }
        script.proposals["urban"] = lambda: bad
        code, lines = self.front_door(script, "yes", "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("local failure", text)
        state = proposal_review.inspect_attempt(self.current("urban"))
        self.assertEqual(("failure_review", "skip"),
                         (state.next_action, state.decision))
        code, lines = self.run_section(None)
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-20, the earlier decisions): the rerun shows no card
        # and ends with the list of the earlier decisions, the skip of urban
        # included, then the end line. The test asserted one line. Owner,
        # 2026-10-20, issue 3, design B.
        self.assertEqual(6, len(lines), "\n".join(lines))
        self.assertTrue(lines[3].startswith("  2 urban       skipped, GEO run, "),
                        lines[3])
        self.assertTrue(lines[-1].startswith("ok    GEO: 1 approved, 0 skipped, "
                                             "1 unresolved"), lines[-1])

    # -- resume rules ------------------------------------------------------

    def test_a_saved_retry_resumes_as_one_small_fill(self):
        # CHANGED (2026-10-01, B4b item 13): [s] in a section run opens a
        # conversation and writes no retry.json now. Owner, 2026-10-01:
        # "lets just do A... then that convesatoin agent can also revise the
        # proposal". So the retry.json of an earlier build is made with
        # proposal_review.save_retry directly (it came from an [s] answer
        # and a Ctrl-C). The rerun still makes one small fill with the note,
        # because the resume path stays.
        code, lines = self.run_section(Script(), None)
        self.assertEqual(2, code, "\n".join(lines))
        first = self.current("subnatid1")
        proposal_review.save_retry(first, NOTE)
        self.assertTrue((first / proposal_review.RETRY_RECORD).is_file())
        script = Script()
        code, lines = self.run_section(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_fill_task"],
                         [item.get("kind") for item in script.sessions])
        opening = script.sessions[0]["opening"]
        self.assertEqual(NOTE, opening["human_review_feedback"])
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in opening["tasks"]["variables"]])
        self.assertNotEqual(first, self.current("subnatid1"))

    def test_a_stopped_s_fill_resumes_with_its_note(self):
        code, _ = self.front_door(Script(), "yes", None)
        self.assertEqual(2, code)
        # An [s] fill that stops inside its request: its attempt and its
        # task.json with the note exist, and it has no proposal.
        script = Script()
        script.stop_fill_with = KeyboardInterrupt()
        payload = self.payload()
        find = questionnaire_extract.load_saved_find(self.survey, payload,
                                                     section="GEO")
        with self.assertRaises(KeyboardInterrupt):
            section_session.run_section_fill(
                self.survey, payload, section="GEO", variables=["subnatid1"],
                find=find, runner_factory=script.factory, review_feedback=NOTE)
        stopped = self.current("subnatid1")
        self.assertFalse((stopped / "proposal.json").exists())
        self.assertEqual("interrupted", json.loads(
            (stopped / "failure.json").read_text())["status"])
        script = Script()
        code, lines = self.run_section(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(script.sessions))
        opening = script.sessions[0]["opening"]
        self.assertEqual(NOTE, opening["human_review_feedback"])
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in opening["tasks"]["variables"]])

    def test_the_check_step_never_starts_a_find(self):
        code, _ = self.front_door(Script(), "yes", None)
        self.assertEqual(2, code)
        saved = list((self.work / "sections" / "GEO" / "find").glob("*.json"))
        self.assertEqual(1, len(saved))
        saved[0].unlink()
        code, lines = self.run_section(None, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-02, card titles): the new title (TITLES).
        self.assertIn(TITLES["urban"], lines)

    def test_an_unresolved_attempt_has_its_task_and_pointer(self):
        script = Script()
        script.no_source = {"urban"}
        code, _ = self.front_door(script, "yes", None)
        self.assertEqual(2, code)
        attempt = self.current("urban")
        self.assertIsNotNone(attempt)
        task = json.loads((attempt / "task.json").read_text())
        self.assertEqual({"schema_version", "attempt_id", "agent", "variable",
                          "payload_revision", "shared_payload", "variable_task",
                          "started_at_utc", "section", "origin"}, set(task))
        self.assertIsNone(section_session.load_review_feedback(
            attempt, variable="urban",
            payload_revision=self.payload().revision))
        held = proposal_review._shared_payload(attempt)
        self.assertIsNotNone(held)
        self.assertEqual("GEO", held[0]["section"])
        code, lines = self.run_section(None, "a", "k")
        text = "\n".join(lines)
        # CHANGED (2026-10-02, card cuts): this asserted the SOURCE row
        # "questionnaire  Labor Form.pdf". SOURCE has no questionnaire rows
        # now, because the plan page and the questionnaire prompt name the
        # same files. Owner, 2026-10-02: "Yes to the four options in screen
        # report". The shared payload that ``held`` read still names the file.
        self.assertNotIn("questionnaire  Labor Form.pdf", text)
        refs = [str(item.get("ref")) for key in ("documents", "files")
                for item in held[0]["questionnaires"].get(key) or []]
        self.assertTrue(any(ref.endswith("Labor Form.pdf") for ref in refs), refs)

    def test_the_end_line_sums_every_session(self):
        # CHANGED (2026-10-01, B4b item 13): the third request is the one
        # request of the conversation, not of an [s] fill. Owner,
        # 2026-10-01: "lets just do A... then that convesatoin agent can also
        # revise the proposal". The end line does not change; the test also
        # asserts the kinds of the three sessions.
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, and its one request (request_change) comes before the
        # request of the change session. The test asserted three sessions,
        # 3 requests and "3 requests, 9,750 tokens"; it asserts four
        # sessions, 4 requests and "4 requests, 13,000 tokens" (4 x 3,250).
        # CHANGED (2026-10-27, the card agent): one session again, so three
        # sessions, 3 requests and "3 requests, 9,750 tokens", the numbers
        # before the two modes. Owner, 2026-10-26: "Yes please".
        script = Script(tokens=(3000, 250))
        code, lines = self.front_door(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task",
                          "card_conversation_task"],
                         [item.get("kind") for item in script.sessions])
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. So 4 requests and
        # "4 requests, 13,000 tokens" (4 x 3,250). It was 3 and 9,750.
        self.assertEqual(4, sum(item["requests"] for item in script.sessions))
        # CHANGED (2026-09-30, B1 run loop): the end line counts unresolved
        # apart. Spec R6: "The counts keep unresolved apart from skipped."
        self.assertIn("GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, 4 requests, "
                      "13,000 tokens", "\n".join(lines))

    # -- the screen, the files and the entry --------------------------------

    def test_the_live_line_names_find_fill_and_checking(self):
        script = Script()
        stream = fx.Capture(tty=False)
        screen = plan_page.Screen(stream=stream, plain=True,
                                  ask=fx.answering(stream, *self.FULL[1:]),
                                  clock=lambda: fx.CLOCK)
        code = section_run.run(self.survey, section="GEO", screen=screen,
                               runner_factory=script.factory)
        text = stream.getvalue()
        self.assertEqual(0, code, text)
        self.assertIn("GEO, find, waiting for the model", text)
        self.assertIn("GEO, fill, waiting for the model", text)
        self.assertIn("GEO subnatid1, checking, reading the assembled dataset", text)
        self.assertIn("GEO urban, checking", text)
        self.assertIn(fx.CLOCK, text)

    def test_the_card_and_result_hold_no_value(self):
        # CHANGED (2026-10-02, short text table). Owner, 2026-10-02: "For
        # wave it should tabulate it not do this". A text result with at
        # most 12 values of at most 30 characters now shows each value on
        # the card. The planted column respondent_name has 2 short values,
        # so under that rule the card would show them. The test keeps its
        # guard for a text that can be free text: it lowers the limit of
        # the rule to 1 value, so the 2 names count as free text, and every
        # assertion stays. The short case is tested in
        # test_card_talk_followups.TheShortTextTableTests.
        #
        # CHANGED (2026-11-12, saved approved values). The test asserted
        # that no file below Work/harmonization holds a planted value. The
        # owner chose on 2026-11-12 that the approval saves the values of
        # the variable in Work (choice "C", approved_values.py has the
        # words). So the approved column of subnatid1 is now in
        # approved-values/subnatid1.jsonl, and that file must hold the two
        # values. The walk stays for every other file of Work/harmonization:
        # the card, the result records and the logs still hold no value.
        # The test also asserts that the values folder holds only the files
        # of the two approved variables, and the walk reads the file of urban.
        script = Script()
        script.proposals["subnatid1"] = lambda: copy_proposal(
            column="respondent_name", conversion="identity")
        with mock.patch.object(proposal_executor, "TEXT_TABLE_VALUES", 1):
            code, lines = self.front_door(script, *self.FULL)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("copy respondent_name to subnatid1 (identity)", text)
        values_folder = self.work / approved_values.FOLDER
        values_file = values_folder / "subnatid1.jsonl"
        self.assertEqual(
            [values_file, values_folder / "urban.jsonl"],
            sorted(path for path in values_folder.rglob("*") if path.is_file()))
        walked = 0
        for value in ("Alice", "Bob"):
            self.assertNotIn(value, text)
            self.assertIn(value.encode(), values_file.read_bytes())
            for path in self.work.rglob("*"):
                if path.is_file() and path != values_file:
                    walked += 1
                    self.assertNotIn(value.encode(), path.read_bytes(), str(path))
        self.assertGreater(walked, 2)

    def test_the_plan_page_names_the_geo_run(self):
        lines: list[str] = []
        tasks = plan_page.PlanTasks(self.survey, plan_page.DEFAULT_SCHEMA)
        page = plan_page.PlanPage(plan_page.Screen(say=lines.append), tasks,
                                  "TST_2024_LFS", proposal_only=True,
                                  section="GEO")
        page.show()
        text = "\n".join(lines)
        self.assertIn("find the GEO sources", text)
        self.assertIn("fill the GEO variables", text)
        self.assertIn("GEO variables: subnatid1, urban.", text)
        self.assertIn("Type yes to build the GEO payload", page.prompt())
        # CHANGED (2026-10-05, option B): the labor-status page of before is
        # gone. A page with no section is the run page now: it names the
        # agents and the read, and it has no GEO find row. The assertions
        # were "propose lstatus" on that page and no "GEO" at all. The owner
        # asked to "move lstatus onto the normal LS fill with the coming
        # routes".
        plain: list[str] = []
        run_page = plan_page.PlanPage(plan_page.Screen(say=plain.append), tasks,
                                      "TST_2024_LFS", proposal_only=True)
        run_page.show()
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("run 10 agents in order", "\n".join(plain))
        self.assertNotIn("propose lstatus", "\n".join(plain))
        self.assertNotIn("find the GEO sources", "\n".join(plain))

    def test_a_household_fill_runs_to_the_card_and_approval(self):
        # Added (2026-09-30, household fill): household 1 has a member with
        # no Region. The fill gives it the one value of the other member.
        self.case.plant(
            extra_columns={"Region": [1, None, 3, 3], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        script = Script()
        script.proposals["subnatid1"] = lambda: with_fill(geo.subnatid1_recode())
        code, lines = self.front_door(script, "yes", "c", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("then fill from the household (hhid): a member with no "
                      "value takes", text)
        self.assertIn("filled from the household: 1", text)
        self.assertNotIn("households with two values", text)
        self.assertIn("bysort hhid subnatid1: gen byte _hh_first", text)
        self.assertIn("bysort hhid (subnatid1): replace subnatid1 = "
                      "subnatid1[_N] if", text)
        self.assertIn("subnatid1 approved", text)
        result = json.loads((self.current("subnatid1")
                             / proposal_review.RESULT_RECORD).read_text())
        self.assertEqual(1, result["diagnostics"]["household_fill"]["filled_rows"])
        # The urban card has no fill.
        self.assertEqual(1, text.count("filled from the household:"))

    def test_main_connects_the_section_flag(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--section", "GEO"])
        self.assertEqual(0, stopped.exception.code)
        after = entry.call_args.kwargs["after_confirmation"]
        self.assertIs(harmonize.continue_with_section, after.func)
        self.assertEqual({"section": "GEO"}, after.keywords)
        self.assertEqual("GEO", entry.call_args.kwargs["section"])
        # CHANGED (2026-09-30, B1 run loop): no flag gives the whole run.
        # Spec R3: "With no flag, `harmonization "<folder>"` runs the whole
        # survey. The lstatus-only default goes."
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit):
                harmonize.main(["/survey"])
        self.assertIsNone(entry.call_args.kwargs["section"])
        self.assertIs(harmonize.continue_with_run,
                      entry.call_args.kwargs["after_confirmation"])
        self.assertTrue(entry.call_args.kwargs["whole_run"])

    # CHANGED (2026-10-27, check audit): the pair was refused with exit 2
    # (test_section_and_plan_only_are_refused). The command now passes both
    # to the page, and no run stage follows the yes. Owner, 2026-10-26:
    # "Stop being so anal."
    def test_section_and_plan_only_go_together(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--section", "GEO", "--plan-only"])
        self.assertEqual(0, stopped.exception.code)
        self.assertEqual("GEO", entry.call_args.kwargs["section"])
        self.assertTrue(entry.call_args.kwargs["confirmation_only"])
        self.assertIsNone(entry.call_args.kwargs["after_confirmation"])
        self.assertFalse(entry.call_args.kwargs["whole_run"])

    def test_the_section_page_of_plan_only_confirms_and_stops(self):
        ask, lines = self.answers("yes")
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=refuse):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=None, proposal_only=True,
                confirmation_only=True, section="GEO")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(plan_page.PLAN_ONLY_LINE, text)
        self.assertIn("find the GEO sources", text)
        self.assertIn(plan_page.PLAN_ONLY_PROMPT.format(name=self.survey.name)
                      + "yes", lines)
        # The yes saves the dataset and builds no payload.
        self.assertTrue((self.work / "plan.json").is_file())
        self.assertFalse((self.work / "payloads").exists())
        # A page of one section with no --plan-only keeps its own prompt.
        tasks = plan_page.PlanTasks(self.survey, plan_page.DEFAULT_SCHEMA)
        page = plan_page.PlanPage(plan_page.Screen(say=[].append), tasks,
                                  self.survey.name, proposal_only=True,
                                  section="GEO")
        self.assertIn("Type yes to build the GEO payload", page.prompt())

    def test_section_variables_of_geo(self):
        self.assertEqual(GEO, schema_catalog.section_variables("GEO"))
        self.assertEqual(GEO, schema_catalog.section_variables("geo"))
        self.assertIn("lstatus", schema_catalog.section_variables("LAB"))


if __name__ == "__main__":
    unittest.main()

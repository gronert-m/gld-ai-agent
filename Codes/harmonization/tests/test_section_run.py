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

import harmonize  # noqa: E402
import lstatus_pilot  # noqa: E402
import payload_builder  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import questionnaire_extract  # noqa: E402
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
                       "cache_key": None, "replies": []}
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
        self.record["opening"] = opening
        self.record["kind"] = opening["message_type"]
        calls = (self.script.find(opening)
                 if opening["message_type"] == "section_find_task"
                 else self.script.fill(opening))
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
        return lstatus_pilot._current_attempt(self.survey, self.payload(),
                                              variable=variable)

    def fills(self, script):
        return [item for item in script.sessions
                if item.get("kind") == "section_fill_task"]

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
        for variable in GEO:
            self.assertIn(f"GLD HARMONIZATION - TST_2024_LFS - {variable}", text)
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
        self.assertEqual(["ok    GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, "
                          "0 requests, "
                          "0 tokens"], lines)

    def test_a_rerun_starts_at_the_first_open_variable(self):
        code, _ = self.front_door(Script(), "yes", "a", None)
        self.assertEqual(2, code)
        code, lines = self.run_section(None, "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("TST_2024_LFS - subnatid1", text)
        self.assertIn("TST_2024_LFS - urban", text)

    def test_end_of_input_pauses_with_exit_2(self):
        code, lines = self.front_door(Script(), "yes", None)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("The GEO review is waiting for your decision.", text)
        # CHANGED (2026-09-30, B1 run loop): the end line counts unresolved
        # apart. Spec R6: "The counts keep unresolved apart from skipped."
        self.assertIn("GEO: 0 approved, 0 skipped, 0 unresolved, 2 open", text)

    # -- [s], no_source and failures ---------------------------------------

    def test_s_runs_one_small_fill_with_the_note(self):
        script = Script()
        code, lines = self.front_door(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        fills = self.fills(script)
        self.assertEqual(2, len(fills))
        small = fills[1]["opening"]
        self.assertEqual(NOTE, small["human_review_feedback"])
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in small["tasks"]["variables"]])
        self.assertEqual(["Region"], [column["variable"] for column
                                      in small["evidence"]["columns"]])
        task = json.loads((self.current("subnatid1") / "task.json").read_text())
        self.assertEqual(NOTE, task["human_review_feedback"])
        self.assertNotIn("revision_of", task)
        self.assertIn("Revised subnatid1 proposal received", "\n".join(lines))

    def test_s_on_a_no_source_card_runs_with_an_empty_slice(self):
        script = Script()
        script.no_source = {"urban"}
        code, lines = self.front_door(script, "yes", "a", "s", NOTE,
                                      "k")
        self.assertEqual(0, code, "\n".join(lines))
        small = self.fills(script)[1]["opening"]
        self.assertEqual(["urban"],
                         [task["variable"] for task in small["tasks"]["variables"]])
        self.assertEqual([], small["evidence"]["columns"])
        self.assertTrue(small["evidence"]["columns_shown"].startswith(
            "columns shown: 0 of "))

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
        code, lines = self.front_door(script, "yes", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("The GEO find gave no valid result. Its variables get "
                      "unresolved cards.", text)
        self.assertEqual([], self.fills(script))
        for variable in GEO:
            task = json.loads((self.current(variable) / "task.json").read_text())
            self.assertEqual("find_failed", task["origin"])
        self.assertIn("the find failed, so no fill ran", text)
        self.assertIn("GEO: 0 approved, 0 skipped, 2 unresolved, 0 open", text)

    def test_s_on_a_find_failed_card_runs_the_find_again(self):
        # Added (2026-09-30, B1 run loop). The first find fails, and [s] on
        # the first card runs the find again. The second find is valid, so
        # one small fill runs for subnatid1 with the note.
        script = Script()
        finds = []

        def find(opening):
            finds.append(opening)
            if len(finds) == 1:
                return [("submit_section_find", {"questions": [], "shortlist": {}})]
            script.find_calls = None
            return script.find(opening)

        script.find_calls = find
        code, lines = self.front_door(script, "yes", "s", NOTE, "a", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, len(finds))
        fills = self.fills(script)
        self.assertEqual(1, len(fills))
        self.assertEqual(NOTE, fills[0]["opening"]["human_review_feedback"])
        self.assertIn("subnatid1 approved", text)
        task = json.loads((self.current("urban") / "task.json").read_text())
        self.assertEqual("find_failed", task["origin"])

    def test_a_second_failed_find_gives_a_new_find_failed_card(self):
        # Added (2026-09-30, B1 run loop): the other direction. [s] runs the
        # find again, it fails again, and the card is a new find_failed card.
        script = Script()
        script.find_calls = lambda opening: [("submit_section_find", {
            "questions": [], "shortlist": {}})]
        code, lines = self.front_door(script, "yes", "s", NOTE, "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, text.count("The GEO find gave no valid result."
                                       " Its variables get unresolved cards."))
        self.assertEqual([], self.fills(script))
        attempts = sorted((self.work / "variables" / "subnatid1" / "attempts")
                          .iterdir())
        self.assertEqual(2, len(attempts))
        self.assertTrue(all("find-failed" in path.name for path in attempts))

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
        self.assertEqual(1, len(lines))

    # -- resume rules ------------------------------------------------------

    def test_a_saved_retry_resumes_as_one_small_fill(self):
        def stopping_fill(*args, review_feedback=None, **options):
            # A Ctrl-C after retry.json and before the new attempt exists.
            if review_feedback is not None:
                raise KeyboardInterrupt
            return section_session.run_section_fill(*args, **options)

        code, lines = self.run_section(Script(), "s", NOTE, fill=stopping_fill)
        self.assertEqual(130, code, "\n".join(lines))
        first = self.current("subnatid1")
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
        self.assertIn("TST_2024_LFS - urban", "\n".join(lines))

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
        self.assertIn("questionnaire  Labor Form.pdf", text)

    def test_the_end_line_sums_every_session(self):
        script = Script(tokens=(3000, 250))
        code, lines = self.front_door(script, "yes", "s", NOTE, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(3, sum(item["requests"] for item in script.sessions))
        # CHANGED (2026-09-30, B1 run loop): the end line counts unresolved
        # apart. Spec R6: "The counts keep unresolved apart from skipped."
        self.assertIn("GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, 3 requests, "
                      "9,750 tokens", "\n".join(lines))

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
        script = Script()
        script.proposals["subnatid1"] = lambda: copy_proposal(
            column="respondent_name", conversion="identity")
        code, lines = self.front_door(script, *self.FULL)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("copy respondent_name to subnatid1 (identity)", text)
        for value in ("Alice", "Bob"):
            self.assertNotIn(value, text)
            for path in self.work.rglob("*"):
                if path.is_file():
                    self.assertNotIn(value.encode(), path.read_bytes(), str(path))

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
        plain: list[str] = []
        lstatus_page = plan_page.PlanPage(plan_page.Screen(say=plain.append), tasks,
                                          "TST_2024_LFS", proposal_only=True)
        lstatus_page.show()
        self.assertIn("propose lstatus", "\n".join(plain))
        self.assertNotIn("GEO", "\n".join(plain))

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

    def test_section_and_plan_only_are_refused(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry, \
                mock.patch("sys.stderr"):
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--section", "GEO", "--plan-only"])
        self.assertEqual(2, stopped.exception.code)
        entry.assert_not_called()

    def test_section_variables_of_geo(self):
        self.assertEqual(GEO, schema_catalog.section_variables("GEO"))
        self.assertEqual(GEO, schema_catalog.section_variables("geo"))
        self.assertIn("lstatus", schema_catalog.section_variables("LAB"))


if __name__ == "__main__":
    unittest.main()

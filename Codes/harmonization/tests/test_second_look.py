"""The user lens and the second look after each fill (second_look.py, the
hook of section_run.run_agent, the NOTES lines of proposal_review, the card
log event, the request ceilings and the plan page).

Added (2026-10-28, second look). Owner, 2026-10-28: "Yes, good Lets try to do
everything" and "Ok so all defaults, with the caveat that some of them are
more general than you made it sound." The design is
gld-designs/second-look/DESIGN-2.md with the owner's answers and his
procedure for an ILOSTAT gap: the total, the recreation, and the cause (a
valid inclusion or an assumption or a definition).

Every survey row, weight, age, code, label, question, page, ILOSTAT count and
reason here is invented. The whole-run tests use the invented survey of
run_fixtures with 420 invented people. A scripted model answers every
session, so no test makes a model call or a network call. (C) marks an
assertion that a check catches the fault, (W) an assertion that correct work
gets through.
"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import card_log  # noqa: E402
import draft_results as dr  # noqa: E402
import ls_fixtures as lsf  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import second_look as sl  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare as sc  # noqa: E402
import survey_run  # noqa: E402
import template_adapter as adapter  # noqa: E402
import test_draft_results as tdr  # noqa: E402

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a second look test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def no_web(*_args, **_kwargs):
    raise AssertionError("a second look test opened the web")


# ---------------------------------------------------------------------------
# the invented survey of 420 people
# ---------------------------------------------------------------------------

NAN = float("nan")
# A respondent value that must never leave the data: the name of every
# invented person, and the digit code of every row.
SENTINEL = "Quintavius Zorbanek"
DIGITS = "Q7Z"
# The invented groups: (people, q_work, q_search, q_avail, q_wait,
# nso_status, age, weight).
GROUPS = (
    (200, 1, NAN, NAN, NAN, 1.0, 30, 1000.0),   # employed
    (40, 2, 1.0, 1.0, NAN, 2.0, 30, 1000.0),    # searched and available
    (60, 2, 2.0, 2.0, 1.0, 2.0, 30, 1000.0),    # wait to start a job found
    (100, 2, 2.0, 2.0, 2.0, 3.0, 30, 1000.0),   # outside the labor force
    (20, NAN, NAN, NAN, NAN, NAN, 8, 500.0),    # children, outside the scope
)
ROWS = sum(group[0] for group in GROUPS)
# Urban_Rural: 1 urban, 2 rural, 3 other (5 people) and 9 not stated (40
# people). The urban recode of the fill maps 1 and 2 only.
URBAN = [1] * 300 + [2] * 75 + [3] * 5 + [9] * 40


def columns(groups=GROUPS) -> dict:
    """The invented columns of ``groups`` (Added 2026-10-28: the groups are
    an argument, so a case can plant other groups of 420 people)."""
    found = {name: [] for name in ("q_work", "q_search", "q_avail", "q_wait",
                                   "nso_status", "age", "weight")}
    for people, work, search, avail, wait, nso, age, weight in groups:
        for name, value in (("q_work", work), ("q_search", search), ("q_avail", avail),
                            ("q_wait", wait), ("nso_status", nso), ("age", age),
                            ("weight", weight)):
            found[name] += [value] * people
    return found


class BigBuilder(rf.payload_fixtures.PayloadBuilderTests):
    """The payload fixture with 420 invented people in place of 4. It holds
    the tests of its parent, which this module does not run again."""

    __test__ = False
    # The invented groups of the frame (BigRunCase.GROUPS sets them).
    groups = GROUPS

    def frame(self, *, duplicate_key: bool = False) -> pd.DataFrame:
        held = columns(self.groups)
        return pd.DataFrame({
            "hhid": [index // 2 + 1 for index in range(ROWS)],
            "pid": [index % 2 + 1 for index in range(ROWS)],
            "respondent_name": [SENTINEL] * ROWS,
            "digit_code": [DIGITS] * ROWS,
            "q_work": held["q_work"],
            "age": held["age"],
            "weight": held["weight"],
        })


EXTRA = {
    "Region": [index % 3 + 1 for index in range(ROWS)],
    "Urban_Rural": URBAN,
    "q_search": columns()["q_search"],
    "q_avail": columns()["q_avail"],
    "q_wait": columns()["q_wait"],
    "nso_status": columns()["nso_status"],
}
EXTRA_LABELS = {
    "Region": "Region of residence", "Urban_Rural": "Type of settlement",
    **lsf.EXTRA_LABELS, "q_wait": "Waiting to start a job already found",
}
EXTRA_VALUE_LABELS = {
    "Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
    "Urban_Rural": {1: "Urban", 2: "Rural", 3: "Other", 9: "Not stated"},
    **lsf.EXTRA_VALUE_LABELS, "q_wait": {1: "Yes", 2: "No"},
}


def weight_retained() -> dict:
    from test_weight_card import weight_retained as found  # noqa: PLC0415

    return found()


def fill_lstatus(opening: dict) -> dict:
    """The lstatus of the fill: the three routes of the parity proposal.
    The people who wait to start a job answer no to the search question,
    so the third route puts them outside the labor force."""
    return lsf.lstatus_proposal(lsf.document_of(opening))


def looked_lstatus(document_id: str, *, cite: bool = True) -> dict:
    """The lstatus of the second look: one more route before the outside
    route gives 2 (unemployed) to the people who wait to start a job (Q4 =
    1, q_wait). ``cite`` False cites only a GLD rule for the new route."""
    proposal = lsf.lstatus_proposal(document_id)
    proposal["evidence"] += [
        {"id": "e-q4", "kind": "questionnaire", "reference": f"{document_id}:Q4",
         "page": 1, "quote": None},
        {"id": "e-wait", "kind": "profile", "reference": "q_wait", "page": None,
         "quote": None},
        {"id": "e-rule", "kind": "gld_rule", "reference": "GLD lstatus rule",
         "page": None, "quote": None},
    ]
    proposal["sources"].append({"id": "q_wait", "kind": "raw_answer", "missing_codes": []})
    proposal["questions"].append({
        "id": "Q4", "document_id": document_id, "printed_id": "Q4", "page": 1,
        "text_en": "Are you waiting to start a job that you already found?",
        "wording": "original_english", "response_type": "single_choice",
        "options": [{"code": 1, "text_en": "Yes"}, {"code": 2, "text_en": "No"}],
        "universe": "Household members aged 10 and over",
        "routing": "Asked if Q2 = No", "applies_if": lsf.test_of("Q2", 2),
        "reference_period": "Last four weeks", "evidence_refs": ["e-q4"]})
    proposal["bindings"].append({
        "question_id": "Q4", "status": "matched", "source_ids": ["q_wait"],
        "code_map": [{"question_code": code, "source_id": "q_wait",
                      "stored_codes": [code]} for code in (1, 2)],
        "explanation": "The invented column stores the printed answers."})
    when = {"all": [lsf.test_of("Q1", 2), lsf.test_of("Q4", 1)]}
    route = {"when": copy.deepcopy(when), "questionnaire_when": copy.deepcopy(when),
             "label": "unemployed, waits to start",
             "assign": {"variable": "lstatus", "value": 2},
             "evidence_refs": ["e-q4", "e-wait"] if cite else ["e-rule"],
             "explanation": "A person who waits to start a job found is unemployed."}
    proposal["construction"]["routes"].insert(2, route)
    return proposal


def ilostat_cache(*, population: int = 400_000) -> dict:
    """The invented ILOSTAT counts of 2024: 200,000 employed, 100,000
    unemployed, a labor force of 300,000 and ``population`` people aged 15
    and older. The fill gives 40,000 unemployed (a rate of 16.7 against
    33.3)."""
    return tdr.lstatus_cache(2024, employed=200_000, unemployed=100_000,
                             labor_force=300_000, population=population)


class LookRunner(rf.ScriptedRunner):
    """The scripted runner of run_fixtures, with the lens and the second
    look. Each of their requests runs through the real dispatch and the
    observer, until the session stops or the script has no more requests."""

    def __init__(self, script, dispatch, observer, tools):
        super().__init__(script, dispatch, observer)
        self.record["tools"] = [tool.get("name") for tool in tools]

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        kind = opening.get("message_type")
        if kind not in (sl.LENS_TASK, sl.LOOK_TASK):
            return super().run_turn(text, retry_text=retry_text)
        self.record["openings"].append(opening)
        if self.record["opening"] is None:
            self.record["opening"] = opening
            self.record["kind"] = kind
            self.record["section"] = opening.get("section")
        if self.script.lens_fault and kind == sl.LENS_TASK:
            raise KeyError("an invented fault of the scripted lens")
        if self.script.look_fault and kind == sl.LOOK_TASK:
            raise KeyError("an invented fault of the scripted second look")
        answer = self.script.lens if kind == sl.LENS_TASK else self.script.look
        for calls in answer(opening):
            if self.should_stop is not None and self.should_stop():
                break
            if self.max_requests is not None and self.record["requests"] >= self.max_requests:
                break
            self.record["requests"] += 1
            outcomes = []
            for name, arguments in calls:
                self.record["replies"].append(json.loads(str(self.dispatch(name, arguments))))
                outcomes.append("dispatched")
            self.observer({"request_no": self.record["requests"], "status": "completed",
                           "input_tokens": self.script.tokens[0],
                           "output_tokens": self.script.tokens[1],
                           "tool_calls": [name for name, _ in calls], "outcomes": outcomes,
                           "empty_reply": False, "elapsed_seconds": 0.1})
        return "done"


class LookScript(rf.RunScript):
    """The scripted model of the whole run, with the lens and the second
    look. ``flags`` maps an agent to its lens flags. ``look_with(opening)``
    gives the requests of a second look; by default it keeps each variable
    with the cause no_fix."""

    def __init__(self, **options):
        super().__init__(**options)
        self.find_columns.update({"weight": ["weight"], "urban": ["Urban_Rural"]})
        self.proposals.update({"weight": lambda _opening: weight_retained(),
                               "lstatus": fill_lstatus})
        self.flags: dict[str, list[dict]] = {}
        self.lens_requests: dict[str, list[list]] = {}
        self.look_with = None
        self.lens_fault = False
        self.look_fault = False

    def lens(self, opening):
        section = opening["section"]
        if section in self.lens_requests:
            return self.lens_requests[section]
        return [[(sl.LENS_TOOL, {"flags": list(self.flags.get(section, []))})]]

    def look(self, opening):
        if self.look_with is not None:
            return self.look_with(opening)
        return [[keep(entry["variable"], sl.NO_FIX) for entry in
                 opening["second_look"]["variables"]]]

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        runner = LookRunner(self, dispatch, observer, tools)
        runner.record["system"] = system
        return runner

    factory.second_look = True

    def sessions_of(self, kind):
        return [item for item in self.sessions if item.get("kind") == kind]


def flat(text: str) -> str:
    """The screen text with each fold and each NOTES bullet joined."""
    return " ".join(text.replace("*", " ").split())


def keep(variable, cause, reason="The invented documents give no other coding."):
    return (sl.KEEP_TOOL, {"variable": variable, "reason": reason, "cause_kind": cause})


def document_of(opening):
    return opening["shared_payload"]["questionnaires"]["documents"][0]["id"]


def submit(variable, proposal, **fields):
    return ("submit_variable_proposal", {"variable": variable, "proposal": proposal,
                                         **fields})


def others(opening, variable):
    """Keep each flagged variable of the opening other than ``variable``."""
    return [keep(entry["variable"], sl.NO_FIX)
            for entry in opening["second_look"]["variables"]
            if entry["variable"] != variable]


class BigRunCase(rf.RunCase):
    """The whole run of the invented survey of 420 people, with an invented
    ILOSTAT cache and the run context of the benchmarks."""

    POPULATION = 400_000
    GROUPS = GROUPS

    def cache(self) -> dict:
        """The invented ILOSTAT cache of the case."""
        return ilostat_cache(population=self.POPULATION)

    def setUp(self):
        self.case = BigBuilder(methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        # Added (2026-10-28): a case can plant other groups of 420 people.
        self.case.groups = self.GROUPS
        held = columns(self.GROUPS)
        extra = {**EXTRA, **{name: held[name] for name in
                             ("q_search", "q_avail", "q_wait", "nso_status")}}
        self.case.plant(extra_columns=extra, extra_labels=EXTRA_LABELS,
                        extra_value_labels=EXTRA_VALUE_LABELS)
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / rf.payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / benchmarks.CACHE_NAME).write_text(
            json.dumps(self.cache()), encoding="utf-8")
        bt.clear()
        self.addCleanup(bt.clear)
        bt.register(bt.RunContext(survey=self.survey, folder=self.work, country="TST",
                                  year=2024, lookups=True, opener=no_web))

    def run_all(self, script):
        ask, lines, held = self.answers(*rf.card_answers(script))
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=script.factory)
        return code, lines, held

    def current(self, variable: str) -> Path:
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text(encoding="utf-8"))
        return self.work / pointer["attempt_ref"]

    def record(self, variable: str) -> dict | None:
        return review.second_look_record(self.current(variable))

    def notes(self, variable: str) -> list[str]:
        return [str(note) for note in review.second_look_lines(self.current(variable))]

    def events(self) -> list[dict]:
        path = card_log.log_path(self.survey)
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("event") == "second_look"]

    def everything(self, script, lines) -> str:
        """Every opening and reply of the lens and the second look, every
        screen line, every second-look.json and every card-log line."""
        parts = ["\n".join(lines)]
        for item in script.sessions:
            if item.get("kind") in (sl.LENS_TASK, sl.LOOK_TASK):
                parts.append(json.dumps(item["openings"]))
                parts.append(json.dumps(item["replies"]))
        for path in self.work.rglob(sl.RECORD_FILE):
            parts.append(path.read_text(encoding="utf-8"))
        log = card_log.log_path(self.survey)
        if log.is_file():
            parts.append(log.read_text(encoding="utf-8"))
        return "\n".join(parts)


# ---------------------------------------------------------------------------
# the owner's procedure for an ILOSTAT gap, in the whole run
# ---------------------------------------------------------------------------


class TheValidInclusionTests(BigRunCase):
    """Case a: unemployment far below ILOSTAT of the same year, equal
    totals, and a skip route that the fill missed."""

    def script(self, *, cite=True):
        script = LookScript()

        def look(opening):
            names = [entry["variable"] for entry in opening["second_look"]["variables"]]
            if "lstatus" not in names:
                return [others(opening, None)]
            return [[submit("lstatus", looked_lstatus(document_of(opening), cite=cite),
                            reason_for_change=("Route 3 gives 2 to the people who wait "
                                               "to start a job (Q4 = 1, page 1)."),
                            cause=("Q4 skips the search question for people who wait to "
                                   "start a job, and the fill put them outside."),
                            cause_kind=sl.VALID_INCLUSION),
                     *others(opening, "lstatus")]]

        script.look_with = look
        return script

    def test_the_second_look_adds_the_route_and_code_computes_the_new_rate(self):
        script = self.script()
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        looks = script.sessions_of(sl.LOOK_TASK)
        ls_look = [item for item in looks if item["section"] == "LS"]
        # (C) The ILOSTAT gap of lstatus starts one second look of LS.
        self.assertEqual(1, len(ls_look))
        part = ls_look[0]["opening"]["second_look"]
        entry = next(item for item in part["variables"] if item["variable"] == "lstatus")
        gap = next(item for item in entry["triggers"] if item["kind"] == dr.ILOSTAT_GAP)
        rate = next(row for row in gap["rows"] if row["key"] == "unemployment_rate")
        self.assertEqual((16.7, 33.3, -16.7, 0.3), (rate["ours"], rate["ilostat"],
                                                    rate["gap"], rate["limit"]))
        self.assertIn("The limit is 0.3 points", rate["year_line"])
        # (W) Step 1: the totals are equal, and the opening says so.
        self.assertEqual(["equal"], [check["status"] for check in gap["totals"]])
        # (W) The submit reply gives the new rate, computed by code, and no
        # gap row is left above the limit.
        accepted = next(reply for reply in ls_look[0]["replies"]
                        if reply.get("status") == "accepted"
                        and reply.get("variable") == "lstatus")
        shares = {row["key"]: row["ours"] for row in accepted["draft"]["ilostat"]["rows"]
                  if row["kind"] == "rate"}
        self.assertEqual({"unemployment_rate": 33.3, "employment_to_population": 50.0,
                          "labor_force_participation": 75.0}, shares)
        self.assertEqual([], accepted["draft"]["ilostat"]["gaps"])
        self.assertEqual(["equal"], [check["status"] for check in
                                     accepted["draft"]["total_checks"]])
        codes = {row["code"]: row["share"] for row in accepted["draft"]["result"]["codes"]}
        self.assertEqual({1: 50.0, 2: 25.0, 3: 25.0}, codes)
        # (W) The new attempt is the current attempt of lstatus, and it
        # names the attempt of the fill.
        attempt = self.current("lstatus")
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
        self.assertEqual(sl.LOOK_AGENT, task["agent"])
        self.assertIn("revision_of", task)
        self.assertTrue((attempt.parent / task["revision_of"] / "proposal.json").is_file())
        # (W) NOTES: the flag with the verdict, the kind of cause, the
        # change, before and after, and the total check.
        notes = self.notes("lstatus")
        # CHANGED (2026-10-28, second look follow-up): the words of the card
        # lines are plain now (owner: "Avoid ai sounding comments or prose.").
        # It asserted "second look changed this card: aligned with ILOSTAT".
        # CHANGED (2026-11-14, ILO approach): a change for a valid inclusion
        # of an ILOSTAT gap uses the ILO approach, so the line ends with
        # SECOND_LOOK_ILO_USED. It asserted the line with the verdict only.
        self.assertEqual(review.SECOND_LOOK_CHANGE + ": " + sl.VERDICT_ALIGNED + "; "
                         + review.SECOND_LOOK_ILO_USED, notes[0])
        self.assertEqual("changed on a second look: now matches ILOSTAT; the ILO approach "
                         "agrees with the GLD definition", notes[0])
        self.assertIsInstance(review.second_look_lines(attempt)[0], review.FlagNote)
        # It asserted "cause: a valid inclusion that the second look added".
        self.assertTrue(any(note.startswith("cause: " + review.SECOND_LOOK_CAUSES[
            sl.VALID_INCLUSION]) for note in notes))
        self.assertTrue(any(note.startswith("change: Route 3 gives 2") for note in notes))
        # It asserted a line that starts "total: our people aged 15 and older"
        # and holds "equal". Code hides our count here, because another count
        # of the drafts differs from it by fewer than 30 people.
        self.assertIn("total: ours and ILOSTAT 2024 are equal within 0.1% for the people "
                      "aged 15 and older", notes)
        found = next(note for note in notes if note.startswith("found: "))
        # It asserted "unemployment rate is 16.7, and ILOSTAT 2024 gives 33.3".
        self.assertIn("unemployment rate is 16.7 against 33.3 in ILOSTAT 2024, a gap of "
                      "-16.7 points (limit 0.3).", found)
        # (W) The new route cites a question and a data fact, so no flag.
        self.assertFalse(any(review.SECOND_LOOK_UNCITED in note for note in notes))
        # (W) The card shows the NOTES lines, first in the block.
        card = text[text.index("Labour (LS) 2/3"):]
        self.assertIn("changed on a second look: now matches ILOSTAT", card)
        # (W) The COMPARE block of the card shows the column "before".
        self.assertIn(sc.BEFORE_LINE, card[:card.index("[a] approve")])
        # (W) One card-log event for each flagged variable, here lstatus.
        events = [event for event in self.events() if event["variable"] == "lstatus"]
        self.assertEqual(1, len(events))
        self.assertEqual(("changed", ["ilostat_gap"]),
                         (events[0]["payload"]["outcome"], events[0]["payload"]["triggers"]))
        self.assertGreaterEqual(events[0]["payload"]["cost"]["requests"], 1)
        # (W) The screen lines of the run.
        self.assertIn("LS second look on lstatus", text)
        self.assertIn("LS second look: 1 changed, 0 kept", text)
        # (W) The second look sets no mark of a person.
        proposal = review._accepted_proposal(attempt)
        self.assertFalse(schema_catalog.person_parts(proposal))
        # (W) [s] on the card gets the fact second_look, with the fill's
        # proposal, so the talk can give the fill's version back. The
        # ILOSTAT table of the draft stays out of the fact.
        facts = review.conversation_facts(attempt)
        look = facts["second_look"]
        self.assertEqual("changed", look["outcome"])
        self.assertNotIn("before_ilostat", look)
        self.assertEqual(3, len(look["fill_proposal"]["construction"]["routes"]))
        self.assertEqual(4, len(facts["proposal"]["construction"]["routes"]))
        # (C) A card with no second look has no such fact.
        self.assertNotIn("second_look", review.conversation_facts(self.current("urban")))

    def test_a_new_route_with_no_question_or_data_fact_gets_the_flag(self):
        script = self.script(cite=False)
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        notes = self.notes("lstatus")
        # (C) The new route cites a GLD rule only: one flag, no refusal.
        self.assertIn(review.SECOND_LOOK_UNCITED + ": route 3", notes)
        self.assertEqual(sl.LOOK_AGENT, json.loads(
            (self.current("lstatus") / "task.json").read_text())["agent"])

    def test_no_text_holds_a_respondent_value_and_no_small_code_has_a_count(self):
        script = self.script()
        script.flags = {"GEO": [{"variable": "urban",
                                 "reason": "Codes 3 and 9 of Urban_Rural go to missing."}]}
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        everything = self.everything(script, lines)
        # (C) The name and the digit code of the invented people are in the
        # data, and no opening, reply, record, card line or log line has them.
        self.assertNotIn(SENTINEL, everything)
        self.assertNotIn(DIGITS, everything)
        for path in self.work.rglob("proposal.json"):
            self.assertNotIn(SENTINEL, path.read_text(encoding="utf-8"))
        # (C) The lens lists code 9 of Urban_Rural with its 40 people, and
        # code 3 of 5 people with no count.
        lens = next(item for item in script.sessions_of(sl.LENS_TASK)
                    if item["section"] == "GEO")
        result = next(item for item in lens["opening"]["lens"]["results"]
                      if item["variable"] == "urban")
        codes = {item["code"]: item["people"] for item in result["codes_to_missing"]}
        self.assertEqual({"9": 40, "3": None}, codes)
        # (C) No count or share below 30 people in any lens result.
        urban = next(item for item in lens["opening"]["lens"]["results"]
                     if item["variable"] == "urban")["result"]
        self.assertEqual({1: 300_000, 0: 75_000},
                         {row["code"]: row["count"] for row in urban["codes"]})
        for session in script.sessions_of(sl.LENS_TASK) + script.sessions_of(sl.LOOK_TASK):
            for match in re.finditer(r'"people": (\d+)', json.dumps(session["openings"])):
                self.assertGreaterEqual(int(match.group(1)), dr.MIN_PEOPLE)
        # (W) The do-file notes of the second look name no agent and no
        # person.
        for line in adapter._note_lines(review._accepted_proposal(self.current("lstatus"))):
            for words in ("second look", "agent", "reviewer", "you"):
                self.assertNotIn(words, line.lower())


class TheDefinitionTests(BigRunCase):
    """Case b: the same gap, and the cause is a definition of ILOSTAT."""

    def test_the_coding_stays_and_the_card_and_the_do_file_get_the_flag_and_the_note(self):
        script = LookScript()
        reason = ("ILOSTAT counts the people who wait to start a job as unemployed, and "
                  "the GLD coding of this survey keeps them outside.")

        def look(opening):
            return [[keep("lstatus", sl.DEFINITION, reason), *others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        attempt = self.current("lstatus")
        proposal = review._accepted_proposal(attempt)
        fill = review._accepted_proposal(attempt.parent / self.record("lstatus")["fill_attempt"])
        # (W) The coding stays: the construction is the construction of the
        # fill, and code adds one limitation only.
        self.assertEqual(fill["construction"], proposal["construction"])
        self.assertEqual(len(fill["limitations"]) + 1, len(proposal["limitations"]))
        note = proposal["limitations"][-1]["issue"]
        self.assertIn("the ILOSTAT figure for", note)
        self.assertIn("difference in definitions or assumptions", note)
        self.assertIn(reason.rstrip("."), note)
        # (W) The do-file writes the limitation as a note, with no agent.
        block = adapter._note_lines(proposal)
        self.assertTrue(any("ILOSTAT" in line for line in block))
        self.assertFalse(any("second look" in line.lower() for line in block))
        # (W) The card has the flag of the keep, with the cause.
        notes = review.second_look_lines(attempt)
        self.assertIsInstance(notes[0], review.FlagNote)
        # CHANGED (2026-10-28, second look follow-up): the words of the card
        # lines are plain now (owner: "Avoid ai sounding comments or prose.").
        # It asserted "second look kept this card: ILOSTAT counts" and
        # "(real difference)".
        self.assertTrue(str(notes[0]).startswith("kept on a second look: ILOSTAT counts"))
        self.assertIn(f"({sl.VERDICT_REAL})", str(notes[0]))
        # It asserted "cause: an assumption or a definition of ILOSTAT". The
        # keep has an ILOSTAT gap and a do-file note, so the line says both.
        self.assertIn("cause: a definition or an assumption of ILOSTAT that our coding "
                      "does not use. The do-file notes it", [str(item) for item in notes])
        # (W) The card shows the note as a "limit" line.
        self.assertIn("limit " + note, flat(text))
        self.assertEqual("kept", self.record("lstatus")["outcome"])


class TheTotalTests(BigRunCase):
    """Case c: our people aged 15 and older differ from the ILOSTAT
    population, so the second look changes no category."""

    POPULATION = 500_000

    def test_the_total_gap_gives_a_flag_and_no_category_moves(self):
        script = LookScript()
        seen = []

        def look(opening):
            seen.append(opening)
            return [[keep("lstatus", sl.TOTAL_GAP,
                          "Our people aged 15 and older are 20% below the ILOSTAT "
                          "population, so the weights can cause the gap."),
                     *others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        entry = next(item for opening in seen for item in opening["second_look"]["variables"]
                     if item["variable"] == "lstatus")
        gap = next(item for item in entry["triggers"] if item["kind"] == dr.ILOSTAT_GAP)
        # (C) Step 1 says that the totals differ, and no count row starts
        # the trigger with a different total.
        self.assertEqual(["different"], [check["status"] for check in gap["totals"]])
        self.assertEqual([], [row for row in gap["rows"] if row["kind"] == "count"])
        # (W) No new attempt: the current attempt is the fill's attempt, and
        # its record holds the keep.
        attempt = self.current("lstatus")
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
        self.assertNotEqual(sl.LOOK_AGENT, task.get("agent"))
        notes = review.second_look_lines(attempt)
        self.assertIsInstance(notes[0], review.FlagNote)
        total = next(item for item in notes if str(item).startswith("total: "))
        self.assertIsInstance(total, review.FlagNote)
        # CHANGED (2026-10-28, second look follow-up): plain words. It asserted
        # "differ from the ILOSTAT population aged 15 and older of 2024".
        self.assertIn("ours and ILOSTAT 2024 differ by more than 0.1% for the people aged "
                      "15 and older", str(total))


class TheImpliedAnswerTests(BigRunCase):
    """Case d: a skip that implies the answer of a group, on lstatus (a
    variable other than literacy)."""

    def test_the_implied_value_gets_a_flag_and_a_note(self):
        script = LookScript()

        def look(opening):
            if "lstatus" not in [item["variable"]
                                 for item in opening["second_look"]["variables"]]:
                return [others(opening, None)]
            return [[submit("lstatus", looked_lstatus(document_of(opening)),
                            reason_for_change="Route 3 gives 2 to the people that Q2 skips "
                                              "when Q4 = 1 (page 1).",
                            cause="The search question skips the people who wait to "
                                  "start a job, so the survey assumes their search",
                            cause_kind=sl.IMPLIED_ANSWER),
                     *others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        proposal = review._accepted_proposal(self.current("lstatus"))
        # (W) The proposal of the second look added no limitation, so code
        # adds the note of the implied value.
        issue = proposal["limitations"][-1]["issue"]
        self.assertTrue(issue.startswith("Coded from the skip pattern, not from an "
                                         "answer"))
        self.assertTrue(any(line.startswith("* Note: Coded from the skip pattern")
                            for line in adapter._note_lines(proposal)))
        notes = self.notes("lstatus")
        # CHANGED (2026-10-28, second look follow-up): the words of the card
        # lines are plain now (owner: "Avoid ai sounding comments or prose.").
        # It asserted "second look changed this card" and "cause: an answer
        # that the survey implies".
        self.assertTrue(notes[0].startswith(review.SECOND_LOOK_CHANGE))
        self.assertTrue(any(note.startswith("cause: " + review.SECOND_LOOK_CAUSES[
            sl.IMPLIED_ANSWER])
                            for note in notes))
        self.assertIn("limit " + issue, flat(text))

    def test_a_new_limitation_of_the_proposal_gets_no_second_note(self):
        # The other direction: a proposal that writes its own limitation.
        proposal = looked_lstatus("doc")
        proposal["limitations"] = [{"affected_refs": [], "issue": "Route 3 skips Q2.",
                                    "needed_evidence": "The skip of Q2."}]
        found = sl.with_implied_note(proposal, lsf.lstatus_proposal("doc"), "a cause")
        self.assertEqual(proposal["limitations"], found["limitations"])
        bare = sl.with_implied_note(looked_lstatus("doc"), lsf.lstatus_proposal("doc"), None)
        self.assertEqual(1, len(bare["limitations"]))

    def test_a_repaired_implied_answer_keeps_the_note(self):
        """Added (2026-10-28, second look follow-up). The implied-answer submit
        is refused, and its repair replaces the limitations. The note of the
        implied value was lost, because only the submit added it."""
        script = LookScript()

        def look(opening):
            if "lstatus" not in [item["variable"]
                                 for item in opening["second_look"]["variables"]]:
                yield others(opening, None)
                return
            good = looked_lstatus(document_of(opening))
            broken = copy.deepcopy(good)
            broken["construction"]["routes"] = "every route"
            yield [submit("lstatus", broken,
                          reason_for_change="Route 3 gives 2 to the people that Q2 skips "
                                            "when Q4 = 1 (page 1).",
                          cause="The search question skips the people who wait to start "
                                "a job, so the survey assumes their search",
                          cause_kind=sl.IMPLIED_ANSWER)]
            record = next(item for item in reversed(script.sessions)
                          if item.get("kind") == sl.LOOK_TASK)
            base = record["replies"][-1]["base_revision"]
            yield [(sl.REPAIR_TOOL, {"variable": "lstatus", "base_revision": base, "patch": [
                       {"op": "replace", "path": "/construction/routes",
                        "value": good["construction"]["routes"]},
                       {"op": "replace", "path": "/limitations", "value": []}]}),
                   *others(opening, "lstatus")]

        script.look_with = look
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        look_session = next(item for item in script.sessions_of(sl.LOOK_TASK)
                            if item["section"] == "LS")
        statuses = [reply.get("status") for reply in look_session["replies"]]
        self.assertNotEqual("accepted", statuses[0])
        self.assertEqual("accepted", statuses[1])
        attempt = self.current("lstatus")
        self.assertEqual(sl.LOOK_AGENT, json.loads(
            (attempt / "task.json").read_text(encoding="utf-8"))["agent"])
        # (C) The repaired proposal holds the note of the implied value once,
        # and the do-file writes it.
        proposal = review._accepted_proposal(attempt)
        issues = [item["issue"] for item in proposal["limitations"]]
        self.assertEqual(1, sum(issue.startswith("Coded from the skip pattern") for issue
                                in issues), issues)
        self.assertTrue(any(line.startswith("* Note: Coded from the skip pattern")
                            for line in adapter._note_lines(proposal)))
        self.assertEqual(sl.IMPLIED_ANSWER, self.record("lstatus")["cause_kind"])


# Added (2026-10-28, second look follow-up): the owner's example of
# 2026-10-28, "an unemployment rate of 20% where ILOSTAT gives 4%", with the
# same total of the people aged 15 and older. The groups and the counts are
# invented: 200 employed, 50 who searched and are available, 150 outside the
# labor force and 20 children, so the fill gives 50,000 of 250,000 (20.0%).
HIGH_GROUPS = (
    (200, 1, NAN, NAN, NAN, 1.0, 30, 1000.0),   # employed
    (50, 2, 1.0, 1.0, NAN, 2.0, 30, 1000.0),    # searched and available
    (150, 2, 2.0, 2.0, 2.0, 3.0, 30, 1000.0),   # outside the labor force
    (20, NAN, NAN, NAN, NAN, NAN, 8, 500.0),    # children, outside the scope
)


# Added (2026-11-04, benchmark weights): the figure that code computes for the
# keep of the high unemployment case: 50,000 of 250,000 in the labor force,
# with the draft weight of the run (INVENTED), and the words of the share.
RECREATED_FIGURE = ("20.0% lstatus 2 among 1, 2, aged 15+, both sexes, with the draft "
                    "weight. Way: ")


class TheHighUnemploymentTests(BigRunCase):
    """Case h: our unemployment far above ILOSTAT of the same year (20% against
    4%), with equal totals. The second look records the recreation and the
    cause."""

    GROUPS = HIGH_GROUPS

    def cache(self) -> dict:
        # ILOSTAT 2024: 240,000 employed and 10,000 unemployed of a labor
        # force of 250,000 (4.0%), and 400,000 people aged 15 and older.
        return tdr.lstatus_cache(2024, employed=240_000, unemployed=10_000,
                                 labor_force=250_000, population=400_000)

    def test_a_rate_far_above_ilostat_reaches_the_second_look_with_its_cause(self):
        self.assertEqual(ROWS, sum(group[0] for group in HIGH_GROUPS))
        script = LookScript()
        seen = []
        reason = ("ILOSTAT counts a person with one hour of paid work in the week as "
                  "employed. The survey asks the main activity only, so such a person "
                  "answers no work.")
        # CHANGED (2026-11-04, benchmark weights): the keep names the share
        # and the way, and code computes the figure with the weight. The keep
        # typed "20.0% unemployed: ..." before. Owner, 2026-11-04: "Just do
        # the one weighted share tool for the agents."
        way = ("Q2 = 1 and Q3 = 1 among the labor force aged 15 and older. No question "
               "asks about one hour of work.")
        named = {"variable": "lstatus", "codes": [2], "among": [1, 2], "age_min": 15,
                 "way": way}
        recreated = RECREATED_FIGURE + way

        def look(opening):
            seen.append(opening)
            if "lstatus" not in [item["variable"]
                                 for item in opening["second_look"]["variables"]]:
                return [others(opening, None)]
            return [[(sl.KEEP_TOOL, {"variable": "lstatus", "reason": reason,
                                     "cause_kind": sl.DEFINITION, "recreated": named}),
                     *others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        # (C) The gap of 16 points starts the second look of LS, and the
        # totals are equal (step 1).
        entry = next(item for opening in seen for item in opening["second_look"]["variables"]
                     if item["variable"] == "lstatus")
        gap = next(item for item in entry["triggers"] if item["kind"] == dr.ILOSTAT_GAP)
        rate = next(row for row in gap["rows"] if row["key"] == "unemployment_rate")
        self.assertEqual((20.0, 4.0, 16.0, 0.3), (rate["ours"], rate["ilostat"],
                                                  rate["gap"], rate["limit"]))
        self.assertEqual(["equal"], [check["status"] for check in gap["totals"]])
        self.assertIn("LS second look on lstatus", text)
        self.assertIn("LS second look: 0 changed, 1 kept", text)
        # (W) The record holds the cause, the reason and the recreation.
        record = self.record("lstatus")
        self.assertEqual(("kept", sl.DEFINITION, reason, recreated),
                         (record["outcome"], record["cause_kind"], record["reason"],
                          record[sl.RECREATED]))
        # (W) The card: the flag of the keep, the gap, the recreated figure,
        # and the cause with the note.
        notes = [str(note) for note in self.notes("lstatus")]
        self.assertTrue(notes[0].startswith("kept on a second look: ILOSTAT counts"), notes)
        self.assertIn(f"({sl.VERDICT_REAL})", notes[0])
        found = next(note for note in notes if note.startswith("found: "))
        self.assertIn("unemployment rate is 20.0 against 4.0 in ILOSTAT 2024, a gap of "
                      "+16.0 points (limit 0.3).", found)
        self.assertIn("recreated: " + recreated, notes)
        self.assertIn("cause: " + review.SECOND_LOOK_DEFINITION[(True, True)], notes)
        self.assertLess(notes.index("recreated: " + recreated),
                        next(index for index, note in enumerate(notes)
                             if note.startswith("cause: ")))
        # (W) The coding stays, and the do-file gets the note of the
        # definition.
        attempt = self.current("lstatus")
        proposal = review._accepted_proposal(attempt)
        fill = review._accepted_proposal(attempt.parent / record["fill_attempt"])
        self.assertEqual(fill["construction"], proposal["construction"])
        self.assertTrue(any("ILOSTAT figure for 2024" in line
                            for line in adapter._note_lines(proposal)))
        # (W) The card log has the cause.
        events = [event for event in self.events() if event["variable"] == "lstatus"]
        self.assertEqual([("kept", sl.DEFINITION)],
                         [(event["payload"]["outcome"], event["payload"]["cause_kind"])
                          for event in events])
        # (W) No respondent value leaves the data.
        self.assertNotIn(SENTINEL, self.everything(script, lines))

    def test_a_keep_that_names_an_identifier_gets_no_recreated_figure(self):
        # Added (2026-11-04, benchmark weights, check round 1). The check of
        # the build found that the recreated line gave a weighted share of
        # any variable that the model named. A share of one person id told
        # the model whether that id was in the data, but weighted_shares
        # refuses such a variable. The line now follows the rule of the tool
        # (bt.code_share_refusal). The test above is the other direction: a
        # variable of codes gets its weighted figure. Owner, 2026-11-04: "Yes
        # please do the weights fix adn the spacing".
        script = LookScript()
        way = "an invented way"
        named = {"variable": "pid", "codes": ["invented-007"], "way": way}

        def look(opening):
            if "lstatus" not in [item["variable"]
                                 for item in opening["second_look"]["variables"]]:
                return [others(opening, None)]
            return [[(sl.KEEP_TOOL, {"variable": "lstatus", "reason": "An invented reason.",
                                     "cause_kind": sl.DEFINITION, "recreated": named}),
                     *others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        expected = ("no weighted figure (pid is not a variable of codes, so code gives no "
                    "share of its values). Way: " + way)
        # (C) The keep reply to the model, second-look.json and the card hold
        # the plain reason and no figure.
        replies = [reply for item in script.sessions_of(sl.LOOK_TASK)
                   for reply in item["replies"]
                   if reply.get("status") == "kept" and reply.get("variable") == "lstatus"]
        self.assertEqual([expected], [reply.get(sl.RECREATED) for reply in replies])
        self.assertEqual(expected, self.record("lstatus")[sl.RECREATED])
        self.assertIn("recreated: " + expected, self.notes("lstatus"))
        everything = self.everything(script, lines)
        self.assertNotIn("invented-007", everything)
        self.assertNotIn(SENTINEL, everything)


# ---------------------------------------------------------------------------
# the lens, the sessions and their stops in the whole run
# ---------------------------------------------------------------------------


class TheSessionTests(BigRunCase):
    """Cases e, f and g, the stops, and the tools of the session."""

    POPULATION = 400_000

    def test_a_lens_with_no_flag_starts_no_session_and_two_flags_start_one(self):
        script = LookScript()
        script.flags = {"LS": [{"variable": "icls_v",
                                "reason": "The ICLS version does not fit the survey year."}]}
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        lenses = script.sessions_of(sl.LENS_TASK)
        looks = script.sessions_of(sl.LOOK_TASK)
        # (W) One lens after each fill: SUR, DEM, GEO and LS fill here.
        self.assertEqual(["SUR", "DEM", "GEO", "LS"], [item["section"] for item in lenses])
        # (C) GEO: the lens flags nothing and code finds no trigger, so no
        # session starts, and the run says so in one dim line.
        self.assertNotIn("GEO", [item["section"] for item in looks])
        self.assertIn(sl.NOTHING_FLAGGED.format(agent="GEO"), text)
        # (C) LS: the gap of lstatus and the flag of icls_v start one
        # session with both variables, not two.
        ls_looks = [item for item in looks if item["section"] == "LS"]
        self.assertEqual(1, len(ls_looks))
        tasks = [task["variable"] for task in ls_looks[0]["opening"]["tasks"]["variables"]]
        self.assertEqual(["lstatus", "icls_v"], tasks)
        entry = next(item for item in ls_looks[0]["opening"]["second_look"]["variables"]
                     if item["variable"] == "icls_v")
        self.assertEqual([sl.LENS], [item["kind"] for item in entry["triggers"]])
        # (W) The lens judges the variables of its fill, and it sees every
        # variable of the agent with no document.
        self.assertEqual(["minlaborage", "lstatus", "icls_v"],
                         lenses[-1]["opening"]["lens"]["judge"])
        self.assertNotIn("questionnaires", lenses[-1]["opening"])
        self.assertEqual([sl.LENS_TOOL], lenses[-1]["tools"])
        # (W) The tools of the second look: keep, no search_wdi and no
        # earlier_harmonization; the submit tool takes reason_for_change.
        tools = ls_looks[0]["tools"]
        self.assertIn(sl.KEEP_TOOL, tools)
        self.assertNotIn(bt.SEARCH_WDI_TOOL, tools)
        self.assertNotIn("earlier_harmonization", tools)
        self.assertIn("lookup_benchmark", tools)
        # (W) The prompt of the second look follows the fill rules.
        system = ls_looks[0]["system"]
        self.assertIn("would the change hold if ILOSTAT had no row? If not, keep the "
                      "proposal.", flat(system))
        self.assertLess(system.index("submit_variable_proposal"),
                        system.index("This session is the second look"))
        # (W) The variables with no proposal of a fill start their second
        # look too: the no-source cards of SUR and DEM.
        self.assertIn("DEM", [item["section"] for item in looks])
        # (W) Each request of the lens and of the second look counts in the
        # request log of the run.
        rows = [json.loads(line) for path in (self.work / "request-log").glob("*.jsonl")
                for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(lenses), len([row for row in rows
                                           if row["agent"] == sl.LENS_AGENT]))
        self.assertTrue(any(row["agent"] == sl.LOOK_AGENT for row in rows))

    def test_a_wdi_id_is_refused_and_a_wrong_schema_type_still_gets_a_refusal(self):
        script = LookScript()

        def look(opening):
            if "lstatus" not in [item["variable"]
                                 for item in opening["second_look"]["variables"]]:
                return [others(opening, None)]
            document = document_of(opening)
            broken = looked_lstatus(document)
            broken["construction"]["routes"] = "every route"
            return [[("lookup_benchmark", {"variable": "lstatus",
                                           "indicator": "SL.UEM.TOTL.ZS"}),
                     (bt.SEARCH_WDI_TOOL, {"words": "unemployment"}),
                     submit("lstatus", broken, cause_kind=sl.VALID_INCLUSION)],
                    [submit("lstatus", looked_lstatus(document),
                            reason_for_change="Route 3 gives 2 to Q4 = 1 (page 1).",
                            cause="The fill missed Q4.", cause_kind=sl.VALID_INCLUSION),
                     *others(opening, "lstatus")]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        look_session = next(item for item in script.sessions_of(sl.LOOK_TASK)
                            if item["section"] == "LS")
        replies = look_session["replies"]
        # (C) The WDI id is refused, and search_wdi is no tool here.
        self.assertEqual({"status": "refused", "reason": sl.WDI_REFUSED}, replies[0])
        self.assertEqual("refused", replies[1]["status"])
        self.assertIn("does not offer that tool", replies[1]["reason"])
        # (C) The wrong schema type gets a refusal with a repair.
        self.assertNotEqual("accepted", replies[2]["status"])
        # (W) The good proposal in the next request is accepted.
        self.assertEqual("accepted", replies[3]["status"])
        self.assertEqual(sl.LOOK_AGENT, json.loads(
            (self.current("lstatus") / "task.json").read_text())["agent"])

    def test_three_sessions_with_no_answer_stop_the_lens_and_the_fills_go_on(self):
        script = LookScript()
        script.lens_fault = script.look_fault = True
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        # (W) The fills and the cards go on, and the run ends as before.
        self.assertEqual((0, []), (code, held), text)
        self.assertIn("lstatus approved", text)
        # (C) The lens of SUR, the second look of SUR and the lens of DEM
        # give no answer. Then no lens and no second look runs.
        self.assertEqual(["SUR", "DEM"], [item["section"]
                                          for item in script.sessions_of(sl.LENS_TASK)])
        self.assertEqual(["SUR"], [item["section"]
                                   for item in script.sessions_of(sl.LOOK_TASK)])
        # CHANGED (2026-10-28, second look follow-up): plain words. It counted
        # "user lens: no answer. The run goes on.".
        self.assertEqual(2, text.count(" user lens gave no answer. The run goes on."))
        self.assertEqual(1, text.count(sl.LOOK_FAULT.format(agent="SUR", error="KeyError")))
        self.assertEqual(1, text.count(sl.RUN_STOP.format(reason=sl.STOP_NO_ANSWER)))
        # (W) A card of the second look that stopped has one dim line.
        notes = review.second_look_lines(self.current("weight_q"))
        self.assertEqual(1, len(notes))
        self.assertIsInstance(notes[0], review.DimNote)
        # It asserted "it stopped with an error (KeyError)".
        self.assertIn("it stopped on an error (KeyError)", notes[0])

    def test_a_look_that_answers_resets_the_count(self):
        # The other direction: the lens gives no answer after every fill,
        # but each second look answers, so the count never reaches 3.
        script = LookScript()
        script.lens_fault = True
        code, lines, held = self.run_all(script)
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        self.assertEqual(["SUR", "DEM", "GEO", "LS"],
                         [item["section"] for item in script.sessions_of(sl.LENS_TASK)])
        self.assertEqual(0, text.count(sl.RUN_STOP.format(reason=sl.STOP_NO_ANSWER)))

    def test_a_gateway_error_stops_the_lens_at_once(self):
        script = LookScript()
        real = sl.Lens.run

        def gateway(self):
            raise RuntimeError("HTTP 503 from the invented gateway")

        with mock.patch.object(sl.Lens, "run", gateway), \
                mock.patch.object(section_session, "gateway_fault",
                                  side_effect=lambda error: "HTTP 503"
                                  if "HTTP 503" in str(error) else None):
            code, lines, held = self.run_all(script)
        del real
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        # (C) One stop line after the first lens, and no session after it.
        self.assertEqual(1, text.count(sl.RUN_STOP.format(
            reason=sl.STOP_GATEWAY.format(status="HTTP 503"))))
        self.assertEqual([], script.sessions_of(sl.LOOK_TASK))

    def test_the_second_look_reuses_the_flags_of_the_fill(self):
        # The refusals of the question-required rule and the route rules are
        # flags of every fill since the check audit
        # (proposal_transport._record_fill_flags), and the second look
        # reuses them with no code of its own: its slots are the slots of
        # the fill. A fixed value of a SUR variable with no source runs too.
        script = LookScript()
        sessions = []
        real = sl.SecondLookSession.__init__

        def spy(session, **options):
            sessions.append(session)
            real(session, **options)

        def look(opening):
            if "survey" not in [item["variable"]
                                for item in opening["second_look"]["variables"]]:
                return [others(opening, None)]
            return [[submit("survey", rf.fixed_value("survey", "LFS"),
                            reason_for_change="The invented design document names the "
                                              "labour force survey.",
                            cause="The fill found no column.", cause_kind=sl.OTHER_FAULT),
                     *others(opening, "survey")]]

        script.look_with = look
        with mock.patch.object(sl.SecondLookSession, "__init__", spy):
            code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        ls = next(session for session in sessions if session.section == "LS")
        draft = ls.slots["lstatus"].draft
        # (W) The lstatus slot has the route rule of the fill, and the rule
        # that a proposal cites a question, in their flag form.
        self.assertTrue(callable(draft.route_rule))
        self.assertTrue(draft._require_questionnaire_evidence)
        self.assertFalse(draft.person_basis)
        # (W) A fixed value with a survey document is accepted and cited.
        attempt = self.current("survey")
        self.assertEqual(sl.LOOK_AGENT, json.loads(
            (attempt / "task.json").read_text(encoding="utf-8"))["agent"])
        self.assertEqual("LFS", review._accepted_proposal(attempt)["construction"]["value"])
        notes = [str(note) for note in review.second_look_lines(attempt)]
        # CHANGED (2026-10-28, second look follow-up): plain words. It asserted
        # "second look changed this card".
        self.assertEqual(review.SECOND_LOOK_CHANGE, notes[0])
        self.assertFalse(any(review.SECOND_LOOK_UNCITED in note for note in notes))

    def test_a_submit_after_a_keep_is_refused_and_the_keep_stays(self):
        """Added (2026-10-28, second look follow-up). The fill's slot did not
        read the keep, so a submit after keep_proposal was accepted and the
        keep reason was lost."""
        script = LookScript()
        # minlaborage stays open to the last call, so the session does not
        # stop before the calls of the test.
        script.flags = {"LS": [{"variable": "icls_v",
                                "reason": "The ICLS version does not fit the survey year."},
                               {"variable": "minlaborage",
                                "reason": "The invented minimum age looks high."}]}
        reason = "The invented rate fits the invented labor module."

        def look(opening):
            names = [item["variable"] for item in opening["second_look"]["variables"]]
            if "lstatus" not in names:
                return [others(opening, None)]
            fill_icls = next(item["fill_proposal"] for item
                             in opening["second_look"]["variables"]
                             if item["variable"] == "icls_v")
            return [[keep("lstatus", sl.TRUE_RESULT, reason),
                     submit("lstatus", looked_lstatus(document_of(opening)),
                            reason_for_change="Route 3 gives 2 to Q4 = 1 (page 1).",
                            cause="The fill missed Q4.", cause_kind=sl.VALID_INCLUSION),
                     submit("icls_v", fill_icls,
                            reason_for_change="The invented manual names this version.",
                            cause="The fill gave no reason.", cause_kind=sl.OTHER_FAULT),
                     keep("icls_v", sl.TRUE_RESULT, "A keep after the submit."),
                     *[call for call in others(opening, "lstatus")
                       if call[1]["variable"] != "icls_v"]]]

        script.look_with = look
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        look_session = next(item for item in script.sessions_of(sl.LOOK_TASK)
                            if item["section"] == "LS")
        replies = look_session["replies"]
        # (C) The submit after the keep gets the refusal of a closed
        # variable, and the keep and its reason stay.
        self.assertEqual({"status": "kept", "variable": "lstatus"}, replies[0])
        self.assertEqual({"status": "refused", "reason": sl.ALREADY_CLOSED}, replies[1])
        record = self.record("lstatus")
        self.assertEqual(("kept", reason), (record["outcome"], record["reason"]))
        self.assertNotEqual(sl.LOOK_AGENT, json.loads(
            (self.current("lstatus") / "task.json").read_text(encoding="utf-8")).get("agent"))
        # (W) The other direction: a submit with no keep before it is
        # accepted, and a keep after it gets the same refusal.
        self.assertEqual("accepted", replies[2]["status"])
        self.assertEqual({"status": "refused", "reason": sl.ALREADY_CLOSED}, replies[3])
        self.assertEqual("changed", self.record("icls_v")["outcome"])
        self.assertEqual({"status": "kept", "variable": "minlaborage"}, replies[4])

    def test_a_lens_repairs_a_bad_answer_in_its_second_request(self):
        script = LookScript()
        script.lens_requests = {"GEO": [
            [(sl.LENS_TOOL, {"flags": [{"variable": "lstatus", "reason": "x"}]})],
            [(sl.LENS_TOOL, {"flags": []})]]}
        code, lines, held = self.run_all(script)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        geo = next(item for item in script.sessions_of(sl.LENS_TASK)
                   if item["section"] == "GEO")
        # (C) A variable outside judge is refused; (W) the repair is
        # accepted, and the lens has at most 2 requests.
        self.assertEqual("refused", geo["replies"][0]["status"])
        self.assertEqual("accepted", geo["replies"][1]["status"])
        self.assertEqual(2, geo["requests"])

    def test_a_run_with_a_scripted_runner_of_before_starts_no_lens(self):
        # The whole-run tests of before keep their sessions: a factory that
        # does not say that it knows the second look gets none.
        script = rf.RunScript()
        ask, lines, held = self.answers(*rf.card_answers(script))
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=script.factory):
            code = survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=script.factory)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertNotIn(sl.LENS_TASK, script.kinds())
        self.assertFalse(any("user lens" in line for line in lines))


# ---------------------------------------------------------------------------
# the parts with no run
# ---------------------------------------------------------------------------


class TheGateTests(unittest.TestCase):
    def test_who_gets_the_second_look(self):
        # (W) A real run: no factory and the builder of the gateway.
        self.assertTrue(sl.offered(None))
        self.assertTrue(sl.offered(LookScript().factory))
        # (C) A scripted runner of before, as a factory or in place of the
        # builder of the gateway, gets no second look.
        self.assertFalse(sl.offered(rf.RunScript().factory))
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=rf.RunScript().factory):
            self.assertFalse(sl.offered(None))

    def test_the_lens_answer_check(self):
        judged = ["lstatus", "icls_v"]
        self.assertEqual({}, sl.check_flags({"flags": []}, judged))
        self.assertEqual({"lstatus": "A reason."},
                         sl.check_flags({"flags": [{"variable": "lstatus",
                                                    "reason": " A  reason. "}]}, judged))
        for bad in ({"flags": [{"variable": "age", "reason": "x"}]},
                    {"flags": [{"variable": "lstatus", "reason": "x"}] * 2},
                    {"flags": [{"variable": "lstatus", "reason": "x" * 301}]},
                    {"flags": [{"variable": "lstatus", "reason": " "}]},
                    {"flags": "lstatus"}, {"flags": [], "more": 1}, "not json"):
            with self.subTest(bad=bad):
                with self.assertRaises(sl.SecondLookError):
                    sl.check_flags(bad, judged)

    def test_the_citation_check_reads_the_structure_only(self):
        old = lsf.lstatus_proposal("doc")
        self.assertEqual([], sl.uncited_parts(old, looked_lstatus("doc")))
        self.assertEqual(["route 3"], sl.uncited_parts(old, looked_lstatus("doc", cite=False)))
        # An unchanged proposal has no changed part.
        self.assertEqual([], sl.uncited_parts(old, copy.deepcopy(old)))

    def test_the_verdicts(self):
        trigger = [{"kind": dr.ILOSTAT_GAP, "rows": [
            {"kind": "rate", "key": "unemployment_rate", "gap": -16.7}]}]

        # CHANGED (2026-11-04, benchmark weights): the draft after the change
        # is a held ILOSTAT part with the draft weight and a figure of ours
        # for the row (INVENTED 10.0), because a verdict of a match or a gap
        # now needs a weighted comparison. The part had the gaps only. The
        # assertions below do not change, and the last lines add the other
        # direction. Owner, 2026-11-04: "Yes please do the weights fix adn
        # the spacing".
        def after(*gaps, weight=dr.DRAFT, ours=10.0):
            return {"ilostat": {"held": True, "weight": weight, "groups": [{"rows": [
                {"key": "unemployment_rate", "ours": ours}]}],
                "gaps": [{"kind": "rate", "key": "unemployment_rate", "gap": gap}
                         for gap in gaps]}}

        # CHANGED (2026-10-28, second look follow-up): the verdicts are plain
        # words (sl.VERDICT_*). They were "aligned with ILOSTAT", "narrowed the
        # gap", "the gap stays", "real difference" and "not fixable".
        self.assertEqual("now matches ILOSTAT", sl.VERDICT_ALIGNED)
        # (C) No weight, no figure of ours or no held part: no match.
        self.assertEqual(sl.VERDICT_NO_WEIGHT, sl.verdict(
            trigger, after(weight=dr.NO_WEIGHT, ours=None), outcome=sl.CHANGED,
            cause_kind=None))
        self.assertEqual(sl.VERDICT_NOT_COMPUTED, sl.verdict(
            trigger, after(ours=None), outcome=sl.CHANGED, cause_kind=None))
        self.assertEqual(sl.VERDICT_NOT_COMPUTED, sl.verdict(
            trigger, {"ilostat": {"gaps": []}}, outcome=sl.CHANGED, cause_kind=None))
        self.assertEqual(sl.VERDICT_ALIGNED,
                         sl.verdict(trigger, after(), outcome=sl.CHANGED, cause_kind=None))
        self.assertEqual(sl.VERDICT_NARROWED,
                         sl.verdict(trigger, after(-3.0), outcome=sl.CHANGED, cause_kind=None))
        self.assertEqual(sl.VERDICT_STAYS,
                         sl.verdict(trigger, after(-20.0), outcome=sl.CHANGED,
                                    cause_kind=None))
        self.assertEqual(sl.VERDICT_REAL,
                         sl.verdict(trigger, None, outcome=sl.KEPT, cause_kind=sl.DEFINITION))
        self.assertEqual(sl.VERDICT_NO_FIX,
                         sl.verdict(trigger, None, outcome=sl.KEPT, cause_kind=sl.NO_FIX))
        self.assertIsNone(sl.verdict([{"kind": sl.LENS, "reason": "x"}], after(),
                                     outcome=sl.CHANGED, cause_kind=None))

    def test_the_words_of_the_total_check_hide_a_hidden_count(self):
        equal = {"year": 2024, "status": "equal", "ours": 400_000, "ilostat": 400_000}
        hidden = {"year": 2024, "status": "equal", "ours": None, "ilostat": 400_000,
                  "hidden": True}
        # CHANGED (2026-10-28, second look follow-up): plain words. It asserted
        # "(400,000)" and "weights or the age universe".
        self.assertIn("400,000 people aged 15 and older in ours", sl.total_words(equal))
        self.assertNotIn("400,000", sl.total_words(hidden))
        different = {"year": 2024, "status": "different", "ours": None, "ilostat": 5}
        self.assertIn("weights or the ages may explain the gap", sl.total_words(different))

    def test_the_codes_to_missing_name_listed_codes_only(self):
        proposal = {"construction": {"strategy": "recode_or_standardize",
                                     "source_id": "col",
                                     "mapping": [{"source_codes": [1], "target": 1}]}}

        class Profiles:
            def observed_labels(self, _name):
                from source_labels import ObservedLabels  # noqa: PLC0415
                return ObservedLabels({"1": "Yes", "2": "No", "3": "Other"}, "numeric")

        values = [1] * 50 + [2] * 40 + [3] * 4 + [7] * 31 + [None] * 3
        found = sl.codes_to_missing(proposal, {"col": values}, Profiles(), None)
        # (W) Code 2 with its people; (C) code 3 of 4 people has no count,
        # and code 7, which the profile does not list, is not named.
        self.assertEqual([{"source": "col", "code": "2", "label": "No", "people": 40},
                          {"source": "col", "code": "3", "label": "Other", "people": None},
                          {"source": "col", "codes_not_listed": True, "people": 31}], found)
        self.assertNotIn("7", json.dumps([item.get("code") for item in found]))
        # (W) A construction that is no recode gives no list.
        self.assertEqual([], sl.codes_to_missing({"construction": {"strategy": "direct_copy"}},
                                                 {"col": values}, Profiles(), None))


    def test_the_note_of_a_definition_names_the_year_only_with_an_ilostat_gap(self):
        fill = lsf.lstatus_proposal("doc")
        dated = sl.with_definition_note(fill, 2024, "ILOSTAT counts the starters")
        plain = sl.with_definition_note(fill, None, "The census counts the starters")
        # (W) The construction stays, and one limitation comes after the
        # limitations of the fill.
        for found in (dated, plain):
            self.assertEqual(fill["construction"], found["construction"])
            self.assertEqual(len(fill["limitations"]) + 1, len(found["limitations"]))
        self.assertIn("the ILOSTAT figure for 2024", dated["limitations"][-1]["issue"])
        # (C) With no ILOSTAT gap, the note names no ILOSTAT year.
        self.assertNotIn("2024", plain["limitations"][-1]["issue"])
        self.assertTrue(plain["limitations"][-1]["issue"].endswith(
            "The census counts the starters."))


class TheNotesTests(unittest.TestCase):
    """The NOTES lines of a second-look.json (proposal_review)."""

    def write(self, record):
        import tempfile  # noqa: PLC0415

        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        root = Path(held.name) / "harmonization" / "variables" / "x" / "attempts" / "a1"
        root.mkdir(parents=True)
        (root / review.SECOND_LOOK_FILE).write_text(
            json.dumps({"schema_version": "1.0", **record}), encoding="utf-8")
        return root

    def test_a_kept_card_of_a_true_result_has_a_plain_line(self):
        root = self.write({"outcome": "kept", "cause_kind": sl.TRUE_RESULT,
                           "reason": "The share fits the census of the same year.",
                           "found": ["The share looks low."], "triggers": []})
        notes = review.second_look_lines(root)
        self.assertNotIsInstance(notes[0], review.FlagNote)
        # CHANGED (2026-10-28, second look follow-up): the words of the card
        # lines are plain now (owner: "Avoid ai sounding comments or prose.").
        # It asserted "second look kept this card: The share fits ...".
        self.assertEqual("kept on a second look: The share fits the census of the "
                         "same year.", notes[0])

    def test_a_stopped_second_look_gives_one_dim_line(self):
        # CHANGED (2026-10-28, second look follow-up): the words of the card
        # lines are plain now (owner: "Avoid ai sounding comments or prose.").
        # The record holds the stop words of this change, "it used all 10
        # requests". It held "it used its 10-request limit", and the test
        # asserted "- second look stopped: it used its 10-request limit. The
        # fill's proposal stays.".
        stop = sl.STOP_WORDS["request_limit"].format(limit=10)
        self.assertEqual("it used all 10 requests", stop)
        root = self.write({"outcome": "stopped", "stop": stop, "triggers": []})
        notes = review.second_look_lines(root)
        self.assertEqual(1, len(notes))
        self.assertIsInstance(notes[0], review.DimNote)
        screen = plan_page.Screen(say=lambda _line: None)
        lines = review.notes_lines(screen, notes)
        # CHANGED (2026-11-04, card spacing): the note wraps at 72 columns
        # after its bullet, so "stays." is on a second line. The words are
        # the same. It was one line of 80 columns. Owner, 2026-11-04: "Need
        # more white space in that card. Its all packed text."
        self.assertEqual(["- second look did not finish (it used all 10 requests). The "
                          "fill's coding", "  stays."], [line.replace(
                              screen.marks["bullet"], "-", 1) for line in lines])
        # (W) A record of before keeps its own stop words, and its line wraps
        # with no cut.
        old = self.write({"outcome": "stopped", "stop": "it used its 10-request limit",
                          "triggers": []})
        text = " ".join(" ".join(review.notes_lines(
            screen, review.second_look_lines(old))).split())
        self.assertIn("(it used its 10-request limit). The fill's coding stays.", text)

    def test_a_card_with_no_record_has_no_line(self):
        root = self.write({"outcome": "kept"})
        (root / review.SECOND_LOOK_FILE).unlink()
        self.assertEqual([], review.second_look_lines(root))
        self.assertIsNone(review.second_look_facts(root))


class TheLimitTests(unittest.TestCase):
    """The ceilings come from the formula of the design."""

    def test_the_maximum_of_the_whole_run_tier_1_and_one_section(self):
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertEqual(460, session_limits.max_requests())
        # CHANGED (2026-11-12, section 10): the formula of 10 agents. It was
        # 300 + 9 * 2 + (8 * 10 + 20) for 9 agents.
        self.assertEqual(330 + 10 * 2 + (9 * 10 + 20), session_limits.max_requests())
        self.assertEqual(284, session_limits.max_requests([schema_catalog.TIER1_AGENT]))
        edu = next(agent for agent in schema_catalog.AGENTS if agent.code == "EDU")
        self.assertEqual(42, session_limits.max_requests([edu]))
        self.assertEqual(2, session_limits.LENS_REQUESTS)
        self.assertEqual(20, session_limits.look_requests("JOB"))

    def test_the_page_stop_count_is_the_stop_of_the_sessions(self):
        self.assertEqual(section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         plan_page.MAX_NO_PROGRESS)

    def test_the_prompts_name_no_survey_and_give_two_examples(self):
        for path in (sl.LENS_PROMPT, sl.LOOK_PROMPT):
            text = path.read_text(encoding="utf-8")
            with self.subTest(prompt=path.name):
                self.assertNotIn("\u2014", text)
                self.assertNotIn("Turkey", text)
                self.assertNotIn("TUR", text)
                self.assertIn("only examples", text)
                self.assertNotRegex(text, r"\b120\b")
        look = sl.LOOK_PROMPT.read_text(encoding="utf-8")
        self.assertIn("would the change hold if ILOSTAT had no row? If not, keep the\n"
                      "proposal.", look)
        self.assertNotIn("literacy", look.lower())
        self.assertNotIn("literacy", sl.LENS_PROMPT.read_text(encoding="utf-8").lower())


class TheCardLogTests(unittest.TestCase):
    def test_the_event_passes_the_schema_and_a_bad_one_does_not(self):
        event = card_log.make_event(
            survey_id="TST", run_id="r", agent="LS", variable="lstatus",
            event="second_look", actor="model",
            payload={"triggers": ["ilostat_gap"], "outcome": "changed",
                     "cause_kind": "valid_inclusion",
                     "cost": card_log.cost(2, 10, 5, "batch")})
        self.assertEqual([], card_log.validate(event))
        bad = copy.deepcopy(event)
        bad["payload"]["outcome"] = "approved"
        self.assertTrue(card_log.validate(bad))
        person = copy.deepcopy(event)
        person["actor"] = "person"
        self.assertTrue(card_log.validate(person))
        self.assertEqual(["The second look changed the proposal (ilostat gap)."],
                         card_log._entry(event))


if __name__ == "__main__":
    unittest.main()

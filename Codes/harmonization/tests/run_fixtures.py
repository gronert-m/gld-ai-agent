"""The shared fixture of the whole-run tests (2026-09-30, B1 run loop).

Every column, code, label and value in here is invented. The survey is the
synthetic approved assembly of the payload-builder tests with invented
Region and Urban_Rural columns. One scripted runner answers every session of
the run: the find of each agent, each fill, the lstatus questionnaire read
and the lstatus session. No model call and no network call happen.

The find marks every variable no_source, except age and the two GEO
variables. The labor-status agent reads the questionnaire once, its find
comes from the extract, and its fill gives fixed values for minlaborage and
icls_v. So the whole run has 39 cards and stays short. (B2: 47 cards, see
the CHANGED note below.)

CHANGED (2026-09-30, B1 run loop, stage 3): the DEM find gives age the
invented assembled column age, and the fill keeps it as the GLD age
(verified_gld_variable_retained). Decision D1: "after age (DEM) and
minlaborage are approved, the run applies the GLD labor-age rule to
lstatus". Without an approved age, lstatus waits for age (decision D3) and
no lstatus session runs.

CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables, and the
4 automatic variables get their cards after their parents (B2 plan, R6 and
R7). On this fixture code builds 5 survey constants on one card: the country
code TST is not in the countrycode enum, so countrycode joins the SUR fill
and gets a no_source card. The fixture writes no unique-id-findings.json, so
hhid and pid each get a keys_unclear card. The educat7, industrycat10 and
occup cards are never approved here, so each automatic card is a "waits
for" card with the key [k]. card_names() gives the 47 cards in this order:
the 47 agent variables, less 5 constants, plus the constants card, plus the
4 automatic cards.

CHANGED (2026-10-01, B4b item 13): [s] on a model card opens a conversation
with the variable's agent. Owner, 2026-10-01: "lets just do A... then that
convesatoin agent can also revise the proposal". The scripted runner
answers the message types "card_conversation_task" and "person_message"
with RunScript.talk. By default a turn submits the proposal of the card's
variable (a change). CHANGED (2026-10-08, no word triggers): in question
mode the default turn calls request_change first. ``record["openings"]`` keeps every turn;
``record["opening"]``, ``record["kind"]`` and ``record["section"]`` keep the
first, so kinds() and sections() name each session once.

CHANGED (2026-10-02, card titles): a card title no longer holds "GLD
HARMONIZATION" and the survey. The box "GLD HARMONIZATION - TST_2024_LFS"
(SURVEY_BOX) shows once, before the first card of a command, and each card
title is "<template name> (<agent>) <k>/<n> - <variables>" in the plain
form. Owner, 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in
every variable? Because we just want that at the very first... then in the
succedding ones, it should jsut be Survey (SUR -- whatever SUR (say 1/10)
whatever space dot space WAVE is in the do file template". shown_cards()
replaces the BOX prefix of the run tests. It checks each title in full, so
a wrong agent, template name or k/n fails.

CHANGED (2026-10-05, option B): lstatus is a variable of the LS fill, so the
LS fill gives its proposal (``proposals["lstatus"]``, lstatus_proposal). The
lstatus session and its message type "harmonization_specialist_task" are
gone, so the scripted runner no longer answers that type, and RunScript has
no ``lstatus`` method; a test that changes the lstatus proposal sets
``proposals["lstatus"]``. The lstatus review (2026-10-04), option B: "move
lstatus onto the normal LS fill with the coming routes".
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import proposal_review  # noqa: E402
import schema_catalog  # noqa: E402
import theme  # noqa: E402
import test_front_door_lstatus_integration as front  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
from test_schema_catalog import base  # noqa: E402

NO_SOURCE = "No invented column holds this variable."
# CHANGED (2026-10-01, B2 new constructions): the title of the constants
# card, and its members on this fixture (countrycode TST is not in the enum).
CONSTANTS_CARD = "survey constants"
FIXTURE_CONSTANTS = ("harmonization", "year", "survname", "vermast", "veralt")
UNIVERSE = "For the household members aged 15 years and above"
FIXED = {"minlaborage": 15, "icls_v": "ICLS-13"}
# CHANGED (2026-10-02, card titles): the box before the first card.
SURVEY_BOX = "GLD HARMONIZATION - TST_2024_LFS"
# A plain card title: the template section, the agent, the places and the
# names. An automatic card has no places.
_TITLE = re.compile(
    r"(?:" + "|".join(sorted({re.escape(name) for name in
                               schema_catalog.TEMPLATE_SECTIONS.values()}))
    + r") \((?P<code>[A-Z]+)\)(?: (?P<places>[0-9,-]+)/[0-9]+)? - (?P<names>.+)\Z")


def plain_title(variables) -> str:
    """The plain form of the card title of these variables.

    CHANGED (2026-10-27, card no cuts): a long title wraps inside its box
    (proposal_review.title_lines), so the text can hold line ends. It was
    cut with "..." at proposal_review.TITLE_WIDTH."""
    return theme.plain_box("\n".join(proposal_review.title_lines(
        proposal_review.card_title(list(variables)))))


def _places(text: str) -> list[int]:
    numbers: list[int] = []
    for part in text.split(","):
        first, _dash, last = part.partition("-")
        numbers += range(int(first), int(last or first) + 1)
    return numbers


def shown_cards(lines) -> list[str]:
    """The cards that the plain lines show, in order: the variable of a card
    of one variable, CONSTANTS_CARD for the constants card, and the names
    joined with ", " for another card of several variables (the keys card).

    A line counts when it has the form of a card title. It must then be the
    exact plain title of its variables, or the call fails.

    CHANGED (2026-10-27, card no cuts): a long title takes two or more
    lines (plain_title), and the lines after the first must follow it."""
    shown = []
    for _index, variables in _titles(lines):
        if len(variables) == 1:
            shown.append(variables[0])
        elif set(variables) <= set(code_built.CONSTANTS):
            shown.append(CONSTANTS_CARD)
        else:
            shown.append(", ".join(variables))
    return shown


def title_starts(lines) -> list[str]:
    """The first line of each card title that the plain lines show, in
    order, with the checks of shown_cards (Added 2026-10-27, card no cuts:
    a long title takes two or more lines)."""
    lines = list(lines)
    return [lines[index] for index, _variables in _titles(lines)]


def _titles(lines) -> list[tuple[int, list[str]]]:
    """(index, variables) of each card title of the plain lines."""
    found = []
    lines = list(lines)
    for index, line in enumerate(lines):
        match = _TITLE.match(line)
        if match is None:
            continue
        if match["places"]:
            members = schema_catalog.agent_variables(match["code"])
            variables = [members[number - 1] for number in _places(match["places"])]
        else:
            variables = match["names"].split(", ")
        title = plain_title(variables).split("\n")
        if lines[index:index + len(title)] != title:
            raise AssertionError(f"{line!r} is not the title of {variables}")
        found.append((index, variables))
    return found


def fixed_value(variable: str, value) -> dict:
    """An invented fixed value with one survey-document evidence item."""
    proposal = base(variable)
    proposal["sources"] = []
    proposal["evidence"] = [{"id": "e1", "kind": "survey_document",
                             "reference": "invented:design", "page": None,
                             "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": value,
        "context_basis": "The invented labor module prints the value.",
        "evidence_refs": ["e1"], "explanation": "One value for every row.",
    }
    return proposal


def age_retained() -> dict:
    """The invented assembled column age, kept as the GLD age."""
    proposal = base("age")
    proposal["sources"] = [{"id": "age", "kind": "raw_answer", "missing_codes": []}]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "age",
                             "page": None, "quote": None}]
    proposal["domain"] = {"source_form": "exact_age_years", "unit": "years",
                          "preferred_sources_unavailable": []}
    proposal["construction"] = {
        "strategy": "verified_gld_variable_retained", "source_id": "age",
        "alignment": {name: {"evidence_refs": ["e1"], "finding": "Aligned."}
                      for name in ("definition", "universe",
                                   "reference_period", "codes_and_units")},
        "evidence_refs": ["e1"],
        "explanation": "The invented data holds the age in completed years.",
    }
    return proposal


def age_copy(missing_code=99) -> dict:
    """The invented assembled column age, copied with one missing code. The
    raw column keeps its values under the preserved name age_orig.

    Added (2026-10-01, B1 run loop, verifier round 1). The Stata age block
    then has `clonevar age_orig = age`, `drop age` and `rename ... age`, so a
    later block reads the GLD age and not the raw column with that name."""
    proposal = age_retained()
    proposal["sources"] = [{"id": "age", "kind": "provided_classification",
                            "missing_codes": [missing_code]}]
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": "age", "conversion": "identity",
        "evidence_refs": ["e1"],
        "explanation": "Copy the invented age. The invented code is missing.",
    }
    proposal["preserve_and_compare"] = {
        "provided_source_ids": ["age"],
        "preserved_names": [{"source_id": "age", "name": "age_orig"}],
        "comparison": "not_needed",
        "reason": "Keep the supplied age under its own name.",
    }
    return proposal


def lstatus_proposal(opening: dict) -> dict:
    """The lstatus proposal of the front-door test, not partial, so no
    automatic revision runs.

    CHANGED (2026-10-05, option B): ``opening`` can be the opening of the LS
    fill or of a card conversation, which has no variable_task. The runtime
    fills the task identity of a fill proposal (proposal_transport), so the
    proposal then names any shared payload hash."""
    proposal = front._proposal(lstatus_opening(opening))
    proposal["status"] = "proposed"
    return proposal


def lstatus_opening(opening: dict) -> dict:
    """An opening with the variable_task that front._proposal reads: the
    opening itself, or one with an invented hash for an opening of the fill
    or of a card conversation (Added 2026-10-05, option B)."""
    if "variable_task" in opening:
        return opening
    return {"shared_payload": opening["shared_payload"],
            "variable_task": {"shared_payload": {"sha256": "0" * 64}}}


def extract(document_id: str, *, universe: bool = True) -> dict:
    """The questionnaire extract of the invented labor form."""
    return {
        "questions": [{
            "id": "Q1", "document_id": document_id, "printed_id": "Q1",
            "page": 1, "text_en": "Did you work last week?",
            "text_original": None, "wording": "original_english",
            "response_type": "single_choice",
            "options": [
                {"code": 1, "text_en": "Yes", "text_original": None},
                {"code": 2, "text_en": "No", "text_original": None},
            ],
            "universe": "Everyone", "routing": None,
            "reference_period": "last week",
        }],
        "labor_universe": ({"document_id": document_id, "page": 1,
                            "text_original": None, "text_en": UNIVERSE}
                           if universe else None),
    }


class RunScript:
    """What the scripted model answers in each session of the run, and the
    record of each session."""

    def __init__(self, *, tokens=(1000, 200)):
        self.tokens = tokens
        self.sessions: list[dict] = []
        # The agents whose find gives an invalid result.
        self.find_fail: set[str] = set()
        # When True, the questionnaire read gives an invalid extract.
        self.read_fail = False
        # The find entry of a variable outside GEO: its assembled columns.
        self.find_columns = {"age": ["age"]}
        self.universe = True
        self.proposals = {
            "age": lambda opening: age_retained(),
            "subnatid1": lambda opening: geo.subnatid1_recode(),
            "urban": lambda opening: geo.urban_recode(),
            "minlaborage": lambda opening: fixed_value("minlaborage", 15),
            # CHANGED (2026-10-05, option B): the LS fill fills lstatus.
            "lstatus": lambda opening: lstatus_proposal(opening),
            "icls_v": lambda opening: fixed_value("icls_v", "ICLS-13"),
        }
        # CHANGED (2026-10-01, B4b item 13): the turns of a card
        # conversation. ``talk_with(opening, first)`` gives the calls of one
        # turn (None: the default change), and ``talk_reply`` is the text of
        # each reply.
        self.talk_with = None
        self.talk_reply = "I changed the proposal as you asked."

    def kinds(self) -> list[str]:
        return [item.get("kind") for item in self.sessions]

    def sections(self, kind: str) -> list[str]:
        return [item["opening"].get("section") or item["section"]
                for item in self.sessions if item.get("kind") == kind]

    def find(self, opening):
        section = opening["section"]
        if section in self.find_fail:
            return [("submit_section_find", {"questions": [], "shortlist": {}})]
        document = opening["questionnaires"][0]["document_id"]
        variables = [entry["variable"] for entry in opening["section_brief"]]
        found = geo.good_find(document) if section == "GEO" else {
            "questions": [], "shortlist": {}}
        for name, columns in self.find_columns.items():
            if name in variables and name not in found["shortlist"]:
                found["shortlist"][name] = {"columns": list(columns),
                                            "question_ids": []}
        found["shortlist"] = {
            name: found["shortlist"].get(name) or {"no_source": True,
                                                   "reason": NO_SOURCE}
            for name in variables}
        return [("submit_section_find", found)]

    def fill(self, opening):
        return [("submit_variable_proposal",
                 {"variable": task["variable"],
                  "proposal": self.proposals[task["variable"]](opening)})
                for task in opening["tasks"]["variables"]
                if task["variable"] in self.proposals]

    def read(self, opening):
        document = opening["questionnaires"][0]["document_id"]
        if self.read_fail:
            return [("submit_questionnaire_extract", {"questions": "invalid"})]
        return [("submit_questionnaire_extract",
                 extract(document, universe=self.universe))]

    def preamble(self, opening):
        """The documents step of the preamble (Added 2026-11-12, preamble):
        no document gives a field."""
        return [("submit_preamble", {"answers": [
            {"field": item["field"], "found": False, "value": None,
             "document_id": None, "page": None} for item in opening["fields"]]})]

    def talk(self, opening, first):
        """One turn of a card conversation (B4b item 13). ``first`` is its
        opening. By default the turn submits the proposal of the card's
        variable."""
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
                 {"variable": variable,
                  "proposal": self.proposals[variable](first)})]

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return ScriptedRunner(self, dispatch, observer)


# Added (2026-10-08, no word triggers): the call of the scripted agent of
# question mode for a message that asks for a change, and the helpers of a
# test of the change session.
CHANGE_REQUEST = ("request_change", {"reason": "the person asks for a change"})


def change_then(turns):
    """The talk turns of a test of the change session: the agent of
    question mode calls request_change, and ``turns(opening, first)`` gives
    the calls of the change session. Every talk starts in question mode.

    CHANGED (2026-10-27, the card agent): the talk has one session with no
    modes, so the helper loses the step of request_change and gives the
    calls of ``turns`` for every turn. The tests that use it keep their
    assertions. Owner, 2026-10-26: "Yes please"."""
    return turns


def change_talks(script):
    """The card conversations in change mode: their opening has no mode.
    CHANGED (2026-10-27, the card agent): no opening has a mode now, so this
    is every conversation."""
    return [item for item in script.sessions
            if item.get("kind") == "card_conversation_task"
            and "mode" not in (item.get("opening") or {})]


class ScriptedRunner:
    """One request per turn, through the real dispatch and observer. A
    rejected submission is repaired by the same answer, so a session with a
    bad answer stops at its own repair limit."""

    def __init__(self, script, dispatch, observer):
        self.script = script
        self.dispatch = dispatch
        self.observer = observer
        self.record = {"documents": [], "requests": 0, "opening": None,
                       "replies": [], "openings": []}
        script.sessions.append(self.record)
        self.should_stop = None
        self.max_requests = None

    def set_prompt_cache_key(self, key):
        self.record["cache_key"] = key

    def configure_limits(self, *, max_requests, should_stop):
        self.max_requests = max_requests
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
            self.record["section"] = opening.get("section")
        first = self.record["opening"]
        kind = opening["message_type"]
        if kind in {"card_conversation_task", "person_message"}:
            calls = self.script.talk(opening, first)
        else:
            # CHANGED (2026-10-05, option B): no lstatus session
            # ("harmonization_specialist_task").
            answer = {"section_find_task": self.script.find,
                      "section_fill_task": self.script.fill,
                      "questionnaire_read_task": self.script.read,
                      # Added (2026-11-12, preamble): the documents step.
                      "preamble_task": self.script.preamble}[kind]
            calls = answer(opening)
        self.record["requests"] += 1
        outcomes = []
        for name, arguments in calls:
            self.record["replies"].append(
                json.loads(str(self.dispatch(name, arguments))))
            outcomes.append("dispatched")
        self.observer({"request_no": self.record["requests"],
                       "status": "completed",
                       "input_tokens": self.script.tokens[0],
                       "output_tokens": self.script.tokens[1],
                       "tool_calls": [name for name, _ in calls],
                       "outcomes": outcomes, "empty_reply": False,
                       "elapsed_seconds": 0.1})
        if first["message_type"] == "card_conversation_task":
            return self.script.talk_reply
        return "done"

    def usage(self):
        return {"requests": self.record["requests"]}


def refuse(*_args, **_kwargs):
    raise AssertionError("a model runner was built")


class RunCase(unittest.TestCase):
    """A test case with the invented survey of the whole run."""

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
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")

    def answers(self, *answers):
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return ask, lines, held


def card_names() -> list[str]:
    """The cards of a first run on this fixture, in card order: the name of
    the variable, or CONSTANTS_CARD for the constants card.

    Added (2026-10-01, B2 new constructions). The constants card stands for
    its five members, and each automatic variable follows its parent."""
    names: list[str] = []
    for agent in schema_catalog.AGENTS:
        for variable in agent.variables:
            if variable in FIXTURE_CONSTANTS:
                if variable == FIXTURE_CONSTANTS[0]:
                    names.append(CONSTANTS_CARD)
                continue
            names.append(variable)
            names += list(schema_catalog.AUTOMATIC_AFTER.get(variable, ()))
    return names


def card_answers(script: RunScript | None = None, *, skip_lstatus=False,
                 skip_age=False):
    """The answers of a first run that decides every card: [k] on each
    no_source card, [a] on the age and GEO cards, and [a] on the cards that
    need review.

    CHANGED (2026-09-30, B1 run loop, stage 3): age is approved, and with a
    skipped lstatus icls_v gets [k], because its card waits for lstatus
    (decision D3: "A skipped or unresolved parent makes its dependents
    unresolved, with no model call"). With ``skip_age`` the age card gets
    [k], and lstatus then waits for age.

    CHANGED (2026-10-01, B2 new constructions): the answers follow
    card_names(). The constants card gets [a]: its five results pass.
    countrycode, hhid, pid and the four automatic cards get [k].

    CHANGED (2026-10-01, B3 short fixes, F2): icls_v gets ["a"], and it
    got ["a", "reviewed"]. Owner: "On the short-fix: yes do them". Reason:
    F2 removes the only review line of the icls_v card of this fixture
    (metadata_value), so the card passes and asks no "Type reviewed". The
    extra "reviewed" went to the key question of the next card, which asked
    again. minlaborage keeps ["a", "reviewed"]: its review line
    minimum_labor_age_evidence stays.

    CHANGED (2026-10-01, B4b item 15): minlaborage and lstatus get ["a"],
    and they got ["a", "reviewed"]. [a] approves a review result at once
    now. Owner, 2026-10-01: "Can we also remove the checker in the output?
    we dont need that". The spec: "The "Type reviewed" prompt goes away."
    An extra "reviewed" would go to the key question of the next card."""
    skip_lstatus = skip_lstatus or skip_age
    answers = []
    for variable in card_names():
        if variable == CONSTANTS_CARD:
            answers.append("a")
        elif variable == "age" and skip_age:
            answers.append("k")
        elif variable in ("age", "subnatid1", "urban"):
            answers.append("a")
        elif variable == "icls_v" and skip_lstatus:
            answers.append("k")
        elif variable == "minlaborage":
            answers.append("a")
        elif variable == "icls_v":
            answers.append("a")
        elif variable == "lstatus":
            answers.append("k" if skip_lstatus else "a")
        else:
            answers.append("k")
    return answers


def approve_age(case: RunCase) -> RunScript:
    """Run the DEM agent alone and approve age, so the labor-status agent
    can run its session (decision D1). It returns the script of the DEM
    run; its sessions are not the sessions of the test.

    CHANGED (2026-10-04, build D2a): six answers, one for each DEM card. The
    hsize card comes after age, and here it waits for hhid, so it gets [k].
    It had five answers. This is a fixture change; no assertion changed.
    Owner, 2026-10-04: "1 2 6 7"."""
    script = RunScript()
    ask, lines, held = case.answers("a", "k", "k", "k", "k", "k")
    import section_run  # noqa: PLC0415

    code = section_run.run(case.survey, section="DEM", say=lines.append,
                           ask=ask, runner_factory=script.factory)
    if code != 0 or held:
        raise AssertionError("\n".join(lines))
    return script


def pending_lstatus(case: RunCase, *, approve: bool) -> Path:
    """A saved lstatus result of the LS payload with the labor-age rule
    pending, approved for routing only when ``approve``. It returns the
    attempt.

    Added (2026-10-05, option B). Before option B, lstatus_pilot.run with no
    approved columns made this state on the LAB payload. The run makes it no
    more: decision D3 lets the lstatus card run only after age and
    minlaborage are approved. A saved run of the pilot can hold it, and the
    run keeps the free copy of decision D1 for it (section_run._copied_attempt).
    The helper makes the same state on the LS payload with the steps of the
    run: the scripted questionnaire read, the find from the extract, one fill
    of lstatus, and the free local stages with no approved column. No model
    call and no network call happen."""
    import proposal_review  # noqa: PLC0415
    import questionnaire_extract  # noqa: PLC0415
    import run_common  # noqa: PLC0415
    import section_run  # noqa: PLC0415
    import section_session  # noqa: PLC0415

    script = RunScript()
    payload = section_run._load_or_build_payload(case.survey, section="LS")
    extract = questionnaire_extract.read_or_load(
        case.survey, payload, runner_factory=script.factory, say=lambda _line: None)
    find = questionnaire_extract.find_from_extract(
        case.survey, payload, extract, section="LS",
        extract_revision=payload.revision)
    result = section_session.run_section_fill(
        case.survey, payload, section="LS", variables=["lstatus"], find=find,
        runner_factory=script.factory,
        column_loader=run_common._column_loader(payload))
    attempt = result.attempts["lstatus"]
    section_run._execute_and_persist(case.survey, payload, attempt, section="LS")
    if approve:
        checker = json.loads((attempt / proposal_review.CHECKER_RECORD)
                             .read_text(encoding="utf-8"))
        proposal_review.save_approval(
            attempt, review_acknowledged=checker["status"] == "review")
    return attempt

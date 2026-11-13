"""Approved results feed later cards (build B1, spec R5 and D1 to D6).

Added (2026-09-30, B1 run loop, stage 3). The owner's go-ahead: "R5 "Approve
R5" (after "ok perfect, yes thats exactly the solution im looking for"); D1
to D6 "approve d1-d6"." Spec R5: "After [a], keep the approved result column
in memory. No row value goes to disk."

Every column, code, label and value in here is invented. One scripted
runner answers every session (run_fixtures.py), so no model call and no
network call happen. The payloads, the finds, the fills, the transport, the
executor, the Stata render, the checks, the cards and the decisions stay
real. The invented survey has four people: one below the labor age, one
employed and two outside the labor force.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import card_conversation  # noqa: E402
import checker_layer  # noqa: E402
import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import specialized_checks  # noqa: E402
import survey_run  # noqa: E402
import template_adapter  # noqa: E402
from test_checker_layer import handler_result  # noqa: E402
from test_schema_catalog import base  # noqa: E402
import test_section_run as run_tests  # noqa: E402
from test_unresolved_card import calculation  # noqa: E402

NOTE = "Use the approved labor status."
SHA = "d" * 64
# The invented columns of the job tests.
COLUMNS = {"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
           "age": [12, 35, 48, 62], "hours": [40, 20, 35, 10],
           "firm_lo": [1, 5, 10, 1], "firm_hi": [4, 9, 49, 4]}
# q_work is 1, 2, 1, 2, so the fixture lstatus is 1 for a yes and 3 for a
# no. The person aged 12 is below the labor age of 15 (decision D1).
LSTATUS = [None, 3, 1, 3]
COPIES = {"whours": "hours", "firmsize_l": "firm_lo", "firmsize_u": "firm_hi"}


def boxes(lines):
    """The card titles in the order the run shows them.

    CHANGED (2026-10-02, card titles): read with rf.shown_cards, because no
    card title holds "GLD HARMONIZATION - TST_2024_LFS - " now. Owner,
    2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
    variable?". The lstatus card is "lstatus" and was "labor status", the
    name that the do-file template writes."""
    return rf.shown_cards(lines)


def job_copy(variable: str, column: str, *, scope_lstatus: bool = False) -> dict:
    """An invented copy of one job column. With ``scope_lstatus`` its scope
    reads the approved lstatus, and it declares the dependency with no pin:
    the transport fills the pin."""
    proposal = base(variable)
    proposal["sources"] = [{"id": column, "kind": "raw_answer", "missing_codes": []}]
    proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": column,
                             "page": None, "quote": None}]
    proposal["domain"] = {}
    proposal["construction"] = {
        "strategy": "direct_copy", "source_id": column,
        "conversion": "lossless_numeric", "evidence_refs": ["e1"],
        "explanation": "Copy the invented column.",
    }
    if scope_lstatus:
        proposal["scope"]["applies_if"] = {"input": {"gld_variable": "lstatus"},
                                           "operator": "eq", "value": 1}
        proposal["dependencies"] = ["lstatus"]
        proposal["dependency_revisions"] = {}
    return proposal


# CHANGED (2026-10-01, B2 new constructions): the constants card of the
# fixture is approvable (its five results pass). Spec S1: "One summary card
# for the six, with one approval".
APPROVABLE = {"age", "subnatid1", "urban", "minlaborage", "lstatus", "icls_v",
              rf.CONSTANTS_CARD, *COPIES}


def card(variable: str, cards) -> list[str]:
    """The answers of one card. A name in ``cards`` gets its own answers.
    Another approvable card gets [a], and every other card gets [k].

    CHANGED (2026-10-01, B4b item 15): an approvable card got [a] and
    "reviewed". [a] approves a review result at once now, so the answer is
    [a] alone. Owner, 2026-10-01: "Can we also remove the checker in the
    output? we dont need that". The spec: "The "Type reviewed" prompt goes
    away."
    """
    if variable in cards:
        return list(cards[variable])
    return ["a"] if variable in APPROVABLE else ["k"]


def run_answers(**cards) -> list[str]:
    """The answers of every card, in card order.

    CHANGED (2026-10-01, B2 new constructions): the cards come from
    run_fixtures.card_names(): one constants card, and the automatic cards
    after their parents (B2 plan, R7). B1 gave one answer for each name of
    Agent.variables."""
    return [answer for variable in rf.card_names()
            for answer in card(variable, cards)]


def start_of(variable: str, **cards) -> int:
    """The index of the first answer of one card in run_answers().

    CHANGED (2026-10-01, B2 new constructions): over run_fixtures.card_names()."""
    count = 0
    for name in rf.card_names():
        if name == variable:
            return count
        count += len(card(name, cards))
    raise AssertionError(f"{variable} is not in the agent table")


class JobRunCase(rf.RunCase):
    """The invented survey with an age below 15, hours and firm sizes."""

    def setUp(self):
        self.case = rf.payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns=COLUMNS,
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement",
                          "hours": "Hours worked last week",
                          "firm_lo": "Firm size, lower bound",
                          "firm_hi": "Firm size, upper bound"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / rf.payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")

    def script(self, *, scope_lstatus=True, **proposals) -> rf.RunScript:
        script = rf.RunScript()
        for variable, column in COPIES.items():
            script.find_columns[variable] = [column]
            script.proposals[variable] = (
                lambda _opening, variable=variable, column=column: job_copy(
                    variable, column,
                    scope_lstatus=scope_lstatus and variable == "whours"))
        for variable, build in proposals.items():
            script.proposals[variable] = build
        return script

    def run_all(self, script, *answers, **options):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=factory, **options)
        return code, lines, held

    def attempt(self, variable) -> Path:
        pointer = json.loads((self.work / "variables" / variable
                              / "current.json").read_text())
        return self.work / pointer["attempt_ref"]

    def record(self, variable, name) -> dict:
        return json.loads((self.attempt(variable) / name).read_text())

    def finding(self, variable, check) -> dict:
        report = self.record(variable, proposal_review.CHECKER_RECORD)["report"]
        return next(item for item in report["findings"] if item["check"] == check)


class TheJobCardTests(JobRunCase):
    """Spec Proof: "a LAB check that reads the approved lstatus"."""

    def test_the_job_card_reads_the_approved_lstatus_in_the_same_pass(self):
        script = self.script()
        code, lines, held = self.run_all(script, *run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # D1: the lstatus approval is complete, and the rule cleared the
        # person below the labor age.
        approval = self.record("lstatus", proposal_review.APPROVAL_RECORD)
        self.assertEqual(proposal_review.COMPLETE_LSTATUS_RESULT,
                         approval["approval_scope"])
        result = self.record("lstatus", proposal_review.RESULT_RECORD)
        self.assertEqual({"status": "applied", "rows_set_missing": 1},
                         result["diagnostics"]["labor_age_gate"])
        self.assertEqual({"age", "minlaborage"}, set(result["approved_inputs"]))
        self.assertIn("replace lstatus = . if missing(age)",
                      (self.attempt("lstatus") / proposal_review.RENDERED_BLOCK)
                      .read_text())
        # The JOB payload lists the approval, and the transport filled the
        # pin of the whours proposal (the script sent no pin).
        # CHANGED (2026-10-26, cards at the end): the JOB fill runs before
        # the lstatus card, so the JOB payload lists lstatus as a deferred
        # dependency and not as an approval, and the transport writes the
        # pin DRAFT. The assertions were the approval pin in the
        # approved_dependencies of the JOB fill and in the whours proposal.
        # The result keeps the property: result.json below pins the real
        # approval. Owner, 2026-10-26: "all the variable cards would just
        # happen in the end".
        pin = approval["identity"]["result_revision"]
        fill = next(item for item in script.sessions
                    if item.get("kind") == "section_fill_task"
                    and item["section"] == "JOB")
        shared = fill["opening"]["shared_payload"]
        self.assertNotIn("lstatus", shared["approved_dependencies"])
        self.assertIn("lstatus", shared["deferred_dependencies"])
        proposal = self.record("whours", "proposal.json")
        self.assertEqual({"lstatus": proposal_transport.DRAFT_DEPENDENCY_REVISION},
                         proposal["dependency_revisions"])
        # The whours card passes the employed-universe check with the
        # approved lstatus, and only the employed person keeps hours.
        self.assertEqual("pass", self.finding("whours", "employed_universe")["status"])
        self.assertEqual("pass", self.finding("whours", "dependency_revision")["status"])
        summary = self.record("whours", proposal_review.RESULT_RECORD)
        self.assertEqual({"lstatus": pin}, summary["approved_inputs"])
        self.assertEqual(3, summary["summary"]["missing_rows"])
        self.assertIn("whours approved", text)
        # A result with no approved input keeps the result.json of before.
        self.assertNotIn("approved_inputs",
                         self.record("subnatid1", proposal_review.RESULT_RECORD))

    def test_the_fixed_line_clears_a_job_copy_with_no_declared_dependency(self):
        # Spec R5: "Apply the fixed lines of the GLD template blocks ... in
        # Python too". whours declares nothing; the run gives it the
        # approved lstatus as an approved column.
        code, lines, _held = self.run_all(self.script(scope_lstatus=False),
                                          *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        proposal = self.record("whours", "proposal.json")
        self.assertEqual([], proposal["dependencies"])
        summary = self.record("whours", proposal_review.RESULT_RECORD)
        self.assertEqual(3, summary["summary"]["missing_rows"])
        self.assertEqual({"lstatus"}, set(summary["approved_inputs"]))
        self.assertEqual("pass", self.finding("whours", "employed_universe")["status"])

    def test_an_unapproved_dependency_is_refused_at_the_fill(self):
        # The other direction of the pins: ocusec names empstat, which has
        # no approval, so the transport refuses it and the card is unresolved.
        def ocusec(_opening):
            proposal = job_copy("ocusec", "hours")
            proposal["scope"]["applies_if"] = {
                "input": {"gld_variable": "empstat"}, "operator": "eq", "value": 1}
            proposal["dependencies"] = ["empstat"]
            proposal["dependency_revisions"] = {"empstat": SHA}
            return proposal

        script = self.script(ocusec=ocusec)
        script.find_columns["ocusec"] = ["hours"]
        code, lines, _held = self.run_all(script, *run_answers(ocusec=["k"]))
        self.assertEqual(0, code, "\n".join(lines))
        task = self.record("ocusec", "task.json")
        self.assertEqual("fill_failed", task["origin"])
        self.assertEqual("approved", proposal_review.outcome(self.attempt("whours")))


class TheSkippedParentTests(JobRunCase):
    """Decision D3: "A skipped or unresolved parent makes its dependents
    unresolved, with no model call.\""""

    def test_a_skipped_lstatus_makes_every_later_card_wait(self):
        script = self.script()
        # CHANGED (2026-10-27, the card agent): the scripted agent of the
        # whours talk answers NOTE in text. A change can run on a waiting
        # card now, so the default agent (a submit) would revise the card.
        # This is an input change. Owner, 2026-10-26: "Yes please".
        script.talk_with = lambda opening, first: []
        # CHANGED (2026-10-20, the waiting cards): [s] on the whours card
        # that waits opens the talk, so an empty line ends the talk before
        # [k]. The answers were "s", NOTE, "k": [s] asked for a note and
        # showed the same card again. Owner, 2026-10-20, issue 4 option A:
        # "Yes do this".
        answers = run_answers(lstatus=["k"], icls_v=["k"], firmsize_l=["k"],
                              firmsize_u=["k"], whours=["s", NOTE, "", "k"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # No find and no fill for the four agents after LS.
        # CHANGED (2026-10-26, cards at the end): the four agents after LS
        # run their finds, and JOB its fill, before the lstatus card, because
        # the lstatus proposal is a draft then. The assertions were the finds
        # ["SUR", "DEM", "GEO", "EDU"] and the fills ["DEM", "GEO", "LS"],
        # and a "waits for" card for every later variable. Every later
        # variable still gets the "waits for" card of before at its card: a
        # JOB proposal by the parent check, and a variable that the find
        # marked no_source by the check of a card with no proposal. The
        # property stays: the card pass makes no request for a later card;
        # the only request after the fills is the talk of [s]. Owner,
        # 2026-10-26: "all the variable cards would just happen in the end".
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"],
                         script.sections("section_find_task"))
        self.assertEqual(["DEM", "GEO", "LS", "JOB"],
                         script.sections("section_fill_task"))
        kinds = script.kinds()
        self.assertEqual(["card_conversation_task"],
                         kinds[kinds.index("card_conversation_task"):])
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        later = ["icls_v", *(name for code_ in ("JOB", "IND", "OCC", "WAGE", "SEC")
                             for name in schema_catalog.agent_variables(code_))]
        # The card names every parent with no approval, so a version
        # constant names its partner.
        parents = {"firmsize_u": "lstatus and firmsize_l",
                   "unempldur_u": "lstatus and unempldur_l",
                   "unitwage": "lstatus and wage_no_compen",
                   # CHANGED (2026-11-12, section 10): the pair of the second
                   # job, as unitwage.
                   "unitwage_2": "lstatus and wage_no_compen_2",
                   "isic_version": "industrycat_isic",
                   "isco_version": "occup_isco"}
        for variable in later:
            task = self.record(variable, "task.json")
            self.assertEqual(("waits_for", parents.get(variable, "lstatus")),
                             (task["origin"], task["waits_for"]), variable)
        # CHANGED (2026-10-20, the waiting cards): [s] on the waits_for card
        # opens one talk in question mode. The agent's change request gets
        # the plain line, and no change session and no fill start. The card
        # does not change, so it shows once and keeps its origin. The test
        # asserted 2 whours cards, because the note wrote the same card
        # again with no request.
        self.assertEqual(1, boxes(lines).count("whours"))
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        # CHANGED (2026-10-27, the card agent): one talk with no mode, and
        # no line WAITS_NO_CHANGE (gone). The test asserted the mode
        # "question", no change session and the line. Owner, 2026-10-26:
        # "Yes please" (one session).
        self.assertEqual([None], [item["opening"].get("mode") for item in talks])
        self.assertEqual({"parents": ["lstatus"]},
                         {"parents": talks[0]["opening"]["waits_for"]["parents"]})
        self.assertIn("--section LS", talks[0]["opening"]["waits_for"]["route"])
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertNotIn(proposal_review._NOTE_PROMPT, text)
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7). The
        # constants card approves its 5 constants, and countrycode, hhid, pid
        # and the 4 automatic cards add 7 unresolved.
        # The B1 line was "4 approved, 1 skipped, 34 unresolved".
        # CHANGED (2026-10-04, build D2a): 4 more unresolved. hsize waits for
        # hhid (keys_unclear on this fixture), and nlfreason, potential_lf
        # and underemployment get cards in JOB now (they were on the waiting
        # list). Owner, 2026-10-04: "1 2 6 7... I think pretty much they are
        # all important".
        # CHANGED (2026-11-12, section 10): 58 unresolved, it was 45: the 11
        # second-job variables wait for lstatus, and their 2 automatic
        # variables wait for their parents.
        self.assertIn("TST_2024_LFS: 9 approved, 1 skipped, 58 unresolved", text)

    def test_k_on_firmsize_l_gives_firmsize_u_a_waits_for_card_and_no_new_fill(self):
        script = self.script()
        code, lines, _held = self.run_all(script, *run_answers(firmsize_l=["k"],
                                                               firmsize_u=["k"]))
        self.assertEqual(0, code, "\n".join(lines))
        task = self.record("firmsize_u", "task.json")
        self.assertEqual(("waits_for", "firmsize_l"),
                         (task["origin"], task["waits_for"]))
        # The model attempt of firmsize_u stays in its folder.
        model = self.attempt("firmsize_u").parent / task["model_attempt"]
        self.assertEqual("direct_copy", json.loads(
            (model / "proposal.json").read_text())["construction"]["strategy"])
        self.assertEqual(["JOB"], [section for section in
                                   script.sections("section_fill_task")
                                   if section == "JOB"])
        # The other direction: whours, whose parent is approved, is approved.
        self.assertEqual("approved", proposal_review.outcome(self.attempt("whours")))

    def test_s_on_the_lstatus_waits_for_card_answers_and_changes_nothing(self):
        # C6: "[s] on a waits_for card while the parent is still not
        # approved gives the same card again with no model call." Here age
        # has no approval, so lstatus waits for age.
        # CHANGED (2026-10-20, the waiting cards): the test was
        # test_s_on_the_lstatus_waits_for_card_makes_no_request. [s] now
        # makes one question request, and the card does not change.
        script = rf.RunScript()
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because
        # [a] approves a review result at once. Owner, 2026-10-01: "Can we
        # also remove the checker in the output? we dont need that". The
        # spec: "The "Type reviewed" prompt goes away."
        # CHANGED (2026-10-04, lstatus fix A1, F8): [s] on the lstatus card
        # that waits asks no note now. It shows one line that says why no
        # agent runs, and the key row of the same card comes back, so the
        # answers lose NOTE and the card shows once (it showed twice, after
        # the note wrote the same card again). Owner, 2026-10-04: "the spawn
        # agent still ask what should the agent change, you need to do a deep
        # review of lstatus somethings wrong there". The rule of C6 stays: no
        # model call, and the same card.
        # CHANGED (2026-10-20, the waiting cards): [s] on the lstatus card
        # that waits opens the talk in question mode, so the answers hold a
        # question and the empty line that ends the talk. The talk is one
        # paid request in question mode; the agent's change request gets the
        # plain line WAITS_NO_CHANGE, and no change session and no fill
        # start. The test asserted the line WAITS_NO_AGENT and no talk.
        # The rest of C6 stays: no new fill, and the same card. Owner,
        # 2026-10-20, issue 4 option A: "Yes do this".
        # CHANGED (2026-10-27, the card agent): the scripted agent answers
        # the question in text, and the line WAITS_NO_CHANGE is gone. The
        # test asserted that line and no change session. The card does not
        # change, as before. Owner, 2026-10-26: "Yes please".
        script.talk_with = lambda opening, first: []
        ask, lines, held = self.answers("a", "s", "why does it wait?", "", "k", "k")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(["questionnaire_read_task", "section_fill_task",
                          "card_conversation_task"], script.kinds())
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        self.assertEqual(1, boxes(lines).count("lstatus"))
        self.assertNotIn(card_conversation.REVISED, text)
        self.assertNotIn(section_run.WAITS_NO_AGENT.format(
            variable="lstatus", names="age", them="it has"), text)
        self.assertNotIn(proposal_review._NOTE_PROMPT, text)
        self.assertIn("waits for age", text)
        task = self.record("lstatus", "task.json")
        self.assertEqual(("waits_for", "age"), (task["origin"], task["waits_for"]))

    def test_s_on_a_cannot_run_card_opens_a_conversation(self):
        # The other direction of the [s] rule: a card whose parents are
        # approved (GEO has none) runs one small fill on [s].
        # CHANGED (2026-10-01, B4b item 13): the test was
        # test_s_on_a_cannot_run_card_makes_one_small_fill, and it asserted 2
        # fills with the note in the second. [s] on the cannot_run card now
        # opens one conversation with the note as person_message, and no
        # second fill runs. Owner, 2026-10-01: "lets just do A... then that
        # convesatoin agent can also revise the proposal".
        case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        case.setUp()
        self.addCleanup(case.doCleanups)
        script = run_tests.Script()
        script.proposals["subnatid1"] = calculation
        # CHANGED (2026-10-27, the card agent): the cannot_run card is an
        # unresolved card, so [s] starts the resolve turn at once with no
        # typed message: one conversation whose opening holds ``resolve``.
        # The scripted agent sends the calculation again, so the card
        # cannot run again, and [k] and [a] decide the two cards. The test
        # typed NOTE and asserted two conversations and NOTE as the
        # person_message. Owner, 2026-10-26: "Yes please" (on an unresolved
        # card [s] resolves it).
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The checks are
        # as before. Owner, 2026-11-12: "it doesnt let me ask a question...
        # it just auto-prompts for me".
        code, lines = case.front_door(script, "yes", "s", "", "k", "a")
        self.assertEqual(0, code, "\n".join(lines))
        kinds = [item.get("opening", {}).get("message_type")
                 for item in script.sessions]
        self.assertEqual(1, kinds.count("section_fill_task"))
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(1, len(talks))
        self.assertNotIn("person_message", talks[0]["opening"])
        self.assertTrue(talks[0]["opening"]["resolve"]["issues"])
        self.assertEqual("cannot_run", talks[0]["opening"]["card"]["origin"])


class TheResumeTests(JobRunCase):
    """Spec R5: "On a resume, execute each approved proposal again in run
    order, and compare its result_revision with approval.json.\""""

    def test_a_resume_rebuilds_the_approved_columns_with_no_request(self):
        # The first run pauses at empstat, the first JOB card, after the JOB
        # fill and before whours runs.
        answers = run_answers()
        first = answers[:start_of("empstat")]
        code, lines, _held = self.run_all(self.script(), *first)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertFalse((self.attempt("whours") / proposal_review.RESULT_RECORD).exists())
        code, lines, held = self.run_all(None, *answers[len(first):])
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        self.assertNotIn("lstatus", boxes(lines))
        self.assertIn("0 requests", text)
        # whours ran in the second pass with the replayed lstatus.
        self.assertEqual("pass", self.finding("whours", "employed_universe")["status"])
        summary = self.record("whours", proposal_review.RESULT_RECORD)
        self.assertEqual(3, summary["summary"]["missing_rows"])

    def test_an_approval_from_an_earlier_pass_adds_the_replayed_column(self):
        # C16: [a] on a card whose attempt ran in an earlier pass. The first
        # run pauses at the firmsize_l card after its check.
        answers = run_answers()
        first = answers[:start_of("firmsize_l")]
        code, lines, _held = self.run_all(self.script(), *first)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertEqual("review", proposal_review.inspect_attempt(
            self.attempt("firmsize_l")).next_action)
        code, lines, _held = self.run_all(None, *answers[len(first):])
        self.assertEqual(0, code, "\n".join(lines))
        # firmsize_u read the replayed firmsize_l: the pair check ran.
        pair = self.finding("firmsize_u", "paired_interval")
        self.assertEqual("pass", pair["status"])
        self.assertNotEqual(specialized_checks.PAIR_LATER, pair["message"])
        self.assertEqual({"lstatus", "firmsize_l"}, set(self.record(
            "firmsize_u", proposal_review.RESULT_RECORD)["approved_inputs"]))

    def test_the_one_agent_command_replays_the_earlier_agents_and_writes_nothing(self):
        code, lines, _held = self.run_all(self.script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        files = sorted(path for path in self.work.rglob("*"))
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "JOB", state=state)
        self.assertEqual(sorted(path for path in self.work.rglob("*")), files)
        # CHANGED (2026-10-01, B2 new constructions): the 5 approved survey
        # constants of SUR replay too (spec S1). B1 had the 6 names below.
        self.assertEqual({"age", "subnatid1", "urban", "minlaborage", "lstatus",
                          "icls_v", *rf.FIXTURE_CONSTANTS},
                         set(state.approved.names()))
        self.assertEqual(LSTATUS, state.approved.column("lstatus"))
        # The other direction: an earlier payload that does not load counts
        # as not approved, and nothing is built.
        (self.work / "payloads" / "current-DEM.json").unlink()
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "JOB", state=state)
        self.assertNotIn("age", state.approved)
        self.assertNotIn("lstatus", state.approved)
        self.assertFalse((self.work / "payloads" / "current-DEM.json").exists())

    def test_a_changed_replay_gives_result_changed_and_its_dependents_wait(self):
        code, lines, _held = self.run_all(self.script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        real = approved_columns.replay

        def changed(survey, payload, attempt, **options):
            values, revision = real(survey, payload, attempt, **options)
            if Path(attempt).parent.parent.name == "lstatus":
                return values, SHA
            return values, revision

        with mock.patch.object(approved_columns, "replay", side_effect=changed):
            code, lines, held = self.run_all(None, *(["k"] * 5))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        # CHANGED (2026-10-27, check audit): the changed lstatus result gets a
        # free copy of the same proposal (origin result_changed_copy) with one
        # NOTES flag, so its card is a normal card that [a] can approve with
        # no model call. A skipped normal card shows again at the end of the
        # run, so lstatus shows twice. The test asserted the unresolved card
        # result_changed ("the approved result changed") and five cards.
        # Owner, 2026-10-26: "Stop being so anal". The dependents still wait,
        # and no request runs.
        self.assertEqual(["lstatus", "icls_v", "firmsize_l", "firmsize_u",
                          "whours", "lstatus"], boxes(lines))
        flat = " ".join(text.split())
        self.assertIn(section_run.RESULT_CHANGED_FLAG.format(variable="lstatus"), flat)
        self.assertNotIn("Unresolved: approval is unavailable", text.split("lstatus >")[0])
        task = self.record("lstatus", "task.json")
        self.assertEqual("result_changed_copy", task["origin"])
        self.assertTrue(task["copied_from"])
        for variable in ("icls_v", "firmsize_l", "firmsize_u", "whours"):
            task = self.record(variable, "task.json")
            self.assertEqual("waits_for", task["origin"], variable)
        self.assertIn("0 requests", text)

    def test_a_copy_that_the_check_refuses_keeps_the_unresolved_card(self):
        # Added (2026-10-27, check audit): the guard next to the free copy.
        # A copy that the check of the proposal refuses gives the unresolved
        # card result_changed, as before, so no result that the check
        # refuses reaches a card with [a].
        code, lines, _held = self.run_all(self.script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        real = approved_columns.replay

        def changed(survey, payload, attempt, **options):
            values, revision = real(survey, payload, attempt, **options)
            if Path(attempt).parent.parent.name == "lstatus":
                return values, SHA
            return values, revision

        with mock.patch.object(approved_columns, "replay", side_effect=changed), \
                mock.patch.object(section_run, "_copied_attempt",
                                  side_effect=ValueError("invented refusal")):
            code, lines, _held = self.run_all(None, *(["k"] * 5))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual("result_changed", self.record("lstatus", "task.json")["origin"])
        self.assertIn("the approved result changed", text)

    def test_a_changed_replay_can_be_approved_with_no_model_call(self):
        # Added (2026-10-27, check audit): [a] on the free copy approves the
        # new result, the store gets it, and no request runs.
        code, lines, _held = self.run_all(self.script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        real = approved_columns.replay

        def changed(survey, payload, attempt, **options):
            values, revision = real(survey, payload, attempt, **options)
            if Path(attempt).parent.parent.name == "lstatus":
                return values, SHA
            return values, revision

        with mock.patch.object(approved_columns, "replay", side_effect=changed):
            code, lines, _held = self.run_all(None, "a", *(["k"] * 8))
        text = "\n".join(lines)
        self.assertEqual("lstatus", boxes(lines)[0], text)
        self.assertIn("lstatus approved", text)
        self.assertEqual("result_changed_copy", self.record("lstatus", "task.json")["origin"])
        self.assertTrue((self.attempt("lstatus") / proposal_review.APPROVAL_RECORD).is_file())
        self.assertIn("0 requests", text)

    def test_a_stale_approval_is_counted_and_not_reopened(self):
        code, lines, _held = self.run_all(self.script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        real = proposal_review.approved_inputs

        def older(attempt):
            found = real(attempt)
            if Path(attempt).parent.parent.name == "whours":
                return {"lstatus": SHA}
            return found

        with mock.patch.object(proposal_review, "approved_inputs", side_effect=older):
            code, lines, held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], boxes(lines))
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7). The
        # constants card approves its 5 constants, and countrycode, hhid, pid
        # and the 4 automatic cards add 7 unresolved.
        # The B1 lines were "9 approved (1 stale), 0 skipped, 30 unresolved"
        # and "9 approved, 0 skipped".
        # CHANGED (2026-10-04, build D2a): 4 more unresolved. hsize waits for
        # hhid (keys_unclear on this fixture), and nlfreason, potential_lf
        # and underemployment get cards in JOB now (they were on the waiting
        # list). Owner, 2026-10-04: "1 2 6 7... I think pretty much they are
        # all important".
        # CHANGED (2026-11-12, section 10): 54 unresolved, it was 41: the 11
        # second-job variables and their 2 automatic variables.
        self.assertIn("TST_2024_LFS: 14 approved (1 stale), 0 skipped, 54 unresolved",
                      text)
        # The other direction: with the real records, nothing is stale.
        code, lines, _held = self.run_all(None)
        self.assertIn("TST_2024_LFS: 14 approved, 0 skipped", "\n".join(lines))


class TheSameNameTests(JobRunCase):
    """A parent whose raw column has the name of its GLD variable.

    Added (2026-10-01, B1 run loop, verifier round 1). Spec R5: "Apply the
    fixed lines of the GLD template blocks ... in Python too, so that Python
    and Stata give the same rows." The Stata age block keeps the raw column
    under its preserved name (`clonevar age_orig = age`, `drop age`, `rename
    ... age`), so the later lstatus block reads the GLD age. Before this fix
    the executor refused the case, and the lstatus card was a local failure.
    The invented raw age holds the code 99 for the fourth person, and the
    age proposal makes 99 missing."""

    RAW_AGE = [12, 35, 48, 99]

    def setUp(self):
        # The invented survey of the job tests, with the code 99 in age.
        with mock.patch.dict(COLUMNS, {"age": self.RAW_AGE}):
            super().setUp()

    def age_script(self) -> rf.RunScript:
        return self.script(age=lambda _opening: rf.age_copy())

    def test_the_lstatus_card_reads_the_approved_age_in_place_of_the_raw_age(self):
        script = self.age_script()
        code, lines, held = self.run_all(script, *run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # The age card reads the raw column, and the code 99 is missing.
        self.assertEqual(1, self.record("age", proposal_review.RESULT_RECORD)[
            "summary"]["missing_rows"])
        # One lstatus proposal. Its card is a checked card, not a local
        # failure, and its approval is complete.
        # CHANGED (2026-10-05, option B): the assertion was one lstatus
        # session ("harmonization_specialist_task"). The LS fill fills
        # lstatus now, so the one LS fill holds the lstatus task. The
        # lstatus review, option B: "move lstatus onto the normal LS fill".
        self.assertEqual(1, lstatus_fills(script))
        self.assertIsNone(proposal_review.inspect_attempt(
            self.attempt("lstatus")).failure_stage)
        self.assertEqual(proposal_review.COMPLETE_LSTATUS_RESULT, self.record(
            "lstatus", proposal_review.APPROVAL_RECORD)["approval_scope"])
        # D1 with the GLD age: the person aged 12 and the person with the
        # code 99 (a blank GLD age) lose lstatus. The raw age 99 is above
        # 15, so with the raw age the rule clears 1 row only.
        result = self.record("lstatus", proposal_review.RESULT_RECORD)
        self.assertEqual({"status": "applied", "rows_set_missing": 2},
                         result["diagnostics"]["labor_age_gate"])
        self.assertEqual({"age", "minlaborage"}, set(result["approved_inputs"]))
        for check in ("labor_age_universe", "input_preservation"):
            self.assertEqual("pass", self.finding("lstatus", check)["status"], check)
        # marital (its parent is age) keeps its no_source card with no
        # local failure.
        self.assertEqual("no_source", self.record("marital", "task.json")["origin"])
        self.assertIsNone(proposal_review.inspect_attempt(
            self.attempt("marital")).failure_stage)
        # The later agents use the approved lstatus: only the third person
        # is employed.
        for variable in ("icls_v", "whours", "firmsize_l", "firmsize_u"):
            self.assertEqual("approved", proposal_review.outcome(
                self.attempt(variable)), variable)
        self.assertEqual(3, self.record("whours", proposal_review.RESULT_RECORD)[
            "summary"]["missing_rows"])

    def test_a_rerun_replays_the_approved_age_and_lstatus_with_no_request(self):
        code, lines, _held = self.run_all(self.age_script(), *run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        code, lines, held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], boxes(lines))
        self.assertIn("0 requests", text)
        # The replay of age reads the raw column. The replay of lstatus
        # reads the approved age. Both equal approval.json.
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "JOB", state=state)
        self.assertEqual([12, 35, 48, None], state.approved.column("age"))
        self.assertEqual([None, 3, 1, None], state.approved.column("lstatus"))

    def test_a_skipped_age_never_makes_the_raw_age_an_approved_age(self):
        # The other direction: with no approved age, the raw column age is
        # no parent. lstatus waits for age, and no lstatus session runs.
        script = self.age_script()
        answers = run_answers(age=["k"], lstatus=["k"], icls_v=["k"],
                              firmsize_l=["k"], firmsize_u=["k"], whours=["k"])
        code, lines, held = self.run_all(script, *answers)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        task = self.record("lstatus", "task.json")
        self.assertEqual(("waits_for", "age"), (task["origin"], task["waits_for"]))
        # CHANGED (2026-10-05, option B): the assertion was no lstatus
        # session. lstatus has no session now, so the check is that no fill
        # holds the lstatus task (no lstatus proposal is bought).
        # CHANGED (2026-10-26, cards at the end): the LS fill runs before the
        # age card, while the age proposal is a draft, so one fill holds the
        # lstatus task. The assertion was 0 fills. The owner accepted that a
        # later fill is paid before its parent card ("I think 2 is the
        # relevant one"). The rule of the test stays, and it is checked
        # more strongly: the lstatus proposal never ran, so no number of
        # lstatus came from the raw age, and lstatus has no approval.
        self.assertEqual(1, lstatus_fills(script))
        model = self.attempt("lstatus").parent / task["model_attempt"]
        self.assertFalse((model / proposal_review.RESULT_RECORD).exists())
        self.assertNotEqual("approved", proposal_review.outcome(self.attempt("lstatus")))


def lstatus_fills(script: rf.RunScript) -> int:
    """The fills of a scripted run whose batch holds lstatus (Added
    2026-10-05, option B: the LS fill fills lstatus)."""
    return sum(1 for item in script.sessions
               if item.get("kind") == "section_fill_task"
               and "lstatus" in [task["variable"] for task in
                                 item["opening"]["tasks"]["variables"]])


def age_scope(variable: str, column: str) -> dict:
    """An invented copy whose scope reads the approved age (age >= 15). It
    declares the dependency with no pin: the transport fills the pin.

    Added (2026-10-01, B1 run loop, verifier round 2)."""
    proposal = job_copy(variable, column)
    proposal["scope"]["applies_if"] = {"input": {"gld_variable": "age"},
                                       "operator": "ge", "value": 15}
    proposal["dependencies"] = ["age"]
    proposal["dependency_revisions"] = {}
    return proposal


class TheDeclaredSameNameTests(JobRunCase):
    """A declared dependency on an approved variable whose raw column has
    its name.

    Added (2026-10-01, B1 run loop, verifier round 2). Spec R5: "The fill
    may then declare a dependency on them". The fill prompt asks for
    verified_gld_variable_retained for a column with the GLD name, and it
    lets a proposal declare an approved result. Before this fix the two
    together gave a local failure card ("Dependency columns collide with
    assembled columns: age"), and the proposal could never be approved. The
    invented raw age holds the code 99 for the fourth person."""

    RAW_AGE = [12, 35, 48, 99]

    def setUp(self):
        with mock.patch.dict(COLUMNS, {"age": self.RAW_AGE}):
            super().setUp()

    def rerun_shows_nothing(self):
        """A rerun replays each approval with its declared age: no card and
        no request."""
        code, lines, _held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], boxes(lines))
        self.assertIn("0 requests", text)

    def test_whours_declares_the_retained_age_and_is_approved(self):
        # The case of the verifier: the raw age is the GLD age
        # (verified_gld_variable_retained), and whours declares age.
        script = self.script(whours=lambda _opening: age_scope("whours", "hours"))
        code, lines, held = self.run_all(script, *run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        attempt = self.attempt("whours")
        self.assertIsNone(proposal_review.inspect_attempt(attempt).failure_stage)
        self.assertEqual("approved", proposal_review.outcome(attempt))
        self.assertIn("whours approved", text)
        pin = self.record("age", proposal_review.APPROVAL_RECORD)[
            "identity"]["result_revision"]
        # CHANGED (2026-10-26, cards at the end): the JOB fill runs before
        # the age card, so the transport writes the pin DRAFT for the
        # deferred age. The assertion was the approval pin in the proposal.
        # The card binds the pin to the approval, and result.json records
        # that pin (checked below, a new assertion). Owner, 2026-10-26: "all
        # the variable cards would just happen in the end".
        self.assertEqual({"age": proposal_transport.DRAFT_DEPENDENCY_REVISION},
                         self.record("whours", "proposal.json")["dependency_revisions"])
        for check in ("dependencies", "dependency_revision", "input_preservation",
                      "employed_universe"):
            self.assertEqual("pass", self.finding("whours", check)["status"], check)
        result = self.record("whours", proposal_review.RESULT_RECORD)
        self.assertEqual({"age", "lstatus"}, set(result["approved_inputs"]))
        self.assertEqual(pin, result["approved_inputs"]["age"])
        # Only the third person is employed.
        self.assertEqual(3, result["summary"]["missing_rows"])
        self.rerun_shows_nothing()

    def test_a_declared_age_reads_the_gld_age_in_place_of_the_raw_age(self):
        # The age proposal makes the code 99 missing, so the GLD age differs
        # from the raw age. minlaborage comes after age in template order and
        # has no fixed line, so its scope alone decides its rows. (Its
        # template block comes after the age block, so the template accepts
        # the dependency. The urban block comes before it.)
        def minlaborage(_opening):
            proposal = rf.fixed_value("minlaborage", 15)
            proposal["scope"]["applies_if"] = {"input": {"gld_variable": "age"},
                                               "operator": "ge", "value": 15}
            proposal["dependencies"] = ["age"]
            proposal["dependency_revisions"] = {}
            return proposal

        script = self.script(age=lambda _opening: rf.age_copy(),
                             minlaborage=minlaborage)
        code, lines, held = self.run_all(script, *run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        attempt = self.attempt("minlaborage")
        self.assertIsNone(proposal_review.inspect_attempt(attempt).failure_stage)
        self.assertEqual("approved", proposal_review.outcome(attempt))
        for check in ("dependency_revision", "input_preservation"):
            self.assertEqual("pass", self.finding("minlaborage", check)["status"],
                             check)
        # The GLD age is 12, 35, 48 and blank, so the first and the fourth
        # person are outside the scope. The raw age 99 would keep the fourth.
        result = self.record("minlaborage", proposal_review.RESULT_RECORD)
        self.assertEqual(2, result["summary"]["missing_rows"])
        self.assertEqual({"age"}, set(result["approved_inputs"]))
        self.rerun_shows_nothing()


def preserved_lstatus(opening):
    """The lstatus proposal of the run fixture. It keeps the invented raw
    column lstatus under the preserved name lstatus_orig.

    Added (2026-10-01, B1 run loop, verifier round 2).

    CHANGED (2026-10-05, option B): it gives the proposal of the LS fill
    (RunScript.proposals); it gave the tool call of the lstatus session.
    The proposal does not change."""
    proposal = rf.lstatus_proposal(opening)
    proposal["sources"].append({"id": "lstatus", "kind": "provided_classification",
                                "missing_codes": []})
    proposal["preserve_and_compare"] = {
        "provided_source_ids": ["lstatus"],
        "preserved_names": [{"source_id": "lstatus", "name": "lstatus_orig"}],
        "comparison": "not_needed",
        "reason": "Keep the supplied lstatus under its own name."}
    return proposal


class TheDeclaredLstatusTests(JobRunCase):
    """The example of the fill prompt (the scope lstatus == 1) on a survey
    with a raw column lstatus.

    Added (2026-10-01, B1 run loop, verifier round 2). The invented raw
    lstatus is 2 for every person, so a scope that read it would leave no
    hours."""

    def setUp(self):
        with mock.patch.dict(COLUMNS, {"lstatus": [2, 2, 2, 2]}):
            super().setUp()

    def test_whours_declares_the_approved_lstatus_and_is_approved(self):
        script = self.script()
        script.proposals["lstatus"] = preserved_lstatus
        code, lines, held = self.run_all(script, *run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        attempt = self.attempt("whours")
        self.assertIsNone(proposal_review.inspect_attempt(attempt).failure_stage)
        self.assertEqual("approved", proposal_review.outcome(attempt))
        self.assertEqual(["lstatus"], self.record("whours", "proposal.json")[
            "dependencies"])
        for check in ("dependency_revision", "input_preservation",
                      "employed_universe"):
            self.assertEqual("pass", self.finding("whours", check)["status"], check)
        # The scope reads the GLD lstatus: only the third person is employed.
        result = self.record("whours", proposal_review.RESULT_RECORD)
        self.assertEqual(3, result["summary"]["missing_rows"])
        self.assertEqual({"lstatus"}, set(result["approved_inputs"]))


def failed_lstatus(_opening):
    """An invented lstatus proposal that fails the local schema check.

    CHANGED (2026-10-05, option B): the proposal of the LS fill; it was the
    tool call of the lstatus session."""
    return {"variable": "lstatus"}


class TheFailedSessionTests(JobRunCase):
    """An LS fill that gives no valid lstatus proposal.

    Added (2026-10-01, B1 run loop, verifier round 1). Spec R6 names "the
    fill failed" as a reason of the unresolved card, and R3 asks for one
    pass. Before this fix the run stopped with exit 1 and no card, and each
    rerun started a new paid lstatus session.

    CHANGED (2026-10-05, option B): the LS fill fills lstatus, so the failed
    proposal comes from the fill and not from an lstatus session."""

    def test_a_failed_lstatus_session_gives_a_card_and_the_run_goes_on(self):
        script = self.script()
        script.proposals["lstatus"] = failed_lstatus
        answers = run_answers(lstatus=["k"], icls_v=["k"], firmsize_l=["k"],
                              firmsize_u=["k"], whours=["k"])
        code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # CHANGED (2026-10-05, option B): the assertion was one lstatus
        # session ("harmonization_specialist_task"). The LS fill fills
        # lstatus now, so one LS fill holds the lstatus task, and no lstatus
        # session runs. The lstatus review, option B: "move lstatus onto the
        # normal LS fill".
        self.assertNotIn("harmonization_specialist_task", script.kinds())
        self.assertEqual(1, lstatus_fills(script))
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        self.assertIn("lstatus", boxes(lines))
        task = self.record("lstatus", "task.json")
        self.assertEqual("fill_failed", task["origin"])
        # The failed model attempt stays in its folder.
        failed = [path for path in self.attempt("lstatus").parent.iterdir()
                  if (path / "failure.json").is_file()]
        self.assertEqual(1, len(failed))
        # D3: icls_v and every later variable wait for lstatus, and the
        # four agents after LS make no find and no fill.
        # CHANGED (2026-10-26, cards at the end): the four agents after LS
        # run their finds, and JOB its fill, before the lstatus card,
        # because lstatus has no decision then and [s] on its card can still
        # give it an approval. The assertion was the finds ["SUR", "DEM",
        # "GEO", "EDU"]. The property of the test stays: every later
        # variable waits for lstatus, and the summary line does not change.
        # The owner accepted that a later fill is paid before its parent
        # card ("I think 2 is the relevant one").
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"],
                         script.sections("section_find_task"))
        self.assertEqual(["DEM", "GEO", "LS", "JOB"], script.sections("section_fill_task"))
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        later = ["icls_v", *(name for code_ in ("JOB", "IND", "OCC", "WAGE", "SEC")
                             for name in schema_catalog.agent_variables(code_))]
        for variable in later:
            self.assertEqual("waits_for", self.record(variable, "task.json")[
                "origin"], variable)
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7). The
        # constants card approves its 5 constants, and countrycode, hhid, pid
        # and the 4 automatic cards add 7 unresolved.
        # The B1 line was "4 approved, 0 skipped, 35 unresolved, 0 open".
        # CHANGED (2026-10-04, build D2a): 4 more unresolved. hsize waits for
        # hhid (keys_unclear on this fixture), and nlfreason, potential_lf
        # and underemployment get cards in JOB now (they were on the waiting
        # list). Owner, 2026-10-04: "1 2 6 7... I think pretty much they are
        # all important".
        # CHANGED (2026-11-12, section 10): 59 unresolved, it was 46: the 11
        # second-job variables and their 2 automatic variables.
        self.assertIn("TST_2024_LFS: 9 approved, 0 skipped, 59 unresolved, 0 open",
                      text)
        # A rerun shows no card and starts no lstatus session.
        code, lines, _held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], boxes(lines))
        self.assertIn("0 requests", text)


class ThePendingGateTests(JobRunCase):
    """Decision D1 for a saved lstatus result with the rule pending."""

    def lstatus_alone(self, *answers):
        """A saved lstatus result with no approved columns: the result keeps
        the labor-age rule pending. The answer "a" approves it for routing
        only; no answer leaves it with no decision.

        CHANGED (2026-10-05, option B): the state comes from
        run_fixtures.pending_lstatus on the LS payload. It came from
        lstatus_pilot.run on the LAB payload, which is gone. The saved state
        is the same: a model attempt whose result has the gate
        pending_dependencies, with a routing-only approval or none."""
        rf.pending_lstatus(self, approve=answers[:1] == ("a",))
        return []

    def test_a_pending_result_gets_a_free_copy_with_the_rule(self):
        rf.approve_age(self)
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because
        # [a] approves a review result at once. Owner, 2026-10-01: "Can we
        # also remove the checker in the output? we dont need that". The
        # spec: "The "Type reviewed" prompt goes away."
        for answers in (("a",), (None,)):
            with self.subTest(answers=answers):
                if answers == (None,):
                    self.setUp()
                    rf.approve_age(self)
                lines = self.lstatus_alone(*answers)
                first = self.attempt("lstatus")
                self.assertEqual("pending_dependencies", self.record(
                    "lstatus", proposal_review.RESULT_RECORD)[
                        "diagnostics"]["labor_age_gate"]["status"])
                script = rf.RunScript()
                # CHANGED (2026-10-01, B3 short fixes, F2): icls_v gets "a"
                # only (it got "a" and "reviewed"). Owner: "On the short-fix:
                # yes do them". Reason: F2 removes the only review line of
                # the icls_v card of this fixture (metadata_value), so the
                # card asks no "reviewed". The check that no answer is left
                # (held) does not change.
                # CHANGED (2026-10-01, B4b item 15): no "reviewed" answers,
                # because [a] approves a review result at once. Owner,
                # 2026-10-01: "Can we also remove the checker in the output?
                # we dont need that". The spec: "The "Type reviewed" prompt
                # goes away."
                ask, lines, held = self.answers("a", "a", "a")
                code = section_run.run(self.survey, section="LS", say=lines.append,
                                       ask=ask, runner_factory=script.factory)
                self.assertEqual(0, code, "\n".join(lines))
                self.assertEqual([], held)
                # Only the small LS fill: no read and no lstatus session.
                self.assertEqual(["section_fill_task"], script.kinds())
                task = self.record("lstatus", "task.json")
                self.assertEqual(("labor_age_rule", first.name, first.name),
                                 (task["origin"], task["copied_from"],
                                  task["revision_of"]))
                self.assertEqual(proposal_review.COMPLETE_LSTATUS_RESULT, self.record(
                    "lstatus", proposal_review.APPROVAL_RECORD)["approval_scope"])

    def test_with_no_approved_age_the_pending_result_stays(self):
        # The other direction: age has no approval, so no copy is made and
        # the routing-only approval stays.
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because
        # [a] approves a review result at once. Owner, 2026-10-01: "Can we
        # also remove the checker in the output? we dont need that". The
        # spec: "The "Type reviewed" prompt goes away."
        self.lstatus_alone("a")
        first = self.attempt("lstatus")
        script = rf.RunScript()
        ask, lines, _held = self.answers("a", "k")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(first, self.attempt("lstatus"))
        self.assertEqual(proposal_review.LSTATUS_ROUTING_PENDING_AGE, self.record(
            "lstatus", proposal_review.APPROVAL_RECORD)["approval_scope"])
        # icls_v waits for lstatus, which is not a complete approval.
        self.assertEqual("waits_for", self.record("icls_v", "task.json")["origin"])


class TheStoreTests(unittest.TestCase):
    """The in-memory store of the approved columns."""

    def identity(self, scope="complete", revision=SHA):
        return {"survey_id": "TST", "input_revision": {}, "shared_payload_sha256": SHA,
                "result_revision": revision, "approval_scope": scope}

    def test_add_keeps_a_complete_approval_only(self):
        store = approved_columns.ApprovedColumns()
        store.add("lstatus", [1, 3], self.identity())
        self.assertIn("lstatus", store)
        self.assertEqual({"lstatus"}, set(store.complete()))
        with self.assertRaises(approved_columns.ApprovedColumnsError):
            store.add("age", [10, 20], self.identity(scope="routing_only"))
        with self.assertRaises(approved_columns.ApprovedColumnsError):
            store.add("panel", [1, 1], self.identity())
        with self.assertRaises(approved_columns.ApprovedColumnsError):
            store.add("age", [10, 20, 30], self.identity())
        self.assertNotIn("age", store)

    def test_inputs_split_the_declared_dependencies_and_the_parents(self):
        store = approved_columns.ApprovedColumns()
        store.add("lstatus", [1, 3], self.identity(revision="1" * 64))
        store.add("firmsize_l", [5, None], self.identity(revision="2" * 64))
        store.add("age", [30, 40], self.identity(revision="3" * 64))
        chosen = store.inputs_for("firmsize_u", {"dependencies": ["lstatus"]})
        self.assertEqual({"lstatus"}, set(chosen.dependency_columns))
        self.assertEqual({"lstatus": "1" * 64}, chosen.dependency_revisions)
        self.assertEqual({"firmsize_l"}, set(chosen.approved_columns))
        self.assertEqual({"lstatus": "1" * 64, "firmsize_l": "2" * 64}, chosen.pins)
        # age is no parent of firmsize_u, so the executor does not get it.
        chosen = store.inputs_for("firmsize_u", {"dependencies": []})
        self.assertEqual({"lstatus", "firmsize_l"}, set(chosen.approved_columns))

    def test_missing_names_the_parents_without_an_approval(self):
        store = approved_columns.ApprovedColumns()
        self.assertEqual(["lstatus", "firmsize_l"], store.missing("firmsize_u"))
        self.assertEqual(["lstatus"], store.missing("firmsize_u",
                                                    open_names=["firmsize_l"]))
        self.assertEqual(["lstatus", "firmsize_l", "age"], store.missing(
            "firmsize_u", {"dependencies": ["age"]}))
        store.add("lstatus", [1], self.identity())
        store.add("firmsize_l", [1], self.identity())
        self.assertEqual([], store.missing("firmsize_u"))
        self.assertEqual([], store.missing("subnatid1"))
        self.assertEqual("age and minlaborage",
                         approved_columns.names_text(["age", "minlaborage"]))

    def test_result_json_accepts_valid_approved_inputs_only(self):
        self.assertEqual({"lstatus": SHA},
                         proposal_review._check_approved_inputs({"lstatus": SHA}))
        for bad in ({"panel": SHA}, {"lstatus": "x"}, ["lstatus"]):
            with self.subTest(bad=bad):
                with self.assertRaises(proposal_review.ProposalReviewError):
                    proposal_review._check_approved_inputs(bad)


class TheParentTableTests(unittest.TestCase):
    """schema_catalog.NEEDS and PAIRS."""

    def order_errors(self, needs):
        order = {name: index for index, name in enumerate(
            name for agent in schema_catalog.AGENTS for name in agent.variables)}
        return [(variable, parent) for variable, parents in needs.items()
                for parent in parents
                if parent not in order or order[parent] >= order[variable]]

    def test_each_parent_comes_earlier_in_run_order(self):
        self.assertEqual([], self.order_errors(schema_catalog.NEEDS))
        # The other direction: a later parent is found.
        self.assertEqual([("lstatus", "whours")],
                         self.order_errors({"lstatus": ("age", "whours")}))

    def test_each_fixed_line_input_is_a_parent(self):
        # The 39 agent variables. nlfreason, potential_lf and underemployment
        # have fixed lines too, but they wait for build D. (B2: the 47 agent
        # variables; the 8 SUR code variables have no fixed line.)
        for agent in schema_catalog.AGENTS:
            for variable in agent.variables:
                with self.subTest(variable=variable):
                    inputs = {name for rule in template_adapter.fixed_rules(variable)
                              for name in checker_layer.fixed_rule_inputs(rule)}
                    self.assertLessEqual(inputs, set(schema_catalog.NEEDS.get(variable, ())))

    def test_each_pair_and_version_partner_is_a_parent(self):
        for second, first in schema_catalog.PAIRS.items():
            self.assertIn(first, schema_catalog.NEEDS[second])
        for version, partner in schema_catalog.VERSION_PARTNERS.items():
            self.assertIn(partner, schema_catalog.NEEDS[version])
        self.assertLessEqual(set(schema_catalog.NEEDS),
                             {name for agent in schema_catalog.AGENTS
                              for name in agent.variables})


class ThePairCheckTests(unittest.TestCase):
    """Decision D6: "A pair is checked on its second card.\""""

    def test_the_first_card_gets_one_review_line(self):
        for first, group, check in (("firmsize_l", "interval_bounds", "paired_interval"),
                                    ("unempldur_l", "interval_bounds", "paired_interval"),
                                    ("wage_no_compen", "wage", "wage_unit_pair")):
            with self.subTest(variable=first):
                result = handler_result(first, group, {first: [20, 100],
                                                       "lstatus": [1, 2]})
                found = [item for item in result["findings"] if item["check"] == check]
                self.assertEqual(1, len(found))
                self.assertEqual(("review", specialized_checks.PAIR_LATER),
                                 (found[0]["status"], found[0]["message"]))
                self.assertNotIn("blocked", {item["status"] for item in result["findings"]})

    def test_the_second_card_runs_the_pair_check(self):
        result = handler_result("firmsize_u", "interval_bounds",
                                {"firmsize_u": [10, 200], "firmsize_l": [20, 100],
                                 "lstatus": [1, 1]})
        pair = next(item for item in result["findings"]
                    if item["check"] == "paired_interval")
        self.assertEqual(("fail", 1), (pair["status"], pair["metrics"]["affected_rows"]))
        # The other direction: the second card with no first column stays
        # blocked, so it cannot be approved.
        result = handler_result("firmsize_u", "interval_bounds",
                                {"firmsize_u": [10, 200], "lstatus": [1, 1]})
        pair = next(item for item in result["findings"]
                    if item["check"] == "paired_interval")
        self.assertEqual("blocked", pair["status"])
        result = handler_result("unitwage", "wage", {"unitwage": [5, None],
                                                     "wage_no_compen": [None, 90],
                                                     "lstatus": [1, 1]})
        pair = next(item for item in result["findings"]
                    if item["check"] == "wage_unit_pair")
        self.assertEqual(("fail", 1), (pair["status"], pair["metrics"]["affected_rows"]))


class TheKeyContextTests(rf.RunCase):
    """Spec R5: "The key checks of wave get person_keys and period_keys from
    unique-id-findings.json.\""""

    def findings(self, **record):
        entry = {"dataset": "persons.dta", "candidate_key": ["hhid", "pid"],
                 "position": "M", "status": "unique_primary_key_found", **record}
        (self.case.prep / "unique-id-findings.json").write_text(
            json.dumps({"survey": "TST", "datasets": [entry]}), encoding="utf-8")

    def test_the_keys_come_from_the_master_key(self):
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        self.assertEqual({}, section_run._key_context(self.survey, payload))
        self.findings()
        context = section_run._key_context(self.survey, payload)
        self.assertEqual({"person_keys": ["hhid", "pid"], "period_keys": []}, context)
        # The key check passes with the keys and is blocked without them.
        after = {"wave": [1, 1, 1, 1], "hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2]}
        result = handler_result("wave", "ids_panel", after, ctx=context)
        key = next(item for item in result["findings"] if item["check"] == "person_key")
        self.assertEqual("pass", key["status"])
        result = handler_result("wave", "ids_panel", after, ctx={})
        key = next(item for item in result["findings"] if item["check"] == "person_key")
        self.assertEqual("blocked", key["status"])
        # A key that is not confirmed, or that names no assembled column,
        # gives no keys.
        for record in ({"status": "no_unique_key"}, {"candidate_key": ["hhid", "line"]}):
            with self.subTest(record=record):
                self.findings(**record)
                self.assertEqual({}, section_run._key_context(self.survey, payload))

    def test_the_runtime_inputs_hold_the_keys(self):
        self.findings()
        payload = section_run._load_or_build_payload(self.survey, section="SUR")
        shared, tasks, _categorical, _assigned = section_run._verified_records(
            payload, "SUR")
        proposal = copy.deepcopy(json.loads(json.dumps(base("wave"))))
        inputs = section_run._runtime_inputs(
            self.survey, payload, proposal, shared, tasks["wave"], section="SUR",
            variable="wave", approved_names=("age",))
        context = inputs["checker_context"]
        self.assertEqual(["hhid", "pid"], context["person_keys"])
        self.assertEqual(["age"], context["approved_columns"])


class TheTransportPinTests(unittest.TestCase):
    """Spec R5: "The transport fills dependency_revisions from the trusted
    approvals, so the model does not copy the pins.\""""

    def session(self, expected):
        return SimpleNamespace(
            _expected_variable="whours", _expected_input_revision={},
            _expected_shared_payload_sha256=SHA, _expected_survey_id="TST",
            _expected_row_unit="person", _expected_dependency_revisions=expected)

    # CHANGED (2026-10-27, check audit): code writes the list of
    # dependencies from the proposal and drops a name that nothing uses. So
    # each invented proposal of these two tests uses its name in the scope.
    # The proposals had an empty scope.
    @staticmethod
    def scope(name):
        return {"applies_if": {"input": {"gld_variable": name},
                               "operator": "eq", "value": 1}}

    def test_an_approved_name_gets_the_trusted_pin(self):
        proposal = {"scope": self.scope("lstatus"), "dependencies": ["lstatus"],
                    "dependency_revisions": {"lstatus": "0" * 64}}
        proposal_transport._fill_task_identity(proposal, self.session({"lstatus": SHA}))
        self.assertEqual({"lstatus": SHA}, proposal["dependency_revisions"])

    def test_an_unused_name_goes_with_its_pin(self):
        # Added (2026-10-27, check audit).
        proposal = {"scope": {}, "dependencies": ["lstatus"],
                    "dependency_revisions": {"lstatus": "0" * 64}}
        proposal_transport._fill_task_identity(proposal, self.session({"lstatus": SHA}))
        self.assertEqual(([], {}), (proposal["dependencies"],
                                    proposal["dependency_revisions"]))

    def test_an_unapproved_name_keeps_the_model_pins_and_is_refused(self):
        proposal = {"scope": self.scope("empstat"), "dependencies": ["empstat"],
                    "dependency_revisions": {"empstat": "0" * 64}}
        proposal_transport._fill_task_identity(proposal, self.session({"lstatus": SHA}))
        self.assertEqual({"empstat": "0" * 64}, proposal["dependency_revisions"])
        problem = proposal_transport._dependency_problem(proposal, {"lstatus": SHA})
        self.assertEqual(proposal_transport._UNAPPROVED_DEPENDENCY, problem[0])


if __name__ == "__main__":
    unittest.main()

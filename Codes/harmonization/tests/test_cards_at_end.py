"""The whole run fills every agent first and shows all cards at the end.

Added (2026-10-26, cards at the end). Owner, 2026-10-26: "So like all
section agents would just run all at once rather than stopping. So I just
have it all in one go rather than just waiting for each section to give me
the proposals." Then: "It's not one find for all variables. It's just that
you have still the 9 agents, like the 9 separate find and fill sessions ...
And then all the proposals, all the variable cards would just happen in the
end." To the risk that a later card shows the numbers of an old parent: "I
think 2 is the relevant one. The stale benchmarks need to be updated".

The tests use the invented survey of run_fixtures.py and the invented job
columns of test_approved_columns.py. One scripted runner answers every
session, so no model call and no network call happen. Every column, code,
value, benchmark and label is invented. One test replaces the executor of
whours with a fault, so that the construction does not run on the approved
lstatus; that fault is invented too. Each rule is tested in both directions
where it has two.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools as bt  # noqa: E402
import benchmarks  # noqa: E402
import card_conversation  # noqa: E402
import code_built  # noqa: E402
import export_do  # noqa: E402
import harmonize  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import resume_scan  # noqa: E402
import reuse_cards  # noqa: E402
import run_common  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare  # noqa: E402
import survey_run  # noqa: E402
import test_approved_columns as job  # noqa: E402
import test_gateway_stop as gateway  # noqa: E402
import test_payload_rebuild as rebuild  # noqa: E402
from test_schema_catalog import base  # noqa: E402
from test_stored_compare import block, no_web, rows_of  # noqa: E402
from test_weight_card import weight_retained  # noqa: E402

DRAFT = proposal_transport.DRAFT_DEPENDENCY_REVISION
DRAFT_SENTENCE = ("A draft may reference a variable in deferred_dependencies before "
                  "its approval. Do not invent dependency revisions; code binds those "
                  "references only after the parent is approved.")
NO_STOP = survey_run.NO_STOP_LINE.format(count=len(schema_catalog.AGENTS))
CARDS = survey_run.CARDS_LINE.format(count=len(schema_catalog.AGENTS))
# CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC) comes
# last, after WAGE. The list ended with WAGE.
FINDS = ["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE", "SEC"]
CHANGE = "Count the answer 2 as the work route and change the proposal."


def received(lines) -> list[int]:
    """The indexes of the "proposals received" lines of the fills."""
    return [index for index, line in enumerate(lines) if "proposals received" in line]


class StopScript(rf.RunScript):
    """The whole-run script with one Ctrl-C at the start of the fill of
    ``section`` (invented)."""

    def __init__(self, section: str) -> None:
        super().__init__()
        self.stop_at = section

    def factory(self, _provider, system, tools, dispatch, *, observer=None):
        return StopRunner(self, dispatch, observer)


class StopRunner(rf.ScriptedRunner):
    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        if self.script.stop_at is not None \
                and opening["message_type"] == "section_fill_task" \
                and opening.get("section") == self.script.stop_at:
            self.script.stop_at = None
            self.record.update(opening=opening, kind=opening["message_type"],
                               section=opening.get("section"))
            raise KeyboardInterrupt
        return super().run_turn(text, retry_text=retry_text)


class TheOrderTests(rf.RunCase):
    """The 9 finds and fills come first, then every card in card order."""

    def run_all(self, script, *answers):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=factory)
        return code, lines, held

    def test_every_find_and_fill_runs_before_the_first_card(self):
        script = rf.RunScript()
        held = list(rf.card_answers())
        lines: list[str] = []
        seen: dict[str, list] = {}

        def ask(prompt):
            if not seen:
                seen["kinds"] = script.kinds()
                seen["finds"] = script.sections("section_find_task")
                seen["fills"] = script.sections("section_fill_task")
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        # At the first question (the first card), every find, the read and
        # every fill have run.
        self.assertEqual(FINDS, seen["finds"])
        self.assertEqual(["DEM", "GEO", "LS"], seen["fills"])
        self.assertEqual(1, seen["kinds"].count("questionnaire_read_task"))
        # The other direction: the cards make no request.
        self.assertEqual(seen["kinds"], script.kinds())
        # The cards come in the order of before: agent order, and each
        # automatic card after its parent.
        self.assertEqual(rf.card_names(), rf.shown_cards(lines))

    def test_the_two_lines_say_no_stop_and_cards_at_the_end(self):
        code, lines, _held = self.run_all(rf.RunScript(), *rf.card_answers())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, lines.count(NO_STOP))
        self.assertEqual(1, lines.count(CARDS))
        fills = received(lines)
        self.assertEqual(3, len(fills))
        self.assertLess(lines.index(NO_STOP), fills[0])
        self.assertLess(fills[-1], lines.index(CARDS))
        self.assertLess(lines.index(CARDS), lines.index(rf.SURVEY_BOX))
        # The other direction: a --section run keeps its flow, with neither
        # line.
        ask, lines, _held = self.answers("a", "a")
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=rf.RunScript().factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(NO_STOP, lines)
        self.assertNotIn(CARDS, lines)

    def test_a_pause_at_a_card_resumes_with_no_request(self):
        code, lines, _held = self.run_all(rf.RunScript())
        self.assertEqual(2, code, "\n".join(lines))
        self.assertEqual([rf.CONSTANTS_CARD], rf.shown_cards(lines))
        rerun = rf.RunScript()
        code, lines, held = self.run_all(rerun, *rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # Every fill is saved: the rerun goes to the first card with no
        # decision, with no find, no fill and no request.
        self.assertEqual([], rerun.sessions)
        self.assertEqual([], received(lines))
        self.assertEqual(rf.card_names(), rf.shown_cards(lines))
        self.assertIn("0 requests", text)

    def resumes_at_ls(self) -> None:
        """The rerun after a stop in the LS fill, agent 5 of 9."""
        rerun = rf.RunScript()
        code, lines, held = self.run_all(rerun, *rf.card_answers())
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        # The first request of the rerun is the LS fill: SUR, DEM, GEO and
        # EDU make no request, and the saved LS read is not paid again.
        first = rerun.sessions[0]
        self.assertEqual(("section_fill_task", "LS"), (first["kind"], first["section"]))
        self.assertEqual(["LS"], rerun.sections("section_fill_task"))
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        self.assertEqual(["JOB", "IND", "OCC", "WAGE", "SEC"],
                         rerun.sections("section_find_task"))
        self.assertEqual(0, rerun.kinds().count("questionnaire_read_task"))
        self.assertEqual(rf.card_names(), rf.shown_cards(lines))
        self.assertIn("lstatus approved", "\n".join(lines))

    def test_a_gateway_stop_in_the_ls_fill_resumes_at_ls(self):
        script = gateway.FaultScript(fault=("section_fill_task", "LS", ()))
        code, lines, held = self.run_all(script, *rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn(gateway.stop_line("LS", "fill"), lines)
        # The stop comes before any card.
        self.assertEqual([], rf.shown_cards(lines))
        self.assertEqual(rf.card_answers(), held)
        self.assertEqual(["SUR", "DEM", "GEO", "EDU"],
                         script.sections("section_find_task"))
        # The maximum of the resume counts the LS fill that the stop left
        # open and the finds and fills of the four agents that never ran,
        # and no fill of the agents whose cards hold their saved fills.
        scan = resume_scan.scan(self.survey)
        self.assertEqual((), scan.agent("LS").filled)
        self.assertEqual(schema_catalog.agent_variables("GEO"), scan.agent("GEO").filled)
        left = session_limits.requests_left(
            schema_catalog.AGENTS,
            {agent.code: (*agent.decided, *agent.filled) for agent in scan.agents},
            {agent.code for agent in scan.agents if agent.saved_find})
        # CHANGED (2026-10-28, second look): each fill also counts the user
        # lens and one second look after it (session_limits.
        # after_fill_requests). The sum had the fills and the finds only.
        # Owner, 2026-10-28: "Yes, good Lets try to do everything".
        self.assertEqual(
            session_limits.fill_requests("LS") + session_limits.after_fill_requests("LS")
            + sum(session_limits.find_requests(code) + session_limits.fill_requests(code)
                  + session_limits.after_fill_requests(code)
                  # CHANGED (2026-11-12, section 10): the agent Secondary
                  # activity (SEC) comes last, after WAGE. The list ended with
                  # WAGE.
                  for code in ("JOB", "IND", "OCC", "WAGE", "SEC")), left)
        self.resumes_at_ls()

    def test_a_ctrl_c_in_the_ls_fill_resumes_at_ls(self):
        script = StopScript("LS")
        code, lines, held = self.run_all(script, *rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(survey_run.INTERRUPTED, code, text)
        self.assertIn(survey_run.INTERRUPTED_MESSAGE, text)
        self.assertEqual([], rf.shown_cards(lines))
        self.assertEqual(rf.card_answers(), held)
        self.resumes_at_ls()


class TheDraftTests(job.JobRunCase):
    """A later fill uses the proposals of the earlier agents (deferred
    dependencies), and each card runs on the approvals of its moment."""

    def fill_of(self, script, section: str) -> dict:
        return next(item for item in script.sessions
                    if item.get("kind") == "section_fill_task"
                    and item["section"] == section)

    def test_a_later_fill_gets_the_open_earlier_proposals_as_deferred(self):
        script = self.script()
        code, lines, held = self.run_all(script, *job.run_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        shared = self.fill_of(script, "JOB")["opening"]["shared_payload"]
        deferred = shared["deferred_dependencies"]
        for name in ("age", "minlaborage", "lstatus"):
            self.assertIn(name, deferred)
            self.assertNotIn(name, shared["approved_dependencies"])
        # CHANGED (2026-10-26, cards at the end): an earlier open card with
        # no proposal is deferred too, so [s] on that card can still give
        # the later cards an approved parent. male and countrycode got
        # no_source cards, hhid and pid a keys_unclear card. The test said
        # that they were not deferred. The other direction: no variable of
        # JOB or of a later agent is deferred, and relationharm, whose
        # parents hhid and pid get [k], has the "waits for" card of before.
        for name in ("male", "countrycode", "hhid", "pid"):
            self.assertIn(name, deferred)
        for name in (*schema_catalog.agent_variables("JOB"), "industrycat_isic",
                     "wage_no_compen"):
            self.assertNotIn(name, deferred)
        waits = self.record("relationharm", "task.json")
        self.assertEqual(("waits_for", "hhid and pid"), (waits["origin"], waits["waits_for"]))
        tasks = self.fill_of(script, "JOB")["opening"]["tasks"]["variables"]
        whours = next(item for item in tasks if item["variable"] == "whours")
        self.assertIn(DRAFT_SENTENCE, whours["instructions"])
        self.assertEqual({"lstatus": DRAFT},
                         self.record("whours", "proposal.json")["dependency_revisions"])
        # The first agent has no earlier agent, so its payload has no field
        # and keeps the sentence of before.
        sur = payload_builder.load_current_payload(
            self.survey, section="SUR",
            confirmation=plan_choices.confirmed_dataset_confirmation(self.survey))
        sur_shared = json.loads(Path(sur.shared_path).read_text(encoding="utf-8"))
        self.assertNotIn("deferred_dependencies", sur_shared)
        sur_task = json.loads(Path(sur.task_paths["countrycode"]).read_text(encoding="utf-8"))
        self.assertNotIn(DRAFT_SENTENCE, sur_task["instructions"])
        self.assertIn("Use only dependencies whose approved revision is present in "
                      "this task.", sur_task["instructions"])

    def test_the_job_card_runs_on_the_approved_lstatus(self):
        script = self.script()
        code, lines, _held = self.run_all(script, *job.run_answers())
        self.assertEqual(0, code, "\n".join(lines))
        pin = self.record("lstatus", proposal_review.APPROVAL_RECORD)[
            "identity"]["result_revision"]
        summary = self.record("whours", proposal_review.RESULT_RECORD)
        # result.json pins the approval that the card really used.
        self.assertEqual({"lstatus": pin}, summary["approved_inputs"])
        self.assertEqual("pass", self.finding("whours", "dependency_revision")["status"])
        self.assertEqual("pass", self.finding("whours", "employed_universe")["status"])
        self.assertEqual(3, summary["summary"]["missing_rows"])
        self.assertEqual("approved", proposal_review.outcome(self.attempt("whours")))
        self.assertNotIn("stale", "\n".join(lines))
        # The export validates the approved DRAFT proposal with the deferred
        # names of its payload, and takes its block. The fixture has no
        # complete assembly for a whole export, so the test reads the record
        # of whours only.
        record, _shared = export_do._current_record(
            self.survey, "whours", payload_builder._assembly_inputs(self.survey))
        self.assertEqual("whours", record.variable)
        self.assertIn("*<_whours_>", record.block)
        # A free copy of the DRAFT proposal validates with the deferred
        # names of its payload (_copied_attempt), as a copy of the card
        # needs. Before, its validation refused the pin DRAFT.
        payload = section_run._load_or_build_payload(self.survey, section="JOB")
        copy_root = section_run._copied_attempt(
            self.survey, payload, self.attempt("whours"), section="JOB",
            variable="whours", origin=section_run.DERIVE_REFUSED)
        self.assertEqual({"lstatus": DRAFT}, json.loads(
            (copy_root / "proposal.json").read_text())["dependency_revisions"])

    def test_a_skipped_lstatus_gives_waits_cards_after_one_job_fill(self):
        script = self.script()
        answers = job.run_answers(lstatus=["k"], icls_v=["k"], firmsize_l=["k"],
                                  firmsize_u=["k"], whours=["k"])
        ask, lines, held = self.answers(*answers)
        at_first_card: list[int] = []

        def counting(prompt):
            if not at_first_card:
                at_first_card.append(len(script.sessions))
            return ask(prompt)

        code = survey_run.run(self.survey, say=lines.append, ask=counting,
                              runner_factory=script.factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        # The card pass makes no request.
        self.assertEqual(at_first_card, [len(script.sessions)])
        self.assertEqual(1, script.sections("section_fill_task").count("JOB"))
        for variable in job.COPIES:
            task = self.record(variable, "task.json")
            self.assertEqual("waits_for", task["origin"], variable)
            self.assertIn("lstatus", task["waits_for"], variable)
            # The JOB proposal stays behind the card, and it never ran.
            model = self.attempt(variable).parent / task["model_attempt"]
            self.assertFalse((model / proposal_review.RESULT_RECORD).exists())
        # CHANGED (2026-10-26, cards at the end): a JOB card with no
        # proposal (empstat, no source in the invented find) waits for
        # lstatus too, as before the cards came at the end.
        task = self.record("empstat", "task.json")
        self.assertEqual(("waits_for", "lstatus"), (task["origin"], task["waits_for"]))

    def test_a_failed_lstatus_fill_fixed_on_its_card_feeds_the_job_cards(self):
        # Added (2026-10-26, cards at the end). The invented LS fill gives an
        # empty lstatus proposal, so lstatus gets the card of a failed fill.
        # [s] on that card gives the lstatus of the fixture, and [a]
        # approves it.
        script = self.script(lstatus=lambda _opening: {"variable": "lstatus"})
        script.talk_with = rf.change_then(lambda opening, first: [(
            "submit_variable_proposal",
            {"variable": "lstatus", "proposal": rf.lstatus_proposal(first),
             card_conversation.REASON_FIELD: "The person gives the work route."})])
        code, lines, held = self.run_all(script, *job.run_answers(
            lstatus=["s", CHANGE, "a"]))
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        # The JOB fill ran before the talk on the lstatus card, with lstatus
        # as a deferred dependency.
        order = [(item.get("kind"), item.get("section")) for item in script.sessions]
        self.assertLess(order.index(("section_fill_task", "JOB")),
                        order.index(("card_conversation_task", "LS")))
        shared = self.fill_of(script, "JOB")["opening"]["shared_payload"]
        self.assertIn("lstatus", shared["deferred_dependencies"])
        # The JOB cards run on the lstatus that [s] gave, and result.json
        # pins that approval.
        pin = self.record("lstatus", proposal_review.APPROVAL_RECORD)[
            "identity"]["result_revision"]
        for variable in job.COPIES:
            self.assertEqual("approved", proposal_review.outcome(self.attempt(variable)),
                             variable)
            self.assertEqual(pin, self.record(variable, proposal_review.RESULT_RECORD)[
                "approved_inputs"]["lstatus"], variable)
        self.assertNotIn("lstatus has no approved result", text)

    def test_an_earlier_approval_wins_over_a_draft(self):
        rf.approve_age(self)
        ask, lines, held = self.answers("a", "a", "a")
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=rf.RunScript().factory)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        pin = self.record("lstatus", proposal_review.APPROVAL_RECORD)[
            "identity"]["result_revision"]
        decided = {*schema_catalog.agent_variables("DEM"),
                   *schema_catalog.agent_variables("LS")}
        answers = [answer for name in rf.card_names() if name not in decided
                   for answer in job.card(name, {})]
        script = self.script()
        code, lines, held = self.run_all(script, *answers)
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertNotIn("LS", script.sections("section_fill_task"))
        shared = self.fill_of(script, "JOB")["opening"]["shared_payload"]
        self.assertEqual(pin, shared["approved_dependencies"]["lstatus"]["result_revision"])
        self.assertNotIn("lstatus", shared.get("deferred_dependencies", []))
        self.assertEqual({"lstatus": pin},
                         self.record("whours", "proposal.json")["dependency_revisions"])
        self.assertEqual({"lstatus": pin}, self.record(
            "whours", proposal_review.RESULT_RECORD)["approved_inputs"])


def empstat_recode(_opening):
    """The invented status column: 1 gives 1 (paid employee) and 2 gives 4
    (self-employed)."""
    proposal = base("empstat")
    proposal["sources"] = [{"id": "status", "kind": "raw_answer", "missing_codes": []}]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "status",
        "mapping": [{"source_codes": [1], "target": 1, "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": 4, "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "The invented status: 1 paid employee, 2 self-employed."}
    return proposal


def changed_lstatus(first):
    """The lstatus of the fixture with the work route on the answer 2 (it is
    on the answer 1). The invented q_work is 1, 2, 1, 2, so the second and
    the fourth person are employed (the first is below the labor age)."""
    proposal = rf.lstatus_proposal(first)
    route = proposal["construction"]["routes"][0]
    route["when"]["value"] = 2
    route["questionnaire_when"]["value"] = 2
    return proposal


class TheChangedParentTests(job.JobRunCase):
    """The owner's point: a decision that changes lstatus changes the later
    cards before they show (their numbers, their checks and the stored
    benchmark comparison), with no model call."""

    # The invented weight of every person is 1, and the invented status is
    # 1, 2, 1, 2.
    EXTRA = {"weight": [1.0, 1.0, 1.0, 1.0], "status": [1, 2, 1, 2]}

    def setUp(self):
        with mock.patch.dict(job.COLUMNS, self.EXTRA):
            super().setUp()
        bt.clear()
        self.addCleanup(bt.clear)
        self.work.mkdir(parents=True, exist_ok=True)
        # An invented stored share of paid employees: 40.0 in 2024.
        (self.work / benchmarks.CACHE_NAME).write_text(json.dumps(block(**{
            "WDI__SL.EMP.WORK.ZS": ("found", 2024, {"wage": 40.0})})),
            encoding="utf-8")
        bt.register(bt.RunContext(survey=self.survey, folder=self.work, country="TST",
                                  year=2024, lookups=True, opener=no_web))
        # The invented survey holds 4 people, so the test lowers the
        # smallest group of a share from 30 to 1 (an invented limit).
        patcher = mock.patch.object(bt, "MIN_SHARE_ROWS", 1)
        patcher.start()
        self.addCleanup(patcher.stop)

    def script(self, **proposals):
        script = super().script(**proposals)
        script.find_columns.update({"weight": ["weight"], "empstat": ["status"]})
        script.proposals.update({"weight": lambda _opening: weight_retained(),
                                 "empstat": empstat_recode})
        return script

    def stored(self) -> dict:
        record = bt.read_record(self.attempt("empstat"))
        return rows_of(record[stored_compare.STORED])

    def answers(self, *answers):
        ask, lines, held = super().answers(*answers)

        def asking(prompt):
            if prompt == stored_compare.QUESTION:
                raise AssertionError("The stored comparison asked for tokens.")
            return ask(prompt)

        return asking, lines, held

    def test_the_cards_use_the_drafted_lstatus_when_it_is_approved(self):
        # The other direction of the test below: [a] on the lstatus of the
        # fill. Only the third person is employed, and is a paid employee.
        code, lines, held = self.run_all(self.script(), *job.run_answers(
            weight=["a"], empstat=["a"]))
        self.assertEqual((0, []), (code, held), "\n".join(lines))
        self.assertEqual(3, self.record("whours", proposal_review.RESULT_RECORD)[
            "summary"]["missing_rows"])
        self.assertEqual((100.0, 40.0, 60.0), self.stored()[("WDI", 2024, "wage")])

    def test_a_changed_lstatus_recalculates_the_later_cards(self):
        script = self.script()
        script.talk_with = rf.change_then(lambda opening, first: [(
            "submit_variable_proposal",
            {"variable": "lstatus", "proposal": changed_lstatus(first),
             card_conversation.REASON_FIELD: "The person says the answer 2 is work."})])
        code, lines, held = self.run_all(script, *job.run_answers(
            weight=["a"], empstat=["a"], lstatus=["s", CHANGE, "a"]))
        text = "\n".join(lines)
        self.assertEqual((0, []), (code, held), text)
        # The approved lstatus is the changed one, with another result than
        # the proposal of the fill.
        approval = self.record("lstatus", proposal_review.APPROVAL_RECORD)
        pin = approval["identity"]["result_revision"]
        revisions = {json.loads((attempt / proposal_review.RESULT_RECORD).read_text())
                     ["result_revision"]
                     for attempt in (self.work / "variables" / "lstatus" / "attempts").iterdir()
                     if (attempt / proposal_review.RESULT_RECORD).is_file()}
        self.assertEqual(2, len(revisions))
        self.assertIn(pin, revisions)
        # whours: its numbers and its checks follow the changed lstatus (the
        # second and the fourth person keep their hours), and result.json
        # pins the approval that the card used.
        summary = self.record("whours", proposal_review.RESULT_RECORD)
        self.assertEqual({"lstatus": pin}, summary["approved_inputs"])
        self.assertEqual(2, summary["summary"]["missing_rows"])
        self.assertEqual("pass", self.finding("whours", "employed_universe")["status"])
        self.assertEqual("pass", self.finding("whours", "dependency_revision")["status"])
        # empstat: the stored benchmark comparison uses the changed lstatus.
        # Both employed people are self-employed, so the share of paid
        # employees is 0.0 (it is 100.0 with the lstatus of the fill).
        self.assertEqual({"lstatus": pin}, self.record(
            "empstat", proposal_review.RESULT_RECORD)["approved_inputs"])
        self.assertEqual((0.0, 40.0, -40.0), self.stored()[("WDI", 2024, "wage")])
        # No model call for the later cards: the only talk is the [s] of
        # lstatus, and no approval is stale.
        kinds = script.kinds()
        self.assertEqual("card_conversation_task", kinds[-1])
        self.assertEqual(kinds.index("card_conversation_task"),
                         len(kinds) - kinds.count("card_conversation_task"))
        self.assertNotIn("stale", text)

    def test_a_construction_that_does_not_run_on_the_new_parent_is_flagged(self):
        # The invented fault: the whours construction does not run when two
        # people are employed.
        real = proposal_executor.VariableRuntimeExecutor.__call__

        def call(executor, block_text):
            lstatus = executor._dependency_columns.get("lstatus")
            if executor._proposal.get("variable") == "whours" \
                    and lstatus is not None and list(lstatus).count(1) > 1:
                raise proposal_executor.ProposalExecutionError(
                    "The invented whours construction does not run on this lstatus.")
            return real(executor, block_text)

        script = self.script()
        script.talk_with = rf.change_then(lambda opening, first: [(
            "submit_variable_proposal",
            {"variable": "lstatus", "proposal": changed_lstatus(first),
             card_conversation.REASON_FIELD: "The person says the answer 2 is work."})])
        answers = job.run_answers(weight=["a"], empstat=["a"],
                                  lstatus=["s", CHANGE, "a"])
        answers = answers[:job.start_of("whours", weight=["a"], empstat=["a"],
                                        lstatus=["s", CHANGE, "a"])]
        with mock.patch.object(proposal_executor.VariableRuntimeExecutor,
                               "__call__", call):
            code, lines, held = self.run_all(script, *answers)
        text = "\n".join(lines)
        # The whours card is the card of a local failure, and it waits for
        # the decision of the person (the end of input).
        self.assertEqual(2, code, text)
        self.assertEqual([], held)
        state = proposal_review.inspect_attempt(self.attempt("whours"))
        self.assertEqual("execution", state.failure_stage)
        self.assertIsNone(state.decision)
        card = text[text.rindex(rf.plain_title(["whours"])):]
        self.assertIn("FAIL  The accepted proposal stopped before checked review was "
                      "completed", card)
        self.assertIn("Stage: execution", card)
        self.assertIn("The accepted proposal could not be executed by the restricted "
                      "interpreter.", card)
        self.assertIn("billable", card)
        # No model call for the card: the only talk is the [s] of lstatus.
        self.assertEqual("card_conversation_task", script.kinds()[-1])
        # The next run shows the whours card again first, with no request,
        # so a new fill starts only after the billable key.
        rerun = rf.RunScript()
        with mock.patch.object(proposal_executor.VariableRuntimeExecutor,
                               "__call__", call):
            code, lines, _held = self.run_all(rerun)
        self.assertEqual(2, code, "\n".join(lines))
        self.assertEqual(["whours"], rf.shown_cards(lines))
        self.assertEqual([], rerun.sessions)


class TheKeptCardTests(job.JobRunCase):
    """A yes at the resume question keeps a decided card whose proposal
    holds the pin DRAFT, with no model request."""

    def front_door(self, *answers, script=None):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=factory):
            code = harmonize.run(
                self.survey, gld_schema=plan_page.DEFAULT_SCHEMA, ask=ask,
                say=lines.append, after_confirmation=harmonize.continue_with_run,
                whole_run=True)
        return code, lines, held

    def test_yes_keeps_the_job_card_with_the_draft_pin(self):
        # The first run decides every card but the last one (unitwage_2).
        # CHANGED (2026-11-12, section 10): the last card is unitwage_2, the
        # last card of the agent Secondary activity. It was unitwage.
        answers = job.run_answers()[:-1]
        code, lines, held = self.run_all(self.script(), *answers)
        self.assertEqual((2, []), (code, held), "\n".join(lines))
        self.assertEqual({"lstatus": DRAFT},
                         self.record("whours", "proposal.json")["dependency_revisions"])
        rebuild.add_extra(self.survey)
        # yes to the page, to the three questionnaires and to the resume
        # question.
        script = rf.RunScript()
        code, lines, held = self.front_door("yes", "yes", "yes", script=script)
        text = "\n".join(lines)
        self.assertEqual((2, []), (code, held), text)
        self.assertEqual([], script.sessions)
        # whours keeps its approval in a kept card, now with the pin of the
        # kept lstatus approval, and the run shows only the open card.
        self.assertEqual(["unitwage_2"], rf.shown_cards(lines))
        self.assertNotIn(section_run.CARRY_REFUSED.format(variable="whours"), text)
        self.assertEqual("approved", proposal_review.outcome(self.attempt("whours")))
        task = self.record("whours", "task.json")
        self.assertIn(section_run.CARRIED_FROM, task)
        pin = self.record("lstatus", proposal_review.APPROVAL_RECORD)[
            "identity"]["result_revision"]
        self.assertEqual({"lstatus": pin},
                         self.record("whours", "proposal.json")["dependency_revisions"])


class TheContextTests(unittest.TestCase):
    """run_common._batch_dependency_context: the trusted names whose pin may
    be DRAFT."""

    JOB = list(schema_catalog.agent_variables("JOB"))

    def shared(self, section="JOB", **fields):
        return {"section": section, "assigned_variables": list(
                    schema_catalog.agent_variables(section)) if section != "TIER1"
                else ["age", "lstatus"],
                "approved_dependencies": {}, **fields}

    def test_an_agent_payload_with_no_field_gives_nothing(self):
        self.assertEqual({}, run_common._batch_dependency_context(self.shared()))

    def test_the_deferred_names_and_the_assigned_names(self):
        found = run_common._batch_dependency_context(
            self.shared(deferred_dependencies=["age", "lstatus"]))
        self.assertEqual(("age", "lstatus"), found["deferred_dependencies"])
        self.assertEqual(("age", "lstatus", *self.JOB), found["allowed_batch_variables"])

    def test_a_bad_field_is_refused(self):
        approved = {"age": {"result_revision": "a" * 64}}
        for names, extra in ((["industrycat_isic"], {}), (["whours"], {}),
                             (["age", "age"], {}), ([], {}), ("lstatus", {}),
                             (["age"], {"approved_dependencies": approved})):
            with self.subTest(names=names, extra=extra):
                with self.assertRaises(run_common.RunError):
                    run_common._batch_dependency_context(
                        {**self.shared(deferred_dependencies=names), **extra})

    def test_tier_one_keeps_its_context(self):
        shared = {"section": "TIER1", "assigned_variables": ["age", "lstatus"],
                  "approved_dependencies": {"age": {}}}
        self.assertEqual({"allowed_batch_variables": ("age", "lstatus"),
                          "deferred_dependencies": ("lstatus",)},
                         run_common._batch_dependency_context(shared))


class ThePayloadTests(job.JobRunCase):
    """The payload of a later agent lists the deferred names, and a payload
    with no names keeps its bytes."""

    def test_the_names_give_the_field_and_the_sentence(self):
        plain = section_run._load_or_build_payload(self.survey, section="JOB")
        shared = json.loads(Path(plain.shared_path).read_text(encoding="utf-8"))
        self.assertNotIn("deferred_dependencies", shared)
        confirmation = plan_choices.confirmed_dataset_confirmation(self.survey)
        same = payload_builder.build_and_persist_payload(
            self.survey, section="JOB", assigned_variables=section_run.payload_variables("JOB"),
            deferred_dependencies=(), confirmation=confirmation)
        self.assertEqual(plain.revision, same.revision)
        built = payload_builder.build_and_persist_payload(
            self.survey, section="JOB", assigned_variables=section_run.payload_variables("JOB"),
            deferred_dependencies=("age", "lstatus", "age"), confirmation=confirmation)
        self.assertNotEqual(plain.revision, built.revision)
        shared = json.loads(Path(built.shared_path).read_text(encoding="utf-8"))
        self.assertEqual(["age", "lstatus"], shared["deferred_dependencies"])
        task = json.loads(Path(built.task_paths["whours"]).read_text(encoding="utf-8"))
        self.assertIn(DRAFT_SENTENCE, task["instructions"])
        # A name with an approval or a task of the payload is refused.
        for names, approved in ((("whours",), {}),
                                (("lstatus",), {"lstatus": {}})):
            with self.subTest(names=names):
                with self.assertRaises(payload_builder.PayloadBuildError):
                    payload_builder.build_and_persist_payload(
                        self.survey, section="JOB",
                        assigned_variables=section_run.payload_variables("JOB"),
                        approved_dependencies=approved, deferred_dependencies=names,
                        confirmation=confirmation)

    def test_a_reused_card_pins_draft_for_a_deferred_name(self):
        entry = {"card": {"draft": {
            "form": "copy", "strategy": "direct_copy", "source": "hours",
            "new_source": "hours",
            "scope": {"input": {"gld_variable": "lstatus"}, "operator": "eq", "value": 1},
            "dependencies": ["lstatus"], "reference": "an invented do-file"}}}
        payload = section_run._load_or_build_payload(
            self.survey, section="JOB",
            deferred_dependencies=["age", "minlaborage", "lstatus"])
        proposal = reuse_cards.proposal_for(payload, "whours", entry, section="JOB")
        self.assertEqual({"lstatus": DRAFT}, proposal["dependency_revisions"])
        # The code card validates with the deferred names of the payload.
        attempt = code_built.write_code_attempt(
            self.survey, payload, "whours", proposal, section="JOB",
            basis="Reused from an invented do-file.", origin=reuse_cards.REUSED)
        self.assertEqual({"lstatus": DRAFT}, json.loads(
            (attempt / "proposal.json").read_text())["dependency_revisions"])
        # The other direction: a payload with no deferred name refuses it.
        plain = payload_builder.build_and_persist_payload(
            self.survey, section="JOB",
            assigned_variables=section_run.payload_variables("JOB"),
            confirmation=plan_choices.confirmed_dataset_confirmation(self.survey))
        with self.assertRaises(reuse_cards.ReuseRefused):
            reuse_cards.proposal_for(plain, "whours", entry, section="JOB")


if __name__ == "__main__":
    unittest.main()

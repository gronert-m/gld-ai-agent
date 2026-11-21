"""Run or resume the whole harmonization run of one survey (build B1).

Added (2026-09-30, B1 run loop). The owner's go-ahead for the build: "R1,
R2, R3, R4, R6 and R7 "yes"; R8 "sure"; R9 "yes remove it from B1" (the
runtime label); R5 "Approve R5"; D1 to D6 "approve d1-d6"."

    python3 Codes/harmonization/harmonize.py <survey folder>

After the plan page and its one yes, the run checks the agent table
(schema_catalog.check_agent_table), so a drift stops the run before any
request. Then it runs the 10 agents of schema_catalog.AGENTS in order. Each
agent builds or loads its payload, runs its find and one fill, and shows one
card per variable (section_run.run_agent). The run makes one pass: [a] and
[k] move to the next card. A rerun skips every saved step and starts at the
first card with no decision.

CHANGED (2026-09-30, B1 run loop, stage 3): one RunState serves the 9
agents, so the approved columns of an agent feed the payloads, the executors
and the checks of the later agents (spec R5, approved_columns.py).

One summary line ends the run, and also a pause, a Ctrl-C and a safe
failure. It gives the approved, skipped, unresolved and open counts, the
stale approvals when there are some ("(N stale)", decision D4), the deferred
count, and the requests and tokens of the whole run. A dim line names the
variables that wait for build D. They get no model call and no card. No
line holds a data value.

CHANGED (2026-10-01, B2 new constructions): the B2 waiting list is gone
(decision B2-D20). The counts cover the 47 agent variables and the 4
automatic variables, which get their cards after their parents.

CHANGED (2026-10-01, B3 short fixes, F5): the deferred count says "18
deferred by the plan". The 18 are the deferred variables of BUILD-PLAN.md
section 2. They are not the variables of the dim line, which wait for
build D. Owner: "On the short-fix: yes do them".

CHANGED (2026-10-01, B4a items 1 to 3): ``run`` takes the start check of
the command (run_start.StartCheck): the agents to rebuild and the saved
run. A gateway error stops the run with one flag line that names the
agent, the step and the status, then the summary line, and exit 1. The
line "The run stopped safely before review was completed." does not come,
because nothing failed: the rerun repeats the interrupted step. Owner (the
investigation fixes 1 and 2, approved with "yes approve"): "Run the
command again to retry it."

CHANGED (2026-10-26, cards at the end): the run makes two passes over the
agents. The first pass runs the find and the fills of each agent in
order, with no card and no stop between the agents (run_agent with the
phase FILLS). A later agent uses the proposals of the earlier agents with
the pin DRAFT where it used their approvals, as fill 2 of tier 1 does. The
second pass shows the cards of each agent in the order of before (the
phase CARDS). Each card executes and checks at the moment it shows, with
the approved results of the cards before it, so a changed parent gives
the new numbers. A stop in the first pass resumes at the agent where it
stopped, and the saved find and fill steps are not paid again. Owner,
2026-10-26: "So like all section agents would just run all at once rather
than stopping" and "all the proposals, all the variable cards would just
happen in the end". To the risk that a later card shows the numbers of an
old parent: "I think 2 is the relevant one. The stale benchmarks need to
be updated".

CHANGED (2026-10-26, the end of the run): after the last card,
section_run.end_review shows the skipped cards of this run again, then the
list of the cards of an earlier run, one BENCHMARKS table of the stored
figures, and the question "Would you like to review other variables,
approved or set to missing?". A name opens that card again, and a later
card that reads it runs again. Enter goes on to the summary line and the
do-file step, as before. The summary line counts the cards that the person
set to missing ([m]). Owner, 2026-10-26: "all skipped will be reviewed
again in the end" and "if I approve the harmonization, then I realize I
made a mistake. Can't I go back to it?".
"""
from __future__ import annotations

from pathlib import Path
import sys
import textwrap
import threading
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import run_common  # noqa: E402
import general_agent  # noqa: E402
import plan_choices  # noqa: E402
import payload_builder  # noqa: E402
import plan_page  # noqa: E402
import progress  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402

INTERRUPTED = 130
REVIEW_PENDING = 2
# CHANGED (2026-10-27, check audit): the return value after the answer stop
# to the resume question during the run (RX-08). The person stopped the run,
# so the command starts no do-file step, and harmonize.continue_with_run
# gives the exit code 0 for it. Owner, 2026-10-26: "Stop being so anal".
STOPPED = 3
PAUSED_MESSAGE = ("The review is waiting for your decision. Run the command "
                  "again to resume.")
INTERRUPTED_MESSAGE = ("The harmonization run was interrupted. Its completed "
                       "work was kept.")
FAILED_MESSAGE = "The run stopped safely before review was completed."
# CHANGED (2026-10-26, cards at the end): the dim line before the first
# agent and the dim line before the first card.
NO_STOP_LINE = ("The {count} agents run one after the other, with no stop "
                "between them. All cards come after the last agent.")
CARDS_LINE = "The {count} agents are done. The cards follow in agent order."
# Added (2026-11-14, sections in parallel): the first line of a run whose
# agents fill at the same time, and the line of a resumed run, which runs
# the agents one after the other.
PARALLEL_LINE = ("Up to {most} of the {count} agents run at the same time. "
                 "Escape is off. All cards come after the last agent.")
RESUME_LINE = ("This run goes on from saved work, so the agents run one "
               "after the other.")
# The widest line of the summary, in columns.
LINE_LIMIT = 99
# Added (2026-11-21, the card list of a finished survey): the results of
# cards() that are not an exit code, and the flag line of an agent whose
# saved payload does not load. Then the plan page of today opens.
NOT_LOADED = "not_loaded"
UNCHANGED = section_run.LIST_UNCHANGED
FRESH = section_run.LIST_FRESH
NOT_LOADED_LINE = ("The saved cards of {codes} do not load now, so the plan page "
                   "opens.")


def max_requests() -> int:
    """The most requests that one first run can make, from the session
    ceilings (spec R8: "Compute the maximum from the session ceilings").

    The ceilings live in session_limits, and the sessions take them from
    there (session_limits.max_requests gives the rule)."""
    return session_limits.max_requests(schema_catalog.AGENTS)


def agent_variables() -> list[str]:
    """The variables of the 10 agents, in run order and card order."""
    return [name for agent in schema_catalog.AGENTS for name in agent.variables]


def counted_variables() -> list[str]:
    """The variables of the summary counts: the agent variables and the
    automatic variables (Added 2026-10-01, B2 new constructions)."""
    names = agent_variables()
    return [*names, *section_run.automatic_names(names)]


def _fold(screen: plan_page.Screen, parts: list[str], width: int) -> list[str]:
    """Join the parts with the separator into lines of at most ``width``
    visible columns. A part is never cut."""
    lines: list[str] = []
    for part in parts:
        if lines and progress.visible_length(lines[-1] + screen.sep + part) <= width:
            lines[-1] += screen.sep + part
        else:
            lines.append(part)
    return lines


def summary_line(screen: plan_page.Screen, survey: Path,
                 state: section_run.RunState) -> None:
    """The one summary line of the run and the waiting list of build D.

    The counts cover the variables of the 10 agents and the automatic
    variables. A variable of an agent that did not run is open. The mark is
    done when no variable is open. Lines fold at 99 columns.

    CHANGED (2026-10-01, B2 new constructions): "The counts cover the 39
    variables" became the 47 agent variables and the 4 automatic variables,
    and the line of the B2 waiting list is gone (B2 plan, section 3.4).

    CHANGED (2026-10-01, B3 short fixes, F5): "N deferred" became "N
    deferred by the plan". A reader took the 18 for the variables of the
    dim line that follows."""
    variables = counted_variables()
    counts = section_run.count_outcomes(survey, state, variables)
    deferred = len(schema_catalog.catalog_scopes()["deferred"])
    # CHANGED (2026-09-30, B1 run loop): decision D4. "(N stale)" follows the
    # approved count when an approval used an earlier result of a parent.
    stale = section_run.stale_count(state, variables)
    parts = [
        f"{survey.name}: {section_run.counts_text(counts, stale)}",
        f"{deferred} deferred by the plan",
        progress.count(state.usage["requests"], "request"),
        progress.tokens_text(state.usage["tokens"]) or "0 tokens",
    ]
    # The mark takes 6 columns in the plain form and 4 in the styled form.
    lines = _fold(screen, parts, LINE_LIMIT - 8)
    kind = "done" if not counts["open"] else "flag"
    screen.mark(kind, lines[0], whole=True)
    for line in lines[1:]:
        screen.line(screen.c({"done": "g", "flag": "y"}[kind], line),
                    6 if screen.styled else 8)
    # CHANGED (2026-10-04, build D2a): the waiting list is empty, so the
    # summary has no waiting line. It had "waiting for build D: hsize,
    # nlfreason, potential_lf, underemployment".
    for build, names in schema_catalog.WAITING.items():
        if not names:
            continue
        text = f"waiting for build {build}: " + ", ".join(names)
        for piece in textwrap.wrap(text, LINE_LIMIT - 4,
                                   subsequent_indent="  "):
            screen.dim(piece)


def agent_failed(screen: plan_page.Screen, survey: Path,
                 state: section_run.RunState, code: str,
                 error: BaseException) -> int | None:
    """The lines of an agent that stopped with an error, and its unresolved
    cards (section_run.unresolved_after_error). It returns the count of the
    new cards, or None when the agent had no payload, so it has no card.

    Added (2026-10-27, check audit). The fail line is the safe line of
    run_common._safe_error, as before. "Saved work" names the open card,
    when one was open. Owner, 2026-10-26: "Stop being so anal"."""
    return section_run.agent_failed(screen, survey, state, code, error,
                                    run="harmonization")


class _RunStopped(Exception):
    """A wait of a parallel run ended because the run stops."""


class _Gates:
    """The gates of the fills when agents run at the same time.

    Added (2026-11-14, sections in parallel). An agent starts after the
    pre-pass of the agent before it (prepared), so the pre-passes keep the
    agent order. Its fill waits until its fill parents end
    (schema_catalog.FILL_PARENTS). Its first draft step waits until each
    earlier agent ends, so the drafts and the second looks keep the agent
    order. A stop of the run ends each wait."""

    def __init__(self, codes: list[str], stop: threading.Event) -> None:
        self.codes = codes
        self.stop = stop
        self.cond = threading.Condition()
        self.ready: set[str] = set()
        self.ended: set[str] = set()

    def prepared(self, code: str) -> None:
        with self.cond:
            self.ready.add(code)
            self.cond.notify_all()

    def done(self, code: str) -> None:
        with self.cond:
            self.ready.add(code)
            self.ended.add(code)
            self.cond.notify_all()

    def _wait(self, codes: Any) -> None:
        with self.cond:
            while True:
                # A stop of the run ends the agent here, also when its
                # agents have ended, so that no new fill starts.
                if self.stop.is_set():
                    raise _RunStopped()
                if set(codes) <= self.ended:
                    return
                self.cond.wait(0.5)

    def wait_for_parents(self, code: str) -> None:
        self._wait(schema_catalog.FILL_PARENTS.get(code, ()))

    def wait_for_drafts(self, code: str) -> None:
        self._wait(self.codes[:self.codes.index(code)])


def _resumed(state: section_run.RunState) -> bool:
    """True when the run goes on from saved work of an earlier run."""
    scan = state.resume
    return scan is not None and any(item.saved for item in scan.agents)


def _fills_at_once(survey: Path, screen: plan_page.Screen,
                   state: section_run.RunState, most: int, no_card: set[str],
                   run_one: Callable[[str, Any], Any]) -> str | None:
    """The finds and the fills of the agents, up to ``most`` at the same
    time, each agent in its own thread.

    Added (2026-11-14, sections in parallel). The main thread starts the
    agents in agent order and waits with a timeout, so a Ctrl-C reaches it.
    A Ctrl-C, a gateway error and the stop of the resume question set the
    stop of the run: each session stops at its next request, and no agent
    starts. After all threads end, the errors go out as in the run of one
    agent after the other: the first stop error in agent order goes up,
    and an error of one agent gives its unresolved cards."""
    import readiness_chat  # noqa: PLC0415 - section_session puts it on the path

    stop = readiness_chat.RUN_STOP
    stop.clear()
    codes = [agent.code for agent in schema_catalog.AGENTS]
    gates = _Gates(codes, stop)
    lock = threading.RLock()
    outcome: dict[str, tuple[Any, ...]] = {}

    def work(code: str) -> None:
        try:
            outcome[code] = ("done", run_one(code, section_run.SharedScreen(screen, lock)))
        except BaseException as error:  # noqa: BLE001 - the main thread decides
            outcome[code] = ("error", error, state.paid_step)
            if not isinstance(error, Exception) \
                    or isinstance(error, section_run.RebuildNotConfirmed) \
                    or section_session.gateway_fault(error) is not None:
                stop.set()
        finally:
            gates.done(code)

    started = 0
    state.gates = gates
    try:
        with gates.cond:
            while True:
                while (started < len(codes) and not stop.is_set()
                       and started - len(gates.ended) < most
                       and (started == 0 or codes[started - 1] in gates.ready)):
                    threading.Thread(target=work, args=(codes[started],), daemon=True,
                                     name=f"agent-{codes[started]}").start()
                    started += 1
                if len(gates.ended) == started \
                        and (started == len(codes) or stop.is_set()):
                    break
                gates.cond.wait(0.5)
    except KeyboardInterrupt:
        stop.set()
        raise
    finally:
        state.gates = None
    errors = [(code, outcome[code][1], outcome[code][2]) for code in codes[:started]
              if outcome[code][0] == "error"
              and not isinstance(outcome[code][1], _RunStopped)]
    for _code, error, step in errors:
        if not isinstance(error, Exception) \
                or isinstance(error, section_run.RebuildNotConfirmed) \
                or section_session.gateway_fault(error) is not None:
            state.paid_step = step
            raise error
    for code, error, _step in errors:
        if agent_failed(screen, survey, state, code, error) is None:
            no_card.add(code)
    if any(outcome[code] == ("done", "paused") for code in codes[:started]):
        return "paused"
    return None


@payload_builder.leaving_out_unreadable()
def cards(
    survey_dir: Path | str,
    *,
    screen: plan_page.Screen,
    confirmation: plan_choices.DatasetConfirmation | None,
    fresh: Callable[[], str],
    runner_factory: Callable | None = None,
    **injectables: Any,
) -> int | str:
    """The card list of a harmonized survey (Added 2026-11-21, the card list
    of a finished survey).

    Code loads the saved approvals (section_run.replay_saved) and the saved
    payload of each agent (the phase LIST of run_agent), with no find, no
    fill and no model request. Then the list of all cards opens at once
    (section_run.finished_review). ``fresh`` is the fresh question of the
    command, for the answer fresh. Owner, 2026-11-16: the command on a
    finished survey opens the variable card list at once, and the person
    types which card to open.

    The result is NOT_LOADED when the saved payload of an agent does not
    load (one flag line names the agents), FRESH after the move of the saved
    run, and UNCHANGED after Enter with no changed decision (the line
    NO_CHANGE). After a changed decision the end of a run of today follows:
    the agent question, then the summary line, and the result is 0, so the
    command runs the export. Else it is an exit code: 1 for a failure and
    130 after a Ctrl-C."""
    survey = Path(survey_dir).resolve()
    state = section_run.RunState()
    import readiness_chat  # noqa: PLC0415 - section_session puts it on the path

    readiness_chat.RUN_STOP.clear()
    try:
        section_run.replay_saved(survey, state=state, confirmation=confirmation,
                                 note=screen.dim)
        # The reference of the run says no line on this page.
        section_run.reference_of(survey, state)
        failed: list[str] = []
        for agent in schema_catalog.AGENTS:
            try:
                section_run.run_agent(
                    survey, agent.code, screen=screen, state=state,
                    confirmation=confirmation, runner_factory=runner_factory,
                    phase=section_run.LIST, **injectables)
            except payload_builder.PayloadBuildError:
                failed.append(agent.code)
        if failed:
            screen.mark("flag", NOT_LOADED_LINE.format(codes=", ".join(failed)),
                        whole=True)
            return NOT_LOADED
        found = section_run.finished_review(screen, state, fresh=fresh)
        if found == section_run.LIST_FRESH:
            return FRESH
        if found == section_run.LIST_FRESH_FAILED:
            return 1
        if found == section_run.LIST_UNCHANGED:
            screen.line(section_run.NO_CHANGE)
            return UNCHANGED
        chat = general_agent.chat_for(survey, runner_factory)
        if chat is not None and section_run.agent_question(screen, state):
            chat(screen, state)
        summary_line(screen, survey, state)
        return 0
    except KeyboardInterrupt:
        if screen.asking:
            screen.end_prompt_line()
        screen.asking = False
        screen.mark("flag", INTERRUPTED_MESSAGE, whole=True)
        return INTERRUPTED
    except Exception as error:  # the command must never print a false completion
        stop = section_run.gateway_stop_text(state, error)
        if screen.asking:
            screen.end_prompt_line()
        screen.asking = False
        if stop is not None:
            screen.mark("flag", stop, whole=True)
            return 1
        screen.mark("fail", run_common._safe_error(error, run="harmonization"),
                    whole=True)
        screen.dim(FAILED_MESSAGE)
        return 1


# CHANGED (2026-10-27, check audit): the run has the switch that leaves an
# unreadable questionnaire PDF out of the manifest. Prep keeps the error.
@payload_builder.leaving_out_unreadable()
def run(
    survey_dir: Path | str,
    *,
    screen: plan_page.Screen | None = None,
    say: Callable[[str], None] = print,
    ask: Callable[[str], str | None] | None = None,
    runner_factory: Callable | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    start: Any = None,
    end_review: bool = True,
    **injectables: Any,
) -> int:
    """Run or resume the 10 agents in order. The return value is the exit
    code: 0 when every carded variable has a decision, 2 for a pause, 1 for
    a safe failure and 130 after a Ctrl-C. ``injectables`` go to
    section_run.run_agent() for every agent.

    CHANGED (2026-10-29, evaluation): ``end_review`` False shows no end
    review, so the run never pauses there. The evaluation run
    (eval_run.py) has no person at the keyboard. The default keeps the end
    review. Owner, 2026-10-28: "I just want it a proposal... I don't want
    it to have so much blockers."

    CHANGED (2026-10-27, check audit): an error inside one agent is no safe
    failure of the run. The agent gets the lines of agent_failed and its
    unresolved cards, and the run goes on, so the return value is 0 or 2.
    A gateway error, a Ctrl-C, a drift of the agent table and an error
    outside the agents still end the run. The answer stop of the resume
    question during the run gives STOPPED (3), and the command maps it to
    the exit code 0 with no do-file step. Owner, 2026-10-26: "Stop being so
    anal".

    CHANGED (2026-10-01, B4a items 1 to 3): ``start`` is the start check of
    the command. None (a direct call) keeps the old silent rebuild.

    CHANGED (2026-10-03, retry question): ``start.retry`` names the agents
    whose failed find runs again in their pre-pass (owner: "yes").

    CHANGED (2026-10-26, cards at the end): two passes. The first calls
    run_agent with the phase FILLS for each agent, the second with the
    phase CARDS. A pause in the second pass gives exit 2, as before."""
    survey = Path(survey_dir).resolve()
    screen = screen or plan_page.Screen(say=say, ask=ask)
    state = section_run.RunState()
    state.rebuild = start.rebuild if start is not None else None
    state.resume = start.scan if start is not None else None
    state.retry = frozenset(getattr(start, "retry", None) or ())
    # CHANGED (2026-10-16, resume change): the agents whose saved work the
    # run keeps, after a yes to the resume question.
    state.carry = frozenset(getattr(start, "carry", None) or ())
    state.old_rules = frozenset(getattr(start, "old_rules", None) or ())
    # The stop of an earlier run in this process must not stop this run.
    import readiness_chat  # noqa: PLC0415 - section_session puts it on the path

    readiness_chat.RUN_STOP.clear()
    try:
        try:
            schema_catalog.check_agent_table()
        except ValueError as error:
            # The message holds variable names only.
            screen.mark("fail", " ".join(str(error).split())[:500], whole=True)
            screen.dim(FAILED_MESSAGE)
            summary_line(screen, survey, state)
            return 1
        section_run.replay_saved(survey, state=state, confirmation=confirmation)
        # CHANGED (2026-11-12, reference payload): the reference of the run,
        # with its one line. A run with no reference says nothing here.
        section_run.reference_of(survey, state, screen)
        # CHANGED (2026-10-26, cards at the end): the first pass runs the
        # find and the fills of the 10 agents in order, with no card between
        # them. The second pass shows the cards in the order of before.
        count = len(schema_catalog.AGENTS)
        # CHANGED (2026-11-14, sections in parallel): with the setting
        # GLD_PARALLEL_SECTIONS at 2 or more, up to that many agents do
        # their find and fill at the same time. A resumed run runs the
        # agents one after the other, as before.
        most = session_limits.parallel_sections()
        if most >= 2 and not _resumed(state):
            screen.dim(PARALLEL_LINE.format(most=most, count=count))
        else:
            screen.dim(NO_STOP_LINE.format(count=count))
            if most >= 2:
                screen.dim(RESUME_LINE)
            most = 0
        # CHANGED (2026-10-27, check audit): the agents that stopped with an
        # error before their payload was built. Their cards pass shows
        # nothing, because the first line said why.
        no_card: set[str] = set()
        for phase in (section_run.FILLS, section_run.CARDS):
            if phase == section_run.CARDS:
                screen.dim(CARDS_LINE.format(count=count))
            elif most >= 2:
                def run_one(code: str, shared: Any) -> Any:
                    return section_run.run_agent(
                        survey, code, screen=shared, state=state,
                        confirmation=confirmation, runner_factory=runner_factory,
                        phase=phase, **injectables)

                if _fills_at_once(survey, screen, state, most, no_card,
                                  run_one) == "paused":
                    screen.dim(PAUSED_MESSAGE)
                    summary_line(screen, survey, state)
                    return REVIEW_PENDING
                continue
            for agent in schema_catalog.AGENTS:
                if agent.code in no_card:
                    continue
                # CHANGED (2026-10-27, check audit): an error inside one agent
                # gives its open variables unresolved cards, and the run goes
                # on with the next agent (agent_failed). Before, it stopped the
                # whole run, and no later agent got a card. A Ctrl-C, a gateway
                # error and the answer stop of the resume question still stop
                # the run. Owner, 2026-10-26: "Stop being so anal", and his
                # rule "checks flag, never block".
                try:
                    result = section_run.run_agent(
                        survey, agent.code, screen=screen, state=state,
                        confirmation=confirmation, runner_factory=runner_factory,
                        phase=phase, **injectables)
                except section_run.RebuildNotConfirmed:
                    raise
                except Exception as error:  # noqa: BLE001 - one agent, then go on
                    if section_session.gateway_fault(error) is not None:
                        raise
                    if agent_failed(screen, survey, state, agent.code, error) is None:
                        no_card.add(agent.code)
                    continue
                if result == "paused":
                    screen.dim(PAUSED_MESSAGE)
                    summary_line(screen, survey, state)
                    return REVIEW_PENDING
        # CHANGED (2026-10-20, the earlier decisions): the list of the cards
        # that an earlier run decided, before the summary line, so the
        # counts hold a decision of a reopened card. Owner, 2026-10-20,
        # issue 3, design B.
        # CHANGED (2026-10-26, the end of the run): end_review shows the
        # skipped cards of this run first, then that list, the BENCHMARKS
        # table and the question of a review, before the summary line.
        # Owner, 2026-10-26: "all skipped will be reviewed again in the end"
        # and "Then it should ask would you like to review other variables
        # approved or set to missing? Understand?".
        # CHANGED (2026-10-29, evaluation): no end review with end_review
        # False.
        # CHANGED (2026-11-02, the general agent): the chat of the general
        # agent takes the place of the question of a review, when the run
        # may call the agent (general_agent.chat_for). Owner, 2026-11-02:
        # "lets add the general harmonizaton agent, with lots of
        # capabilities". With no chat, end_review asks as before.
        # CHANGED (2026-11-14, the general agent): the question of a review
        # stays. The agent question comes after it, and only a yes opens
        # the chat (section_run.end_review).
        chat = general_agent.chat_for(survey, runner_factory) if end_review else None
        if end_review and section_run.end_review(
                screen, state, **({"chat": chat} if chat is not None else {})) == "paused":
            screen.dim(PAUSED_MESSAGE)
            summary_line(screen, survey, state)
            return REVIEW_PENDING
        summary_line(screen, survey, state)
        return 0
    except KeyboardInterrupt:
        if screen.asking:
            screen.end_prompt_line()
        screen.asking = False
        screen.mark("flag", INTERRUPTED_MESSAGE, whole=True)
        summary_line(screen, survey, state)
        return INTERRUPTED
    except section_run.RebuildNotConfirmed as error:
        # CHANGED (2026-10-27, check audit): the answer stop of the resume
        # question during the run. The question printed its stop line, and
        # the saved work stays. The return value is STOPPED, so the command
        # starts no do-file step after it.
        section_run.stop_lines(screen, error)
        summary_line(screen, survey, state)
        return STOPPED if error.asked else 1
    except Exception as error:  # the command must never print a false completion
        # CHANGED (2026-10-01, B4a item 2): a gateway error is an
        # interruption (decision D6): the flag line, then the summary line.
        stop = section_run.gateway_stop_text(state, error)
        if stop is not None:
            if screen.asking:
                screen.end_prompt_line()
            screen.asking = False
            screen.mark("flag", stop, whole=True)
            summary_line(screen, survey, state)
            return 1
        screen.mark("fail", run_common._safe_error(error, run="harmonization"),
                    whole=True)
        if state.attempt is not None:
            screen.dim(f"Saved work: {run_common._durable(state.attempt)}")
        screen.dim(FAILED_MESSAGE)
        summary_line(screen, survey, state)
        return 1

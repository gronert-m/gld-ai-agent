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
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import run_common  # noqa: E402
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
# The widest line of the summary, in columns.
LINE_LIMIT = 99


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
        screen.dim(NO_STOP_LINE.format(count=count))
        # CHANGED (2026-10-27, check audit): the agents that stopped with an
        # error before their payload was built. Their cards pass shows
        # nothing, because the first line said why.
        no_card: set[str] = set()
        for phase in (section_run.FILLS, section_run.CARDS):
            if phase == section_run.CARDS:
                screen.dim(CARDS_LINE.format(count=count))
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
        if end_review and section_run.end_review(screen, state) == "paused":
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

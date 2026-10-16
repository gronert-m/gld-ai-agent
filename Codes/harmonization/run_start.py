"""The questions after the plan page's yes and before any paid step.

Added (2026-10-01, B4a item 6). harmonize.continue_with_run and
harmonize.continue_with_section call ``check`` after the yes of the plan
page. A direct call of survey_run.run or section_run.run (the tests)
asks nothing.

The questionnaire question. Owner, 2026-10-01: "Can we add a
questionnaire checker -- that if there is multiple questionnaires, we
should flag that in the beginning of harmonization and say, there are
multiple questionnaires, please confirm they will be used?", and
"separate prompt". With two or more questionnaire files
(questionnaire_set.read_set), the run names the count and the pages,
names each copy that it attaches once, and asks for a typed yes. "yes"
in any case goes on. Any other answer and the end of input stop the run
before any paid step, and the page says how to leave a file out. An
empty line shows the prompt again. The run keeps no memory of an earlier
yes, so the question comes on every run of a command.

CHANGED (2026-10-01, B4a item 3): the rebuild question. Owner (the
investigation fix 3, approved with "yes approve"): "when a saved payload
no longer loads (a code update, a new file in Doc/Questionnaires, a new
prep run), the run names the agent and the cause before any paid find",
and "asks for a typed yes". The approved default: "no carry-over of
approvals after a code update". After the questionnaire question, the
check reads the saved run (resume_scan.scan). Each agent whose saved
payload no longer loads gets one line with its cause and the number of
decided cards that the rebuild does not reuse. "yes" goes on, and the run
rebuilds those agents only. Any other answer and the end of input stop
the run before any paid step and keep the saved work. ``StartCheck`` then
holds the agents to rebuild and the scan, so the run can say "replaying,
free" (item 1) and can stop when another payload stops loading during the
run (decision D8).

CHANGED (2026-10-02, document access): a survey whose questionnaire PDFs
are not attached (the attach rule of document_access) gets the words
QUESTIONNAIRE_LEAD_LISTED. The typed yes stays, because a questionnaire of
another survey still misleads the agent when it is only listed. A bad
GLD_ATTACH_MAX_PAGES stops the run here, before any paid step.

CHANGED (2026-10-02, benchmarks): after the rebuild question, the benchmark
questions of benchmark_tools.start. Owner, 2026-10-02: "we need to give the
agent a WDI agent tool, like it can use the ILOStat and WDI to look up values
for population, etc...unemployment rates for a given year, etc.." and "ok do
it". When Work/harmonization/benchmarks.json is missing or holds no
population, the run asks the fetch question and fetches on a yes (a free web
call, which writes benchmarks.json). A no, the end of input and a failed
fetch print one line, and the run goes on. Then the look-up question comes
once. Neither question stops the run.

CHANGED (2026-10-03, compare): the look-up question is gone. Owner,
2026-10-03: "ok pls remove the part where it asys "agents may look up WDI and
ILOSTAT values for GHA" we dont care no need for permission". The fetch
question also comes when the last fetch had a failed request.

CHANGED (2026-10-03, retry question): after the benchmark questions, the
retry question. Owner, 2026-10-03, to the question "should a run ask 'The
DEM find failed. Run it again? (billable)' at the start, so a failed find
can be retried without --fresh?": "yes". Since the hotfix (600b290), a
rerun fills the cards of a failed find only from a saved find, and [s]
runs no find. So a find that failed with no saved result had no retry
except --section <agent> --fresh. confirm_retry lists each agent of
resume_scan.failed_finds with the reason that its card holds, then one
billable line, then "Type yes to run these finds again (Enter skips): ".
A yes puts the agents in ``StartCheck.retry``, and the pre-pass of each
agent runs its find (for LS, the questionnaire read) and fills the cards.
Enter, any other answer and the end of input print one dim line; nothing
runs, the cards stay, and the run goes on.

No model call happens here. The only network call and the only file write
are the benchmark fetch after its yes.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import benchmark_tools
import document_access
import plan_page
import progress
import questionnaire_set
import resume_scan
import session_limits
# CHANGED (2026-10-15, reply style): every yes question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # Codes/readiness, through plan_page

QUESTIONNAIRE_LEAD = ("{count} questionnaire files go to every find ({pages}). "
                      "Confirm that they all belong to {survey}.")
QUESTIONNAIRE_LEAD_LISTED = ("{count} questionnaire files are listed for every "
                             "agent ({pages}). Confirm that they all belong to "
                             "{survey}.")
QUESTIONNAIRE_PROMPT = ("Type yes to use all {count} files; any other answer "
                        "stops the run. ")
STOPPED = "The run stopped before any paid step."
LEAVE_OUT = ("To leave a file out, move it out of these folders and run the "
             "command again:")
# CHANGED (2026-10-01, B4a item 3): the texts of the rebuild question.
REBUILD_LEAD = ("The saved work of {agents} no longer loads, so {its} find "
                "and fill run again (billable):")
REBUILD_PROMPT = ("Type yes to rebuild and run them again; any other answer "
                  "stops the run. ")
STOPPED_KEPT = ("The run stopped before any paid step. The saved work was "
                "kept.")
# CHANGED (2026-10-03, retry question): the billable line, the prompt (the
# form "Type yes to <verb> (Enter skips):" of the prep screens) and the one
# dim line of an answer other than yes. The lead line and the agent lines
# come from resume_scan (retry_lead, FailedFind.line).
RETRY_COST = ("Billable: {sessions} of at most {limit} requests{each}, then "
              "the fill of {its} cards.")
RETRY_PROMPT = "Type yes to run these finds again (Enter skips): "
RETRY_SKIPPED = "No find runs again. The cards of the failed finds stay."


@dataclass(frozen=True)
class StartCheck:
    """What the person confirmed before the run starts.

    CHANGED (2026-10-01, B4a items 1 and 3): ``rebuild`` holds the codes
    of the agents whose saved payload the person agreed to rebuild, and
    ``scan`` is the saved run (resume_scan.ResumeScan). None keeps the
    old behavior of a direct call.

    CHANGED (2026-10-03, retry question): ``retry`` holds the codes of the
    agents whose failed find the person agreed to run again."""

    rebuild: frozenset[str] | None = None
    scan: Any = None
    retry: frozenset[str] = frozenset()


def _answer(screen: plan_page.Screen, prompt: str) -> str | None:
    """One answer without its end spaces, or None at the end of input.
    An empty line shows the prompt again."""
    while True:
        # CHANGED (2026-10-15, reply style): the question color of
        # theme.py (cyan). It was bold, the default of Screen.ask.
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            screen.asking = False
            return None
        if answer.strip():
            return answer.strip()


def _stop(screen: plan_page.Screen, folders: Iterable[Path]) -> None:
    """The stop lines of the questionnaire question."""
    screen.mark("flag", STOPPED, whole=True)
    screen.line(LEAVE_OUT)
    for folder in folders:
        screen.dim(plan_page.durable(str(folder)), 4)


def confirm_questionnaires(survey: Path, screen: plan_page.Screen) -> bool:
    """The questionnaire question. True when the run goes on: one file or
    none, or a typed yes."""
    held = questionnaire_set.read_set(survey)
    if held.count < 2:
        return True
    view = document_access.plan_view(survey, held)
    lead = QUESTIONNAIRE_LEAD_LISTED if view.listed else QUESTIONNAIRE_LEAD
    screen.blank()
    screen.mark("flag", lead.format(
        count=held.count, pages=progress.count(held.pages, "page"),
        survey=Path(survey).name), whole=True)
    copy_line = plan_page.COPY_LINE_LISTED if view.listed else plan_page.COPY_LINE
    for copy in held.duplicates:
        screen.dim(copy_line.format(
            name=copy.name, kept=copy.kept_name, how=copy.how), 4)
    answer = _answer(screen, QUESTIONNAIRE_PROMPT.format(count=held.count))
    if answer is not None and ui.is_yes(answer):
        return True
    _stop(screen, held.folders)
    return False


def rebuild_lines(scan: resume_scan.ResumeScan) -> list[str]:
    """One line per stale agent: its cause, and the decided cards that
    the rebuild does not reuse."""
    lines: list[str] = []
    for agent in scan.stale_agents():
        stale = agent.first_stale()
        line = f"{agent.code}: {stale.text if stale is not None else resume_scan.cause_text(None)}"
        held = agent.stale_decided
        if held > 0:
            line += (f"; {progress.count(held, 'decided card')} "
                     f"{'is' if held == 1 else 'are'} not reused")
        lines.append(line)
    return lines


def confirm_rebuild(scan: resume_scan.ResumeScan,
                    screen: plan_page.Screen) -> bool:
    """The rebuild question. True when the run goes on: no stale agent,
    or a typed yes."""
    stale = scan.stale_agents()
    if not stale:
        return True
    count = len(stale)
    screen.blank()
    screen.mark("flag", REBUILD_LEAD.format(
        agents=progress.count(count, "agent"),
        its="its" if count == 1 else "their"), whole=True)
    for line in rebuild_lines(scan):
        screen.line(line, 4)
    answer = _answer(screen, REBUILD_PROMPT)
    if answer is not None and ui.is_yes(answer):
        return True
    screen.mark("flag", STOPPED_KEPT, whole=True)
    return False


def retry_cost(failed: Iterable[resume_scan.FailedFind]) -> str:
    """The billable line of the retry question: the finds (for LS, the
    questionnaire read), their request ceiling, and the fill after them.

    CHANGED (2026-10-05, option B): LS counts as a questionnaire read only
    when it has a document (FailedFind.read). With no document, its find is
    a model find."""
    failed = list(failed)
    codes = [item.code for item in failed]
    reads = sum(bool(getattr(item, "read", False)) for item in failed)
    finds = len(codes) - reads
    parts = []
    if finds:
        parts.append(progress.count(finds, "find"))
    if reads:
        parts.append(progress.count(reads, "questionnaire read"))
    return RETRY_COST.format(sessions=" and ".join(parts),
                             limit=session_limits.MAX_READ_REQUESTS,
                             each=" each" if len(codes) > 1 else "",
                             its="their" if len(codes) > 1 else "its")


def confirm_retry(survey: Path, scan: resume_scan.ResumeScan,
                  screen: plan_page.Screen) -> frozenset[str]:
    """The retry question (Added 2026-10-03, retry question). The codes of
    the agents whose find runs again: those of resume_scan.failed_finds
    after a typed yes, else none. With no failed find, it asks nothing. An
    empty line (Enter), any other answer and the end of input give none,
    with one dim line, and the run goes on."""
    failed = resume_scan.failed_finds(survey, scan)
    if not failed:
        return frozenset()
    screen.blank()
    screen.mark("flag", resume_scan.retry_lead(failed), whole=True)
    for item in failed:
        screen.line(item.line, 4)
    screen.line(screen.c("y", retry_cost(failed)))
    answer = screen.ask(RETRY_PROMPT, color=plan_page.theme.QUESTION_COLOR)
    if answer is None:
        screen.end_prompt_line()
        screen.asking = False
    elif ui.is_yes(answer):
        return frozenset(item.code for item in failed)
    screen.dim(RETRY_SKIPPED)
    return frozenset()


def check(survey: Path | str, screen: plan_page.Screen, confirmation: Any,
          *, codes: Iterable[str], variables: Iterable[str] | None = None
          ) -> StartCheck | None:
    """The questions before any paid step. None stops the run (exit 0).

    Current attempts of ``variables`` can come from a different run mode.
    Their source modes join the rebuild check, but only ``codes`` execute
    finds. Omitted variables default to every variable of those codes.

    CHANGED (2026-10-02, benchmarks): the benchmark questions come last
    (benchmark_tools.start). They never stop the run.

    CHANGED (2026-10-01, B4a item 3): after the questionnaire question,
    the rebuild question names each agent of ``codes`` whose saved
    payload no longer loads, with its cause. The returned StartCheck
    holds those agents and the scan.

    CHANGED (2026-10-03, retry question): the retry question comes after
    the benchmark questions (confirm_retry). It never stops the run. The
    StartCheck holds the agents of its yes."""
    survey = Path(survey)
    try:
        session_limits.attach_max_pages()
    except ValueError:
        screen.mark("fail", session_limits.ATTACH_ERROR, whole=True)
        screen.mark("flag", STOPPED, whole=True)
        return None
    if not confirm_questionnaires(survey, screen):
        return None
    codes = tuple(str(code).upper() for code in codes)
    names = tuple(variables) if variables is not None else tuple(
        name for code in codes for name in resume_scan.payload_variables(code))
    source_codes = resume_scan.source_codes(survey, names)
    scan = resume_scan.scan(survey, confirmation=confirmation,
                            codes=tuple(dict.fromkeys((*codes, *source_codes))),
                            variables=names)
    if not confirm_rebuild(scan, screen):
        return None
    # CHANGED (2026-10-02, benchmarks): the fetch question and the look-up
    # question. They print at most one line each, and the run goes on.
    # CHANGED (2026-10-03, compare): only the fetch question is left.
    benchmark_tools.start(survey, screen)
    # CHANGED (2026-10-03, retry question): the last question before the
    # first paid step. Owner: "yes".
    # A source mode can require a rebuild warning without being executed:
    # switching to Tier 1 does not rerun an old DEM find, or vice versa.
    executing = resume_scan.ResumeScan(
        tuple(agent for agent in scan.agents if agent.code in codes),
        scan.left_off, scan.all_decided)
    retry = confirm_retry(survey, executing, screen)
    return StartCheck(rebuild=frozenset(item.code for item in scan.stale_agents()),
                      scan=scan, retry=retry)


__all__ = [
    "LEAVE_OUT",
    "QUESTIONNAIRE_LEAD",
    "QUESTIONNAIRE_LEAD_LISTED",
    "QUESTIONNAIRE_PROMPT",
    "REBUILD_LEAD",
    "REBUILD_PROMPT",
    "RETRY_COST",
    "RETRY_PROMPT",
    "RETRY_SKIPPED",
    "STOPPED",
    "STOPPED_KEPT",
    "StartCheck",
    "check",
    "confirm_questionnaires",
    "confirm_rebuild",
    "confirm_retry",
    "rebuild_lines",
    "retry_cost",
]

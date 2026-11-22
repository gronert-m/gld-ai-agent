"""The plan page of ``harmonization "<folder>"``.

The owner set the first milestone on 2026-09-26. The command shows the
plan page that the harmonization branch showed at c104cea, and it asks
for one typed yes. The entry command then runs the harmonization run: the 9
agents in order, with one card per variable (survey_run.py). This module
only draws the plan page; it does not run that next stage itself.

CHANGED (2026-09-30, B1 run loop): the page of the whole run (whole_run)
gives the 10 agents with their variable counts, the paid sessions, the
maximum request count and the two waiting lists. The owner approved the
layout in the B1 spec (R8, "sure"). The labor-status page stays for the
lstatus tests and for ``--section LS``; the section page stays for the
other agents.

CHANGED (2026-10-05, option B): the labor-status page is gone. lstatus is a
variable of the LS fill, so ``--section LS`` shows the section page of
every agent, with the questionnaire read in its find row (LS_FIND) and the
line of the labor-age rule. A page with no section and no whole run shows
the page of the whole run: since 2026-09-30 the command with no flag runs
the whole survey. Finding F32 of the lstatus review: "The --section LS plan
page is the old pilot page."

This module builds the page. It keeps the words, the layout, the colors
and the plain form of c104cea (pilot.py: plan and plan_fresh). The
facts come from the disk in the same way:

* progress.Tasks (Codes/readiness) gives the data preparation, the
  questionnaires found and the saved benchmark rates.
* The GLD Schema folder gives the sections and their variables. Each
  folder with a VAR page is one section, and each VAR page is one
  variable. The section order is the order of the review loop at
  c104cea.

The owner changed four parts on 2026-09-26, and c104cea did not have
them:

* The row "encode the questionnaires" is gone, and the rows after it
  moved up. The owner stopped the questionnaire encoding. The lines
  that existed only for the encoding are gone too. These are the
  doc-review line, the questionnaire calls of the task count and the
  token sentence.
* The sections "what leaves this machine" and "what needs you" are
  gone, with every line in them. The owner wants a short page.
* The section "the assembled dataset", directly above the prompt. It
  names the dataset of part 1 from the records of prep only, and it
  prints no data value.
* The prompt, in the owner's words: "Type yes to start <survey>, any
  other responses spawns an agent. " It is the same in every state.

Some facts of c104cea came from removed code, and they stay out. These
are the source lists of the section agent, the variable cards and the
stale marks. They are also the resume plan, the reopened cards and the
check of the saved dataset. So each section counts its source search,
each variable and its Stata check as open tasks.

The page always shows the full plan and the assembled dataset of prep.
The plan choices of milestone 1 (a skipped section, the benchmark fetch
off and a chosen dataset) are gone with the plan agent, and the page
does not read plan.json. The planning agent changes the assembly with
the prep tools, and the page reads the records of prep again after it.

No model call, no network call and no file write happens here.

CHANGED (2026-10-27, from the comparison to the run): the page of the
whole run shows the reuse plan of harmonize-compare when the survey has one
(reuse_block): one bullet for each group of its variables, the names of the
code copies, the requests that the plan expects with the ceiling, and the
questions that can still come after the yes (ASKS LATER). A failed find runs
again with no question, so the page says that in one line where it named
the retry question before. The block reads files only and imports no model
module.
"""
from __future__ import annotations

import re
import signal
import sys
import textwrap
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
ROOT = CODES.parent
READINESS = CODES / "readiness"
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import progress  # noqa: E402
import theme  # noqa: E402
import session_limits  # noqa: E402

# The GLD Schema folder of the repository, relative to its root.
GLD_SCHEMA = Path("Environment Prepping") / "GLD Schema"
DEFAULT_SCHEMA = ROOT / GLD_SCHEMA

# The prompt, in the owner's own words (2026-09-26). It replaces the
# three prompts of c104cea: "Type yes to start <survey>: ", "Type yes to
# run part 1 only: " and the review-only prompt. Keep the wording.
PROMPT = "Type yes to start {name}, any other responses spawns an agent. "

# The schema section codes and the names a person reads.
SECTION_NAMES = {"SUR": "survey", "GEO": "geography",
                 "DEM": "demography", "EDU": "education",
                 "TRN": "training", "LAB": "labor", "MIG": "migration"}

# The template order of the GLD blocks (review.py at c104cea). A section
# outside this list sorts after these, alphabetically.
SECTION_ORDER = ("survey", "geography", "demography", "education",
                 "training", "labor", "migration")

# The command a person types to go on.
FRONT_DOOR = "harmonization"

# The widest line of the assembled dataset section, in columns. A path
# is the one exception: the code never breaks a path.
LINE_LIMIT = 99

# The words of the assembled dataset section.
ASSEMBLED_RULE = "the assembled dataset"
ASSEMBLED_LEAD = "The harmonization uses this assembled dataset:"
NO_ASSEMBLY = ("No assembled dataset exists yet, so part 1 prepares the "
               "data first.")
NOT_ASSEMBLED = ("Prep has not finished the assembled dataset, so part 1 "
                 "prepares the data first.")
# CHANGED (2026-10-18, dataset record): the line said "so part 1 prepares
# the data first", but nothing prepares the data in this state. The yes
# line (plan_choices.MISSING_DATASET) names the file.
DATASET_MISSING = ("The assembled dataset file is missing. Run "
                   "harmonization-prep on this survey first.")

# CHANGED (2026-10-01, B4a item 6): the words of the questionnaire block.
# Owner, 2026-10-01: "if there is multiple questionnaires, we should flag
# that in the beginning of harmonization and say, there are multiple
# questionnaires, please confirm they will be used? PLease ensure no
# duplicate questionnaire to avoid token waste", and "separate prompt".
QUESTIONNAIRE_RULE = "the questionnaires that each find attaches"
QUESTIONNAIRE_OTHER = "read when the agent asks"
QUESTIONNAIRE_UNREADABLE = "cannot be read"
COPY_LINE = "attached once: {name} is a copy of {kept} ({how})"
QUESTIONNAIRE_FLAG = ("{count} files and {pages} go to every find. After yes, "
                      "a separate question asks you to confirm them.")
QUESTIONNAIRE_FLAG_PLAN_ONLY = "{count} files and {pages} go to every find."
# CHANGED (2026-10-27, check audit): the line of a set of files that an
# earlier yes holds (run_start.confirmed_day). No question follows the yes.
QUESTIONNAIRE_CONFIRMED = ("{count} files and {pages} go to every find. You "
                           "confirmed these files on {day}, so no question "
                           "follows.")
QUESTIONNAIRE_NONE = "No questionnaire file: the finds read the data only."
# CHANGED (2026-10-02, document access): the words of a survey whose
# questionnaire PDFs are not attached (the attach rule of document_access),
# and the line of Doc/Technical. Drafts for the owner to change.
QUESTIONNAIRE_RULE_LISTED = "the documents that each agent reads when it asks"
QUESTIONNAIRE_LISTED = "{pages}, read when an agent asks"
COPY_LINE_LISTED = "listed once: {name} is a copy of {kept} ({how})"
QUESTIONNAIRE_FLAG_LISTED = ("{count} files and {pages} are listed for every "
                             "agent. After yes, a separate question asks you "
                             "to confirm them.")
QUESTIONNAIRE_FLAG_LISTED_PLAN_ONLY = ("{count} files and {pages} are listed "
                                       "for every agent.")
QUESTIONNAIRE_TECHNICAL_ONLY = ("No questionnaire file. The agents can read "
                                "{files} in Doc/Technical.")
# CHANGED (2026-10-17, codebook map): the line above the codebook rows of a
# survey with no questionnaire file (PlanPage.codebooks).
CODEBOOK_LEAD = "The agents read a codebook by variable when it has a map:"
TECHNICAL_ROW = "Doc/Technical"
TECHNICAL_DETAIL = "{files}, read when an agent asks"
FIND_ATTACHED = "One session, at most {limit} requests, the PDFs attached once."
# CHANGED (2026-10-05, option B): the find row of the labor-status agent.
# CHANGED (2026-10-07, cost): a survey with codebooks only gets no read
# (route_chain.needs_read). The line said "With a questionnaire or a
# codebook, one questionnaire read". The last sentence names the find
# after a read with no question, which the maximum of the run counts
# (session_limits.max_requests).
LS_FIND = ("With a document that is not a codebook, one questionnaire read of "
           "at most {limit} requests, and code builds the find from it. With "
           "only codebooks or no document, one find from the column index. A "
           "read that gives no question is followed by that find.")
LS_AGE_RULE = "The labor-age rule runs after age and minlaborage are approved."
FIND_LISTED = ("One session, at most {limit} requests. The agent reads the "
               "pages that it needs.")
# CHANGED (2026-10-06, Escape stops one variable): the line under the fill
# row of the section page (section_run.STOP_HELP is the line of the fill).
FILL_ESCAPE = "Esc stops one variable while the fill runs."
# CHANGED (2026-10-28, second look): the lines of row 3 of the page of the
# whole run, and the line under the fill row of a section page. The stop
# after 3 requests with no progress is section_session.MAX_CONSECUTIVE_NO_
# PROGRESS; the page imports no session module, so the value is here too.
MAX_NO_PROGRESS = 3
LOOK_ROWS = (
    "each agent: one questionnaire read and one fill; after each fill, code "
    "computes the draft results with no request",
    "the user lens reads the draft results and the ILOSTAT rows as a user of "
    "the data would, in at most {lens} requests",
    "then one second look works again on the variables of that fill that the "
    "lens flags, that have no proposal or no value, or whose ILOSTAT rate "
    "differs by more than its limit",
    "the second look has the fill limit of the agent and stops after {stalls} "
    "requests with no progress",
    "at most {count} requests in all for harmonization sessions",
)
FILL_LOOK = ("After each fill, a user lens of at most {lens} requests, then one second "
             "look of at most {limit} requests on the variables that it or code flags.")
# CHANGED (2026-10-21, tier 1 in one run): the word of the count of the fill
# sessions on the fill row, "Two sessions, one after the other" for tier 1.
FILL_COUNT = {2: "Two", 3: "Three"}
# CHANGED (2026-10-01, B4a item 1): the saved run on the page of the whole
# run, and the resume prompt. Owner, 2026-10-01: "it should ask: continue
# where you left off at [variable]. If no previous run, no need to mention
# anything".
SAVED_RUN_RULE = "the saved run"
REUSE_LEAD = "The run reuses this saved work for free:"
NO_SAVED_WORK = "No saved work for {names}."
# CHANGED (2026-10-17, later list): the row of an agent whose saved work
# changed. A yes at the resume question keeps its decided cards and checks
# them again for free (resume_change), so the row counts them. It said
# "nothing: <cause>".
KEPT_ROW = "{code} {cards}, kept after yes; {cause}"
# CHANGED (2026-10-26, cards at the end): the dim line of row 3 of the page
# of the whole run. Owner, 2026-10-26: "So like all section agents would
# just run all at once rather than stopping".
NO_STOP_ROW = ("the agents run one after the other, with no stop; all cards "
               "come after the last agent")
ALL_DECIDED = "Every variable has a decision."
RESUME_PROMPT = ("Continue where you left off at {variable}? Type yes to "
                 "continue the run for {survey}; any other response spawns an "
                 "agent. ")
REPLAY_PROMPT = ("Type yes to replay saved cards for free, show the summary and "
                 "finalize the do-file for {survey}; any other response spawns "
                 "an agent. ")
# The line of a resumed run when the saved run cannot be read (decision D19).
SAVED_RUN_LINE = ("A saved run exists. yes resumes it. A harmonization model "
                  "request starts only when a variable needs one.")
# CHANGED (2026-10-01, B4b simulation fix F3): the maximum of a resumed run.
# Before, only the page of a first run gave "at most 200 requests in all".
REQUESTS_LEFT = "at most {count} requests for harmonization sessions in this run"
NO_REQUEST_LEFT = "no model request for harmonization sessions in this run"
EXPORT_PLAN = (
    "After the last GLD variable, the run automatically creates the draft "
    "do-file, checks it in Stata and saves a complete verified file in Programs.",
    # CHANGED (2026-11-14, repair question): a failed check asks first.
    "Initial generation and Stata checks are free. Failed checks ask one "
    f"question before billable code repair: at most {session_limits.MAX_EXPORT_REQUESTS} extra requests and "
    f"{session_limits.MAX_EXPORT_REPAIRS} repair drafts; stop after "
    f"{session_limits.MAX_EXPORT_NO_PROGRESS} consecutive requests without progress.",
    "If finalization cannot finish, the draft and report stay in Work.",
    # Added (2026-11-12, preamble): the documents step of the preamble.
    "Before the draft, one agent fills the preamble of the do-file from the "
    f"documents: at most {session_limits.MAX_PREAMBLE_REQUESTS} billable requests. The run shows the "
    "preamble, and you accept it or change a field.",
)
# CHANGED (2026-10-02, the fresh run): the third answer at the resume prompt
# (fresh_run.ANSWER). Owner, 2026-10-02: "yes --fresh would be good.. put
# that in the pipeline". The brief: "The resume prompt gets a third answer,
# "start fresh", with the same list and the same typed yes as --fresh."
FRESH_HINT = ('Type "start fresh" to set the saved run aside and start from '
              "scratch.")
# CHANGED (2026-10-03, retry question): the dim line under the failed finds
# of --plan-only. Owner, 2026-10-03, to the question "should a run ask 'The
# DEM find failed. Run it again? (billable)' at the start?": "yes".
# CHANGED (2026-10-27, from the comparison to the run): the run asks no
# retry question. The owner's answer of 2026-10-26: a failed find runs
# again with no second question, because the one yes at the start of the
# run covers it. The line said "The run asks at the start whether to run
# these finds again (billable). Plan-only mode asks nothing."
PLAN_ONLY_RETRY = ("After the yes of a run, these finds run again with no "
                   "question (billable).")
# CHANGED (2026-10-27, check audit): the plan-only line and prompt in one
# place, because the page of one section with --plan-only uses them too.
# Before, --section with --plan-only was refused.
PLAN_ONLY_LINE = ("Plan-only mode: yes confirms the assembled dataset and stops. "
                  "No payload or model session starts.")
PLAN_ONLY_PROMPT = ("Type yes to confirm the assembled dataset and stop "
                    "before the harmonization run starts for {name}; any "
                    "other response spawns an agent. ")
# Added (2026-10-27, from the comparison to the run): the same line on the
# page of a saved run, under the failed finds.
RESUME_RETRY = ("After yes, these finds run again with no question "
                "(billable). The yes covers them.")
# Added (2026-10-27, from the comparison to the run): the reuse block of the
# page of the whole run (reuse_block). Owner, 2026-10-26: "running
# harmonized compare should give me like options to progress to create a
# harmonization code for the target survey", and on the reused variables:
# they are "approved in the end" with "an option to just inspect".
REUSE_RULE = "the reuse plan from {reference}"
REUSE_RULE_DAY = "the reuse plan from {reference} (harmonize-compare, {day})"
REUSE_WORDS = {
    "code copies": ("They make no request. Code approves them at the end of the "
                    "run, and a name that you type at the last question opens one."),
    "Fill only": "Fill gets the assessed sources, so no Find runs.",
    "Find and Fill": "Find looks for the sources first, then Fill writes the code.",
    "new source": "Fill gets a new source column for {names}.",
    "no source": "Each one gets a card with no request. [s] on the card opens the agent.",
    "code builds": "Code builds them at their cards, with no request.",
}
REUSE_NOT_USED = "The run uses no reuse plan: {why}"
REQUESTS_LABEL = "REQUESTS"
# CHANGED (2026-10-28, second look): the expected count holds the user lens
# and the second look after each fill, as the ceiling does, so the sentence
# says so. The rest of the gap comes from a card or a source that code
# refuses at run time: a find or a fill can then run for it.
REQUESTS_TEXT = ("The plan expects at most {expected} requests, with the user lens "
                 "and the second look after each fill. The ceiling is {ceiling}, "
                 "because code can refuse a card or a source at run time, and then "
                 "a find or a fill can run for it.")
REQUESTS_NONE = ("The plan expects no request. The ceiling is {ceiling}, because "
                 "code can refuse a card or a source at run time.")
ASKS_LABEL = "ASKS LATER"
ASK_SIGN_IN = "The sign-in question of the gateway comes once."
ASK_QUESTIONNAIRES = ("The questionnaire question comes, because {count} files go "
                      "to every find.")
ASK_FETCH = ("The benchmark fetch question comes, because benchmarks.json holds "
             "no population. The fetch is free, and it uses the network.")
ASK_EXPORTS = ("One question about the tables in Doc/Technical that look like "
               "data exports comes when the run finds one.")
ASK_NONE = "No question comes before the cards."
# CHANGED (2026-10-27, check audit): a find that fails asks at once whether
# to run it again in this run. It said "A find that fails runs again at the
# start of the next run, with no question." Owner, 2026-10-26: "Stop being
# so anal".
ASK_RETRY = ("A find that fails asks at once whether to run it again (billable, "
             "Enter skips). A find that still fails runs again at the start of "
             "the next run, with no question.")

# The words for an assembly step, by the operation that the plan records.
_STEP_WORDS = {"master": "master", "merge": "merged", "append": "appended"}
_CARDINALITY = re.compile(r"[1mM]:[1mM]")


def front_door(survey_argument: str, *extra: str) -> str:
    """The command a person types to go on: harmonization "<survey>"."""
    text = f'{FRONT_DOOR} "{survey_argument}"'
    return " ".join([text, *extra]) if extra else text


def durable(text: str) -> str:
    """The text with any Windows drive alias replaced by the durable
    path (short_paths.durable_text). Elsewhere the text stays."""
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


# ---------------------------------------------------------------------------
# the sections of the GLD Schema folder
# ---------------------------------------------------------------------------


def section_name(label: Any) -> str:
    """The section name a person reads. A schema code (SUR, LAB) and a
    name in any case give the name of SECTION_ORDER; another label
    stays as it is (review.section_name at c104cea)."""
    text = str(label if label is not None else "").strip()
    named = SECTION_NAMES.get(text.upper())
    if named:
        return named
    if text.casefold() in SECTION_ORDER:
        return text.casefold()
    return text


def _section_rank(code: str) -> tuple:
    held = section_name(SECTION_NAMES.get(code.upper(), code.casefold()))
    try:
        return (0, SECTION_ORDER.index(held), "")
    except ValueError:
        return (1, 0, held)


def section_codes(gld_schema: Path | str) -> list[str]:
    """The schema's section codes, in the section order of c104cea.

    A section is a folder with at least one VAR page.
    """
    root = Path(gld_schema)
    codes: list[str] = []
    try:
        for path in sorted(root.iterdir()):
            if path.is_dir() and not path.name.startswith(".") \
                    and any(path.glob("VAR-*.md")):
                codes.append(path.name)
    except OSError:
        return []
    return sorted(codes, key=_section_rank)


def schema_variables(gld_schema: Path | str, code: str) -> list[str]:
    """The GLD variables of one section, from its VAR page names."""
    folder = Path(gld_schema) / code
    try:
        return sorted(path.stem[len("VAR-"):]
                      for path in folder.glob("VAR-*.md"))
    except OSError:
        return []


def benchmarks_hold_values(survey: Path | str) -> bool:
    """True when the benchmarks.json of the survey holds the WDI total
    population (benchmarks.holds_population). A missing file, a file that
    does not read and a file with no population give False. Reading the
    file never touches the network (Added 2026-10-02, benchmarks).

    CHANGED (2026-10-03, ilopop): a total population from ILOSTAT (UN
    estimates) also makes the row done. Owner, 2026-10-03: "Yes. take it from
    ILOSTAT"."""
    folder = str(CODES / "benchmarks")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import benchmarks  # noqa: PLC0415

    try:
        return benchmarks.holds_population(
            benchmarks.read_cache(benchmarks.cache_path(survey)))
    except (OSError, ValueError):
        return False


@dataclass
class Section:
    """One GLD section of the plan: its code, its name and its variables
    from the VAR pages."""

    code: str
    name: str
    targets: list[str]


# ---------------------------------------------------------------------------
# the tasks of the plan
# ---------------------------------------------------------------------------


class PlanTasks:
    """The tasks of the plan, read from the disk once.

    progress.Tasks gives the data preparation and the benchmark fetch.
    The GLD Schema folder gives one source search and one Stata check
    for each section, and one task for each variable, as at c104cea.
    The source lists and the cards of c104cea came from removed code,
    so these tasks are open. The run encodes no questionnaire, so the
    questionnaire calls of progress.Tasks are no task here.
    """

    def __init__(self, survey: Path | str, gld_schema: Path | str) -> None:
        self.base = progress.Tasks(survey, skipped=())
        self.survey = self.base.survey
        self.work = self.base.work
        self.prep_done = self.base.prep_done
        # CHANGED (2026-10-02, benchmarks): the row "benchmark fetch" is done
        # only when benchmarks.json holds the population, not when the file
        # exists. Owner addition 1: "The plan page row "benchmark fetch" is
        # done only when the file holds the values."
        self.benchmarks_fetched = benchmarks_hold_values(self.survey)
        self._sections = [
            Section(code=code, name=section_name(code),
                    targets=schema_variables(gld_schema, code))
            for code in section_codes(gld_schema)]

    def questionnaires_found(self) -> bool:
        """True when the survey holds a questionnaire. Rows 2 and 3 wait
        for one, as at c104cea."""
        return bool(self.base.questionnaires())

    def sections(self) -> list[Section]:
        """The sections that the run codes."""
        return list(self._sections)

    def items(self) -> list[tuple[str, str, bool]]:
        """Every task as (kind, name, done), in run order."""
        held = [("data preparation", "", self.prep_done),
                ("benchmark fetch", "", self.benchmarks_fetched)]
        for section in self._sections:
            held.append(("source search", section.code, False))
        for section in self._sections:
            for name in section.targets:
                held.append(("variable", name, False))
            held.append(("Stata check", section.code, False))
        return held

    def breakdown(self) -> dict[str, int]:
        """The task count of each kind, in run order."""
        held: dict[str, int] = {}
        for kind, _, _ in self.items():
            held[kind] = held.get(kind, 0) + 1
        return held

    def total(self) -> int:
        return len(self.items())

    def done(self) -> int:
        return sum(1 for _, _, finished in self.items() if finished)

    def percent(self) -> int:
        total = self.total()
        return (100 * self.done()) // total if total else 0


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------


class Screen:
    """The one output channel of the page (pilot._Screen at c104cea).

    On a terminal that takes VT processing the screen is styled: the
    colors, the box, the rules and the glyphs of the mock. Otherwise
    it is plain: the same words, no color, the mark words ok, FAIL and
    flag, and the clock time before each line. An injected ``say``
    (the tests) gets the plain lines with no clock time.
    """

    def __init__(self, *, say: Callable | None = None,
                 ask: Callable | None = None, stream: Any = None,
                 plain: bool = False,
                 clock: Callable[[], str] | None = None) -> None:
        self._say = say
        self._ask = ask or input
        # The built-in input leaves the prompt line open when the input
        # is not a terminal. ``ask`` then ends the line.
        self._reads_input = ask is None
        self.stream = stream if stream is not None else sys.stdout
        if say is not None or plain:
            self.styled = False
        else:
            self.styled = (theme.stream_wants(self.stream)
                           and theme.enable_vt())
        self.glyph_set = (theme.glyph_set(self.stream) if self.styled
                          else "plain")
        self.marks = theme.GLYPH_SETS[self.glyph_set]
        self.stamp = (not self.styled) and say is None
        self._clock = clock or (lambda: datetime.now().strftime("%H:%M:%S"))
        self.asking = False
        # A live line at the bottom (progress.LiveBlock), as in
        # child_screen.Screen: a line goes above it.
        self.block: Any = None
        # CHANGED (2026-10-02, card titles): True after the first card of
        # this screen printed the box "GLD HARMONIZATION · <survey>"
        # (proposal_review.card_box). One harmonization command passes one
        # screen to every card, so the box shows once per command.
        self.survey_shown = False

    # -- the pieces ----------------------------------------------------

    def c(self, color: str, text: str) -> str:
        return theme.paint(color, text) if self.styled else str(text)

    @property
    def sep(self) -> str:
        return (" " + self.c("dim", "·") + " ") if self.styled else ", "

    # -- the output ----------------------------------------------------

    def emit(self, text: str = "") -> None:
        for line in str(text).split("\n"):
            if self._say is not None:
                self._say(line)
                continue
            if self.stamp and line.strip() and not line.startswith("--"):
                line = f"{self._clock()} {line}"
            if self.block is not None and self.block.vt:
                self.block.note(line)
                continue
            try:
                self.stream.write(line + "\n")
                self.stream.flush()
            except (OSError, ValueError):
                pass

    def line(self, text: str = "", indent: int = 2) -> None:
        if not text:
            self.emit("")
            return
        pad = indent if self.styled else max(indent - 2, 0)
        self.emit(" " * pad + str(text))

    def dim(self, text: str, indent: int = 2) -> None:
        self.line(self.c("dim", text), indent)

    def mark(self, kind: str, text: str, detail: str | None = None, *,
             whole: bool = False, indent: int = 2) -> None:
        """One status line: done (✓, green), flag (⚑, yellow) or fail
        (✗, red). ``whole`` paints the text too."""
        color = {"done": "g", "flag": "y", "fail": "r"}[kind]
        if self.styled:
            glyph = self.marks[kind]
            body = (self.c(color, glyph + " " + text) if whole
                    else self.c(color, glyph) + " " + text)
            tail = (" " + self.c("dim", "· " + detail)) if detail else ""
            self.line(body + tail, indent)
            return
        word = self.marks[kind]
        tail = (", " + detail) if detail else ""
        self.line(f"{word:<6}{text}{tail}", indent)

    def mark_wrapped(self, kind: str, text: str, *, whole: bool = True,
                     indent: int = 2, width: int = LINE_LIMIT) -> None:
        """One status line (mark) folded at ``width`` columns. A wrapped
        line starts under the first letter of the text, in the styled and
        in the plain form. No word is cut.

        Added (2026-10-27, check audit) for the flag lines of the stops
        that became flags."""
        lead = 2 if self.styled else 6
        room = max(20, width - indent - lead)
        pieces = textwrap.wrap(str(text), room, break_long_words=False,
                               break_on_hyphens=False) or [str(text)]
        self.mark(kind, pieces[0], whole=whole, indent=indent)
        color = {"done": "g", "flag": "y", "fail": "r"}[kind]
        for piece in pieces[1:]:
            shown = self.c(color, piece) if whole else piece
            # In the plain form line() takes two columns off the indent, as
            # mark() does, so the text columns agree.
            self.line(shown, indent + lead)

    def blank(self) -> None:
        self.emit("")

    def rule(self, title: str) -> None:
        self.emit("")
        self.emit(theme.rule(title) if self.styled
                  else theme.plain_rule(title))

    def end_prompt_line(self) -> None:
        """End the line of a prompt that a Ctrl-C or the end of input
        cut: the cursor is still after the prompt. The lines of ``say``
        are whole."""
        if self._say is not None:
            return
        try:
            self.stream.write("\n")
            self.stream.flush()
        except (OSError, ValueError):
            pass

    def box(self, title: str) -> None:
        self.emit("")
        self.emit(theme.box(title) if self.styled
                  else theme.plain_box(title))

    @property
    def reads_terminal(self) -> bool:
        """True when this screen reads the built-in input and writes its
        own lines (no ``ask`` and no ``say`` given), and stdin and its
        stream are both a terminal.

        Added (2026-10-17, later list): card_conversation.terminal_screen
        reads this property. Before, it read the private fields
        ``_reads_input`` and ``_say``."""
        return (self._reads_input is True and self._say is None
                and _terminal(sys.stdin) and _terminal(self.stream))

    def ask(self, prompt: str, *, color: str = theme.QUESTION_COLOR
            ) -> str | None:
        """One typed line. None at the end of input.

        When the input is not a terminal, nothing echoes the answer and
        its line end. The prompt line then ends here, so the next text
        starts on a new line.

        CHANGED (2026-10-02, conversation colors): ``color`` paints the
        styled prompt. It is bold by default; the [s] conversation asks in
        cyan ("c"), so its question does not look like the reply.

        CHANGED (2026-10-17, later list): the default is
        theme.QUESTION_COLOR (cyan), the one color of every question
        (owner, 2026-10-15: "they should be all consistent"). It was bold
        ("b"). A caller that wants another color passes it.

        CHANGED (2026-11-14, stray stop key): after the first card of this
        screen (``survey_shown``), a Ctrl+C or a Ctrl+Break at the question
        asks STOP_QUESTION. A typed yes, the end of input or a second stop
        key ends the run with the KeyboardInterrupt, as before. Any other
        answer asks the first question again. Before the first card, a stop
        key ends the run at once, as before, because no card is saved yet.

        CHANGED (2026-11-14, stop key in the chat box): read_or_stop holds
        these rules, so the chat box of the talk uses them too."""
        shown = self.c(color, prompt) if self.styled else prompt
        self.asking = True
        answer = self.read_or_stop(lambda: self._read(shown), color)
        self.asking = False
        if answer is not None and self._reads_input \
                and not _terminal(sys.stdin):
            self.end_prompt_line()
        return answer

    def read_or_stop(self, read: Callable[[], str | None],
                     color: str = theme.QUESTION_COLOR) -> str | None:
        """This gives the answer of ``read``. A stop key during the read can
        ask STOP_QUESTION.

        Added (2026-11-14, stop key in the chat box). The rules are those of
        ask. After the first card of this screen, a stop key during the
        read asks STOP_QUESTION. A typed yes, the end of input or a second
        stop key ends the run with the KeyboardInterrupt. Any other answer
        calls ``read`` again. On Windows, Ctrl+Break raises a
        KeyboardInterrupt only during this call, so the screen can ask the
        question.
        At other times, for example while the agent works on a message,
        Ctrl+Break stops the run as before.

        CHANGED (2026-11-19, stop key at the end of a read): on Windows,
        the console can end the read at Ctrl+Break with the end of input
        before the handler runs. The handler then waits. Before, it ran in
        the finally, so the stop question did not show and the handler
        stayed set. Now _take_stop_key lets a waiting handler run inside
        the loop, so the screen asks STOP_QUESTION. The finally puts the
        old handler back also when a waiting handler runs there."""
        caught, previous = _catch_break()
        try:
            while True:
                try:
                    answer = read()
                    _take_stop_key(caught)
                    return answer
                except KeyboardInterrupt:
                    if not self.survey_shown:
                        raise
                    self.end_prompt_line()
                    stop = self._read(self.c(color, STOP_QUESTION)
                                      if self.styled else STOP_QUESTION)
                    # A second stop key that waits here ends the run.
                    _take_stop_key(caught)
                    if stop is None or stop.strip().lower() == "yes":
                        raise KeyboardInterrupt from None
        finally:
            if caught:
                # signal.signal runs a waiting handler before it changes
                # the handler. If that handler raises, the old handler is
                # not back yet, so the except puts it back.
                try:
                    signal.signal(signal.SIGBREAK, previous)
                except KeyboardInterrupt:
                    signal.signal(signal.SIGBREAK, previous)
                    raise

    def _read(self, shown: str) -> str | None:
        """Read one answer with the input of the screen. The answer is None
        at the end of input.

        Added (2026-11-14, stray stop key). CHANGED (2026-11-14, stop key in
        the chat box): read_or_stop now sets the Ctrl+Break handler."""
        try:
            raw_answer = self._ask(shown)
        except EOFError:
            return None
        return None if raw_answer is None else str(raw_answer)


# Added (2026-11-14, stray stop key): the question after a stop key at a
# prompt. Windows asks "Terminate batch job (Y/N)?" only after the run stopped.
STOP_QUESTION = ("Stop the run? Your cards are saved. "
                 "Type yes to stop, or press Enter to go on. ")


def _break_to_interrupt(signum: int, frame: Any) -> None:
    raise KeyboardInterrupt


def _take_stop_key(caught: bool) -> None:
    """Run a Ctrl+Break handler that waits, here and now.

    Added (2026-11-19, stop key at the end of a read). The console read
    of Windows runs in C. A Ctrl+Break can end that read with the end of
    input, and the Python handler runs only later. signal.signal runs a
    waiting handler before it sets the handler, so this call raises the
    KeyboardInterrupt here. The call sets the same handler again, so it
    changes nothing else. It does nothing when read_or_stop set no
    handler."""
    if caught:
        signal.signal(signal.SIGBREAK, _break_to_interrupt)


def _catch_break() -> tuple[bool, Any]:
    """Make Ctrl+Break raise a KeyboardInterrupt (Windows only).

    Added (2026-11-14, stray stop key). It gives (True, the old handler),
    or (False, None) when the system has no SIGBREAK or this is not the
    main thread."""
    if not hasattr(signal, "SIGBREAK"):
        return False, None
    try:
        previous = signal.signal(signal.SIGBREAK, _break_to_interrupt)
    except (ValueError, OSError):
        return False, None
    return True, signal.SIG_DFL if previous is None else previous


def _terminal(stream: Any) -> bool:
    """True when the stream is a terminal."""
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError, ValueError):
        return False


# ---------------------------------------------------------------------------
# the assembled dataset of part 1
# ---------------------------------------------------------------------------


def _count_value(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _dta_shape(path: Path) -> tuple[int | None, int | None]:
    """The rows and the columns from the header of a .dta file. It reads
    the header only (pyreadstat metadataonly), never a data value.
    (None, None) when the header cannot be read.

    A label with a cut UTF-8 byte (Stata cuts a long label at a byte
    limit) stops the UTF-8 read of the metadata. The second read uses
    latin1, which decodes every byte, and keeps only the two counts."""
    try:
        import pyreadstat  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - the counts are left out
        return None, None
    for options in ({}, {"encoding": "latin1"}):
        try:
            _, meta = pyreadstat.read_dta(str(path), metadataonly=True,
                                          **options)
        except Exception:  # noqa: BLE001 - try the next read
            continue
        return (_count_value(getattr(meta, "number_rows", None)),
                _count_value(getattr(meta, "number_columns", None)))
    return None, None


def _names(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return " ".join(str(part) for part in value if str(part))
    return str(value or "").strip()


def _day(value: Any) -> str | None:
    text = str(value or "").strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")) \
            .date().isoformat()
    except ValueError:
        held = re.match(r"\d{4}-\d{2}-\d{2}", text)
        return held.group(0) if held else None


def _master_level(plan: dict[str, Any]) -> str:
    level = str(plan.get("master_level") or "").strip()
    if level:
        return level
    master = str(plan.get("master") or "")
    for record in plan.get("keys") or []:
        if isinstance(record, dict) and record.get("dataset") == master:
            return str(record.get("level") or record.get("grain")
                       or "").strip()
    return ""


def _left_out(plan: dict[str, Any]) -> list[tuple[str, str]]:
    """The datasets that the plan left out (left_out and no_join), as
    (name, status words)."""
    held: list[tuple[str, str]] = []
    for field, default in (("left_out", ""), ("no_join", "no join")):
        for gone in plan.get(field) or []:
            if not isinstance(gone, dict) or not gone.get("dataset"):
                continue
            status = str(gone.get("status") or default)
            held.append((str(gone["dataset"]),
                         status.replace("_", " ").strip()))
    return held


def assembly_facts(survey: Path | str) -> dict[str, Any]:
    """The facts of the assembled dataset, from the records of prep only.

    ``state`` is "assembled", "none", "not_assembled" or "missing".
    "none" means no assembly plan. "not_assembled" means that the plan
    status is not "assembled". "missing" means that the plan says
    assembled, but the dataset file is missing. The other keys are the
    dataset ``path``, ``rows``, ``columns`` and ``level``. They are also
    the ``steps`` as (word, dataset, detail), ``left_out`` as (dataset,
    status words) and the ``day`` of the assembly. The counts come from
    the Stata result that the plan records, and from the .dta header
    only when the plan lacks them. No data value is read.
    """
    import prep_paths  # noqa: PLC0415

    prep = prep_paths.prep_folder(survey)
    path = prep.joinpath(*progress.ASSEMBLED_PATH)
    facts: dict[str, Any] = {"state": "none", "path": path, "rows": None,
                             "columns": None, "level": "", "steps": [],
                             "left_out": [], "day": None}
    plan = progress.read_json(prep / progress.ASSEMBLY_PLAN_NAME)
    # CHANGED (2026-10-30, assembled.dta only): the file decides. When
    # assembled.dta is in its place, the state is "assembled", also with no
    # plan or a plan that is not assembled, so the yes saves the file and
    # the run starts. The counts then come from the .dta header. Owner,
    # 2026-10-30: "The harmonization should only check assembled.dta".
    present = path.is_file()
    if plan is None and not present:
        return facts
    facts["left_out"] = _left_out(plan or {})
    if plan is None or plan.get("status") != "assembled":
        if not present:
            facts["state"] = "not_assembled"
            return facts
        facts["state"] = "assembled"
        facts["rows"], facts["columns"] = _dta_shape(path)
        facts["level"] = _master_level(plan or {})
        return facts
    if not present:
        facts["state"] = "missing"
        return facts
    facts["state"] = "assembled"
    stata = plan.get("stata") if isinstance(plan.get("stata"), dict) else {}
    final = ((stata.get("final_run") or {}).get("final") or {}) \
        if isinstance(stata.get("final_run"), dict) else {}
    if isinstance(final, dict):
        facts["rows"] = _count_value(final.get("rows"))
        facts["columns"] = _count_value(final.get("columns"))
    if facts["rows"] is None or facts["columns"] is None:
        rows, columns = _dta_shape(path)
        if facts["rows"] is None:
            facts["rows"] = rows
        if facts["columns"] is None:
            facts["columns"] = columns
    facts["level"] = _master_level(plan)
    steps: list[tuple[str, str, str]] = []
    if plan.get("master"):
        steps.append(("master", str(plan["master"]), ""))
    for step in plan.get("steps") or []:
        if not isinstance(step, dict) or not step.get("input"):
            continue
        operation = str(step.get("operation") or "").strip()
        word = _STEP_WORDS.get(operation, operation or "step")
        key = _names(step.get("key"))
        expected = str(step.get("expected") or "").strip()
        if operation == "append":
            detail = f"key {key}" if key else ""
        else:
            cardinality = expected if _CARDINALITY.fullmatch(expected) \
                else ""
            detail = " ".join(part for part in (
                cardinality, f"on {key}" if key else "") if part)
        steps.append((word, str(step["input"]), detail))
    facts["steps"] = steps
    facts["day"] = _day(plan.get("assembled_at_utc"))
    return facts


# CHANGED (2026-10-27, check audit): the words of the readiness flags on the
# page (PlanPage.readiness). The gates write each reason as a flag into the
# readiness record, and prep and the run go on. Owner, 2026-10-26: "checks
# flag, never block".
READINESS_RULE = "readiness flags"
READINESS_FROM = ("From the readiness record of {when}. The run goes on with "
                  "these flags.")
READINESS_FROM_NO_DAY = ("From the readiness record. The run goes on with these "
                         "flags.")
READINESS_UNREAD = ("The readiness record cannot be read, so this page shows no "
                    "readiness flag. Run harmonization-readiness again to write it.")
STOP_WORDS = "a stop of harmonization-prep: "
READINESS_FILE = "readiness_assessment.json"
# The value of readiness_record for a record that cannot be read.
READINESS_UNREADABLE: dict[str, Any] = {}


def readiness_record(survey: Path | str) -> dict[str, Any] | None:
    """The readiness record of the survey with its "flags" and "unresolved"
    as lists of plain strings, READINESS_UNREADABLE for a file that cannot
    be read, or None when the survey has no record (Added 2026-10-27, check
    audit). It reads one file and writes nothing."""
    try:
        import prep_paths  # noqa: PLC0415 - Codes/readiness

        path = prep_paths.readiness_metadata(survey) / READINESS_FILE
    except Exception:  # noqa: BLE001 - no Work folder means no record
        return None
    if not path.is_file():
        return None
    try:
        import json  # noqa: PLC0415

        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return READINESS_UNREADABLE
    if not isinstance(record, dict):
        return READINESS_UNREADABLE

    def texts(value: Any) -> list[str]:
        return [" ".join(str(item).split()) for item in value
                if isinstance(item, str) and item.strip()] \
            if isinstance(value, list) else []

    when = record.get("assessed_on")
    return {"flags": texts(record.get("flags")),
            "unresolved": texts(record.get("unresolved")),
            "assessed_on": " ".join(str(when).split()) if isinstance(when, str) else None}


def _wrapped(text: str, width: int) -> list[str]:
    """The text in lines of at most ``width`` columns, at words. No word is
    cut, so a long name or path stays whole (Added 2026-10-27, from the
    comparison to the run)."""
    return textwrap.wrap(str(text), max(width, 10), break_long_words=False,
                         break_on_hyphens=False) or [""]


def _and_list(names: list[str]) -> str:
    """"a", "a and b" or "a, b and c"."""
    names = [str(name) for name in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# ---------------------------------------------------------------------------
# the page
# ---------------------------------------------------------------------------


class PlanPage:
    """The plan page of one survey (pilot.plan at c104cea, the fresh
    form, with the assembled dataset section above the prompt)."""

    def __init__(self, screen: Screen, tasks: PlanTasks,
                 survey_name: str, *, proposal_only: bool = False,
                 confirmation_only: bool = False,
                 section: str | None = None,
                 whole_run: bool = False,
                 doc_map: Any = None) -> None:
        self.screen = screen
        self.tasks = tasks
        # CHANGED (2026-10-17, doc map before the find): the doc map step of
        # the command (doc_map_step.Step), or None. With a step, the page
        # names the maps that the run makes before its first find.
        self.doc_map = doc_map
        self.survey_name = survey_name
        self.proposal_only = proposal_only
        self.confirmation_only = confirmation_only
        # CHANGED (2026-09-30, B1 run loop): the page of the whole run.
        self.whole_run = bool(whole_run)
        # CHANGED (2026-09-30, GEO section run): a page for one section run
        # (--section GEO). Without a section the page does not change.
        self.section = section.upper() if section else None
        self.section_variables: tuple[str, ...] = ()
        if self.section:
            import schema_catalog  # noqa: PLC0415

            # CHANGED (2026-09-30, B1 run loop): an agent of the agent
            # table gives its variables in card order.
            self.section_variables = tuple(
                schema_catalog.agent_variables(self.section)
                if self.section in (*schema_catalog.AGENT_CODES, "TIER1")
                else schema_catalog.section_variables(self.section))
        # The facts of the assembled dataset that the page showed
        # (assembly_facts). A yes saves this dataset.
        self.facts: dict[str, Any] | None = None
        # CHANGED (2026-10-01, B4a item 1): the saved run of the page of the
        # whole run (resume_scan.ResumeScan), or None.
        self.scan: Any = None

    def show(self) -> None:
        s = self.screen
        s.box(f"GLD HARMONIZATION · {self.survey_name} · plan")
        # CHANGED (2026-10-05, option B): LS gets the section page, and a
        # page with no section that starts a run is the page of the whole
        # run (the_run). The labor-status page (pilot) is gone.
        if self.the_run():
            self.run_pilot()
        elif self.section:
            self.section_pilot()
        else:
            self.fresh()
        # CHANGED (2026-10-01, B4a item 6): the page of a run and the page
        # of an agent list the questionnaires that each find attaches. The
        # labor-status page with no section and the fresh page do not
        # change. (CHANGED 2026-10-05, option B: the labor-status page is
        # gone; the_run covers the page with no section that starts a run.)
        # CHANGED (2026-10-20, one doc map row): the page reads the doc map
        # lines before the documents block, so the block knows the files
        # that the doc map step names (step.named), and shows them after it.
        if self.the_run() or self.section:
            mapped = self.doc_map_page()
            self.questionnaires()
            self.doc_map_lines(mapped)
        self.assembled()
        # CHANGED (2026-10-27, check audit): the flags of the readiness record
        # show before the one yes, on the page of a run and of an agent.
        if self.the_run() or self.section:
            self.readiness()

    def the_run(self) -> bool:
        """True for the page of the whole run: ``whole_run``, or a page with
        no section that starts a run (``proposal_only``). Added (2026-10-05,
        option B); the second case showed the labor-status page."""
        return self.whole_run or (self.proposal_only and not self.section)

    def resuming(self) -> bool:
        """Whether a saved attempt exists for this survey.

        For a section run: whether a saved attempt of one of its variables
        exists. For the whole run: whether a saved attempt of one of the
        variables of the 10 agents exists. CHANGED (2026-10-05, option B):
        the page of the whole run includes a page with no section that
        starts a run (the_run); it asked for a saved lstatus attempt."""
        try:
            import plan_choices  # noqa: PLC0415

            folder = Path(plan_choices.plan_file(self.tasks.survey)).parent
        except Exception:  # noqa: BLE001 - no Work folder means a first run
            return False
        if self.the_run():
            import schema_catalog  # noqa: PLC0415

            return any((folder / "variables" / name / "current.json").is_file()
                       for agent in schema_catalog.AGENTS
                       for name in agent.variables)
        if self.section:
            return any((folder / "variables" / name / "current.json").is_file()
                       for name in self.section_variables)
        return False

    def run_pilot(self) -> None:
        """The scope and consent screen of the whole harmonization run.

        Added (2026-09-30, B1 run loop). The owner approved this layout in
        the B1 spec (R8, "sure"). The agent counts come from the agent table,
        and the maximum comes from the session ceilings. A resumed run prints
        one line. The page imports no model module: session_limits holds the
        ceilings.

        CHANGED (2026-10-01, B4a item 1): a resumed run shows the saved run
        (saved_run) in place of the one line."""
        import schema_catalog  # noqa: PLC0415
        import session_limits  # noqa: PLC0415

        s = self.screen
        if not self.confirmation_only and self.resuming():
            self.saved_run()
            self.export_plan()
            return
        s.rule("planned harmonization run" if self.confirmation_only
               else "what this run does")
        if self.confirmation_only:
            s.dim(PLAN_ONLY_LINE)
        agents = schema_catalog.AGENTS
        width = 33
        self.row(1, "use approved assembly", s.c("dim", "free"), width=width)
        self.row(2, "build the payload of each agent",
                 s.c("dim", "free, one Python profile pass each"), width=width)
        self.row(3, f"run {len(agents)} agents in order", s.c("y", "billable"),
                 width=width)
        # CHANGED (2026-10-01, B2 new constructions): an agent with variables
        # that code builds names both parts, for example "SUR 6 by model and
        # 8 by code" (B2 plan, section 3.1). The counts come from the marks
        # of the agent table.
        # CHANGED (2026-10-01, B2 new constructions, stage 3): the versions
        # that code sets (CODE_DERIVED) count "by code" too, for example
        # "industry 3 by model and 1 by code" (B2 plan, section 4.4).
        # CHANGED (2026-10-04, build D2a): hsize, which code counts
        # (CODE_COUNTED), counts "by code" too: "DEM 5 by model and 1 by code".
        def agent_count(agent) -> str:
            by_code = sum(name in schema_catalog.CODE_BUILT
                          or name in schema_catalog.CODE_DERIVED
                          or name in schema_catalog.CODE_COUNTED
                          for name in agent.variables)
            if not by_code:
                return f"{agent.page_name} {len(agent.variables)}"
            return (f"{agent.page_name} {len(agent.variables) - by_code} by model "
                    f"and {by_code} by code")

        # The counts fold between agents, so a part such as "labor status 3"
        # is never cut.
        parts = [agent_count(agent) for agent in agents]
        parts[-1] += " variables"
        counts: list[str] = []
        for part in parts:
            if counts and len(counts[-1]) + 1 + len(part) + 1 <= 60:
                counts[-1] += " " + part + ","
            else:
                counts.append(part + ",")
        counts[-1] = counts[-1][:-1]
        # CHANGED (2026-10-28, second look): row 3 names the draft results,
        # the user lens and the second look after each fill, and the
        # maximum holds them (session_limits.max_requests). It said "each
        # agent: one questionnaire read and one fill; at most 300 requests
        # in all for harmonization sessions". Owner, 2026-10-28: "Yes, good
        # Lets try to do everything".
        limits = [text.format(lens=session_limits.LENS_REQUESTS,
                              stalls=MAX_NO_PROGRESS,
                              count=session_limits.max_requests(agents))
                  for text in LOOK_ROWS]
        # CHANGED (2026-10-26, cards at the end): one dim line says that the
        # agents run with no stop, and row 5 says that the cards come at the
        # end. Row 5 was "show one card per variable". Owner, 2026-10-26:
        # "all the variable cards would just happen in the end".
        for piece in [*counts, *(line for text in limits for line in textwrap.wrap(text, 60)),
                      *textwrap.wrap(NO_STOP_ROW, 60)]:
            s.dim(piece, 7)
        self.row(4, "calculate and check", s.c("dim", "free, local Python"),
                 width=width)
        self.row(5, "show all cards at the end", s.c("dim", "free"), width=width)
        # CHANGED (2026-10-01, B2 new constructions): the B2 waiting line is
        # gone. One dim line names the automatic variables, which code computes
        # after their parent (B2 plan, section 3.4).
        automatic = sum(len(names) for names in schema_catalog.AUTOMATIC_AFTER.values())
        s.dim(f"{progress.count(automatic, 'automatic variable')}, by code after "
              "their parent")
        # CHANGED (2026-10-04, build D2a): the waiting list is empty now, so
        # the line shows only when a list holds a variable. It showed
        # "waiting for build D: 4 variables". Owner, 2026-10-04: "1 2 6 7".
        waiting = "; ".join(f"waiting for build {build}: "
                            f"{progress.count(len(names), 'variable')}"
                            for build, names in schema_catalog.WAITING.items()
                            if names)
        if waiting:
            s.dim(waiting)
        # CHANGED (2026-10-27, from the comparison to the run): the reuse
        # plan of harmonize-compare, when the survey has one.
        self.reuse_block()
        if self.confirmation_only:
            self.failed_finds()
        else:
            self.export_plan()

    def export_plan(self) -> None:
        """Disclose finalization and its separate repair budget before yes."""
        self.screen.blank()
        for paragraph in EXPORT_PLAN:
            for line in textwrap.wrap(paragraph, LINE_LIMIT - 2):
                self.screen.dim(line)

    def failed_finds(self, scan: Any = None, *, line: str = PLAN_ONLY_RETRY) -> None:
        """The failed finds of --plan-only (Added 2026-10-03, retry
        question): the lead line and one line per agent of
        resume_scan.failed_finds, the lines of the retry question of the
        run, then one dim line. Plan-only mode asks nothing. Any error of
        the scan shows nothing.

        CHANGED (2026-10-27, from the comparison to the run): the dim line
        says that the finds run again with no question. The page of a saved
        run shows the same lines with RESUME_RETRY (``line``), with its own
        ``scan``."""
        import resume_scan  # noqa: PLC0415

        try:
            scan = scan if scan is not None else resume_scan.scan(self.tasks.survey)
            failed = resume_scan.failed_finds(self.tasks.survey, scan)
        except Exception:  # noqa: BLE001 - the page shows no list
            return
        if not failed:
            return
        s = self.screen
        s.blank()
        s.mark("flag", resume_scan.retry_lead(failed), whole=True)
        for item in failed:
            s.line(item.line, 4)
        s.dim(line)

    # -- the reuse plan (Added 2026-10-27, from the comparison to the run) --

    def reuse_block(self) -> None:
        """The reuse plan of harmonize-compare on the page of the whole run:
        one bullet for each group of reuse_cards.GROUPS that holds a
        variable, the names of the code copies (wrapped, never cut), the
        requests that the plan expects with the ceiling, and the questions
        that can still come after the yes (ASKS LATER). A survey with no
        plan file shows nothing. A plan that the run cannot use shows one
        flag line with the reason. The block reads files only and imports
        no model module (reuse_cards.summary)."""
        import reuse_cards  # noqa: PLC0415

        try:
            summary, problem = reuse_cards.summary(self.tasks.survey)
        except Exception:  # noqa: BLE001 - the page shows no block
            return
        s = self.screen
        if summary is None:
            if problem:
                s.blank()
                s.mark("flag", REUSE_NOT_USED.format(why=problem), whole=True)
            return
        day = _day(summary.made)
        reference = summary.reference or "the reference survey"
        s.rule(REUSE_RULE_DAY.format(reference=reference, day=day) if day
               else REUSE_RULE.format(reference=reference))
        groups = [(name, names) for name, names in summary.groups.items() if names]
        width = max(len(f"{name} {len(names)}") for name, names in groups) + 3 \
            if groups else 0
        items: list[list[str]] = []
        for name, names in groups:
            words = REUSE_WORDS[name].format(
                names=_and_list(names))
            subs = [", ".join(names) + "."] if name == reuse_cards.CODE_COPIES else []
            items.append(self._bullet(f"{name} {len(names)}", words, width, subs=subs))
        self._items(items)
        s.blank()
        label = max(len(REQUESTS_LABEL), len(ASKS_LABEL)) + 2
        text = (REQUESTS_TEXT if summary.expected else REQUESTS_NONE).format(
            expected=summary.expected, ceiling=summary.ceiling)
        self._labelled(REQUESTS_LABEL, [text], label, bullets=False)
        if self.confirmation_only:
            return
        s.blank()
        self._labelled(ASKS_LABEL, self.asks_later(), label, bullets=True)

    def asks_later(self) -> list[str]:
        """The questions that can still come after the yes of the page, in
        the order of the run: the sign-in (when this launch did not answer
        it), the questionnaire question, the benchmark fetch and the export
        question of Doc/Technical. Then the line of the retry, which asks
        nothing. Each check reads files and the environment only."""
        import os  # noqa: PLC0415

        survey = self.tasks.survey
        held: list[str] = []
        try:
            import gld_settings  # noqa: PLC0415 - Codes/readiness, no model module

            # The rule of gateway_sign_in.model_route and chosen, with no
            # import of wb_auth: a team name, and no answer of this launch
            # in GLD_GATEWAY_SIGN_IN.
            team = gld_settings.get("WB_TEAM_NAME") or gld_settings.get("MAI_TEAM_NAME")
            chosen = os.environ.get("GLD_GATEWAY_SIGN_IN", "").strip().casefold()
            if team and chosen not in ("app", "desktop"):
                held.append(ASK_SIGN_IN)
        except Exception:  # noqa: BLE001 - no line for the sign-in
            pass
        try:
            import questionnaire_set  # noqa: PLC0415
            import run_start  # noqa: PLC0415 - it imports this module

            found = questionnaire_set.read_set(survey)
            # CHANGED (2026-10-27, check audit): a set that an earlier yes
            # holds asks nothing (run_start.confirmed_day).
            if found.count >= 2 and run_start.confirmed_day(survey, found) is None:
                held.append(ASK_QUESTIONNAIRES.format(count=found.count))
        except Exception:  # noqa: BLE001 - no line for the questionnaires
            pass
        try:
            import benchmark_tools  # noqa: PLC0415

            if benchmark_tools.needs_fetch(survey):
                held.append(ASK_FETCH)
        except Exception:  # noqa: BLE001 - no line for the fetch
            pass
        try:
            import document_access  # noqa: PLC0415

            if document_access.technical_count(survey):
                held.append(ASK_EXPORTS)
        except Exception:  # noqa: BLE001 - no line for the exports
            pass
        return (held or [ASK_NONE]) + [ASK_RETRY]

    def _bullet(self, head: str, text: str, width: int, *,
                subs: list[str] | tuple[str, ...] = ()) -> list[str]:
        """The lines of one point: the blue bullet, the head in its column,
        then the text. A wrapped line starts under the first letter of the
        text. Each of ``subs`` is a point under the point, with the dim
        dash. No word is cut."""
        s = self.screen
        bullet, dash = s.marks["bullet"], s.marks["sub"]
        lead = len(bullet) + 1 + width
        room = max(20, LINE_LIMIT - 2 - lead)
        pieces = _wrapped(text, room)
        lines = [s.c("c", bullet) + " " + f"{head:<{width}}" + pieces[0]]
        lines += [" " * lead + piece for piece in pieces[1:]]
        for sub in subs:
            parts = _wrapped(sub, room - len(dash) - 1)
            lines.append(" " * lead + s.c("dim", dash) + " " + parts[0])
            lines += [" " * (lead + len(dash) + 1) + part for part in parts[1:]]
        return lines

    def _labelled(self, label: str, texts: list[str], width: int, *,
                  bullets: bool) -> None:
        """A label in blue, then its texts in one column. With ``bullets``
        each text is a point with the blue bullet. A wrapped line starts
        under the first letter of its text, and one blank line goes between
        two points when one of them takes more than one line."""
        s = self.screen
        bullet = s.marks["bullet"]
        lead = width + (len(bullet) + 1 if bullets else 0)
        room = max(20, LINE_LIMIT - 2 - lead)
        items: list[list[str]] = []
        for text in texts:
            pieces = _wrapped(text, room)
            head = (s.c("c", bullet) + " ") if bullets else ""
            items.append([head + pieces[0]] + [" " * lead + piece for piece in pieces[1:]])
        if not items:
            return
        items[0][0] = s.c("c", f"{label:<{width}}") + items[0][0]
        for item in items[1:]:
            item[0] = " " * width + item[0]
        self._items(items)

    def _items(self, items: list[list[str]]) -> None:
        """The items of one list, each as its lines. One blank line goes
        between two items when one of the two takes more than one line."""
        previous: list[str] | None = None
        for item in items:
            if previous is not None and (len(previous) > 1 or len(item) > 1):
                self.screen.blank()
            for line in item:
                self.screen.line(line)
            previous = item

    def saved_run(self) -> None:
        """The saved run of the whole run: what the run reuses for free,
        per agent.

        Added (2026-10-01, B4a item 1). Owner, 2026-10-01: "The idea is
        that after harmonization, there should be a check if previous runs
        have been done to see where it is left off". One row per agent with
        a saved payload: its decided cards and ", a saved find", or
        "nothing: <cause>" when its saved payload no longer loads. One dim
        line names the agents with no saved work. The scan imports no model
        module. Any error of the scan gives the old line (decision D19).

        CHANGED (2026-10-01, B4b simulation fix F3): the page ends with the
        maximum of the requests that this run can still make
        (session_limits.requests_left). With no scan, the maximum of a first
        run holds, because the run then builds every agent again.

        CHANGED (2026-10-02, the fresh run): one dim line after the maximum
        names the answer "start fresh" (FRESH_HINT). The prompt keeps its
        words.

        CHANGED (2026-10-17, later list): an agent whose saved work changed
        shows the decided cards that a yes keeps (KEPT_ROW), because a yes
        at the resume question keeps them (resume_change). It said
        "nothing: <cause>". The maximum counts those cards as decided."""
        import resume_scan  # noqa: PLC0415
        import schema_catalog  # noqa: PLC0415
        import session_limits  # noqa: PLC0415

        s = self.screen
        try:
            scan = resume_scan.scan(self.tasks.survey)
        except Exception:  # noqa: BLE001 - the old line, decision D19
            self.scan = None
            s.rule("harmonization run")
            s.line(SAVED_RUN_LINE)
            s.dim(REQUESTS_LEFT.format(
                count=session_limits.max_requests(schema_catalog.AGENTS)))
            return
        self.scan = scan
        s.rule(SAVED_RUN_RULE)
        saved = [agent for agent in scan.agents if agent.saved]
        if saved:
            s.line(REUSE_LEAD)
        for agent in saved:
            stale = agent.first_stale()
            if stale is not None and agent.wholly_stale:
                row = KEPT_ROW.format(code=f"{agent.code:<5}", cards=progress.count(
                    agent.stale_decided, "decided card"), cause=stale.text)
                for piece in textwrap.wrap(row, LINE_LIMIT - 4,
                                           subsequent_indent="      "):
                    s.line(piece, 4)
                continue
            row = f"{agent.code:<5} {progress.count(len(agent.decided), 'decided card')}"
            if agent.saved_find:
                row += ", a saved find"
            if stale is not None:
                # Only a part of the agent's saved work loads (LS with a
                # stale LAB payload): the rest is named with its cause.
                names = ", ".join(agent.stale_variables)
                row += f"; nothing for {names}: {stale.text}"
            for piece in textwrap.wrap(row, LINE_LIMIT - 4,
                                       subsequent_indent="      "):
                s.line(piece, 4)
        missing = [agent.code for agent in scan.agents if not agent.saved]
        if missing:
            names = (missing[0] if len(missing) == 1
                     else ", ".join(missing[:-1]) + " and " + missing[-1])
            for piece in textwrap.wrap(NO_SAVED_WORK.format(names=names),
                                       LINE_LIMIT - 2):
                s.dim(piece)
        if scan.all_decided:
            s.line(ALL_DECIDED)
        # CHANGED (2026-10-27, from the comparison to the run): the failed
        # finds that run again after yes, because no retry question comes.
        self.failed_finds(scan, line=RESUME_RETRY)
        # CHANGED (2026-10-26, cards at the end): an open card whose fill is
        # saved (resume_scan.filled) counts as a decided card here, so a
        # resume after the fills of the whole run counts no fill for it.
        left = session_limits.requests_left(
            schema_catalog.AGENTS,
            {agent.code: (*agent.decided, *getattr(agent, "filled", ()),
                          *self._kept_cards(scan, agent))
             for agent in scan.agents},
            {agent.code for agent in scan.agents if agent.saved_find})
        s.dim(REQUESTS_LEFT.format(count=left) if left else NO_REQUEST_LEFT)
        # CHANGED (2026-10-02, the fresh run): one dim line names the third
        # answer of the prompt below (harmonize.run reads it).
        s.dim(FRESH_HINT)

    def _left_off(self) -> str | None:
        """The variable where the run left off: resume_change.left_off when
        an agent is stale, else scan.left_off. An error gives
        scan.left_off (Added 2026-10-17, later list)."""
        scan = self.scan
        try:
            if not scan.stale_agents():
                return scan.left_off
            import resume_change  # noqa: PLC0415

            return resume_change.left_off(Path(self.tasks.survey).resolve(), scan)
        except Exception:  # noqa: BLE001 - the scan's own answer
            return getattr(scan, "left_off", None)

    def _kept_cards(self, scan: Any, agent: Any) -> tuple[str, ...]:
        """The variables of a stale agent that are decided under its saved
        payload of before: a yes at the resume question keeps these cards
        (resume_change). () for an agent that is not stale, or when the
        check cannot read them (Added 2026-10-17, later list)."""
        if not agent.stale:
            return ()
        try:
            import resume_change  # noqa: PLC0415
            import resume_scan  # noqa: PLC0415

            names = resume_scan._agent(agent.code).variables
            survey = Path(self.tasks.survey).resolve()
            return tuple(name for name in names if name not in agent.decided
                         and resume_change._decided_under(survey, agent, name))
        except Exception:  # noqa: BLE001 - no count changes the page
            return ()

    def section_pilot(self) -> None:
        """The scope and consent screen of one section run (GEO).

        CHANGED (2026-09-30, GEO section run): the rows name the two billable
        sessions and their request limits. A resumed run prints one line."""
        s = self.screen
        name = self.section
        import run_selection
        import schema_catalog

        if name == "TIER1":
            s.rule("tier 1")
            s.line(f"One agent for {len(schema_catalog.TIER1_PRIORITY)} priority variables "
                   f"and {len(schema_catalog.TIER1_SUPPORT)} supporting fields.")
            # CHANGED (2026-10-21, tier 1 in one run): one find and two fills,
            # one after the other with no stop (schema_catalog.TIER1_FILLS).
            # The line said "One shared find and one shared fill". Owner,
            # 2026-10-20: "i dont want to approv elstatus, i want it in one
            # run.. all of them".
            s.line("One shared find, then two fills in one run with no stop; "
                   "each session may use several requests.")
            # CHANGED (2026-10-20, find limit): the find counts
            # find_requests(name), 200 for tier 1. It counted
            # MAX_READ_REQUESTS (10). Owner, 2026-10-20: "20* and tier 1 200".
            # CHANGED (2026-10-21, tier 1 in one run): the two fills count
            # 20 each, so the three sessions have 200 + 20 + 20 = 240. The
            # line said "At most 220 requests for these two harmonization
            # sessions".
            # CHANGED (2026-10-28, second look): and after each fill a user
            # lens of 2 requests and one second look of 20, so the count is
            # 200 + 2 x (20 + 2 + 20) = 284 (session_limits.max_requests).
            # The line said "At most 240 requests for these three
            # harmonization sessions."
            fills = len(schema_catalog.TIER1_FILLS)
            limit = session_limits.max_requests([schema_catalog.TIER1_AGENT])
            count = str(FILL_COUNT.get(fills, fills)).lower()
            s.dim(f"At most {limit} requests for these harmonization sessions: one "
                  f"find, {count} fills, and a user lens and a second look after "
                  "each fill.")
            s.dim("Fill 1 ends with lstatus and icls_v.")
            s.dim("Fill 2 is a new session for the variables that need lstatus, "
                  "with the drafts of fill 1.")
            s.dim("Priority variables: " + ", ".join(schema_catalog.TIER1_PRIORITY) + ".")
            s.dim("Supporting fields: " + ", ".join(schema_catalog.TIER1_SUPPORT) + ".")
            s.dim("weight_q applies only when the survey needs it. Current approvals "
                  "and a saved shared find are reused.")
            s.dim("Drafts may refer to other variables in this batch. A dependent "
                  "result runs only after its prerequisites are approved.")
            s.dim("The existing automatic derivatives follow their reviewed parents.")
        elif name in schema_catalog.AGENT_CODES:
            prerequisites = run_selection.prerequisite_names(name)
            if prerequisites:
                s.rule("required variables")
                s.line("First harmonize any missing prerequisites: "
                       + ", ".join(prerequisites) + ".")
                s.dim("Current approvals are reused. Missing prerequisites use "
                      "their agents' billable find/fill sessions and normal review cards.")
        if not self.confirmation_only and self.resuming():
            s.rule(name)
            s.line(f"A saved {name} attempt exists. yes resumes it. A model "
                   "request starts only when a variable needs one.")
            return
        # CHANGED (2026-10-01, B4b item 26): the two limits read their
        # constants. Owner, 2026-10-01: "I think request calls limits are
        # problematic, we should limit it all to 10."
        # CHANGED (2026-10-01, B4b item 13): [s] on a card opens a
        # conversation with the agent. Owner, 2026-10-01: "lets just do A...
        # then that convesatoin agent can also revise the proposal".
        # CHANGED (2026-10-27, check audit): with --plan-only the section
        # page has the rule and the line of the plan-only page of the run.
        s.rule("planned harmonization run" if self.confirmation_only
               else "what this run does")
        if self.confirmation_only:
            s.dim(PLAN_ONLY_LINE)
        self.row(1, "use approved assembly", s.c("dim", "free"))
        self.row(2, "build trusted payload", s.c("dim", "free, one Python profile pass"))
        self.row(3, f"find the {name} sources", s.c("y", "billable"))
        # CHANGED (2026-10-05, option B): the find of LS is its
        # questionnaire read, or a model find with no document.
        # CHANGED (2026-10-20, find limit): the find limit of the agent
        # (find_requests), 200 for tier 1 and 20 for the others.
        if name == "LS":
            s.dim(LS_FIND.format(limit=session_limits.find_requests(name)), 4)
        else:
            s.dim((FIND_LISTED if self.documents_listed() else FIND_ATTACHED)
                  .format(limit=session_limits.find_requests(name)), 4)
        self.row(4, f"fill the {name} variables", s.c("y", "billable"))
        # CHANGED (2026-10-08, JOB fill of 20): the fill limit of the agent,
        # 20 for JOB. Owner, 2026-10-08: "20 for JOB only".
        # CHANGED (2026-10-21, tier 1 in one run): tier 1 has two fill
        # sessions (schema_catalog.TIER1_FILLS). The tier 1 line said "One
        # session, at most 20 requests". Every other agent has one fill.
        fills = len(schema_catalog.TIER1_FILLS) if name == "TIER1" else 1
        limit = session_limits.fill_requests(name)
        sessions = (f"One session, at most {limit} requests" if fills == 1 else
                    f"{FILL_COUNT.get(fills, fills)} sessions, one after the "
                    f"other, at most {limit} requests each")
        s.dim(f"{sessions}. [s] on a card opens a conversation with the agent.", 4)
        # CHANGED (2026-10-06, Escape stops one variable): one more line
        # names the key that stops one variable of the fill. Owner,
        # 2026-10-06: "Yes, create a key to stop one variable".
        s.dim(FILL_ESCAPE, 4)
        # CHANGED (2026-10-28, second look): one more line names the user
        # lens and the second look after each fill, with their limits.
        for piece in textwrap.wrap(FILL_LOOK.format(
                lens=session_limits.LENS_REQUESTS,
                limit=session_limits.look_requests(name)), LINE_LIMIT - 6):
            s.dim(piece, 4)
        self.row(5, "calculate/check results", s.c("dim", "free, local Python"))
        self.row(6, "show one card per variable", s.c("dim", "free"))
        s.dim(f"{name} variables: " + ", ".join(self.section_variables) + ".")
        s.dim("Review follows dependency order. Approve or skip moves to the "
              "next variable; skipped prerequisites leave dependent cards waiting.")

    # CHANGED (2026-10-05, option B): pilot(), the labor-status page, is
    # gone. It named the lstatus session of the pilot loop ("propose
    # lstatus": one questionnaire read, then one model session and one
    # revision). --section LS shows the section page (section_pilot).

    # -- the pieces of a row -------------------------------------------

    def row(self, number: int, label: str, text: str, *,
            width: int = 28) -> None:
        """One numbered row. CHANGED (2026-09-30, B1 run loop): ``width``
        is the width of the label column (33 on the page of the run)."""
        s = self.screen
        s.line(f"{s.c('c', str(number))}  {label:<{width}}{text}")

    def detail(self, head: str, parts: list[str]) -> str:
        """The head word, then the dim facts: "billable · 23 pages"."""
        s = self.screen
        if s.styled:
            return head + " " + s.c("dim", "· " + " · ".join(parts))
        return head + ", " + ", ".join(parts)

    # -- what runs, in order -------------------------------------------

    def fresh(self) -> None:
        s = self.screen
        tasks = self.tasks
        sections = tasks.sections()
        found = tasks.questionnaires_found()
        s.rule("what runs, in order")
        done = s.c("g", s.marks["done"] + " done") if s.styled \
            else "done"
        bill = s.c("y", "billable")
        self.row(1, "prepare the data", done if tasks.prep_done
                 else s.c("dim", "free, with billable steps that ask "
                                 "their own yes"))
        waits = s.c("dim", "waits for a questionnaire")
        # No source list is read in this milestone, so the source search
        # of each section waits.
        if not found:
            self.row(2, "find the sources", waits)
        else:
            self.row(2, "find the sources", self.detail(bill, [
                progress.count(len(sections), "section"),
                "one model session each"]))
        variables = sum(len(sp.targets) for sp in sections)
        label = ("code " + progress.count(len(sections), "section")
                 if sections else "code the sections")
        if not found:
            self.row(3, label, waits)
        else:
            # The row stays within 99 columns. "A second after a failure"
            # prints on the dim line under the section names.
            self.row(3, label, self.detail(bill, [
                progress.count(variables, "variable"),
                "one model session each"]))
        row: list[str] = []
        for sp in sections:
            row.append(f"{sp.name} {len(sp.targets)}")
            if len(row) == 4:
                s.line(" · ".join(row) if s.styled else ", ".join(row), 9)
                row = []
        if row:
            s.line(" · ".join(row) if s.styled else ", ".join(row), 9)
        if found and sections:
            s.dim("A variable that fails gets a second session.", 9)
        s.dim("In each section, the run codes each variable and checks "
              "the numbers in Stata.")
        s.dim("Then you review the cards.")
        s.blank()
        s.line(f"The run has {progress.count(tasks.total(), 'task')}. "
               "The percentage counts the finished tasks.")
        words = {"data preparation": ("data preparation",
                                      "data preparations"),
                 "benchmark fetch": ("benchmark fetch",
                                     "benchmark fetches"),
                 "source search": ("source search", "source searches"),
                 "variable": ("variable", "variables"),
                 "Stata check": ("Stata check", "Stata checks")}
        parts = [progress.count(n, *words[kind]) for kind, n in
                 tasks.breakdown().items()]
        # One dim span per line: a painted separator inside it would
        # reset the color.
        glue = " · " if s.styled else ", "
        s.dim(glue.join(parts[:4]))
        if parts[4:]:
            s.dim(glue.join(parts[4:]))

    # -- the questionnaires (B4a item 6) --------------------------------

    def _document_view(self, held: Any) -> Any:
        """The attach rule of document_access on the questionnaire set, or
        None when GLD_ATTACH_MAX_PAGES is bad (the start check stops the
        run)."""
        import document_access  # noqa: PLC0415

        try:
            return document_access.plan_view(self.tasks.survey, held)
        except ValueError:
            return None

    def documents_listed(self) -> bool:
        """True when a questionnaire PDF of the survey is not attached."""
        import questionnaire_set  # noqa: PLC0415

        view = self._document_view(questionnaire_set.read_set(self.tasks.survey))
        return bool(view is not None and view.listed)

    def questionnaires(self) -> None:
        """The files that each find attaches, one row per file, one dim
        line per copy that is attached once, and the flag line.

        Added (2026-10-01, B4a item 6). The block reads the file names,
        the sizes and the page counts only. With two or more files, the
        flag line says that a separate question follows the yes
        (run_start.py). The plan-only page says the count only, because
        no question follows.

        CHANGED (2026-10-02, document access): a survey whose questionnaire
        PDFs are all attached keeps these words, with one more row for
        Doc/Technical when it has files. A survey with a PDF that is not
        attached gets the words of QUESTIONNAIRE_RULE_LISTED. The block
        does not run the data guard; the run names each file that it
        leaves out."""
        import document_access  # noqa: PLC0415
        import questionnaire_set  # noqa: PLC0415

        s = self.screen
        held = questionnaire_set.read_set(self.tasks.survey)
        # CHANGED (2026-10-27, check audit): a bad GLD_ATTACH_MAX_PAGES gives
        # one flag line, and the page uses the default. It gave a fail line,
        # and the start check stopped the run. Owner, 2026-10-26: "Stop being
        # so anal".
        attach = session_limits.attach_flag()
        if attach is not None:
            s.blank()
            s.mark_wrapped("flag", attach)
        view = self._document_view(held)
        if view is None:
            view = document_access.PlanView(technical=document_access.technical_count(
                self.tasks.survey))
        listed = view.listed
        technical = (progress.count(view.technical, "file")
                     if view.technical else None)
        if not held.files:
            s.rule(QUESTIONNAIRE_RULE_LISTED if technical else QUESTIONNAIRE_RULE)
            s.line(QUESTIONNAIRE_TECHNICAL_ONLY.format(files=technical)
                   if technical else QUESTIONNAIRE_NONE)
            self.codebooks()
            return
        question_reading = any(info.get("reading", {}).get("mode") in {"blocks", "attach"}
                               for info in view.readings.values())
        s.rule("questionnaires" if question_reading else
               QUESTIONNAIRE_RULE_LISTED if listed else QUESTIONNAIRE_RULE)
        # The second column starts after the longest name, at column 60 at
        # most. A longer name folds its detail onto the next line (fit).
        names = [item.name for item in held.files]
        if technical:
            names.append(TECHNICAL_ROW)
        width = min(max(len(name) for name in names) + 2, 60)
        rows: list[tuple[str, str]] = []
        named = self.named_maps()
        for item in held.files:
            info = view.readings.get(item.ref, {})
            reading = info.get("reading", {})
            if not item.pdf:
                detail = s.c("dim", QUESTIONNAIRE_OTHER)
            elif item.pages is None:
                detail = s.c("y", QUESTIONNAIRE_UNREADABLE)
            elif item.ref in view.same_as:
                detail = s.c("dim", "same as " + view.same_as[item.ref])
            elif info.get("by_blocks"):
                detail = f"{progress.count(item.pages, 'page')}   by question   {info['mapped']} mapped"
            elif reading.get("mode") == "blocks" and item.ref in view.attached \
                    and getattr(item, "sha256", None) in named:
                # CHANGED (2026-10-20, one doc map row): the doc map line
                # under the block says that the run maps this file first.
                detail = progress.count(item.pages, "page")
            elif reading.get("mode") == "blocks" and item.ref in view.attached:
                rows.append(("⚑ " + item.name, s.c("y", "dense, no map: every find reads the whole file")))
                rows.append((f'    map it: python Codes\\docmap\\docmap.py "{self.tasks.survey}" --map', ""))
                continue
            elif reading.get("mode") == "attach" and item.ref in view.attached:
                detail = f"{progress.count(item.pages, 'page')}   whole"
            elif listed and item.ref not in view.attached:
                detail = QUESTIONNAIRE_LISTED.format(
                    pages=progress.count(item.pages, "page"))
            else:
                detail = progress.count(item.pages, "page")
            rows.append((item.name, detail))
        for name, detail in rows:
            self._document_row(name, detail, width)
        for copy in held.duplicates:
            s.dim((COPY_LINE_LISTED if listed else COPY_LINE).format(
                name=copy.name, kept=copy.kept_name, how=copy.how))
        if technical:
            self._document_row(TECHNICAL_ROW, s.c("dim", TECHNICAL_DETAIL.format(
                files=technical)), width)
        if held.count < 2:
            return
        words = {"count": held.count,
                 "pages": progress.count(held.pages, "page")}
        if self.confirmation_only:
            s.line((QUESTIONNAIRE_FLAG_LISTED_PLAN_ONLY if listed
                    else QUESTIONNAIRE_FLAG_PLAN_ONLY).format(**words))
            return
        # CHANGED (2026-10-27, check audit): a set that an earlier yes holds
        # gets no question after the yes of the page, and the line says so.
        import run_start  # noqa: PLC0415 - it imports this module

        day = run_start.confirmed_day(self.tasks.survey, held)
        text = (QUESTIONNAIRE_CONFIRMED.format(day=day, **words) if day is not None
                else (QUESTIONNAIRE_FLAG_LISTED if listed
                      else QUESTIONNAIRE_FLAG).format(**words))
        for piece in textwrap.wrap(text, LINE_LIMIT - 2):
            s.line(s.c("dim" if day is not None else "y", piece))

    def codebooks(self) -> None:
        """The codebooks of a survey with no questionnaire file: one row for
        each codebook that the agents read by variable, or the reason why a
        file is not read that way, and a dim line under a row that needs
        one (document_access.codebook_rows).

        Added (2026-10-17, codebook map). Owner, 2026-10-17: "Can you also
        add a doc map? So if there's no questionnaire, you can use create a
        doc map out of the codebook." A file that does not read is named,
        never left out. The block reads files and saved maps and writes no
        file."""
        import document_access  # noqa: PLC0415

        # CHANGED (2026-10-20, one doc map row): a file that the doc map
        # step names gets no 'no map' row.
        rows = document_access.codebook_rows(self.tasks.survey,
                                             named=self.named_maps())
        if not rows:
            return
        s = self.screen
        s.line(CODEBOOK_LEAD)
        width = min(max(len(row.name) for row in rows) + 2, 60)
        for row in rows:
            # A row whose name starts with the flag is yellow (_document_row).
            self._document_row(row.name, row.detail, width)
            for note in row.notes:
                # A path in the note stays whole.
                for piece in textwrap.wrap(note, LINE_LIMIT - 6, break_long_words=False,
                                           break_on_hyphens=False) or [note]:
                    s.dim(piece, 6)

    def doc_map_lines(self, lines: list[tuple[str, bool]] | None = None) -> None:
        """The lines of the doc map under the documents block: the paid map
        that the run makes before its first find, with its most calls, and
        the free map of a codebook (doc_map_step.page_lines). The numbers
        typed after the yes cover the paid map. The page reads the plan with no file
        written, and the plan-only page shows the same lines.

        Added (2026-10-17, doc map before the find). Owner, 2026-10-17: "ok
        so before the fill agent starts, it should check if there is a doc
        map and if not it runs". A page with no step shows nothing more.

        CHANGED (2026-10-20, one doc map row): ``lines`` are the lines that
        doc_map_page read before the documents block. None reads them
        here.

        CHANGED (2026-11-16, the numbered list of the doc map). Owner,
        2026-11-16: "i want to select from the list of proposed codebooks
        and questionnaire what to create a doc map out of, so like i say 1
        2... etc". The yes of the page no longer covers the paid map. The
        paid line says that the person chooses the documents after the yes,
        and the numbered table of the documents (step.offers) follows it.
        The table rows are not folded, so their columns stay aligned."""
        step = getattr(self, "doc_map", None)
        if step is None:
            return
        if lines is None:
            lines = self.doc_map_page()
        s = self.screen
        for text, paid in lines:
            for piece in textwrap.wrap(text, LINE_LIMIT - 2) or [text]:
                s.line(s.c("y", piece) if paid else piece)
            if paid and getattr(step, "offers", None):
                import docmap_view  # noqa: PLC0415

                table = docmap_view.offer_table(step.offers)
                s.dim(table[0], 4)
                for row in table[1:]:
                    s.line(row, 4)

    def doc_map_page(self) -> list[tuple[str, bool]]:
        """The doc map lines of the page (doc_map_step.page_lines), or []
        with no step. The call sets step.named, the sha256 of each file
        whose paid map the page names (Added 2026-10-20, one doc map
        row).

        CHANGED (2026-11-16, the numbered list of the doc map): the page
        asks for the numbered list (``choose``), so the run asks for the
        numbers after the yes of the page."""
        step = getattr(self, "doc_map", None)
        if step is None:
            return []
        import doc_map_step  # noqa: PLC0415

        return doc_map_step.page_lines(self.tasks.survey, step, choose=True)

    def named_maps(self) -> frozenset[str]:
        """The sha256 of each file whose paid map the doc map lines name.
        The documents block shows no 'no map' row and no 'map it' row for
        such a file, because the doc map line says that the run maps it
        first. Added (2026-10-20, one doc map row), ISSUES.md issue 12."""
        step = getattr(self, "doc_map", None)
        named = getattr(step, "named", None) if step is not None else None
        return frozenset(named or ())

    def _document_row(self, name: str, detail: str, width: int) -> None:
        """One row of the questionnaire block: the name, then the detail."""
        s = self.screen
        if len(name) + 2 <= width \
                and 2 + width + progress.visible_length(detail) <= LINE_LIMIT:
            text = f"{name:<{width}}{detail}"
            s.line(s.c("y", text) if name.startswith("⚑") else text)
            return
        for text in self.fit(name, detail):
            s.line(text)

    # -- the assembled dataset (the owner's addition of 2026-09-26) -----

    def fit(self, head: str, detail: str) -> list[str]:
        """One step line within LINE_LIMIT columns: the head, then the
        detail after a separator. A detail that does not fit goes on
        the next lines, under the dataset name."""
        s = self.screen
        whole = head + (s.sep + detail if detail else "")
        if not detail or 2 + progress.visible_length(whole) <= LINE_LIMIT:
            return [whole]
        return [head] + [" " * 10 + part for part in textwrap.wrap(
            detail, LINE_LIMIT - 12)]

    def shape(self, facts: dict[str, Any]) -> None:
        """The line of the rows, the columns and the level, when any of
        them is known."""
        s = self.screen
        shape: list[str] = []
        if facts["rows"] is not None:
            shape.append(progress.count(facts["rows"], "row"))
        if facts["columns"] is not None:
            shape.append(progress.count(facts["columns"], "column"))
        if facts["level"]:
            shape.append(f"one row per {facts['level']}")
        if shape:
            s.line(s.sep.join(shape))

    def assembled(self) -> None:
        s = self.screen
        facts = assembly_facts(self.tasks.survey)
        self.facts = facts
        s.rule(ASSEMBLED_RULE)
        state = facts["state"]
        if state != "assembled":
            s.line({"none": NO_ASSEMBLY, "not_assembled": NOT_ASSEMBLED,
                    "missing": DATASET_MISSING}[state])
        elif self.proposal_only and not self.confirmation_only \
                and self.resuming():
            # A resumed run shows the shape of the dataset only.
            self.shape(facts)
            return
        else:
            s.line(ASSEMBLED_LEAD)
            # The path stays whole on its own line, with the separators
            # of this machine. The labor-status page leaves it in the
            # saved plan.json.
            if not self.proposal_only:
                s.dim(durable(str(facts["path"])))
            self.shape(facts)
            for word, name, detail in facts["steps"]:
                for text in self.fit(f"{word:<10}{name}", detail):
                    s.line(text)
        for name, status in facts["left_out"]:
            for text in self.fit(f"{'left out':<10}{name}", status):
                s.line(text)
        if state == "assembled" and facts["day"]:
            s.dim(f"Prep assembled it on {facts['day']}.")

    # -- the readiness flags (Added 2026-10-27, check audit) -------------

    def readiness(self) -> None:
        """Each flag of the readiness record, one point each, before the one
        yes. The record is readiness_assessment.json in
        Work/harmonization-readiness/metadata (readiness_rule.write_record).
        The gates write each readiness reason there as a flag, and prep and
        the run go on, so the page shows what is still open. A stop of prep
        in the record shows as a point too, with the words STOP_WORDS. A
        survey with no record, or a record with no flag and no stop, shows
        nothing. A record that cannot be read shows one flag line. The block
        reads one file and writes none. Owner, 2026-10-26: "checks flag,
        never block"."""
        record = readiness_record(self.tasks.survey)
        if record is None:
            return
        s = self.screen
        if record is READINESS_UNREADABLE:
            s.blank()
            s.mark_wrapped("flag", READINESS_UNREAD)
            return
        points = [STOP_WORDS + text for text in record["unresolved"]] \
            + list(record["flags"])
        if not points:
            return
        s.rule(READINESS_RULE)
        when = record.get("assessed_on")
        for piece in _wrapped((READINESS_FROM if when else READINESS_FROM_NO_DAY)
                              .format(when=when), LINE_LIMIT - 2):
            s.dim(piece)
        s.blank()
        bullet = s.marks["bullet"]
        lead = len(bullet) + 1
        items: list[list[str]] = []
        for text in points:
            pieces = _wrapped(text, max(20, LINE_LIMIT - 2 - lead))
            items.append([s.c("c", bullet) + " " + s.c("y", pieces[0])]
                         + [" " * lead + s.c("y", piece) for piece in pieces[1:]])
        self._items(items)

    # -- the prompt ----------------------------------------------------

    def prompt(self) -> str:
        """The owner's prompt. It is the same in every state.

        CHANGED (2026-09-30, B1 run loop): the prompts of the whole run and
        of the labor-status agent."""
        if self.the_run():
            import schema_catalog  # noqa: PLC0415

            # CHANGED (2026-10-01, B4a item 1): with a saved run, the prompt
            # names the variable where the run left off. Owner, 2026-10-01:
            # "continue where you left off at [variable]".
            # CHANGED (2026-10-17, later list): the variable comes from
            # resume_change.left_off, which counts the decided cards that a
            # yes keeps for a changed agent, so the prompt names the same
            # variable as the resume question below it. scan.left_off
            # named the first variable of a changed agent.
            if not self.confirmation_only and self.scan is not None:
                variable = self._left_off()
                if variable is not None:
                    return RESUME_PROMPT.format(variable=variable,
                                                survey=self.survey_name)
                return REPLAY_PROMPT.format(survey=self.survey_name)
            if self.confirmation_only:
                return PLAN_ONLY_PROMPT.format(name=self.survey_name)
            return (f"Type yes to run the {len(schema_catalog.AGENTS)} agents "
                    "in order, start their billable sessions when needed, and "
                    f"show one card per variable for {self.survey_name}; any "
                    "other response spawns an agent. ")
        # CHANGED (2026-10-27, check audit): the page of one section with
        # --plan-only gets the plan-only prompt. Before, the command refused
        # the pair.
        if self.section and self.confirmation_only:
            return PLAN_ONLY_PROMPT.format(name=self.survey_name)
        # CHANGED (2026-10-05, option B): one LS payload, and the find of LS
        # is its questionnaire read. It said "the labor-status payloads" and
        # "fill and lstatus session".
        if self.section == "LS" and not self.confirmation_only:
            return ("Type yes to harmonize missing prerequisites, build the LS payload, start the billable "
                    "questionnaire read or find and the fill when needed, and "
                    f"show the labor-status cards for {self.survey_name}; any "
                    "other response spawns an agent. ")
        if self.section and not self.confirmation_only:
            if self.section == "TIER1":
                # CHANGED (2026-10-21, tier 1 in one run): "one shared find
                # and two fills". It said "one shared find and fill".
                return ("Type yes to run tier 1 with one shared find and two "
                        "fills when needed, then review each variable for "
                        f"{self.survey_name}; any other response spawns an agent. ")
            return (f"Type yes to build the {self.section} payload, start the "
                    "billable find and fill sessions for it and its missing "
                    "prerequisites when needed, and show the "
                    f"{self.section} cards for {self.survey_name}; any other "
                    "response spawns an agent. ")
        # CHANGED (2026-10-05, option B): the two prompts of the labor-status
        # page are gone; a page with no section that starts a run is the
        # page of the whole run (the_run).
        return PROMPT.format(name=self.survey_name)

"""The plan page of `harmonization "<folder>"` (harmonization-2, milestone 1).

The owner set the first milestone on 2026-09-26: the command shows the
plan page that the harmonization branch showed at c104cea, and it asks
for one typed yes. Nothing runs after the yes.

This module builds the page. It keeps the words, the layout, the colors
and the plain form of c104cea (pilot.py: plan, plan_fresh, plan_leaves
and plan_needs). The facts come from the disk in the same way:

* progress.Tasks (Codes/readiness) gives the data preparation, the
  questionnaires with their encode state, the doc-review filed list and
  the saved benchmark rates. An encoded questionnaire shows as done.
* The GLD Schema folder gives the sections and their variables: one
  section for each folder with a VAR page, and one variable for each
  VAR page. The section order is the order of the review loop at
  c104cea.

The owner changed four parts on 2026-09-26, and c104cea did not have
them:

* The section "the assembled dataset", directly above the prompt. It
  names the dataset of part 1 from the records of prep only, and it
  prints no data value.
* The prompt, in the owner's words: "Type yes to start <survey>, any
  other responses spawns an agent. " It is the same in every state.
* Two lines in "what needs you": any answer other than yes goes to an
  agent on the World Bank gateway (billable), and Ctrl-C stops.
* One line in "what leaves this machine": the typed answer and the
  facts on the page go to the model on the World Bank gateway.

The facts that c104cea read from removed code stay out: the source
lists of the section agent, the variable cards, the stale marks, the
resume plan, the reopened cards and the check of the saved dataset.
Each section therefore counts its source search, each variable and its
Stata check as open tasks.

The plan choices (plan_choices.py, <Work>/harmonization/plan.json) come
through the one reader, plan_choices.read. The plan agent writes them
when the owner asks. The page shows each choice in its place:

* A skipped questionnaire leaves the encode row and the task count,
  and a dim line under row 2 names it.
* A skipped section leaves rows 3 and 4 and the task count, and a dim
  line under the section list names it.
* The benchmark fetch off leaves the task count, and "what leaves this
  machine" says that nothing goes to WDI and ILOSTAT.
* A dataset that the owner chose replaces the dataset of prep in "the
  assembled dataset". The page says that the owner chose it, and that
  prep did not assemble it unless it is prep's own file.

Without plan.json the page is the page of c104cea, line for line.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import json
import os
import re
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

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import plan_choices  # noqa: E402

# The GLD Schema folder of the repository, relative to its root.
GLD_SCHEMA = Path("Environment Prepping") / "GLD Schema"
DEFAULT_SCHEMA = ROOT / GLD_SCHEMA

# The prompt, in the owner's own words (2026-09-26). It replaces the
# three prompts of c104cea: "Type yes to start <survey>: ", "Type yes to
# run part 1 only: " and the review-only prompt. Keep the wording.
PROMPT = "Type yes to start {name}, any other responses spawns an agent. "

TOKEN_SENTENCE = ("The token numbers are estimates. They show the size "
                  "of the work.")
SESSION_SENTENCE = ("A model session has no time limit. It ends when "
                    "the model submits or the session fails.")

# The lines about the plan agent (the owner's addition of 2026-09-26).
# "(billable)" prints in the yellow billable style.
AGENT_HEAD = ("Any answer other than yes goes to an agent on the World "
              "Bank gateway")
AGENT_TAIL = "The agent answers and can change the plan. Ctrl-C stops."
ANSWER_LEAVES = ("Your typed answer and the facts on this page go to the "
                 "model on the World Bank gateway.")

# The encoder's token estimate (question_index.py). Both numbers are
# scale numbers, and the plan says so.
_PAGE_TOKENS = 3000
_CALL_TOKENS = 3000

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
DATASET_MISSING = ("The assembled dataset file is missing, so part 1 "
                   "prepares the data first.")
# The words for a dataset that the owner chose (the plan agent).
CHOSEN_LEAD = "The harmonization uses this dataset. You chose it:"
CHOSEN_PREP_LEAD = ("The harmonization uses this assembled dataset. You "
                    "chose it:")
CHOSEN_MISSING = "The dataset that you chose is missing:"
CHOSEN_MISSING_ACTION = ("Ask the agent for another dataset, or for the "
                         "assembled dataset of prep.")
NOT_BY_PREP = "Prep did not assemble this dataset."
NOT_FINISHED_BY_PREP = "Prep has not finished the records of this dataset."
# The line of "what leaves this machine" when the owner turned the
# benchmark fetch off.
FETCH_OFF = ("You turned the benchmark fetch off, so nothing goes to WDI "
             "and ILOSTAT.")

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

    progress.Tasks gives the data preparation, the questionnaire calls
    and the benchmark fetch. The GLD Schema folder gives one source
    search for each section, one task for each variable and one Stata
    check for each section, as at c104cea. The source lists and the
    cards of c104cea came from removed code, so these tasks are open.

    The plan choices come from plan_choices.read (``choices``). A
    skipped questionnaire, a skipped section and the benchmark fetch
    off leave the tasks. A damaged plan.json raises
    plan_choices.PlanFileError.
    """

    def __init__(self, survey: Path | str, gld_schema: Path | str) -> None:
        self.choices = plan_choices.read(survey)
        self.base = progress.Tasks(survey, skipped=())
        # The choice names questionnaire keys (plan_choices.
        # questionnaire_keys). progress.Tasks marks a skipped
        # questionnaire on its record, and its counts leave it out.
        skipped = set(self.choices.skipped_questionnaires)
        found = self.base.questionnaires(with_skipped=True)
        paths = [held.path for held in found]
        self.keys = dict(zip(paths, plan_choices.questionnaire_keys(
            survey, paths)))
        for held in found:
            held.skipped = self.keys[held.path] in skipped
        self.survey = self.base.survey
        self.work = self.base.work
        self.prep_done = self.base.prep_done
        self.filed_by_doc_review = self.base.filed_by_doc_review
        self.benchmarks_fetched = self.base.benchmarks_fetched
        self.benchmark_fetch = self.choices.benchmark_fetch
        self.all_sections = [
            Section(code=code, name=section_name(code),
                    targets=schema_variables(gld_schema, code))
            for code in section_codes(gld_schema)]
        skipped_sections = set(self.choices.skipped_sections)
        self._sections = [section for section in self.all_sections
                          if section.code not in skipped_sections]

    def questionnaires(self) -> list[progress.Questionnaire]:
        """The questionnaires that the run encodes (not skipped)."""
        return self.base.questionnaires()

    def all_questionnaires(self) -> list[progress.Questionnaire]:
        """Every questionnaire found, the skipped ones too."""
        return self.base.questionnaires(with_skipped=True)

    def questionnaire_key(self, questionnaire: progress.Questionnaire
                          ) -> str:
        """The key of one questionnaire in plan.json."""
        return self.keys[questionnaire.path]

    def sections(self) -> list[Section]:
        """The sections that the run codes (not skipped)."""
        return list(self._sections)

    def skipped_sections(self) -> list[Section]:
        return [section for section in self.all_sections
                if section not in self._sections]

    def items(self) -> list[tuple[str, str, bool]]:
        """Every task as (kind, name, done), in run order."""
        held = [item for item in self.base.items()
                if self.benchmark_fetch or item[0] != "benchmark fetch"]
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

    def billable_left(self) -> bool:
        """A billable task waits: a questionnaire to encode, or a section
        to search and code. Each section waits in this milestone."""
        return (any(not q.encoded for q in self.questionnaires())
                or bool(self._sections))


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

    def ask(self, prompt: str) -> str | None:
        """One typed line. None at the end of input."""
        shown = self.c("b", prompt) if self.styled else prompt
        self.asking = True
        try:
            answer = str(self._ask(shown) or "")
        except EOFError:
            answer = None
        self.asking = False
        return answer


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


def _and(names: list[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    names = [str(name) for name in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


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

    ``state`` is "assembled", "none" (no assembly plan), "not_assembled"
    (the plan status is not "assembled") or "missing" (the plan says
    assembled, but the dataset file is missing). The other keys: the
    dataset ``path``, ``rows``, ``columns``, ``level``, the ``steps`` as
    (word, dataset, detail), ``left_out`` as (dataset, status words) and
    the ``day`` of the assembly. The counts come from the Stata result
    that the plan records, and from the .dta header only when the plan
    lacks them. No data value is read.
    """
    import prep_paths  # noqa: PLC0415

    prep = prep_paths.prep_folder(survey)
    path = prep.joinpath(*progress.ASSEMBLED_PATH)
    facts: dict[str, Any] = {"state": "none", "path": path, "rows": None,
                             "columns": None, "level": "", "steps": [],
                             "left_out": [], "day": None}
    plan = progress.read_json(prep / progress.ASSEMBLY_PLAN_NAME)
    if plan is None:
        return facts
    facts["left_out"] = _left_out(plan)
    if plan.get("status") != "assembled":
        facts["state"] = "not_assembled"
        return facts
    if not path.is_file():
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


def _same_file(one: Path, two: Path) -> bool:
    try:
        return os.path.samefile(one, two)
    except OSError:
        return Path(one).resolve() == Path(two).resolve()


def dataset_facts(survey: Path | str,
                  choices: plan_choices.Choices) -> dict[str, Any]:
    """The facts of the dataset that the harmonization uses.

    Without a choice of the owner these are the facts of prep
    (assembly_facts), with ``chosen_by`` "prep". With a choice,
    ``chosen_by`` is "owner", and:

    * prep's own assembled dataset keeps the facts of prep;
    * another file gives the state "chosen", or "chosen_missing" when
      the file is gone, with the rows and the columns from its .dta
      header only. ``prep_file`` says that the path is prep's own
      assembled path, which prep has not finished.
    """
    facts = assembly_facts(survey)
    facts["chosen_by"] = "prep"
    facts["prep_file"] = False
    if choices.dataset is None:
        return facts
    chosen = plan_choices.dataset_path(survey, choices.dataset)
    prep_file = _same_file(chosen, facts["path"])
    if prep_file and facts["state"] == "assembled":
        facts["chosen_by"] = "owner"
        facts["prep_file"] = True
        return facts
    present = chosen.is_file()
    rows, columns = _dta_shape(chosen) if present else (None, None)
    return {"state": "chosen" if present else "chosen_missing",
            "path": chosen, "rows": rows, "columns": columns, "level": "",
            "steps": [], "left_out": [], "day": None, "chosen_by": "owner",
            "prep_file": prep_file}


def country_year(work: Path, survey_name: str) -> tuple[str | None,
                                                         str | None]:
    """The country and the year that the benchmark fetch sends: the
    saved survey context first, then the folder name."""
    context = Path(work) / "survey_context.json"
    try:
        held = json.loads(context.read_text(encoding="utf-8"))
        country = str(held.get("country") or "").strip() or None
        year = str(held.get("year") or "").strip() or None
        if country and year:
            return country, year
    except (OSError, ValueError, AttributeError):
        pass
    match = re.match(r"([A-Za-z]{3})_(\d{4})_", survey_name)
    if match:
        return match.group(1).upper(), match.group(2)
    return None, None


# ---------------------------------------------------------------------------
# the page
# ---------------------------------------------------------------------------


class PlanPage:
    """The plan page of one survey (pilot.plan at c104cea, the fresh
    form, with the assembled dataset section above the prompt)."""

    def __init__(self, screen: Screen, tasks: PlanTasks,
                 survey_name: str) -> None:
        self.screen = screen
        self.tasks = tasks
        self.survey_name = survey_name

    def show(self) -> None:
        s = self.screen
        s.box(f"GLD HARMONIZATION · {self.survey_name} · plan")
        self.fresh()
        # c104cea showed this section only with billable work left. The
        # typed answer goes to the model in every state, so the section
        # shows always; without billable work it keeps its other lines.
        self.leaves()
        self.needs()
        self.assembled()

    # -- the pieces of a row -------------------------------------------

    def row(self, number: int, label: str, text: str) -> None:
        s = self.screen
        s.line(f"{s.c('c', str(number))}  {label:<28}{text}")

    def detail(self, head: str, parts: list[str]) -> str:
        """The head word, then the dim facts: "billable · 23 pages"."""
        s = self.screen
        if s.styled:
            return head + " " + s.c("dim", "· " + " · ".join(parts))
        return head + ", " + ", ".join(parts)

    # -- what runs, in order -------------------------------------------

    def chosen_lines(self, text: str) -> None:
        """One dim note about a choice of the owner, under a row, within
        LINE_LIMIT columns."""
        for part in textwrap.wrap(text, LINE_LIMIT - 11):
            self.screen.dim(part, 9)

    def fresh(self) -> None:
        s = self.screen
        tasks = self.tasks
        sections = tasks.sections()
        docs = tasks.questionnaires()
        # The rows that wait for a questionnaire look at every
        # questionnaire found. A skipped one still exists.
        found = tasks.all_questionnaires()
        skipped_docs = [q.name for q in found if q.skipped]
        where = os.path.join("Doc", "Questionnaires")
        s.rule("what runs, in order")
        done = s.c("g", s.marks["done"] + " done") if s.styled \
            else "done"
        bill = s.c("y", "billable")
        self.row(1, "prepare the data", done if tasks.prep_done
                 else s.c("dim", "free, with billable steps that ask "
                                 "their own yes"))
        pending = [q for q in docs if not q.encoded]
        if not found:
            self.row(2, "encode the questionnaires",
                     s.c("y", s.marks["flag"] + " none found"))
            s.dim("doc-review filed none, and " + where + " holds no PDF.",
                  9)
        elif not docs:
            self.row(2, "encode the questionnaires",
                     s.c("dim", "you skipped each questionnaire"))
        elif not pending:
            self.row(2, "encode the questionnaires", done)
        else:
            label = "encode " + progress.count(len(pending),
                                               "questionnaire")
            pages = [len(q.unread_pages) if q.partial else q.pages
                     for q in pending]
            if all(pages):
                calls = sum(q.calls - q.calls_done for q in pending)
                tokens = calls * _CALL_TOKENS + sum(pages) * _PAGE_TOKENS
                text = self.detail(bill, [
                    progress.count(sum(pages), "page"),
                    progress.count(calls, "model call"),
                    f"about {tokens:,} tokens"])
            else:
                text = bill
            self.row(2, label, text)
            if not tasks.filed_by_doc_review:
                s.dim(f"doc-review filed none. The run uses the "
                      f"{progress.count(len(docs), 'PDF')} under "
                      f"{where}.", 9)
        if skipped_docs:
            self.chosen_lines(f"The run skips {_and(skipped_docs)}. You "
                              "chose it.")
        waits = s.c("dim", "waits for a questionnaire")
        none_left = s.c("dim", "you skipped each section")
        # No source list is read in this milestone, so the source search
        # of each section waits.
        if not found:
            self.row(3, "find the sources", waits)
        elif not sections:
            self.row(3, "find the sources", none_left)
        else:
            self.row(3, "find the sources", self.detail(bill, [
                progress.count(len(sections), "section"),
                "one model session each"]))
        variables = sum(len(sp.targets) for sp in sections)
        label = ("code " + progress.count(len(sections), "section")
                 if sections else "code the sections")
        if not found:
            self.row(4, label, waits)
        elif not sections:
            self.row(4, label, none_left)
        else:
            # The row stays within 99 columns: "a second after a failure"
            # prints on the dim line under the section names.
            self.row(4, label, self.detail(bill, [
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
        skipped = tasks.skipped_sections()
        if skipped:
            noun = "section" if len(skipped) == 1 else "sections"
            self.chosen_lines(f"The run skips the {noun} "
                              f"{_and([sp.name for sp in skipped])}. You "
                              "chose it.")
        s.dim("In each section, the run codes each variable and checks "
              "the numbers in Stata.")
        s.dim("Then you review the cards.")
        s.blank()
        s.line(f"The run has {progress.count(tasks.total(), 'task')}. "
               "The percentage counts the finished tasks.")
        words = {"data preparation": ("data preparation",
                                      "data preparations"),
                 "questionnaire call": ("questionnaire call",
                                        "questionnaire calls"),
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

    # -- what leaves this machine --------------------------------------

    def country_year(self) -> tuple[str | None, str | None]:
        """The country and the year that the benchmark fetch sends
        (the module function country_year)."""
        return country_year(self.tasks.work, self.survey_name)

    def leaves(self) -> None:
        s = self.screen
        s.rule("what leaves this machine")
        if self.tasks.billable_left():
            s.line("Variable names, labels, counts, question text and "
                   "questionnaire pages go")
            if self.tasks.prep_done:
                s.line("to the model on the World Bank gateway. The model "
                       "gets no data row.")
                s.line("The saved files hold no data value.")
            else:
                s.line("to the model on the World Bank gateway. The model "
                       "gets no data row, except")
                s.line("in two optional steps that ask their own yes: the "
                       "label proposals and the")
                s.line("prep agent. The saved files hold no data value.")
        if not self.tasks.benchmark_fetch:
            s.line(FETCH_OFF)
        elif not self.tasks.benchmarks_fetched:
            country, year = self.country_year()
            if country and year:
                s.line(f"The benchmark fetch sends the country code "
                       f"{country} and the year {year} to WDI")
                s.line("and ILOSTAT.")
            else:
                s.line("The benchmark fetch sends the country code and "
                       "the year of the survey to WDI")
                s.line("and ILOSTAT.")
        s.line(ANSWER_LEAVES)

    # -- what needs you ------------------------------------------------

    def needs(self) -> None:
        s = self.screen
        unencoded = any(not q.encoded for q in self.tasks.questionnaires())
        s.rule("what needs you")
        if unencoded:
            s.line("You answer yes or no for each questionnaire, and you "
                   "review each section.")
        else:
            s.line("You review each section.")
        s.line("The run stops after each section. Press Enter to go on, "
               "or type q to stop.")
        s.line(AGENT_HEAD + " " + s.c("y", "(billable)") + ".")
        s.line(AGENT_TAIL)
        if self.tasks.billable_left():
            s.dim(SESSION_SENTENCE)
        if unencoded:
            s.dim(TOKEN_SENTENCE)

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
        facts = dataset_facts(self.tasks.survey, self.tasks.choices)
        s.rule(ASSEMBLED_RULE)
        state = facts["state"]
        if state == "chosen_missing":
            s.line(CHOSEN_MISSING)
            s.dim(durable(str(facts["path"])))
            s.line(CHOSEN_MISSING_ACTION)
            return
        if state == "chosen":
            s.line(CHOSEN_LEAD)
            s.dim(durable(str(facts["path"])))
            self.shape(facts)
            s.line(NOT_FINISHED_BY_PREP if facts["prep_file"]
                   else NOT_BY_PREP)
            return
        if state != "assembled":
            s.line({"none": NO_ASSEMBLY, "not_assembled": NOT_ASSEMBLED,
                    "missing": DATASET_MISSING}[state])
        else:
            s.line(CHOSEN_PREP_LEAD if facts["chosen_by"] == "owner"
                   else ASSEMBLED_LEAD)
            # The path stays whole on its own line, with the separators
            # of this machine.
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

    # -- the prompt ----------------------------------------------------

    def prompt(self) -> str:
        """The owner's prompt. It is the same in every state."""
        return PROMPT.format(name=self.survey_name)

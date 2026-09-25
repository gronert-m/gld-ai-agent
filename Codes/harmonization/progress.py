"""The progress of one harmonization run: tasks, clock, tokens, live lines.

The pilot and each step it starts share this module, so every screen
counts the same tasks and prints the same run line.

The task model (the owner's ruling of 2026-09-25: the run percentage
counts the finished tasks over all tasks):

* 1 data preparation. It is done when the dataset classification
  classified the datasets and Stata saved the assembled dataset: the
  assembly plan says "assembled", and the assembled dataset exists.
  The sections need both (the mock, 4.3). A plan that Stata did not
  save leaves the task open.
* The questionnaire calls: one task per model call of the encoder,
  that is one call per 4 pages of each questionnaire. A questionnaire
  whose page count cannot be read counts as 1 task. A questionnaire
  that the person skips in this run leaves the total.
* 1 benchmark fetch. It is done when the saved benchmark rates exist.
* 1 source search per section. It is done when the source list of the
  section exists.
* 1 task per GLD variable. The source list names the variables of a
  section. Before the source list exists, the VAR pages of the GLD
  Schema folder name them. A variable is done when it has a current
  card. A variable whose session failed stays unfinished.
* 1 Stata check per section. It is done when the section has a card
  and every card of the section has a Stata result. A card has a Stata
  result when ``numbers.stata_agrees`` is true or false. The engine
  writes null into each new card, so null (or a missing key) means
  that Stata did not check the card yet.

``Tasks`` reads the disk when it is built and when ``refresh`` runs.
It keeps no other state. The skipped questionnaires are an explicit
argument, and the pilot passes them to each child in
GLD_SKIPPED_QUESTIONNAIRES.

The stale marks are an explicit argument too (GLD_STALE). Before the
plan, the pilot finds the saved results whose inputs changed: a source
list that is out of date, and a card whose questionnaire, source list,
raw data or crosswalk changed after the run coded it. The mark of a
source list is the sha256 of its file, and the mark of a card is the
fingerprint of its coding. While the file or the card on disk still
has its mark, the task is open again: a stale source list counts as no
source list, and a stale card counts as no card. A new search or a new
coding changes the file or the card, so the mark stops matching.

The token numbers come from the request log (request_log.py), which
holds value-free records with the input and output tokens of each
model request. The questionnaire encoder writes no request-log record,
and its receipts carry no usage, so its tokens are not in the run
total. A missing number is never invented: the helpers return None,
and the screens leave the number out.

The pilot sets these environment variables for each child:

* GLD_PILOT=1: the child runs inside the pilot (``quiet``). It prints
  no consent block and no developer echo, only its live lines and one
  result line.
* GLD_RUN_STARTED: the start of the run, ISO UTC (``run_started_utc``).
* GLD_SCHEMA_DIR: the GLD Schema folder of the run.
* GLD_SKIPPED_QUESTIONNAIRES: a JSON list of the questionnaire file
  names that the run skips.
* GLD_STALE: the stale marks, a JSON object {"sources": {code: mark},
  "cards": {variable: mark}}.
* GLD_TRY: the try of a variable session, 1 or 2.
* GLD_TRY_STARTED: the start of try 1 of a variable, ISO UTC. The
  pilot sets it before try 1 and keeps it for try 2, so the result
  line of the last try gives the time of the whole variable, with the
  load of the survey data in try 1.
* GLD_STOP_FILE: a file outside the survey folder for the stop reason
  of this child (``record_stop``). The pilot reads it after the child
  ends, prints the lines inside its stop block and removes the file.
* GLD_THEME (styled or plain) and GLD_GLYPHS (unicode, cp437 or
  plain): the theme decision of the pilot. GLD_PLAIN=1 comes with the
  plain form.

No model call and no network call happens here. The one file write is
``record_stop``: it writes the stop reason to the file that the pilot
names, outside the survey folder.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shlex
import shutil
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Iterable, Sequence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
ROOT = CODES.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import theme  # noqa: E402

ENV_PILOT = "GLD_PILOT"
ENV_RUN_STARTED = "GLD_RUN_STARTED"
ENV_SCHEMA = "GLD_SCHEMA_DIR"
ENV_SKIPPED = "GLD_SKIPPED_QUESTIONNAIRES"
ENV_STALE = "GLD_STALE"
ENV_TRY = "GLD_TRY"
ENV_TRY_STARTED = "GLD_TRY_STARTED"
ENV_STOP_FILE = "GLD_STOP_FILE"

# The mock's target for a live line, with its indent. Live line 1 keeps
# the full bar and the elapsed tokens (the owner's ruling of
# 2026-09-25), so it can be longer. Its budget is the window width
# minus 1 (``live_columns``), the width at which the pilot cuts a live
# line, because a wrapped line breaks the rewrite in the Windows
# console.
LIVE_WIDTH = 66
# The width of the bar. Live line 1 and the lines that stay on the
# screen use the same width.
BAR_WIDTH = 22
# The budget of ``run_line`` for live line 1: the window width minus 1,
# minus the indent of 2.
WINDOW = "window"

# The file names of the data preparation (harmonization-prep).
CLASSIFICATION_NAME = "dataset-classification.json"
ASSEMBLY_PLAN_NAME = "assembly-plan.json"
ASSEMBLED_PATH = ("assembly", "assembled.dta")

# The length of one stale mark, in hex characters. The marks travel in
# one environment variable, and Windows limits one variable to 32,767
# characters, so each mark is short. 16 hex characters are 64 bits.
MARK_LENGTH = 16

# The GLD Schema folder of the repository. The pilot can name another
# one, and it passes that folder to the children in GLD_SCHEMA_DIR.
DEFAULT_SCHEMA = ROOT / "Environment Prepping" / "GLD Schema"

# The schema section codes and the names a person reads.
SECTION_NAMES = {"SUR": "survey", "GEO": "geography",
                 "DEM": "demography", "EDU": "education",
                 "TRN": "training", "LAB": "labor", "MIG": "migration"}

# The four parts of a run, in order.
PARTS = ("prepare the data", "the questionnaires", "find the sources",
         "code the sections")

# The review states of a card that still waits for the person, as
# review.py defines them. A skipped card was seen once.
UNREVIEWED_STATES = frozenset({"pending", "pending_review"})

# The encoder sends this many pages in one model call
# (question_index.PAGES_PER_CALL). The encoder can make up to this
# many model calls for one planned call: 3 tries for a transport
# failure, each with one more answer when the first answer has the
# wrong form.
PAGES_PER_CALL = 4
CALL_TRIES_AT_MOST = 6

# This process's own start, for a step that a person starts by hand.
_PROCESS_STARTED = datetime.now(timezone.utc).replace(microsecond=0)


# ---------------------------------------------------------------------------
# the environment of a child
# ---------------------------------------------------------------------------


def quiet() -> bool:
    """True inside the pilot (GLD_PILOT=1).

    A quiet child prints no consent block and no developer echo. It
    prints its live lines and one result line. A step that a person
    runs by hand keeps its full consent screen and asks its own yes.
    """
    return os.environ.get(ENV_PILOT, "").strip() == "1"


def _parse_utc(text: Any) -> datetime | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def utc_text(moment: datetime) -> str:
    """One moment as the ISO UTC text of the request log."""
    return moment.astimezone(timezone.utc).replace(microsecond=0) \
        .isoformat(timespec="seconds")


def now_utc() -> str:
    """This moment, as the ISO UTC text of the request log."""
    return utc_text(datetime.now(timezone.utc))


def run_started_utc() -> str:
    """The start of the run, ISO UTC, to the second.

    The pilot sets GLD_RUN_STARTED in the environment of every child,
    so a child can compute the run numbers. A child that a person
    starts by hand uses its own start time.
    """
    held = _parse_utc(os.environ.get(ENV_RUN_STARTED))
    return utc_text(held or _PROCESS_STARTED)


def seconds_since(start_utc: str) -> float:
    """The seconds from ``start_utc`` to now, at least 0."""
    held = _parse_utc(start_utc)
    if held is None:
        return 0.0
    return max((datetime.now(timezone.utc) - held).total_seconds(), 0.0)


def skipped_questionnaires() -> tuple[str, ...]:
    """The questionnaire file names that the run skips, from the
    environment the pilot sets. Empty when the list is missing or
    cannot be read."""
    raw = os.environ.get(ENV_SKIPPED, "").strip()
    if not raw:
        return ()
    try:
        held = json.loads(raw)
    except ValueError:
        return ()
    if not isinstance(held, list):
        return ()
    return tuple(str(name) for name in held if str(name))


def schema_folder() -> Path:
    """The GLD Schema folder of the run: GLD_SCHEMA_DIR, or the
    repository's own."""
    raw = os.environ.get(ENV_SCHEMA, "").strip()
    return Path(raw) if raw else DEFAULT_SCHEMA


def _mark_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(mark) for key, mark in value.items()
            if str(key) and isinstance(mark, str) and mark}


def stale_marks() -> dict[str, dict[str, str]]:
    """The stale marks that the pilot set in GLD_STALE:
    {"sources": {code: mark}, "cards": {variable: mark}}. Empty maps
    when the variable is missing or cannot be read."""
    raw = os.environ.get(ENV_STALE, "").strip()
    held: Any = {}
    if raw:
        try:
            held = json.loads(raw)
        except ValueError:
            held = {}
    if not isinstance(held, dict):
        held = {}
    return {"sources": _mark_map(held.get("sources")),
            "cards": _mark_map(held.get("cards"))}


def file_mark(path: Path | str) -> str | None:
    """The stale mark of one file: the start of the sha256 of its
    bytes. None when the file cannot be read."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()[:MARK_LENGTH]


def card_mark(card: dict) -> str | None:
    """The stale mark of one card: the fingerprint of the card without
    the members that a review or a Stata check may change. A new
    coding changes it; an approval or a Stata result does not. None
    when the card cannot be fingerprinted."""
    import revisions  # noqa: PLC0415

    held = {key: value for key, value in card.items()
            if key not in revisions.MUTABLE_MEMBERS}
    numbers = held.get("numbers")
    if isinstance(numbers, dict):
        held["numbers"] = {key: value for key, value in numbers.items()
                           if key not in revisions.MUTABLE_NUMBERS}
    try:
        return revisions.fingerprint(held)[:MARK_LENGTH]
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# the words and the numbers
# ---------------------------------------------------------------------------


def count(n: int, noun: str, plural: str | None = None) -> str:
    """"1 model call", "2 model calls", with a thousands separator."""
    word = noun if n == 1 else (plural or noun + "s")
    return f"{n:,} {word}"


def run_clock(seconds: float) -> str:
    """The run clock: h:mm:ss, for example 0:24:10."""
    total = int(max(seconds, 0))
    return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"


def task_clock(seconds: float) -> str:
    """The time of one task: m:ss, or h:mm:ss from one hour on."""
    total = int(max(seconds, 0))
    if total >= 3600:
        return run_clock(total)
    return f"{total // 60}:{total % 60:02d}"


def duration_words(seconds: float) -> str:
    """A duration in words: "41 s", "34 min 10 s", "3 h 41 min"."""
    total = int(max(seconds, 0))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min {secs} s"
    return f"{secs} s"


def tokens_text(n: int | None) -> str | None:
    """"12,345 tokens", or None for a missing number."""
    if n is None:
        return None
    return count(int(n), "token")


def section_name(code: str) -> str:
    """The section name a person reads, for a schema section code."""
    return SECTION_NAMES.get(str(code).upper(), str(code))


def page_ranges(pages: Iterable[int]) -> str:
    """"1-8, 12" for the pages 1 to 8 and 12."""
    held = sorted({int(p) for p in pages})
    parts: list[str] = []
    start = prev = None
    for page in held:
        if start is None:
            start = prev = page
        elif page == prev + 1:
            prev = page
        else:
            parts.append(f"{start}-{prev}" if start != prev else f"{start}")
            start = prev = page
    if start is not None:
        parts.append(f"{start}-{prev}" if start != prev else f"{start}")
    return ", ".join(parts)


# The reasons that the code records, and the sentence a person reads
# (the mock, section 14.2). Each reason is the value-free form that
# request_log.value_free_reason keeps.
_REASONS = (
    ("the section agent stopped calling tools",
     "The model stopped working on the task. It made no tool call in "
     "two turns."),
    ("the agent stopped calling tools",
     "The model stopped working on the task. It made no tool call in "
     "two turns."),
    ("the agent repeated the same call three times",
     "The model repeated the same step three times."),
    ("the tool calls per turn budget",
     "The model made more tool calls in one turn than the limit allows."),
    ("the model's replies were cut off at the output limit three times",
     "The answers of the model were cut off at the output limit three "
     "times."),
    ("the model's tool calls had malformed arguments three times",
     "The tool calls of the model had broken arguments three times."),
    ("the gateway stopped the model's replies early three times",
     "The World Bank gateway stopped the answers of the model early "
     "three times."),
    ("the model's replies were cut off or had malformed tool calls",
     "The answers of the model were cut off or broken three times."),
    ("the model replied with text and no tool call twice",
     "The model answered with text and no tool call two times."),
    ("the gateway returned an empty reply twice",
     "The World Bank gateway returned an empty answer two times."),
    ("the model sent no tool call twice",
     "The model sent no tool call two times."),
    ("candidate run failed",
     "The source search stopped with an error."),
    ("the variable run could not finish",
     "The model session stopped with an error."),
    # The preflight of the source search fails for several inputs. Only
    # this cause gets the questionnaire sentence (the mock, 14.3); the
    # others are in the input table of child_screen.input_sentence.
    ("the candidates preflight failed: finish encoding the questionnaire",
     "A questionnaire is not encoded in full, or its PDF is missing."),
    ("the current candidates result is stale",
     "The source list is out of date after a code update. The next run "
     "searches again."),
)

_STATUS = re.compile(r"\(status (\d{3})\)")


def reason_sentence(reason: Any) -> str | None:
    """The sentence a person reads for one recorded reason, or None.

    The reason is the value-free text of a failed session (the request
    log, a failed card, a failed source search). A reason that the
    table does not know answers None, and the caller prints its own
    general sentence.
    """
    text = str(reason or "").strip()
    if not text:
        return None
    if text.startswith("the model call failed"):
        held = _STATUS.search(text)
        if held:
            return ("The connection to the model failed. The World Bank "
                    f"gateway answered {held.group(1)}.")
        return "The connection to the model failed."
    for head, sentence in _REASONS:
        if text.startswith(head):
            return sentence
    return None


# ---------------------------------------------------------------------------
# the section codes and the source lists
# ---------------------------------------------------------------------------


def section_codes(gld_schema: Path | str) -> list[str]:
    """The schema's section codes, in the review loop's section order.

    A section is a folder with at least one VAR page. The order comes
    from the review module's own ranking, so the pilot, the review and
    every screen walk the sections the same way.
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
    import harmonize  # noqa: PLC0415 - the loader of review.py

    review = harmonize._review_module()

    def rank(code: str):
        name = SECTION_NAMES.get(code.upper(), code.casefold())
        return review._section_rank(name)

    return sorted(codes, key=rank)


def schema_variables(gld_schema: Path | str, code: str) -> list[str]:
    """The GLD variables of one section, from its VAR page names."""
    folder = Path(gld_schema) / code
    try:
        return sorted(path.stem[len("VAR-"):]
                      for path in folder.glob("VAR-*.md"))
    except OSError:
        return []


def candidates_path(work: Path | str, code: str) -> Path:
    """The source list of one section, in Work/harmonization."""
    return Path(work) / f"candidates-{str(code).casefold()}.json"


def source_entries(path: Path | str) -> dict[str, Any] | None:
    """The entries of one source list, or None when the file is
    missing or cannot be read."""
    try:
        artifact = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entries = artifact.get("entries") if isinstance(artifact, dict) \
        else None
    return entries if isinstance(entries, dict) else None


def source_problem(path: Path | str) -> str | None:
    """Why a source list that exists cannot be read, or None when it
    is missing or readable. A run must stop on such a file: a new
    search would be billable, and the file may hold paid work."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return str(exc)
    entries = artifact.get("entries") if isinstance(artifact, dict) \
        else None
    if not isinstance(entries, dict):
        return "the file holds no entries"
    return None


def source_summary(path: Path | str) -> dict[str, int] | None:
    """The counts of one source list, or None when it cannot be read.

    ``total`` variables; ``in_data``: a ready source or components;
    ``not_in_data``: the search found nothing; ``unsure``: the model
    marked the entry unsure.
    """
    entries = source_entries(path)
    if entries is None:
        return None
    total = len(entries)
    missing = sum(1 for entry in entries.values()
                  if isinstance(entry, dict) and entry.get("not_found"))
    unsure = sum(1 for entry in entries.values()
                 if isinstance(entry, dict) and entry.get("sure") is False)
    return {"total": total, "in_data": total - missing,
            "not_in_data": missing, "unsure": unsure}


# ---------------------------------------------------------------------------
# the data preparation
# ---------------------------------------------------------------------------


def prep_folder(work: Path | str) -> Path:
    """Work/harmonization-prep, beside Work/harmonization (``work``)."""
    return Path(work).parent / "harmonization-prep"


def read_json(path: Path | str) -> dict[str, Any] | None:
    """One JSON object from the disk, or None when the file is
    missing, cannot be read or holds no object."""
    try:
        held = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return held if isinstance(held, dict) else None


def prep_done(work: Path | str) -> bool:
    """True when the sections can use the output of part 1: the
    dataset classification classified the datasets, the assembly plan
    says "assembled", and the assembled dataset exists.

    A classification that names no status comes from an older version
    and counts as classified. The fingerprints of the saved dataset are
    checked later, when a variable session reads it.
    """
    prep = prep_folder(work)
    classification = read_json(prep / CLASSIFICATION_NAME)
    if classification is None or classification.get("status") not in (
            None, "classified"):
        return False
    plan = read_json(prep / ASSEMBLY_PLAN_NAME)
    if plan is None or plan.get("status") != "assembled":
        return False
    return prep.joinpath(*ASSEMBLED_PATH).is_file()


# ---------------------------------------------------------------------------
# the stop reason of a child
# ---------------------------------------------------------------------------


def record_stop(lines: Iterable[Any]) -> bool:
    """Write the stop reason of this child for the pilot. True when
    the pilot asked for it (GLD_STOP_FILE) and the file was written.

    Each line is a sentence, or a (color, text) pair where the color
    is "dim" or "b". The pilot prints the lines as the first lines of
    its stop block, so a child inside the pilot does not print them
    itself. The sentences must be value-free: the words of the mock,
    an error code or a file name, never a data value. The file lives
    outside the survey folder, and the pilot removes it after it reads
    it. A problem here never stops the child.
    """
    target = os.environ.get(ENV_STOP_FILE, "").strip()
    if not target:
        return False
    held: list[Any] = []
    for line in lines:
        if isinstance(line, (tuple, list)) and len(line) == 2:
            held.append([str(line[0]), str(line[1])])
        elif line is not None:
            held.append(str(line))
    try:
        Path(target).write_text(json.dumps({"lines": held}),
                                encoding="utf-8")
    except OSError:
        return False
    return True


def read_stop(path: Path | str | None) -> list[Any] | None:
    """The stop reason that a child wrote with ``record_stop``: a list
    of sentences and (color, text) pairs, or None when the child wrote
    none."""
    if not path:
        return None
    held = read_json(path)
    lines = held.get("lines") if held else None
    if not isinstance(lines, list):
        return None
    out: list[Any] = []
    for line in lines:
        if (isinstance(line, list) and len(line) == 2
                and line[0] in ("dim", "b")):
            out.append((line[0], str(line[1])))
        elif isinstance(line, str) and line.strip():
            out.append(line)
    return out or None


# ---------------------------------------------------------------------------
# the tasks
# ---------------------------------------------------------------------------


def _card_state(card: dict) -> str:
    return str((card.get("review") or {}).get("state") or "pending")


_PAGE_COUNTS: dict[tuple[str, int, int], int | None] = {}


def pdf_pages(path: Path | str) -> int | None:
    """The page count of one PDF, or None when pypdf cannot read it.
    The answer is cached for the same file size and time."""
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _PAGE_COUNTS:
        try:
            from pypdf import PdfReader  # noqa: PLC0415

            _PAGE_COUNTS[key] = len(PdfReader(str(path)).pages)
        except Exception:  # noqa: BLE001 - an unreadable PDF has no count
            _PAGE_COUNTS[key] = None
    return _PAGE_COUNTS[key]


def calls_for(pages: int | None) -> int:
    """The planned model calls of one questionnaire: one call per 4
    pages, and 1 when the page count is unknown."""
    if not pages:
        return 1
    return math.ceil(pages / PAGES_PER_CALL)


@dataclass
class Questionnaire:
    """One questionnaire of the run, as the disk shows it."""

    name: str
    path: Path
    pages: int | None
    calls: int
    calls_done: int
    encoded: bool
    partial: bool
    unread_pages: list[int] = field(default_factory=list)
    questions: int | None = None
    unsure: int | None = None
    index_path: Path | None = None
    skipped: bool = False


@dataclass
class Section:
    """One GLD section of the run, as the disk shows it."""

    code: str
    name: str
    targets: list[str]
    has_sources: bool
    coded: list[str]
    approved: list[str]
    unstamped: list[str]
    waiting: list[str]
    skipped: list[str]
    agrees: list[str]
    differs: list[str]
    flagged: list[str]
    # The source list exists, but its stale mark still matches: the
    # run searches again.
    stale_source: bool = False
    # The variables whose saved card still carries its stale mark: the
    # run codes them again. They are not in ``coded``.
    redo: list[str] = field(default_factory=list)

    @property
    def uncoded(self) -> list[str]:
        held = set(self.coded)
        return [name for name in self.targets if name not in held]

    @property
    def stata_done(self) -> bool:
        return bool(self.coded) and not self.unstamped

    @property
    def has_work(self) -> bool:
        """The section still waits for the run: its source search, a
        variable with no card, a card with no Stata result, or a card
        that waits for the review."""
        return (not self.has_sources or bool(self.uncoded)
                or bool(self.unstamped) or bool(self.waiting)
                or bool(self.skipped))


class Tasks:
    """The tasks of one run, read from the disk.

    ``Tasks(survey, gld_schema=None, skipped=None, stale=None)`` reads
    the survey folder once. ``refresh()`` reads it again. ``skipped``
    names the questionnaires that the run skips; the default is the
    list in GLD_SKIPPED_QUESTIONNAIRES. ``stale`` holds the stale marks
    ({"sources": ..., "cards": ...}); the default is GLD_STALE. The
    schema default is GLD_SCHEMA_DIR, or the repository's own folder.

    ``total()``, ``done()``, ``percent()`` (floor) and ``approved()``
    answer from the last read. ``sections()`` and ``questionnaires()``
    give the detail that the screens print.
    """

    def __init__(self, survey: Path | str,
                 gld_schema: Path | str | None = None, *,
                 skipped: Iterable[str] | None = None,
                 stale: dict[str, dict[str, str]] | None = None) -> None:
        self.survey = Path(survey)
        self.schema = Path(gld_schema) if gld_schema else schema_folder()
        self.skipped = (tuple(skipped) if skipped is not None
                        else skipped_questionnaires())
        held = stale if stale is not None else stale_marks()
        self.stale = {"sources": _mark_map(held.get("sources")),
                      "cards": _mark_map(held.get("cards"))}
        self.refresh()

    # -- the read ------------------------------------------------------

    def refresh(self) -> "Tasks":
        """Read the survey folder again. Returns self."""
        import benchmarks  # noqa: PLC0415
        import harmonize  # noqa: PLC0415
        import question_index  # noqa: PLC0415
        import revisions  # noqa: PLC0415

        self.work = question_index.harmonization_folder(self.survey)
        self.cards_dir = self.work / "cards"
        self.prep_done = prep_done(self.work)

        documents, filed = harmonize._questionnaire_documents(self.survey)
        self.filed_by_doc_review = bool(filed)
        try:
            indexes = question_index.load_indexes(self.survey)
            files = question_index.index_files(self.survey)
        except Exception:  # noqa: BLE001 - no index is readable
            indexes, files = {}, {}
        self._questionnaires = [
            self._questionnaire(path, indexes, files, question_index)
            for path in documents]

        cache = self.work / benchmarks.CACHE_NAME
        self.benchmarks_fetched = (cache.is_file()
                                   or benchmarks.cache_path(
                                       self.survey).is_file())

        self.cards_problem: str | None = None
        cards: dict[str, dict] = {}
        if self.cards_dir.is_dir():
            try:
                cards = {str(card.get("variable")): card
                         for card in revisions.load_current(self.cards_dir)}
            except (OSError, ValueError) as exc:
                self.cards_problem = str(exc)
        self.cards = cards
        self._sections = [self._section(code, cards)
                          for code in section_codes(self.schema)]
        return self

    def _questionnaire(self, path: Path, indexes: dict, files: dict,
                       question_index) -> Questionnaire:
        slug = question_index.slugify(path.name)
        index = None
        index_path = None
        for key, held in indexes.items():
            if (Path(str(held.get("document") or "")).name == path.name
                    or key == slug):
                index, index_path = held, files.get(key)
                break
        skipped = path.name in self.skipped
        if index is not None:
            try:
                pages = int(index.get("pages") or 0) or None
            except (TypeError, ValueError):
                pages = None
            unread = [int(p) for p in index.get("unread_pages") or []
                      if str(p).isdigit()]
            calls = calls_for(pages)
            left = math.ceil(len(unread) / PAGES_PER_CALL) if unread else 0
            entries = index.get("entries")
            doubtful = index.get("doubtful")
            return Questionnaire(
                name=path.name, path=path, pages=pages, calls=calls,
                calls_done=max(calls - left, 0), encoded=not unread,
                partial=bool(unread), unread_pages=unread,
                questions=len(entries) if isinstance(entries, list)
                else None,
                unsure=int(doubtful) if isinstance(doubtful, int) else None,
                index_path=index_path, skipped=skipped)
        pages = pdf_pages(path)
        return Questionnaire(name=path.name, path=path, pages=pages,
                             calls=calls_for(pages), calls_done=0,
                             encoded=False, partial=False, skipped=skipped)

    def _stale_card(self, name: str, card: dict) -> bool:
        mark = self.stale["cards"].get(name)
        return mark is not None and card_mark(card) == mark

    def _section(self, code: str, cards: dict[str, dict]) -> Section:
        path = candidates_path(self.work, code)
        entries = source_entries(path)
        mark = self.stale["sources"].get(code)
        stale_source = (entries is not None and mark is not None
                        and file_mark(path) == mark)
        targets = (sorted(entries) if entries is not None
                   else schema_variables(self.schema, code))
        present = [name for name in targets if name in cards]
        redo = [name for name in present
                if self._stale_card(name, cards[name])]
        held = [name for name in present if name not in redo]
        states = {name: _card_state(cards[name]) for name in held}
        numbers = {name: (cards[name].get("numbers") or {})
                   for name in held}
        # The engine writes "stata_agrees": null into each new card.
        # Only the Stata check writes true or false. So null and a
        # missing key both mean that Stata did not check the card yet.
        stamp = {name: numbers[name].get("stata_agrees") for name in held}
        return Section(
            code=code, name=section_name(code), targets=targets,
            has_sources=entries is not None and not stale_source,
            coded=held,
            approved=[n for n in held if states[n] == "approved"],
            unstamped=[n for n in held if stamp[n] is None],
            waiting=[n for n in held if states[n] in UNREVIEWED_STATES],
            skipped=[n for n in held if states[n] == "skipped"],
            agrees=[n for n in held if stamp[n] is True],
            differs=[n for n in held if stamp[n] is False],
            flagged=[n for n in held
                     if (cards[n].get("checker") or {}).get("verdict")
                     == "flag"],
            stale_source=stale_source, redo=redo)

    # -- the detail ----------------------------------------------------

    def sections(self) -> list[Section]:
        return list(self._sections)

    def section(self, code: str) -> Section | None:
        for held in self._sections:
            if held.code == code:
                return held
        return None

    def questionnaires(self, *, with_skipped: bool = False
                       ) -> list[Questionnaire]:
        return [q for q in self._questionnaires
                if with_skipped or not q.skipped]

    def items(self) -> list[tuple[str, str, bool]]:
        """Every task as (kind, name, done), in run order."""
        held: list[tuple[str, str, bool]] = [
            ("data preparation", "", self.prep_done)]
        for q in self.questionnaires():
            for call in range(q.calls):
                held.append(("questionnaire call", f"{q.name} {call + 1}",
                             call < q.calls_done))
        held.append(("benchmark fetch", "", self.benchmarks_fetched))
        for section in self._sections:
            held.append(("source search", section.code,
                         section.has_sources))
        for section in self._sections:
            coded = set(section.coded)
            for name in section.targets:
                held.append(("variable", name, name in coded))
            held.append(("Stata check", section.code, section.stata_done))
        return held

    def breakdown(self) -> dict[str, int]:
        """The task count of each kind, in run order."""
        held: dict[str, int] = {}
        for kind, _, _ in self.items():
            held[kind] = held.get(kind, 0) + 1
        return held

    # -- the counts ----------------------------------------------------

    def total(self) -> int:
        return len(self.items())

    def done(self) -> int:
        return sum(1 for _, _, finished in self.items() if finished)

    def percent(self) -> int:
        total = self.total()
        return (100 * self.done()) // total if total else 0

    def approved(self) -> tuple[int, int]:
        """(approved variables, all GLD variables of the run)."""
        approved = sum(len(s.approved) for s in self._sections)
        return approved, sum(len(s.targets) for s in self._sections)

    def work_left(self) -> bool:
        """True while the run has something to do."""
        return (not self.prep_done
                or any(not q.encoded for q in self.questionnaires())
                or any(s.has_work for s in self._sections))


# ---------------------------------------------------------------------------
# the request log: the model calls and the tokens
# ---------------------------------------------------------------------------


def _log_folder(work: Path | str) -> Path:
    """The request-log folder. ``work`` is Work/harmonization (the
    parent of the cards folder); the Work folder also works."""
    work = Path(work)
    if (work / "request-log").is_dir():
        return work / "request-log"
    if (work / "harmonization" / "request-log").is_dir():
        return work / "harmonization" / "request-log"
    return work / "request-log"


def request_records(work: Path | str, since_utc: str, *,
                    until_utc: str | None = None,
                    step: str | None = None, section: str | None = None,
                    variable: str | None = None) -> list[dict[str, Any]]:
    """The request records at or after ``since_utc`` (and before
    ``until_utc``), oldest first. The session-end lines are left out.
    A filter keeps the records whose field equals its value."""
    since = _parse_utc(since_utc)
    until = _parse_utc(until_utc) if until_utc else None
    if since is None:
        return []
    folder = _log_folder(work)
    try:
        files = sorted(path for path in folder.glob("*.jsonl")
                       if path.is_file() and not path.is_symlink())
    except OSError:
        return []
    first_day = since.strftime("%Y-%m-%d")
    wanted = {"step": step, "section": section, "variable": variable}
    held: list[dict[str, Any]] = []
    for path in files:
        if path.stem < first_day:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for text in lines:
            try:
                record = json.loads(text)
            except ValueError:
                continue
            if not isinstance(record, dict) or record.get("event"):
                continue
            moment = _parse_utc(record.get("at"))
            if moment is None or moment < since:
                continue
            if until is not None and moment >= until:
                continue
            if any(value is not None and record.get(key) != value
                   for key, value in wanted.items()):
                continue
            held.append(record)
    return held


def _token_number(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def elapsed_tokens(work: Path | str, since_utc: str, **filters: Any
                   ) -> int | None:
    """The sum of the input and output tokens of the request-log
    records at or after ``since_utc``.

    None when no record exists, or when no record carries a token
    number. ``filters`` are the keywords of ``request_records``
    (until_utc, step, section, variable).
    """
    total = 0
    seen = False
    for record in request_records(work, since_utc, **filters):
        for key in ("input_tokens", "output_tokens"):
            number = _token_number(record.get(key))
            if number is not None:
                total += number
                seen = True
    return total if seen else None


def elapsed_calls(work: Path | str, since_utc: str, **filters: Any
                  ) -> int | None:
    """The model requests in the request log at or after
    ``since_utc``, or None when no record exists."""
    held = request_records(work, since_utc, **filters)
    return len(held) if held else None


# ---------------------------------------------------------------------------
# the bar and the run line
# ---------------------------------------------------------------------------


def bar(done: int, total: int, width: int = 22, *,
        plain: bool | None = None) -> str:
    """The block bar with floor filling, for example "[███░░░]".

    The plain form is "[###...]". ``plain`` None decides from the
    theme (GLD_GLYPHS, GLD_PLAIN, the terminal). The bar has no color;
    the caller paints it cyan.
    """
    if plain is None:
        plain = theme.glyph_set() == "plain"
    marks = theme.GLYPH_SETS["plain" if plain else "unicode"]
    width = max(int(width), 1)
    if total and total > 0:
        held = min(max(int(done), 0), int(total))
        filled = width * held // int(total)
    else:
        filled = 0
    return ("[" + marks["bar_full"] * filled
            + marks["bar_empty"] * (width - filled) + "]")


def live_columns() -> int:
    """The widest live line: the window width minus 1, at least 20.

    A wrapped line breaks the rewrite in the Windows console, so the
    live lines never reach the last column.
    """
    return max(shutil.get_terminal_size((100, 24)).columns - 1, 20)


def run_line(tasks: Tasks | None, *, where: str | None = None,
             started_utc: str | None = None,
             tokens: int | None = None, plain: bool | None = None,
             with_bar: bool = True,
             limit: int | str | None = WINDOW) -> str:
    """The run line: the bar, the run percentage, the position, the
    elapsed time and the elapsed tokens.

    ``where`` replaces the task count, for example "survey 20 of 23".
    ``started_utc`` adds the run clock. ``tokens`` adds the token
    count; None leaves it out. The styled form paints the bar cyan and
    the separators dim; the plain form has no bar and uses commas.

    The bar is always BAR_WIDTH wide, so it keeps one width on live
    line 1 from the first draw to the last (the mock, screen 7).
    ``limit`` is the budget of the styled line without its indent. The
    default, WINDOW, is the window width minus 1, minus the indent of
    2 that the caller adds: the budget of live line 1. When the whole
    line does not fit the budget, the token count gives way and the
    bar stays. The token count is also on the run line of the section
    frame and on each result line, so the person still sees it. A
    longer line that remains is cut by the live block. ``limit`` None
    keeps every part, for a line that stays on the screen.
    """
    if plain is None:
        plain = theme.glyph_set() == "plain"
    parts: list[str] = []
    if tasks is not None:
        parts.append(f"run {tasks.percent()}%")
        parts.append(where or f"{tasks.done():,} of "
                     f"{count(tasks.total(), 'task')}")
    elif where:
        parts.append(where)
    if started_utc:
        parts.append(run_clock(seconds_since(started_utc)))
    shown = tokens_text(tokens)
    if plain:
        return ", ".join(parts + ([shown] if shown else []))
    sep = " " + theme.paint("dim", "·") + " "
    head = ""
    if with_bar and tasks is not None:
        head = theme.paint("c", bar(tasks.done(), tasks.total(),
                                    BAR_WIDTH, plain=False)) + "  "
    text = sep.join(parts + ([shown] if shown else []))
    if limit == WINDOW:
        limit = live_columns() - 2
    if (isinstance(limit, int) and shown
            and visible_length(head + text) > limit):
        text = sep.join(parts)
    return head + text


# ---------------------------------------------------------------------------
# the commands a person types
# ---------------------------------------------------------------------------


FRONT_DOOR = "harmonization"


def front_door(survey_argument: str, *extra: str) -> str:
    """The command a person types to go on: harmonization "<survey>"."""
    text = f'{FRONT_DOOR} "{survey_argument}"'
    return " ".join([text, *extra]) if extra else text


_BARE = re.compile(r"[A-Za-z0-9_.,:=+@%-]+")


def _on_windows() -> bool:
    return os.name == "nt"


def by_hand(command: str) -> str:
    """One printed command in the form that runs from any folder.

    The module path becomes absolute. On Windows the form is the
    PowerShell call operator with single quotes; elsewhere it is the
    shell form.
    """
    try:
        tokens = shlex.split(command)
    except ValueError:
        return command
    if (len(tokens) > 1 and tokens[1].endswith(".py")
            and not Path(tokens[1]).is_absolute()
            and not PureWindowsPath(tokens[1]).is_absolute()):
        tokens[1] = str(ROOT / tokens[1])
    if not _on_windows():
        return " ".join(shlex.quote(token) for token in tokens)
    parts = [token if _BARE.fullmatch(token)
             else "'" + token.replace("'", "''") + "'"
             for token in tokens]
    return "& " + " ".join(parts)


# ---------------------------------------------------------------------------
# the live lines
# ---------------------------------------------------------------------------


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def visible_length(text: str) -> int:
    """The length of the text without its ANSI codes."""
    return len(_ANSI.sub("", text))


def cut(text: str, width: int) -> str:
    """The text cut to ``width`` visible characters. The ANSI codes
    stay, and a cut text ends with a reset."""
    if width <= 0:
        return ""
    if visible_length(text) <= width:
        return text
    out: list[str] = []
    shown = 0
    position = 0
    while position < len(text) and shown < width:
        held = _ANSI.match(text, position)
        if held:
            out.append(held.group(0))
            position = held.end()
            continue
        out.append(text[position])
        shown += 1
        position += 1
    return "".join(out) + "\x1b[0m"


class LiveBlock:
    """One to two live lines at the bottom of the screen.

    On a VT terminal ``update(i, text)`` rewrites line ``i`` in place
    (carriage return, cursor up, clear), and ``finish(result_text)``
    removes the live lines and prints the result line. Each live line
    is cut to the window width minus 1, because a wrapped line breaks
    the rewrite in the Windows console.

    The plain form (a pipe, a log, GLD_PLAIN, a console without VT)
    prints nothing on ``update``. ``note(text)`` prints one permanent
    line above the live lines in both forms, and ``finish`` prints the
    result line. So a log gets one line per event and no redraws.

    ``start(stream, tick=..., interval=1.0)`` can run a clock: every
    interval, ``tick()`` returns one text (or None) per line, and the
    block draws them. The block is also a context manager that
    finishes with no result line.

    After a Ctrl-C the live lines stay on the screen (the mock, screen
    15): ``finish`` on the interrupt path ends the line and clears
    nothing. The terminal prints "^C" where the cursor is, at the end
    of the last live line, and the stop block follows one blank line
    below. A Ctrl-C can also make the terminal drop the output that it
    did not show yet, so the cursor is not always where the last draw
    left it. The interrupt path therefore never moves the cursor up.
    ``finish`` finds the interrupt path by itself when it runs while a
    KeyboardInterrupt is handled, and ``finish(interrupted=True)``
    names it.
    """

    def __init__(self, lines: int = 1, *, plain: bool | None = None,
                 width: int | None = None) -> None:
        self.lines = max(1, min(int(lines), 2))
        self._plain = plain
        self._width = width
        self._texts: list[str] = [""] * self.lines
        self._stream: Any = None
        self._vt = False
        self._drawn = False
        self._started = False
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def vt(self) -> bool:
        return self._vt

    def start(self, stream: Any = None, *,
              tick: Callable[[], Sequence[str | None] | None] | None = None,
              interval: float = 1.0) -> "LiveBlock":
        self._stream = stream if stream is not None else sys.stdout
        if self._plain is True:
            self._vt = False
        else:
            self._vt = theme.active(self._stream)
        self._started = True
        if tick is not None and self._vt:
            self._thread = threading.Thread(
                target=self._run_clock, args=(tick, interval), daemon=True)
            self._thread.start()
        return self

    def _run_clock(self, tick, interval: float) -> None:
        while not self._stop.wait(interval):
            try:
                texts = tick()
            except Exception:  # noqa: BLE001 - a clock never stops a run
                continue
            if not texts:
                continue
            with self._lock:
                for index, text in enumerate(list(texts)[:self.lines]):
                    if text is not None:
                        self._texts[index] = str(text)
                self._draw()

    def _columns(self) -> int:
        if self._width:
            return int(self._width)
        return live_columns()

    def _write(self, text: str) -> None:
        try:
            self._stream.write(text)
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def _clear(self, *, interrupted: bool = False) -> None:
        if not self._drawn:
            return
        if interrupted:
            # The interrupt path keeps the live lines and never moves
            # the cursor up. It only ends the last line.
            self._write("\n")
        else:
            up = f"\x1b[{self.lines - 1}A" if self.lines > 1 else ""
            self._write(up + "\r\x1b[J")
        self._drawn = False

    def _draw(self) -> None:
        if not self._vt or not self._started:
            return
        width = self._columns()
        body = "\n".join(cut(text, width) for text in self._texts)
        self._clear()
        self._write("\r\x1b[J" + body)
        self._drawn = True

    def update(self, index: int, text: str) -> None:
        with self._lock:
            if 0 <= index < self.lines:
                self._texts[index] = str(text)
            self._draw()

    def show(self, texts: Sequence[str | None]) -> None:
        """Set every live line at once and draw one time. A None keeps
        that line as it is."""
        with self._lock:
            for index, text in enumerate(list(texts)[:self.lines]):
                if text is not None:
                    self._texts[index] = str(text)
            self._draw()

    def note(self, text: str) -> None:
        """One permanent line above the live lines."""
        with self._lock:
            if self._vt:
                self._clear()
                self._write(str(text) + "\n")
                self._draw()
            else:
                self._write(str(text) + "\n")

    def finish(self, result_text: str | None = None, *,
               interrupted: bool | None = None) -> None:
        """End the live lines and print the result line, if any.
        ``interrupted`` None finds the interrupt path by itself: a
        KeyboardInterrupt that is handled while this runs."""
        if interrupted is None:
            interrupted = isinstance(sys.exc_info()[1], KeyboardInterrupt)
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        with self._lock:
            if self._vt:
                self._clear(interrupted=bool(interrupted))
            if result_text is not None and self._started:
                self._write(str(result_text) + "\n")
            self._started = False

    def __enter__(self) -> "LiveBlock":
        if not self._started:
            self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        kind = exc[0] if exc else None
        self.finish(None, interrupted=isinstance(kind, type)
                    and issubclass(kind, KeyboardInterrupt))


class LiveLine:
    """One live line: ``LiveBlock(lines=1)`` with ``update(text)``."""

    def __init__(self, *, plain: bool | None = None,
                 width: int | None = None) -> None:
        self._block = LiveBlock(1, plain=plain, width=width)

    @property
    def vt(self) -> bool:
        return self._block.vt

    def start(self, stream: Any = None, *,
              tick: Callable[[], str | None] | None = None,
              interval: float = 1.0) -> "LiveLine":
        self._block.start(stream,
                          tick=(lambda: [tick()]) if tick else None,
                          interval=interval)
        return self

    def update(self, text: str) -> None:
        self._block.update(0, text)

    def note(self, text: str) -> None:
        self._block.note(text)

    def finish(self, result_text: str | None = None, *,
               interrupted: bool | None = None) -> None:
        self._block.finish(result_text, interrupted=interrupted)

    def __enter__(self) -> "LiveLine":
        self._block.__enter__()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._block.__exit__(*exc)


def clock_seconds() -> float:
    """A monotonic clock for task times."""
    return time.monotonic()

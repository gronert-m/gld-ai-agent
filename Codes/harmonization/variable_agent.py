"""The agent session that codes one GLD variable. Step 5.

One fresh model session per variable, in the key-agent idiom: the model
reasons, and code computes, verifies and never pre-selects. The input is
one brief from brief.py. The session runs in two stages.

Stage one, CLASSIFY. The agent submits the classification facts object.
Code verifies the groundings (``classification.verify_facts`` against
the inventory and the question index), derives the case
(``classification.derive_case``) and checks VALID_PAIRS. A fault
bounces back once with the named fault. A second fault ends the session
and flags the variable for the person.

Stage two, CODE. The agent iterates its Stata block through the engine
with ``try_block`` and submits the coding answer. Code runs the block
(``engine.run_coding`` on the assembled frame), fills numbers.engine
(``engine.card_numbers``), and builds the card (``card.build_card``)
with the duty tables. A duty refusal bounces back with the duty named,
bounded by the same fault rule. An accepted card is saved with the
review state ``pending_review``.

The session has no budget (the owner's rule, 2026-09-23): no request,
turn, time, per-turn or per-tool cap. A count cap that normal work
reaches is a budget, so the tools always answer. Three rules end a
stuck session. Two idle turns (a text or empty reply and no tool call)
end it, and so do three cut-off turns (every call cut off at the output
limit or malformed), each counted since the last tool call ran
(request_log.TurnWatch). The repeat guard (repeat_guard.py) ends it on
the third identical call. The session writes one value-free line per
model request to the survey's request log. The runner
comes from the existing ``build_runner`` convention (provider "company"
only); the tests inject scripted fakes that drive ``dispatch``
directly, in the pattern of Codes/assembly/tests/agent_fakes.py.

Every tool answers counts and metadata only. The statistics come from
the engine's own allow-listed measures, and no raw data value enters a
tool answer, a prompt text or a card field. A category enumeration is
listed only for a coded categorical: at most MAX_ENUMERATED_VALUES
distinct nonmissing values, each an integer code, a digit-like text,
or a labeled value. For any other column, try_block withholds the
enumeration and keeps the counts, crosstab refuses with the reason
named, and submit_coding refuses a mapping source whose raw values
would fill the card's category counts.

The outcome, ``run_variable_agent``, returns and saves the card. The
accepted card carries the facts object under ``provenance`` and the
path of attempts, every ``try_block`` with its outcome in counts, so
the review can show the whole argument. A session that ends without an
accepted card saves a card with the state ``agent_failed`` and the
measured reason: the second fault, the repeat guard, two idle turns,
three cut-off turns, or the model failure. The card also holds the
final runner records as ``last_requests``, value-free. It never saves
nothing. The failed card lands in
its own folder, beside
the cards folder, because ``fidelity.load_cards`` reads every card in
the cards folder and a failed card is not a finished card.

The command line runs ONE variable behind a typed yes, in the pattern
of the question-index encoder. The calls are BILLABLE.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

# The time when this process began to load, before the heavy imports.
# The clock of the variable's result line starts here, so the time
# covers the whole child and not only its model session.
CHILD_STARTED = time.monotonic()

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import brief as brief_mod  # noqa: E402
import card as card_mod  # noqa: E402
import classification  # noqa: E402
import engine  # noqa: E402
import enumeration  # noqa: E402
import evidence  # noqa: E402
import repeat_guard  # noqa: E402
import request_log  # noqa: E402

CLASSIFICATION_SCHEMA_PATH = HERE / "schemas" / "classification.schema.json"
CODING_SCHEMA_PATH = HERE / "schemas" / "coding-answer.schema.json"

# The session has no request, turn, time, per-turn or per-tool cap
# (the owner's rule, 2026-09-23). Two idle turns (a text or empty reply
# and no tool call) with no tool call run between them end the
# session: the next turn buys the same silence at the same price.
# Three cut-off turns (every call cut off at the output limit or
# malformed) end it too (request_log.TurnWatch). The repeat guard is
# the other stuck-agent rule.
MAX_IDLE_TURNS = request_log.MAX_IDLE_TURNS
MAX_CUT_OFF_TURNS = request_log.MAX_CUT_OFF_TURNS

# The shape of one search_variables answer: at most this many rows.
# It limits the size of one answer, not the number of calls.
MAX_SEARCH_RESULTS = 10

# The tools whose answers the repeat guard never keeps.
SUBMIT_TOOLS = ("submit_classification", "submit_coding")

# A fault bounces back this many times. The next fault ends the session.
FAULT_BOUNCES = 1

# The review states this module writes.
STATE_PENDING = "pending_review"
STATE_FAILED = "agent_failed"

# Where a failed card lands: beside the cards folder, never inside it,
# because fidelity.load_cards checks every card in the cards folder.
FAILED_DIRNAME = "failed"

# A measured B1 agreement share and the submitted one compare within
# this closeness.
SHARE_TOLERANCE = 5e-4

# The enumeration cap. A tool answer and a card field list a column's
# distinct values only when the column is a coded categorical: at most
# this many distinct nonmissing values, and every value an integer
# code, a digit-like text, or a key of the column's value-label map.
# Free text and continuous measurements stay behind this wall. The cap
# and the code regex live in enumeration.py, the one allow-list module
# that every persisted writer also uses.
MAX_ENUMERATED_VALUES = enumeration.MAX_ENUMERATED_VALUES

# A string value that is a code, not free text.
_CODE_TEXT = enumeration.CODE_TEXT

# The system text is block 1 of the brief, identical for every variable
# agent, so the runner and the brief carry one text.
SYSTEM = brief_mod.SYSTEM_TEXT

# The task rules the opening turn adds after the brief's six blocks.
TASK_RULES = """\
The rules of this session:

1. Two stages. First submit_classification with the facts object; code
   derives the case and answers it. Then iterate with try_block and
   finish with submit_coding. No code runs before the facts are
   accepted.
2. The engine accepts a small Stata subset: gen and replace with if
   qualifiers, the listed functions, merge m:1, the label commands, and
   drop or keep of helper columns the block itself created. A line
   outside the subset is refused with the line named. Fix the line and
   try again; a refusal costs no fault.
3. The flag rule: a flagged column needs its one-sentence reason in
   flag_reasons. A flag never silences itself.
4. The give-up rule: when you cannot ground a mapping, say so through
   the not_asked or absent facts of submit_classification. Never invent
   a mapping. A case D or F card codes gen <variable> = . with the
   searched evidence, and that is a correct answer.
5. For B1 name comparison.provided, rebuilt_from, choice and why. If
   choosing the provided result, also name a separate rebuilt column
   created by the final block. Code recomputes agreement on that final
   block; a previous crosstab never certifies a changed block.
6. For bracket imputation declare detail.source, brackets (code to
   [lower, upper or null]), point (lower, midpoint, or upper), and an
   explicit top_factor. Optional output names an intermediate column.
   Bounds must match the source value labels or the linked questionnaire
   options, and an intermediate output must feed the final variable.
   Code verifies the chosen values and computes all three means and
   the top-bracket share. Never invent those statistics. Crosswalk
   merges require keep(master match) and an approved inventory entry.
7. Code and classification facts use execution_variable names from the
   approved assembly. Mapping citations keep the original dataset and
   variable names; code validates their execution aliases. Preserve all
   input and approved upstream columns; use new helper columns instead.
"""


def _durable(value: Any) -> str:
    """A path or a sentence as text, never through a drive alias."""
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    try:
        import short_paths  # noqa: PLC0415
    except ImportError:
        return str(value)
    return short_paths.durable_text(value)


def _load_schema(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def enumeration_fault(series: Any, labeled: set[str]) -> str:
    """Empty when the column's distinct values may be listed in a tool
    answer or a card field; else the reason they may not.

    ``labeled`` holds the column's value-label keys as code texts. The
    check reads the engine's own column view (``engine._to_value``),
    so a value counts as missing exactly where the engine counts it.
    """
    value = engine._to_value(series)
    if value.kind == "num":
        held = value.arr[~engine._is_missing(value.arr)]
        distinct = np.unique(held)
        if distinct.size > MAX_ENUMERATED_VALUES:
            return (f"the column has {distinct.size} distinct values, "
                    f"over the cap of {MAX_ENUMERATED_VALUES}")
        for one in distinct:
            if engine._code_text(float(one)) in labeled:
                continue
            if float(one).is_integer():
                continue
            return ("the values are continuous measurements, not "
                    "integer codes")
        return ""
    texts = {text for text in value.arr if text != ""}
    if len(texts) > MAX_ENUMERATED_VALUES:
        return (f"the column has {len(texts)} distinct values, over "
                f"the cap of {MAX_ENUMERATED_VALUES}")
    for text in texts:
        if text in labeled or _CODE_TEXT.fullmatch(text.strip()):
            continue
        return "the values are free text, not codes"
    return ""


# ---------------------------------------------------------------------------
# the tools, schema-forced
# ---------------------------------------------------------------------------


TOOL_SCHEMAS = [
    {
        "name": "submit_classification",
        "description": (
            "Stage one's answer: the classification facts object of "
            "classification.schema.json. Code verifies every grounding "
            "against the inventory and the question index, derives the "
            "case letter, and checks the expected transforms against it. "
            "The answer names the derived case, or the faults. A fault "
            "bounces back once; a second fault ends the session."),
        "input_schema": {
            "type": "object",
            "properties": {
                "classification": {
                    "type": "object",
                    "description": "the whole classification object: "
                                   "variable, facts, expected_transforms, "
                                   "sure, note"},
            },
            "required": ["classification"],
        },
    },
    {
        "name": "try_block",
        "description": (
            "Run one candidate Stata block through the engine on a "
            "scratch copy of the frame. Returns the created and changed "
            "columns with their counts, or the refusal with its line "
            "named. Never a raw value."),
        "input_schema": {
            "type": "object",
            "properties": {
                "stata_block": {"type": "string",
                                "description": "the candidate block"},
            },
            "required": ["stata_block"],
        },
    },
    {
        "name": "crosstab",
        "description": (
            "Cross two codings on the frame as the last try_block left "
            "it, for the B1 provided-versus-rebuilt comparison and the I "
            "twins duty. Returns counts, the agreement share and the "
            "disagreeing cells, never a raw value."),
        "input_schema": {
            "type": "object",
            "properties": {
                "a": {"type": "string", "description": "one variable"},
                "b": {"type": "string", "description": "the other"},
            },
            "required": ["a", "b"],
        },
    },
    {
        "name": "read_question",
        "description": (
            "One entry of the question index, by its id. A survey with "
            "several questionnaires addresses one as <document>:<id>; a "
            "bare id answers when one document holds it, and an "
            "ambiguous bare id returns the candidates."),
        "input_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string",
                       "description": "the question id, or "
                                      "<document>:<id>"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "read_page",
        "description": (
            "The original questionnaire page as a one-page PDF, with its "
            "question entries. A survey with several questionnaires "
            "names the document slug beside the page number."),
        "input_schema": {
            "type": "object",
            "properties": {
                "page": {"type": "integer", "description": "the page "
                                                           "number"},
                "document": {"type": "string",
                             "description": "the document slug; may be "
                                            "left out when one document "
                                            "is encoded"},
            },
            "required": ["page"],
        },
    },
    {
        "name": "search_variables",
        "description": (
            "A lookup over the inventory's names and labels, metadata "
            f"only. At most {MAX_SEARCH_RESULTS} rows per call."),
        "input_schema": {
            "type": "object",
            "properties": {
                "words": {"type": "array", "items": {"type": "string"},
                          "description": "the words to look for"},
            },
            "required": ["words"],
        },
    },
    {
        "name": "read_manual",
        "description": (
            "The variable's GLD schema page, or one named section of it."),
        "input_schema": {
            "type": "object",
            "properties": {
                "section": {"type": "string",
                            "description": "a section heading; empty for "
                                           "the whole page"},
            },
            "required": [],
        },
    },
    {
        "name": "submit_coding",
        "description": (
            "Stage two's answer: the coding answer of "
            "coding-answer.schema.json. Code runs the block, fills the "
            "numbers, and builds the card with the duty tables. The "
            "answer names the acceptance, or the refusal with the duty "
            "named. A refusal bounces back once; a second ends the "
            "session."),
        "input_schema": {
            "type": "object",
            "properties": {
                "answer": {
                    "type": "object",
                    "description": "the whole coding answer: variable, "
                                   "mapping, case_evidence, logic, "
                                   "transforms, flag_reasons"},
            },
            "required": ["answer"],
        },
    },
]


# ---------------------------------------------------------------------------
# the session
# ---------------------------------------------------------------------------


class VariableSession:
    """One variable's work: the brief, the reader, the frame.

    The session owns every rule the agent cannot be trusted with. It
    verifies the classification's groundings, derives the case itself,
    runs every block itself, measures every cross table itself, and
    builds the card through the duty tables. It counts every call as a
    measurement, never against a cap, and the repeat guard answers a
    repeated call from its kept answer. It keeps the path of attempts,
    refused ones included.
    """

    def __init__(self, brief: dict, reader: Any, *,
                 dataset: str | None = None,
                 question_index: dict | None = None,
                 crosswalks: list[str] | None = None,
                 using: Any = None,
                 execution_context: Any = None,
                 clock=time.monotonic,
                 survey_dir: Path | str | None = None,
                 benchmark_cards_dir: Path | str | None = None
                 ) -> None:
        """Production sessions execute through the approved execution context.

        Low-level callers without a bound brief may supply ``dataset``;
        their legacy default is the first candidate. ``question_index`` is the
        survey's whole index; the default is the brief's cited slice.
        ``crosswalks`` is the merge allow-list, and ``using`` resolves a
        merge path; both pass through to the engine."""
        if execution_context is None and brief.get('execution_input'):
            raise ValueError('an approved assembly brief requires its execution context')
        self.brief = brief
        self.reader = reader
        self.execution_context = execution_context
        # The benchmark hook's paths. With both set, an accepted
        # submit_coding attaches the BENCHMARK block by code when the
        # variable's GLD page declares rows and the cache file exists.
        self.survey_dir = Path(survey_dir) if survey_dir else None
        self.benchmark_cards_dir = (Path(benchmark_cards_dir)
                                    if benchmark_cards_dir else None)
        self.input_revision = (execution_context.receipt if execution_context is not None
                               else brief.get("execution_input") or {})
        if execution_context is not None:
            dataset = execution_context.dataset
            crosswalks = execution_context.crosswalks
            using = execution_context.using
        self.blocks = {str(block.get("name")): block
                       for block in brief.get("blocks") or []}
        self.variable = str(brief.get("variable") or "")
        self.survey = str(brief.get("survey") or "")
        self.section = str((self.blocks.get("candidates") or {})
                           .get("section") or "")
        context = (self.blocks.get("survey_context") or {}).get("content") \
            or {}
        self.legend: dict[str, str] = {
            str(k): str(v) for k, v in (context.get("datasets") or {}).items()}
        entry = (self.blocks.get("candidates") or {}).get("entry") or {}
        rows = brief_mod._candidate_rows(entry)
        if dataset is None:
            for row in rows:
                handle = str(row.get("dataset") or "")
                if handle:
                    dataset = self.legend.get(handle, handle)
                    break
        if dataset is None:
            dataset = next(iter(self.legend.values()), "")
        self.dataset = str(dataset)
        held = question_index if question_index is not None else {
            "document": ((self.blocks.get("evidence_pack") or {})
                         .get("pages") or [{}])[0].get("document"),
            "entries": (self.blocks.get("evidence_pack") or {})
            .get("questions") or []}
        # One index per encoded document. A plain single index and the
        # {slug: index} mapping of the loader both serve; ``self.index``
        # stays the combined view the free checks read.
        import question_index as qindex_mod  # noqa: PLC0415
        if isinstance(held, dict) and "entries" not in held \
                and held and all(isinstance(v, dict) for v in held.values()):
            self.indexes: dict[str, dict] = dict(held)
        else:
            slug = qindex_mod.slugify(
                Path(str(held.get("document") or "")).name) or "questionnaire"
            self.indexes = {slug: held}
        self.index = (next(iter(self.indexes.values()))
                      if len(self.indexes) == 1
                      else qindex_mod.combined_view(self.indexes))
        self.crosswalks = crosswalks
        self.using = using
        self._clock = clock
        self.started = clock()

        # The inventory: names and labels of every dataset of the
        # legend, metadata only. verify_facts and search_variables read
        # it; nothing here holds a data value.
        self.inventory_rows: list[dict[str, str]] = []
        self.inventory_labels: dict[str, str] = {}
        for handle, file_name in self.legend.items():
            try:
                pairs = reader.columns(file_name)
            except FileNotFoundError:
                continue
            for name, label in pairs:
                self.inventory_rows.append({"dataset": handle,
                                            "variable": str(name),
                                            "label": str(label or "")})
                self.inventory_labels.setdefault(str(name), str(label or ""))

        if execution_context is not None:
            # Facts and code name materialized columns. Raw names are source
            # citations only and must resolve through the approved lineage.
            self.inventory_labels = dict(reader.columns(self.dataset))
            for row in self.inventory_rows:
                try:
                    row["execution_variable"] = execution_context.resolve(
                        row["dataset"], row["variable"], self.legend)
                except ValueError:
                    row["execution_variable"] = None

        # The spend bookkeeping. These are measurements, never caps: the
        # tools always answer. A call the repeat guard answers from its
        # kept answer runs nothing, so it adds to no tool count.
        self.tool_counts = {name: 0 for name in (
            "try_block", "crosstab", "read_question", "read_page",
            "search_variables", "read_manual")}
        self.tool_calls = 0
        self.turns_used = 0
        self.repeats = repeat_guard.RepeatGuard(SUBMIT_TOOLS)
        # The turn guards, fed by the runner's request observer.
        self.watch = request_log.TurnWatch(
            silent_reason="the agent stopped calling tools",
            cut_hint="Keep each call shorter.",
            ready_hint="Submit what is ready.")
        # The successful runs by block text, so a repeated try_block
        # answered from the kept answer restores the frame that block
        # makes, exactly as a new run would.
        self._runs: dict[str, tuple[Any, Any]] = {}
        # The block whose run the frame shows now; crosstab answers
        # depend on it, so it is part of a crosstab call's identity.
        self._frame_block: str | None = None

        # The stages. classification and case fill at the end of stage
        # one; card fills at the end of stage two; failed_reason ends
        # the session early.
        self.classification: dict | None = None
        self.case: str | None = None
        self.card: dict | None = None
        self.failed_reason = ""
        self.classify_faults = 0
        self.coding_faults = 0

        # The path of attempts, the key-agent idiom: every try_block and
        # crosstab in order, with its outcome in counts.
        self.attempts: list[dict[str, Any]] = []
        # The last successful run's created and changed columns, so
        # crosstab reads the frame as the last try_block left it.
        self.last_columns = None
        # The last successful run's labels map, so the boundary check
        # knows which values the block itself labeled.
        self.last_labels: dict | None = None
        # The agreement shares the session measured, for the B1 duty.
        self.measured_shares: list[float] = []

    # -- small readings ------------------------------------------------------

    def elapsed(self) -> float:
        return self._clock() - self.started

    def finished(self) -> bool:
        """True when the session is done, and also for the rest of a
        turn whose reply was cut off, so the runner sends no further
        request in that turn."""
        return (self.card is not None or bool(self.failed_reason)
                or self.watch.turn_break)

    def begin_turn(self) -> None:
        self.watch.begin_turn()

    def end_turn(self) -> None:
        self.turns_used += 1

    def spend(self) -> dict[str, Any]:
        return {"turns": self.turns_used, "tool_calls": self.tool_calls,
                "seconds": round(self.elapsed(), 2),
                "tool_counts": dict(self.tool_counts),
                "repeated_calls": self.repeats.repeats,
                "classify_faults": self.classify_faults,
                "coding_faults": self.coding_faults}

    def definition(self) -> str:
        """The WHAT line: the canonical label of the GLD knowledge page,
        or the variable name when the page carries none."""
        text = str((self.blocks.get("gld_knowledge") or {}).get("text")
                   or "")
        for line in text.splitlines():
            if line.strip().startswith("canonical_label:"):
                found = line.split(":", 1)[1].strip().strip('"')
                if found:
                    return found
        return self.variable

    def _entries(self) -> list[dict]:
        entries = self.index
        if isinstance(entries, dict):
            entries = entries.get("entries") or []
        return [e for e in entries or () if isinstance(e, dict)]

    def _record(self, tool: str, outcome: str,
                code_lines: int | None = None) -> None:
        entry: dict[str, Any] = {"attempt": len(self.attempts) + 1,
                                 "tool": tool, "outcome": outcome}
        if code_lines is not None:
            entry["code_lines"] = int(code_lines)
        self.attempts.append(entry)

    # -- the fault rule ------------------------------------------------------

    def _fault(self, stage: str, sentence: str) -> str:
        """One fault of a stage: bounce once, end on the next one."""
        if stage == "classify":
            self.classify_faults += 1
            count = self.classify_faults
        else:
            self.coding_faults += 1
            count = self.coding_faults
        if count > FAULT_BOUNCES:
            self.failed_reason = ("the second fault ended the session: "
                                  + sentence)
            return ("fault: " + sentence + " The session has ended, and "
                    "the variable is flagged for the person.")
        return ("fault: " + sentence + " You may correct it once; a "
                "second fault ends the session.")

    def _set_frame(self, block: str, run: dict) -> None:
        """Make the frame show one successful run of ``block``."""
        self.last_columns = run["columns"]
        self.last_labels = run["labels"]
        self._frame_block = block

    # -- stage one -----------------------------------------------------------

    def submit_classification(self, obj: Any) -> str:
        if self.classification is not None:
            return ("the classification is already accepted; the session "
                    "is in the coding stage.")
        if not isinstance(obj, dict):
            return self._fault("classify", "the classification must be "
                                           "one JSON object.")
        import jsonschema  # noqa: PLC0415

        try:
            jsonschema.validate(obj, _load_schema(CLASSIFICATION_SCHEMA_PATH))
        except jsonschema.ValidationError as exc:
            where = ".".join(str(p) for p in exc.absolute_path) \
                or "classification"
            return self._fault("classify",
                               "the classification does not fit "
                               f"classification.schema.json at {where}: "
                               f"{exc.message}.")
        if str(obj.get("variable")) != self.variable:
            return self._fault("classify",
                               f"the classification names the variable "
                               f"{obj.get('variable')!r}, and this session "
                               f"codes {self.variable}.")
        facts = obj.get("facts") or {}
        try:
            classification.verify_facts(facts, self.index,
                                        self.inventory_labels)
            case = classification.derive_case(facts)
            classification.check_transforms_allowed(
                case, obj.get("expected_transforms") or [])
        except ValueError as exc:
            return self._fault("classify", str(exc))
        self.classification = obj
        self.case = case
        return json.dumps({
            "case": case,
            "sentence": (f"the facts are verified and the case is {case}. "
                         "Now iterate the Stata block with try_block and "
                         "finish with submit_coding.")})

    # -- the enumeration boundary --------------------------------------------

    def _labeled_keys(self, column: str) -> set[str]:
        """The value-label keys of one column as code texts: the
        file's own labels plus the labels the last run defined."""
        held: set[str] = set()
        try:
            file_map = (self.reader.value_labels(self.dataset) or {}) \
                .get(column) or {}
        except (FileNotFoundError, AttributeError):
            file_map = {}
        run = self.last_labels or {}
        run_name = (run.get("values") or {}).get(column)
        run_map = (run.get("definitions") or {}).get(run_name) or {} \
            if run_name else {}
        for mapping in (file_map, run_map):
            for code in mapping:
                try:
                    held.add(engine._code_text(float(code)))
                except (TypeError, ValueError):
                    held.add(str(code))
        return held

    def _column_fault(self, frame, column: str) -> str:
        """Empty when the column's values may be listed; else the
        reason. A column the frame does not hold answers empty, so the
        engine names its own missing-column refusal."""
        if column not in frame.columns:
            return ""
        return enumeration_fault(frame[column], self._labeled_keys(column))

    def _stats_for_answer(self, name: str, found: dict,
                          columns) -> dict:
        """One stats entry as the tool answer may carry it: the
        category enumeration is withheld, with the reason, when the
        column is not a coded categorical. The counts stay."""
        if not isinstance(found, dict) or "by_category" not in found:
            return found
        why = ""
        if columns is not None and name in columns.columns:
            why = enumeration_fault(columns[name],
                                    self._labeled_keys(name))
        if not why:
            return found
        held = {key: value for key, value in found.items()
                if key not in ("by_category", "labels")}
        held["categories_withheld"] = {
            "distinct_values": len(found.get("by_category") or {}),
            "reason": why}
        return held

    # -- stage two: the iteration loop --------------------------------------

    def _run_block(self, block: str) -> dict[str, Any]:
        if self.execution_context is not None:
            self.execution_context.assert_unchanged()
        using = self.using
        if using is None:
            def using(name: str):
                return self.reader.frame(name)
        return engine.run_coding(self.reader, self.dataset, block,
                                 using=using, inventory=self.crosswalks)

    def _count_lines(self, block: str) -> int:
        try:
            return len(engine.code_lines(block))
        except engine.Refusal:
            return len([line for line in str(block).splitlines()
                        if line.strip()])

    def try_block(self, block: Any) -> str:
        if self.case is None:
            return ("classify first: submit the classification facts "
                    "object before any code runs.")
        block = str(block or "")
        self.tool_counts["try_block"] += 1
        try:
            run = self._run_block(block)
        except engine.Refusal as refusal:
            run = {"refusal": refusal.sentence, "columns_created": [],
                   "columns_changed": [], "stats": {}}
        lines = self._count_lines(block)
        if run["refusal"]:
            self._record("try_block", "refused: " + run["refusal"], lines)
            return json.dumps({"refusal": run["refusal"]})
        self._set_frame(block, run)
        self._runs[block] = (run["columns"], run["labels"])
        made = run["stats"].get(self.variable) \
            or next(iter(run["stats"].values()), {})
        outcome = ("ran: created " + ", ".join(run["columns_created"])
                   + (", changed " + ", ".join(run["columns_changed"])
                      if run["columns_changed"] else "")
                   + f"; n {made.get('n', 0)}, missing "
                   f"{made.get('missing', 0)}")
        self._record("try_block", outcome, lines)
        safe = {name: self._stats_for_answer(name, found, run["columns"])
                for name, found in run["stats"].items()}
        return json.dumps({"columns_created": run["columns_created"],
                           "columns_changed": run["columns_changed"],
                           "stats": safe}, default=str)

    def _measure_frame(self):
        """The frame as the last try_block left it: the base frame with
        the run's created and changed columns overlaid, on a copy. The
        reader's cached frame never changes."""
        base = self.reader.frame(self.dataset).copy(deep=True)
        if self.last_columns is not None:
            for name in self.last_columns.columns:
                base[name] = self.last_columns[name].to_numpy(copy=True)
        return base

    def crosstab(self, a: Any, b: Any) -> str:
        if self.case is None:
            return ("classify first: submit the classification facts "
                    "object before any code runs.")
        self.tool_counts["crosstab"] += 1
        frame = self._measure_frame()
        for name in (str(a), str(b)):
            why = self._column_fault(frame, name)
            if why:
                sentence = (f"the crosstab of {name} is refused: "
                            f"{why}.")
                self._record("crosstab", "refused: " + sentence)
                return sentence
        try:
            found = engine.crosstab(frame, str(a), str(b))
        except engine.Refusal as refusal:
            self._record("crosstab", "refused: " + refusal.sentence)
            return refusal.sentence
        share = found.get("agreement_share")
        if share is not None:
            self.measured_shares.append(float(share))
        self._record("crosstab",
                     f"{a} x {b}: both nonmissing "
                     f"{found['both_nonmissing']}, equal "
                     f"{found['equal_rows']}, agreement_share {share}")
        return json.dumps(found, default=str)

    # -- the pull tools ------------------------------------------------------

    def _find_question(self, wanted: str) -> list[tuple[str, dict]]:
        """Every (slug, entry) whose id matches ``wanted``.

        A slugged id (<document>:<id>) looks in that document only. A
        bare id looks in every document.
        """
        slug = None
        bare = wanted
        if ":" in wanted:
            head, tail = wanted.split(":", 1)
            if head in self.indexes:
                slug, bare = head, tail
        found: list[tuple[str, dict]] = []
        for name, index in self.indexes.items():
            if slug is not None and name != slug:
                continue
            for entry in index.get("entries") or []:
                if isinstance(entry, dict) and str(entry.get("id")) == bare:
                    found.append((name, entry))
        return found

    def read_question(self, question_id: Any) -> str:
        self.tool_counts["read_question"] += 1
        wanted = str(question_id or "")
        found = self._find_question(wanted)
        if len(found) == 1:
            slug, entry = found[0]
            answer = dict(entry)
            if len(self.indexes) > 1:
                answer["document"] = slug
            return json.dumps(answer, default=str)
        if found:
            # An ambiguous bare id returns the candidates, never a guess.
            return json.dumps({
                "ambiguous": wanted,
                "candidates": [f"{slug}:{entry.get('id')}"
                               for slug, entry in found],
                "sentence": "the id is in several documents; ask again "
                            "with <document>:<id>."})
        return f"the question {wanted} is not in the question index."

    def read_page(self, page: Any, document: Any = None) -> str:
        self.tool_counts["read_page"] += 1
        try:
            number = int(page)
        except (TypeError, ValueError):
            return f"{page!r} is not a page number."
        import question_index as qindex_mod  # noqa: PLC0415
        try:
            _slug, index = qindex_mod.pick_index(
                self.indexes, str(document) if document else None)
        except ValueError as exc:
            return str(exc)
        from questionnaire_pages import page_result
        return page_result(index, number)

    def search_variables(self, words: Any) -> str:
        self.tool_counts["search_variables"] += 1
        if isinstance(words, str):
            words = words.split()
        terms = [str(word).casefold() for word in words or [] if str(word)]
        if not terms:
            return "search_variables needs at least one word."
        hits = []
        for row in self.inventory_rows:
            text = (row["variable"] + " " + row["label"]).casefold()
            if any(term in text for term in terms):
                hits.append(row)
            if len(hits) >= MAX_SEARCH_RESULTS:
                break
        return json.dumps({"matches": hits, "shown": len(hits)})

    def read_manual(self, section: Any = None) -> str:
        self.tool_counts["read_manual"] += 1
        text = str((self.blocks.get("gld_knowledge") or {}).get("text")
                   or "")
        wanted = str(section or "").strip()
        if not wanted:
            return text
        lines = text.splitlines()
        held: list[str] = []
        inside = False
        for line in lines:
            if line.startswith("#"):
                inside = line.lstrip("#").strip().casefold() \
                    == wanted.casefold()
                if inside:
                    held.append(line)
                continue
            if inside:
                held.append(line)
        if held:
            return "\n".join(held)
        return f"the page has no section named {wanted}."

    # -- stage two: the answer ----------------------------------------------

    def submit_coding(self, answer: Any) -> str:
        if self.card is not None:
            return "the card is already accepted."
        if self.case is None:
            return ("classify first: submit the classification facts "
                    "object before the coding answer.")
        if not isinstance(answer, dict):
            return self._fault("code", "the coding answer must be one "
                                       "JSON object.")
        import jsonschema  # noqa: PLC0415

        try:
            jsonschema.validate(answer, _load_schema(CODING_SCHEMA_PATH))
        except jsonschema.ValidationError as exc:
            where = ".".join(str(p) for p in exc.absolute_path) or "answer"
            return self._fault("code",
                               "the coding answer does not fit "
                               f"coding-answer.schema.json at {where}: "
                               f"{exc.message}.")
        if str(answer.get("variable")) != self.variable:
            return self._fault("code",
                               f"the coding answer names the variable "
                               f"{answer.get('variable')!r}, and this "
                               f"session codes {self.variable}.")

        expected = sorted(t.get("type")
                          for t in (self.classification or {})
                          .get("expected_transforms") or [])
        given = sorted(t.get("type")
                       for t in answer.get("transforms") or [])
        if expected != given:
            return self._fault("code",
                               "the coding answer's transforms name the "
                               f"types {given or 'none'}, and the "
                               "classification expected "
                               f"{expected or 'none'}.")

        submitted_answer = copy.deepcopy(answer)
        answer = copy.deepcopy(answer)
        try:
            self._ground_mapping(answer)
        except ValueError as exc:
            return self._fault("code", str(exc))
        block = str((answer.get("logic") or {}).get("stata_block") or "")
        run = self._run_block(block)
        lines = self._count_lines(block)
        if run["refusal"]:
            self._record("try_block",
                         "refused at submit: " + run["refusal"], lines)
            return self._fault("code", "the engine refuses the block: "
                               + run["refusal"])
        if self.variable not in run["columns_created"]:
            self._record("try_block",
                         "ran at submit, but the block does not create "
                         f"{self.variable}", lines)
            return self._fault("code", "the block does not create the "
                                       f"variable {self.variable}.")
        changed_inputs = set(run["columns_changed"]) & set(self.reader.frame(self.dataset).columns)
        if changed_inputs:
            return self._fault("code", "variable coding must preserve input and upstream columns; "
                               "create helpers instead of replacing " + ", ".join(sorted(changed_inputs)))
        self._set_frame(block, run)
        frame = self._measure_frame()
        fault = self._mapping_fault(answer, frame)
        if fault:
            return self._fault("code", fault)
        source_frame = self.reader.frame(self.dataset)
        try:
            self._require_disclosed_imputation(answer)
            using = self.using or self.reader.frame
            options = {}
            for source in answer['mapping']['sources']:
                name = source.get('execution_variable') or source.get('variable')
                cited = source.get('question') or {}
                matches = self._find_question(str(cited.get('id') or ''))
                if cited.get('document'):
                    matches = [(s, e) for s, e in matches
                               if s == cited['document']]
                question = matches[0][1] if len(matches) == 1 else {}
                options.setdefault(name, []).extend(question.get('options', []))
            answer, measured = evidence.measure(
                answer, self.case, frame, source_frame,
                self.classification["facts"], using=using,
                inventory=self.crosswalks,
                labels=self.reader.value_labels(self.dataset) or {},
                question_options=options)
            numbers = engine.card_numbers(answer, frame,
                                          labels=run["labels"],
                                          source_frame=source_frame)
        except (ValueError, engine.Refusal) as exc:
            return self._fault("code", str(exc))

        try:
            card = card_mod.build_card(
                survey=self.survey, section=self.section,
                variable=self.variable, definition=self.definition(),
                case=self.case,
                transforms=answer.get("transforms") or [],
                mapping=answer.get("mapping") or {},
                case_evidence=answer.get("case_evidence") or {},
                logic=answer.get("logic") or {},
                numbers=numbers,
                agent_flags=answer.get("flag_reasons") or [],
                review={"state": STATE_PENDING, "history": [],
                        "approved_by": None, "approved_at": None})
        except ValueError as exc:
            return self._fault("code", str(exc))
        made = numbers["engine"]
        self._record("try_block",
                     f"accepted: n {made['n']}, missing {made['missing']}",
                     lines)
        card["provenance"] = {"facts": self.classification,
                              "input_revision": getattr(self, "input_revision", {}),
                              "case_derived": self.case,
                              "attempts": list(self.attempts),
                              "spend": self.spend(),
                              "evidence": measured,
                              "submitted_answer": submitted_answer}
        upstream = self._upstream_used(answer)
        if upstream:
            card["upstream"] = upstream
        card, benchmark_note = self._attach_benchmark(card, frame)
        self.card = card
        sentence = "the card is accepted and waits for the person's " \
                   "review."
        if benchmark_note:
            sentence += " " + benchmark_note
        return json.dumps({"accepted": True, "case": self.case,
                           "n": made["n"], "missing": made["missing"],
                           "sentence": sentence})

    def _attach_benchmark(self, card: dict, frame) -> tuple[dict, str]:
        """The benchmark save hook. It attaches the block by code, or
        stamps ``benchmark_status`` with the reason the block is
        absent. No network call and no model call happens here."""
        if self.survey_dir is None or self.benchmark_cards_dir is None:
            return card, ""
        import benchmarks  # noqa: PLC0415

        rows = benchmarks.page_rows_text(
            str((self.blocks.get("gld_knowledge") or {}).get("text")
                or ""))
        try:
            card, status = benchmarks.attach_if_declared(
                card, self.survey_dir, self.benchmark_cards_dir, frame,
                rows=rows)
        except Exception as exc:  # noqa: BLE001 - the save must land
            card = copy.deepcopy(card)
            card["benchmark_status"] = f"error: {exc}"
            return card, ""
        if status != "attached":
            card = copy.deepcopy(card)
            card["benchmark_status"] = status
            return card, ""
        breached = sum(1 for row in card["benchmark"]["rows"]
                       if row.get("breach"))
        if breached == 0:
            return card, ("The benchmark block is attached, and no "
                          "row breaches the band.")
        word = "row breaches" if breached == 1 else "rows breach"
        return card, (f"The benchmark block is attached, and "
                      f"{breached} {word} the band.")

    def _upstream_used(self, answer: dict) -> dict[str, str]:
        """The upstream receipt of the accepted answer.

        One entry per replayed upstream GLD variable the answer uses:
        every name in ``logic.depends_on``, plus every replayed name
        the ``stata_block`` references. The block is measured; the
        member never trusts ``depends_on`` alone. The value is the
        upstream card's revision hash from the execution receipt.
        """
        replayed = {str(row.get("variable")): str(row.get("card_sha256"))
                    for row in (getattr(self, "input_revision", {}) or {})
                    .get("upstream") or []}
        if not replayed:
            return {}
        named = {str(name) for name in
                 (answer.get("logic") or {}).get("depends_on") or []}
        block = str((answer.get("logic") or {}).get("stata_block") or "")
        try:
            lines = [line for _, line in engine.code_lines(block)]
        except engine.Refusal:
            lines = block.splitlines()
        words: set[str] = set()
        for line in lines:
            words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", line))
        used = (named | words) & set(replayed)
        return {name: replayed[name] for name in sorted(used)}

    def _ground_mapping(self, answer: dict) -> None:
        lookups = set()
        for _, line in engine.code_lines(answer['logic']['stata_block']):
            merge = engine._MERGE.match(line)
            if merge:
                lookups.add(Path(merge['path'].strip('"').replace('\\', '/')).name)
        for source in answer["mapping"]["sources"]:
            name = source.get("variable")
            if name:
                execution_name = name
                is_lookup = False
                if self.execution_context is not None:
                    file_name = self.legend.get(source.get('dataset'), source.get('dataset'))
                    is_lookup = file_name in self.execution_context.crosswalks
                    if is_lookup and file_name not in lookups:
                        raise ValueError('the cited crosswalk is not used by the final coding block')
                    execution_name = self.execution_context.resolve(
                        source.get("dataset"), name, self.legend)
                if source.get("execution_variable") not in (None, execution_name):
                    raise ValueError("the source citation disagrees with the approved execution column")
                if not is_lookup and execution_name not in self.inventory_labels:
                    raise ValueError(f"the mapping source {name} is not in the execution inventory")
                if self.execution_context is not None:
                    source["execution_variable"] = execution_name
            question = source.get("question")
            if question is not None:
                matches = self._find_question(str(question.get("id") or ""))
                if question.get("document"):
                    matches = [(s, e) for s, e in matches
                               if s == question["document"]]
                if len(matches) > 1:
                    raise ValueError(
                        "the source question id is in several documents; "
                        "cite it as <document>:<id> or name the "
                        "question's document")
                actual = matches[0][1] if matches else None
                if actual is None or classification._fold(question["text"]) != classification._fold(actual["text"]):
                    raise ValueError("the source question citation does not match the encoded question")
                if question.get("page") != actual.get("page"):
                    raise ValueError("the source question page does not match the encoded question")

    def _mapping_fault(self, answer: dict, frame) -> str:
        """The boundary check of the card's category counts.

        ``engine.card_numbers`` fills ``numbers.source_counts.by_category``
        from the first mapping source present in the frame when the
        answer maps responses. That source must be a coded
        categorical, or the card would carry raw values. The check
        mirrors the engine's own pick of the source."""
        if not ((answer.get("logic") or {}).get("response_map") or []):
            return ""
        for source in (answer.get("mapping") or {}).get("sources") or []:
            name = str(source.get("execution_variable") or source.get("variable") or "")
            if not name or name not in frame.columns:
                continue
            why = self._column_fault(frame, name)
            if why:
                return (f"the mapping names the source {name}, and the "
                        "card cannot enumerate its raw values: "
                        f"{why}.")
            return ""
        return ""

    def _require_disclosed_imputation(self, answer: dict) -> None:
        """Reject a midpoint mapping disguised as a plain categorical recode.

        This narrow check uses actual value labels, not a model's asserted
        response labels. Other ambiguous transformations remain human notes.
        """
        if any(t["type"] == "imputation" for t in answer.get("transforms", [])):
            return
        labels = self.reader.value_labels(self.dataset) or {}
        source = next((row.get("execution_variable") or row.get("variable")
                       for row in answer["mapping"]["sources"]
                       if row.get("variable")), None)
        actual = labels.get(source) or {}
        interval = re.compile(r"(?<![\d.])([0-9]+(?:\.[0-9]+)?)\s*[-–—]\s*([0-9]+(?:\.[0-9]+)?)(?![\d.])")
        for row in answer["logic"].get("response_map") or []:
            label = next((text for code, text in actual.items()
                          if str(code) == str(row["raw"])
                          or (isinstance(code, (float, int)) and isinstance(row["raw"], (float, int)) and float(code) == float(row["raw"]))), "")
            match = interval.search(str(label))
            if not match or not isinstance(row["gld"], (int, float)):
                continue
            low, high = map(float, match.groups())
            if high > low and row["gld"] == (low + high) / 2:
                raise ValueError("a response interval is mapped to its midpoint: "
                                 "declare an imputation with source, brackets, "
                                 "point, and top_factor")

    # -- the dispatch --------------------------------------------------------

    def _call_state(self, name: str) -> Any:
        """The session state a tool answer depends on, for the repeat
        guard. try_block answers differently before and after the
        classification, and crosstab also reads the frame the last run
        left. The other tools read fixed files only."""
        if name == "try_block":
            return {"case": self.case}
        if name == "crosstab":
            stamp = (hashlib.sha256(self._frame_block.encode("utf-8"))
                     .hexdigest() if self._frame_block is not None
                     else None)
            return {"case": self.case, "frame": stamp}
        return None

    def _replay(self, name: str, args: dict) -> None:
        """What a repeated call answered from the kept answer still owes
        the session: a repeated try_block restores the frame its block
        makes, and the path of attempts records the repeat. Before the
        classification these tools only turn the call back, so there is
        nothing to replay."""
        if self.case is None:
            return
        if name == "try_block":
            block = str((args.get("stata_block")
                         if isinstance(args, dict) else "") or "")
            if block in self._runs:
                columns, labels = self._runs[block]
                self._set_frame(block, {"columns": columns,
                                        "labels": labels})
            self._record("try_block", "repeated: the answer of the "
                         "earlier identical call", self._count_lines(block))
        elif name == "crosstab":
            self._record("crosstab", "repeated: the answer of the "
                         "earlier identical call")

    def dispatch(self, name: str, args: dict) -> str:
        """Answer one tool call. No count cap applies; the repeat guard
        answers a repeated call from its kept answer and ends the
        session on the third identical call."""
        self.tool_calls += 1
        if self.failed_reason:
            return ("the session has ended: " + self.failed_reason)
        args = args or {}
        seen = self.repeats.check(name, args, state=self._call_state(name))
        if seen.stop:
            self.failed_reason = seen.stop
            return seen.stop
        if seen.cached is not None:
            self._replay(name, args)
            return seen.cached
        before = (self.classification, self.card)
        answer = self._run_tool(name, args)
        refused = (self.classification is before[0]
                   and self.card is before[1])
        self.repeats.remember(seen, answer, refused=refused)
        return answer

    def _run_tool(self, name: str, args: dict) -> str:
        try:
            if name == "submit_classification":
                return self.submit_classification(
                    args.get("classification", args))
            if name == "try_block":
                return self.try_block(args.get("stata_block"))
            if name == "crosstab":
                return self.crosstab(args.get("a"), args.get("b"))
            if name == "read_question":
                return self.read_question(args.get("id"))
            if name == "read_page":
                return self.read_page(args.get("page"),
                                      args.get("document"))
            if name == "search_variables":
                return self.search_variables(args.get("words"))
            if name == "read_manual":
                return self.read_manual(args.get("section"))
            if name == "submit_coding":
                return self.submit_coding(args.get("answer", args))
            return f"unknown tool: {name}"
        except Exception as exc:  # noqa: BLE001 - surfaced, never a crash
            return f"tool {name} failed: {type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# the prompts
# ---------------------------------------------------------------------------


def opening_text(brief: dict) -> str:
    """The opening turn: blocks 2 to 6 of the brief as text, the page
    references as read_page pointers, then the task rules. Block 1 is
    the runner's system text and is not repeated."""
    parts = brief_mod.prompt_parts(brief)
    held: list[str] = []
    for part in parts:
        if part.get("block") == "system":
            continue
        if part.get("type") == "text":
            held.append(f"[{part.get('block')}]\n{part.get('text') or ''}")
        elif part.get("type") == "input_file":
            held.append(f"[source page] {part.get('document')} page "
                        f"{part.get('page')} - pull it with "
                        f"read_page({part.get('page')}).")
    held.append(TASK_RULES)
    return "\n\n".join(held)


def stage_note(session: VariableSession) -> str:
    """What a later turn tells the model, by the stage it is in."""
    if session.case is None:
        return ("Continue. Submit the classification facts object with "
                "submit_classification.")
    return (f"Continue. The case is {session.case}. Iterate with "
            "try_block and finish with submit_coding.")


# ---------------------------------------------------------------------------
# the runner and the outcome
# ---------------------------------------------------------------------------


def build_runner(provider: str, tools, dispatch, *, observer=None):
    """The chat runner, from the readiness chat's own builder.

    Imported here so the tests, which inject a fake runner, never import
    an SDK or reach a network. ``observer`` gets one value-free record
    per model request; the session attaches its own through
    request_log.attach.
    """
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import readiness_chat  # noqa: PLC0415

    readiness_chat.assert_no_gated_tools(tools)
    return readiness_chat.build_runner(provider, SYSTEM, tools, dispatch,
                                       observer=observer)


def _requests_of(runner) -> int:
    try:
        return int(runner.request_count())
    except Exception:  # noqa: BLE001 - a fake runner need not count
        return 0


def failed_card(session: VariableSession, reason: str) -> dict[str, Any]:
    """The card of a session that ends without an accepted card: the
    state agent_failed and the measured reason, never nothing.
    ``last_requests`` holds the final runner records, value-free."""
    watch = getattr(session, "watch", None)
    return {"survey": session.survey, "section": session.section,
            "variable": session.variable,
            "review": {"state": STATE_FAILED, "history": [],
                       "approved_by": None, "approved_at": None},
            "reason": reason,
            "last_requests": watch.last_requests() if watch else [],
            "provenance": {"facts": session.classification,
                           "case_derived": session.case,
                           "attempts": list(session.attempts),
                           "spend": session.spend()}}


def run_variable_agent(brief: dict, reader: Any, runner, *,
                       session: VariableSession | None = None,
                       cards_dir: Path | str | None = None,
                       failed_dir: Path | str | None = None,
                       attempt: dict | None = None
                       ) -> dict[str, Any]:
    """One session for one variable. Returns and saves the card.

    ``session`` exists for the tests, which build it first so a scripted
    fake can drive its dispatch; the default builds a fresh one from the
    brief and the reader. ``cards_dir`` receives an accepted card as
    ``<variable>.json``; ``failed_dir`` receives a failed one, and its
    default is the folder ``failed`` beside ``cards_dir``. With no
    ``cards_dir`` nothing is written and the result says so.

    The session has no request, turn or time budget (the owner's rule,
    2026-09-23). The runner still disables hidden SDK retries, and
    ``should_stop`` stops further requests once the session is
    finished or the turn's reply was cut off. A model failure, two
    idle turns, three cut-off turns, the repeat guard and a second
    fault all end the session the same way: a card with the state
    agent_failed and the measured reason.
    """
    if session is None:
        session = VariableSession(brief, reader)
    import revisions
    if cards_dir is not None and attempt is None:
        attempt = revisions.begin(cards_dir, session.variable,
                                  getattr(session, "input_revision", None))
    base_requests = _requests_of(runner)
    request_log.attach(runner, session.watch)
    if hasattr(runner, "configure_limits"):
        runner.configure_limits(should_stop=session.finished)

    reason = ""
    first = True
    while not session.finished():
        if first:
            text = opening_text(brief)
            notes = getattr(getattr(session, "execution_context", None),
                            "replay_notes", ()) or ()
            if notes:
                text += "\n\n[upstream]\n" + "\n".join(notes)
        else:
            note = session.watch.note()
            text = ((note + "\n\n") if note else "") + stage_note(session)
        first = False
        before = session.tool_calls
        session.begin_turn()
        try:
            runner.run_turn(text)
        except Exception as exc:  # noqa: BLE001 - measured, never a crash
            session.end_turn()
            session.watch.end_turn(session.tool_calls != before)
            reason = f"the model call failed: {type(exc).__name__}: {exc}"
            break
        session.end_turn()
        stuck = session.watch.end_turn(session.tool_calls != before)
        if stuck:
            reason = stuck
            break

    result: dict[str, Any] = {
        "variable": session.variable,
        "survey": session.survey,
        "requests": _requests_of(runner) - base_requests,
        "spend": session.spend(),
    }
    if session.card is not None:
        session.watch.finish("succeeded", None)
        card = session.card
        card['provenance']['spend'] = session.spend()
        result["status"] = STATE_PENDING
        result["card"] = card
        if cards_dir is not None:
            import fidelity  # noqa: PLC0415

            card_mod.check_card(card)
            path = revisions.succeed(cards_dir, attempt, card)
            result["path"] = _durable(str(path))
        result["sentence"] = _durable(
            f"{session.variable}: the card is saved pending review"
            + (f" at {result.get('path')}" if result.get("path") else "")
            + ".")
        return result

    reason = session.failed_reason or reason or "the session ended " \
        "without an accepted card"
    session.watch.finish(STATE_FAILED, reason)
    card = failed_card(session, reason)
    result["status"] = STATE_FAILED
    result["reason"] = reason
    result["card"] = card
    if cards_dir is not None:
        path = revisions.fail(cards_dir, attempt, card)
        if failed_dir is not None:
            folder = Path(failed_dir)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{session.variable}.json").write_text(
                json.dumps(card, indent=2, default=str) + "\n", encoding="utf-8")
        result["path"] = _durable(str(path))
    result["sentence"] = _durable(
        f"{session.variable}: the agent failed ({reason})"
        + (f"; the card is at {result.get('path')}"
           if result.get("path") else "") + ".")
    return result


# ---------------------------------------------------------------------------
# the command line: one variable, behind a typed yes
# ---------------------------------------------------------------------------


def consent_lines(variable: str, survey_id: str) -> list[str]:
    """The three lines of the billable box (the mock, section 18). The
    session has no request, turn or time budget (the owner's rule,
    2026-09-23), and the box says so in plain words."""
    return [
        "The model reads the names, the counts and the cited questions.",
        "It can open questionnaire pages. It reads no data row.",
        "It has no time limit. It saves one card for your review.",
    ]


def _has_current_card(cards_dir: Path | str, variable: str) -> bool:
    """True when the variable has a saved card that is still its current
    revision. A step that refuses before its first model call keeps it."""
    import revisions  # noqa: PLC0415

    try:
        current = revisions.current_status(cards_dir, variable)
    except Exception:  # noqa: BLE001 - an unreadable record is no card
        return False
    return (bool(current) and current.get("status") == "succeeded"
            and (Path(cards_dir) / f"{variable}.json").is_file())


def _position(candidate_packet: Any, variable: str
              ) -> tuple[str, int | None, int | None]:
    """The section name, the place of the variable in its source list
    and the size of the list. The pilot codes the variables in this
    order, so "1 of 23" matches the pilot's count."""
    import child_screen  # noqa: PLC0415

    packet = candidate_packet if isinstance(candidate_packet, dict) else {}
    entries = packet.get("entries")
    names = sorted(entries) if isinstance(entries, dict) else []
    section = child_screen.section_words(packet.get("section") or "")
    if variable in names:
        return section, names.index(variable) + 1, len(names)
    return section, None, len(names) or None


# ---------------------------------------------------------------------------
# the tries of the pilot
# ---------------------------------------------------------------------------
#
# The pilot gives a variable 2 tries (GLD_TRY 1, then 2), and the t key
# of the section stop gives it 1 more try (GLD_TRY 1 again). A try
# that ends with no card prints no line when the pilot tries once more.
# The last try prints the one line of the variable (the mock, 9.1):
# "✗ unitwage  86 of 105  no card after 2 tries · 4:12 · 31 model
# calls", with the time and the model calls of both tries.


def _earlier_try(cards_dir: Path | str, variable: str
                 ) -> dict[str, Any] | None:
    """The failed try of ``variable`` in this run of the pilot, or None.

    The step reads it before its own try begins. A failed attempt that
    started at or after the start of the run is a try of this run: try
    1 before try 2, or the tries before the t key. The record gives the
    attempt id and the start and the end of the attempt (UTC). It is
    value-free.
    """
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415
    import revisions  # noqa: PLC0415

    try:
        current = revisions.current_status(cards_dir, variable)
    except Exception:  # noqa: BLE001 - an unreadable record is no try
        return None
    if not isinstance(current, dict) or current.get("status") != "failed":
        return None
    started = child_screen.parse_utc(current.get("started_at"))
    run = child_screen.parse_utc(progress.run_started_utc())
    if started is None or run is None or started < run:
        return None
    return {"attempt_id": str(current.get("attempt_id") or ""),
            "started": started,
            "finished": child_screen.parse_utc(current.get("finished_at"))}


def _tries(cards_dir: Path | str | None, variable: str) -> dict[str, Any]:
    """The try facts of this step: ``try`` (GLD_TRY, None by hand),
    ``more_tries`` (the pilot tries once more after a failure) and
    ``earlier`` (the failed try of this run before this one). With no
    ``cards_dir`` the step knows no earlier try."""
    import child_screen  # noqa: PLC0415

    try_number = child_screen.env_try()
    earlier = (_earlier_try(cards_dir, variable)
               if try_number and cards_dir is not None else None)
    return {"try": try_number,
            "more_tries": try_number == 1 and earlier is None,
            "earlier": earlier}


def _whole_cost(cards_dir: Path | str, variable: str,
                earlier: dict[str, Any], seconds: float | None,
                calls: int | None, tokens: int | None
                ) -> tuple[float | None, int | None, int | None]:
    """The time, the model calls and the tokens of both tries.

    The calls and the tokens of try 1 come from its request-log records
    (by its attempt id). The time comes from GLD_TRY_STARTED when the
    pilot sets it. Otherwise it adds the time of the attempt of try 1 to
    the time of this try; that sum leaves out the load of the survey
    data in try 1. A missing number stays missing.
    """
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415
    from datetime import datetime, timezone  # noqa: PLC0415

    work = Path(cards_dir).parent
    try:
        records = [record for record in progress.request_records(
                       work, progress.utc_text(earlier["started"]),
                       step="variable", variable=variable)
                   if record.get("attempt_id") == earlier["attempt_id"]]
    except Exception:  # noqa: BLE001 - a missing number is left out
        records = []
    before_calls = len(records)
    before_tokens: int | None = None
    for record in records:
        for key in ("input_tokens", "output_tokens"):
            number = record.get(key)
            if isinstance(number, int) and not isinstance(number, bool):
                before_tokens = (before_tokens or 0) + number
    if calls is not None or before_calls:
        calls = (calls or 0) + before_calls
    if tokens is not None or before_tokens is not None:
        tokens = (tokens or 0) + (before_tokens or 0)
    now = datetime.now(timezone.utc)
    first = child_screen.try_started()
    if first is not None and first <= now:
        whole = (now - first).total_seconds()
        seconds = max(whole, seconds or 0.0)
    elif seconds is not None and earlier.get("finished") is not None:
        seconds += max((earlier["finished"]
                        - earlier["started"]).total_seconds(), 0.0)
    return seconds, calls, tokens


def run_step(survey_dir: Path | str, variable: str, *,
             gld_schema: Path | str, candidates: Path | str,
             run_flag: bool | None = None, runner=None,
             ask=None, started: float | None = None) -> dict[str, Any]:
    """The whole step for one variable, for the laptop trial.

    ``run_flag`` carries the command line: None asks the person for the
    typed yes, True is the consent of a run with no person, and False
    refuses and makes no call. ``runner`` and ``ask`` exist for the
    tests; the command line passes neither.

    Inside the pilot the step prints no box: it draws its live lines
    ("weight · testing Stata code · call 3 · 0:41" under the run line)
    and ``variable_result_lines`` prints its one result line. The
    result carries the place of the variable, the time, the model
    calls and the tokens of the session (a missing number is None).
    It also carries the try facts of the pilot (``_tries``). On try 2
    the time, the model calls and the tokens cover both tries.

    The live lines start before the step reads its inputs ("weight ·
    loading the survey data · 0:03"), so the screen shows the step
    from its start. ``started`` is the start of the clock: the command
    line gives the time when the process began, so the time covers
    the whole child. After a typed yes the clock starts at the yes,
    because the time that a person takes to answer is not work.
    """
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    survey = Path(survey_dir)
    import execution_context as execution_mod
    import revisions
    paths = execution_mod.default_paths(survey)
    paths.update(gld_schema=Path(gld_schema), candidates=Path(candidates))

    if run_flag is False:
        return {"status": "refused", "variable": variable,
                "sentence": "--no-run was given: no model call was made."}

    # The try facts are read before this try begins, so the failed try
    # 1 of this run is still the current attempt of the variable.
    tries = _tries(paths["cards_dir"], variable)
    try_number, earlier = tries["try"], tries["earlier"]
    try_facts = {"try": try_number, "more_tries": tries["more_tries"],
                 "earlier_try": earlier is not None}

    # Preflight before asking for billable-call consent. A Step-6 candidates
    # file is authoritative only through its succeeded current pointer, and
    # neither the section model nor --run may waive the human critical gate.
    try:
        candidate_packet = json.loads(Path(paths["candidates"]).read_text(
            encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "blocked", "variable": variable,
                "sentence": f"the candidates file is unreadable: {exc}",
                "reason": f"the candidates file is unreadable: {exc}",
                **try_facts}
    section_name, position, of = _position(candidate_packet, variable)
    place = {"variable": variable, "section_name": section_name,
             "position": position, "of": of}
    import section_agent  # noqa: PLC0415

    def refusal(reason: str, error: BaseException | None = None
                ) -> dict[str, Any]:
        """The result of a step that stopped before its first model
        call. It writes no revision, so the current card stays current.
        The plain lines name the problem and the action (the mock, 14.3
        and 14.5). Inside the pilot the step writes them to the stop
        file (GLD_STOP_FILE), and the pilot prints them in its stop
        block. The recorded reason stays off the screen."""
        lines = child_screen.reason_lines(
            reason, error=error, section_name=section_name or None,
            candidates=paths["candidates"], variable=variable)
        recorded = progress.record_stop(
            [child_screen.stopped_head(variable, _has_current_card(
                paths["cards_dir"], variable)), *lines])
        first = next((line for line in lines if isinstance(line, str)),
                     reason)
        return {"status": "blocked", **place, "sentence": first,
                "reason": reason, "lines": lines,
                "stop_recorded": recorded}

    def preflight() -> dict[str, Any] | None:
        try:
            section_agent.validate_generated_candidates(
                survey, paths["candidates"], paths["gld_schema"])
        except ValueError as exc:
            return refusal(f"the section-agent preflight refused: {exc}",
                           exc)
        return None

    lines = consent_lines(variable, survey.name)
    screen = child_screen.Screen()
    quiet = progress.quiet()
    if run_flag is None:
        # A person is asked only when the step can run.
        refused = preflight()
        if refused is not None:
            return refused
        screen.box(f"code the variable {variable}", lines)
        answer = screen.ask("Type yes to run it (Enter skips): ", ask)
        if not child_screen.is_yes(answer):
            return {"status": "declined", **place, "sentence":
                    "You said no. The step made no model call."}
        started = None
    elif not quiet:
        screen.box(f"code the variable {variable}", lines)
        screen.dim("You gave --run, so the step runs without a question.")
    if not quiet:
        screen.running(f"Now coding {variable} (one model session)...")

    where = (f"{section_name} {position} of {of}"
             if position is not None and of else None)

    def task(live) -> list[str]:
        return [variable,
                f"try {try_number}" if try_number and try_number > 1
                else None,
                live.action,
                None if live.setup else f"call {max(live.calls, 1)}",
                live.clock()]

    live = child_screen.Live(screen, task, survey=survey, where=where,
                             started=started, action=child_screen.SETUP)

    def cost(result: dict[str, Any]) -> dict[str, Any]:
        requests = result.get("requests")
        calls = requests if requests else (live.calls or None)
        seconds, tokens = live.elapsed(), live.tokens
        if try_number == 2 and earlier is not None:
            # Try 1 printed no line, so this line is the one line of
            # the variable. It gives the cost of both tries.
            seconds, calls, tokens = _whole_cost(
                paths["cards_dir"], variable, earlier, seconds, calls,
                tokens)
        return {**place, "seconds": seconds, "calls": calls,
                "tokens": tokens, **try_facts}

    # The live lines start before the inputs are read. The load of the
    # survey data can take many seconds, and the screen shows it.
    live.start()
    if run_flag is not None:
        try:
            refused = preflight()
        except BaseException:
            # An error that the preflight does not know ends the live
            # lines first, so its text does not print over them.
            live.finish()
            raise
        if refused is not None:
            live.finish()
            return {**refused, **cost({})}

    # The attempt begins after the session is built, so revisions.begin
    # receives the same input revision the card's provenance records
    # and attempt.json matches the card.
    attempt = None
    try:
        context = execution_mod.load(survey, cards_dir=paths["cards_dir"], target=variable)
        paths["execution_context"] = context
        # Every reader goes through the one loader, so a survey with
        # several questionnaires binds every encoded document.
        import question_index as qindex
        index_files = qindex.index_files(paths["question_index"])
        indexes = qindex.load_indexes(paths["question_index"])
        if not indexes:
            raise ValueError("encode the questionnaire before coding variables")
        documents: dict[str, Path] = {}
        for slug, index in indexes.items():
            document = Path(str(index.get("document") or ""))
            if index.get("unread_pages") or not document.is_file():
                raise ValueError("finish encoding the questionnaire before coding variables")
            if index.get("source_fingerprint") != qindex.source_fingerprint(document):
                raise ValueError("the questionnaire index is stale or unversioned; re-encode with --replace-index")
            documents[slug] = document
        # Bind the assembled snapshot, candidate opinion, and questionnaires.
        # The receipt is persisted with the card, so every path goes
        # through the durable-path helper.
        context.receipt["questionnaire"] = {
            slug: {"path": _durable(str(index_files[slug])),
                   **execution_mod.file_fingerprint(index_files[slug])}
            for slug in sorted(indexes)}
        context.receipt["questionnaire_pdf"] = {
            slug: {"path": _durable(str(documents[slug])),
                   **execution_mod.file_fingerprint(documents[slug])}
            for slug in sorted(documents)}
        context.receipt["candidates"] = {"path": _durable(str(paths["candidates"])),
                                        **execution_mod.file_fingerprint(paths["candidates"])}
        for input_path in (*index_files.values(), paths["candidates"],
                           *documents.values()):
            context._fingerprints[str(input_path)] = execution_mod.file_fingerprint(input_path)
        context.receipt["input_revision"] = revisions.fingerprint(
            {key: value for key, value in context.receipt.items() if key != "input_revision"})
        brief = brief_mod.build_brief(variable, paths)
        session = VariableSession(brief, context.reader,
                                  question_index=indexes,
                                  execution_context=context,
                                  survey_dir=survey,
                                  benchmark_cards_dir=paths["cards_dir"])
        attempt = revisions.begin(paths["cards_dir"], variable,
                                  session.input_revision)
        session.watch.log = request_log.RequestLog(
            survey, step="variable", section=session.section or None,
            variable=variable, attempt_id=attempt["attempt_id"])
        child_screen.follow(session.watch, live)
        if runner is None:
            runner = build_runner("company", TOOL_SCHEMAS, session.dispatch)
        live.model_starts()
        try:
            result = run_variable_agent(brief, context.reader, runner,
                                        session=session,
                                        cards_dir=paths["cards_dir"],
                                        attempt=attempt)
        finally:
            live.finish()
        result["consent"] = lines
        result.update(cost(result))
        return result
    except Exception as exc:
        live.finish()
        reason = f"the variable run could not finish: {type(exc).__name__}: {exc}"
        if attempt is None:
            # The step stopped before the attempt began, so before its
            # first model call. It writes no revision: an approved card
            # stays current and stays in the history (the owner's rule of
            # 2026-09-25). A refused input would refuse again, so the
            # lines name the problem and the action.
            return {**refusal(reason, exc), **cost({})}
        failure = {"survey": survey.name, "section": "setup", "variable": variable,
                   "review": {"state": STATE_FAILED, "history": [],
                              "approved_by": None, "approved_at": None},
                   "reason": reason}
        current = revisions.current_status(paths["cards_dir"], variable)
        if current and current.get("attempt_id") == attempt["attempt_id"] and current.get("status") == "running":
            path = revisions.fail(paths["cards_dir"], attempt, failure)
        else:
            path = None
        return {"status": STATE_FAILED, "card": failure, "reason": reason,
                "path": str(path) if path else None, "consent": lines,
                "sentence": reason, **cost({})}


def no_connection_result(variable: str, candidates: Path | str,
                         survey: Path | str | None = None
                         ) -> dict[str, Any]:
    """The result of a step on a machine with no team name: the place
    of the variable and the sentence of the mock. The step made no
    model call, so the result has no time and no count. ``survey``
    lets the step find a failed try of this run (``_tries``)."""
    import child_screen  # noqa: PLC0415

    try:
        packet = json.loads(Path(candidates).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        packet = {}
    section_name, position, of = _position(packet, variable)
    cards_dir = None
    if survey is not None:
        try:
            import execution_context  # noqa: PLC0415

            cards_dir = execution_context.default_paths(
                Path(survey))["cards_dir"]
        except Exception:  # noqa: BLE001 - no earlier try is known then
            cards_dir = None
    tries = _tries(cards_dir, variable)
    return {"status": "blocked", "variable": variable,
            "section_name": section_name, "position": position, "of": of,
            "try": tries["try"], "more_tries": tries["more_tries"],
            "earlier_try": tries["earlier"] is not None,
            "reason": child_screen.NO_CONNECTION,
            "sentence": child_screen.NO_CONNECTION}


def variable_result_lines(result: dict[str, Any], screen: Any, *,
                          quiet: bool | None = None,
                          survey: Path | str | None = None) -> None:
    """The one result line of a variable, in the words of the mock.

    "✓ countrycode          1 of 23   [ H ]   0:38 · 4 model calls". A
    variable with no card gets a red line and the measured reason on
    the next line. A try with no card after which the pilot tries once
    more prints nothing; the last try prints the line of the variable.
    The plain form reads "ok    survey 1 of 23:
    countrycode, case H (0:38, 4 model calls) [run 6%]". ``survey``
    adds the run percentage to the plain line inside the pilot.
    """
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    if quiet is None:
        quiet = progress.quiet()
    status = result.get("status")
    variable = str(result.get("variable") or "")
    section = str(result.get("section_name") or "")
    position, of = result.get("position"), result.get("of")
    place = (f"{position} of {of}" if position is not None and of else "")
    detail = child_screen.cost_parts(result.get("seconds"),
                                     result.get("calls"),
                                     result.get("tokens"))
    if status == "refused":
        screen.line("You gave --no-run. The step made no model call.")
        return
    if status == "declined":
        screen.dim("You said no. The step made no model call.")
        return

    def run_share() -> str:
        if survey is None or not quiet:
            return ""
        try:
            return f" [run {progress.Tasks(survey).percent()}%]"
        except Exception:  # noqa: BLE001 - a missing number is left out
            return ""

    if status == STATE_PENDING:
        case = str((result.get("card") or {}).get("case") or "?")
        if screen.styled:
            width = len(f"{of} of {of}") if of else len(place)
            head = variable.ljust(20) + " " + place.rjust(width) + "   "
            text = head + screen.c("dim", f"[ {case} ]".ljust(6) + "   "
                                   + " · ".join(detail))
            if detail and not screen.fits("✓ " + text):
                # A line wider than the window puts the time, the model
                # calls and the tokens on a second dim line.
                screen.mark("done", head + screen.c("dim", f"[ {case} ]"))
                screen.dim(" · ".join(detail), 4)
            else:
                screen.mark("done", text)
        else:
            head = f"{section} {place}: " if place else ""
            tail = f" ({', '.join(detail)})" if detail else ""
            screen.line(f"{screen.marks['done']:<6}{head}{variable}, case "
                        f"{case}{tail}{run_share()}")
        if not quiet and result.get("path"):
            screen.dim("The card is here: "
                       + child_screen.display_path(str(result["path"])), 4)
        return
    if result.get("more_tries"):
        # The pilot tries once more, and its live line shows "try 2".
        # The last try prints the one line of the variable, with the
        # time and the model calls of both tries (the mock, 9.1).
        return
    try_number = result.get("try")
    if status == "blocked":
        words = "not coded"
    elif try_number == 2:
        words = "no card after 2 tries"
    elif try_number == 1 and result.get("earlier_try"):
        # The t key of the section stop gives the variable 1 more try.
        words = "no card after 1 more try"
    else:
        words = "no card"
    if screen.styled:
        width = len(f"{of} of {of}") if of else len(place)
        text = (variable.ljust(20) + " " + place.rjust(width) + "   "
                + screen.c("r", words))
        screen.mark("fail", text, detail=detail)
    else:
        head = f"{section} {place}: " if place else ""
        tail = f" ({', '.join(detail)})" if detail else ""
        screen.line(f"{screen.marks['fail']:<6}{head}{variable}, {words}"
                    f"{tail}")
    if result.get("lines"):
        # A step that stopped before its first model call: the plain
        # lines of the problem and the action. Inside the pilot the
        # pilot prints them in its stop block.
        if quiet and result.get("stop_recorded"):
            return
        child_screen.print_lines(screen, result["lines"], 4)
        return
    reason = str(result.get("reason") or result.get("sentence") or "")
    sentence = child_screen.session_sentence(reason, variable=variable)
    child_screen.print_lines(
        screen, [sentence or (reason[:1].upper() + reason[1:])], 4)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder")
    parser.add_argument("variable", help="the one GLD variable to code")
    parser.add_argument("--gld-schema", type=Path, required=True,
                        help="the GLD Schema folder with the VAR pages")
    parser.add_argument("--candidates", type=Path, required=True,
                        help="the section's candidates file")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run", dest="run", action="store_true",
                       default=None,
                       help="the consent for a run with no person; the "
                            "calls are billable")
    group.add_argument("--no-run", dest="run", action="store_false",
                       help="refuse and exit; no model call is made")
    args = parser.parse_args()
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    if args.run is not False:
        readiness = str(CODES / "readiness")
        if readiness not in sys.path:
            sys.path.insert(0, readiness)
        import wb_auth  # noqa: PLC0415

        if not wb_auth.team_name():
            if not progress.quiet():
                sys.exit(wb_auth.NO_TEAM_SENTENCE)
            # Inside the pilot the step prints its one result line in
            # the words of the mock, and makes no model call.
            variable_result_lines(no_connection_result(
                args.variable, args.candidates, args.survey_dir),
                child_screen.Screen(), survey=args.survey_dir)
            sys.exit(1)

    result = run_step(args.survey_dir, args.variable,
                      gld_schema=args.gld_schema,
                      candidates=args.candidates, run_flag=args.run,
                      started=CHILD_STARTED)

    variable_result_lines(result, child_screen.Screen(),
                          survey=args.survey_dir)
    if result.get("status") in ("refused", "declined", "blocked", STATE_FAILED):
        sys.exit(1)


if __name__ == "__main__":
    import child_screen  # noqa: E402

    child_screen.guarded(main)

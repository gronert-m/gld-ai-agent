"""The bounded agent session that finds one unique ID key per dataset.

A key is the set of columns that identifies a row. Nothing in the file
says which columns those are, and the answer differs from survey to
survey: one country keys a person by the household serial and the roster
line, another needs the sampling unit in front of both because the
household serial only counts inside a cluster. A rule cannot guess it.
Measuring can prove it.

So the work is split three ways.

  * The MODEL chooses the candidates. The opening message shows it every
    variable of every dataset: the name, the label, the storage type,
    whether the values are whole numbers, the distinct count, the missing
    count and the value labels. That is metadata. The model submits, per
    dataset, its IDENTIFICATION UNIVERSE with ``submit_universe``: the
    variables that identify or locate a record in the sample design, each
    with a role and a one-line reason, and its TEST PLAN: the key sets it
    plans to test, in order, and why. No word list chooses or filters a
    candidate, and no rule fills in a dataset the model skipped.
  * The model proposes a key inside that universe, with a reason, and the
    CODE measures it. The model never sees a data value: it proposes
    columns by name and reads back counts. When a key repeats, the model
    asks ``explain_duplicates`` why, and reasons again.
  * The code reads the names, the labels, the roles and the categories as
    FLAGS (``key_columns``). A flag never stops a column. A key that keeps
    a flagged column needs the model's one-sentence reason for each flag
    (``submit_key``'s ``flag_reasons``), and the record keeps both. Only
    MEASURED FACTS block: a key that repeats is recorded as not unique, a
    join that would be m:m or whose sides share no value is never made,
    and a column with fractional values is never a key column. A person
    can lift that last block through ``overrides``, a set of (dataset,
    column) pairs, and every place that uses one marks it "person's
    decision".

The session keeps the PATH of each dataset: every attempt in order, with
the tool, the columns, the model's reason, the flags and the outcome in
counts. A refused attempt is part of the path. ``path_lines`` and
``universe_lines`` render a record for the report.

The session is bounded four ways, because an agent that cannot finish
must not be able to spend without end:

  * at most 40 model requests,
  * at most 120 key measurements, where each measure_key and each
    explain_duplicates call counts one,
  * a wall-clock deadline,
  * a stop as soon as every dataset has a key.

The universe comes from the model's own turns in the same session, so it
adds no paid call.

A dataset the agent cannot solve does not stop the rest. Its record says
what was tried and what the duplicates were, and the plan leaves it out
with that reason. The record's status says exactly what happened:

  * unique_primary_key_found: the submitted key identifies every row;
  * candidates_measured_not_unique: keys were measured and none of them
    identifies every row;
  * no_universe_from_model: the model was unavailable, or it submitted
    no identification universe for the dataset, so the key step stopped
    there and no rule filled in;
  * no_allowed_candidate: the model's universe holds no column a key may
    use, because it is empty or a block stops every column of it;
  * candidates_not_measured: usable universe columns exist, and the agent
    measured none of them.

The keys identify rows. The LINKS connect datasets, and they are a
separate question. ``find_links`` proposes them in code, after the
session, from the universe of each dataset, the roles the model gave its
columns, the classification and the mappings the survey's own do-files
document. ``key_tools.measure_link`` then confirms or rejects each one
from the data. A value overlap alone never proposes a link.

The session runs on the chat loop the readiness agent uses,
``readiness_chat.build_runner``, so there is one implementation of each
provider protocol in the repo and this step does not grow a second one.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import key_columns
import key_tools

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

# The caps. Angelo's numbers.
MAX_REQUESTS = 40
MAX_MEASUREMENTS = 120
DEADLINE_SECONDS = 600
# How many requests one turn can carry. It mirrors
# readiness_chat.MAX_TOOL_ROUNDS, because the request cap is checked
# BEFORE a turn and the turn that crosses it can still run its rounds
# out. The consent box states the sum, so the number a person approves
# is the worst case and not the comfortable case. A test holds the two
# constants together.
MAX_TOOL_ROUNDS_PER_TURN = 24
# A belt on top of the request cap. One turn can drive many tool rounds,
# so a session that makes no progress must also run out of turns.
MAX_TURNS = 12
# Two turns in a row that submit nothing and measure nothing end the
# session. Asking a third time buys the same silence at the same price.
MAX_IDLE_TURNS = 2
# A dataset whose every universe column was stopped keeps this many
# refusals in its record, so the note can say why without listing a wide
# universe whole.
MAX_REFUSALS_KEPT = 10
# How long one reason in the universe may be. One line.
MAX_REASON = 200
# What the path and the record say when the model gave no reason. Old
# callers and the fake runners may leave the reason out.
NO_REASON = "no reason given"
# How many key sets one test plan keeps.
MAX_PLAN_ENTRIES = 12

SYSTEM = """You find the unique ID key of each dataset in one survey.

1. THE IDENTIFICATION UNIVERSE. The opening message shows every variable
   of every dataset: the name, the label, the storage type, whether the
   values are whole numbers, the distinct count, the missing count and
   the category texts. You never see a data value and you never need one.
   Call submit_universe once per dataset with the variables that identify
   or locate a record in the sample design: the sampling unit, the
   stratum, the area type when the design uses it, the geography, the
   household serial, the interview or schedule number, the visit or the
   round, the period, and the person's line number. Add a code that joins
   the dataset to a lookup table of the survey. In a lookup table, the
   code that identifies its rows belongs to its universe. Give every
   variable a role and a one-line reason from its name, its label and its
   categories. Nothing else chooses these variables:
   no word list fills in a dataset you skip.

2. THE TEST PLAN. With the universe, give test_plan: the key sets you
   plan to test, in order, and why. Put first the smallest set that the
   design says identifies a row.

3. THE KEY. A key is the smallest set of universe columns whose
   combination appears at most once per row. You propose a key, the code
   measures it, and you read back counts. Give a reason with every
   measure_key and explain_duplicates call: why the set is worth testing,
   or what the last result taught you.

How to work:

1. Submit the universe and the test plan of every dataset first.
2. Propose the first set of the plan, measure it, and read the counts.
3. When the key repeats, call explain_duplicates on it
   before you guess the next column. Reason about why the rows repeat,
   then measure again.
   A household file usually keys on the household serial, sometimes with
   the sampling unit in front of it. A person file usually needs the
   roster line number as well. A file delivered in slices usually needs
   the period column too.
4. Stop when the key is unique. A column that changes nothing makes a
   worse key: it will not merge against a file that does not carry it.
5. Call submit_key for EVERY dataset, also when no key is unique: the
   best key and its duplicates are worth more than nothing.

FLAGS AND BLOCKS. The rule in the opening message lists them. A flag is
advice and never stops a column. Test the design variables first. When a
design variable and a flagged column both make the key unique, keep the
design variable. When you keep a flagged column in a key, give one
sentence for it in the flag_reasons of submit_key. Only measured facts
block.

A lookup, a crosswalk or an aggregate table is keyed on its code: a
geography, industry, occupation or education code, with no flag.

A column you left out of a universe cannot be measured. When the
duplicates show that the universe missed a variable, call
submit_universe again for that dataset with the whole list: the new list
replaces the old one.

compare_columns is for a column that two files both carry and that does
not match across them. It says whether one side is text and the other a
number, and whether one side keeps leading zeros. Give column_b when the
second file holds the same codes under another name.

You do not decide how two datasets connect: the code proposes the links
after you submit, from your universes, and it measures them.

Counts are the whole conversation. Do not ask for values, do not guess at
values, and do not describe what the data says. Say what you measured."""


# ---------------------------------------------------------------------------
# the tools
# ---------------------------------------------------------------------------


TOOL_SCHEMAS = [
    {
        "name": "submit_universe",
        "description": (
            "Submit the identification universe of one dataset: every "
            "variable that identifies or locates a record in the sample "
            "design, and every code that joins the dataset to a lookup "
            "table of the survey. Give each variable a role and a one-line "
            "reason drawn from its name, its label and its categories, and "
            "give the test plan: the key sets you plan to test, in order, "
            "and why. Submit an empty list when no variable of the dataset "
            "identifies a record. A new call for the same dataset replaces "
            "the old list. Keys are measured inside this list only."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string",
                            "description": "the dataset file name"},
                "variables": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "variable": {"type": "string",
                                         "description": "the variable name"},
                            "role": {"type": "string",
                                     "enum": list(key_columns.UNIVERSE_ROLES),
                                     "description": "what the variable is "
                                                    "in the sample design"},
                            "reason": {"type": "string",
                                       "description": "one line, from its "
                                                      "name, its label and "
                                                      "its categories"},
                        },
                        "required": ["variable", "role", "reason"],
                    },
                    "description": "the identification universe"},
                "test_plan": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "columns": {"type": "array",
                                        "items": {"type": "string"},
                                        "description": "one key set"},
                            "why": {"type": "string",
                                    "description": "one line: why the "
                                                   "design says this set "
                                                   "may identify a row"},
                        },
                        "required": ["columns", "why"],
                    },
                    "description": "the key sets you plan to test, in "
                                   "order, the smallest first"},
            },
            "required": ["dataset", "variables", "test_plan"],
        },
    },
    {
        "name": "measure_key",
        "description": (
            "Count the rows, the distinct combinations, the duplicate rows "
            "and the rows with a missing key value for one candidate key in "
            "one dataset. Returns counts and column types only, never a "
            "value, and the flags of the key columns. This is the only way "
            "to learn whether a key is unique."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string",
                            "description": "the dataset file name"},
                "columns": {"type": "array", "items": {"type": "string"},
                            "description": "the candidate key columns"},
                "reason": {"type": "string",
                           "description": "one line: why this set is worth "
                                          "testing, or what the last result "
                                          "taught you"},
            },
            "required": ["dataset", "columns", "reason"],
        },
    },
    {
        "name": "explain_duplicates",
        "description": (
            "Look into the duplicates one key leaves in one dataset. "
            "Returns the sizes of the duplicate groups, how many duplicate "
            "rows repeat another row whole (a record to drop, which no "
            "column can split), how many share the key only because a key "
            "column is missing or blank in them, which universe column not "
            "in the key yet would split the rest (in how many groups it "
            "varies and how many duplicates would remain, best first, at "
            "most 10), and in how many sampling units the duplicates sit. "
            "It names the flags of the columns. Counts only, never a value. "
            "It counts as one measurement."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string",
                            "description": "the dataset file name"},
                "key": {"type": "array", "items": {"type": "string"},
                        "description": "the key that leaves duplicates"},
                "reason": {"type": "string",
                           "description": "one line: what you want to learn "
                                          "about these duplicates"},
            },
            "required": ["dataset", "key", "reason"],
        },
    },
    {
        "name": "compare_columns",
        "description": (
            "Compare one column across two datasets, under one name or "
            "under two names (column in file_a, column_b in file_b). "
            "Returns the type on each side, whether one side is text and "
            "the other a number, whether one side carries leading zeros, "
            "how many distinct values the two sides share, and the flags "
            "of the two columns. Counts only, never a value."),
        "input_schema": {
            "type": "object",
            "properties": {
                "file_a": {"type": "string"},
                "file_b": {"type": "string"},
                "column": {"type": "string",
                           "description": "the column in file_a"},
                "column_b": {"type": "string",
                             "description": "the column in file_b, when "
                                            "it has another name"},
            },
            "required": ["file_a", "file_b", "column"],
        },
    },
    {
        "name": "submit_key",
        "description": (
            "Submit the key for one dataset. Submit an empty column list "
            "when no key of universe columns can identify a row. The code "
            "measures the key again before it records it, so the counts in "
            "the answer are the measured ones. A key that keeps a flagged "
            "column needs one sentence for that column in flag_reasons, or "
            "the code refuses it and names the flag."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string"},
                "columns": {"type": "array", "items": {"type": "string"}},
                "level": {"type": "string",
                          "enum": list(key_columns.LEVELS),
                          "description": "what one row of the dataset is"},
                "note": {"type": "string",
                         "description": "one sentence on what the key means, "
                                        "optional"},
                "flag_reasons": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "for each flagged column you keep, the "
                                   "column name and one sentence on why it "
                                   "belongs in the key"},
            },
            "required": ["dataset", "columns", "level"],
        },
    },
]


# What a dataset's key record says happened. Five words, and the plan and
# the screen read them. None of them claims a measurement nobody made. A
# key that repeats is recorded as candidates_measured_not_unique, never
# as a key: that is the first of the measured blocks.
UNIQUE_KEY = "unique_primary_key_found"
NOT_UNIQUE = "candidates_measured_not_unique"
NO_UNIVERSE = "no_universe_from_model"
NO_CANDIDATE = "no_allowed_candidate"
NOT_MEASURED = "candidates_not_measured"
KEY_STATUSES = (UNIQUE_KEY, NOT_UNIQUE, NO_UNIVERSE, NO_CANDIDATE,
                NOT_MEASURED)

# Where one entry of a universe comes from. The model names the universe.
# A person's decision can add a column the model left out, and it lifts
# the block on fractional values. No rule adds an entry.
FROM_MODEL = "model"
FROM_PERSON = "person"

# What a proposed link says happened. unsafe_many_to_many and
# no_value_overlap are measured blocks: such a join is never made.
NAMES_DIFFER = "join_key_names_differ"
NAMES_MATCH = "join_key_names_match"
NO_OVERLAP = "no_value_overlap"
MANY_TO_MANY = "unsafe_many_to_many"
USING_NOT_UNIQUE = "using_side_not_unique"
NEEDS_EVIDENCE = "needs_mapping_evidence"
CONFIRMED_LINKS = frozenset({NAMES_DIFFER, NAMES_MATCH})

# The records the key step wrote before these words existed.
_OLD_STATUS = {"unique": UNIQUE_KEY, "duplicates_left": NOT_UNIQUE}


def key_status(record: dict | None) -> str:
    """The status of one key record, in today's words.

    A record from before these words said "no_key_found" for two things.
    Its list of rejected keys tells them apart: a measured key that was
    not unique, or no measurement at all.
    """
    if not record:
        return NOT_MEASURED
    status = str(record.get("status") or "")
    if status == "no_key_found":
        return NOT_UNIQUE if record.get("rejected") else NOT_MEASURED
    return _OLD_STATUS.get(status, status or NOT_MEASURED)


def override_pairs(overrides) -> set[tuple[str, str]]:
    """The person's decisions as a set of (dataset, column) pairs.

    Accepts pairs, two-item lists, or ``{"dataset", "column"}`` dicts, so
    a caller can hand over what a chat or a file stored. Anything else is
    left out.
    """
    pairs: set[tuple[str, str]] = set()
    for item in overrides or ():
        if isinstance(item, dict):
            dataset, column = item.get("dataset"), item.get("column")
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            dataset, column = item
        else:
            continue
        if dataset and column:
            pairs.add((str(dataset), str(column)))
    return pairs


def _one_line(text: Any, limit: int = MAX_REASON) -> str:
    """One line of the model's text, cut to ``limit`` characters."""
    return " ".join(str(text or "").split())[:limit]


def _first_line(text: str) -> str:
    """The first paragraph of an answer, for the path."""
    return str(text or "").split("\n\n", 1)[0].strip().rstrip(".")


def _flag_reason_map(flag_reasons) -> dict[str, str]:
    """The model's flag reasons as {column: sentence}.

    Accepts an object from column to sentence, or a list of
    ``{"column", "reason"}`` entries. An empty sentence is no reason.
    """
    out: dict[str, str] = {}
    if isinstance(flag_reasons, dict):
        items = flag_reasons.items()
    elif isinstance(flag_reasons, list):
        items = [(entry.get("column"), entry.get("reason"))
                 for entry in flag_reasons if isinstance(entry, dict)]
    else:
        items = []
    for column, sentence in items:
        said = _one_line(sentence)
        if column and said:
            out[str(column)] = said
    return out


class KeySession:
    """One survey's key work: the universes, the measurements, the caps.

    The session owns every rule the agent cannot be trusted with. It
    measures only columns of the universe the model submitted, it refuses
    a column a measured fact blocks unless a person lifted that block, it
    counts the measurements against the cap, and it measures a submitted
    key itself rather than believing the numbers in the submission. It
    reads the flags of every column and asks the model for a reason for
    each flag a submitted key keeps. It keeps the path of each dataset.
    """

    def __init__(self, reader: key_tools.DatasetReader, datasets: list[str],
                 *, max_measurements: int = MAX_MEASUREMENTS,
                 deadline_seconds: float = DEADLINE_SECONDS,
                 clock=time.monotonic, roles: dict | None = None,
                 documented: dict | None = None,
                 overrides=None) -> None:
        self.reader = reader
        self.datasets = list(datasets)
        # The role of each dataset, from the classification, and the
        # documented partners of each column name, from the survey's
        # do-files. set_context fills them when the session is built
        # before the classification is read.
        self.roles: dict[str, str] = dict(roles or {})
        self.documented: dict[str, list] = dict(documented or {})
        # The person's decisions: (dataset, column) pairs the block on
        # fractional values may not stop. set_overrides replaces them.
        self.overrides: set[tuple[str, str]] = override_pairs(overrides)
        self.max_measurements = int(max_measurements)
        self.deadline_seconds = float(deadline_seconds)
        self._clock = clock
        self.started = clock()
        # The model's universe of each dataset, in the order it named the
        # variables. A dataset the model never answered has no entry.
        self.universes: dict[str, list[dict[str, str]]] = {}
        # The model's test plan of each dataset: the key sets it plans to
        # test, in order, each with its reason.
        self.test_plans: dict[str, list[dict[str, Any]]] = {}
        self.universe_submissions = 0
        self.measurements: dict[str, list[dict]] = {n: [] for n in datasets}
        # The path of each dataset: every attempt in order, refused ones
        # included, with the model's reason and the outcome in counts.
        self.paths: dict[str, list[dict[str, Any]]] = {n: [] for n in datasets}
        self.submissions: dict[str, dict] = {}
        self.refusals: list[dict] = []
        self.measurement_count = 0
        self.tool_calls = 0
        # Set by run_key_agent so a tool can say when the model budget is
        # gone. The session cannot see the runner on its own.
        self.requests_left = lambda: 1

    def set_context(self, roles: dict | None = None,
                    documented: dict | None = None) -> None:
        """The dataset roles and the documented partners, set once."""
        if roles is not None:
            self.roles = dict(roles)
        if documented is not None:
            self.documented = dict(documented)

    def set_overrides(self, overrides) -> None:
        """The person's decisions, as (dataset, column) pairs."""
        self.overrides = override_pairs(overrides)

    def role(self, dataset: str) -> str:
        return self.roles.get(dataset, key_columns.OBSERVATIONAL)

    # -- the universe ------------------------------------------------------

    def has_universe(self, dataset: str) -> bool:
        return dataset in self.universes

    def _entries(self, dataset: str) -> list[dict[str, str]]:
        """The universe of one dataset, the person's additions included.

        A person's decision on a column the model left out adds it, with
        the source "person". A dataset with no universe from the model has
        none, whatever the person decided: the key step of that dataset
        stops with no_universe_from_model.
        """
        if dataset not in self.universes:
            return []
        entries = [dict(entry) for entry in self.universes[dataset]]
        named = {entry["variable"] for entry in entries}
        present = [name for name, _ in self.reader.columns(dataset)]
        for column in present:
            if (dataset, column) in self.overrides and column not in named:
                entries.append({"variable": column, "role": "",
                                "reason": key_columns.PERSON_DECISION,
                                "source": FROM_PERSON})
        order = {name: index for index, name in enumerate(present)}
        return sorted(entries, key=lambda e: order.get(e["variable"], 0))

    def _entry(self, dataset: str, column: str) -> dict[str, str] | None:
        for entry in self._entries(dataset):
            if entry["variable"] == column:
                return entry
        return None

    def universe_role(self, dataset: str, column: str) -> str:
        """The role the model gave one column, or ""."""
        return (self._entry(dataset, column) or {}).get("role", "")

    def _read_test_plan(self, dataset: str,
                        test_plan) -> tuple[list[dict[str, Any]], list[str]]:
        """(the test plan as the record keeps it, the problems with it).

        Each entry is ``{"columns": [...], "why": "..."}``. A plan given as
        one text becomes one entry with no columns. A column name that is
        not a variable of the dataset is left out and named. Names and
        the model's words only.
        """
        if test_plan is None:
            return [], []
        if isinstance(test_plan, str):
            test_plan = [{"columns": [], "why": test_plan}]
        if isinstance(test_plan, dict):
            test_plan = [test_plan]
        if not isinstance(test_plan, list):
            return [], ["the test plan is not a list of key sets"]
        present = {name for name, _ in self.reader.columns(dataset)}
        plan: list[dict[str, Any]] = []
        problems: list[str] = []
        for item in test_plan[:MAX_PLAN_ENTRIES]:
            if isinstance(item, str):
                item = {"columns": [], "why": item}
            if not isinstance(item, dict):
                continue
            columns = [str(c) for c in item.get("columns") or []
                       if isinstance(c, str)]
            unknown = [c for c in columns if c not in present]
            if unknown:
                problems.append("the test plan names " + ", ".join(unknown)
                                + f", which {dataset} does not hold")
            plan.append({"columns": [c for c in columns if c in present],
                         "why": _one_line(item.get("why")
                                          or item.get("reason"))
                         or NO_REASON})
        return plan, problems

    def submit_universe(self, dataset: str, variables,
                        test_plan=None) -> str:
        """Record the model's universe and test plan of one dataset.

        A new call replaces the old universe. A missing test plan keeps
        the old one, if there is one, and the answer asks for it.
        """
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        if not isinstance(variables, list):
            return ("submit_universe needs a list of variables, each with a "
                    "variable, a role and a reason.")
        present = {name for name, _ in self.reader.columns(dataset)}
        entries: list[dict[str, str]] = []
        problems: list[str] = []
        seen: set[str] = set()
        for item in variables:
            if not isinstance(item, dict):
                problems.append(f"{item!r} is not a variable with a role "
                                "and a reason")
                continue
            name = str(item.get("variable") or item.get("name") or "")
            role = " ".join(str(item.get("role") or "").lower().split())
            reason = " ".join(str(item.get("reason") or "").split())
            if name not in present:
                problems.append(f"{name!r} is not a variable of {dataset}")
                continue
            if name in seen:
                continue
            if role not in key_columns.UNIVERSE_ROLES:
                problems.append(f"{name}: the role {role!r} is not one of "
                                + ", ".join(key_columns.UNIVERSE_ROLES))
                continue
            if not reason:
                problems.append(f"{name}: give a one-line reason from its "
                                "name, its label and its categories")
                continue
            seen.add(name)
            entries.append({"variable": name, "role": role,
                            "reason": reason[:MAX_REASON],
                            "source": FROM_MODEL})
        if variables and not entries:
            return ("Nothing was recorded for " + dataset + ": "
                    + "; ".join(problems) + ". Call submit_universe again "
                    "with the whole list.")
        self.universes[dataset] = entries
        self.universe_submissions += 1
        plan, plan_problems = self._read_test_plan(dataset, test_plan)
        if test_plan is not None or dataset not in self.test_plans:
            self.test_plans[dataset] = plan
        problems += plan_problems
        lines = [f"recorded the identification universe of {dataset}: "
                 f"{len(entries)} variable(s)."]
        for entry in self._entries(dataset):
            lines.append(f"  {entry['variable']} [{entry['role'] or 'no role'}]"
                         + self._universe_mark(dataset, entry["variable"]))
        if self.test_plans.get(dataset):
            lines.append(("recorded" if test_plan is not None else "kept")
                         + " the test plan: "
                         f"{len(self.test_plans[dataset])} key set(s).")
        else:
            lines.append("No test plan was given. Give test_plan with the "
                         "universe: the key sets you plan to test, in "
                         "order, and why.")
        if problems:
            lines.append("Not recorded: " + "; ".join(problems) + ".")
        missing = [name for name in self.datasets
                   if name not in self.universes]
        lines.append("Still without a universe: " + ", ".join(missing) + "."
                     if missing else
                     "Every dataset has a universe. Measure keys inside it.")
        return "\n".join(lines)

    def _universe_mark(self, dataset: str, column: str) -> str:
        """What the answer to submit_universe says about one column."""
        found = self.decide(dataset, column)
        joins = self.decide(dataset, column, key_columns.JOIN_KEY)
        if found.person_decision or joins.person_decision:
            return f": {key_columns.PERSON_DECISION}"
        if not found.allowed:
            return f": never a key, {found.reason}"
        said = _unique_reasons(found.flags + joins.flags)
        return (": flag, " + "; flag, ".join(said)) if said else ""

    def universe_table(self, dataset: str) -> list[dict[str, Any]]:
        """The universe of one dataset as the record and the report hold it.

        One row per variable: the variable, the role and the reason the
        model gave, the source (model or person), the concept a link reads,
        whether it may be part of the primary key, whether it may join,
        the block that stops it, the flags the code reads, and the
        person's decision that lifted a block. Names, roles, reasons and
        flags only.
        """
        rows = []
        for entry in self._entries(dataset):
            column = entry["variable"]
            found = self.decide(dataset, column)
            joins = self.decide(dataset, column, key_columns.JOIN_KEY)
            blocked = ""
            if not found.allowed:
                blocked = found.reason
            elif not joins.allowed:
                blocked = joins.reason
            decided = ""
            if found.person_decision:
                decided = found.reason
            elif joins.person_decision:
                decided = joins.reason
            rows.append({
                "variable": column,
                "role": entry["role"],
                "reason": entry["reason"],
                "source": entry["source"],
                "concept": joins.concept or found.concept,
                "may_key": found.allowed,
                "may_join": joins.allowed,
                "block": blocked,
                "flags": _flag_dicts(found.flags + joins.flags),
                "person_decision": decided,
            })
        return rows

    # -- the candidates ----------------------------------------------------

    def decide(self, dataset: str, column: str,
               purpose: str = key_columns.PRIMARY_KEY):
        """What the session says about one column: the block, then the universe.

        The block comes first, so the model reads why a column can never
        be a key before it reads that the column is outside its universe.
        A column no block stops still needs a place in the universe. The
        flags travel with every answer and never stop a column.
        """
        entry = self._entry(dataset, column) or {}
        found = key_tools.decide_column(
            self.reader, dataset, column, purpose, self.role(dataset),
            self.documented.get(column), role=entry.get("role", ""),
            reason=entry.get("reason", ""),
            overridden=(dataset, column) in self.overrides)
        if not found.allowed:
            return found
        flagged = (f" (flag: {key_columns.flag_text(found)})"
                   if found.flags else "")
        if dataset not in self.universes:
            return found._replace(
                allowed=False, role="",
                reason="the model submitted no identification universe for "
                       f"{dataset}, so none of its columns may be measured"
                       + flagged)
        if not entry:
            return found._replace(
                allowed=False, role="",
                reason="it is not in the identification universe the model "
                       f"submitted for {dataset}" + flagged)
        return found

    def candidates(self, dataset: str) -> tuple[list, list]:
        """(the universe columns a primary key may use, the ones it may not).

        In the order of the file. A column outside the universe is in
        neither list: it was never a candidate. A flagged column is in the
        first list, with its flags.
        """
        allowed, refused = [], []
        for entry in self._entries(dataset):
            found = self.decide(dataset, entry["variable"])
            (allowed if found.allowed else refused).append(found)
        return allowed, refused

    def allowed_names(self, dataset: str) -> list[str]:
        return [d.column for d in self.candidates(dataset)[0]]

    def flagged(self, dataset: str, columns: list[str],
                purpose: str = key_columns.PRIMARY_KEY
                ) -> list[dict[str, Any]]:
        """The flagged columns among ``columns``, as the answers name them.

        ``[{"column", "flags": [reason, ...]}]``, in the order given. A
        column the dataset does not hold is left out.
        """
        present = {name for name, _ in self.reader.columns(dataset)}
        out = []
        for column in columns:
            if column not in present:
                continue
            found = self.decide(dataset, column, purpose)
            if found.flags:
                out.append({"column": column,
                            "flags": [flag.reason for flag in found.flags]})
        return out

    # -- the caps ----------------------------------------------------------

    def elapsed(self) -> float:
        return self._clock() - self.started

    def out_of_time(self) -> bool:
        return self.elapsed() >= self.deadline_seconds

    def out_of_measurements(self) -> bool:
        return self.measurement_count >= self.max_measurements

    def all_submitted(self) -> bool:
        return all(name in self.submissions for name in self.datasets)

    def open_datasets(self) -> list[str]:
        return [n for n in self.datasets if n not in self.submissions]

    def budget_note(self) -> str:
        """Why no more measuring is allowed, or "" while it is."""
        if self.out_of_measurements():
            return (f"The measurement cap of {self.max_measurements} is "
                    "reached. Submit the best key you already measured for "
                    "every dataset still open, and stop.")
        if self.out_of_time():
            return ("The time limit for this step is reached. Submit the "
                    "best key you already measured for every dataset still "
                    "open, and stop.")
        if self.requests_left() <= 0:
            return ("The model request cap is reached. Submit the best key "
                    "you already measured for every dataset still open, and "
                    "stop.")
        return ""

    # -- the guards --------------------------------------------------------

    def _check_dataset(self, name: str) -> str:
        if name not in self.datasets:
            return (f"{name!r} is not a dataset of this survey. The datasets "
                    "are: " + ", ".join(self.datasets) + ".")
        return ""

    def _check_columns(self, dataset: str, columns: list[str],
                       purpose: str = key_columns.PRIMARY_KEY) -> str:
        """The refusal for a proposed key, or "" when every column may be
        used. The refusal names the column, the reason, the rule, and the
        universe columns a key may use. A flag is never a refusal."""
        frame_columns = {name for name, _ in self.reader.columns(dataset)}
        unknown = [c for c in columns if c not in frame_columns]
        if unknown:
            return (f"{dataset} has no column named "
                    + ", ".join(sorted(unknown)) + ". The universe columns a "
                    "key may use here are: "
                    + (", ".join(self.allowed_names(dataset)) or "none")
                    + ".")
        if dataset not in self.universes:
            return (f"{dataset} has no identification universe yet. Read its "
                    "variables in the opening message and call "
                    "submit_universe for it first. Keys are measured inside "
                    "the universe only.")
        for column in columns:
            found = self.decide(dataset, column, purpose)
            if not found.allowed:
                self.refusals.append({"dataset": dataset, "column": column,
                                      "reason": found.reason})
                return (f"{column} is refused as a key column of {dataset}: "
                        f"{found.reason}.\n\n"
                        + key_columns.describe_rule()
                        + f"\n\nThe universe columns of {dataset} a key may "
                          "use: "
                        + (", ".join(self.allowed_names(dataset)) or "none")
                        + ".")
        return ""

    # -- the path ----------------------------------------------------------

    def _step(self, dataset: str, tool: str, columns: list[str],
              reason: str, outcome: str,
              flags: list[dict[str, Any]] | None = None) -> None:
        """One attempt on the path of one dataset. Names and counts only."""
        path = self.paths.setdefault(dataset, [])
        path.append({"step": len(path) + 1, "tool": tool,
                     "columns": list(columns),
                     "reason": _one_line(reason) or NO_REASON,
                     "flags": list(flags or []),
                     "outcome": _one_line(outcome, 600)})

    def path_of(self, dataset: str) -> list[dict[str, Any]]:
        """The path of one dataset so far, as the record keeps it."""
        return [dict(step) for step in self.paths.get(dataset, [])]

    def _path_flags(self, dataset: str,
                    columns: list[str]) -> list[dict[str, Any]]:
        """The flags of the key columns, for one step of the path."""
        return [{"column": row["column"], "flags": row["flags"]}
                for row in self.flagged(dataset, columns)]

    def _refused(self, dataset: str, tool: str, columns: list[str],
                 reason: str, answer: str) -> str:
        """Record a refused attempt on the path, and return the answer."""
        self._step(dataset, tool, columns, reason,
                   "refused: " + _first_line(answer),
                   self._path_flags(dataset, columns))
        return answer

    # -- the tools ---------------------------------------------------------

    def measure_key(self, dataset: str, columns: list[str],
                    reason: str = "") -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        columns = [str(c) for c in columns or []]
        if not columns:
            return self._refused(dataset, "measure_key", columns, reason,
                                 "measure_key needs at least one column.")
        problem = self._check_columns(dataset, columns)
        if problem:
            return self._refused(dataset, "measure_key", columns, reason,
                                 problem)
        stop = self.budget_note()
        if stop:
            return self._refused(dataset, "measure_key", columns, reason,
                                 stop)
        answer = key_tools.measure_key(self.reader, dataset, columns)
        self.measurement_count += 1
        self.measurements[dataset].append(answer)
        if not answer["unique"]:
            answer["duplicate_groups"] = key_tools.duplicate_groups(
                self.reader.frame(dataset), columns)
        flagged = self.flagged(dataset, columns)
        if flagged:
            answer["flagged_columns"] = flagged
            answer["flag_note"] = FLAG_NOTE
        answer["measurements_left"] = max(
            0, self.max_measurements - self.measurement_count)
        self._step(dataset, "measure_key", columns, reason,
                   measured_outcome(answer), self._path_flags(dataset,
                                                              columns))
        return json.dumps(answer, indent=2, default=str)

    def explain_duplicates(self, dataset: str, key: list[str],
                           reason: str = "") -> str:
        """Look into the duplicates of one key. One measurement."""
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        key = [str(c) for c in key or []]
        if not key:
            return self._refused(dataset, "explain_duplicates", key, reason,
                                 "explain_duplicates needs at least one key "
                                 "column.")
        problem = self._check_columns(dataset, key)
        if problem:
            return self._refused(dataset, "explain_duplicates", key, reason,
                                 problem)
        stop = self.budget_note()
        if stop:
            return self._refused(dataset, "explain_duplicates", key, reason,
                                 stop)
        answer = key_tools.explain_duplicates(
            self.reader, dataset, key, dataset_role=self.role(dataset),
            documented=self.documented,
            allowed=self.candidates(dataset)[0])
        self.measurement_count += 1
        if answer.get("flagged_columns"):
            answer["flag_note"] = FLAG_NOTE
        answer["measurements_left"] = max(
            0, self.max_measurements - self.measurement_count)
        self._step(dataset, "explain_duplicates", key, reason,
                   explained_outcome(answer), self._path_flags(dataset, key))
        return json.dumps(answer, indent=2, default=str)

    def compare_columns(self, file_a: str, file_b: str, column: str,
                        column_b: str = "") -> str:
        """One join column on each side. The flags are the join-key flags."""
        column_b = str(column_b or column)
        for name in (file_a, file_b):
            problem = self._check_dataset(name)
            if problem:
                return problem
        for name, one in ((file_a, column), (file_b, column_b)):
            problem = self._check_columns(name, [one], key_columns.JOIN_KEY)
            if problem:
                return problem
        answer = key_tools.compare_columns(self.reader, file_a, file_b,
                                           column, column_b)
        flagged = [dict(row, dataset=name) for name, one in
                   ((file_a, column), (file_b, column_b))
                   for row in self.flagged(name, [one], key_columns.JOIN_KEY)]
        if flagged:
            answer["flagged_columns"] = flagged
        return json.dumps(answer, indent=2, default=str)

    def submit_key(self, dataset: str, columns: list[str], level: str,
                   note: str = "", flag_reasons=None) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        columns = [str(c) for c in columns or []]
        reason = _one_line(note) or NO_REASON
        kept: list[dict[str, Any]] = []
        if columns:
            problem = self._check_columns(dataset, columns)
            if problem:
                return self._refused(dataset, "submit_key", columns, reason,
                                     problem)
            given = _flag_reason_map(flag_reasons)
            flagged = self.flagged(dataset, columns)
            missing = [row for row in flagged if row["column"] not in given]
            if missing:
                answer = (
                    f"submit_key refused the key of {dataset}: it keeps "
                    "flagged columns with no reason. Give one sentence for "
                    "each in flag_reasons, an object from the column name "
                    "to the sentence, and submit again:\n"
                    + "\n".join(f"  - {row['column']}: flag, "
                                + "; flag, ".join(row["flags"])
                                for row in missing)
                    + "\n\nA flag never stops a column. The person reads "
                      "each flag with your sentence.")
                return self._refused(dataset, "submit_key", columns, reason,
                                     answer)
            kept = [{"column": row["column"], "flags": row["flags"],
                     "model_reason": given[row["column"]]}
                    for row in flagged]
        record = self.record_for(dataset, columns, level, note, kept)
        self._step(dataset, "submit_key", columns, reason,
                   "recorded, " + measured_outcome(record), kept)
        record["path"] = self.path_of(dataset)
        self.submissions[dataset] = record
        still_open = self.open_datasets()
        tail = ("Still open: " + ", ".join(still_open) + "."
                if still_open else "Every dataset has a key. Stop now.")
        said = ""
        if kept:
            said = (" The flags of " + ", ".join(row["column"] for row in kept)
                    + " are recorded with your reasons.")
        return (f"recorded for {dataset}: key "
                + (" ".join(columns) if columns else "(none)")
                + f", unique {record['unique']}, duplicates "
                f"{record['duplicates']}." + said + " " + tail)

    # -- the record --------------------------------------------------------

    def record_for(self, dataset: str, columns: list[str], level: str,
                   note: str = "",
                   flags: list[dict[str, Any]] | None = None
                   ) -> dict[str, Any]:
        """One dataset's answer, measured here and not taken on trust.

        The level comes from the agent when it is one of the four words
        the plan understands. Anything else falls back to the level the
        roles of the key columns imply, so the plan always has one. A key
        that repeats is never recorded as a primary key: its status is
        candidates_measured_not_unique, whatever the model said.
        ``flags`` holds each flagged key column with the model's reason.
        """
        roles = [self.universe_role(dataset, c) for c in columns]
        if str(level) not in key_columns.LEVELS:
            level = key_columns.level_of(roles)
        measured: dict[str, Any] = {"rows": 0, "distinct": 0, "duplicates": 0,
                                    "rows_with_a_missing_key_value": 0,
                                    "unique": False, "dtypes": {}}
        if columns:
            measured = key_tools.measure_key(self.reader, dataset, columns)
            if not measured["unique"]:
                measured["duplicate_groups"] = key_tools.duplicate_groups(
                    self.reader.frame(dataset), columns)
        else:
            measured["rows"] = int(len(self.reader.frame(dataset)))
        tried = []
        seen = {tuple(columns)}
        for attempt in self.measurements.get(dataset, []):
            key = tuple(attempt["key"])
            if key in seen:
                continue
            seen.add(key)
            tried.append({"key": list(key), "rows": attempt["rows"],
                          "distinct": attempt["distinct"],
                          "duplicates": attempt["duplicates"],
                          "rows_with_a_missing_key_value":
                              attempt["rows_with_a_missing_key_value"]})
        allowed, refused = self.candidates(dataset)
        if columns:
            status = UNIQUE_KEY if measured["unique"] else NOT_UNIQUE
        elif self.measurements.get(dataset):
            status = NOT_UNIQUE
        elif dataset not in self.universes:
            status = NO_UNIVERSE
        elif not allowed:
            status = NO_CANDIDATE
        else:
            status = NOT_MEASURED
        # Why the duplicates are there, parts 2 and 3 of explain_duplicates,
        # so the plan's note can say it. The code's own measurement, like
        # the counts above, so it does not count against the agent's cap.
        explained: dict[str, Any] = {}
        if columns and not measured["unique"]:
            # The tool runs the block again, so it needs the dataset's own
            # role: an industry code may key an industry lookup.
            found = key_tools.explain_duplicates(
                self.reader, dataset, columns, split=False,
                dataset_role=self.role(dataset), documented=self.documented,
                allowed=allowed)
            explained = {name: found[name] for name in (
                "exact_copies", "missing_key_collisions",
                "missing_key_collisions_by_column", "other_collisions")}
        unique = bool(measured["unique"]) if columns else False
        role = self.role(dataset)
        return {
            "dataset": dataset,
            "key": list(columns),
            "roles": roles,
            "level": str(level),
            # The dataset's identity: what one row is, the columns that
            # identify a row, and the columns that may join it to another
            # dataset, by concept.
            "dataset_role": role,
            "grain": key_columns.grain_of(str(level), role),
            "primary_key": list(columns) if unique else [],
            "link_candidates": self.link_candidates(dataset, columns),
            # The model's identification universe, with the blocks, the
            # flags and the person's decisions on it. find_links reads it.
            "universe": self.universe_table(dataset),
            "test_plan": [dict(entry) for entry in
                          self.test_plans.get(dataset, [])],
            "allowed_candidates": len(allowed),
            "refused_before_measurement": [
                {"column": found.column, "reason": found.reason}
                for found in refused[:MAX_REFUSALS_KEPT]]
            if status == NO_CANDIDATE else [],
            "unique": unique,
            "rows": int(measured["rows"]),
            "distinct": int(measured["distinct"]),
            "duplicates": int(measured["duplicates"]),
            "duplicate_groups": int(measured.get("duplicate_groups") or 0),
            "rows_with_a_missing_key_value":
                int(measured["rows_with_a_missing_key_value"]),
            "dtypes": measured.get("dtypes", {}),
            "duplicates_explained": explained,
            # Each flagged key column, with the code's reading and the
            # model's reason. The person reads both.
            "flags": [dict(row) for row in flags or []],
            "rejected": tried,
            "path": self.path_of(dataset),
            "note": " ".join(str(note or "").split())[:300],
            "status": status,
        }

    def link_candidates(self, dataset: str,
                        key: list[str]) -> list[dict[str, Any]]:
        """The universe columns that may join another dataset, by concept.

        Grouped by concept, in the order of the file: a geography code, a
        household serial, an industry code. Names only. A column in the
        primary key is listed too: a geography code can identify rows here
        and still join a geography lookup, and leaving it out made the link
        depend on which columns the agent happened to put in the key.
        """
        groups: dict[str, list[str]] = {}
        for entry in self._entries(dataset):
            column = entry["variable"]
            found = self.decide(dataset, column, key_columns.JOIN_KEY)
            if found.allowed and found.concept:
                groups.setdefault(found.concept, []).append(column)
        return [{"concept": concept, "columns": columns}
                for concept, columns in groups.items()]

    def unsolved_record(self, dataset: str, reason: str) -> dict[str, Any]:
        """The record for a dataset the agent never answered.

        The status is measured, not assumed: a dataset with no universe
        from the model says so, a dataset whose universe holds no usable
        column says so, and so does one the agent never measured. The
        record keeps the test plan and the path the agent left.
        """
        record = self.record_for(dataset, [], "household", "")
        if record["status"] == NO_UNIVERSE:
            record["note"] = ("the model submitted no identification "
                              "universe for this dataset, so its key step "
                              "stopped there and no rule filled in ("
                              + reason + ")")
        else:
            record["note"] = reason
        return record

    # -- the dispatch ------------------------------------------------------

    def dispatch(self, name: str, args: dict) -> str:
        self.tool_calls += 1
        try:
            if name == "submit_universe":
                return self.submit_universe(str(args.get("dataset", "")),
                                            args.get("variables"),
                                            args.get("test_plan"))
            if name == "measure_key":
                return self.measure_key(str(args.get("dataset", "")),
                                        args.get("columns") or [],
                                        str(args.get("reason") or ""))
            if name == "explain_duplicates":
                return self.explain_duplicates(
                    str(args.get("dataset", "")),
                    args.get("key") or args.get("columns") or [],
                    str(args.get("reason") or ""))
            if name == "compare_columns":
                return self.compare_columns(str(args.get("file_a", "")),
                                            str(args.get("file_b", "")),
                                            str(args.get("column", "")),
                                            str(args.get("column_b") or ""))
            if name == "submit_key":
                return self.submit_key(str(args.get("dataset", "")),
                                       args.get("columns") or [],
                                       str(args.get("level", "")),
                                       str(args.get("note") or ""),
                                       args.get("flag_reasons"))
            return f"unknown tool: {name}"
        except Exception as exc:  # noqa: BLE001 - surfaced, never a crash
            return f"tool {name} failed: {type(exc).__name__}: {exc}"


# What a tool answer adds when a key column carries a flag.
FLAG_NOTE = ("A flag never stops a column. If you keep a flagged column in "
             "the key, give one sentence for it in the flag_reasons of "
             "submit_key.")


def _unique_reasons(found_flags) -> list[str]:
    """The reasons of a list of flags, each once, in order."""
    seen: list[str] = []
    for flag in found_flags:
        if flag.reason not in seen:
            seen.append(flag.reason)
    return seen


def _flag_dicts(found_flags) -> list[dict[str, str]]:
    """The flags of both purposes, each once, as plain dicts."""
    out: list[dict[str, str]] = []
    for flag in found_flags:
        row = {"flag": flag.kind, "reason": flag.reason}
        if row not in out:
            out.append(row)
    return out


def measured_outcome(answer: dict[str, Any]) -> str:
    """The outcome of one measurement, in counts only."""
    rows = int(answer.get("rows") or 0)
    if answer.get("unique"):
        said = f"unique in {rows} rows"
    else:
        said = (f"{int(answer.get('duplicates') or 0)} duplicate rows in "
                f"{int(answer.get('duplicate_groups') or 0)} groups, of "
                f"{rows} rows")
    missing = int(answer.get("rows_with_a_missing_key_value") or 0)
    if missing:
        said += f", {missing} rows with a missing key value"
    return said


def explained_outcome(answer: dict[str, Any]) -> str:
    """The explain_duplicates answer in one line. Counts and names only."""
    said = _first_line(str(answer.get("reason") or ""))
    ranked = answer.get("columns_that_would_split_them") or []
    if ranked and not answer.get("unique"):
        best = ranked[0]
        said += (f"; the best column to add is {best['column']}, which "
                 f"leaves {best['duplicates_left_if_added']} duplicate rows")
    return said


# ---------------------------------------------------------------------------
# the role of each dataset, from the classification
# ---------------------------------------------------------------------------


def dataset_roles(classification: dict | None,
                  vocabulary: dict | None = None) -> dict[str, str]:
    """The role of each classified dataset: a survey file or a table.

    A classification word such as ``crosswalk`` or ``geography-lookup``
    names a structural table, and the table's role is that word. Every
    other dataset is a survey file. The words come from the classification
    vocabulary, so the list lives in one place.
    """
    import dataset_classification as dc  # noqa: PLC0415

    vocabulary = vocabulary or dc.load_vocabulary()
    roles: dict[str, str] = {}
    for row in (classification or {}).get("rows") or []:
        words = dc.check_classification(str(row.get("classification") or ""),
                                        vocabulary)["words"]
        role = key_columns.OBSERVATIONAL
        for word in words:
            if dc.word_kind(word, vocabulary) != "structures":
                continue
            candidate = word.lower().replace("-", "_")
            if candidate in key_columns.DATASET_ROLES:
                role = candidate
                break
        roles[str(row.get("dataset"))] = role
    return roles


# ---------------------------------------------------------------------------
# the links: proposed by concept, confirmed by measurement
# ---------------------------------------------------------------------------

# How strongly a left column is supported as the partner of a right key
# column. The strongest support wins. Two partners with the same strongest
# support are ambiguous, and nothing is joined until evidence decides.
_SAME_NAME = 3
_DOCUMENTED = 2
_CONCEPT = 1


def minimal_key(reader: key_tools.DatasetReader, dataset: str,
                key: list[str]) -> list[str]:
    """The key without the columns it does not need.

    A key column that changes nothing is dropped, last column first, as
    long as the rest stays unique. A lookup keyed on its code and a
    second code column links on the first alone.
    """
    frame = reader.frame(dataset)
    key = list(key)
    changed = True
    while len(key) > 1 and changed:
        changed = False
        for column in reversed(list(key)):
            rest = [c for c in key if c != column]
            if key_tools.measure_frame(frame, rest)["unique"]:
                key = rest
                changed = True
                break
    return key


def _role_word(role: str) -> str:
    """The role as a phrase with its article: "an industry lookup"."""
    return key_columns.with_article(role.replace("_", " "))


def _left_options(right: str, column: str, right_role: str,
                  provider: dict[str, str], documented: dict,
                  decide) -> dict[str, tuple[int, str]]:
    """The left columns that could join one right key column, by support.

    Returns ``{left column: (support rank, evidence sentence)}``. The
    support comes from the same name, from a documented mapping, or from
    one specific concept on both sides of a lookup whose classification
    names that domain. A value overlap is never support.
    """
    options: dict[str, tuple[int, str]] = {}
    here = decide(right, column)
    if not here.allowed:
        return options
    if column in provider and decide(provider[column], column).allowed:
        options[column] = (_SAME_NAME,
                           f"both files hold a column named {column}")
    for entry in documented.get(column, []):
        partner = str(entry.get("partner") or "")
        if partner == column or partner in options or partner not in provider:
            continue
        if decide(provider[partner], partner).allowed:
            options[partner] = (_DOCUMENTED,
                                "a harmonization do-file of the survey "
                                f"says {entry.get('statement')} "
                                f"({entry.get('file')}, line "
                                f"{entry.get('line')})")
    if right_role in key_columns.LOOKUP_ROLES \
            and key_columns.is_specific(here.concept):
        named = key_columns.ROLE_DOMAIN.get(right_role, "")
        if not named or named == key_columns.domain_of_concept(here.concept):
            for partner, dataset in provider.items():
                if partner == column or partner in options:
                    continue
                found = decide(dataset, partner)
                if found.allowed and found.concept == here.concept:
                    options[partner] = (
                        _CONCEPT,
                        f"{partner} and {column} are both "
                        f"{here.concept.replace('_', ' ')} codes by the "
                        f"roles in their universes, and {right} is "
                        f"classified as {_role_word(right_role)}")
    return options


def _near(right: str, column: str, provider: dict[str, str],
          decide) -> list[str]:
    """Left columns of the same kind that nothing supports as partners."""
    here = decide(right, column)
    if not here.allowed or not here.concept:
        return []
    domain = key_columns.domain_of_concept(here.concept)
    near = []
    for partner, dataset in provider.items():
        if partner == column:
            continue
        found = decide(dataset, partner)
        if found.allowed and found.concept \
                and key_columns.domain_of_concept(found.concept) == domain:
            near.append(partner)
    return near


def _unconfirmed(right: str, right_key: list[str], status: str,
                 reason: str, left: list[str] | None = None,
                 left_dataset: str = "") -> dict[str, Any]:
    return {"left_dataset": left_dataset, "left_key": list(left or []),
            "right_dataset": right, "right_key": list(right_key),
            "expected_cardinality": "", "evidence": "", "support": [],
            "flags": [], "status": status, "reason": reason, "measured": {}}


def _link_status(measured: dict) -> tuple[str, str]:
    """(the status, the reason) a measurement gives one candidate link.

    Two of the four measured blocks live here: an m:m join and a join
    whose two sides share no value are never confirmed, whatever the
    model or a flag says.
    """
    word = measured["cardinality"]
    if word == "m:m":
        return MANY_TO_MANY, (
            "neither side is unique on the key, so the join would be m:m "
            "and would invent rows")
    if not measured["distinct_shared"]:
        return NO_OVERLAP, (
            "the two sides share no value of the key, so the join would "
            "match no row")
    if not measured["unique_b"]:
        return USING_NOT_UNIQUE, (
            "the table repeats its key, so the join would multiply the "
            "rows of the master")
    if measured["names_differ"]:
        return NAMES_DIFFER, ("the key carries another name on each side, "
                              "and the measurement confirms the join")
    return NAMES_MATCH, "the measurement confirms the join"


def find_links(reader: key_tools.DatasetReader, records: list[dict],
               roles: dict[str, str] | None, documented: dict | None,
               master: str, order: list[str] | None = None
               ) -> list[dict[str, Any]]:
    """Propose one link per dataset with a unique key, and measure it.

    The right side of a link is a dataset whose key the agent measured
    unique, with the columns it does not need dropped. The left side is a
    column the running master can hold: a column of any other dataset,
    the master's first. Both sides come from the model's identification
    universe, which each record carries: a column outside it never joins,
    and a record without one joins nothing. Each right key column needs a
    partner supported by its name, by a documented mapping, or by one
    specific concept and the classification. A partner nothing supports,
    or two partners with the same support, give ``needs_mapping_evidence``
    and no join.

    Every supported link is measured with ``key_tools.measure_link`` and
    gets its status from the data. Only a measured fact stops a link: a
    right side that is not unique, an m:m join, two sides that share no
    value, or a column with fractional values that no person allowed. A
    flag stops nothing: the link carries the flags of its columns, with
    the model's universe reason for each (``universe_reason``). Counts,
    names and types only.
    """
    roles = dict(roles or {})
    documented = dict(documented or {})
    by_name = {record["dataset"]: record for record in records}
    names = reader.names()
    ordered = [name for name in (order or []) if name in names]
    ordered += [name for name in names if name not in ordered]
    if master in ordered:
        ordered.remove(master)
        ordered.insert(0, master)
    cache: dict[tuple[str, str], key_columns.Decision] = {}
    # The universe of each dataset, as its record carries it. The model's
    # roles name the concepts, and a person's decision lifts the block on
    # fractional values.
    universes = {str(record.get("dataset")):
                 {str(row.get("variable")): row
                  for row in record.get("universe") or []}
                 for record in records}

    def decide(dataset: str, column: str) -> key_columns.Decision:
        if (dataset, column) not in cache:
            row = universes.get(dataset, {}).get(column)
            if row is None:
                cache[(dataset, column)] = key_columns.Decision(
                    column, False, "", "it is not in the identification "
                    f"universe of {dataset}")
            else:
                cache[(dataset, column)] = key_tools.decide_column(
                    reader, dataset, column, key_columns.JOIN_KEY,
                    roles.get(dataset, key_columns.OBSERVATIONAL),
                    documented.get(column),
                    role=str(row.get("role") or ""),
                    reason=str(row.get("reason") or ""),
                    overridden=bool(row.get("person_decision")
                                    or row.get("source") == FROM_PERSON))
        return cache[(dataset, column)]

    links: list[dict[str, Any]] = []
    for right in ordered:
        if right == master:
            continue
        record = by_name.get(right)
        if not record or not record.get("key") or not record.get("unique"):
            continue
        right_key = minimal_key(reader, right, record["key"])
        provider: dict[str, str] = {}
        for other in ordered:
            if other == right:
                continue
            for column, _ in reader.columns(other):
                provider.setdefault(column, other)
        right_role = roles.get(right, key_columns.OBSERVATIONAL)
        pairs: list[tuple[str, str, int, str]] = []
        gaps: list[str] = []
        for column in right_key:
            options = _left_options(right, column, right_role, provider,
                                    documented, decide)
            if not options:
                near = _near(right, column, provider, decide)
                if near:
                    gaps.append(f"{', '.join(near)} could join {column}, "
                                "but no name, label or document says they "
                                "hold the same codes")
                else:
                    gaps.append("")
                continue
            best = max(rank for rank, _ in options.values())
            top = [name for name, (rank, _) in options.items()
                   if rank == best]
            if len(top) > 1:
                gaps.append(f"{' and '.join(top)} could each join {column} "
                            "with the same support, and nothing decides "
                            "between them")
                continue
            rank, sentence = options[top[0]]
            pairs.append((top[0], column, rank, sentence))
        if gaps:
            said = [gap for gap in gaps if gap]
            if said:
                links.append(_unconfirmed(
                    right, right_key, NEEDS_EVIDENCE, "; ".join(said),
                    [left for left, _, _, _ in pairs]))
            continue
        left_key = [left for left, _, _, _ in pairs]
        holders = [name for name in ordered if name != right and all(
            column in dict(reader.columns(name)) for column in left_key)]
        if not holders:
            links.append(_unconfirmed(
                right, right_key, NEEDS_EVIDENCE,
                "no one dataset holds " + ", ".join(left_key)
                + " together, so the join cannot be measured", left_key))
            continue
        left_dataset = holders[0]
        measured = key_tools.measure_link(reader, left_dataset, left_key,
                                          right, right_key)
        status, reason = _link_status(measured)
        evidence = "; ".join(
            (f"{left} = {column}: {sentence}" if len(pairs) > 1
             else sentence) for left, column, _, sentence in pairs)
        flagged = []
        for dataset, columns in ((left_dataset, left_key),
                                 (right, right_key)):
            for column in columns:
                found = (decide(dataset, column)
                         if column in universes.get(dataset, {}) else
                         key_tools.decide_column(
                             reader, dataset, column, key_columns.JOIN_KEY,
                             roles.get(dataset, key_columns.OBSERVATIONAL),
                             documented.get(column)))
                if found.flags:
                    # The model's reason for putting the column in its
                    # universe. It is not a reason for the flag, so it
                    # carries another name than the key record's
                    # model_reason.
                    row = universes.get(dataset, {}).get(column) or {}
                    flagged.append({
                        "dataset": dataset, "column": column,
                        "flags": [flag.reason for flag in found.flags],
                        "universe_reason": str(row.get("reason") or "")})
        links.append({
            "left_dataset": left_dataset, "left_key": left_key,
            "right_dataset": right, "right_key": right_key,
            "expected_cardinality": (measured["cardinality"]
                                     if status in CONFIRMED_LINKS else ""),
            "evidence": evidence,
            "flags": flagged,
            "support": [{"left": left, "right": column,
                         "support": {_SAME_NAME: "same name",
                                     _DOCUMENTED: "documented",
                                     _CONCEPT: "concept"}[rank]}
                        for left, column, rank, _ in pairs],
            "concepts": [decide(right, column).concept
                         for column in right_key],
            "status": status, "reason": reason, "measured": measured,
        })
    return links


# ---------------------------------------------------------------------------
# what the agent is told
# ---------------------------------------------------------------------------


def _cell(text: Any) -> str:
    """One field of a view line. A bar would break the line, so it goes."""
    return " ".join(str(text or "").split()).replace("|", "/")


def column_mark(session: KeySession, dataset: str, column: str) -> str:
    """What the view says about one variable: its block and its flags.

    "never a key: <reason>" when a measured fact blocks the column, the
    person's decision when a person lifted that block, and "flag:
    <reason>" for each flag the code reads, for either purpose. The mark
    is never an opinion about whether the column is a candidate: the
    model decides that. "" when there is nothing to say.
    """
    overridden = (dataset, column) in session.overrides
    primary, joins = [key_tools.decide_column(
        session.reader, dataset, column, purpose, session.role(dataset),
        session.documented.get(column), overridden=overridden)
        for purpose in key_columns.PURPOSES]
    marks = []
    if overridden and (primary.person_decision or joins.person_decision):
        marks.append(primary.reason if primary.person_decision
                     else joins.reason)
    elif not primary.allowed:
        marks.append(f"never a key: {primary.reason}")
    marks += [f"flag: {reason}"
              for reason in _unique_reasons(primary.flags + joins.flags)]
    return "; ".join(marks)


def view_line(entry: dict[str, Any], mark: str = "") -> str:
    """One variable of the view, as the model reads it.

    name | label | storage type | whole numbers | distinct | missing, then
    the categories and the mark (the block and the flags) when there are
    any. Metadata and counts only.
    """
    if entry.get("numeric"):
        whole = {True: "whole numbers", False: "not whole numbers",
                 None: "no value"}[entry.get("whole_numbers")]
    else:
        whole = "text"
    parts = [_cell(entry["variable"]),
             _cell(entry.get("label")) or "(no label)",
             _cell(entry.get("storage_type")),
             whole,
             f"{entry.get('distinct', 0)} distinct",
             f"{entry.get('missing', 0)} missing"]
    categories = [_cell(text) for text in entry.get("categories") or []]
    if categories:
        cut = int(entry.get("categories_cut") or 0)
        parts.append("categories: " + "; ".join(categories)
                     + (f"; and {cut} more" if cut else ""))
    if mark:
        parts.append(_cell(mark))
    return " | ".join(parts)


def variable_view_text(session: KeySession, dataset: str) -> list[str]:
    """The lines of one dataset's view: every variable, in file order."""
    lines = []
    for entry in key_tools.variable_view(session.reader, dataset):
        mark = column_mark(session, dataset, entry["variable"])
        lines.append("  " + view_line(entry, mark))
    return lines


def opening_prompt(session: KeySession, survey_id: str) -> str:
    """The first turn: the task, the rule, and every variable of every dataset.

    Names, labels, storage types, counts and the category texts the value
    labels define. No data value, ever: the boundary test greps this text
    for the fixture's sentinels. The view shows no role for any variable,
    because the model decides the roles. It shows the flags the code
    reads, as flags: advice that never stops a column.
    """
    lines = [
        f"Survey {survey_id}. Find the unique ID key of each dataset.",
        "",
        "Your first job is the identification universe of each dataset. "
        "Read every variable below: its name, its label, its type, its "
        "counts and its categories. Then call submit_universe once per "
        "dataset with the variables that identify or locate a record in "
        "the sample design, and with the codes that join the dataset to a "
        "lookup table of the survey. Give each one a role and a one-line "
        "reason drawn from its name, its label and its categories. Give "
        "the test plan in the same call: the key sets you plan to test, in "
        "order, and why. Keys are measured inside that universe only, and "
        "no rule fills in a dataset you skip.",
        "",
        key_columns.describe_rule(),
        "",
        "Each line below reads: name | label | storage type | whole numbers "
        "or not | distinct count | missing count, then the categories its "
        "value labels define, then the flags the code reads and the block "
        "when a measured fact stops the variable. These are metadata and "
        "counts. No data value is shown.",
        "",
    ]
    for name in session.datasets:
        frame = session.reader.frame(name)
        lines.append(f"{name}: {len(frame)} rows, {len(frame.columns)} "
                     "variables.")
        lines.append("  The classification says it is "
                     + key_columns.role_sentence(session.role(name)) + ".")
        lines += variable_view_text(session, name)
        lines.append("")
    lines += [
        f"Caps: at most {session.max_measurements} key measurements for the "
        "whole survey. Each measure_key and each explain_duplicates call "
        "counts one. Measure, do not guess.",
        "",
        "Call submit_universe for every dataset first. Then work dataset by "
        "dataset, and give a reason with every measurement. Call submit_key "
        "once per dataset, with a reason for each flagged column you keep, "
        "and stop when every dataset is submitted."]
    return "\n".join(lines)


def nudge(session: KeySession) -> str:
    """The next turn: what is still open."""
    stop = session.budget_note()
    if stop:
        return stop
    missing = [name for name in session.open_datasets()
               if not session.has_universe(name)]
    if missing:
        return ("Still without an identification universe: "
                + ", ".join(missing) + ". Call submit_universe for each of "
                "them first, then measure keys inside it. A dataset with no "
                "universe gets no key.")
    return ("Still open: " + ", ".join(session.open_datasets())
            + ". Measure the next key set of your plan, with a reason, then "
              "call submit_key for each of them. Submit the best key you "
              "have even when it leaves duplicates.")


# ---------------------------------------------------------------------------
# what the report shows: the universe, the test plan and the path
# ---------------------------------------------------------------------------


def _sentence(text: Any) -> str:
    """One piece of text as a sentence that ends with one stop."""
    said = " ".join(str(text or "").split()).rstrip(".")
    if not said:
        return ""
    return said if said[-1] in "?!" else said + "."


def _flag_phrase(row: dict[str, Any]) -> str:
    """One flagged column: the column, what the code read, the model's word."""
    said = f"{row.get('column')}, " + "; ".join(row.get("flags") or [])
    if row.get("model_reason"):
        said += f" (the model: {str(row['model_reason']).rstrip('.')})"
    return said


def path_lines(record: dict | None) -> list[str]:
    """The path of one key record, as numbered plain-text lines.

    One line per attempt, in order: the step number, the tool, the
    columns, the model's reason, the outcome in counts, and the flags of
    the columns with the model's reason for each flag it kept. The reason
    comes before the result, in the order of the model's thinking. A
    refused attempt is a line too. Names, counts and the model's words
    only.
    """
    path = (record or {}).get("path") or []
    if not path:
        return ["No attempt was recorded."]
    lines = []
    for step in path:
        columns = " ".join(step.get("columns") or []) or "(no column)"
        line = (f"{step.get('step')}. {step.get('tool')} {columns}. "
                f"Reason: {_sentence(step.get('reason') or NO_REASON)} "
                f"Result: {_sentence(step.get('outcome'))}")
        flags = step.get("flags") or []
        if flags:
            line += (" Flags: " + "; ".join(_flag_phrase(row)
                                            for row in flags) + ".")
        lines.append(line)
    return lines


def universe_lines(record: dict | None) -> list[str]:
    """The universe and the test plan of one key record, as plain text.

    A table with one row per universe variable: the variable, the role,
    the model's reason, and the flags and the block, with the model's
    reason for each flag the key keeps. Then the test plan, numbered.
    Names, roles, flags and the model's words only.
    """
    record = record or {}
    universe = record.get("universe") or []
    if not universe and key_status(record) == NO_UNIVERSE:
        lines = ["The model submitted no identification universe."]
    elif not universe:
        lines = ["The model submitted an empty identification universe."]
    else:
        kept = {str(row.get("column")): row
                for row in record.get("flags") or []}
        lines = ["| variable | role | the model's reason | flags |",
                 "| --- | --- | --- | --- |"]
        for row in universe:
            marks = []
            if row.get("block"):
                marks.append(f"block: {row['block']}")
            if row.get("person_decision"):
                marks.append(str(row["person_decision"]))
            marks += [f"flag: {flag.get('reason')}"
                      for flag in row.get("flags") or []]
            said = kept.get(str(row.get("variable")), {}).get("model_reason")
            if said:
                marks.append(f"the model keeps it: {said}")
            lines.append("| " + " | ".join(
                _cell(text) for text in (row.get("variable"),
                                         row.get("role") or "no role",
                                         row.get("reason"),
                                         "; ".join(marks) or "none"))
                + " |")
    plan = record.get("test_plan") or []
    if not plan:
        lines.append("Test plan: the model gave none.")
        return lines
    lines.append("Test plan:")
    for number, entry in enumerate(plan, start=1):
        columns = " ".join(entry.get("columns") or []) or "(no column)"
        lines.append(f"{number}. {columns}: "
                     f"{_sentence(entry.get('why') or NO_REASON)}")
    return lines


# ---------------------------------------------------------------------------
# the session
# ---------------------------------------------------------------------------


def build_runner(provider: str, tools, dispatch):
    """The chat runner, from the readiness chat's own builder.

    Imported here so the tests, which inject a fake runner, never import
    an SDK or reach a network.
    """
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import readiness_chat  # noqa: PLC0415

    # This mount has no keyboard, so a tool that waits for a typed yes
    # would hang the step. None of the five waits; the guard says so.
    readiness_chat.assert_no_gated_tools(tools)
    return readiness_chat.build_runner(provider, SYSTEM, tools, dispatch)


def _requests_of(runner) -> int:
    try:
        return int(runner.request_count())
    except Exception:  # noqa: BLE001 - a fake runner need not count
        return 0


def run_key_agent(session: KeySession, runner, survey_id: str = "", *,
                  max_requests: int = MAX_REQUESTS,
                  max_turns: int = MAX_TURNS,
                  overrides=None) -> dict[str, Any]:
    """One bounded session over every dataset of one survey.

    The caller builds the session first, because the runner needs the
    session's tools and its dispatch before the first request.

    ``overrides`` is the person's decisions, a set of (dataset, column)
    pairs the block on fractional values may not stop. None keeps the
    ones the session holds.

    Returns the per-dataset records and what the session spent. A model
    failure ends the session and keeps every record already submitted:
    the datasets that were solved stay solved. A dataset the model gave
    no universe gets the status no_universe_from_model, and no rule
    fills in.
    """
    datasets = session.datasets
    if overrides is not None:
        session.set_overrides(overrides)
    session.requests_left = lambda: max_requests - _requests_of(runner)
    result: dict[str, Any] = {"survey": survey_id, "datasets": [],
                              "errors": [], "turns": 0, "requests": 0,
                              "measurements": 0, "seconds": 0.0,
                              "stop_reason": "", "status": "done"}
    if not datasets:
        result["stop_reason"] = "the survey holds no dataset"
        result["status"] = "no_datasets"
        return result

    text = opening_prompt(session, survey_id or "this survey")
    idle = 0
    while True:
        if session.all_submitted():
            result["stop_reason"] = "every dataset has a key"
            break
        if result["turns"] >= max_turns:
            result["stop_reason"] = f"the turn cap of {max_turns}"
            break
        if _requests_of(runner) >= max_requests:
            result["stop_reason"] = (f"the model request cap of "
                                     f"{max_requests}")
            break
        if session.out_of_time():
            result["stop_reason"] = (f"the time limit of "
                                     f"{int(session.deadline_seconds)}s")
            break
        before = (len(session.submissions), session.measurement_count,
                  session.universe_submissions)
        try:
            runner.run_turn(text)
        except Exception as exc:  # noqa: BLE001 - one row, never a crash
            result["errors"].append(f"{type(exc).__name__}: {exc}")
            result["stop_reason"] = "the model call failed"
            break
        result["turns"] += 1
        if (len(session.submissions), session.measurement_count,
                session.universe_submissions) == before:
            idle += 1
            if idle >= MAX_IDLE_TURNS:
                result["stop_reason"] = ("the agent stopped measuring and "
                                         "stopped submitting")
                break
        else:
            idle = 0
        if session.out_of_measurements() and not session.all_submitted():
            # One last turn to collect the submissions, then stop.
            text = session.budget_note()
            continue
        text = nudge(session)

    for name in datasets:
        record = session.submissions.get(name)
        if record is None:
            record = session.unsolved_record(
                name, "the agent did not submit a key for this dataset "
                      f"({result['stop_reason']})")
        result["datasets"].append(record)
    result["requests"] = _requests_of(runner)
    result["measurements"] = session.measurement_count
    result["seconds"] = round(session.elapsed(), 2)
    result["refusals"] = session.refusals
    result["no_universe_from_model"] = [
        name for name in datasets if not session.has_universe(name)]
    result["person_decisions"] = [
        {"dataset": dataset, "column": column,
         "decision": key_columns.PERSON_DECISION}
        for dataset, column in sorted(session.overrides)]
    if result["errors"]:
        result["status"] = "failed"
    elif any(not r["key"] for r in result["datasets"]):
        result["status"] = "incomplete"
    return result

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

The model also decides each MERGE. For every dataset the classification
marks U, it submits the JOIN of that dataset to the master with
``submit_join``: which master-side columns meet which columns of the U
dataset, by position, so the names may differ, with a one-line reason.
The master side may use the master's columns, the columns of the period
slices appended to it, and the columns another U dataset brings. The
code measures the join first, with counts only
(``key_tools.measure_link`` and the uniqueness of each side on its join
columns), and accepts it only when it is 1:1, m:1 or 1:m and no measured
block applies. The answer names the cardinality and the counts. The
same-name rule and ``find_links`` only SUGGEST a join in the model's
view: only a measured, submitted join becomes a step of the plan
(``place_joins`` orders them).

The session is bounded per dataset, so one hard dataset cannot starve
the others. The key agent works on the master and the U datasets, and
each of them gets its own SHARE:

  * at most REQUESTS_PER_DATASET model requests,
  * at most MEASUREMENTS_PER_DATASET key measurements, where each
    measure_key and each explain_duplicates call on the dataset counts
    one,
  * at most SECONDS_PER_DATASET seconds and TURNS_PER_DATASET turns.

The survey's caps are the shares times the number of datasets
(``survey_caps``). The session works dataset by dataset. When a
dataset's share is spent, the session tells the model to move on. A U
dataset that has no accepted join when its share is spent gets one more
focused turn, with the measured reason of each failed attempt. The
session stops as soon as every dataset has a key and every U dataset a
join.

The universe comes from the model's own turns in the same session, so it
adds no paid call.

A dataset the agent cannot solve does not stop the rest. Its record says
what was tried and what the duplicates were. When no key it measured is
unique, the record keeps the BEST key it measured inside the
identification universe with no block: the fewest duplicate rows, then
the fewest columns. The status stays candidates_measured_not_unique, and
the record holds the key, its duplicate rows and its groups, so the
uniqueness table shows the row FLAGGED and the duplicate step can read
the duplicates.

The session runs in TWO PHASES when a duplicate step sits between the
keys and the joins (``run_key_agent(phase=...)``). In the phase
PHASE_KEYS the model submits the universes and the keys, and submit_join
answers that the joins come later. The code then shows the uniqueness
table, and the duplicate step (``duplicate_agent``) resolves the
duplicates of the best keys. ``KeySession.apply_resolutions`` gives the
session the data after the rules and the resolved keys. In the phase
PHASE_JOINS the model submits the join of each U dataset, measured on the
resolved data. The shares, the ceilings and the turn count run over both
phases, so the worst case a person approved still holds. PHASE_BOTH is
the one session of stage B, with the keys and the joins together.

A U dataset with no join is left out of assembled.dta, and the plan names
it with the measured reason of each attempt. The record's status says
exactly what happened:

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

The keys identify rows. The JOINS connect datasets, and the model
submits them. ``find_links`` still proposes LINKS in code, from the
universe of each dataset, the roles the model gave its columns, the
classification and the mappings the survey's own do-files document, and
``key_tools.measure_link`` confirms or rejects each one from the data. A
proposed link is a suggestion in the model's view and a line of the
report. It never becomes a step on its own. A value overlap alone never
proposes a link.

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
from key_tools import PROPOSED_MARK

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

# The share of each dataset. Angelo's caps were 40 requests, 120
# measurements, 600 seconds and 12 turns for a whole survey, and a survey
# of about five datasets. A share is a fifth of each. The request share
# holds two requests more, because a U dataset now also submits its
# join. The survey's caps are the shares times the number of datasets.
REQUESTS_PER_DATASET = 10
MEASUREMENTS_PER_DATASET = 24
SECONDS_PER_DATASET = 120
TURNS_PER_DATASET = 3
# A U dataset with no accepted join when its share is spent gets this
# many more focused turns, with the measured reason of each attempt.
EXTRA_TURNS_PER_JOIN = 1
# How many requests one turn can carry. It mirrors
# readiness_chat.MAX_TOOL_ROUNDS, because a share is checked BEFORE a
# turn and the turn that crosses it can still run its rounds out. The
# consent box states the worst case with it, so the number a person
# approves is the worst case and not the comfortable case. A test holds
# the two constants together.
MAX_TOOL_ROUNDS_PER_TURN = 24
# Two turns in a row that submit nothing and measure nothing end the work
# on the dataset in focus. When the model has done nothing at all in the
# session, they end the session: asking about the next dataset buys the
# same silence at the same price.
MAX_IDLE_TURNS = 2


def survey_caps(datasets: int, joins: int | None = None) -> dict[str, int]:
    """The caps of one survey, from the shares.

    ``datasets`` is the number of datasets the key agent works on: the
    master and the U datasets, never an X dataset. ``joins`` is how many
    of them need a join to the master; None counts every one but the
    master. The caps are the shares times the number of datasets. The
    worst case of sends adds, for each dataset, one turn of tool rounds,
    because a share is read before a turn, and, for each dataset that
    needs a join, its one extra focused turn.
    """
    count = max(0, int(datasets))
    joined = (max(0, count - 1) if joins is None
              else max(0, min(int(joins), count)))
    return {
        "datasets": count,
        "joins": joined,
        "requests_per_dataset": REQUESTS_PER_DATASET,
        "measurements_per_dataset": MEASUREMENTS_PER_DATASET,
        "seconds_per_dataset": SECONDS_PER_DATASET,
        "turns_per_dataset": TURNS_PER_DATASET,
        "max_requests": REQUESTS_PER_DATASET * count,
        "max_measurements": MEASUREMENTS_PER_DATASET * count,
        "deadline_seconds": SECONDS_PER_DATASET * count,
        "max_turns": TURNS_PER_DATASET * count
        + EXTRA_TURNS_PER_JOIN * joined,
        "worst_case_sends": (REQUESTS_PER_DATASET
                             + MAX_TOOL_ROUNDS_PER_TURN) * count
        + EXTRA_TURNS_PER_JOIN * MAX_TOOL_ROUNDS_PER_TURN * joined,
    }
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

SYSTEM = """You find the unique ID key of each dataset in one survey, and
the join of each dataset marked U to the master.

1. THE IDENTIFICATION UNIVERSE. The opening message shows every variable
   of every dataset: the name, the label, the storage type, the counts
   and the category texts. You never see a data value and you never need
   one.
   Call submit_universe once per dataset with the variables that identify
   or locate a record in the sample design: the sampling unit, the
   stratum, the area type, the geography, the household serial, the
   interview number, the visit or the round, the period, and the person's
   line number. Add a code that joins the dataset to a lookup table. In a
   lookup table, add the code that identifies its rows. Give every
   variable a role and a one-line reason from its name, its label and its
   categories. Nothing else chooses these variables:
   no word list fills in a dataset you skip.

2. THE TEST PLAN. With the universe, give test_plan: the key sets you
   plan to test, in order, and why. Put first the smallest set that the
   design says identifies a row.

3. THE KEY. A key is the smallest set of universe columns whose
   combination appears at most once per row. You propose a key, the code
   measures it, and you read back counts. Give a reason with every
   measure_key and explain_duplicates call.

4. THE JOIN. Every dataset marked U must join the master. Call
   submit_join with the master's columns and the dataset's columns,
   paired by position. The names may differ. The master side may use the
   columns of the master, of its appended slices, or of another U dataset
   that joins first (from_dataset). Join on the deepest key the running
   master will carry: a job file joins the person roster on the household
   and the person line. The code measures the join and refuses an m:m
   join and a join whose sides share no value.

How to work:

1. Work dataset by dataset, in the order of the session. When the share
   of a dataset is spent, the session tells you to move on.
2. Submit the universe and the test plan of the dataset in focus first.
3. Propose the first set of the plan, measure it, and read the counts.
4. When the key repeats, call explain_duplicates on it
   before you guess the next column. Reason about why the rows repeat,
   then measure again. A household file usually keys on the household
   serial, sometimes with the sampling unit in front of it. A person file
   usually needs the roster line number as well. A file delivered in
   slices usually needs the period column too.
5. Stop when the key is unique.
6. Call submit_key for EVERY dataset, also when no key is unique.
7. Call submit_join for EVERY dataset marked U. Without it the dataset
   is left out of assembled.dta and flagged.

The joins may come in a second phase.

FLAGS AND BLOCKS. The rule in the opening message lists them. A flag is
advice and never stops a column. Test the design variables first. When a
design variable and a flagged column both make the key unique, keep the
design variable. For each flagged column you keep in a key or a join,
give one sentence in flag_reasons. Only measured facts block.

A lookup, a crosswalk or an aggregate table is keyed on its code: a
geography, industry, occupation or education code, with no flag.

A column outside a universe cannot be measured or joined. To add one,
call submit_universe again with the whole list: it replaces the old list.

compare_columns compares the type and the leading zeros of one column
in two files. Give column_b when the second file uses another name.

Counts are the whole conversation. Do not ask for values or guess at
them. Say what you measured."""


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
    {
        "name": "submit_join",
        "description": (
            "Submit the join of one dataset marked U to the master: the "
            "master-side columns in master_columns and the dataset's "
            "columns in columns, paired by position, so the names may "
            "differ. The master side may use the master's columns, the "
            "columns of the period slices appended to it, and the columns "
            "of another U dataset that joins first, named in "
            "from_dataset. The code measures the join first, with counts "
            "only, and accepts it only when it is 1:1, m:1 or 1:m, the two "
            "sides share a value, and no column holds fractional values. "
            "The answer names the cardinality and the counts. A new "
            "accepted join of the same dataset replaces the old one. A "
            "flagged join column needs one sentence in flag_reasons."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string",
                            "description": "the U dataset file name"},
                "master_columns": {
                    "type": "array", "items": {"type": "string"},
                    "description": "the master-side columns, in the order "
                                   "they pair with columns"},
                "columns": {
                    "type": "array", "items": {"type": "string"},
                    "description": "the columns of the U dataset, in the "
                                   "same order"},
                "from_dataset": {
                    "type": "string",
                    "description": "the dataset that brings the master-side "
                                   "columns: the master, or another U "
                                   "dataset that joins first; omit it when "
                                   "the master holds them"},
                "reason": {"type": "string",
                           "description": "one line: why these columns hold "
                                          "the same codes"},
                "flag_reasons": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "for each flagged join column, the column "
                                   "name and one sentence on why the join "
                                   "needs it"},
            },
            "required": ["dataset", "master_columns", "columns", "reason"],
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
# A column the duplicate step added to a resolved key: a visit or period
# column of add_to_key, or dup_seq of add_sequence.
FROM_DUPLICATE_STEP = "duplicate step"

# The phases of one session. PHASE_BOTH is one session with the keys and
# the joins. PHASE_KEYS and PHASE_JOINS split it around the uniqueness
# table and the duplicate step.
PHASE_BOTH = "both"
PHASE_KEYS = "keys"
PHASE_JOINS = "joins"
PHASES = (PHASE_BOTH, PHASE_KEYS, PHASE_JOINS)

# What a proposed link says happened. unsafe_many_to_many and
# no_value_overlap are measured blocks: such a join is never made.
NAMES_DIFFER = "join_key_names_differ"
NAMES_MATCH = "join_key_names_match"
NO_OVERLAP = "no_value_overlap"
MANY_TO_MANY = "unsafe_many_to_many"
USING_NOT_UNIQUE = "using_side_not_unique"
NEEDS_EVIDENCE = "needs_mapping_evidence"
CONFIRMED_LINKS = frozenset({NAMES_DIFFER, NAMES_MATCH})

# What happened to the join of a U dataset. A refused attempt carries
# unsafe_many_to_many or no_value_overlap when a measured block refused
# it, and join_refused when a rule refused it before any measurement: a
# column outside the universe, a missing flag reason, a column that is
# not there. A U dataset the plan cannot join is no_join when no join
# was accepted, and join_does_not_fit when its accepted join does not
# hold against the running master of the plan.
JOIN_ACCEPTED = "join_accepted"
JOIN_REFUSED = "join_refused"
NO_JOIN = "no_join"
JOIN_DOES_NOT_FIT = "join_does_not_fit"

# Where a dataset stands in the plan: the master, a period slice appended
# to it, or a dataset marked U that must join it.
MASTER_POSITION = "M"
APPENDED = "appended"
USED = "U"
NOT_RELEVANT_POSITION = "X"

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


def resolution_of(record: dict | None) -> dict | None:
    """The duplicate rules Stata runs for one key record, or None: the
    agent's accepted rules, or the rules the code set with no model call
    (``by_code``)."""
    found = (record or {}).get("duplicate_resolution") or None
    if found and found.get("rules") and (found.get("status") == "resolved"
                                         or found.get("by_code")):
        return found
    return None


def effective_record(record: dict | None) -> dict:
    """The key record as the joins and the plan read it.

    A dataset with duplicate rules is read after the rules: its key is
    the resolved key, with the duplicates the rules leave. The agent's
    accepted rules leave none, so the key is unique. The code's drop of
    the exact copies can leave some in the master or a slice. The record
    itself keeps the best key and its duplicates, so the uniqueness table
    and unique-id-findings still show them. Any other record is returned
    as it is.
    """
    record = dict(record or {})
    found = resolution_of(record)
    if not found:
        return record
    key = [str(c) for c in found.get("resolved_key") or []]
    left = int(found.get("duplicates_after") or 0)
    record.update({"key": key, "primary_key": key, "unique": not left,
                   "duplicates": left,
                   "duplicate_groups": (int(found.get(
                       "duplicate_groups_after") or 0) if left else 0),
                   "rows": int(found.get("rows_after")
                               or record.get("rows") or 0),
                   "best_key": list(record.get("key") or []),
                   "best_key_duplicates": int(record.get("duplicates")
                                              or 0)})
    return record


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
                 *, max_measurements: int | None = None,
                 deadline_seconds: float | None = None,
                 clock=time.monotonic, roles: dict | None = None,
                 documented: dict | None = None,
                 overrides=None,
                 requests_per_dataset: int = REQUESTS_PER_DATASET,
                 measurements_per_dataset: int = MEASUREMENTS_PER_DATASET,
                 seconds_per_dataset: float = SECONDS_PER_DATASET,
                 turns_per_dataset: int = TURNS_PER_DATASET) -> None:
        """``max_measurements`` and ``deadline_seconds`` are the survey's
        caps. None gives the share times the number of datasets. A
        deadline given here stops the whole session when it passes; the
        default one is the sum of the time shares, and the shares enforce
        it dataset by dataset, so a slow dataset cannot use the time of
        the next one."""
        self.reader = reader
        self.datasets = list(datasets)
        count = len(self.datasets)
        self.requests_per_dataset = int(requests_per_dataset)
        self.measurements_per_dataset = int(measurements_per_dataset)
        self.seconds_per_dataset = float(seconds_per_dataset)
        self.turns_per_dataset = int(turns_per_dataset)
        # The master and the period slices appended to it, from the
        # classification. set_context fills them. With no master, no
        # dataset needs a join, and the session is the key search alone.
        self.master = ""
        self.group: list[str] = []
        # The datasets marked X that a caller put in the session anyway.
        self.outside: set[str] = set()
        # The accepted join of each U dataset, and every refused attempt.
        self.joins: dict[str, dict[str, Any]] = {}
        self.join_attempts: dict[str, list[dict[str, Any]]] = {
            n: [] for n in self.datasets}
        self.join_submissions = 0
        # What each dataset spent of its share: the requests and the
        # seconds of the turns in its focus, its turns, and the
        # measurements made on it. And why its work stopped, when a share
        # or the model stopped it.
        self.spend: dict[str, dict[str, Any]] = {
            n: {"requests": 0, "measurements": 0, "seconds": 0.0,
                "turns": 0, "extra_turns": 0, "stop": ""}
            for n in self.datasets}
        # The dataset of the running turn, and where its turn started.
        self.focus = ""
        self._turn_clock: float | None = None
        self._turn_requests = 0
        self._placement: tuple | None = None
        self._suggestions: dict[str, tuple] = {}
        # The running master after the appends, as the plan reads it:
        # start(submissions, stack) gives (the append key, whether it is
        # unique). assembly.run sets it with the plan's own rule.
        self._start = None
        # The counts of the stack of the master and its slices, by the
        # columns counted. They change only when the stack changes.
        self._stack_counts: dict[tuple[str, ...], bool | None] = {}
        # The role of each dataset, from the classification, and the
        # documented partners of each column name, from the survey's
        # do-files. set_context fills them when the session is built
        # before the classification is read.
        self.roles: dict[str, str] = dict(roles or {})
        self.documented: dict[str, list] = dict(documented or {})
        # The labels the label proposals supplied, {dataset: {variable:
        # label}}. The view shows each one with its mark, for a variable
        # whose file carries no label. set_context fills them.
        self.proposed_labels: dict[str, dict[str, str]] = {}
        # The person's decisions: (dataset, column) pairs the block on
        # fractional values may not stop. set_overrides replaces them.
        self.overrides: set[tuple[str, str]] = override_pairs(overrides)
        self.max_measurements = int(
            self.measurements_per_dataset * count
            if max_measurements is None else max_measurements)
        self.hard_deadline = deadline_seconds is not None
        self.deadline_seconds = float(
            self.seconds_per_dataset * count
            if deadline_seconds is None else deadline_seconds)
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
        self.requests_used = lambda: 0
        # The phase the session is in, the turns it took over every phase,
        # and whether the model did anything at all yet.
        self.phase = PHASE_BOTH
        self.turns_used = 0
        self.worked = False
        # The outcome of the duplicate step of each dataset, as
        # duplicate_agent records it. apply_resolutions sets it.
        self.resolutions: dict[str, dict] = {}
        # The record of each dataset the agent never answered, as the end
        # of the first phase measured it on the raw data. A later phase
        # reuses it (``close_session``).
        self.kept_unsolved: dict[str, dict] = {}

    def set_context(self, roles: dict | None = None,
                    documented: dict | None = None, *,
                    proposed: dict | None = None,
                    master: str | None = None,
                    group: list[str] | None = None,
                    outside: list[str] | None = None,
                    start=None) -> None:
        """The dataset roles, the documented partners, the proposed
        labels, the master and the period slices appended to it, set
        once. ``group`` may hold the master; it is left out. ``outside``
        names the datasets the classification marked X, when a caller
        built the session with them: they never need a join, and the
        master side never uses them. ``start(submissions, stack)`` gives
        the running master after the appends, (the append key, whether it
        is unique), by the plan's own rule, so the trial placement and the
        plan start from the same master (``running_start``)."""
        if roles is not None:
            self.roles = dict(roles)
        if documented is not None:
            self.documented = dict(documented)
        if proposed is not None:
            self.proposed_labels = {str(name): dict(labels or {})
                                    for name, labels in proposed.items()}
        if master is not None:
            self.master = str(master) if str(master) in self.datasets else ""
        if group is not None:
            self.group = [str(name) for name in group
                          if str(name) in self.datasets
                          and str(name) != self.master]
        if outside is not None:
            self.outside = {str(name) for name in outside
                            if str(name) in self.datasets}
        if start is not None:
            self._start = start
        self._placement = None
        self._stack_counts = {}

    # -- the positions -----------------------------------------------------

    def position(self, dataset: str) -> str:
        """M, appended, U or X: where one dataset stands in the plan."""
        if dataset in self.outside:
            return NOT_RELEVANT_POSITION
        if self.master and dataset == self.master:
            return MASTER_POSITION
        if dataset in self.group:
            return APPENDED
        return USED

    def needs_join(self, dataset: str) -> bool:
        """Whether one dataset must join the master in this phase: every U
        dataset, except in the phase of the keys, where the joins wait
        for the duplicate step."""
        return (bool(self.master) and dataset in self.datasets
                and self.phase != PHASE_KEYS
                and self.position(dataset) == USED)

    def joins_later(self, dataset: str) -> bool:
        """Whether one U dataset's join waits for the phase of the joins."""
        return (bool(self.master) and self.phase == PHASE_KEYS
                and dataset in self.datasets
                and self.position(dataset) == USED)

    def join_datasets(self) -> list[str]:
        """The datasets that must join the master, in the work order."""
        return [name for name in self.work_order() if self.needs_join(name)]

    def join_order(self) -> list[str]:
        """The datasets that must join the master, in the order the phase
        of the joins asks for them: the order the plan places them in,
        from the coarsest level to the finest, the tables last
        (``merge_rank``). A join from another U dataset then comes after
        that dataset's own join."""
        submissions = self.effective()
        return sorted(self.join_datasets(), key=lambda name: merge_rank(
            submissions.get(name) or {"dataset": name}))

    def stack(self) -> list[str]:
        """The master and the period slices appended to it."""
        return ([self.master] + list(self.group)) if self.master else []

    def work_order(self) -> list[str]:
        """The master first, then its appended slices, then the U datasets."""
        first = self.stack()
        return first + [name for name in self.datasets if name not in first]

    def joined(self, dataset: str, strict: bool = False) -> bool:
        """Whether one U dataset has an accepted join that fits the plan.

        A join that takes its master columns from another U dataset that
        has no join YET waits for it, and counts as joined while the
        session runs. ``strict`` counts it only once the other dataset's
        join is in, which is how the plan will read it.
        """
        if dataset not in self.joins:
            return False
        misfit = self.placement()[1].get(dataset)
        if misfit is None:
            return True
        return (not strict and bool(misfit.get("waits_for"))
                and self.needs_join(misfit["waits_for"]))

    def done(self, dataset: str) -> bool:
        """A key submitted, and for a U dataset a join that fits.

        In the phase of the keys a key is enough. In the phase of the
        joins the keys are set, and a join that fits is what is left.
        """
        if self.phase == PHASE_JOINS:
            return not self.needs_join(dataset) or self.joined(dataset)
        if dataset not in self.submissions:
            return False
        return not self.needs_join(dataset) or self.joined(dataset)

    def all_done(self) -> bool:
        return all(self.done(name) for name in self.datasets)

    def unjoined(self) -> list[str]:
        """The U datasets with no accepted join that fits the plan."""
        return [name for name in self.join_datasets()
                if not self.joined(name, strict=True)]

    def placement(self) -> tuple[list[tuple[str, str]], dict[str, dict]]:
        """The accepted joins in plan order, and the ones that do not fit.

        The trial the session runs after every change. The plan runs the
        same ``place_joins`` with the same inputs: the running master
        after the appends (``running_start``), the columns of each file,
        and the count of the stack on a join's columns. So a join the
        plan refuses is refused here first, and the model hears why.
        """
        if self._placement is None:
            key, unique = self.running_start()
            self._placement = place_joins(
                self.joins, self.effective(), self.stack(), key, unique,
                columns=self._file_columns(self.stack() + list(self.joins)),
                stack_unique=self.stack_unique)
        return self._placement

    def running_start(self) -> tuple[list[str], bool]:
        """(the key of the running master after the appends, whether it is
        unique on it).

        assembly.run gives the plan's own rule (``set_context(start=)``):
        the master's key with the shared period column, and
        ``assembly._appended_is_unique``. A session built without it
        starts from the master's key record, and with appended slices it
        is unique only when the count of the stack shows it.
        """
        submissions = self.effective()
        master = submissions.get(self.master) or {}
        if not master.get("key"):
            return [], False
        if self._start is not None:
            key, unique = self._start(submissions, self.stack())
            return list(key or []), bool(unique)
        key = list(master["key"])
        if not self.group:
            return key, bool(master.get("unique"))
        return key, bool(master.get("unique")) and bool(
            self.stack_unique(key))

    def stack_unique(self, columns: list[str]) -> bool | None:
        """Whether the rows of the master and its slices together hold each
        combination of ``columns`` once, or None when no count shows it
        (``key_tools.stacked_unique``). Counts only."""
        here = tuple(str(c) for c in columns or [])
        if here not in self._stack_counts:
            self._stack_counts[here] = key_tools.stacked_unique(
                self.reader, self.stack(), list(here))
        return self._stack_counts[here]

    def _file_columns(self, names: list[str]) -> dict[str, list[str]]:
        """The column names of each file, as the reader gives them."""
        found: dict[str, list[str]] = {}
        for name in names:
            try:
                found[name] = [column for column, _ in
                               self.reader.columns(name)]
            except Exception:  # noqa: BLE001 - a file the join check reports
                found[name] = []
        return found

    def progress(self) -> tuple:
        """What a turn can change. Equal before and after means idle."""
        return (len(self.submissions), self.measurement_count,
                self.universe_submissions, self.join_submissions)

    # -- the shares --------------------------------------------------------

    def begin_turn(self, dataset: str) -> None:
        """A turn in the focus of one dataset starts."""
        self.focus = dataset
        self._turn_clock = self._clock()
        self._turn_requests = int(self.requests_used() or 0)

    def end_turn(self, extra: bool = False) -> None:
        """The turn ends. Its requests and its seconds go to the focus."""
        name = self.focus
        if name in self.spend and self._turn_clock is not None:
            spent = self.spend[name]
            spent["requests"] += max(0, int(self.requests_used() or 0)
                                     - self._turn_requests)
            spent["seconds"] += max(0.0, self._clock() - self._turn_clock)
            spent["extra_turns" if extra else "turns"] += 1
        self._turn_clock = None

    def _spent(self, dataset: str) -> dict[str, float]:
        """What one dataset spent so far, the running turn included."""
        spent = dict(self.spend.get(dataset) or {})
        if dataset == self.focus and self._turn_clock is not None:
            spent["requests"] = spent.get("requests", 0) + max(
                0, int(self.requests_used() or 0) - self._turn_requests)
            spent["seconds"] = spent.get("seconds", 0.0) + max(
                0.0, self._clock() - self._turn_clock)
        return spent

    def share_spent(self, dataset: str) -> str:
        """Which part of one dataset's share is spent, or ""."""
        spent = self._spent(dataset)
        if spent.get("measurements", 0) >= self.measurements_per_dataset:
            return (f"its share of {self.measurements_per_dataset} key "
                    "measurements is spent")
        if spent.get("requests", 0) >= self.requests_per_dataset:
            return (f"its share of {self.requests_per_dataset} model "
                    "requests is spent")
        if spent.get("seconds", 0.0) >= self.seconds_per_dataset:
            return (f"its share of {int(self.seconds_per_dataset)} seconds "
                    "is spent")
        if spent.get("turns", 0) >= self.turns_per_dataset:
            return f"its share of {self.turns_per_dataset} turns is spent"
        return ""

    def share_left(self, dataset: str) -> str:
        """What is left of one dataset's share, as the prompt says it."""
        spent = self._spent(dataset)
        return (f"{max(0, self.requests_per_dataset - int(spent.get('requests', 0)))}"
                " model request(s), "
                f"{max(0, self.measurements_per_dataset - int(spent.get('measurements', 0)))}"
                " key measurement(s) and "
                f"{max(0, int(self.seconds_per_dataset - spent.get('seconds', 0.0)))}"
                " second(s)")

    def move_on_note(self, dataset: str, why: str) -> str:
        """What the session tells the model when a share is spent."""
        still = [name for name in self.work_order()
                 if name != dataset and not self.done(name)]
        todo = "Submit the best key you already measured for " + dataset
        if self.phase == PHASE_JOINS:
            todo = (f"Submit the join of {dataset} to the master with "
                    "submit_join")
        elif self.needs_join(dataset) and not self.joined(dataset):
            todo += ", and its join to the master with submit_join"
        return (f"The share of {dataset} is spent: {why}. {todo}, then move "
                "on" + (f" to {still[0]}." if still else "."))

    def set_overrides(self, overrides) -> None:
        """The person's decisions, as (dataset, column) pairs."""
        self.overrides = override_pairs(overrides)

    # -- the duplicate step ------------------------------------------------

    def effective(self) -> dict[str, dict]:
        """The key records as the joins read them: a resolved dataset with
        its resolved key (``effective_record``)."""
        return {name: effective_record(record)
                for name, record in self.submissions.items()}

    def apply_resolutions(self, resolutions: dict[str, dict] | None,
                          reader=None, start=None) -> None:
        """Take the outcome of the duplicate step before the joins.

        ``resolutions`` is {dataset: the step's record}. Each key record
        keeps it under ``duplicate_resolution``. A resolved dataset's key
        is then its resolved key (``effective``), and each column the
        rules added to the key enters its universe with the source
        FROM_DUPLICATE_STEP, so a join may name it. ``reader`` is the
        reader of the data after the rules (``duplicate_agent.
        ResolvedReader``), and ``start`` the plan's rule for the running
        master on it (``assembly.session_start``). Every count the session
        kept of the old data is dropped.
        """
        self.resolutions = {str(name): dict(found) for name, found
                            in (resolutions or {}).items() if found}
        for name, found in self.resolutions.items():
            if name in self.submissions:
                self.submissions[name] = dict(self.submissions[name],
                                              duplicate_resolution=found)
            if found.get("status") != "resolved" \
                    or name not in self.universes:
                continue
            named = {entry["variable"] for entry in self.universes[name]}
            roles = {}
            for rule in found.get("rules") or []:
                for column in rule.get("columns") or []:
                    roles[column] = rule.get("role") or key_columns.VISIT
            for column in found.get("resolved_key") or []:
                if column in named:
                    continue
                role = roles.get(column, key_columns.INTERVIEW)
                self.universes[name].append({
                    "variable": column, "role": role,
                    "reason": "the duplicate step added it to the key",
                    "source": FROM_DUPLICATE_STEP})
                named.add(column)
        if reader is not None:
            self.reader = reader
        if start is not None:
            self._start = start
        self._placement = None
        self._stack_counts = {}
        self._suggestions = {}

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
        """Whether a deadline given for the whole session has passed.

        The default deadline is the sum of the time shares, and the shares
        enforce it dataset by dataset (``share_spent``).
        """
        return self.hard_deadline and self.elapsed() >= self.deadline_seconds

    def out_of_measurements(self) -> bool:
        return self.measurement_count >= self.max_measurements

    def all_submitted(self) -> bool:
        return all(name in self.submissions for name in self.datasets)

    def open_datasets(self) -> list[str]:
        """The datasets with no key submitted yet, or with no join yet."""
        return [n for n in self.work_order() if not self.done(n)]

    def measurements_left(self, dataset: str) -> int:
        """The measurements left for one dataset: its share, within the
        survey's cap."""
        survey = self.max_measurements - self.measurement_count
        share = (self.measurements_per_dataset
                 - int(self._spent(dataset).get("measurements", 0)))
        return max(0, min(survey, share))

    def budget_note(self, dataset: str = "") -> str:
        """Why no more measuring is allowed, or "" while it is.

        The survey's caps first, then the share of ``dataset``.
        """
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
        if dataset:
            spent = self._spent(dataset)
            why = ""
            if spent.get("measurements", 0) >= self.measurements_per_dataset:
                why = (f"its share of {self.measurements_per_dataset} key "
                       "measurements is spent")
            elif spent.get("seconds", 0.0) >= self.seconds_per_dataset:
                why = (f"its share of {int(self.seconds_per_dataset)} "
                       "seconds is spent")
            if why:
                return self.move_on_note(dataset, why)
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
              flags: list[dict[str, Any]] | None = None, *,
              master_columns: list[str] | None = None,
              from_dataset: str = "") -> None:
        """One attempt on the path of one dataset. Names and counts only.

        A join attempt also keeps the master-side columns and the dataset
        that brings them.
        """
        path = self.paths.setdefault(dataset, [])
        step = {"step": len(path) + 1, "tool": tool,
                "columns": list(columns),
                "reason": _one_line(reason) or NO_REASON,
                "flags": list(flags or []),
                "outcome": _one_line(outcome, 600)}
        if master_columns is not None:
            step["master_columns"] = list(master_columns)
            step["from_dataset"] = str(from_dataset or "")
        path.append(step)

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
        stop = self.budget_note(dataset)
        if stop:
            return self._refused(dataset, "measure_key", columns, reason,
                                 stop)
        answer = key_tools.measure_key(self.reader, dataset, columns)
        self.measurement_count += 1
        self.spend[dataset]["measurements"] += 1
        self.measurements[dataset].append(answer)
        if not answer["unique"]:
            answer["duplicate_groups"] = key_tools.duplicate_groups(
                self.reader.frame(dataset), columns)
        flagged = self.flagged(dataset, columns)
        if flagged:
            answer["flagged_columns"] = flagged
            answer["flag_note"] = FLAG_NOTE
        answer["measurements_left"] = self.measurements_left(dataset)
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
        stop = self.budget_note(dataset)
        if stop:
            return self._refused(dataset, "explain_duplicates", key, reason,
                                 stop)
        answer = key_tools.explain_duplicates(
            self.reader, dataset, key, dataset_role=self.role(dataset),
            documented=self.documented,
            allowed=self.candidates(dataset)[0])
        self.measurement_count += 1
        self.spend[dataset]["measurements"] += 1
        if answer.get("flagged_columns"):
            answer["flag_note"] = FLAG_NOTE
        answer["measurements_left"] = self.measurements_left(dataset)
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
        if self.phase == PHASE_JOINS:
            return self._refused(
                dataset, "submit_key", columns, reason,
                "submit_key refused: the keys are set. The uniqueness table "
                "showed them, and the duplicate step resolved their "
                "duplicates. Submit the join of each U dataset with "
                "submit_join now.")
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
        self._placement = None
        said = ""
        if kept:
            said = (" The flags of " + ", ".join(row["column"] for row in kept)
                    + " are recorded with your reasons.")
        if self.needs_join(dataset) and not self.joined(dataset):
            said += (f" Now submit the join of {dataset} to the master with "
                     "submit_join." + self.suggestion_text(dataset))
        if record.get("chosen_by_code"):
            said += (" No key you measured is unique, so the record keeps "
                     "the best one you measured: "
                     + " ".join(record["key"]) + ".")
        return (f"recorded for {dataset}: key "
                + (" ".join(record["key"]) if record["key"] else "(none)")
                + f", unique {record['unique']}, duplicates "
                f"{record['duplicates']}." + said + " " + self.open_tail())

    def open_tail(self) -> str:
        """What is still open, as the end of an answer."""
        still_open = self.open_datasets()
        if still_open:
            return "Still open: " + ", ".join(still_open) + "."
        if self.phase == PHASE_KEYS:
            return ("Every dataset has a key. Stop now: the joins come after "
                    "the duplicate step.")
        if self.join_datasets():
            return "Every dataset has a key and every U dataset a join. Stop now."
        return "Every dataset has a key. Stop now."

    # -- the join ----------------------------------------------------------

    def _no_join_needed(self, dataset: str) -> str:
        if not self.master:
            return ("No master is set for this session, so no dataset "
                    "needs a join.")
        if dataset == self.master:
            return (f"{dataset} is the master. Every U dataset joins it, "
                    "and it needs no join itself.")
        return (f"{dataset} is a period slice of the master's module. The "
                "plan appends it to the master, so it needs no join.")

    def _master_side(self, dataset: str, columns: list[str],
                     source: str) -> tuple[str, list[str], str]:
        """(the dataset that brings the columns, the files to measure, the
        refusal).

        The master brings its own columns and the columns of the period
        slices appended to it, so its side is the stack of those files
        that hold every column. Another U dataset brings its own columns
        when the plan joins it first.
        """
        stack = self.stack()

        def holds(name: str) -> bool:
            present = {column for column, _ in self.reader.columns(name)}
            return all(column in present for column in columns)

        if source:
            problem = self._check_dataset(source)
            if not problem and source in self.outside:
                problem = (f"{source} is not relevant to GLD (X), so it "
                           "is not in the plan and brings no column")
            if problem:
                return "", [], problem
            if source == dataset:
                return "", [], (f"the master side cannot be {dataset} "
                                "itself. Name the master, or another U "
                                "dataset that joins first, in from_dataset.")
            if source in stack:
                files = [name for name in stack if holds(name)]
                if not files:
                    return "", [], (
                        "neither the master nor a slice appended to it "
                        "holds " + " ".join(columns) + " together")
                return self.master, files, ""
            if not holds(source):
                return "", [], (f"{source} does not hold "
                                + " ".join(columns) + " together")
            earlier = self.joins.get(source) or {}
            if earlier.get("from_dataset") == dataset:
                return "", [], (
                    f"{source} takes its own join columns from {dataset}, "
                    f"so {dataset} cannot take them from {source}: the plan "
                    "could place neither of them first")
            return source, [source], ""
        files = [name for name in stack if holds(name)]
        if files:
            return self.master, files, ""
        holders = [name for name in self.work_order()
                   if name not in stack and name != dataset
                   and name not in self.outside and holds(name)]
        if len(holders) == 1:
            return self._master_side(dataset, columns, holders[0])
        if not holders:
            return "", [], ("no dataset of the plan holds "
                            + " ".join(columns) + " together, so the master "
                            "side cannot carry them")
        return "", [], ("the master does not hold " + " ".join(columns)
                        + ", and several datasets do: " + ", ".join(holders)
                        + ". Name the one that brings them in from_dataset.")

    def _join_refused(self, dataset: str, left: list[str], right: list[str],
                      source: str, reason: str, status: str, answer: str,
                      measured: dict | None = None) -> str:
        """Keep one refused join attempt, on the path and in the attempts."""
        self.join_submissions += 1
        self._step(dataset, "submit_join", right, reason,
                   "refused: " + _first_line(answer), [],
                   master_columns=left, from_dataset=source)
        attempt = {"master_columns": list(left), "columns": list(right),
                   "from_dataset": source, "reason": reason,
                   "status": status, "refusal": _one_line(answer, 600)}
        if measured:
            attempt["measured"] = _join_counts(measured)
        self.join_attempts.setdefault(dataset, []).append(attempt)
        return answer

    def submit_join(self, dataset: str, master_columns, columns,
                    reason: str = "", from_dataset: str = "",
                    flag_reasons=None) -> str:
        """Measure one join of a U dataset to the master, and keep it when
        the measurement allows it.

        The rule first: both sides inside the universes, no measured
        block, a reason for each flag. Then the counts: an m:m join and a
        join whose two sides share no value are refused. Every attempt is
        on the path, a refused one with its measured reason.
        """
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        if self.joins_later(dataset):
            return ("Not yet: the joins come after the keys. The code first "
                    "shows the uniqueness table, and the duplicate step "
                    "resolves the duplicates of the best keys. Then the "
                    "session asks for the join of each U dataset, measured "
                    "on the data after the rules. Submit the key of each "
                    "dataset now. " + self.open_tail())
        if not self.needs_join(dataset):
            return self._no_join_needed(dataset)
        left = [str(c) for c in master_columns or []]
        right = [str(c) for c in columns or []]
        said = _one_line(reason) or NO_REASON
        source = str(from_dataset or "")
        if not left or len(left) != len(right):
            return self._join_refused(
                dataset, left, right, source, said, JOIN_REFUSED,
                "submit_join needs the master-side columns in master_columns "
                f"and the columns of {dataset} in columns: the same number "
                "on each side, at least one, paired by position.")
        source, files, problem = self._master_side(dataset, left, source)
        if problem:
            return self._join_refused(dataset, left, right, source, said,
                                      JOIN_REFUSED,
                                      f"submit_join refused the join of "
                                      f"{dataset}: {problem}.")
        problem = (self._check_columns(dataset, right, key_columns.JOIN_KEY)
                   or self._check_columns(source, left, key_columns.JOIN_KEY))
        if problem:
            return self._join_refused(dataset, left, right, source, said,
                                      JOIN_REFUSED, problem)
        given = _flag_reason_map(flag_reasons)
        # The master side first, then the U dataset, as the join reads.
        flagged = ([dict(row, dataset=source) for row in
                    self.flagged(source, left, key_columns.JOIN_KEY)]
                   + [dict(row, dataset=dataset) for row in
                      self.flagged(dataset, right, key_columns.JOIN_KEY)])
        missing = [row for row in flagged if row["column"] not in given]
        if missing:
            return self._join_refused(
                dataset, left, right, source, said, JOIN_REFUSED,
                f"submit_join refused the join of {dataset}: it uses flagged "
                "columns with no reason. Give one sentence for each in "
                "flag_reasons, an object from the column name to the "
                "sentence, and submit again:\n"
                + "\n".join(f"  - {row['column']} in {row['dataset']}: flag, "
                            + "; flag, ".join(row["flags"])
                            for row in missing)
                + "\n\nA flag never stops a column. The person reads each "
                  "flag with your sentence.")
        measured = key_tools.measure_link(self.reader, files, left, dataset,
                                          right)
        status, why = join_block(measured)
        if status:
            return self._join_refused(
                dataset, left, right, source, said, status,
                f"submit_join refused the join of {dataset}, "
                f"{join_pairs(left, right)}: {why}. Measured: "
                + join_counts_sentence(dataset, source, files, measured)
                + " Reason again from the names, the labels and the "
                  "categories, and submit another join.", measured)
        kept = [{"dataset": row["dataset"], "column": row["column"],
                 "flags": row["flags"], "model_reason": given[row["column"]]}
                for row in flagged]
        join = {
            "dataset": dataset,
            "from_dataset": source,
            "master_side": list(files),
            "master_columns": left,
            "columns": right,
            "reason": said,
            "cardinality": measured["cardinality"],
            "measured": _join_counts(measured),
            "flags": kept,
            "status": JOIN_ACCEPTED,
        }
        suggestion = self.suggested_join(dataset)
        if suggestion and suggestion.get("master_columns") == left \
                and suggestion.get("columns") == right:
            join["suggested_by"] = suggestion.get("evidence", "")
        self.joins[dataset] = join
        self.join_submissions += 1
        self._placement = None
        self._step(dataset, "submit_join", right, said,
                   f"accepted, {measured['cardinality']}: "
                   + join_counts_sentence(dataset, source, files, measured),
                   kept, master_columns=left, from_dataset=source)
        answer = (f"accepted the join of {dataset} to the master: "
                  f"{join_pairs(left, right)}, "
                  + master_side_phrase(source, files, self.master)
                  + f". Measured {measured['cardinality']}: "
                  + join_counts_sentence(dataset, source, files, measured))
        if kept:
            answer += (" The flags of " + ", ".join(
                f"{row['column']} in {row['dataset']}" for row in kept)
                + " are recorded with your reasons.")
        misfits = self.placement()[1]
        for name, gone in misfits.items():
            if self.phase == PHASE_JOINS and gone.get("waits_for"):
                # It waits for a U dataset whose join comes later in this
                # phase. That is not a misfit yet.
                continue
            answer += (f" In the plan with the other joins, {name} does not "
                       f"fit: {gone['reason']}. Submit another join for "
                       f"{name}.")
        return answer + " " + self.open_tail()

    # -- the suggestions ---------------------------------------------------

    def suggested_join(self, dataset: str) -> dict[str, Any] | None:
        """A join the code suggests for one U dataset, or None.

        The same names first: the deepest key, among the master's (with
        its period column when slices are appended) and the unique keys
        of the other datasets, that shares column names with the key of
        this dataset, or with its universe when it has no key yet. Then a
        link ``find_links`` confirms from a documented mapping or from one
        code concept of a classified lookup. A suggestion is advice in the
        model's view. It is never measured as a join here, and it never
        becomes a step: only a submitted join the code accepted does.
        """
        return self._suggestion(dataset)

    def _suggestion(self, dataset: str, skip=None) -> dict[str, Any] | None:
        """The same-name suggestion, else the link suggestion, the first
        one that ``skip`` does not refuse. Each is found once per state."""
        if not self.needs_join(dataset):
            return None
        here = (len(self.submissions), dataset in self.universes,
                tuple(sorted(self.joins)))
        cached = self._suggestions.get(dataset)
        if not cached or cached[0] != here:
            cached = (here, {})
            self._suggestions[dataset] = cached
        found_by_kind = cached[1]
        for kind, finder in (("same", self._same_name_suggestion),
                             ("link", self._link_suggestion)):
            if kind not in found_by_kind:
                found_by_kind[kind] = finder(dataset)
            found = found_by_kind[kind]
            if found and not (skip and skip(found)):
                return found
        return None

    def tried_joins(self, dataset: str) -> dict[tuple, str]:
        """The joins of one U dataset that cannot be suggested again, each
        with why: its accepted join when it does not fit the plan, and
        every refused attempt. The key is (the master side, its columns,
        the dataset's columns). A master side the model left empty is the
        master."""
        tried: dict[tuple, str] = {}

        def key_of(join: dict) -> tuple:
            return (str(join.get("from_dataset") or self.master),
                    tuple(str(c) for c in join.get("master_columns") or []),
                    tuple(str(c) for c in join.get("columns") or []))

        for attempt in self.join_attempts.get(dataset) or []:
            tried.setdefault(key_of(attempt), "it was refused")
        join = self.joins.get(dataset)
        if join and dataset in self.placement()[1]:
            tried[key_of(join)] = "it is the accepted join that does not fit"
        return tried

    def _same_name_suggestion(self, dataset: str) -> dict[str, Any] | None:
        submissions = self.effective()
        record = submissions.get(dataset) or {}
        own = list(record.get("key") or []) or [
            entry["variable"] for entry in self._entries(dataset)]
        if not own:
            return None
        master = submissions.get(self.master) or {}
        master_key = list(master.get("key") or [])
        if self.group:
            master_key += [entry["variable"] for entry in
                           self._entries(self.master)
                           if entry["role"] == key_columns.PERIOD
                           and entry["variable"] not in master_key]
        candidates = [(self.master, master_key)] if master_key else []
        for other in self.work_order():
            if other == dataset or other in self.stack() \
                    or other in self.outside:
                continue
            found = submissions.get(other) or {}
            # In the phase of the joins every key is known. A U dataset
            # coarser than the master cannot bring the master side: the
            # running master repeats its key. A person file then never
            # joins from a household file of a person master.
            if self.phase == PHASE_JOINS and master.get("key") \
                    and merge_rank(found)[0] < merge_rank(master)[0]:
                continue
            if found.get("key") and found.get("unique"):
                candidates.append((other, list(found["key"])))
        best: tuple[str, list[str]] | None = None
        for source, key in candidates:
            shared = [column for column in key if column in own]
            if shared and (best is None or len(shared) > len(best[1])):
                best = (source, shared)
        if best is None:
            return None
        source, shared = best
        return {"from_dataset": source, "master_columns": shared,
                "columns": list(shared),
                "evidence": f"the key of {source} and the "
                            + ("key" if record.get("key") else "universe")
                            + f" of {dataset} share the names "
                            + " ".join(shared)}

    def _link_suggestion(self, dataset: str) -> dict[str, Any] | None:
        """The link ``find_links`` proposes for one dataset, if any."""
        submissions = self.effective()
        records = [submissions[name] for name in self.work_order()
                   if name in submissions and name not in self.outside]
        if dataset not in self.submissions or not self.master:
            return None
        try:
            links = find_links(self.reader, records, self.roles,
                               self.documented, self.master,
                               [name for name in self.work_order()
                                if name not in self.outside])
        except Exception:  # noqa: BLE001 - no suggestion is no harm
            return None
        for link in links:
            if link.get("right_dataset") != dataset:
                continue
            if link.get("status") in CONFIRMED_LINKS:
                return {"from_dataset": link["left_dataset"],
                        "master_columns": list(link["left_key"]),
                        "columns": list(link["right_key"]),
                        "evidence": str(link.get("evidence") or "")}
            if link.get("reason"):
                return {"hint": f"the code found no confirmed link: "
                                f"{link['reason']}"}
        return None

    def suggestion_text(self, dataset: str) -> str:
        """The suggestion, as the end of an answer or a prompt, or "".

        It never suggests a join that was refused, or the accepted join
        that does not fit the plan (``tried_joins``): that would steer
        the model into the same refusal. When the code's only suggestion
        is such a join, the text says so and suggests nothing.
        """
        tried = self.tried_joins(dataset)

        def skip(found: dict) -> bool:
            return (not found.get("hint") and
                    (str(found.get("from_dataset") or self.master),
                     tuple(found.get("master_columns") or []),
                     tuple(found.get("columns") or [])) in tried)

        found = self._suggestion(dataset, skip)
        if not found:
            gone = self.suggested_join(dataset)
            if not gone or gone.get("hint"):
                return ""
            here = (str(gone.get("from_dataset") or self.master),
                    tuple(gone.get("master_columns") or []),
                    tuple(gone.get("columns") or []))
            why = tried.get(here, "it was refused")
            # A refusal for a rule, such as a source with no universe
            # yet, can stop holding. A count or a misfit does not.
            again = (" Submit that join again only when the reason it was "
                     "refused no longer holds." if why == "it was refused"
                     else "")
            return (" The code has no new suggestion: its suggestion, "
                    f"{join_pairs(gone['master_columns'], gone['columns'])}"
                    f", from {gone['from_dataset']}, is a join already "
                    f"tried, and {why}. Find a join by meaning." + again)
        if found.get("hint"):
            return f" The code suggests nothing: {found['hint']}."
        return (" A suggestion from the code, not measured as a join yet: "
                f"{join_pairs(found['master_columns'], found['columns'])}, "
                f"from {found['from_dataset']} ({found['evidence']}). Submit "
                "it, or a join you find by meaning.")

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

        When no key the agent measured is unique, the record keeps the
        BEST key it measured inside the identification universe with no
        block: the fewest duplicate rows, then the fewest columns, then
        the first measured (``best_measured_key``). The model's own
        submission stays in ``submitted_key``. A flagged column of a key
        the code chose keeps the model's reason when the submission kept
        it too, and no reason otherwise, so every panel says the model
        gave none.
        """
        submitted = [str(c) for c in columns or []]
        columns = list(submitted)
        best = self.best_measured_key(dataset, submitted)
        chosen_by_code = bool(best) and best != submitted
        if chosen_by_code:
            given = {str(row.get("column")): str(row.get("model_reason")
                                                 or "")
                     for row in flags or []}
            flags = [{"column": row["column"], "flags": row["flags"],
                      "model_reason": given.get(row["column"], "")}
                     for row in self.flagged(dataset, best)]
            columns = list(best)
            if not submitted or str(level) not in key_columns.LEVELS:
                level = ""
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
        said = " ".join(str(note or "").split())[:300]
        if chosen_by_code:
            said = ("No key the agent measured is unique, so the code keeps "
                    "the best one it measured: " + " ".join(columns) + ", "
                    f"with {measured['duplicates']} duplicate row(s)"
                    + (f". The agent submitted {' '.join(submitted)}"
                       if submitted else ". The agent submitted no key")
                    + "." + (f" {said}" if said else ""))
        elif not columns and status == NOT_UNIQUE:
            found_unique = [list(attempt["key"]) for attempt
                            in self.measurements.get(dataset, [])
                            if attempt.get("unique") and all(
                                self.decide(dataset, column).allowed
                                for column in attempt["key"])]
            said = (("The agent measured a unique key, "
                     + " ".join(found_unique[0]) + ", and submitted no key."
                     if found_unique else
                     "Keys were measured, but none of them is inside the "
                     "identification universe with no block as it stands, "
                     "so no key is kept.") + (f" {said}" if said else ""))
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
            "note": said,
            "status": status,
            **({"submitted_key": submitted, "chosen_by_code": True}
               if chosen_by_code else {}),
        }

    def best_measured_key(self, dataset: str,
                          submitted: list[str] | None = None
                          ) -> list[str] | None:
        """The best key measured on one dataset, or None.

        The candidates are the keys the agent measured and the key it
        submitted, each inside the identification universe with no block
        as the universe stands. None when a candidate is unique (the key
        the agent submits then decides, as it always did) or when there is
        no candidate. Otherwise the fewest duplicate rows win, then the
        fewest columns, then the first measured. The counts are the ones
        the session measured.
        """
        submitted = [str(c) for c in submitted or []]
        counts: dict[tuple[str, ...], dict] = {}
        for attempt in self.measurements.get(dataset, []):
            counts.setdefault(tuple(attempt["key"]), attempt)
        if submitted and tuple(submitted) not in counts:
            try:
                counts[tuple(submitted)] = key_tools.measure_key(
                    self.reader, dataset, submitted)
            except KeyError:
                pass
        ranked = []
        for order, (key, found) in enumerate(counts.items()):
            if not key or not all(self.decide(dataset, column).allowed
                                  for column in key):
                continue
            if found.get("unique"):
                return None
            ranked.append((int(found.get("duplicates") or 0), len(key),
                           order, list(key)))
        if not ranked:
            return None
        return min(ranked)[3]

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
        elif record.get("chosen_by_code"):
            # The best key the agent measured, and why it submitted none.
            record["note"] = f"{record['note']} ({reason})"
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
            if name == "submit_join":
                return self.submit_join(
                    str(args.get("dataset", "")),
                    args.get("master_columns") or [],
                    args.get("columns") or [],
                    str(args.get("reason") or ""),
                    str(args.get("from_dataset") or ""),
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
# the joins: submitted by the model, measured by the code
# ---------------------------------------------------------------------------

# The counts a join record keeps from ``key_tools.measure_link``.
_JOIN_COUNT_FIELDS = (
    "file_a", "files_a", "columns_a", "file_b", "columns_b", "names_differ",
    "rows_a", "rows_b", "distinct_a", "distinct_b", "unique_a", "unique_b",
    "rows_with_a_missing_key_value_a", "rows_with_a_missing_key_value_b",
    "distinct_shared", "matched_rows_a", "unmatched_rows_a",
    "matched_rows_b", "unmatched_rows_b", "columns", "cardinality")


def _join_counts(measured: dict[str, Any]) -> dict[str, Any]:
    """The counts of one join measurement, as the record keeps them."""
    return {name: measured[name] for name in _JOIN_COUNT_FIELDS
            if name in measured}


def join_pairs(left, right) -> str:
    """The pairs of a join: ``hhid pid = hhid line``, a name once when the
    two sides share it."""
    left = [str(c) for c in left or []]
    right = [str(c) for c in right or []]
    if left == right:
        return " ".join(left)
    return " ".join(left) + " = " + " ".join(right)


def join_block(measured: dict[str, Any]) -> tuple[str, str]:
    """(the status, the reason) of a measured block on one join, or ("", "").

    Two of the measured blocks live here: an m:m join and a join whose
    two sides share no value. The third, a column with fractional
    values, stops the column before anything is measured.
    """
    if measured.get("cardinality") == "m:m":
        return MANY_TO_MANY, ("neither side is unique on the join columns, "
                              "so the join would be m:m and would invent "
                              "rows")
    if not measured.get("distinct_shared"):
        return NO_OVERLAP, ("the two sides share no value of the join "
                            "columns, so the join would match no row")
    return "", ""


def master_side_phrase(source: str, files, master: str = "") -> str:
    """Where the master-side columns come from, in a few words."""
    files = [str(name) for name in files or [] if name]
    if len(files) > 1:
        return (f"from {files[0]} with " + ", ".join(files[1:])
                + " appended")
    if source and master and source != master:
        return f"from {source}, a U dataset the plan joins first"
    return f"from {source or (files[0] if files else 'the master')}"


def join_counts_sentence(dataset: str, source: str, files,
                         measured: dict[str, Any]) -> str:
    """The counts of one join measurement, in sentences. Counts only."""
    files = [str(name) for name in files or [] if name] or [source]
    side = (files[0] if len(files) == 1 else
            files[0] + " with " + ", ".join(files[1:]) + " appended")

    def unique(flag) -> str:
        return "unique" if flag else "not unique"

    rows_a, rows_b = int(measured.get("rows_a") or 0), \
        int(measured.get("rows_b") or 0)
    return (f"the master side, {side}, holds {rows_a} row(s) with "
            f"{int(measured.get('distinct_a') or 0)} distinct "
            f"combination(s), {unique(measured.get('unique_a'))}; {dataset} "
            f"holds {rows_b} row(s) with "
            f"{int(measured.get('distinct_b') or 0)}, "
            f"{unique(measured.get('unique_b'))}. "
            f"{int(measured.get('distinct_shared') or 0)} distinct "
            f"combination(s) are on both sides: "
            f"{int(measured.get('matched_rows_a') or 0)} of {rows_a} row(s) "
            f"of the master side and {int(measured.get('matched_rows_b') or 0)}"
            f" of {rows_b} row(s) of {dataset} find a partner.")


def join_sentence(join: dict[str, Any], master: str = "") -> str:
    """One accepted join as the reports say it: the pairs, where the
    master side comes from, the measured cardinality, the counts and the
    model's reason."""
    measured = join.get("measured") or {}
    said = (f"{join.get('dataset')} joins the master on "
            f"{join_pairs(join.get('master_columns'), join.get('columns'))}, "
            + master_side_phrase(join.get("from_dataset", ""),
                                 join.get("master_side"), master)
            + f", measured {join.get('cardinality')}: "
            + join_counts_sentence(str(join.get("dataset")),
                                   str(join.get("from_dataset") or ""),
                                   join.get("master_side"), measured))
    reason = str(join.get("reason") or "").strip().rstrip(".")
    if reason:
        said += f" The model's reason: {reason}."
    return said


# The advice a refusal ends with. It is for the model, not for the record.
_REFUSAL_ADVICE = " Reason again from the names"


def attempt_sentence(attempt: dict[str, Any]) -> str:
    """One refused join attempt, with its measured reason."""
    pairs = join_pairs(attempt.get("master_columns"), attempt.get("columns"))
    source = attempt.get("from_dataset")
    said = (pairs or "(no column)") + (f" from {source}" if source else "")
    refusal = str(attempt.get("refusal") or "").strip()
    refusal = refusal.split(": ", 1)[1] if refusal.startswith(
        "submit_join refused") and ": " in refusal else refusal
    refusal = refusal.split(_REFUSAL_ADVICE, 1)[0]
    times = int(attempt.get("times") or 1)
    return (said + " was refused" + (f" {times} times" if times > 1 else "")
            + ": " + _first_line(refusal).rstrip("."))


def distinct_attempts(attempts) -> list[dict[str, Any]]:
    """The refused attempts, each distinct one once, with how many times.

    A model that submits the same refused join again adds nothing to the
    reason a person reads, only a count.
    """
    out: list[dict[str, Any]] = []
    seen: dict[tuple, dict[str, Any]] = {}
    for attempt in attempts or []:
        here = (str(attempt.get("from_dataset") or ""),
                tuple(attempt.get("master_columns") or []),
                tuple(attempt.get("columns") or []),
                str(attempt.get("status") or ""))
        if here in seen:
            seen[here]["times"] = int(seen[here].get("times") or 1) + 1
            continue
        entry = dict(attempt)
        seen[here] = entry
        out.append(entry)
    return out


def merge_rank(record: dict) -> tuple[int, int, str]:
    """Coarsest level first, then the shortest key, then the file name.

    The order matters because a 1:m step makes the running master repeat
    its key. A household file merged onto a household master is 1:1 or
    m:1 and changes nothing; the person roster then joins 1:m; the job
    roster then joins 1:m on the deeper key the person roster brought
    in. A lookup, a crosswalk or an aggregate table goes last: it joins
    m:1 on a code the survey files bring in.
    """
    level = str(record.get("grain") or record.get("level") or "")
    rank = (key_columns.LEVELS.index(level) if level in key_columns.LEVELS
            else len(key_columns.LEVELS))
    return rank, len(record.get("key") or []), str(record.get("dataset"))


def names_after_join(columns, left, right) -> dict[str, str]:
    """Each column of a U dataset, with the name the running master holds
    it under after the merge of that dataset.

    ``left`` and ``right`` are the join, paired by position: the running
    master's columns and the U dataset's columns. A join column of the U
    dataset takes the master's name. A column of the U dataset that has
    one of those names already, and is not a join column, is dropped
    before the merge, because the master's key column wins. It maps to
    "": the running master does not hold it. Every other column keeps its
    name. ``assembly.merge_details`` writes the rename and the drop of
    the do-file with this rule, so the plan and Stata agree.
    """
    rename = {str(theirs): str(ours) for ours, theirs
              in zip(left or [], right or []) if ours != theirs}
    targets = set(rename.values())
    return {str(column): (rename[str(column)] if str(column) in rename
                          else "" if str(column) in targets
                          else str(column))
            for column in columns or []}


def running_names(join: dict, held_as: dict[str, dict[str, str]]
                  ) -> list[str]:
    """The master columns of a join, in the names the running master holds.

    A join can take its master columns from another U dataset, in that
    dataset's own names. The merge of that dataset renamed its join
    columns to the running master's names, so ``held_as[from_dataset]``
    translates them (``names_after_join``). A column that merge dropped
    gives "". The master and its slices keep their own names.
    """
    names = held_as.get(str(join.get("from_dataset") or "")) or {}
    return [names.get(str(c), str(c)) for c in join.get("master_columns")
            or []]


def _m_to_m_reason(name: str, join: dict, own: list[str], left: list[str],
                   counted_on: list[str], multiplied: list[str],
                   running_key: list[str], running_unique: bool,
                   stack: list[str]) -> str:
    """Why one join would be m:m at its place, in the words of what decided.

    The reason says "the running master repeats" only when a count showed
    it: ``counted_on`` names the files whose rows were counted. When only
    the key rule decides, the reason says that the plan cannot show that
    the running master is unique on the columns, and why.
    """
    source = str(join.get("from_dataset") or "")
    right = [str(c) for c in join.get("columns") or []]
    said = (f"its join {join_pairs(own, right)} was measured "
            f"{join.get('cardinality')} against {source}, but ")
    held_here = ("" if left == own else
                 f" (in the running master, {' '.join(left)})")
    if counted_on:
        files = (counted_on[0] if len(counted_on) == 1 else
                 ", ".join(counted_on[:-1]) + " and " + counted_on[-1]
                 + " together")
        return (said + f"the running master repeats {' '.join(own)}"
                f"{held_here}: a count of the rows of {files} shows it, and "
                f"{name} repeats it too, so the join would be m:m and would "
                "invent rows")
    if multiplied:
        why = (f" after {', '.join(multiplied)} joined 1:m: the running "
               f"master then holds one row per row of {multiplied[-1]}, "
               f"keyed on {' '.join(running_key)}")
    else:
        files = ("the master" if len(stack) < 2 else
                 "the master and its appended slices")
        why = (f": no count of the rows of {files} covers "
               f"{' '.join(left)}, and the running master is keyed on "
               f"{' '.join(running_key)}")
    cover = (f", which {' '.join(left)} does not cover" if running_unique
             else "; the plan cannot show that it is unique even on that "
                  "key")
    return (said + "the plan cannot show that the running master is unique "
            f"on {' '.join(own)}{held_here}{why}{cover}. {name} repeats "
            f"{' '.join(right)}, so the join could be m:m and would invent "
            "rows")


def place_joins(joins: dict[str, dict], records: dict[str, dict],
                stack: list[str], running_key: list[str],
                running_unique: bool,
                columns: dict[str, list[str]] | None = None,
                stack_unique=None
                ) -> tuple[list[tuple[str, str]], dict[str, dict]]:
    """(the joins in plan order with the cardinality each has there, the
    joins that do not fit with their status and reason).

    Every join is decided against the RUNNING master: the master after
    the appends and after every join placed before it. ``running_key``
    and ``running_unique`` describe it after the appends (the append key
    and ``assembly._appended_is_unique``). A join whose master side comes
    from another U dataset waits until that dataset is placed. Its master
    columns are read in the names the running master holds them under
    (``running_names``): the merge of that dataset renamed its own join
    columns to the master's names.

    The uniqueness of the master side is COUNTED when a count can show
    it. Before any 1:m step, the running master holds the rows of the
    stack of the master and its slices, so ``stack_unique(names)``
    counts the stack on the running names. It gives None when a file of
    the stack lacks one of them, and then a join from the stack keeps the
    uniqueness submit_join measured. A 1:m step makes the running master
    hold one row per row of that dataset. After it, and for a column no
    file of the stack holds, only the key rule decides: the running
    master is unique on the join columns when they cover its key, the
    key of the last 1:m dataset in the master's names. A join that would
    be m:m against the running master, and a join that waits for a
    dataset the plan cannot place, do not fit. The reason says "repeats"
    only when a count showed it. The order among the joins that fit is
    ``merge_rank``. ``records`` are the key records by dataset.

    ``columns`` gives the columns of each file of the stack and of each
    U dataset. With it, a join whose master column the running master
    does not hold at its place does not fit either: Stata would stop
    with r(111) on it.
    """
    placed = set(stack)
    running_key = list(running_key or [])
    running_unique = bool(running_unique)
    multiplied: list[str] = []
    order: list[tuple[str, str]] = []
    waiting = [name for name in joins]
    why: dict[str, dict] = {}
    # Each placed dataset: its own column -> the running master's name.
    held_as: dict[str, dict[str, str]] = {}
    held: set[str] | None = None
    if columns is not None:
        held = {str(c) for name in stack for c in columns.get(name) or []}
    while waiting:
        chosen = None
        why = {}
        for name in sorted(waiting, key=lambda n: merge_rank(
                records.get(n) or {"dataset": n})):
            join = joins[name]
            source = str(join.get("from_dataset") or "")
            own = list(join.get("master_columns") or [])
            pairs = join_pairs(own, join.get("columns"))
            if source not in placed:
                pending = source not in joins
                why[name] = {
                    "status": JOIN_DOES_NOT_FIT,
                    "waits_for": source if pending else "",
                    "reason": (f"its join {pairs}"
                               f" takes {' '.join(own)} from {source}, and "
                               + (f"{source} has no join of its own"
                                  if pending else
                                  f"the plan cannot place {source} before "
                                  "it"))}
                continue
            left = running_names(join, held_as)
            if held is not None:
                gone = [(mine, now) for mine, now in zip(own, left)
                        if not now or now not in held]
                if gone:
                    why[name] = {
                        "status": JOIN_DOES_NOT_FIT,
                        "reason": (f"its join {pairs} takes "
                                   f"{' '.join(own)} from {source}, but "
                                   + "; ".join(
                                       (f"the merge of {source} drops its "
                                        f"column {mine}, because a join "
                                        f"column of {source} takes the "
                                        f"name {mine}" if not now else
                                        f"the running master holds no "
                                        f"column {now} at this step")
                                       for mine, now in gone)
                                   + ", so Stata would find no such column")}
                    continue
            measured = join.get("measured") or {}
            using_unique = bool(measured.get("unique_b"))
            # The files whose rows a count showed the master side on, and
            # that count. None: no count decides, and the key rule does.
            counted: bool | None = None
            counted_on: list[str] = []
            if not multiplied:
                if stack_unique is not None:
                    counted = stack_unique(list(left))
                    counted_on = list(stack)
                if counted is None and source in stack:
                    counted = bool(measured.get("unique_a"))
                    counted_on = [str(n) for n in join.get("master_side")
                                  or [source]]
            master_unique = (bool(counted) if counted is not None else
                             running_unique
                             and set(running_key) <= set(left))
            word = key_tools.cardinality_word(master_unique, using_unique)
            if word == "m:m":
                why[name] = {
                    "status": JOIN_DOES_NOT_FIT,
                    "reason": _m_to_m_reason(
                        name, join, own, left,
                        counted_on if counted is not None else [],
                        multiplied, running_key, running_unique, stack)}
                continue
            chosen = (name, word)
            break
        if chosen is None:
            break
        name, word = chosen
        waiting.remove(name)
        order.append(chosen)
        placed.add(name)
        join = joins[name]
        right = [str(c) for c in join.get("columns") or []]
        mapping = names_after_join(
            columns.get(name) or right if columns is not None else right,
            running_names(join, held_as), right)
        held_as[name] = mapping
        if held is not None:
            held |= {now for now in mapping.values() if now}
        if word == "1:m":
            multiplied.append(name)
            record = records.get(name) or {}
            key = list(record.get("key") or right)
            running_key = [mapping.get(column) or column for column in key]
            running_unique = (bool(record.get("unique"))
                              if record.get("key") else
                              bool((join.get("measured") or {})
                                   .get("unique_b")))
    return order, {name: why.get(name, {
        "status": JOIN_DOES_NOT_FIT,
        "reason": "the plan could not place its join"}) for name in waiting}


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
    label = _cell(entry.get("label"))
    if label and entry.get("label_mark"):
        label += f" ({_cell(entry['label_mark'])})"
    parts = [_cell(entry["variable"]),
             label or "(no label)",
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
    for entry in key_tools.variable_view(
            session.reader, dataset,
            proposed=session.proposed_labels.get(dataset)):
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
        "counts. No data value is shown. A label that only repeats the "
        "variable name, and a category text that only repeats its code, "
        "are shown as no label. A label marked \"" + PROPOSED_MARK + "\" "
        "came from the survey's label proposals, not from the file.",
        "",
    ]
    for name in session.work_order():
        frame = session.reader.frame(name)
        lines.append(f"{name}: {len(frame)} rows, {len(frame.columns)} "
                     "variables.")
        lines.append("  The classification says it is "
                     + key_columns.role_sentence(session.role(name)) + ".")
        if session.master:
            lines.append("  " + position_sentence(session, name))
        lines += variable_view_text(session, name)
        lines.append("")
    order = session.work_order()
    lines += [
        f"Each dataset has its own share: at most "
        f"{session.requests_per_dataset} model requests, "
        f"{session.measurements_per_dataset} key measurements and "
        f"{int(session.seconds_per_dataset)} seconds. Each measure_key and "
        "each explain_duplicates call on a dataset counts one of its "
        "measurements. When a share is spent, the session tells you to move "
        "on. Measure, do not guess.",
        "",
        "Work dataset by dataset, in this order: " + ", ".join(order)
        + ". Give a reason with every measurement. Call submit_key once per "
          "dataset, with a reason for each flagged column you keep"
        + (", and submit_join once per U dataset"
           if session.master and session.phase != PHASE_KEYS else "")
        + ".",
        *(["", "The joins come later. After the keys, the code shows the "
           "uniqueness table, and the duplicate step resolves the "
           "duplicates of the best keys. Then the session asks for the join "
           "of each U dataset, measured on the data after those rules."]
          if session.master and session.phase == PHASE_KEYS else []),
        "",
        f"Start with {order[0]} now: submit its identification universe and "
        "test plan, then measure its key."
        if order else ""]
    return "\n".join(lines)


def position_sentence(session: KeySession, name: str) -> str:
    """Where one dataset stands, as the prompt says it."""
    where = session.position(name)
    if where == MASTER_POSITION:
        return "The classification marks it M, the master."
    if where == APPENDED:
        return ("It is a period slice of the master's module: the plan "
                "appends it to the master, and it needs no join.")
    if session.phase == PHASE_KEYS:
        return ("The classification marks it U: it must join the master. "
                "The session asks for its join after the duplicate step.")
    return ("The classification marks it U: it must join the master, and "
            "you submit its join with submit_join.")


def focus_prompt(session: KeySession, name: str) -> str:
    """The next turn in the focus of one dataset: what is still missing."""
    lines = [f"Work on {name} now. " + position_sentence(session, name)
             if session.master else f"Work on {name} now."]
    if not session.has_universe(name):
        lines.append("It has no identification universe yet. Call "
                     "submit_universe for it with its test plan, then "
                     "measure keys inside it.")
    elif name not in session.submissions and session.phase != PHASE_JOINS:
        lines.append("Measure the next key set of its plan, with a reason, "
                     "then call submit_key. Submit the best key you have "
                     "even when it leaves duplicates.")
    if session.needs_join(name) and not session.joined(name):
        misfit = session.placement()[1].get(name)
        if misfit:
            lines.append("Its accepted join does not fit the plan: "
                         + misfit["reason"] + ". Submit another join.")
        else:
            lines.append("Submit its join to the master with submit_join: "
                         "the master's columns and its own columns that "
                         "hold the same codes, by position."
                         + session.suggestion_text(name))
    lines.append(f"Its share has {session.share_left(name)} left.")
    rest = [other for other in session.open_datasets() if other != name]
    if rest:
        lines.append("Still open after it: " + ", ".join(rest) + ".")
    return "\n".join(lines)


def resolved_lines(session: KeySession) -> list[str]:
    """What the duplicate step did to each key, as the joins prompt says
    it. Names, counts and the rules only."""
    lines = []
    for name in session.work_order():
        record = session.submissions.get(name) or {}
        found = session.resolutions.get(name) or {}
        if found.get("status") == "resolved":
            rules = ", ".join(str(rule.get("rule"))
                              for rule in found.get("rules") or [])
            lines.append(f"  {name}: its best key "
                         + " ".join(record.get("key") or [])
                         + f" left {record.get('duplicates', 0)} duplicate "
                         f"row(s). The rules {rules} resolve them. Its key "
                         "is now " + " ".join(found.get("resolved_key") or [])
                         + f", unique in {found.get('rows_after')} row(s).")
        elif record.get("duplicates"):
            lines.append(f"  {name}: its key "
                         + " ".join(record.get("key") or [])
                         + f" still repeats in {record['duplicates']} "
                         "row(s). No rule resolves them.")
    return lines


def joins_prompt(session: KeySession, survey_id: str) -> str:
    """The first turn of the phase of the joins.

    The keys are set, the uniqueness table showed them, and the duplicate
    step ran. The prompt says what the step did to each key, then asks
    for the join of each U dataset, measured on the data after the rules.
    """
    order = session.join_order()
    lines = [f"Survey {survey_id}. The keys are set. The uniqueness table "
             "showed them, and the duplicate step ran."]
    resolved = resolved_lines(session)
    if resolved:
        lines += ["What the duplicate step did:"] + resolved
        lines.append("Every count from now on is measured on the data after "
                     "these rules, which is what Stata merges.")
    else:
        lines.append("No key needed a duplicate rule.")
    lines.append("")
    lines.append("The keys:")
    for name in session.work_order():
        record = effective_record(session.submissions.get(name))
        lines.append(f"  {name} ({session.position(name)}): "
                     + (" ".join(record.get("key") or []) or "no key")
                     + (", unique" if record.get("unique") else
                        f", {record.get('duplicates', 0)} duplicate row(s)"
                        if record.get("key") else ""))
    lines.append("")
    if not order:
        lines.append("No dataset needs a join. Stop now.")
        return "\n".join(lines)
    lines.append("Submit the join of each U dataset with submit_join, in "
                 "this order: " + ", ".join(order) + ". The names may "
                 "differ, paired by position. The master side may be the "
                 "master, a slice appended to it, or another U dataset "
                 "named in from_dataset.")
    lines.append("")
    lines.append(focus_prompt(session, order[0]))
    return "\n".join(lines)


def extra_prompt(session: KeySession, name: str) -> str:
    """The one more turn of a U dataset that has no join that fits.

    It names the accepted join that does not fit, with the reason, and
    each refused attempt with its measured reason, so the model reasons
    again from what was measured. The code's suggestion is never one of
    those joins (``suggestion_text``). Names, counts and the model's
    words only.
    """
    misfit = session.placement()[1].get(name)
    join = session.joins.get(name) if misfit else None
    if join:
        pairs = join_pairs(join.get("master_columns"), join.get("columns"))
        accepted = (f"its accepted join, {pairs}, from "
                    f"{join.get('from_dataset') or session.master}, does not "
                    f"fit the plan: {misfit['reason']}.")
    else:
        accepted = "it has no accepted join to the master."
    lines = [f"One more turn for {name}. Its share is spent, and "
             + accepted]
    attempts = distinct_attempts(session.join_attempts.get(name) or [])
    if attempts:
        lines.append("Each refused join attempt so far, with its measured "
                     "reason:")
        lines += [f"  {number}. {attempt_sentence(attempt)}."
                  for number, attempt in enumerate(attempts, 1)]
    elif join:
        lines.append("No join of it was refused. The accepted join above is "
                     "the only join submitted for it.")
    else:
        lines.append("No join of it was submitted yet.")
    lines.append("Submit a join with submit_join: the master's columns and "
                 f"the columns of {name} that hold the same codes, by "
                 "position. The names may differ. The master side may be the "
                 "master, a slice appended to it, or another U dataset named "
                 "in from_dataset." + session.suggestion_text(name))
    lines.append(f"When no join of {name} can hold, submit none: the plan "
                 f"then names {name} as a dataset with no join, and a person "
                 "sets it.")
    return "\n".join(lines)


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
        if "master_columns" in step:
            # A join attempt: the master's columns, then the dataset's.
            columns = (join_pairs(step.get("master_columns"),
                                  step.get("columns")) or "(no column)")
            if step.get("from_dataset"):
                columns += f", from {step['from_dataset']}"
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


def join_lines(record: dict | None, master: str = "") -> list[str]:
    """The join of one key record to the master, as plain text lines.

    The master and a slice appended to it need no join. A U dataset shows
    its accepted join, the master's columns = its columns, the measured
    cardinality, the counts and the model's reason, or that it has none,
    and each refused attempt with its measured reason. Names, counts and
    the model's words only.
    """
    record = record or {}
    position = record.get("position")
    if position == MASTER_POSITION:
        return ["The master: every U dataset joins it."]
    if position == APPENDED:
        return ["A period slice of the master's module: the plan appends "
                "it, so it needs no join."]
    if position != USED:
        return []
    lines = []
    join = record.get("join")
    if join:
        lines.append(_sentence(join_sentence(join, master)))
        for row in join.get("flags") or []:
            lines.append("Flag: " + _flag_phrase(row) + ".")
    elif record.get("join_problem"):
        lines.append(f"No join that fits the plan: "
                     f"{_sentence(record['join_problem'])}")
    else:
        lines.append("No join: the key agent submitted no join that the "
                     "measurement accepts.")
    attempts = distinct_attempts(record.get("join_attempts") or [])
    if attempts:
        lines.append("Refused join attempts:")
        lines += [f"{number}. {_sentence(attempt_sentence(attempt))}"
                  for number, attempt in enumerate(attempts, 1)]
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
                  max_requests: int | None = None,
                  max_turns: int | None = None,
                  overrides=None, phase: str = PHASE_BOTH) -> dict[str, Any]:
    """One bounded session over every dataset of one survey, or one phase
    of it.

    The caller builds the session first, because the runner needs the
    session's tools and its dispatch before the first request.

    ``phase`` is PHASE_BOTH, the one session of the keys and the joins;
    PHASE_KEYS, the universes and the keys alone, before the uniqueness
    table and the duplicate step; or PHASE_JOINS, the join of each U
    dataset, after the duplicate step, on the data after its rules. The
    two phases run on the same session and the same runner, so the
    shares, the request ceiling and the turn count run over both, and the
    worst case of ``survey_caps`` holds for the whole session.

    The session works dataset by dataset, in the work order: the master,
    the slices appended to it, then the U datasets. Each turn has one
    dataset in focus, and its requests, its seconds and the turn itself
    go to that dataset's share. A dataset gets turns until it is done (a
    key, and for a U dataset a join that fits the plan) or its share is
    spent, and then the session moves on. So one hard dataset cannot
    starve the others. After that, each U dataset with no join that fits
    gets one more focused turn, with the measured reason of each failed
    attempt (``extra_prompt``).

    ``max_requests`` and ``max_turns`` are hard ceilings for the whole
    session. None gives the worst case of the shares (``survey_caps``).

    ``overrides`` is the person's decisions, a set of (dataset, column)
    pairs the block on fractional values may not stop. None keeps the
    ones the session holds.

    Returns the per-dataset records and what the session spent. A model
    failure ends the session and keeps every record already submitted:
    the datasets that were solved stay solved. A dataset the model gave
    no universe gets the status no_universe_from_model, and no rule
    fills in.
    """
    if phase not in PHASES:
        raise ValueError(f"unknown phase {phase!r}")
    session.phase = phase
    datasets = session.datasets
    if overrides is not None:
        session.set_overrides(overrides)
    # The caps of the whole session: every U dataset needs a join, also
    # in the phase of the keys, where the joins wait.
    joins = [name for name in session.work_order()
             if session.master and session.position(name) == USED]
    caps = survey_caps(len(datasets), len(joins))
    ceiling = (caps["worst_case_sends"] if max_requests is None
               else int(max_requests))
    turn_cap = caps["max_turns"] if max_turns is None else int(max_turns)
    # The joins phase gets its own clock, its own ceilings and fresh
    # shares. The keys phase, the uniqueness table and the duplicate
    # step, with the wait for the person's own typed yes, run before it
    # on the same session, the same runner and the same wall clock.
    # Without the reset, a big survey opens the joins phase with the
    # whole budget spent: the phase stops before its first turn, and
    # every U dataset reads "the key agent submitted no join for it"
    # with no attempt and no reason.
    base_requests = _requests_of(runner) if phase == PHASE_JOINS else 0
    base_turns = session.turns_used if phase == PHASE_JOINS else 0
    if phase == PHASE_JOINS:
        session.started = session._clock()
        for name in session.join_order():
            spent = session.spend.get(name)
            if spent is None or session.done(name):
                continue
            spent.update(requests=0, measurements=0, seconds=0.0,
                         turns=0, extra_turns=0, stop="")
    session.requests_left = lambda: ceiling - (_requests_of(runner)
                                               - base_requests)
    session.requests_used = lambda: _requests_of(runner)
    result: dict[str, Any] = {"survey": survey_id, "datasets": [],
                              "errors": [], "turns": 0, "requests": 0,
                              "measurements": 0, "seconds": 0.0,
                              "stop_reason": "", "status": "done",
                              "phase": phase,
                              "caps": dict(caps, request_ceiling=ceiling,
                                           turn_cap=turn_cap),
                              "extra_turns": []}
    if not datasets:
        result["stop_reason"] = "the survey holds no dataset"
        result["status"] = "no_datasets"
        return result

    opening = (joins_prompt(session, survey_id or "this survey")
               if phase == PHASE_JOINS
               else opening_prompt(session, survey_id or "this survey"))
    # "note" is what the session tells the model when it moves on from a
    # dataset whose share is spent. It opens the next turn.
    state = {"first": True, "worked": session.worked, "stop": "",
             "failed": False, "note": ""}

    def ceiling_reached() -> str:
        if session.turns_used - base_turns >= turn_cap:
            return f"the turn cap of {turn_cap}"
        if _requests_of(runner) - base_requests >= ceiling:
            return f"the model request cap of {ceiling}"
        if session.out_of_time():
            return f"the time limit of {int(session.deadline_seconds)}s"
        return ""

    def turn(name: str, text: str, extra: bool = False) -> bool | None:
        """One turn in the focus of ``name``. True when it did something,
        False when it was idle, None when the model call failed."""
        before = session.progress()
        session.begin_turn(name)
        try:
            runner.run_turn(text)
        except Exception as exc:  # noqa: BLE001 - one row, never a crash
            session.end_turn(extra)
            result["errors"].append(f"{type(exc).__name__}: {exc}")
            state["stop"] = "the model call failed"
            state["failed"] = True
            return None
        session.end_turn(extra)
        result["turns"] += 1
        session.turns_used += 1
        return session.progress() != before

    order = (session.join_order() if phase == PHASE_JOINS
             else session.work_order())
    last_call = False
    for name in order:
        idle = 0
        while not session.done(name) and not state["stop"]:
            if session.out_of_measurements():
                if last_call:
                    state["stop"] = (f"the measurement cap of "
                                     f"{session.max_measurements}")
                    break
                # One last turn to collect the submissions, then stop.
                last_call = True
                text = session.budget_note()
            else:
                why = session.share_spent(name)
                if why:
                    session.spend[name]["stop"] = why
                    state["note"] = session.move_on_note(name, why)
                    break
                text = opening if state["first"] else focus_prompt(session,
                                                                   name)
                if state["note"] and not state["first"]:
                    text = state["note"] + "\n\n" + text
                state["note"] = ""
            stop = ceiling_reached()
            if stop:
                state["stop"] = stop
                break
            state["first"] = False
            worked = turn(name, text)
            if worked is None:
                break
            if worked:
                idle = 0
                state["worked"] = True
                session.worked = True
                continue
            idle += 1
            if idle >= MAX_IDLE_TURNS:
                if not state["worked"]:
                    state["stop"] = ("the agent stopped measuring and "
                                     "stopped submitting")
                else:
                    session.spend[name]["stop"] = ("the agent stopped "
                                                   "working on it")
                break
        if state["stop"] or all(session.done(n) for n in order):
            break

    # One more focused turn for each U dataset with no join that fits,
    # with the measured reason of each failed attempt. It is skipped only
    # when the model failed, stopped answering, or a ceiling was reached.
    if not state["stop"] or state["stop"].startswith("the measurement cap"):
        for name in session.join_datasets():
            if session.joined(name, strict=True):
                continue
            stop = ceiling_reached()
            if stop:
                state["stop"] = stop
                break
            result["extra_turns"].append(name)
            if turn(name, extra_prompt(session, name), extra=True) is None:
                break

    if phase == PHASE_JOINS and state["stop"]:
        # The stop hit the whole phase. A dataset the stop reached before
        # its first turn would otherwise read as if the model chose to
        # submit nothing for it.
        for name in order:
            spent = session.spend.get(name)
            if spent is None or session.done(name) or spent.get("stop"):
                continue
            turns_here = (int(spent.get("turns") or 0)
                          + int(spent.get("extra_turns") or 0))
            spent["stop"] = ("the joins phase stopped "
                             + ("before its turn" if not turns_here
                                else "during its turn")
                             + f": {state['stop']}")

    if phase == PHASE_KEYS and all(name in session.submissions
                                   for name in datasets):
        result["stop_reason"] = "every dataset has a key"
    elif phase != PHASE_KEYS and session.all_done() \
            and not session.unjoined():
        result["stop_reason"] = ("every dataset has a key"
                                 + (" and every U dataset a join"
                                    if session.join_datasets() else ""))
    elif phase == PHASE_JOINS and not session.unjoined():
        result["stop_reason"] = ("every U dataset has a join"
                                 if session.join_datasets() else
                                 "no dataset needs a join")
    elif state["stop"]:
        result["stop_reason"] = state["stop"]
    else:
        result["stop_reason"] = "the share of every open dataset is spent"
    return close_session(session, runner, result)


def close_session(session: KeySession, runner, result: dict[str, Any]
                  ) -> dict[str, Any]:
    """The records of every dataset and what the session spent, as the
    end of one phase gives them.

    A caller that skips the phase of the joins, because the model failed
    in the phase of the keys, calls it with the session set to the phase
    of the joins, so each U dataset's record says it has no join.
    """
    misfits = session.placement()[1] if session.phase != PHASE_KEYS else {}
    result["datasets"] = []
    for name in session.datasets:
        record = session.submissions.get(name)
        if record is None:
            # The best key of a dataset the agent never answered is
            # measured once, in the phase of the keys, on the raw data.
            # After the duplicate step the session reads the data after
            # the rules, and a second measurement there would report 0
            # duplicate rows and a confirmed key. The uniqueness table,
            # unique-id-findings and the prep chat must keep the FLAGGED
            # count, so the phase of the joins reuses this record.
            kept = session.kept_unsolved.get(name)
            if kept is None:
                kept = session.unsolved_record(
                    name, "the agent did not submit a key for this dataset ("
                          + (session.spend[name]["stop"]
                             or result.get("stop_reason") or "") + ")")
                session.kept_unsolved[name] = kept
            record = dict(kept)
            found = session.resolutions.get(name)
            if found:
                record["duplicate_resolution"] = dict(found)
        record = dict(record)
        record["path"] = session.path_of(name)
        record["share"] = dict(session.spend[name])
        if session.master:
            record["position"] = session.position(name)
        if session.joins_later(name):
            # The join waits for the phase of the joins. The uniqueness
            # table says so, and no join is missing yet.
            record["join_pending"] = True
        if session.needs_join(name):
            record["join"] = session.joins.get(name)
            record["join_attempts"] = [
                dict(attempt) for attempt in session.join_attempts.get(name)
                or []]
            if name in misfits:
                record["join_problem"] = misfits[name]["reason"]
        result["datasets"].append(record)
    result["requests"] = _requests_of(runner)
    result["measurements"] = session.measurement_count
    result["turns_in_the_session"] = session.turns_used
    result["seconds"] = round(session.elapsed(), 2)
    result["refusals"] = session.refusals
    result["no_universe_from_model"] = [
        name for name in session.datasets if not session.has_universe(name)]
    result["person_decisions"] = [
        {"dataset": dataset, "column": column,
         "decision": key_columns.PERSON_DECISION}
        for dataset, column in sorted(session.overrides)]
    result["joins"] = {name: dict(join)
                       for name, join in session.joins.items()}
    result["no_join"] = session.unjoined()
    result["shares"] = {name: dict(spent)
                        for name, spent in session.spend.items()}
    if result["errors"]:
        result["status"] = "failed"
    elif any(not r["key"] for r in result["datasets"]) or result["no_join"]:
        result["status"] = "incomplete"
    return result

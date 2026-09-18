"""The bounded agent session that finds one unique ID key per dataset.

A key is the set of columns that identifies a row. Nothing in the file
says which columns those are, and the answer differs from survey to
survey: one country keys a person by the household serial and the roster
line, another needs the sampling unit in front of both because the
household serial only counts inside a cluster. A rule cannot guess it.
Measuring can prove it.

So the work is split. The AGENT proposes a key. The CODE measures it and
the code decides what a key column may be. The agent never sees a value:
it proposes columns by name and reads back counts. It keeps going until
the key is unique or the candidates run out.

The session is bounded four ways, because an agent that cannot finish
must not be able to spend without end:

  * at most 40 model requests,
  * at most 120 key measurements, where each measure_key and each
    explain_duplicates call counts one,
  * a wall-clock deadline,
  * a stop as soon as every dataset has a key.

A dataset the agent cannot solve does not stop the rest. Its record says
what was tried and what the duplicates were, and the plan leaves it out
with that reason. The record's status says exactly what happened:

  * unique_primary_key_found: the submitted key identifies every row;
  * candidates_measured_not_unique: keys were measured and none of them
    identifies every row;
  * no_allowed_candidate: every column was refused before anything was
    measured, so no key could be measured at all;
  * candidates_not_measured: allowed columns exist, and the agent
    measured none of them.

The keys identify rows. The LINKS connect datasets, and they are a
separate question. ``find_links`` proposes them in code, after the
session, from the column names, the labels, the roles ``key_columns``
assigns, the classification and the mappings the survey's own do-files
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
# Two turns in a row that measure nothing and submit nothing end the
# session. Asking a third time buys the same silence at the same price.
MAX_IDLE_TURNS = 2
# A dataset whose every column was refused keeps this many refusals in
# its record, so the note can say why without listing a wide file whole.
MAX_REFUSALS_KEPT = 10

SYSTEM = """You find the unique ID key of each dataset in one survey.

A key is the smallest set of columns whose combination appears at most
once per row. You propose a key, the code measures it, and you read back
counts. You never see a data value and you never need one.

The rule about key columns is enforced in code, not by you. A key column
must be a sampling or an identification variable. A characteristic of the
person - sex, age, education, employment, wages, industry, occupation,
marital status, migration - is refused, and so is an amount of money, a
rate, a number column with fractional values, and a column that neither
its name nor its label explains. A refused column comes back with the
reason and with the whole allowed list, so read the refusal rather than
guessing again.

A lookup table is different. The opening message names each dataset's
role. In a lookup, a crosswalk or an aggregate table, a geography,
industry, occupation or education code may key the rows, because that is
what such a table is for. The code still measures whether it is unique.

You find the key that identifies the rows of each dataset. You do not
decide how two datasets connect: the code proposes those links after you
submit, and it measures them.

How to work:

1. Start from the columns the opening message lists for the dataset. They
   are the only candidates.
2. Propose the smallest key that could plausibly identify a row, measure
   it, and read the duplicates.
3. When duplicates remain, add ONE column that could separate them and
   measure again. When a key leaves duplicates, call explain_duplicates on
   it before you guess the next column. A household file usually keys on
   the household serial, sometimes with the sampling unit in front of it.
   A person file usually needs the roster line number as well. A file
   delivered in slices usually needs the period column too.
4. Stop adding columns when the key is unique. A key with a column that
   changes nothing is a worse key: it will not merge against a file that
   does not carry that column.
5. Submit with submit_key. Submit even when no key is unique: the best
   key and its duplicates are worth more than nothing.
6. Submit for EVERY dataset. One dataset you cannot solve does not stop
   the others.

compare_columns is for a column that two files both carry and that does
not match across them. It says whether one side is text and the other a
number, and whether one side keeps leading zeros. Give column_b when the
second file holds the same codes under another name.

Counts are the whole conversation. Do not ask for values, do not guess at
values, and do not describe what the data says. Say what you measured."""


# ---------------------------------------------------------------------------
# the tools
# ---------------------------------------------------------------------------


TOOL_SCHEMAS = [
    {
        "name": "measure_key",
        "description": (
            "Count the rows, the distinct combinations, the duplicate rows "
            "and the rows with a missing key value for one candidate key in "
            "one dataset. Returns counts and column types only, never a "
            "value. This is the only way to learn whether a key is unique."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string",
                            "description": "the dataset file name"},
                "columns": {"type": "array", "items": {"type": "string"},
                            "description": "the candidate key columns"},
            },
            "required": ["dataset", "columns"],
        },
    },
    {
        "name": "explain_duplicates",
        "description": (
            "Look into the duplicates one key leaves in one dataset. "
            "Returns the sizes of the duplicate groups, how many duplicate "
            "rows repeat another row whole (a record to drop, which no "
            "column can split), how many share the key only because a key "
            "column is missing or blank in them, which allowed column not "
            "in the key yet would split the rest (in how many groups it "
            "varies and how many duplicates would remain, best first, at "
            "most 10), and in how many sampling units the duplicates sit. "
            "Counts only, never a value. It counts as one measurement."),
        "input_schema": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string",
                            "description": "the dataset file name"},
                "key": {"type": "array", "items": {"type": "string"},
                        "description": "the key that leaves duplicates"},
            },
            "required": ["dataset", "key"],
        },
    },
    {
        "name": "compare_columns",
        "description": (
            "Compare one column across two datasets, under one name or "
            "under two names (column in file_a, column_b in file_b). "
            "Returns the type on each side, whether one side is text and "
            "the other a number, whether one side carries leading zeros, "
            "and how many distinct values the two sides share. Counts only, "
            "never a value."),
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
            "when no allowed key can identify a row. The code measures the "
            "key again before it records it, so the counts in the answer "
            "are the measured ones."),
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
            },
            "required": ["dataset", "columns", "level"],
        },
    },
]


# What a dataset's key record says happened. Four words, and the plan and
# the screen read them. None of them claims a measurement nobody made.
UNIQUE_KEY = "unique_primary_key_found"
NOT_UNIQUE = "candidates_measured_not_unique"
NO_CANDIDATE = "no_allowed_candidate"
NOT_MEASURED = "candidates_not_measured"
KEY_STATUSES = (UNIQUE_KEY, NOT_UNIQUE, NO_CANDIDATE, NOT_MEASURED)

# What a proposed link says happened.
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


class KeySession:
    """One survey's key work: the candidates, the measurements, the caps.

    The session owns every rule the agent cannot be trusted with. It
    refuses a column the allowed-column rule refuses, it counts the
    measurements against the cap, and it measures a submitted key itself
    rather than believing the numbers in the submission.
    """

    def __init__(self, reader: key_tools.DatasetReader, datasets: list[str],
                 *, max_measurements: int = MAX_MEASUREMENTS,
                 deadline_seconds: float = DEADLINE_SECONDS,
                 clock=time.monotonic, roles: dict | None = None,
                 documented: dict | None = None) -> None:
        self.reader = reader
        self.datasets = list(datasets)
        # The role of each dataset, from the classification, and the
        # documented partners of each column name, from the survey's
        # do-files. set_context fills them when the session is built
        # before the classification is read.
        self.roles: dict[str, str] = dict(roles or {})
        self.documented: dict[str, list] = dict(documented or {})
        self.max_measurements = int(max_measurements)
        self.deadline_seconds = float(deadline_seconds)
        self._clock = clock
        self.started = clock()
        self.measurements: dict[str, list[dict]] = {n: [] for n in datasets}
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

    def role(self, dataset: str) -> str:
        return self.roles.get(dataset, key_columns.OBSERVATIONAL)

    # -- the candidates ----------------------------------------------------

    def decide(self, dataset: str, column: str,
               purpose: str = key_columns.PRIMARY_KEY):
        return key_tools.decide_column(self.reader, dataset, column, purpose,
                                       self.role(dataset),
                                       self.documented.get(column))

    def candidates(self, dataset: str) -> tuple[list, list]:
        return key_tools.split_dataset(self.reader, dataset,
                                       key_columns.PRIMARY_KEY,
                                       self.role(dataset), self.documented)

    def allowed_names(self, dataset: str) -> list[str]:
        return [d.column for d in self.candidates(dataset)[0]]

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
        used. The refusal names the column, the reason, and the whole
        allowed list."""
        frame_columns = {name for name, _ in self.reader.columns(dataset)}
        unknown = [c for c in columns if c not in frame_columns]
        if unknown:
            return (f"{dataset} has no column named "
                    + ", ".join(sorted(unknown)) + ". The columns a key may "
                    "use here are: "
                    + ", ".join(self.allowed_names(dataset)) + ".")
        for column in columns:
            found = self.decide(dataset, column, purpose)
            if not found.allowed:
                self.refusals.append({"dataset": dataset, "column": column,
                                      "reason": found.reason})
                return (f"{column} is refused as a key column of {dataset}: "
                        f"{found.reason}.\n\n"
                        + key_columns.describe_allowed()
                        + f"\n\nThe columns of {dataset} a key may use: "
                        + ", ".join(self.allowed_names(dataset)) + ".")
        return ""

    # -- the tools ---------------------------------------------------------

    def measure_key(self, dataset: str, columns: list[str]) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        columns = [str(c) for c in columns or []]
        if not columns:
            return "measure_key needs at least one column."
        problem = self._check_columns(dataset, columns)
        if problem:
            return problem
        stop = self.budget_note()
        if stop:
            return stop
        answer = key_tools.measure_key(self.reader, dataset, columns)
        self.measurement_count += 1
        self.measurements[dataset].append(answer)
        answer["measurements_left"] = max(
            0, self.max_measurements - self.measurement_count)
        return json.dumps(answer, indent=2, default=str)

    def explain_duplicates(self, dataset: str, key: list[str]) -> str:
        """Look into the duplicates of one key. One measurement."""
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        key = [str(c) for c in key or []]
        if not key:
            return "explain_duplicates needs at least one key column."
        problem = self._check_columns(dataset, key)
        if problem:
            return problem
        stop = self.budget_note()
        if stop:
            return stop
        answer = key_tools.explain_duplicates(
            self.reader, dataset, key, dataset_role=self.role(dataset),
            documented=self.documented)
        self.measurement_count += 1
        answer["measurements_left"] = max(
            0, self.max_measurements - self.measurement_count)
        return json.dumps(answer, indent=2, default=str)

    def compare_columns(self, file_a: str, file_b: str, column: str,
                        column_b: str = "") -> str:
        """One join column on each side. The rule is the join-key rule."""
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
        return json.dumps(answer, indent=2, default=str)

    def submit_key(self, dataset: str, columns: list[str], level: str,
                   note: str = "") -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        columns = [str(c) for c in columns or []]
        if columns:
            problem = self._check_columns(dataset, columns)
            if problem:
                return problem
        record = self.record_for(dataset, columns, level, note)
        self.submissions[dataset] = record
        still_open = self.open_datasets()
        tail = ("Still open: " + ", ".join(still_open) + "."
                if still_open else "Every dataset has a key. Stop now.")
        return (f"recorded for {dataset}: key "
                + (" ".join(columns) if columns else "(none)")
                + f", unique {record['unique']}, duplicates "
                f"{record['duplicates']}. " + tail)

    # -- the record --------------------------------------------------------

    def record_for(self, dataset: str, columns: list[str], level: str,
                   note: str = "") -> dict[str, Any]:
        """One dataset's answer, measured here and not taken on trust.

        The level comes from the agent when it is one of the four words
        the plan understands. Anything else falls back to the level the
        roles of the key columns imply, so the plan always has one.
        """
        roles = [self.decide(dataset, c).role for c in columns]
        if str(level) not in key_columns.LEVELS:
            level = key_columns.level_of(roles)
        measured: dict[str, Any] = {"rows": 0, "distinct": 0, "duplicates": 0,
                                    "rows_with_a_missing_key_value": 0,
                                    "unique": False, "dtypes": {}}
        if columns:
            measured = key_tools.measure_key(self.reader, dataset, columns)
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
        elif not allowed:
            status = NO_CANDIDATE
        else:
            status = NOT_MEASURED
        # Why the duplicates are there, parts 2 and 3 of explain_duplicates,
        # so the plan's note can say it. The code's own measurement, like
        # the counts above, so it does not count against the agent's cap.
        explained: dict[str, Any] = {}
        if columns and not measured["unique"]:
            found = key_tools.explain_duplicates(self.reader, dataset,
                                                 columns, split=False)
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
            "allowed_candidates": len(allowed),
            "refused_before_measurement": [
                {"column": found.column, "reason": found.reason}
                for found in refused[:MAX_REFUSALS_KEPT]]
            if status == NO_CANDIDATE else [],
            "unique": unique,
            "rows": int(measured["rows"]),
            "distinct": int(measured["distinct"]),
            "duplicates": int(measured["duplicates"]),
            "rows_with_a_missing_key_value":
                int(measured["rows_with_a_missing_key_value"]),
            "dtypes": measured.get("dtypes", {}),
            "duplicates_explained": explained,
            "rejected": tried,
            "note": " ".join(str(note or "").split())[:300],
            "status": status,
        }

    def link_candidates(self, dataset: str,
                        key: list[str]) -> list[dict[str, Any]]:
        """The columns that may join another dataset, primary-key columns included.

        Grouped by concept, in the order of the file: a geography code, a
        household serial, an industry code. Names only. A column in the
        primary key is listed too: a geography code can identify rows here
        and still join a geography lookup, and leaving it out made the link
        depend on which columns the agent happened to put in the key.
        """
        groups: dict[str, list[str]] = {}
        for column, _ in self.reader.columns(dataset):
            found = self.decide(dataset, column, key_columns.JOIN_KEY)
            if found.allowed and found.concept:
                groups.setdefault(found.concept, []).append(column)
        return [{"concept": concept, "columns": columns}
                for concept, columns in groups.items()]

    def unsolved_record(self, dataset: str, reason: str) -> dict[str, Any]:
        """The record for a dataset the agent never answered.

        The status is measured, not assumed: a dataset whose every column
        was refused says so, and so does one the agent never measured.
        """
        record = self.record_for(dataset, [], "household", "")
        record["note"] = reason
        return record

    # -- the dispatch ------------------------------------------------------

    def dispatch(self, name: str, args: dict) -> str:
        self.tool_calls += 1
        try:
            if name == "measure_key":
                return self.measure_key(str(args.get("dataset", "")),
                                        args.get("columns") or [])
            if name == "explain_duplicates":
                return self.explain_duplicates(
                    str(args.get("dataset", "")),
                    args.get("key") or args.get("columns") or [])
            if name == "compare_columns":
                return self.compare_columns(str(args.get("file_a", "")),
                                            str(args.get("file_b", "")),
                                            str(args.get("column", "")),
                                            str(args.get("column_b") or ""))
            if name == "submit_key":
                return self.submit_key(str(args.get("dataset", "")),
                                       args.get("columns") or [],
                                       str(args.get("level", "")),
                                       str(args.get("note") or ""))
            return f"unknown tool: {name}"
        except Exception as exc:  # noqa: BLE001 - surfaced, never a crash
            return f"tool {name} failed: {type(exc).__name__}: {exc}"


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
                        f"{here.concept.replace('_', ' ')} codes by their "
                        f"names or labels, and {right} is classified as "
                        f"{_role_word(right_role)}")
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
            "status": status, "reason": reason, "measured": {}}


def _link_status(measured: dict) -> tuple[str, str]:
    """(the status, the reason) a measurement gives one candidate link."""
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
    the master's first. Each right key column needs a partner supported
    by its name, by a documented mapping, or by one specific concept and
    the classification. A partner nothing supports, or two partners with
    the same support, give ``needs_mapping_evidence`` and no join.

    Every supported link is measured with ``key_tools.measure_link`` and
    gets its status from the data. Counts, names and types only.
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

    def decide(dataset: str, column: str) -> key_columns.Decision:
        if (dataset, column) not in cache:
            cache[(dataset, column)] = key_tools.decide_column(
                reader, dataset, column, key_columns.JOIN_KEY,
                roles.get(dataset, key_columns.OBSERVATIONAL),
                documented.get(column))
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
        links.append({
            "left_dataset": left_dataset, "left_key": left_key,
            "right_dataset": right, "right_key": right_key,
            "expected_cardinality": (measured["cardinality"]
                                     if status in CONFIRMED_LINKS else ""),
            "evidence": evidence,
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


def opening_prompt(session: KeySession, survey_id: str) -> str:
    """The first turn: the datasets and their candidate columns.

    Names, labels and row counts. No data value, ever: the boundary test
    greps this text for the fixture's sentinels.
    """
    lines = [f"Survey {survey_id}. Find the unique ID key of each dataset.",
             "", key_columns.describe_allowed(), ""]
    for name in session.datasets:
        frame = session.reader.frame(name)
        allowed, refused = session.candidates(name)
        lines.append(f"{name}: {len(frame)} rows, {len(frame.columns)} "
                     f"columns, {len(refused)} of them refused as key "
                     "columns.")
        if session.role(name) != key_columns.OBSERVATIONAL:
            lines.append("  The classification says it is "
                         + key_columns.role_sentence(session.role(name))
                         + ".")
        if allowed:
            lines.append("  candidate key columns:")
            for found in allowed:
                labels = dict(session.reader.columns(name))
                label = labels.get(found.column, "")
                shown = f" - {label}" if label else ""
                lines.append(f"    {found.column} [{found.role}]{shown}")
        else:
            lines.append("  no candidate key column: every column is "
                         "refused.")
        lines.append("")
    lines += [
        f"Caps: at most {session.max_measurements} key measurements for the "
        "whole survey. Each measure_key and each explain_duplicates call "
        "counts one. Measure, do not guess.",
        "",
        "Work dataset by dataset. Call submit_key once per dataset, and "
        "stop when every dataset is submitted."]
    return "\n".join(lines)


def nudge(session: KeySession) -> str:
    """The next turn: what is still open."""
    stop = session.budget_note()
    if stop:
        return stop
    return ("Still open: " + ", ".join(session.open_datasets())
            + ". Measure the next candidate key, then call submit_key for "
              "each of them. Submit the best key you have even when it "
              "leaves duplicates.")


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
    # would hang the step. None of the four waits; the guard says so.
    readiness_chat.assert_no_gated_tools(tools)
    return readiness_chat.build_runner(provider, SYSTEM, tools, dispatch)


def _requests_of(runner) -> int:
    try:
        return int(runner.request_count())
    except Exception:  # noqa: BLE001 - a fake runner need not count
        return 0


def run_key_agent(session: KeySession, runner, survey_id: str = "", *,
                  max_requests: int = MAX_REQUESTS,
                  max_turns: int = MAX_TURNS) -> dict[str, Any]:
    """One bounded session over every dataset of one survey.

    The caller builds the session first, because the runner needs the
    session's tools and its dispatch before the first request.

    Returns the per-dataset records and what the session spent. A model
    failure ends the session and keeps every record already submitted:
    the datasets that were solved stay solved.
    """
    datasets = session.datasets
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
        before = (len(session.submissions), session.measurement_count)
        try:
            runner.run_turn(text)
        except Exception as exc:  # noqa: BLE001 - one row, never a crash
            result["errors"].append(f"{type(exc).__name__}: {exc}")
            result["stop_reason"] = "the model call failed"
            break
        result["turns"] += 1
        if (len(session.submissions), session.measurement_count) == before:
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
    if result["errors"]:
        result["status"] = "failed"
    elif any(not r["key"] for r in result["datasets"]):
        result["status"] = "incomplete"
    return result

"""The draft result of each variable after its fill, computed by code with no
model request.

Added (2026-10-28, second look). Owner, 2026-10-28: "Yes, good Lets try to do
everything" and "Ok so all defaults, with the caveat that some of them are
more general than you made it sound. The literacy is just an example, like
an agent who uses common sense and practical information about the country,
and does a check of the fill agents responses". The design is
gld-designs/second-look/DESIGN-2.md. This module is its first step: the
draft results and the three triggers of code. It makes no model request,
sends nothing over the network and writes no file.

The parts of this module:

* ``DraftStore`` holds the draft result column of each variable of the run,
  in memory only, next to the approved columns (approved_columns.py). A
  variable with an approval reads the approved column. Any other variable
  reads its draft. benchmark_tools.card_share reads ``name in store`` and
  ``store.column(name)``, so it takes the draft store with no change.
* ``compute_agent`` runs right after each fill of a fill group
  (section_run.run_agent). It executes each variable of the agent again,
  in card order, with the drafts of its parents, for example weight, age
  and lstatus. A draft parent is bound for the execution only
  (proposal_runtime.bind_draft_dependencies), and code never saves the
  bound copy.
* ``summary`` gives the numbers of one result: the count and the share of
  each code, the share with no value in the universe of the variable, and
  the mean of a number. A code with fewer than MIN_PEOPLE people gets no
  count and no share, and the table hides one more code when the hidden
  codes hold fewer than MIN_PEOPLE people, so no total gives such a count.
  The shares use the draft weight, or no weight with a mark when the weight
  has no draft. CHANGED (2026-11-04, benchmark weights): a weight that is
  blank in every row gets its own mark, BLANK_WEIGHT.
* ``ilostat_part`` gives the stored ILOSTAT rows of the variable through
  stored_compare.compute, with the draft store in place of the approved
  columns. It holds no WDI row: the second look uses no WDI figure.
  CHANGED (2026-11-04, benchmark weights): with no weight it holds no figure
  of ours. Each row had a weight of 1 before, so ours was a count of rows.
* ``total_checks`` is step 1 of the owner's procedure for an ILOSTAT gap:
  our weighted count of the people aged 15 and older against the ILOSTAT
  population aged 15 and older of the same year, with the tolerance of the
  same-total rule (0.1%). The count uses age and weight only, also when the
  universe of the variable starts at a lower age.
* ``add_numbers`` puts the summary, the ILOSTAT rows and the total checks
  into the record of one variable. When a count of the summary and a count
  of the table differ by 1 to MIN_PEOPLE - 1 people, the table keeps no
  count.
* ``DraftStore.guard_totals`` gives each record its total checks. A check
  keeps our count only when no other exact count of the drafts counts a
  group that differs from ours by 1 to MIN_PEOPLE - 1 people. Else the
  check keeps its status and no count.
* ``triggers`` gives the three triggers of code: no proposal, no value for
  anyone in the universe, and an ILOSTAT gap above the year limit of
  stored_compare.year_limit (TRIGGER_VARIABLES only: lstatus, empstat and
  educat7). The skips of the
  design start nothing. A gap row of a small group starts the trigger too,
  but it holds no figure of ours.

Every record holds codes, labels, counts, shares, means, years, ids and
fixed words. It never holds a value of one person.
"""
from __future__ import annotations

from collections.abc import MutableMapping
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from typing import Any, Callable, Iterator, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import benchmark_tools  # noqa: E402
import benchmarks  # noqa: E402
import checker_layer  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import questionnaire_extract  # noqa: E402
import run_common  # noqa: E402
import schema_catalog  # noqa: E402
import shortlist  # noqa: E402
import stored_compare  # noqa: E402
import template_adapter  # noqa: E402

# A code, a share or a mean needs this many people (benchmark_tools).
MIN_PEOPLE = benchmark_tools.MIN_SHARE_ROWS
# The ILOSTAT trigger of code covers these variables only (the default of the
# design). The user lens covers every variable.
# CHANGED (2026-11-14, second look on educat7): educat7 joins the trigger with
# the same limits as lstatus and empstat.
TRIGGER_VARIABLES = ("lstatus", "empstat", "educat7")
# The age of the total check: the ILOSTAT population aged 15 and older.
TOTAL_AGE = 15
WEIGHT = "weight"
AGE = "age"
# The origin of an attempt that a second look writes (the next step of the
# design). Such an attempt starts no trigger.
SECOND_LOOK_ORIGIN = "second_look"
# The kinds of a trigger.
NO_PROPOSAL = "no_proposal"
NO_VALUE = "no_value"
ILOSTAT_GAP = "ilostat_gap"
# The status of one draft record.
DRAFT = "draft"
APPROVED = "approved"
NOT_COMPUTED = "not_computed"
# The source of the weight of the shares.
NO_WEIGHT = "none"
# Added (2026-11-04, benchmark weights): the mark of a weight that is blank,
# or 0 or less, in every row. Code then gives no weighted figure, as with no
# weight, and the words name the weight column (benchmark_tools.WEIGHT_BLANK).
BLANK_WEIGHT = "blank"
# The marks of a record with no weighted figure.
UNWEIGHTED = (NO_WEIGHT, BLANK_WEIGHT)
# The origins of an attempt with no proposal of the fill (section_run).
_NO_PROPOSAL_ORIGINS = ("no_source", "find_failed", "fill_failed", "fill_stopped")
# The origin of the keys card of hhid and pid when the key of prep is not
# clear (section_run.keys_by_code).
KEYS_UNCLEAR = "keys_unclear"
# The fixed words of a record. They name no person and no value.
FAULT_LINE = ("{agent}: code could not compute the draft results, so this agent has "
              "no draft. The run goes on.")
WORDS = {
    "no_attempt": "the variable has no attempt",
    "no_proposal": "the fill gave no proposal",
    "unresolved": "the proposal is unresolved",
    "decided": "the card has a decision",
    "waits": "a parent has no draft and no approval: {names}",
    "failed": "code could not execute the proposal ({error})",
    "code_built": "code builds this variable",
    "code_derived": "code derives this variable",
    "code_counted": "code counts this variable",
    "data_minimum": "code finds this minimum age in the data",
    "person": "the person directed a part of this proposal",
    "note": "the card has a note of the person",
    "stopped": "the person stopped this variable",
    "second_look": "a second look wrote this attempt",
    "waits_for": "the card waits for a parent",
    "total_hidden": ("Code hides our count of the people aged 15 and older. Another count "
                     "of the drafts differs from it by 1 to 29 people, so the two counts "
                     "could give the summed weight of those people."),
    "gap_hidden": ("Code hides our figure of this row. A group of the comparison holds "
                   "fewer than 30 people. The gap is above the limit."),
    # Added (2026-11-04, benchmark weights): the reason of an ILOSTAT part
    # with no figure of ours, because the weight has no draft or approval.
    "no_weight": ("the weight has no draft or approval, so code gives no figure of "
                  "ours. A count of rows is not comparable with an ILOSTAT figure."),
}
# The side of ours in a gap row of a trigger.
ABOVE = "above"
BELOW = "below"
UNIVERSE_WORDS = {
    "everyone": "every person",
    "group": "the people with lstatus {code}",
    "education": "the people aged ed_mod_age or older, and the people with no age",
    "labor": "the people aged minlaborage or older, and the people with no age",
    "no_parent": "every person, because {name} has no draft and no approval",
}
OTHER_TEXT = "a text outside the GLD codes"


class DraftError(RuntimeError):
    """A draft column cannot be kept. The message names no value."""


# ---------------------------------------------------------------------------
# the draft store
# ---------------------------------------------------------------------------


class _LockedRecords(MutableMapping):
    """The records of compute_agent, {variable: record}, behind the lock of
    the store.

    Added (2026-11-14, sections in parallel). Agents of a parallel run read
    and write the records from more than one thread. An iteration reads a
    copy of the names, so a write of another thread does not break it."""

    def __init__(self, lock: threading.RLock) -> None:
        self._lock = lock
        self._data: dict[str, dict[str, Any]] = {}

    def __getitem__(self, name: str) -> dict[str, Any]:
        with self._lock:
            return self._data[name]

    def __setitem__(self, name: str, record: dict[str, Any]) -> None:
        with self._lock:
            self._data[name] = record

    def __delitem__(self, name: str) -> None:
        with self._lock:
            del self._data[name]

    def __iter__(self) -> Iterator[str]:
        with self._lock:
            return iter(list(self._data))

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def __contains__(self, name: object) -> bool:
        with self._lock:
            return name in self._data

    def get(self, name: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(name, default)

    def pop(self, name: str, *default: Any) -> Any:
        with self._lock:
            return self._data.pop(name, *default)

    def __repr__(self) -> str:
        with self._lock:
            return repr(self._data)


class DraftStore:
    """The draft result columns of one run, in memory only.

    ``approved`` is the store of the approved columns of the run. A name with
    an approved column reads that column; another name reads its draft. The
    store keeps one column, one result revision and one attempt name for each
    draft, and the record of compute_agent for each variable (``results``).
    Nothing here writes a file.

    CHANGED (2026-11-14, sections in parallel): one lock guards each change
    and each read that iterates, because agents of a parallel run share
    the store. The records in ``results`` use the same lock."""

    def __init__(self, approved: approved_columns.ApprovedColumns) -> None:
        self.approved = approved
        self._lock = threading.RLock()
        self._columns: dict[str, list[Any]] = {}
        self._revisions: dict[str, str] = {}
        self._attempts: dict[str, str] = {}
        self.results: MutableMapping[str, dict[str, Any]] = _LockedRecords(self._lock)
        # In memory only, for guard_totals: the people of each exact count of
        # the record of a variable (row numbers as the bits of one int), and
        # the people and the full numbers of its total checks.
        self._people: dict[str, list[int]] = {}
        self._adults: dict[str, tuple[int | None, list[dict[str, Any]]]] = {}

    def bind(self, approved: approved_columns.ApprovedColumns) -> None:
        """Read the approved columns from ``approved`` (the store of the run)."""
        with self._lock:
            self.approved = approved

    def __contains__(self, name: object) -> bool:
        with self._lock:
            return name in self.approved or name in self._columns

    def column(self, name: str) -> list[Any] | None:
        with self._lock:
            if name in self.approved:
                return self.approved.column(name)
            return self._columns.get(name)

    def source(self, name: str) -> str | None:
        """APPROVED, DRAFT or None."""
        with self._lock:
            if name in self.approved:
                return APPROVED
            return DRAFT if name in self._columns else None

    def revision(self, name: str) -> str | None:
        with self._lock:
            if name in self.approved:
                identity = self.approved.identity(name) or {}
                return identity.get("result_revision")
            return self._revisions.get(name)

    def attempt_of(self, name: str) -> str | None:
        with self._lock:
            return self._attempts.get(name)

    def draft_names(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(name for name in self._columns if name not in self.approved)

    def add(self, variable: str, attempt: str, column: Sequence[Any],
            revision: str) -> None:
        with self._lock:
            if isinstance(column, (str, bytes)):
                raise DraftError(f"The draft {variable} is not a column.")
            values = list(column)
            other = next((self.column(name) for name in (*self.approved.names(), *self._columns)
                          if name != variable), None)
            if other is not None and len(other) != len(values):
                raise DraftError(f"The draft {variable} has another row count.")
            self._columns[variable] = values
            self._revisions[variable] = str(revision)
            self._attempts[variable] = str(attempt)

    def discard(self, variable: str) -> None:
        with self._lock:
            self._columns.pop(variable, None)
            self._revisions.pop(variable, None)
            self._attempts.pop(variable, None)
            self.results.pop(variable, None)
            self._people.pop(variable, None)
            self._adults.pop(variable, None)

    def hold_numbers(self, variable: str, people: Sequence[int], adults: int | None,
                     checks: Sequence[Mapping[str, Any]] | None) -> None:
        """Keep the people of each exact count of the record of ``variable``
        (add_numbers), and the people and the full numbers of its total
        checks, or no check (``checks`` None). Nothing leaves the memory."""
        with self._lock:
            self._people[variable] = list(people)
            if checks is None:
                self._adults.pop(variable, None)
            else:
                self._adults[variable] = (adults, [dict(check) for check in checks])

    def guard_totals(self) -> None:
        """Give each record of the store its total checks.

        Added (2026-10-28, second look, fix round 2). A check keeps our
        count, the gap and the percent only when no other exact count of
        the store counts a group of people that differs from ours by 1 to
        MIN_PEOPLE - 1 people. An example is the summary total of lstatus
        when 5 people aged 15 and older have no lstatus: our count less that
        total is the summed weight of the 5 people. Then the check keeps its status
        ("equal" or "different") and no count. The rule reads every record of
        the store, because the checks of lstatus and of empstat hold the same
        count. The ILOSTAT triggers of a record get the same checks."""
        with self._lock:
            groups = [bits for items in self._people.values() for bits in items]
            for variable, (adults, checks) in self._adults.items():
                record = self.results.get(variable)
                if record is None:
                    continue
                others = groups + [bits for name, (bits, _checks) in self._adults.items()
                                   if name != variable and bits is not None]
                hide = adults is not None and any(
                    0 < (adults ^ other).bit_count() < MIN_PEOPLE for other in others)
                public = [_hidden_check(check, WORDS["total_hidden"]) if hide else dict(check)
                          for check in checks]
                record["totals"] = public
                for item in record.get("triggers") or []:
                    if item.get("kind") == ILOSTAT_GAP:
                        item["totals"] = list(public)

    def drop(self, variables: Sequence[str]) -> None:
        """Forget the drafts and the records of ``variables`` (a fault of
        the draft step of one agent)."""
        with self._lock:
            for name in variables:
                self.discard(name)

    def complete(self) -> dict[str, dict[str, Any]]:
        return self.approved.complete()

    def parents(self, variable: str, proposal: Mapping[str, Any] | None = None) -> list[str]:
        return self.approved.parents(variable, proposal)

    def draft_revisions(self, names: Sequence[str]) -> dict[str, str]:
        """{name: revision} of each name with a draft and no approval."""
        with self._lock:
            return {name: self._revisions[name] for name in names
                    if name in self._columns and name not in self.approved}

    def inputs_for(self, variable: str,
                   proposal: Mapping[str, Any]) -> approved_columns.Inputs:
        """The columns that the executor of one draft takes: the rule of
        ApprovedColumns.inputs_for, with a draft in place of a missing
        approval."""
        with self._lock:
            names = approved_columns.declared(proposal)
            dependency_columns = {name: self.column(name) for name in names if name in self}
            dependency_revisions = {name: str(self.revision(name))
                                    for name in dependency_columns}
            wanted = [*schema_catalog.NEEDS.get(variable, ()),
                      *approved_columns.code_inputs(variable, proposal)]
            if template_adapter.education_age_rules(variable):
                wanted += [name for name in schema_catalog.EDUCATION_AGE_INPUTS
                           if name not in wanted]
            chosen = {name: self.column(name) for name in wanted
                      if name not in names and name != variable and name in self}
            pins = {name: str(self.revision(name))
                    for name in sorted({*dependency_columns, *chosen})}
            return approved_columns.Inputs(dependency_columns, dependency_revisions,
                                           chosen, pins)

    def before(self, variable: str) -> dict[str, Any] | None:
        """The stored ILOSTAT record of the draft of ``variable``, for the
        column "before" of the card (stored_compare.compute), or None."""
        with self._lock:
            record = self.results.get(variable) or {}
            found = record.get("ilostat")
            return found if isinstance(found, dict) and found.get("held") else None


# ---------------------------------------------------------------------------
# the draft run of one agent
# ---------------------------------------------------------------------------


def _origin(attempt: Path) -> str | None:
    try:
        task = run_common._read_json(attempt / "task.json", "attempt task")
    except run_common.RunError:
        return None
    origin = task.get("origin")
    return origin if isinstance(origin, str) else None


def _decided(state: Any) -> bool:
    decision = getattr(state, "decision", None)
    if decision == "skip":
        return True
    return decision in {"approve", "missing"} \
        and getattr(state, "next_action", None) == "complete"


def _skip_reason(variable: str, origin: str | None,
                 proposal: Mapping[str, Any] | None, noted: Sequence[str]) -> str | None:
    """The key of WORDS of a skip of the design, or None."""
    if variable in noted:
        return "note"
    # The keys card "keys_unclear" is a card of code too: code builds hhid
    # and pid from the key of prep.
    if origin in (proposal_review.CODE_BUILT, KEYS_UNCLEAR):
        return "code_built"
    if variable in schema_catalog.CODE_DERIVED:
        return "code_derived"
    if variable in schema_catalog.CODE_COUNTED:
        return "code_counted"
    if origin == SECOND_LOOK_ORIGIN:
        return "second_look"
    if origin == proposal_review.PERSON_STOPPED:
        return "stopped"
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    if isinstance(construction, Mapping) \
            and construction.get("operation") == proposal_executor.DATA_MINIMUM:
        return "data_minimum"
    if isinstance(proposal, Mapping) and schema_catalog.person_parts(dict(proposal)):
        return "person"
    return None


class _Wait(Exception):
    def __init__(self, names: Sequence[str]) -> None:
        super().__init__("waits")
        self.names = list(names)


def compute_agent(survey: Path | str, payload: Any, *, section: str,
                  variables: Sequence[str], drafts: DraftStore,
                  column_loader: Callable[[], Mapping[str, Any]],
                  names: Sequence[str] = (), noted: Sequence[str] = (),
                  context: Any = None) -> dict[str, dict[str, Any]]:
    """The draft result of each variable of one agent, after a fill.

    ``variables`` are the variables of the agent in card order, ``names``
    the variables of the fill that the triggers read, and ``noted`` the
    variables with a note of the person. ``context`` is the benchmark run
    context (benchmark_tools.context_of), or None when the run asked no
    benchmark question. A variable whose parent comes later gets its draft
    after that parent. A fault of one variable gives that variable no draft
    and a record with the type of the error; a fault of the payload records
    goes to the caller, which shows one line and goes on.

    The result is the record of each variable, and ``drafts.results`` keeps
    it. No file is written and no model request is made."""
    survey = Path(survey)
    shared, tasks, categorical, _assigned = questionnaire_extract._verified_find_inputs(
        payload, section)
    batch = run_common._batch_dependency_context(shared)
    types = run_common._column_types(shared)
    formats = run_common._column_formats(shared)
    held: dict[str, Any] = {}

    def columns() -> Mapping[str, Any]:
        if "columns" not in held:
            held["columns"] = column_loader()
        return held["columns"]

    records: dict[str, dict[str, Any]] = {}
    proposals: dict[str, Mapping[str, Any]] = {}
    pending = list(variables)
    waits: dict[str, list[str]] = {}
    moved = True
    while pending and moved:
        moved = False
        for variable in list(pending):
            try:
                record, proposal = _draft_one(
                    survey, payload, variable, drafts=drafts, shared=shared,
                    task=tasks.get(variable), batch=batch, types=types,
                    formats=formats, categorical=categorical, columns=columns)
            except _Wait as wait:
                waits[variable] = wait.names
                continue
            except Exception as error:  # noqa: BLE001 - one variable, no stop
                drafts.discard(variable)
                record, proposal = {"status": NOT_COMPUTED, "reason": WORDS["failed"].format(
                    error=type(error).__name__)}, None
            records[variable] = record
            if proposal is not None:
                proposals[variable] = proposal
            pending.remove(variable)
            moved = True
    for variable in pending:
        drafts.discard(variable)
        records[variable] = {"status": NOT_COMPUTED, "reason": WORDS["waits"].format(
            names=approved_columns.names_text(waits.get(variable, [])))}
    cache = _read_cache(context)
    year = int(context.year) if context is not None else None
    found: dict[str, dict[str, Any]] = {}
    for variable in variables:
        record = {"variable": variable, "agent": section, **records[variable]}
        drafts.results[variable] = record
        column = drafts.column(variable) if record["status"] in {DRAFT, APPROVED} else None
        if column is not None:
            add_numbers(record, variable, column, drafts, year=year, cache=cache)
        else:
            drafts.hold_numbers(variable, [], None, None)
        record["skip"] = _skip_reason(variable, record.get("origin"),
                                      proposals.get(variable), noted)
        record["triggers"] = (triggers(variable, record, year=year)
                              if variable in names else [])
        found[variable] = record
    # CHANGED (2026-10-28, second look, fix round 2): the total checks get
    # their numbers after every record of the agent is in the store. Before,
    # each check kept our count, and our count less the summary total of
    # lstatus gave the weight of 1 to 29 people with no lstatus.
    drafts.guard_totals()
    return found


def _draft_one(survey: Path, payload: Any, variable: str, *, drafts: DraftStore,
               shared: Mapping[str, Any], task: Mapping[str, Any] | None,
               batch: Mapping[str, Any], types: Mapping[str, str],
               formats: Mapping[str, str], categorical: Any,
               columns: Callable[[], Mapping[str, Any]]
               ) -> tuple[dict[str, Any], Mapping[str, Any] | None]:
    """(the record, the proposal) of one variable. It raises _Wait when a
    parent has no draft and no approval yet."""
    if variable in drafts.approved:
        drafts.discard(variable)
        return {"status": APPROVED}, None
    attempt = run_common._current_attempt(survey, payload, variable=variable)
    if attempt is None:
        drafts.discard(variable)
        return {"status": NOT_COMPUTED, "reason": WORDS["no_attempt"], "origin": None,
                "no_proposal": variable not in schema_catalog.CODE_DERIVED
                and variable not in schema_catalog.CODE_COUNTED}, None
    origin = _origin(attempt)
    base = {"attempt": attempt.name, "origin": origin}
    state = proposal_review.inspect_attempt(attempt)
    if _decided(state):
        drafts.discard(variable)
        return {**base, "status": NOT_COMPUTED, "reason": WORDS["decided"],
                "decided": True}, None
    if origin == "waits_for":
        drafts.discard(variable)
        return {**base, "status": NOT_COMPUTED, "reason": WORDS["waits_for"]}, None
    if origin in _NO_PROPOSAL_ORIGINS or state.next_action == "proposal" \
            or not (attempt / "proposal.json").is_file():
        drafts.discard(variable)
        return {**base, "status": NOT_COMPUTED, "reason": WORDS["no_proposal"],
                "no_proposal": origin != proposal_review.PERSON_STOPPED}, None
    proposal, _sha256 = run_common._read_json_snapshot(attempt / "proposal.json",
                                                       f"{variable} proposal")
    if proposal.get("variable") != variable:
        raise DraftError(f"The saved proposal is not a {variable} proposal.")
    if proposal.get("status") == "unresolved" \
            or not isinstance(proposal.get("construction"), Mapping):
        drafts.discard(variable)
        return {**base, "status": NOT_COMPUTED, "reason": WORDS["unresolved"],
                "no_proposal": True}, proposal
    if state.next_action == "acceptance":
        # The proposal has no acceptance receipt yet. The card writes it;
        # the draft validates in memory only, with no write.
        if task is None:
            raise DraftError(f"The payload has no {variable} task.")
        inputs = run_common._validation_inputs(payload, proposal, shared, task,
                                               variable=variable, **batch)
        validated, _validation = proposal_runtime.validate_submission(
            {"variable": variable, "proposal": proposal}, **inputs)
        if validated != proposal:
            raise DraftError(f"Local validation returned another {variable} proposal.")
    missing = [name for name in drafts.parents(variable, proposal) if name not in drafts]
    if missing:
        raise _Wait(missing)
    chosen = drafts.inputs_for(variable, proposal)
    execution_proposal = dict(proposal)
    if approved_columns.declared(proposal):
        execution_proposal = proposal_runtime.bind_draft_dependencies(
            proposal, approved_dependencies=drafts.complete(),
            draft_revisions=drafts.draft_revisions(approved_columns.declared(proposal)),
            expected_survey_id=survey.name,
            expected_input_revision=payload.input_revision)
    before = proposal_executor.columns_for_block(
        columns(), chosen.approved_columns, dependency_columns=chosen.dependency_columns)
    # CHANGED (2026-11-04, rotation panel): hsize and the head rule of
    # relationharm get the time parts of a rotation panel, as in the run
    # (code_built.household_period_for).
    import code_built  # noqa: PLC0415 - it imports modules that import this one

    execution = proposal_executor.execute_variable(
        execution_proposal, before, dependency_columns=chosen.dependency_columns,
        dependency_revisions=chosen.dependency_revisions, copy_inputs=False,
        column_types=types, categorical_profiles=categorical,
        approved_columns=chosen.approved_columns, column_formats=formats,
        household_period=code_built.household_period_for(survey, variable, columns(), types))
    drafts.add(variable, attempt.name, execution.result.after[variable],
               execution.result.result_revision)
    return {**base, "status": DRAFT}, proposal


def _read_cache(context: Any) -> Mapping[str, Any] | None:
    if context is None:
        return None
    try:
        return benchmarks.read_cache(context.cache)
    except (ValueError, OSError):
        return None


def add_numbers(record: dict[str, Any], variable: str, column: Sequence[Any],
                drafts: DraftStore, *, year: int | None,
                cache: Mapping[str, Any] | None) -> None:
    """Put the summary, the stored ILOSTAT rows and the total checks of one
    result into ``record``, and keep in ``drafts`` the people of each exact
    count of the record (memory only).

    Added (2026-10-28, second look, fix round 2). The summary and the count
    table count people of other universes and other groups of codes. When a
    count of the summary and a count of the table differ by 1 to
    MIN_PEOPLE - 1 people, the gap of the two counts is the weight of those
    people. An example is a hidden group of codes 2 and 9 in the summary
    and the row of code 2 in the table. Then the table keeps no count, as
    for a small row, and its count gaps keep no figure of ours. The total
    checks of the record hold no count until DraftStore.guard_totals reads
    every record of the store."""
    values = list(column)
    numbers, valued = _summary_parts(variable, values, drafts)
    record["summary"] = numbers
    people = _summary_people(variable, values, valued, numbers)
    part = ilostat_part(variable, values, drafts, year=year, cache=cache)
    adults: int | None = None
    checks: list[dict[str, Any]] | None = None
    if part is not None:
        record["ilostat"] = part
        table = _table_people(variable, values, drafts, part)
        if any(0 < (one ^ two).bit_count() < MIN_PEOPLE for one in people for two in table):
            _hide_counts(part["counts"])
            _hide_count_gaps(part.get("gaps") or [])
            table = []
        people += table
        checks = total_checks(part, drafts, cache, year)
        status, flags, _total, _source = _adult_rows(drafts)
        adults = _bits(flags) if status is None else None
        record["totals"] = [_hidden_check(check) for check in checks]
    drafts.hold_numbers(variable, people, adults, checks)


def _summary_people(variable: str, values: Sequence[Any], flags: Sequence[bool],
                    numbers: Mapping[str, Any]) -> list[int]:
    """The people of each exact count of a summary, as bits (_bits): the
    total, and for a variable with a count table, each shown code and the
    hidden codes when the summary shows their count. ``flags`` marks the
    people of the total (_summary_parts)."""
    if not isinstance(numbers.get("total"), int):
        return []
    found = [_bits(flags)]
    if variable not in shortlist.COUNT_TABLES:
        return found
    forms = {benchmark_tools._code(code) for code, _label in _labels(variable)}
    keys: list[Any] = []
    for index, value in enumerate(values):
        key = benchmark_tools._code(value) if flags[index] else None
        keys.append(OTHER_TEXT if isinstance(key, str) and key not in forms else key)
    shown = [OTHER_TEXT if row.get("code") is None else benchmark_tools._code(row["code"])
             for row in numbers.get("codes") or []]
    for wanted in shown:
        found.append(_bits([flag and key == wanted for flag, key in zip(flags, keys)]))
    hidden = numbers.get("hidden")
    if isinstance(hidden, Mapping) and isinstance(hidden.get("count"), int):
        found.append(_bits([flag and key not in shown for flag, key in zip(flags, keys)]))
    return found


def _hide_counts(counts: dict[str, Any]) -> None:
    """Take every count of ours out of a count table ("counts_small")."""
    for row in counts.get("rows") or []:
        row["ours"] = None
    counts["total"]["ours"] = None
    if counts.get("blank") is not None:
        counts["blank"]["ours"] = None
    counts["counts_small"] = True


def _hide_count_gaps(gaps: Sequence[dict[str, Any]]) -> None:
    """Take every figure of ours out of the count rows of a trigger."""
    for row in gaps:
        if row.get("kind") == "count" and not row.get("hidden"):
            row.update(ours=None, gap=None, percent=None, hidden=True,
                       reason=WORDS["gap_hidden"])


def _bits(flags: Sequence[bool]) -> int:
    """The flags of the rows as the bits of one int (row 0 is bit 0)."""
    packed = bytearray((len(flags) + 7) // 8)
    for index, flag in enumerate(flags):
        if flag:
            packed[index >> 3] |= 1 << (index & 7)
    return int.from_bytes(packed, "little")


def _hidden_check(check: Mapping[str, Any], reason: str | None = None) -> dict[str, Any]:
    """One total check with its status and no figure of ours: no count, no
    gap and no percent. A check with no count of ours does not change."""
    if not isinstance(check.get("ours"), int):
        return dict(check)
    hidden = {name: value for name, value in check.items() if name not in {"gap", "percent"}}
    hidden.update(ours=None, hidden=True)
    if reason:
        hidden["reason"] = reason
    return hidden


# ---------------------------------------------------------------------------
# the summary of one result
# ---------------------------------------------------------------------------


def _knowledge(variable: str) -> Mapping[str, Any]:
    record = checker_layer.contract(variable) or {}
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    return knowledge if isinstance(knowledge, Mapping) else {}


def kind_of(variable: str) -> str:
    """"codes", "number" or "text": the kind of the GLD values of one
    variable, from its contract."""
    knowledge = _knowledge(variable)
    if knowledge.get("value_labels"):
        return "codes"
    data_type = knowledge.get("data_type")
    if data_type in {"categorical_unordered", "categorical_ordered", "binary"}:
        return "codes"
    if data_type in {"numeric_continuous", "numeric_integer"}:
        return "number"
    return "text"


def _labels(variable: str) -> list[tuple[Any, str]]:
    """(code, label) of each GLD code of the contract, in its order."""
    found = []
    for item in _knowledge(variable).get("value_labels") or []:
        if isinstance(item, Mapping) and "value" in item:
            found.append((item["value"], str(item.get("label") or "").strip()))
    return found


def universe(variable: str, drafts: Any, rows: int) -> tuple[list[bool] | None, str]:
    """(the mask of the universe of the variable, its words). None is every
    person. The universe is the GLD universe: the lstatus group of a labor
    variable (checker_layer.lstatus_group), the people aged ed_mod_age or
    older for an education variable, the people aged minlaborage or older
    for lstatus, else every person. A person with no age stays in, as in the
    fixed lines of the template."""
    group = checker_layer.lstatus_group(variable)
    if group is not None:
        status = drafts.column("lstatus") if "lstatus" in drafts else None
        if status is None or len(status) != rows:
            return None, UNIVERSE_WORDS["no_parent"].format(name="lstatus")
        code = group[1]
        return [benchmark_tools._code(value) == code for value in status], \
            UNIVERSE_WORDS["group"].format(code=code)
    if variable in template_adapter.education_age_variables():
        low, key = "ed_mod_age", "education"
    elif variable == "lstatus":
        low, key = "minlaborage", "labor"
    else:
        return None, UNIVERSE_WORDS["everyone"]
    for name in (AGE, low):
        held = drafts.column(name) if name in drafts else None
        if held is None or len(held) != rows:
            return None, UNIVERSE_WORDS["no_parent"].format(name=name)
    ages, lows = drafts.column(AGE), drafts.column(low)
    mask = []
    for age, bound in zip(ages, lows):
        years, least = benchmark_tools._number(age), benchmark_tools._number(bound)
        mask.append(years is None or least is None or years >= least)
    return mask, UNIVERSE_WORDS[key]


def _weights(drafts: Any, rows: int) -> tuple[list[float] | None, str]:
    """(the weight of each row, its source), or (None, NO_WEIGHT).

    CHANGED (2026-11-04, benchmark weights): a weight that is blank, or 0 or
    less, in every row gives (None, BLANK_WEIGHT). Then each row counts once
    with that mark, as with no weight. Before, every row was left out, and
    the summary said "no one in" the universe."""
    held = drafts.column(WEIGHT) if WEIGHT in drafts else None
    if held is None or len(held) != rows:
        return None, NO_WEIGHT
    if benchmark_tools.weight_all_blank(held):
        return None, BLANK_WEIGHT
    source = drafts.source(WEIGHT) if hasattr(drafts, "source") else APPROVED
    return [benchmark_tools._number(value) or 0.0 for value in held], str(source)


def weight_mark(drafts: Any, rows: int) -> str:
    """The weight mark of a store: its source (DRAFT or APPROVED), NO_WEIGHT
    or BLANK_WEIGHT (Added 2026-11-04, benchmark weights)."""
    return _weights(drafts, rows)[1]


def _share(part: float, whole: float) -> float | None:
    return round(100.0 * part / whole, 1) if whole > 0 else None


def summary(variable: str, column: Sequence[Any], drafts: Any) -> dict[str, Any]:
    """The numbers of one result.

    The universe and the weight come from ``drafts`` (the draft store or
    the approved store). A row with a weight of 0 or less, or no weight, is
    left out when the weight is known, as in benchmark_tools.card_share.
    With no weight, every row counts once and "weight" is NO_WEIGHT. With a
    weight that is blank in every row, every row counts once and "weight" is
    BLANK_WEIGHT (2026-11-04). The words of second_look.summary_words then
    say that the shares count rows.

    The record holds the people of the universe with and without a value
    as shares only. A group of 1 to MIN_PEOPLE - 1 people gets no share,
    and "no_value" is then None with "no_value_small" True."""
    return _summary_parts(variable, column, drafts)[0]


def _summary_parts(variable: str, column: Sequence[Any],
                   drafts: Any) -> tuple[dict[str, Any], list[bool]]:
    """(the summary, a flag for each row: True for a person of the total).

    CHANGED (2026-10-28, second look, fix round 2): the body of summary,
    with the flags for DraftStore.guard_totals. The numbers do not change."""
    values = list(column)
    rows = len(values)
    weights, source = _weights(drafts, rows)
    mask, words = universe(variable, drafts, rows)
    kind = kind_of(variable)
    record: dict[str, Any] = {"kind": kind, "weight": source, "universe": words,
                              "min_people": MIN_PEOPLE}
    inside = []
    for index, value in enumerate(values):
        if mask is not None and not mask[index]:
            continue
        weight = 1.0 if weights is None else weights[index]
        if weight <= 0:
            continue
        inside.append((index, value, weight))
    flags = [False] * rows
    valued = []
    for index, value, weight in inside:
        if not checker_layer.stata_missing(value) \
                and benchmark_tools._code(value) is not None:
            flags[index] = True
            valued.append((value, weight))
    blank = len(inside) - len(valued)
    whole = sum(weight for _index, _value, weight in inside)
    record["no_value"] = None
    record["no_value_small"] = False
    if not inside:
        record["status"] = "empty"
    elif not valued:
        record["no_value"] = 100.0
    elif 0 < blank < MIN_PEOPLE or len(valued) < MIN_PEOPLE:
        record["no_value_small"] = True
    else:
        record["no_value"] = _share(whole - sum(weight for _v, weight in valued), whole)
    record["valued_any"] = bool(valued)
    if not inside:
        return record, flags
    if len(valued) < MIN_PEOPLE:
        record["status"] = "small" if valued else "no_value"
        return record, flags
    record["status"] = "ok"
    if kind == "codes":
        record.update(_code_table(variable, valued))
    elif kind == "number":
        numbers = [(benchmark_tools._number(value), weight) for value, weight in valued]
        numbers = [(number, weight) for number, weight in numbers if number is not None]
        total = sum(weight for _number, weight in numbers)
        record["mean"] = (round(sum(number * weight for number, weight in numbers) / total, 2)
                          if len(numbers) >= MIN_PEOPLE and total > 0 else None)
    else:
        record["distinct"] = len({benchmark_tools._code(value) for value, _w in valued})
    return record, flags


def _code_table(variable: str, valued: Sequence[tuple[Any, float]]) -> dict[str, Any]:
    """The count and the share of each code, with the codes of fewer than
    MIN_PEOPLE people hidden together.

    A code of the contract keeps its GLD form and label. A number outside
    the contract is a code too. A text outside the contract codes is never
    listed: all such texts make one row OTHER_TEXT. When the hidden codes
    hold 1 to MIN_PEOPLE - 1 people, the next smallest shown code is hidden
    too, until the hidden group holds MIN_PEOPLE people or more. So the
    total and the shown counts never give the count of a small code."""
    known = _labels(variable)
    forms = {benchmark_tools._code(code): (code, label) for code, label in known}
    groups: dict[Any, list[float]] = {}
    for value, weight in valued:
        key = benchmark_tools._code(value)
        if isinstance(key, str) and key not in forms:
            key = OTHER_TEXT
        held = groups.setdefault(key, [0, 0.0])
        held[0] += 1
        held[1] += weight
    total = sum(weight for _people, weight in groups.values())
    shown = {key for key, (people, _weight) in groups.items() if people >= MIN_PEOPLE}
    hidden = set(groups) - shown

    def hidden_people() -> int:
        return sum(groups[key][0] for key in hidden)

    while 0 < hidden_people() < MIN_PEOPLE and shown:
        smallest = min(shown, key=lambda key: (groups[key][0], str(key)))
        shown.discard(smallest)
        hidden.add(smallest)
    order = [benchmark_tools._code(code) for code, _label in known]

    def place(key: Any) -> tuple[int, Any]:
        if key in order:
            return order.index(key), ""
        return len(order), str(key)

    rows = []
    for key in sorted(shown, key=place):
        code, label = forms.get(key, (key, ""))
        if key == OTHER_TEXT:
            code, label = None, OTHER_TEXT
        rows.append({"code": code, "label": label,
                     "count": int(round(groups[key][1])),
                     "share": _share(groups[key][1], total)})
    found: dict[str, Any] = {"codes": rows, "total": int(round(total)), "hidden": None}
    if hidden:
        weight = sum(groups[key][1] for key in hidden)
        found["hidden"] = ({"codes": len(hidden), "count": int(round(weight)),
                            "share": _share(weight, total)}
                           if hidden_people() >= MIN_PEOPLE else {"codes": len(hidden)})
        if hidden_people() < MIN_PEOPLE:
            # Every code is hidden: no total either.
            found["total"] = None
    return found


# ---------------------------------------------------------------------------
# the stored ILOSTAT rows of the draft
# ---------------------------------------------------------------------------


# CHANGED (2026-11-04, benchmark weights): _ShareStore is gone. It gave each
# row a weight of 1 when the weight had no draft and no approval, so the lens
# and the second look saw counts of rows next to the ILOSTAT counts and
# rates ("unemployment_rate ours 50.0, ILOSTAT 6.5" on an invented frame
# whose weighted rate is 6.5). ilostat_part now reads the draft store as it
# is: with no weight, stored_compare.compute gives no figure of ours. Owner,
# 2026-11-04: "Yes please do the weights fix adn the spacing".


def ilostat_part(variable: str, column: Sequence[Any], drafts: Any, *,
                 year: int | None, cache: Mapping[str, Any] | None,
                 exact_shares: bool = False) -> dict[str, Any] | None:
    """The stored ILOSTAT rows of the draft of one variable, or None for a
    variable with no stored series or a run with no benchmark context.

    stored_compare.compute gives the rows, with the draft store in place of
    the approved columns. The record keeps the ILOSTAT groups only and no
    WDI line. A row of the count table of fewer than MIN_PEOPLE people
    makes every count of the table None, and a share whose codes hold fewer
    than MIN_PEOPLE people is None ("small"), so no count or share of a
    small group leaves the record. The kept shares are rounded to one
    decimal. "gaps" holds the rows that pass their limit (ilostat_gaps),
    computed before the shares are rounded, as the limit flag of the card.

    CHANGED (2026-10-28, second look, fix round 2): the gaps read the counts
    and the shares before code hides them. Before, a table with a row or a
    blank row of fewer than MIN_PEOPLE people kept no count, so no count
    row started the trigger, but the limit flag of the card named the gap.
    The card and the trigger follow one rule (owner, 2026-10-28: "Ok so all
    defaults"). A gap row of a hidden figure starts the trigger and holds no
    figure of ours.

    CHANGED (2026-11-04, benchmark weights): with no weight (NO_WEIGHT), or
    a weight that is blank in every row (BLANK_WEIGHT), each figure of ours
    is None, the ILOSTAT figures stay, and "ours_note" says why. Before, each
    row had a weight of 1, so ours was a count of rows.

    CHANGED (2026-11-14, early fixes): with exact_shares, the kept shares
    are not rounded. A caller that subtracts two shares rounds the gap
    itself. Before, the gap of the ILO approach came from rounded rates, so
    one card showed -16.7 in the second look and -16.6 in the block."""
    if variable not in shortlist.VARIABLES or year is None or cache is None:
        return None
    values = list(column)
    store = drafts
    found = SimpleNamespace(year=year, store=store)
    record = stored_compare.compute(found, cache, variable, lambda: values)
    weight = weight_mark(drafts, len(values))
    record["weight"] = weight
    if weight == NO_WEIGHT:
        record["ours_note"] = WORDS["no_weight"]
    elif weight == BLANK_WEIGHT:
        record["ours_note"] = benchmark_tools.WEIGHT_BLANK
    if not record.get("held"):
        record["gaps"] = []
        return record
    record["groups"] = [group for group in record.get("groups") or []
                        if group.get("source") == "ILOSTAT"]
    record["missing"] = [line for line in record.get("missing") or []
                         if not str(line).startswith("WDI ")]
    small = _small_parts(variable, store, values)
    exact: list[dict[str, Any]] = []
    whole: dict[str, Any] | None = None
    counts = record.get("counts")
    if isinstance(counts, dict):
        # The counts before code hides them, for ilostat_gaps only.
        whole = {"year": counts.get("year"), "total": dict(counts.get("total") or {}),
                 "rows": [dict(row) for row in counts.get("rows") or []]}
        if any(row.get("small") for row in counts.get("rows") or []) \
                or (counts.get("blank") or {}).get("small"):
            _hide_counts(counts)
            whole["counts_small"] = True
        for share in counts.get("shares") or []:
            exact.append({"key": share.get("key"), "label": share.get("label"),
                          "ours": share.get("ours"), "ilo": share.get("ilo"),
                          "year": counts.get("year"), "small": share.get("key") in small})
            if share.get("key") in small:
                share["ours"] = None
                share["small"] = True
            for name in ("ours", "ilo"):
                if isinstance(share.get(name), float) and not exact_shares:
                    share[name] = round(share[name], 1)
    for group in record["groups"]:
        for row in group.get("rows") or []:
            if not group.get("counts"):
                exact.append({"key": row.get("key"), "label": row.get("label"),
                              "ours": row.get("ours"), "ilo": row.get("published"),
                              "year": group.get("year"), "small": row.get("key") in small})
            if row.get("key") in small:
                row["ours"] = row["gap"] = None
                row["small"] = True
    record["gaps"] = ilostat_gaps(variable, exact, whole, year=year, weight=weight)
    return record


def _small_parts(variable: str, store: Any, values: Sequence[Any]) -> set[str]:
    """The keys of the measures whose codes hold fewer than MIN_PEOPLE
    people (benchmark_tools.card_count "rows")."""
    small = set()
    for key, _label, spec in shortlist.measure_rows(variable):
        result, _refusal = benchmark_tools.card_count(store, lambda: values, variable,
                                                      {**spec, "sex": "all"})
        if result is not None and result["rows"] < MIN_PEOPLE:
            small.add(key)
    return small


def _table_people(variable: str, values: Sequence[Any], store: Any,
                  part: Mapping[str, Any]) -> list[int]:
    """The people of each exact count of the count table of ``part``, as
    bits (_bits): each shown row, the total, and the total with the blank
    row. A count that the record hides gives nothing.

    Added (2026-10-28, second look, fix round 2). The people are the people
    of benchmark_tools.card_count: a weight above 0, an age at or above the
    age of the table, and a code of a row, or a blank result for the blank
    row (with the code of "blank_where" when the table names one)."""
    counts = part.get("counts")
    if not isinstance(counts, Mapping) \
            or not isinstance((counts.get("total") or {}).get("ours"), int):
        return []
    spec = shortlist.COUNT_TABLES[variable]
    every = {benchmark_tools._code(code) for row in spec["rows"] for code in row["codes"]}
    low = spec.get("age_min")
    weight = store.column(WEIGHT)
    age = store.column(AGE) if low is not None and AGE in store else None
    where = spec.get("blank_where")
    other = None
    if where is not None and where[0] in store:
        other = store.column(where[0])
        if other is not None and len(other) != len(values):
            other = None
    codes: list[Any] = []
    blank: list[bool] = []
    for index, value in enumerate(values):
        share = benchmark_tools._number(weight[index])
        years = benchmark_tools._number(age[index]) if age is not None else None
        if share is None or share <= 0 or (low is not None and (years is None
                                                                or years < low)):
            codes.append(None)
            blank.append(False)
            continue
        code = benchmark_tools._code(value)
        codes.append(code if code in every else None)
        blank.append(code is None and (where is None or (
            other is not None and benchmark_tools._code(other[index])
            == benchmark_tools._code(where[1]))))
    found = []
    shown = {row.get("key") for row in counts.get("rows") or []
             if isinstance(row.get("ours"), int)}
    for row in spec["rows"]:
        if row["key"] in shown:
            wanted = {benchmark_tools._code(code) for code in row["codes"]}
            found.append(_bits([code in wanted for code in codes]))
    table = [code is not None for code in codes]
    found.append(_bits(table))
    if isinstance((counts.get("blank") or {}).get("ours"), int):
        found.append(_bits([one or two for one, two in zip(table, blank)]))
    return found


def _adult_rows(drafts: Any) -> tuple[str | None, list[bool], float, str | None]:
    """(a status with no count, or None; a flag for each row, True for a
    person aged TOTAL_AGE or older with a weight above 0; the weighted count
    of those people; the source of the weight) of the total check.

    Added (2026-10-28, second look, fix round 2): the count of total_check,
    with the flags for DraftStore.guard_totals. The count does not change."""
    weight = drafts.column(WEIGHT) if WEIGHT in drafts else None
    age = drafts.column(AGE) if AGE in drafts else None
    if weight is None:
        return "no_weight", [], 0.0, None
    source = drafts.source(WEIGHT) if hasattr(drafts, "source") else APPROVED
    # CHANGED (2026-11-04, benchmark weights): a weight that is blank in
    # every row has its own status. It was "small" ("fewer than 30 people
    # are aged 15 or older").
    if benchmark_tools.weight_all_blank(weight):
        return "blank_weight", [], 0.0, source
    if age is None or len(age) != len(weight):
        return "no_age", [], 0.0, source
    flags: list[bool] = []
    total = 0.0
    for share, years in zip(weight, age):
        share, years = benchmark_tools._number(share), benchmark_tools._number(years)
        kept = not (share is None or share <= 0 or years is None or years < TOTAL_AGE)
        flags.append(kept)
        if kept:
            total += share
    if sum(flags) < MIN_PEOPLE:
        return "small", flags, total, source
    return None, flags, total, source


def total_checks(part: Mapping[str, Any], drafts: Any,
                 cache: Mapping[str, Any] | None, year: int | None) -> list[dict[str, Any]]:
    """Step 1 of the owner's procedure for each ILOSTAT year of ``part``:
    our weighted count of the people aged TOTAL_AGE and older against the
    ILOSTAT population aged 15 and older of the same year
    (shortlist.population_15).

    Owner, 2026-10-28: "There first needs to be an understanding why there
    is a huge difference and whether the existing data can recreate the
    unemployment in ILO (given teh conditions that the counts are the same
    for all over 15 with the 15+ population reported by ILO)." Our count
    uses age and weight only, also when the universe of the variable starts
    at a lower age. The tolerance is the same-total rule of the count table
    (stored_compare.TOTAL_LIMIT: 0.1%). Each check has a "status": "equal",
    "different", "no_weight", "blank_weight" (2026-11-04), "no_age",
    "no_population" or "small". The checks here hold every number. A record
    of compute_agent gets them through DraftStore.guard_totals, which can
    hide our count."""
    years: list[int] = []
    counts = part.get("counts")
    if isinstance(counts, Mapping) and isinstance(counts.get("year"), int):
        years.append(counts["year"])
    for group in part.get("groups") or []:
        if isinstance(group.get("year"), int) and group["year"] not in years:
            years.append(group["year"])
    checks = []
    for used in years:
        checks.append(total_check(drafts, cache, used, survey_year=year))
    return checks


def total_check(drafts: Any, cache: Mapping[str, Any] | None, used: int, *,
                survey_year: int | None = None) -> dict[str, Any]:
    """The total check of one ILOSTAT year (total_checks)."""
    found: dict[str, Any] = {"year": used, "survey_year": survey_year,
                             "age": TOTAL_AGE, "ours": None, "ilostat": None,
                             "id": None, "weight": None}
    population = shortlist.population_15(cache, used)
    if population is not None:
        found.update(ilostat=population["people"], id=population["id"])
    status, _flags, total, source = _adult_rows(drafts)
    if status == "no_weight":
        return {**found, "status": status}
    found["weight"] = source
    if status is not None:
        return {**found, "status": status}
    found["ours"] = int(round(total))
    if population is None or population["people"] <= 0:
        return {**found, "status": "no_population"}
    gap = found["ours"] - population["people"]
    same = abs(gap) * stored_compare.TOTAL_LIMIT <= population["people"]
    return {**found, "gap": gap, "percent": round(100.0 * gap / population["people"], 2),
            "same": same, "status": "equal" if same else "different"}


# ---------------------------------------------------------------------------
# the triggers of code
# ---------------------------------------------------------------------------


def ilostat_gaps(variable: str, rates: Sequence[Mapping[str, Any]],
                 counts: Mapping[str, Any] | None, *, year: int | None,
                 weight: str) -> list[dict[str, Any]]:
    """The ILOSTAT rows whose gap passes its limit (the defaults of the
    design for the year and the variables), or [].

    ``rates`` are the ILOSTAT rates or shares before they are rounded, each
    {"key", "label", "ours", "ilo", "year", "small"}, and ``counts`` is the
    count table of stored_compare.compute, or None. Only TRIGGER_VARIABLES start
    this trigger, and only with a weight of a draft or an approval. A rate
    passes when its gap is above stored_compare.year_limit of its year: 0.3
    points at the survey year plus 1.0 point for each year of distance,
    within YEAR_WINDOW years. A row more than YEAR_WINDOW years away starts
    nothing. A count row passes when it is more than 1% from its ILOSTAT
    count, only at the survey year and with the same total of the count
    table (0.1%), as the limit flag of the card. No WDI row is read. The
    rows give ours, ILOSTAT and the gap rounded to one decimal, and the side
    of ours ("direction": ABOVE or BELOW).

    CHANGED (2026-10-28, second look, fix round 2): ``rates`` and ``counts``
    hold the figures before code hides them. A rate with "small" True (a
    share of fewer than MIN_PEOPLE people) and every count row of a table
    with "counts_small" True still start the trigger, as the limit flag of
    the card, but their row holds no figure of ours: "ours", "gap" and
    "percent" are None, "hidden" is True and "reason" says why. Before, such
    a row started nothing. The ILOSTAT figures are published, so they stay."""
    # CHANGED (2026-11-04, benchmark weights): a weight that is blank in
    # every row starts nothing either (BLANK_WEIGHT).
    if variable not in TRIGGER_VARIABLES or year is None or weight in UNWEIGHTED:
        return []
    found: list[dict[str, Any]] = []
    for row in rates:
        ours, published = row.get("ours"), row.get("ilo")
        limit = stored_compare.year_limit(row.get("year"), year)
        if limit is None or not isinstance(ours, (int, float)) \
                or not isinstance(published, (int, float)):
            continue
        gap = ours - published
        if abs(gap) > limit + stored_compare.LIMIT_EPSILON:
            hidden = bool(row.get("small"))
            found.append({"kind": "rate", "key": row.get("key"), "label": row.get("label"),
                          "ours": None if hidden else round(ours, 1),
                          "ilostat": round(published, 1),
                          "gap": None if hidden else round(gap, 1) + 0.0,
                          "direction": ABOVE if gap > 0 else BELOW, "hidden": hidden,
                          "year": row.get("year"),
                          "distance": stored_compare.year_distance(row.get("year"), year),
                          "limit": limit, **_hidden_words(hidden)})
    if isinstance(counts, Mapping) \
            and stored_compare.year_distance(counts.get("year"), year) == 0:
        hidden = bool(counts.get("counts_small"))
        total = counts.get("total") or {}
        mine, published = total.get("ours"), total.get("ilo")
        same = isinstance(mine, int) and isinstance(published, int) and published > 0 \
            and abs(mine - published) * stored_compare.TOTAL_LIMIT <= published
        for row in counts.get("rows") or [] if same else []:
            mine, published = row.get("ours"), row.get("ilo")
            if not isinstance(mine, int) or not isinstance(published, int) or published <= 0:
                continue
            percent = 100.0 * (mine - published) / published
            if abs(percent) > stored_compare.COUNT_LIMIT + stored_compare.LIMIT_EPSILON:
                found.append({"kind": "count", "key": row.get("key"),
                              "label": row.get("label"),
                              "ours": None if hidden else mine, "ilostat": published,
                              "gap": None if hidden else mine - published,
                              "percent": None if hidden else round(percent, 1),
                              "direction": ABOVE if mine > published else BELOW,
                              "hidden": hidden, "year": counts.get("year"), "distance": 0,
                              "limit": stored_compare.COUNT_LIMIT, **_hidden_words(hidden)})
    return found


def _hidden_words(hidden: bool) -> dict[str, str]:
    """The reason of a gap row with no figure of ours, or nothing."""
    return {"reason": WORDS["gap_hidden"]} if hidden else {}


def triggers(variable: str, record: Mapping[str, Any], *,
             year: int | None) -> list[dict[str, Any]]:
    """The triggers of code of one draft record (the design).

    1. No proposal: the fill left the variable with no proposal (no
       source, a failed fill, a stopped fill, or an unresolved proposal).
    2. No value: the draft gives no value to anyone in the universe of the
       variable, and the universe holds people.
    3. An ILOSTAT gap above the limit (ilostat_gaps).

    A skip of the design, a decided card and a card that waits for a
    parent start nothing."""
    if record.get("skip") or record.get("decided"):
        return []
    found: list[dict[str, Any]] = []
    if record.get("no_proposal"):
        found.append({"kind": NO_PROPOSAL, "reason": record.get("reason")})
        return found
    numbers = record.get("summary")
    if isinstance(numbers, Mapping) and numbers.get("status") == "no_value":
        found.append({"kind": NO_VALUE, "universe": numbers.get("universe")})
    part = record.get("ilostat")
    gaps = list(part.get("gaps") or []) if isinstance(part, Mapping) \
        and variable in TRIGGER_VARIABLES and year is not None else []
    if gaps:
        found.append({"kind": ILOSTAT_GAP, "rows": gaps,
                      "totals": list(record.get("totals") or [])})
    return found


__all__ = ["ABOVE", "APPROVED", "BELOW", "DRAFT", "DraftError", "DraftStore", "FAULT_LINE",
           "ILOSTAT_GAP", "MIN_PEOPLE", "NO_PROPOSAL", "NO_VALUE", "NO_WEIGHT",
           "BLANK_WEIGHT", "UNWEIGHTED",
           "SECOND_LOOK_ORIGIN", "TRIGGER_VARIABLES", "add_numbers", "compute_agent",
           "ilostat_gaps", "ilostat_part", "kind_of", "summary", "total_check",
           "total_checks", "triggers", "universe", "weight_mark"]

"""The approved result columns of one harmonization run.

Added (2026-09-30, B1 run loop). The owner's go-ahead for the build: "R1,
R2, R3, R4, R6 and R7 "yes"; R8 "sure"; R9 "yes remove it from B1" (the
runtime label); R5 "Approve R5"; D1 to D6 "approve d1-d6"."

Spec R5: "After [a], keep the approved result column in memory. No row value
goes to disk. On a resume, execute each approved proposal again in run order,
and compare its result_revision with approval.json. A difference makes that
variable and every variable that needs it unresolved ("the approved result
changed"), with no model call."

CHANGED (2026-11-12, saved approved values): the owner changed the sentence
"No row value goes to disk" of rule R5 for one purpose. The export computed
every approved result again, and that was most of its time on a large
survey. The owner chose on 2026-11-12, from four choices, choice "C": "At
approval, code saves the values of the variable in the Work folder. The
export loads them and computes nothing for an unchanged variable." So
adopt() also writes the approved column to
Work/harmonization/approved-values/<variable>.jsonl (approved_values.py).
The values stay in Work on the computer, next to assembled.dta, which holds
all the raw data already. They never go to a model, to a log upload or to
the mailbox results. The other parts of rule R5 did not change: the run
keeps the columns in memory, and a resume executes each approved proposal
again.

The store holds one column and one approval identity for each variable with
a complete approval. A later card gets the columns of its parents
(schema_catalog.NEEDS) and of its declared dependencies from here. The
payload of a later agent gets the identities (``complete()``), so a fill can
declare a dependency on an approved result. Nothing here makes a model
call. The store writes no file. The disk records are the ``approved_inputs``
field of result.json, with names and fingerprints only, and since 2026-11-12
the values file that adopt() writes.
"""
from __future__ import annotations

from pathlib import Path
import sys
import threading
from typing import Any, Callable, Mapping, NamedTuple, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_values  # noqa: E402
import run_common  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import questionnaire_extract  # noqa: E402
import schema_catalog  # noqa: E402
import template_adapter  # noqa: E402

_IDENTITY_KEYS = frozenset({"survey_id", "input_revision", "shared_payload_sha256",
                            "result_revision", "approval_scope"})
# The outcomes of adopt().
ADDED = "added"
CHANGED = "changed"
WAITS = "waits"
PENDING = "pending"


class ApprovedColumnsError(run_common.RunError):
    """An approved column cannot be stored. The message is value-free."""


class Inputs(NamedTuple):
    """The approved columns that one executor takes.

    ``dependency_columns`` and ``dependency_revisions`` are the declared
    dependencies of the proposal. ``approved_columns`` are the parents of
    the variable outside the declared dependencies. ``pins`` gives the
    result revision of every column in the two groups."""

    dependency_columns: dict[str, Sequence[Any]]
    dependency_revisions: dict[str, str]
    approved_columns: dict[str, Sequence[Any]]
    pins: dict[str, str]


NO_INPUTS = Inputs({}, {}, {}, {})


def names_text(names: Sequence[str]) -> str:
    """"a", "a and b" or "a, b and c"."""
    names = list(names)
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def code_inputs(variable: str, proposal: Mapping[str, Any] | None) -> list[str]:
    """The approved columns that a derived operation reads: the detailed
    variable and its version, or [] for any other proposal.

    Added (2026-10-01, B2 new constructions, stage 3). Decision B2-D29: the
    derived industrycat10 and occup read the approved detailed code of the
    same agent as an approved column (schema_catalog.CODE_INPUTS), not as a
    declared dependency. The version is an input of the derivation too. So
    a resume gives WAITS, not CHANGED, when one of the two approvals is
    gone, and result.json pins both (decision D4).

    CHANGED (2026-10-01, B4b item 17): a model operation of the variable
    also gives its approved inputs (schema_catalog.OPERATION_INPUTS), for
    example empstat for band_midpoint. Owner, 2026-10-01: "Ok if no exact
    amount then lets impute the wage_no_compen using the midpoint, for the
    top band, just use the minimum". Then a skipped empstat gives "waits for
    empstat" (decision D3), and result.json pins its revision (decision D4).
    The read comes before the return for a variable with no CODE_INPUTS
    entry.

    CHANGED (2026-10-05, the minimum ages from the data): a code-only
    operation with an OPERATION_INPUTS entry gives its inputs too. The
    operation data_minimum of minlaborage and ed_mod_age reads the approved
    age. Before, only a model operation gave its inputs."""
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    operation = construction.get("operation") if isinstance(construction, Mapping) else None
    detail = schema_catalog.CODE_INPUTS.get(variable)
    known = schema_catalog.OPERATIONS.get(operation) if isinstance(operation, str) else None
    supported = known is not None and schema_catalog.operation_supports(operation, variable)
    if supported \
            and operation in schema_catalog.OPERATION_INPUTS:
        return list(schema_catalog.operation_inputs(operation, variable))
    if supported and not known.code_only:
        return list(schema_catalog.operation_inputs(operation, variable))
    if detail is None or known is None or not known.code_only \
            or not supported:
        return []
    # CHANGED (2026-11-12, section 10): the version of a detailed code of
    # the second job is the version of the primary job.
    partner = schema_catalog.primary_of(detail)
    versions = [version for version, name in schema_catalog.VERSION_PARTNERS.items()
                if name == partner]
    return [detail, *versions]


def declared(proposal: Mapping[str, Any] | None) -> list[str]:
    """The declared dependencies of a proposal, in order."""
    if not isinstance(proposal, Mapping):
        return []
    found = proposal.get("dependencies")
    return [name for name in found if isinstance(name, str)] \
        if isinstance(found, list) else []


class ApprovedColumns:
    """The approved columns of the run and their approval identities.

    CHANGED (2026-11-14, sections in parallel): one lock guards each change
    and each read that iterates, because agents of a parallel run share
    the store."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._columns: dict[str, list[Any]] = {}
        self._identities: dict[str, dict[str, Any]] = {}
        # The last executed column of each variable in this pass, so that
        # [a] adds it with no second execution.
        self._held: dict[str, tuple[str, list[Any], str]] = {}
        # The variables whose approval used an earlier result of a parent
        # (decision D4). The run counts them and does not reopen them.
        self.stale: set[str] = set()

    def __contains__(self, name: object) -> bool:
        with self._lock:
            return name in self._columns

    def names(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._columns)

    def column(self, name: str) -> list[Any] | None:
        with self._lock:
            return self._columns.get(name)

    def identity(self, name: str) -> dict[str, Any] | None:
        with self._lock:
            identity = self._identities.get(name)
            return dict(identity) if identity is not None else None

    def complete(self) -> dict[str, dict[str, Any]]:
        """The identities of the complete approvals, for a later payload."""
        with self._lock:
            return {name: dict(self._identities[name]) for name in sorted(self._identities)}

    def add(self, variable: str, column: Sequence[Any],
            identity: Mapping[str, Any]) -> None:
        """Keep one approved column. Only a complete approval is kept."""
        with self._lock:
            if variable not in schema_catalog.catalog_scopes()["active"]:
                raise ApprovedColumnsError("Only an active variable has an approved column.")
            if not isinstance(identity, Mapping) or set(identity) != _IDENTITY_KEYS \
                    or identity.get("approval_scope") != proposal_runtime.COMPLETE_APPROVAL_SCOPE:
                raise ApprovedColumnsError(
                    f"The approval of {variable} is not a complete result.")
            if isinstance(column, (str, bytes)):
                raise ApprovedColumnsError(f"The approved {variable} is not a column.")
            values = list(column)
            for other in self._columns.values():
                if len(other) != len(values):
                    raise ApprovedColumnsError(
                        f"The approved {variable} has another row count.")
                break
            self._columns[variable] = values
            self._identities[variable] = dict(identity)
            self._held.pop(variable, None)

    def discard(self, variable: str) -> None:
        """Forget the approved column of one variable, for example before
        the person reopens its card (Added 2026-10-20, the earlier
        decisions). A variable with no column does nothing."""
        with self._lock:
            self._columns.pop(variable, None)
            self._identities.pop(variable, None)
            self._held.pop(variable, None)
            self.stale.discard(variable)

    def hold(self, attempt: Path, variable: str, values: Sequence[Any],
             revision: str) -> None:
        """Keep the column of the last execution of one variable."""
        with self._lock:
            self._held[variable] = (_key(attempt), list(values), str(revision))

    def held(self, attempt: Path, variable: str) -> tuple[list[Any], str] | None:
        with self._lock:
            found = self._held.get(variable)
            if found is None or found[0] != _key(attempt):
                return None
            return found[1], found[2]

    def parents(self, variable: str,
                proposal: Mapping[str, Any] | None = None) -> list[str]:
        """The parents of a variable (NEEDS) and its declared dependencies.

        CHANGED (2026-10-01, B2 new constructions, stage 3): and the code
        inputs of a derived operation (code_inputs, decision B2-D29)."""
        names = list(schema_catalog.NEEDS.get(variable, ()))
        names += [name for name in declared(proposal) if name not in names]
        names += [name for name in code_inputs(variable, proposal) if name not in names]
        return [name for name in names if name != variable]

    def missing(self, variable: str, proposal: Mapping[str, Any] | None = None,
                *, open_names: Sequence[str] = ()) -> list[str]:
        """The parents with no approved column, without the open ones.

        Decision D3: "A skipped or unresolved parent makes its dependents
        unresolved, with no model call." A parent that is still open (its
        card comes later in the same agent) does not count."""
        with self._lock:
            waiting = set(open_names)
            return [name for name in self.parents(variable, proposal)
                    if name not in self._columns and name not in waiting]

    def inputs_for(self, variable: str, proposal: Mapping[str, Any]) -> Inputs:
        """The approved columns that the executor of one proposal takes.

        CHANGED (2026-10-01, B2 new constructions, stage 3): the code inputs
        of a derived operation go into the approved columns, with their pins
        (decision B2-D29).

        CHANGED (2026-10-08, the education-age rule): a variable of the rule
        (template_adapter.education_age_rules) also gets the approved age and
        ed_mod_age (schema_catalog.EDUCATION_AGE_INPUTS), with their pins, so
        a new approval of either makes its approval stale (decision D4).
        They are no parents: missing() does not list them."""
        with self._lock:
            names = declared(proposal)
            dependency_columns = {name: self._columns[name] for name in names
                                  if name in self._columns}
            dependency_revisions = {
                name: str(self._identities[name]["result_revision"])
                for name in dependency_columns}
            wanted = [*schema_catalog.NEEDS.get(variable, ()),
                      *code_inputs(variable, proposal)]
            if template_adapter.education_age_rules(variable):
                wanted += [name for name in schema_catalog.EDUCATION_AGE_INPUTS
                           if name not in wanted]
            approved = {name: self._columns[name] for name in wanted
                        if name not in names and name != variable
                        and name in self._columns}
            pins = {name: str(self._identities[name]["result_revision"])
                    for name in sorted({*dependency_columns, *approved})}
            return Inputs(dependency_columns, dependency_revisions, approved, pins)


def _key(attempt: Path) -> str:
    return str(Path(attempt).absolute())


def approval_identity(attempt: Path) -> dict[str, Any] | None:
    """The identity of a saved approval, or None when the attempt has no
    approval. A routing-only lstatus approval gives its identity too; the
    caller reads its scope."""
    state = proposal_review.inspect_attempt(attempt)
    if state.decision != "approve" or state.next_action != "complete" \
            or state.decision_path is None:
        return None
    record = run_common._read_json(state.decision_path, "saved approval")
    identity = record.get("identity")
    if not isinstance(identity, Mapping) or set(identity) != _IDENTITY_KEYS:
        raise ApprovedColumnsError("The saved approval has no valid identity.")
    return dict(identity)


def replay(
    survey: Path,
    payload: Any,
    attempt: Path,
    *,
    store: ApprovedColumns,
    section: str,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
) -> tuple[list[Any], str]:
    """Execute the saved proposal of one attempt again with the approved
    columns of the store. It returns the result column and its revision. It
    is free: no model call, no Stata run and no write."""
    variable = Path(attempt).parent.parent.name
    proposal = run_common._read_json(Path(attempt) / "proposal.json",
                                     f"{variable} proposal")
    if proposal.get("variable") != variable:
        raise ApprovedColumnsError(f"The saved proposal is not a {variable} proposal.")
    chosen = store.inputs_for(variable, proposal)
    execution_proposal = proposal_runtime.bind_deferred_dependencies(
        proposal,
        approved_dependencies=store.complete(),
        expected_survey_id=survey.name,
        expected_input_revision=payload.input_revision,
    )
    before = column_loader() if column_loader is not None \
        else run_common._load_columns(payload)
    raw = before
    # CHANGED (2026-10-01, B1 run loop, verifier round 1): the replay reads
    # the same columns as the first execution (columns_for_block). Verifier
    # round 2: the declared dependencies too.
    before = proposal_executor.columns_for_block(
        before, chosen.approved_columns,
        dependency_columns=chosen.dependency_columns)
    if variable == "lstatus":
        execution = proposal_executor.execute_lstatus(
            execution_proposal, before,
            dependency_columns=chosen.dependency_columns,
            dependency_revisions=chosen.dependency_revisions, copy_inputs=False,
            approved_columns=chosen.approved_columns)
    else:
        shared, _tasks, categorical, _assigned = \
            questionnaire_extract._verified_find_inputs(payload, section)
        # CHANGED (2026-10-01, B2 new constructions): the replay takes the
        # trusted display formats too, so an approved date operation gives
        # its approved result_revision again (B2 plan, R4).
        # CHANGED (2026-11-04, rotation panel): hsize and the head rule of
        # relationharm get the time parts of a rotation panel, as in the
        # first execution (code_built.household_period_for).
        import code_built  # noqa: PLC0415 - it imports modules that import this one

        execution = proposal_executor.execute_variable(
            execution_proposal, before,
            dependency_columns=chosen.dependency_columns,
            dependency_revisions=chosen.dependency_revisions, copy_inputs=False,
            column_types=run_common._column_types(shared),
            categorical_profiles=categorical,
            approved_columns=chosen.approved_columns,
            column_formats=run_common._column_formats(shared),
            household_period=code_built.household_period_for(
                survey, variable, raw, run_common._column_types(shared)))
    return list(execution.result.after[variable]), execution.result.result_revision


def adopt(
    survey: Path,
    payload: Any,
    attempt: Path,
    *,
    store: ApprovedColumns,
    section: str,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    note: Callable[[str], None] | None = None,
) -> tuple[str, list[str]]:
    """Add the approved column of one attempt to the store.

    It returns (ADDED, []), (CHANGED, []) when the replay gives another
    result revision than approval.json, (WAITS, parents) when a parent has
    no approved column, or (PENDING, []) when the approval is not complete
    (the routing-only lstatus approval). A column that this pass executed is
    taken as it is; another column comes from replay(). The caller writes
    the unresolved attempt of CHANGED and WAITS.

    CHANGED (2026-11-12, saved approved values): an added column also goes
    to its values file in Work (approved_values.save), so the export does
    not compute it again. Owner, 2026-11-12: choice "C" (the module text
    has the words). Before, the function wrote nothing. A write that fails
    gives one dim line through ``note`` and changes nothing else.
    """
    variable = Path(attempt).parent.parent.name
    identity = approval_identity(attempt)
    if identity is None \
            or identity.get("approval_scope") != proposal_runtime.COMPLETE_APPROVAL_SCOPE:
        return PENDING, []
    proposal = run_common._read_json(Path(attempt) / "proposal.json",
                                     f"{variable} proposal")
    missing = store.missing(variable, proposal)
    if missing:
        return WAITS, missing
    held = store.held(attempt, variable)
    # The result revision of each approved input of the computation that
    # made the values: the pins of result.json for the column of this pass,
    # the pins of today for a replay.
    pins: Mapping[str, str] | None = None
    if held is not None and held[1] == identity["result_revision"]:
        values = held[0]
    else:
        pins = store.inputs_for(variable, proposal).pins
        try:
            values, revision = replay(survey, payload, attempt, store=store,
                                      section=section, column_loader=column_loader)
        except (proposal_executor.ProposalExecutionError,
                proposal_runtime.ProposalConstructionError):
            return CHANGED, []
        if revision != identity["result_revision"]:
            return CHANGED, []
    store.add(variable, values, identity)
    # Decision D4: an approval that used an earlier result of a parent is
    # stale. The run counts it and does not reopen it.
    used = proposal_review.approved_inputs(attempt)
    if any((store.identity(name) or {}).get("result_revision") != revision
           for name, revision in used.items()):
        store.stale.add(variable)
    _save_values(survey, variable, attempt, values, identity,
                 used if pins is None else pins, note)
    return ADDED, []


def _save_values(survey: Path, variable: str, attempt: Path, values: Sequence[Any],
                 identity: Mapping[str, Any], pins: Mapping[str, str],
                 note: Callable[[str], None] | None) -> None:
    """Write the values file of one approved column (Added 2026-11-12, saved
    approved values).

    hsize and relationharm get no file here. Their result also depends on
    the time parts of a rotation panel, and only the replay knows the parts
    that it used. The export saves their values after its first replay. A
    file with the record of this approval stays as it is, so a resume does
    not write every file again."""
    import code_built  # noqa: PLC0415 - it imports modules that import this one

    if variable in code_built.HOUSEHOLD_PERIOD_VARIABLES:
        return
    line = approved_values.save(survey, variable, attempt, values, identity,
                                approved_values.inputs(pins), rewrite=False)
    if line and note is not None:
        note(line)

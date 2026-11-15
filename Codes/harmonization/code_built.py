"""The proposals that code builds, and their attempts (build B2).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S1 and S2: code fills the six survey
constants and hhid and pid with no model call. Spec S7: code sets
isic_version and isco_version and derives industrycat10 and occup.

A code-built variable gets a normal proposal that code writes, in a normal
attempt folder, with task.json origin "code_built" and a one-line basis.
It then runs the normal validation, execution, Stata render, checks, card
and decision (B2 plan, section 1.2). The card has the keys [a] [k] [c] and
no [s], because no model is involved.

Stage 1 of B2 builds the writer and the two rules that every code-built
proposal follows. The later stages are its users.

CHANGED (2026-10-01, B2 new constructions, stage 2): the proposals of the
six survey constants (spec S1, survey_constants and constant_proposal) and
of hhid and pid (spec S2, key_plan and key_proposals). The values of the
constants come from the folder names, and the keys from the confirmed key of
Work/harmonization-prep/unique-id-findings.json. No function here holds a
respondent value: names, folder names, roles, widths and counts only.

CHANGED (2026-10-01, B2 new constructions, stage 3): the versions and the
broad variables of spec S7. version_rule sets isic_version and isco_version
from the approved detailed codes (the full match, the earlier version when
two match, else the declared version), and derived_proposal derives
industrycat10 and occup from the approved detailed code with the scope of
the detailed proposal. broad_map and model_map read the model's map of a
broad column for the comparison.

CHANGED (2026-10-01, B4b item 16): the weight rule (weight_rule and
weight_facts). Owner, 2026-10-01: "compare the sums with the population of
the weight's universe; within 10% is close; an annual source weight gives
weight = source and no weight_q; a period weight gives weight_q = source and
weight = source / k; any other result shows the ratios, and the agent
reasons." Code computes the verdict from the sums and the WDI populations,
the fill and the checker read it, and the facts hold sums and ratios only.

CHANGED (2026-10-05, the minimum ages from the data): data_minimum_proposal
gives minlaborage or ed_mod_age from the data when the agent says that no
document states the minimum age. Owner, 2026-10-05: "Use the data minimum".
The agent names the column of the question, and the operation data_minimum
gives every row the youngest approved age with an answer in that column.
"""
from __future__ import annotations

import copy
from collections import OrderedDict
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))
# template_locals (the folder constants) is in Codes/assembly. It goes last,
# so no module of this folder or of readiness is shadowed.
if str(HERE.parent / "assembly") not in sys.path:
    sys.path.append(str(HERE.parent / "assembly"))

import checker_layer  # noqa: E402
import constructions  # noqa: E402
import run_common  # noqa: E402
import payload_builder  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import questionnaire_extract  # noqa: E402
import rotation_panel  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402

CODE_BUILT = proposal_review.CODE_BUILT
AGENT = "section-run"
# The evidence kinds of a code-built proposal (B2 plan, C17): the folder
# name or the prep findings (metadata), or a rule of the contract (gld_rule).
EVIDENCE_KINDS = ("metadata", "gld_rule")
# CHANGED (2026-10-01, B2 new constructions, stage 2): the two group cards
# of SUR (B2 plan, section 1.3). The constants card holds the six survey
# constants, and the keys card holds hhid and pid.
CONSTANTS = ("harmonization", "countrycode", "year", "survname", "vermast",
             "veralt")
KEYS = ("hhid", "pid")
GLD_MARKER = "GLD"
GLD_BASIS = "the GLD rule: harmonization is GLD"
# The prep file of the confirmed key, and its status for a unique key
# (Codes/assembly/key_agent.py, UNIQUE_KEY).
FINDINGS = "unique-id-findings.json"
FINDINGS_REFERENCE = "Work/harmonization-prep/unique-id-findings.json"
UNIQUE_KEY = "unique_primary_key_found"
# The prep roles of a household part of hhid (decision B2-D26). The GLD
# template note of hhid names "psu code, ssu" as parts, and
# Codes/assembly/key_columns.py says every role except the person line keys
# a household or an interview.
HOUSEHOLD_ROLES = ("household", "sampling unit", "stratum", "area type",
                   "geography", "interview")
PERIOD_ROLE = "period"
# CHANGED (2026-11-04, rotation panel): the prep roles of a time part. A
# visit is a time part too (owner, 2026-11-03: "month or wave or some time
# component").
TIME_ROLES = ("period", "visit")
PERSON_ROLE = "person line"
SEPARATOR = "-"


class CodeBuiltError(run_common.RunError):
    """A code-built proposal cannot be written. The message is value-free."""


def code_evidence(kind: str, reference: str) -> dict[str, Any]:
    """The one evidence item of a code-built proposal.

    It has no quote, so the evidence check counts no questionnaire quote,
    and the proposal has no limitation (B2 plan, C17)."""
    if kind not in EVIDENCE_KINDS:
        raise CodeBuiltError("A code-built proposal cites metadata or a GLD rule.")
    text = " ".join(str(reference).split())
    if not text:
        raise CodeBuiltError("A code-built evidence item needs a reference.")
    return {"id": "e1", "kind": kind, "reference": text, "page": None,
            "quote": None}


def proposal_frame(payload: Any, variable: str, *, section: str) -> dict[str, Any]:
    """The fields of a code-built proposal that the payload decides: the
    survey, the input revision, the shared payload pin and the row unit.

    The caller adds the construction, the domain, the sources and the
    evidence. The scope is everyone; a caller may replace it."""
    shared, tasks, _categorical, _assigned = \
        questionnaire_extract._verified_find_inputs(payload, section)
    if variable not in tasks:
        raise CodeBuiltError(f"The {section} payload has no {variable} task.")
    task = tasks[variable]
    schema = task["output"]["schema"]
    version = ((schema.get("properties") or {}).get("schema_version") or {}).get(
        "const", schema_catalog.PROPOSAL_SCHEMA_VERSION)
    return {
        "schema_version": version,
        "variable": variable,
        "survey_id": shared["survey"]["id"],
        "input_revision": copy.deepcopy(payload.input_revision),
        "shared_payload_sha256": task["shared_payload"]["sha256"],
        "status": "proposed",
        "scope": {"row_unit": shared["scope"]["row_unit"],
                  "applies_if": {"always": True}, "reference_period": None},
        "dependencies": [], "dependency_revisions": {},
        "sources": [], "evidence": [], "questions": [], "bindings": [],
        "construction": None, "domain": {},
        "preserve_and_compare": {
            "provided_source_ids": [], "preserved_names": [],
            "comparison": "not_needed",
            "reason": "Code built this result; no provided comparator.",
        },
        "limitations": [],
    }


def keep_assembled(proposal: Mapping[str, Any],
                   columns: Sequence[str] | set[str]) -> dict[str, Any] | None:
    """Keep an assembled column with the GLD name of the variable under the
    alias <name>_src, or None when code must build nothing.

    Decision B2-D24 (B2 plan, C4): the executor and the Stata compiler
    refuse a proposal that replaces an assembled column of its own name
    without preserving it. The column becomes a raw_answer source and a
    provided source with the alias <name>_src. When <name>_src is also an
    assembled column, the function gives None: a constant then joins the
    fill batch, and hhid and pid get the unresolved card."""
    result = copy.deepcopy(dict(proposal))
    variable = str(result.get("variable"))
    columns = set(columns)
    if variable not in columns:
        return result
    alias = f"{variable}_src"
    if alias in columns:
        return None
    sources = result.setdefault("sources", [])
    if not any(isinstance(item, Mapping) and item.get("id") == variable
               for item in sources):
        sources.append({"id": variable, "kind": "raw_answer", "missing_codes": []})
    compare = result.setdefault("preserve_and_compare", {})
    provided = compare.setdefault("provided_source_ids", [])
    if variable not in provided:
        provided.append(variable)
    compare.setdefault("preserved_names", []).append(
        {"source_id": variable, "name": alias})
    compare["comparison"] = "not_needed"
    compare["reason"] = (f"Code built {variable}; the assembled column "
                         f"{variable} stays as {alias}.")
    return result


def _basis_text(basis: str) -> str:
    text = " ".join(str(basis).split())
    if not text:
        raise CodeBuiltError("A code-built attempt needs a one-line basis.")
    # CHANGED (2026-11-14, card text has no limit): the whole basis. The card
    # shows it in NOTES, and it was cut at 200 characters.
    return text


def write_code_attempt(
    survey: Path,
    payload: Any,
    variable: str,
    proposal: Mapping[str, Any],
    *,
    section: str,
    basis: str,
    fields: Mapping[str, Any] | None = None,
    origin: str = CODE_BUILT,
) -> Path:
    """Write one code-built proposal in a new attempt, with its task.json and
    the moved current.json, as a model attempt has them.

    CHANGED (2026-10-07, harmonize-compare, part B): ``origin`` is
    "code_built" for the cards of before, and "reused" for a card that code
    builds from the reuse plan (reuse_cards.py). The writer is the same.

    The writer follows section_run._unresolved_attempt. The proposal must
    validate against the task of the payload, so the attempt binds to the
    payload revision like a model attempt. task.json holds the origin
    "code_built", the one-line ``basis`` and the optional ``fields`` (for
    example the model attempt whose map a derived card compares). The run
    then executes, checks and shows the attempt like any other."""
    shared, tasks, _categorical, _assigned = \
        questionnaire_extract._verified_find_inputs(payload, section)
    if variable not in tasks:
        raise CodeBuiltError(f"The {section} payload has no {variable} task.")
    if proposal.get("variable") != variable or proposal.get("status") != "proposed" \
            or not isinstance(proposal.get("construction"), Mapping):
        raise CodeBuiltError(f"The code-built {variable} proposal is not complete.")
    extra = dict(fields or {})
    reserved = {"origin", "basis", "variable", "attempt_id"} & set(extra)
    if reserved:
        raise CodeBuiltError("The task fields of a code-built attempt are reserved.")
    task = tasks[variable]
    # CHANGED (2026-10-26, cards at the end): the proposal validates with the
    # trusted names whose pin may be DRAFT (run_common._batch_dependency_
    # context), so a derived card or a data-minimum card that copies the
    # DRAFT pin of the model proposal validates. Before, it failed.
    inputs = run_common._validation_inputs(
        payload, proposal, shared, task, variable=variable,
        **run_common._batch_dependency_context(shared))
    validated, _validation = proposal_runtime.validate_submission(
        {"variable": variable, "proposal": dict(proposal)}, **inputs)
    root = run_common._harmonization_root(Path(survey))
    attempts = root / "variables" / variable / "attempts"
    attempt_id = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-")
                  + f"{variable}-{origin.replace('_', '-')}-"
                  + uuid.uuid4().hex[:8])
    attempt = attempts / attempt_id
    section_session._assert_confined_output(attempt, root)
    attempts.mkdir(parents=True, exist_ok=True)
    section_session._assert_confined_output(attempt, root)
    attempt.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    section_session._atomic_json(attempt / "task.json", {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "agent": AGENT,
        "variable": variable,
        "payload_revision": payload.revision,
        "shared_payload": section_session._artifact_pointer(
            Path(payload.shared_path), root),
        "variable_task": section_session._artifact_pointer(
            Path(payload.task_paths[variable]), root),
        "started_at_utc": started,
        "section": section,
        "origin": origin,
        "basis": _basis_text(basis),
        **extra,
    }, root=root)
    section_session._atomic_json(attempt / "proposal.json", validated, root=root)
    section_session._atomic_json(attempts.parent / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt_id,
        "attempt_ref": attempt.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (attempt / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(attempt / "task.json"),
        },
        "started_at_utc": started,
    }, root=root)
    return attempt


# ---------------------------------------------------------------------------
# S1: the six survey constants (2026-10-01, B2 stage 2)
# ---------------------------------------------------------------------------

def _valid_value(variable: str, value: Any) -> bool:
    """True when the value fits the value schema of the contract, as the
    type_domain check reads it (for example the countrycode enum and the
    survname pattern)."""
    schema = checker_layer.contract(variable)
    if not schema:
        return False
    from jsonschema import Draft7Validator  # noqa: PLC0415

    return Draft7Validator(schema["$defs"]["value"]).is_valid(value)


def survey_constants(survey: Path) -> dict[str, tuple[Any, str]]:
    """(value or None, basis) for the six survey constants of a survey.

    harmonization is "GLD" by the GLD rule. The five folder values come from
    template_locals.survey_constants with the Stata folder of the data and
    the prep folder of the survey, as assembly.do reads them (decision
    B2-D28). A value that fails the value schema of its contract is None,
    so that variable joins the SUR fill (spec S1: "A folder name that does
    not fit the pattern sends that variable to the SUR fill batch")."""
    import prep_paths  # noqa: PLC0415
    import survey_paths  # noqa: PLC0415
    import template_locals  # noqa: PLC0415

    found: dict[str, tuple[Any, str]] = {"harmonization": (GLD_MARKER, GLD_BASIS)}
    stata = survey_paths.find_stata_dir(Path(survey))
    if stata is None:
        found.update({name: (None, "no Data/Stata folder") for name in CONSTANTS[1:]})
    else:
        found.update(template_locals.survey_constants(
            stata, prep_paths.prep_folder(Path(survey))))
    for name in CONSTANTS:
        value, basis = found[name]
        if value is not None and not _valid_value(name, value):
            found[name] = (None, basis)
    return found


def expected_constants(survey: Path) -> dict[str, Any]:
    """The constants that fit, for the checker context key
    ``metadata_expected``."""
    return {name: value for name, (value, _basis) in survey_constants(survey).items()
            if value is not None}


def constant_proposal(payload: Any, variable: str, value: Any, basis: str, *,
                      section: str, columns: Sequence[str] | set[str]
                      ) -> dict[str, Any] | None:
    """The fixed-value proposal of one survey constant, or None when code
    must build nothing (decision B2-D24: <name>_src is also a column)."""
    if variable not in CONSTANTS or value is None:
        raise CodeBuiltError(f"{variable} has no folder value.")
    proposal = proposal_frame(payload, variable, section=section)
    if variable == "harmonization":
        proposal["evidence"] = [code_evidence("gld_rule", "contract_harmonization.json")]
        explanation = "The GLD rule gives the marker GLD."
    else:
        proposal["evidence"] = [code_evidence("metadata", basis.removeprefix("from "))]
        explanation = "Code reads the value from the folder name."
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": value,
        "context_basis": basis, "evidence_refs": ["e1"],
        "explanation": explanation,
    }
    return keep_assembled(proposal, columns)


# ---------------------------------------------------------------------------
# S2: hhid and pid from the confirmed key (2026-10-01, B2 stage 2)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KeyPart:
    """One part of the confirmed key: its column, its role in hhid and pid
    (household, period or person line), the role that prep gave it, and the
    width of its widest text in the data.

    CHANGED (2026-11-04, rotation panel): a time part has the role period,
    and its prep role is period or visit. A time part with the prep role
    visit was refused before."""

    column: str
    role: str
    prep_role: str
    width: int


@dataclass(frozen=True)
class KeyPlan:
    """The parts of hhid and pid, in order: the household parts in the order
    of the confirmed key, then the time parts, then the person-line part.

    CHANGED (2026-11-04, rotation panel): ``parts`` keeps the time parts, so
    the weight rule and the other readers of the period still work. hhid and
    pid leave the time parts out, unless the person keeps them with the key
    [t] (``keep_time``). Owner, 2026-11-03: "if rotation panel, we need to
    code hhid and pid without the time component." The lead's decision 1
    applies the same form to a file that is not a panel.

    - ``household_period``: the time parts and their widths that hsize, the
      head rule and the household checks add to hhid in a rotation panel,
      else empty.
    - ``record_key``: the columns that identify one row, for example
      ("pid", "QuarterNo") in a rotation panel.
    - ``has_household``: False when the key has no part with the role
      household. Code then builds pid only, and hhid gets its own card (the
      lead's decision 10).
    - ``assessment``: the record of rotation_panel.assess."""

    parts: tuple[KeyPart, ...]
    household_period: tuple[tuple[str, int], ...] = ()
    record_key: tuple[str, ...] = ("pid",)
    keep_time: bool = False
    has_household: bool = True
    assessment: Mapping[str, Any] | None = field(default=None, compare=False, repr=False)

    @property
    def time_parts(self) -> tuple[KeyPart, ...]:
        return tuple(part for part in self.parts if part.role == PERIOD_ROLE)

    @property
    def hhid_parts(self) -> tuple[KeyPart, ...]:
        if not self.has_household:
            return ()
        return tuple(part for part in self.parts if part.role != PERSON_ROLE
                     and (self.keep_time or part.role != PERIOD_ROLE))

    @property
    def pid_parts(self) -> tuple[KeyPart, ...]:
        if not any(part.role == PERSON_ROLE for part in self.parts):
            return ()
        return tuple(part for part in self.parts
                     if self.keep_time or part.role != PERIOD_ROLE)

    @property
    def household_keys(self) -> list[str]:
        """The hhid parts (C6). CHANGED (2026-11-04): the time parts stay
        out, as in hhid."""
        return [part.column for part in self.hhid_parts]

    @property
    def period_keys(self) -> list[str]:
        """The time parts with the prep role period. The weight rule reads
        them, so it never reads a visit."""
        return [part.column for part in self.time_parts if part.prep_role == PERIOD_ROLE]

    @property
    def time_keys(self) -> list[str]:
        """Every time part, with the prep role period or visit (Added
        2026-11-04). The key checks get them under the context key
        period_keys."""
        return [part.column for part in self.time_parts]

    @property
    def person_keys(self) -> list[str]:
        return [part.column for part in self.parts]

    @property
    def verdict(self) -> str | None:
        return (self.assessment or {}).get("verdict")


def findings_masters(survey: Path) -> list[Mapping[str, Any]] | None:
    """The master records (position "M") of the trusted prep file
    unique-id-findings.json, or None when the file is missing or unreadable.

    The read is the trusted read of section_run._key_context (B2 plan, R5):
    the file must be a regular file directly in the prep folder of the
    survey.

    CHANGED (2026-10-01, B3, R4): the read moved to
    payload_builder.prep_master_records, because the payload build reads the
    period keys from the same file. The rule does not change."""
    return payload_builder.prep_master_records(survey)


def _part_width(column: str, values: Sequence[Any], kind: str | None) -> int | str:
    """The width of the widest text of one key part, or the reason that
    makes the key unclear. A number must be whole, from 0 to 2**53 - 1.

    CHANGED (2026-11-04, rotation panel): the rule moved to
    rotation_panel.value_width, so a time column that prep listed outside
    the key gets the same check. The rule does not change."""
    return rotation_panel.value_width(column, values, kind)


def key_plan(masters: list[Mapping[str, Any]] | None,
             before: Mapping[str, Sequence[Any]],
             column_types: Mapping[str, str] | None = None, *,
             person_part: bool = True,
             override: Mapping[str, Any] | None = None,
             survey: str = "survey") -> KeyPlan | str:
    """The parts of hhid and pid from the confirmed key of prep, or the
    reason that the key is not clear.

    The key is clear when (B2 plan, section 3.2): prep confirmed a unique
    key of exactly one master dataset; exactly one candidate is selected,
    and it is the confirmed key; exactly one part has the role person line;
    every other part has a household role (decision B2-D26) or a time role;
    every part is an assembled column; and every number in a part is whole,
    from 0 to 2**53 - 1. The reason holds column names and roles only.

    CHANGED (2026-10-27, check audit): with ``person_part`` False, the plan
    holds the household parts and the time parts only. The rule of the
    person-line part is not checked. This is the plan of hhid when only the
    person-line part is not clear (household_plan), so code builds hhid and
    only pid gets the card keys_unclear. Owner, 2026-10-26: "Stop being so
    anal".

    CHANGED (2026-11-04, rotation panel): the plan runs the rotation panel
    assessment (rotation_panel.assess) with the full master record in both
    modes. A time part with the prep role visit is a time part now, and the
    key may hold two time parts. For a rotation panel, the time columns
    that prep listed outside the key and that the rule took join the parts.
    hhid and pid leave the time parts out (KeyPlan). ``override`` is the
    person's choice of the key [t] of the keys card. A key with a person
    line and no part with the role household is clear for pid; hhid then
    gets its own card (the lead's decision 10). The owner, 2026-11-03: "if
    rotation panel, we need to code hhid and pid without the time
    component."
    """
    if masters is None:
        return f"prep wrote no readable {FINDINGS}"
    if not masters:
        return "prep found no master dataset"
    if len(masters) > 1:
        return "prep found more than one master dataset"
    record = masters[0]
    if record.get("status") != UNIQUE_KEY:
        return "prep found no confirmed unique key for the master dataset"
    key = record.get("candidate_key")
    if not isinstance(key, list) or not key \
            or not all(isinstance(name, str) and name for name in key) \
            or len(set(key)) != len(key):
        return "prep found no confirmed unique key for the master dataset"
    selected = [row for row in record.get("candidate_combinations") or []
                if isinstance(row, Mapping) and row.get("selected") is True]
    if len(selected) != 1:
        return ("prep selected more than one candidate key" if selected
                else "prep selected no candidate key")
    if list(selected[0].get("key") or []) != key:
        return "the selected candidate key differs from the confirmed key"
    roles: dict[str, str] = {}
    for item in record.get("variables") or []:
        if isinstance(item, Mapping) and isinstance(item.get("variable"), str):
            roles.setdefault(item["variable"], str(item.get("role") or "").strip())
    for column in key:
        role = roles.get(column, "")
        if role not in (*HOUSEHOLD_ROLES, *TIME_ROLES, PERSON_ROLE):
            return (f"prep gave the key part {column} the role {role}" if role
                    else f"prep gave the key part {column} no role")
    person = [column for column in key if roles[column] == PERSON_ROLE]
    has_household = any(roles[column] == "household" for column in key)
    # CHANGED (2026-11-04, rotation panel): a key of a person id and time
    # parts only (no part with a household role) builds pid, and hhid gets
    # its own card (the lead's decision 10). A key with another household
    # role and no part with the role household stays unclear, as before.
    if not has_household and (len(person) != 1 or any(
            roles[column] in HOUSEHOLD_ROLES for column in key)):
        return "prep found no household part in the confirmed key"
    if not person_part:
        pass
    elif len(person) != 1:
        return ("prep found more than one person-line part in the confirmed key"
                if person else "prep found no person-line part in the confirmed key")
    types = dict(column_types or {})
    widths: dict[str, int] = {}
    for column in key:
        if not person_part and roles[column] == PERSON_ROLE:
            continue
        if column not in before:
            return f"the key part {column} is not an assembled column"
        width = rotation_panel.value_width(column, before[column], types.get(column),
                                           allow_empty=roles[column] in TIME_ROLES)
        if isinstance(width, str):
            return width
        widths[column] = width
    try:
        assessment = rotation_panel.cached_assess(record, before, column_types=types,
                                                  override=override, survey=survey)
    except rotation_panel.KeyNotClear as error:
        if person_part:
            return str(error)
        # The household plan of before, with the period part in hhid, when
        # the rule cannot count the key (a person-line part that is not an
        # assembled column).
        assessment = None
    household = [KeyPart(column, "household", roles[column], widths[column])
                 for column in key if roles[column] in HOUSEHOLD_ROLES]
    if assessment is None:
        period = [column for column in key if roles[column] in TIME_ROLES]
        return KeyPlan(tuple([
            *household,
            *(KeyPart(column, PERIOD_ROLE, roles[column], max(widths[column], 1))
              for column in period)]), keep_time=True, has_household=has_household,
            record_key=("hhid",))
    time_widths = {entry["column"]: entry["width"] for entry in assessment["columns"]}
    time = [KeyPart(column, PERIOD_ROLE, roles[column], max(int(time_widths[column]), 1))
            for column in assessment["time_parts"]]
    lines = [KeyPart(column, PERSON_ROLE, PERSON_ROLE, widths[column])
             for column in (person if person_part else [])]
    return KeyPlan(tuple([*household, *time, *lines]),
                   household_period=rotation_panel.household_period(assessment),
                   record_key=tuple(assessment["record_key"]),
                   keep_time=assessment["time_part_in_ids"] == rotation_panel.KEEP,
                   has_household=has_household, assessment=assessment)


def household_plan(masters: list[Mapping[str, Any]] | None,
                   before: Mapping[str, Sequence[Any]],
                   column_types: Mapping[str, str] | None = None, *,
                   override: Mapping[str, Any] | None = None,
                   survey: str = "survey") -> KeyPlan | None:
    """The plan of hhid alone when the full key plan is not clear only
    because of its person-line part, else None (Added 2026-10-27, check
    audit). The plan holds the household parts and the time parts
    (key_plan with ``person_part`` False).

    CHANGED (2026-11-04, rotation panel): the rotation panel rule reads the
    full key, every person-line part too, and hhid leaves the time parts
    out."""
    full = key_plan(masters, before, column_types, override=override, survey=survey)
    if isinstance(full, KeyPlan) or full not in PERSON_PROBLEMS:
        return None
    found = key_plan(masters, before, column_types, person_part=False,
                     override=override, survey=survey)
    return found if isinstance(found, KeyPlan) and found.has_household else None


def survey_key_plan(survey: Path, before: Mapping[str, Sequence[Any]],
                    column_types: Mapping[str, str] | None = None, *,
                    household: bool = True) -> KeyPlan | str:
    """The key plan of a survey, with the person's choice of the saved
    rotation panel record (Added 2026-11-04, rotation panel). With
    ``household``, a key that is not clear only because of its person-line
    part gives the plan of hhid (household_plan). Every reader of the plan
    in a run calls this function, so all of them read the same parts."""
    masters = findings_masters(survey)
    master = masters[0] if masters and len(masters) == 1 else None
    override, _dropped = rotation_panel.read_choice(survey, master)
    # The run reads the plan for many variables, and the plan reads every
    # value of the key columns. One plan for each set of inputs is kept
    # (_PLANS). The key holds the identity of each column, and the entry
    # keeps the columns, so an identity cannot be reused while it lives.
    # CHANGED (2026-11-04, check round 1 of the build): the key also holds
    # a hash of the values (rotation_panel.column_fingerprint), so a column
    # that a caller changes in place gives a new plan.
    names = list((master or {}).get("candidate_key") or [])
    names += [str(item.get("variable")) for item in (master or {}).get("variables") or []
              if isinstance(item, Mapping)
              and str(item.get("role") or "").strip() in TIME_ROLES]
    held = [(name, before[name]) for name in dict.fromkeys(names) if name in before]
    try:
        cache_key = (str(Path(survey)), household,
                     json.dumps(masters, sort_keys=True, default=str),
                     json.dumps(override, sort_keys=True, default=str),
                     json.dumps(dict(column_types or {}), sort_keys=True),
                     tuple(rotation_panel.column_fingerprint(name, values)
                           for name, values in held))
    except TypeError:
        cache_key = None
    if cache_key is not None and cache_key in _PLANS:
        _PLANS.move_to_end(cache_key)
        return _PLANS[cache_key][1]
    plan = key_plan(masters, before, column_types, override=override,
                    survey=Path(survey).name)
    if not isinstance(plan, KeyPlan) and household:
        house = household_plan(masters, before, column_types, override=override,
                               survey=Path(survey).name)
        plan = house if house is not None else plan
    if cache_key is not None:
        _PLANS[cache_key] = ([values for _name, values in held], plan)
        while len(_PLANS) > 8:
            _PLANS.popitem(last=False)
    return plan


# The last plans of survey_key_plan (Added 2026-11-04, rotation panel).
_PLANS: "OrderedDict[tuple, tuple[list, KeyPlan | str]]" = OrderedDict()


def write_panel_record(survey: Path, payload: Any, plan: KeyPlan) -> str | None:
    """Write the rotation panel record of ``plan`` to Work/harmonization, or
    give the reason that code wrote none (Added 2026-11-04, rotation panel).

    The record holds the sha256 of the findings file and of assembled.dta,
    so it follows the files (owner rule, 2026-10-17). A choice of the person
    that code dropped, because the confirmed key changed, gives a flag. A
    record that fails the schema or the parts rule is a fault of the
    program: the caller gives the keys the card of the reason, and the run
    goes on."""
    if plan.assessment is None:
        return None
    record = copy.deepcopy(dict(plan.assessment))
    record["survey"] = Path(survey).name
    findings = record["inputs"]["findings"]
    data = record["inputs"]["data"]
    try:
        import prep_paths  # noqa: PLC0415

        prep = (payload_builder._harmonization_output_root(Path(survey)).parent
                / prep_paths.PREP_DIRNAME)
        path = prep / FINDINGS
        findings["sha256"] = run_common._sha256(path) if path.is_file() else None
    except (ImportError, OSError, ValueError, AttributeError):
        findings["sha256"] = None
    revision = getattr(payload, "input_revision", None)
    dataset = revision.get("assembled_dataset") if isinstance(revision, Mapping) else None
    sha = dataset.get("sha256") if isinstance(dataset, Mapping) else None
    data["sha256"] = sha if isinstance(sha, str) and len(sha) == 64 else None
    masters = findings_masters(survey)
    _choice, dropped = rotation_panel.read_choice(
        survey, masters[0] if masters and len(masters) == 1 else None)
    if dropped and not any(flag.get("code") == "inputs_changed" for flag in record["flags"]):
        record["flags"].append({"code": "inputs_changed", "text": dropped})
    try:
        rotation_panel.write_record(survey, record)
    except (rotation_panel.RotationPanelError, OSError, ValueError) as error:
        text = " ".join(str(error).split()).rstrip(".")
        return text[:1].lower() + text[1:] if text else "the rotation panel record failed"
    return None


# The GLD variables that group by the household of one period in a rotation
# panel (Added 2026-11-04, rotation panel): hsize counts it, and the head
# rule of relationharm gives it one head. The pid block checks its record
# key with the same time parts.
HOUSEHOLD_PERIOD_VARIABLES = ("hsize", "relationharm")


def household_period_for(survey: Path, variable: str,
                         before: Mapping[str, Sequence[Any]],
                         column_types: Mapping[str, str] | None = None
                         ) -> tuple[tuple[str, int], ...]:
    """The time parts and widths that ``variable`` adds to the approved hhid,
    or () (Added 2026-11-04, rotation panel).

    Only hsize and relationharm get them, and only in a rotation panel whose
    hhid leaves the time parts out. Every path that executes these two
    variables reads this one function: the run, the replay of the approved
    columns, the drafts and the second look. A key that is not clear gives
    (), so a model-built hhid groups as before."""
    if variable not in HOUSEHOLD_PERIOD_VARIABLES:
        return ()
    try:
        plan = survey_key_plan(survey, before, column_types)
    except (OSError, ValueError, rotation_panel.RotationPanelError):
        return ()
    if not isinstance(plan, KeyPlan):
        return ()
    if any(column not in before for column, _width in plan.household_period):
        return ()
    return plan.household_period


def render_period_for(survey: Path, variable: str,
                      before: Mapping[str, Sequence[Any]],
                      column_types: Mapping[str, str] | None = None
                      ) -> tuple[tuple[str, int], ...]:
    """The time parts that the Stata block of ``variable`` reads, or ()
    (Added 2026-11-04, rotation panel): the household of one period of hsize
    and of the head rule, and the check line "isid pid <time parts>" of the
    pid block."""
    if variable == "pid":
        # CHANGED (2026-11-04, check round 2 of the build): the check line
        # reads the time parts of the record key only. After [t] keep on a
        # key with no household part, hsize still groups by the time part,
        # but pid holds it, so the record key is pid alone.
        period = household_period_for(survey, "hsize", before, column_types)
        if not period:
            return ()
        plan = survey_key_plan(survey, before, column_types)
        keys = set(plan.record_key[1:]) if isinstance(plan, KeyPlan) else set()
        return tuple(item for item in period if item[0] in keys)
    return household_period_for(survey, variable, before, column_types)


# The reasons of key_plan that come from the person-line part only.
PERSON_PROBLEMS = frozenset({
    "prep found more than one person-line part in the confirmed key",
    "prep found no person-line part in the confirmed key",
})


def joined_text(parts: Sequence[KeyPart]) -> str:
    """"DiaryID-QuarterNo": the part names joined with the separator."""
    return SEPARATOR.join(part.column for part in parts)


def key_proposals(plan: KeyPlan, payload: Any, *, section: str,
                  columns: Sequence[str] | set[str]
                  ) -> dict[str, dict[str, Any] | None]:
    """The code-built proposals of hhid and pid (spec S2).

    hhid is the household parts, each padded on the left to its widest
    value and joined with "-". pid is the same parts and then the
    person-line part, built from the raw parts and not from hhid (decision
    B2-D6). A proposal is None when code must build nothing (decision
    B2-D24: <name>_src is also a column).

    CHANGED (2026-11-04, rotation panel): hhid and pid leave out the time
    parts of the key, unless the person keeps them (KeyPlan.keep_time).
    Owner, 2026-11-03: "if rotation panel, we need to code hhid and pid
    without the time component."
    """
    found: dict[str, dict[str, Any] | None] = {}
    for variable, parts in (("hhid", plan.hhid_parts), ("pid", plan.pid_parts)):
        # CHANGED (2026-11-04, rotation panel): a key with no household
        # part gives no hhid, and a plan with no person-line part gives no
        # pid. The caller gives that key its own card (keys_unclear).
        if not parts:
            continue
        proposal = proposal_frame(payload, variable, section=section)
        proposal["sources"] = [{"id": part.column, "kind": "raw_answer",
                                "missing_codes": []} for part in parts]
        proposal["evidence"] = [code_evidence("metadata", FINDINGS_REFERENCE)]
        proposal["construction"] = {
            "strategy": "calculation_or_derivation",
            "operation": "concatenate_padded",
            "parts": [{"source_id": part.column, "role": part.role,
                       "width": part.width} for part in parts],
            "separator": SEPARATOR, "evidence_refs": ["e1"],
            "explanation": ("The parts of the confirmed key of "
                            "harmonization-prep, padded and joined."),
        }
        found[variable] = keep_assembled(proposal, columns)
    return found


def key_basis(plan: KeyPlan, variable: str) -> str:
    """The one-line basis of a key attempt."""
    parts = plan.hhid_parts if variable == "hhid" else plan.pid_parts
    return f"{variable} = {joined_text(parts)}, from the confirmed key in {FINDINGS}"


def key_fields(plan: KeyPlan) -> dict[str, Any]:
    """The task.json fields of a key attempt: the role that prep gave each
    part, for the keys card.

    CHANGED (2026-11-04, rotation panel): the field rotation_panel holds the
    verdict, the record key and the counts of the assessment, for the PANEL
    block of the keys card (panel_fields). Names, roles, widths and counts
    only."""
    fields: dict[str, Any] = {
        "prep_roles": {part.column: part.prep_role for part in plan.parts}}
    if plan.assessment is not None:
        fields["rotation_panel"] = panel_fields(plan.assessment)
    return fields


def panel_fields(record: Mapping[str, Any]) -> dict[str, Any]:
    """The part of the rotation panel record that the keys card shows
    (Added 2026-11-04, rotation panel)."""
    measures = record.get("measures") or {}
    roles = {entry["column"]: entry["prep_role"] for entry in record.get("columns") or []}
    widths = {entry["column"]: entry["width"] for entry in record.get("columns") or []}
    key = list(record.get("confirmed_key") or [])
    return {
        "verdict": record.get("verdict"),
        "code_verdict": record.get("code_verdict"),
        "decider": record.get("decider"),
        "reason": record.get("reason"),
        "time_part_in_ids": record.get("time_part_in_ids"),
        "time_parts": [{"column": column, "prep_role": roles.get(column),
                        "width": widths.get(column), "in_key": column in key}
                       for column in record.get("time_parts") or []],
        "key_has_time_part": any(roles.get(column) in TIME_ROLES for column in key),
        # Added (2026-11-04, check round 2 of the build): with no household
        # part, hhid comes from its own card, so [t] changes pid only.
        "key_has_household_part": bool(record.get("household_parts")),
        "hhid_parts": list(record.get("hhid_parts") or []),
        "pid_parts": list(record.get("pid_parts") or []),
        "record_key": list(record.get("record_key") or []),
        "household_grain": list(record.get("household_grain") or []),
        "measures": {name: measures.get(name) for name in (
            "rows", "periods", "person_keys", "person_keys_in_more_than_one_period",
            "person_share_in_more_than_one_period", "households",
            "households_in_more_than_one_period",
            "household_share_in_more_than_one_period", "record_key_duplicate_rows")},
        "time_columns": [str(entry.get("column")) for entry
                         in measures.get("time_columns") or [] if isinstance(entry, Mapping)],
        "flags": [str(flag.get("text")) for flag in record.get("flags") or []
                  if flag.get("code") not in ("no_person_line",)],
    }


# ---------------------------------------------------------------------------
# S7: the versions and the broad variables (2026-10-01, B2 stage 3)
# ---------------------------------------------------------------------------
#
# Owner, 2026-09-30: "Yes, a full match of the codes set isic_version", "if
# full match for two version, lets say 100% match for isic3 and isic 3.1,
# just use the earlier version", and "yes! industrycag10 can be derived
# deterministically form _isic... it should also use the letters mapped to
# cat10 correctly... Make sure that p and q letters are industrycat10 ==
# 10". The functions below hold names, versions, counts and fixed text only.

# The classification of each detailed variable, and the versions of each
# classification from the earliest to the latest.
# CHANGED (2026-11-12, section 10): the detailed codes of the second job
# use the same classifications.
CLASSIFICATION_OF = {"industrycat_isic": "isic", "occup_isco": "isco",
                     "industrycat_isic_2": "isic", "occup_isco_2": "isco"}
VERSION_ORDER = {
    "isic": schema_catalog.ISIC_VERSIONS,
    "isco": ("isco_1968", "isco_1988", "isco_2008"),
}
# The version variable of each detailed variable (schema_catalog.CODE_DERIVED).
VERSION_OF = {partner: version
              for version, partner in schema_catalog.VERSION_PARTNERS.items()
              if version in schema_catalog.CODE_DERIVED}
# The text of the unresolved occup card for a version with no first-digit
# rule (decision B2-D11).
ISCO_RULE_LIMIT = "the first-digit rule holds for ISCO-88 and ISCO-08 only"
# CHANGED (2026-10-04, build D2b): the words of the source of a version on
# the pair card (VersionChoice.source).
DECLARED_SOURCE = "the declared version"
DOCUMENTED_SOURCE = "the documentation"
CROSSWALK_SOURCE = "the crosswalk table"
FULL_MATCH_WIDTH = 4


@dataclass(frozen=True)
class VersionChoice:
    """The version that code sets, the version that the detailed proposal
    declares, the one-line basis and the flag of a difference (or None).

    CHANGED (2026-10-01, B3, R2): ``documented`` is the version that a
    checked document names, or None. It has a default, so a choice with
    four fields stays valid.

    CHANGED (2026-10-04, build D2b): ``source`` names where the version
    comes from, for the WHAT line of the pair card: "the codes" (a full
    match), "the declared version", "the documentation" or "the crosswalk
    table". It has a default too."""

    version: str | None
    declared: str | None
    basis: str
    flag: str | None
    documented: str | None = None
    source: str = "the codes"


def detailed_codes(proposal: Mapping[str, Any], before: Mapping[str, Sequence[Any]],
                   approved: Sequence[Any]) -> set[str] | str:
    """The distinct 4-digit detailed codes of an approved detailed result, or
    the reason that no full match can be tested.

    The rows are the rows with an approved code (the universe of the result).
    For pad_two_digit the detailed code is the source code padded on the
    left to the width of the proposal, because the output holds only two
    digits. For any other construction it is the output code. Only 4-digit
    numeric codes can give a full match (B2 plan, C1): a section letter
    means another section in each version, and the lists hold 4-digit
    codes. A result of another construction counts only when its domain
    declares 4-digit detail (accepted_detail_digits 4)."""
    construction = proposal.get("construction")
    construction = construction if isinstance(construction, Mapping) else {}
    domain = proposal.get("domain")
    domain = domain if isinstance(domain, Mapping) else {}
    rows = [row for row, value in enumerate(approved)
            if not checker_layer.missing(value)]
    if not rows:
        return "the approved result has no code"
    if constructions.operation_of(construction) == "pad_two_digit":
        width = construction.get("width")
        if width != FULL_MATCH_WIDTH:
            return (f"the codes are padded to {width} digits, and the lists hold "
                    f"{FULL_MATCH_WIDTH}-digit codes")
        source = construction.get("source_id")
        values = before.get(source) if isinstance(source, str) else None
        if values is None:
            return "the source column of the codes is unavailable"
        codes: set[str] = set()
        for row in rows:
            text = constructions.code_text(values[row])
            if text is None or not text.isdigit() or len(text) > FULL_MATCH_WIDTH:
                return "a source code is not a code of 4 digits or fewer"
            codes.add(constructions.classifications.left_pad(text, FULL_MATCH_WIDTH))
        return codes
    if domain.get("representation") == "section_letter":
        return "the codes are section letters, which differ between the versions"
    if domain.get("accepted_detail_digits") != FULL_MATCH_WIDTH:
        # A two-digit or three-digit result matches several versions with
        # other meanings (4500 is construction in isic_3 and motor-vehicle
        # trade in isic_4), so only 4-digit detail is tested (B2-D9).
        return "the codes are not 4-digit detail"
    codes = {str(approved[row]) for row in rows}
    if not all(len(code) == FULL_MATCH_WIDTH and code.isdigit() for code in codes):
        return "not every code has 4 digits"
    return codes


def _found_in(quote: str, texts: Any) -> bool:
    """True when the quote is in one of the texts, after the normalization
    of the checker (checker_layer._normal)."""
    items = list(texts) if isinstance(texts, (list, tuple)) else [texts]
    wanted = checker_layer._normal(quote)
    return any(isinstance(item, str) and item and wanted in checker_layer._normal(item)
               for item in items)


def documented_version(proposal: Mapping[str, Any], documents: Mapping[Any, Any],
                       labels: Mapping[str, Sequence[str]]
                       ) -> tuple[str | None, str | None]:
    """The version that a checked document names, and the words of its
    evidence, or (None, None).

    Added (2026-10-01, B3, R2). Owner: "Yes, the documented version wins!"
    Only the items of ``domain.revision_evidence_refs`` count, in order. A
    questionnaire item counts when its quote is in the text of its page
    (``documents[(reference, page)]``, else ``documents[reference]``; a list
    holds the page text and then the extract texts, as for the checker). A
    profile item counts when its quote is in a label of a column that the
    proposal lists in ``sources`` (``labels`` gives the variable label and
    the effective label of each column). An empty quote and every other
    kind do not count. The first item that counts gives the declared
    target_revision. The runtime checks that the quote is in the text. The
    model links the quote to the version. The words hold names and pages
    only, never the quote."""
    domain = proposal.get("domain")
    if not isinstance(domain, Mapping):
        return None, None
    revision = domain.get("target_revision")
    references = domain.get("revision_evidence_refs")
    if not isinstance(revision, str) or not isinstance(references, list):
        return None, None
    evidence = {item.get("id"): item for item in proposal.get("evidence") or []
                if isinstance(item, Mapping) and isinstance(item.get("id"), str)}
    sources = [item.get("id") for item in proposal.get("sources") or []
               if isinstance(item, Mapping) and isinstance(item.get("id"), str)]
    for reference in references:
        item = evidence.get(reference)
        if item is None:
            continue
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            continue
        if item.get("kind") == "questionnaire":
            page = item.get("page")
            cited = item.get("reference")
            text = documents.get((cited, page), documents.get(cited))
            if text is not None and _found_in(quote, text):
                return revision, f"a checked questionnaire quote, page {page}"
        elif item.get("kind") == "profile":
            for column in sources:
                if _found_in(quote, list(labels.get(column) or [])):
                    return revision, f"a checked column label of {column}"
    return None, None


def version_rule(variable: str, proposal: Mapping[str, Any],
                 before: Mapping[str, Sequence[Any]],
                 approved: Sequence[Any], *, documented: str | None = None,
                 evidence: str | None = None) -> VersionChoice:
    """The version of an approved detailed variable (spec S7).

    A version fully matches when every distinct detailed code is in its
    bundled list. The earliest full match wins (owner: "just use the earlier
    version"). With no full match, or when no full match can be tested, the
    declared target_revision of the proposal stands (decision B2-D9).

    CHANGED (2026-10-01, B3, R2): the documented version wins. Owner: "Yes,
    the documented version wins!" With a ``documented`` version (from
    documented_version, with the words ``evidence``), that version is the
    version. The full-match rule then only gives the words of the basis,
    and a full match of another version gives the flag. With no documented
    version, the rule of B2 stands.

    CHANGED (2026-10-04, build D2b): a crosswalk gives the codes of the
    target version of its table, so that version is the version. The
    full-match rule does not run: the ISIC Rev. 4 codes of a NACE table are
    often in the earlier lists too, and the earliest full match would be
    wrong. Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all
    important"."""
    kind = CLASSIFICATION_OF[variable]
    domain = proposal.get("domain")
    declared = domain.get("target_revision") if isinstance(domain, Mapping) else None
    declared = declared if isinstance(declared, str) else None
    stated = declared or "no version"
    table = crosswalk_table(proposal)
    if table is not None:
        flag = None if table.target == declared else (
            f"the crosswalk table {table.name} gives {table.target}, and the "
            f"{variable} proposal declares {stated}")
        return VersionChoice(table.target, declared,
                             f"the crosswalk table {table.name} gives {table.target} codes",
                             flag, source=CROSSWALK_SOURCE)
    codes = detailed_codes(proposal, before, approved)
    if documented is not None:
        return _documented_choice(kind, declared, documented, evidence, codes)
    if isinstance(codes, str):
        return VersionChoice(declared, declared, f"{codes}: the declared {stated}", None,
                             source=DECLARED_SOURCE)
    lists = constructions.classifications.code_lists(kind)
    matches = [version for version in VERSION_ORDER[kind]
               if codes <= lists.get(version, frozenset())]
    count = f"{len(codes)} distinct {'code' if len(codes) == 1 else 'codes'}"
    # CHANGED (2026-10-01, B3 short fixes, F5): "the 1 distinct code fully
    # match" became "fully matches". Owner: "On the short-fix: yes do them".
    verb = "fully matches" if len(codes) == 1 else "fully match"
    if not matches:
        return VersionChoice(declared, declared,
                             f"no version fully matches the {count}: the declared {stated}",
                             None, source=DECLARED_SOURCE)
    chosen = matches[0]
    if len(matches) == 1:
        basis = f"the {count} {verb} {chosen}"
    else:
        listed = ", ".join(matches[:-1]) + " and " + matches[-1]
        basis = f"the {count} {verb} {listed}: the earlier version"
    flag = None if chosen == declared else (
        f"the version rule gives {chosen}, and the {variable} proposal declares {stated}")
    return VersionChoice(chosen, declared, basis, flag)


def crosswalk_table(proposal: Mapping[str, Any]) -> Any:
    """The bundled table of a crosswalk proposal
    (schema_catalog.CROSSWALK_TABLES), or None for another construction.
    Added (2026-10-04, build D2b)."""
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    if constructions.operation_of(construction) != "crosswalk":
        return None
    name = construction.get("table")
    return schema_catalog.CROSSWALK_TABLES.get(name) if isinstance(name, str) else None


def version_source(choice: VersionChoice, proposal: Mapping[str, Any]) -> str:
    """The words of the source of a version that code set, for the WHAT line
    of the pair card: "the crosswalk table", "the documentation", "the
    declared version" or "the codes". Added (2026-10-04, build D2b)."""
    if crosswalk_table(proposal) is not None:
        return CROSSWALK_SOURCE
    return choice.source


def _listed(versions: Sequence[str]) -> str:
    return versions[0] if len(versions) == 1 else \
        ", ".join(versions[:-1]) + " and " + versions[-1]


def _documented_choice(kind: str, declared: str | None, documented: str,
                       evidence: str | None, codes: set[str] | str) -> VersionChoice:
    """The choice of version_rule when a checked document names the version
    (B3, R2). The basis names the documentation and then the result of the
    codes. A full match of another version gives the flag, also when the
    documented version fully matches too."""
    named = f"the documentation names {documented}"
    if evidence:
        named += f" ({evidence})"
    if isinstance(codes, str):
        return VersionChoice(documented, declared, f"{named}; {codes}", None, documented,
                             source=DOCUMENTED_SOURCE)
    lists = constructions.classifications.code_lists(kind)
    matches = [version for version in VERSION_ORDER[kind]
               if codes <= lists.get(version, frozenset())]
    count = f"{len(codes)} distinct {'code' if len(codes) == 1 else 'codes'}"
    verb = "fully matches" if len(codes) == 1 else "fully match"
    if documented in matches:
        basis = f"{named}, and the {count} {verb} it"
    elif not matches:
        basis = f"{named}; no version fully matches the {count}"
    else:
        negative = "does not fully match" if len(codes) == 1 else "do not fully match"
        basis = f"{named}; the {count} {negative} it"
    others = [version for version in matches if version != documented]
    flag = (f"the {count} {verb} {_listed(others)}, and the documentation names "
            f"{documented}: the documented version stands") if others else None
    return VersionChoice(documented, declared, basis, flag, documented,
                         source=DOCUMENTED_SOURCE)


def version_proposal(payload: Any, variable: str, choice: VersionChoice, *,
                     section: str, columns: Sequence[str] | set[str]
                     ) -> dict[str, Any] | None:
    """The fixed-value proposal of isic_version or isco_version, or None when
    code must build nothing (no version, or decision B2-D24)."""
    if variable not in schema_catalog.CODE_DERIVED or choice.version is None:
        return None
    proposal = proposal_frame(payload, variable, section=section)
    proposal["evidence"] = [code_evidence("gld_rule", f"contract_{variable}.json")]
    proposal["construction"] = {
        "strategy": "fixed_value_or_metadata", "value": choice.version,
        "context_basis": choice.basis, "evidence_refs": ["e1"],
        # CHANGED (2026-10-01, B3, R2): the documented version comes first.
        "explanation": ("Code sets the version: the version that a checked "
                        "document names, else the earliest full match of the "
                        "codes of the approved detailed variable, else the "
                        "declared version."),
    }
    return keep_assembled(proposal, columns)


def _walk_names(node: Any, found: dict[str, set[str]]) -> None:
    """Collect the source ids, question ids and GLD variables of a condition."""
    if isinstance(node, list):
        for child in node:
            _walk_names(child, found)
    elif isinstance(node, Mapping):
        for key, value in node.items():
            if key in ("source_id", "question_id", "gld_variable") \
                    and isinstance(value, str):
                found[key].add(value)
            _walk_names(value, found)


def scope_of(proposal: Mapping[str, Any]) -> dict[str, Any]:
    """The scope of a detailed proposal with every part that it needs: the
    sources, the questions (with the questions that their skip rules name),
    their bindings and evidence, and the declared dependencies with their
    pins (B2 plan, C8). The derived proposal then has the universe line of
    the detailed card."""
    scope = copy.deepcopy(dict(proposal.get("scope") or {}))
    found: dict[str, set[str]] = {"source_id": set(), "question_id": set(),
                                  "gld_variable": set()}
    _walk_names(scope.get("applies_if"), found)
    questions = {item.get("id"): item for item in proposal.get("questions") or []
                 if isinstance(item, Mapping)}
    pending = list(found["question_id"])
    while pending:
        question = questions.get(pending.pop())
        if question is None:
            continue
        inner: dict[str, set[str]] = {"source_id": set(), "question_id": set(),
                                      "gld_variable": set()}
        _walk_names(question.get("applies_if"), inner)
        for name in inner["question_id"] - found["question_id"]:
            found["question_id"].add(name)
            pending.append(name)
    bindings = [copy.deepcopy(item) for item in proposal.get("bindings") or []
                if isinstance(item, Mapping)
                and item.get("question_id") in found["question_id"]]
    for binding in bindings:
        found["source_id"].update(str(name) for name in binding.get("source_ids") or [])
    kept_questions = [copy.deepcopy(item) for item in proposal.get("questions") or []
                      if isinstance(item, Mapping)
                      and item.get("id") in found["question_id"]]
    refs = {ref for item in kept_questions for ref in item.get("evidence_refs") or []}
    dependencies = [name for name in proposal.get("dependencies") or []
                    if name in found["gld_variable"]]
    pins = proposal.get("dependency_revisions") or {}
    return {
        "scope": scope,
        "sources": [copy.deepcopy(item) for item in proposal.get("sources") or []
                    if isinstance(item, Mapping) and item.get("id") in found["source_id"]],
        "questions": kept_questions,
        "bindings": bindings,
        "evidence": [copy.deepcopy(item) for item in proposal.get("evidence") or []
                     if isinstance(item, Mapping) and item.get("id") in refs],
        "dependencies": dependencies,
        "dependency_revisions": {name: pins[name] for name in dependencies
                                 if name in pins},
    }


@dataclass(frozen=True)
class BroadMap:
    """The broad column of the model's recode, its declared missing codes and
    its rows (source codes and the GLD group)."""

    source: str
    missing_codes: tuple
    mapping: tuple


def broad_map(model: Mapping[str, Any] | None,
              detail: Mapping[str, Any]) -> BroadMap | None:
    """The map of the model's broad proposal, when it is a recode of a column
    other than the detailed source (B2 plan, section 4.2), or None."""
    if not isinstance(model, Mapping) or model.get("status") == "unresolved":
        return None
    construction = model.get("construction")
    if not isinstance(construction, Mapping) \
            or construction.get("strategy") != "recode_or_standardize" \
            or constructions.operation_of(construction) is not None:
        return None
    source = construction.get("source_id")
    detail_construction = detail.get("construction")
    detail_source = detail_construction.get("source_id") \
        if isinstance(detail_construction, Mapping) else None
    if not isinstance(source, str) or not source or source == detail_source:
        return None
    rows = tuple({"source_codes": list(item.get("source_codes") or []),
                  "target": item.get("target")}
                 for item in construction.get("mapping") or []
                 if isinstance(item, Mapping))
    if not rows:
        return None
    declared = next((item for item in model.get("sources") or []
                     if isinstance(item, Mapping) and item.get("id") == source), {})
    return BroadMap(source, tuple(declared.get("missing_codes") or []), rows)


def model_map(model: Mapping[str, Any], source: str) -> list[dict[str, Any]] | None:
    """The map rows of the model's recode of ``source``, for the checker
    context key comparison_maps, or None when the model proposal is no
    recode of that column."""
    construction = model.get("construction") if isinstance(model, Mapping) else None
    if not isinstance(construction, Mapping) \
            or construction.get("strategy") != "recode_or_standardize" \
            or construction.get("source_id") != source:
        return None
    rows = [{"source_codes": list(item.get("source_codes") or []),
             "target": item.get("target")}
            for item in construction.get("mapping") or [] if isinstance(item, Mapping)]
    return rows or None


def derived_proposal(payload: Any, variable: str, detail: Mapping[str, Any],
                     version: str, *, section: str,
                     columns: Sequence[str] | set[str],
                     broad: BroadMap | None = None) -> dict[str, Any] | None:
    """The code-built proposal of industrycat10 or occup (spec S7).

    The operation reads the approved detailed variable (detail_variable,
    decision B2-D29) with the approved version. The proposal takes the
    scope of the detailed proposal (B2 plan, C8). With a broad map of the
    model, the broad column is a provided classification, and the checker
    compares the result with it (the model's map). None when code must build
    nothing (decision B2-D24)."""
    # CHANGED (2026-11-12, section 10): industrycat10_2 and occup_2 take the
    # operation of their primary counterpart.
    operation = {"industrycat10": "isic_broad_group",
                 "occup": "isco_major_group"}.get(schema_catalog.primary_of(variable))
    if operation is None:
        raise CodeBuiltError(f"Code derives no {variable}.")
    proposal = proposal_frame(payload, variable, section=section)
    row_unit = proposal["scope"]["row_unit"]
    parts = scope_of(detail)
    proposal.update(scope=parts["scope"], questions=parts["questions"],
                    bindings=parts["bindings"], dependencies=parts["dependencies"],
                    dependency_revisions=parts["dependency_revisions"])
    proposal["scope"]["row_unit"] = row_unit
    evidence = parts["evidence"]
    taken = {item.get("id") for item in evidence}
    rule = next(f"c{index}" for index in range(1, len(taken) + 2)
                if f"c{index}" not in taken)
    item = code_evidence("gld_rule", f"contract_{variable}.json")
    item["id"] = rule
    proposal["evidence"] = [item, *evidence]
    proposal["sources"] = parts["sources"]
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": operation,
        "detail_variable": schema_catalog.CODE_INPUTS[variable], "version": version,
        "evidence_refs": [rule],
        "explanation": ("Code derives the broad group from the approved detailed "
                        "code with the GLD map of the approved version."),
    }
    if broad is not None and broad.source not in {
            item.get("id") for item in proposal["sources"]}:
        proposal["sources"].append({"id": broad.source,
                                    "kind": "provided_classification",
                                    "missing_codes": list(broad.missing_codes)})
    if broad is not None:
        proposal["preserve_and_compare"] = {
            "provided_source_ids": [broad.source], "preserved_names": [],
            "comparison": "requested",
            "reason": (f"Compare the derived {variable} with the model's map of "
                       f"{broad.source}."),
        }
    return keep_assembled(proposal, columns)


def derived_basis(variable: str, version: str) -> str:
    """The one-line basis of a derived attempt."""
    detail = schema_catalog.CODE_INPUTS[variable]
    return (f"{variable} from the approved {detail} with the GLD map of "
            f"{version}")


# ---------------------------------------------------------------------------
# hsize, a count per household (2026-10-04, build D2a)
# ---------------------------------------------------------------------------

COUNT_BASIS = "counted by code from the approved hhid, with no model call"


def count_proposal(payload: Any, variable: str, *, section: str,
                   columns: Sequence[str] | set[str]) -> dict[str, Any] | None:
    """The code-built proposal of hsize: the operation household_count on
    the approved hhid (schema_catalog.CODE_COUNTED).

    Added (2026-10-04, build D2a). Owner, 2026-10-04: "1 2 6 7" (build D,
    item 2: "hsize: a count per household"). The proposal reads the approved
    hhid as an approved column (schema_catalog.NEEDS), so it declares no
    dependency. Its scope is everyone. None when code must build nothing
    (decision B2-D24: hsize_src is also an assembled column)."""
    key = schema_catalog.CODE_COUNTED.get(variable)
    if key is None:
        raise CodeBuiltError(f"Code counts no {variable}.")
    proposal = proposal_frame(payload, variable, section=section)
    proposal["evidence"] = [code_evidence("gld_rule", f"contract_{variable}.json")]
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "household_count",
        "key_variable": key, "evidence_refs": ["e1"],
        "explanation": ("Code counts the person records with the same approved "
                        f"{key}. Every person record counts."),
    }
    return keep_assembled(proposal, columns)


# ---------------------------------------------------------------------------
# the minimum ages from the data (2026-10-05)
# ---------------------------------------------------------------------------

# The id of the evidence item of the data, which the construction cites.
DATA_MINIMUM_EVIDENCE = "e-data-minimum"


def data_minimum_basis(column: str, question: str | None, reason: str,
                       origin: str | None = None) -> str:
    """The one-line basis of a minimum age from the data, for example "no
    document states a minimum age, so code took the youngest approved age
    with an answer to q_work". Names only, never a value.

    CHANGED (2026-10-08, the data-minimum candidates): ``origin`` names the
    place of a column that code picked, for example "..., a column from the
    school proposal"."""
    named = f"{column} ({question})" if question else column
    place = f", a column from {origin}" if origin else ""
    return (f"{reason}, so code took the youngest approved age with an answer "
            f"to {named}{place}")


def data_minimum_proposal(payload: Any, variable: str, model: Mapping[str, Any],
                          *, section: str, columns: Sequence[str] | set[str],
                          candidate: Mapping[str, Any] | None = None
                          ) -> dict[str, Any] | None:
    """The code-built proposal of minlaborage or ed_mod_age from the data:
    the operation data_minimum on the column that the model proposal names.

    Added (2026-10-05, the minimum ages from the data). Owner, 2026-10-05:
    "if its not in the quesitonnaire in one go, we just look at the minimum
    value where the education or labor questona are non missing", and the
    choice "Use the data minimum". ``model`` is the unresolved proposal of
    the agent whose documents state no minimum age. The agent names the
    column (the first source of kind raw_answer); code computes the value.
    The proposal keeps the dependencies, the sources, the questions, the
    bindings, the evidence and the limitations of the model proposal, so the
    card names the question and the reason, and a question filter that
    names a GLD variable stays valid. Its scope is everyone, because the
    minimum age is the same on every row. It reads the approved age as an
    approved column (schema_catalog.OPERATION_INPUTS), so it needs no
    dependency on age. None when code must build nothing (decision B2-D24:
    <name>_src is also an assembled column).

    CHANGED (2026-10-08, the data-minimum candidates): when the model names
    no column, ``candidate`` (proposal_executor.data_minimum_candidates)
    gives it: the column goes first in sources, of the kind raw_answer, with
    the missing codes of its place, and the explanation names the place. A
    model that names its own column keeps its column. Owner, 2026-10-08:
    "it will check the minimum age, it should just present that"."""
    operation = schema_catalog.OPERATIONS["data_minimum"]
    if variable not in operation.variables or model.get("variable") != variable:
        raise CodeBuiltError(f"Code takes no {variable} from the data.")
    source = proposal_executor.data_minimum_source(model)
    picked = source is None and isinstance(candidate, Mapping) \
        and isinstance(candidate.get("column"), str) and bool(candidate["column"])
    if source is None and not picked:
        raise CodeBuiltError(f"The {variable} proposal names no column of the question.")
    column = str(candidate["column"]) if picked else str(source["id"])
    proposal = proposal_frame(payload, variable, section=section)
    for name in ("dependencies", "sources", "questions", "bindings", "evidence",
                 "limitations"):
        held = model.get(name)
        proposal[name] = copy.deepcopy(list(held)) if isinstance(held, list) else []
    place = ""
    if picked:
        proposal["sources"] = [
            {"id": column, "kind": "raw_answer",
             "missing_codes": copy.deepcopy(list(candidate.get("missing_codes") or []))},
            *(item for item in proposal["sources"]
              if not (isinstance(item, Mapping) and item.get("id") == column))]
        place = f" (a column from {candidate.get('origin')})" \
            if candidate.get("origin") else ""
    held = model.get("dependency_revisions")
    proposal["dependency_revisions"] = copy.deepcopy(dict(held)) \
        if isinstance(held, Mapping) else {}
    taken = {item.get("id") for item in proposal["evidence"] if isinstance(item, Mapping)}
    if DATA_MINIMUM_EVIDENCE in taken:
        raise CodeBuiltError(f"The {variable} proposal already has the evidence id "
                             f"{DATA_MINIMUM_EVIDENCE}.")
    proposal["evidence"].append({"id": DATA_MINIMUM_EVIDENCE, "kind": "profile",
                                 "reference": column, "page": None, "quote": None})
    proposal["construction"] = {
        "strategy": operation.strategy, "operation": operation.name,
        "source_id": column, "age_variable": schema_catalog.DATA_MINIMUM_AGE,
        "evidence_refs": [DATA_MINIMUM_EVIDENCE],
        "explanation": ("Code gives every row the youngest approved age with an "
                        f"answer to {column}{place}, because no document states "
                        "the minimum age."),
    }
    return keep_assembled(proposal, columns)


# ---------------------------------------------------------------------------
# The weight rule (2026-10-01, B4b item 16)
# ---------------------------------------------------------------------------

# A sum is close to a population when it differs by at most this share of
# the population. Owner, 2026-10-01: "within 10% is close".
WEIGHT_CLOSE = 0.10
# The two WDI populations of the rule, by name (decision B4b-D5).
TOTAL_POPULATION = "total"
POPULATION_15_PLUS = "aged 15 and over"
# The most period ratios that the facts list, as the card lists the sums
# (specialized_checks.WEIGHT_PERIOD_LIMIT).
WEIGHT_PERIOD_LIMIT = 12
# The verdicts of the rule.
WEIGHT_VERDICTS = ("annual", "period", "other", "no_population")


def _close(value: float, population: float) -> bool:
    """True when value is within WEIGHT_CLOSE of the population.

    The test uses the difference, not the ratio: in floating point 1100 /
    1000 - 1 is 0.10000000000000009, so the ratio form fails the 10% edge
    (CHECKER K4)."""
    return abs(value - population) <= WEIGHT_CLOSE * population


def weight_rule(values: Sequence[Any], period_values: Sequence[Any] | None,
                populations: Mapping[str, Any], *,
                period_name: str | None = None) -> dict[str, Any]:
    """The verdict of the weight rule for one source weight column.

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "compare the sums
    with the population of the weight's universe; within 10% is close; an
    annual source weight gives weight = source and no weight_q; a period
    weight gives weight_q = source and weight = source / k; any other result
    shows the ratios, and the agent reasons."

    W is the sum of the numeric values. k is the number of distinct
    nonblank values of the period column in the whole file (1 with no
    period column). A period value is blank when checker_layer.missing says
    so (None, NaN or a text of spaces), as specialized_checks._period_sums
    reads it (CHECKER K3). S_i is the sum of the numeric values of period
    i. For each population P above 0, "annual" holds when W is close to P,
    and "period" holds when k >= 2 and every S_i is close to P.

    The verdict is "annual" when only annual holds, "period" when only
    period holds, "other" when both kinds hold or when nothing holds, and
    "no_population" with no population. The population of the verdict is
    the one with the smaller deviation. The result holds sums and ratios
    only, never a row value. ``period_name`` is the name of the period
    column."""
    numbers = [float(value) for value in values if checker_layer.numeric(value)]
    whole = sum(numbers)
    sums: dict[Any, float] = {}
    if period_values is not None:
        for code, value in zip(period_values, values):
            if checker_layer.missing(code):
                continue
            sums.setdefault(code, 0.0)
            if checker_layer.numeric(value):
                sums[code] += float(value)
    ordered = sorted(sums, key=lambda code: (str(type(code)), code))
    period_sums = [sums[code] for code in ordered]
    k = len(period_sums) if period_values is not None and period_sums else 1
    known = {name: float(value) for name, value in populations.items()
             if checker_layer.numeric(value) and value > 0}
    annual = [name for name, population in known.items()
              if _close(whole, population)]
    period = [name for name, population in known.items()
              if k >= 2 and all(_close(total, population) for total in period_sums)]
    if not known:
        verdict, chosen = "no_population", None
    elif annual and not period:
        verdict = "annual"
        chosen = min(annual, key=lambda name: abs(whole / known[name] - 1))
    elif period and not annual:
        verdict = "period"
        chosen = min(period, key=lambda name: max(abs(total / known[name] - 1)
                                                  for total in period_sums))
    else:
        verdict, chosen = "other", None
    return {
        "verdict": verdict,
        "population": chosen,
        "close": WEIGHT_CLOSE,
        "periods": k,
        "period": period_name if period_values is not None else None,
        "ratio_whole": {name: round(whole / population, 4)
                        for name, population in known.items()},
        "ratio_periods": ({name: [round(total / population, 4)
                                  for total in period_sums[:WEIGHT_PERIOD_LIMIT]]
                           for name, population in known.items()}
                          if k >= 2 else {}),
    }


def weight_populations(survey: Path) -> dict[str, float | None]:
    """The two WDI populations of benchmarks.json, by name, or None for each
    one that the file does not hold. Reading the file never touches the
    network.

    Added (2026-10-01, B4b item 16). CHANGED (2026-10-03, ilopop): a
    population that WDI did not give comes from ILOSTAT (UN estimates) when
    the fetch found it there (benchmarks.population and population_15_plus).
    The code here does not change."""
    found: dict[str, float | None] = {TOTAL_POPULATION: None,
                                      POPULATION_15_PLUS: None}
    try:
        bench = proposal_review._benchmarks_module()
        cache = bench.read_cache(bench.cache_path(survey))
    except (ImportError, OSError, ValueError):
        return found
    if cache is None:
        return found
    found[TOTAL_POPULATION] = bench.population(cache)
    found[POPULATION_15_PLUS] = bench.population_15_plus(cache)
    return found


def weight_facts(survey: Path, shared: Mapping[str, Any],
                 before: Mapping[str, Sequence[Any]],
                 source: Any) -> dict[str, Any] | None:
    """The weight rule of one assembled column, with its name as
    ``source``, or None when the source is not a numeric column of
    ``before``.

    Added (2026-10-01, B4b item 16). The period column is the one period
    part of the B2 key plan (as section_run._b2_context reads it); an
    unclear key plan gives no period. The populations come from
    benchmarks.json (weight_populations)."""
    if not isinstance(source, str) or source not in before:
        return None
    types = run_common._column_types(shared)
    if types.get(source) != "numeric":
        return None
    # CHANGED (2026-10-27, check audit): the period part of the plan of hhid
    # alone counts too, when only the person-line part is not clear.
    # CHANGED (2026-11-04, rotation panel): survey_key_plan reads the
    # person's choice too, so every reader of the plan reads the same parts.
    plan = survey_key_plan(survey, before, types)
    period = None
    if isinstance(plan, KeyPlan) and len(plan.period_keys) == 1 \
            and plan.period_keys[0] in before:
        period = plan.period_keys[0]
    facts = weight_rule(before[source],
                        before[period] if period is not None else None,
                        weight_populations(survey), period_name=period)
    return {"source": source, **facts}

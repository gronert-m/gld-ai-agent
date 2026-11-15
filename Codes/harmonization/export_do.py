"""Build a reviewable GLD do-file from the current saved approvals.

Export reads existing artifacts only. It neither requests proposals nor publishes
into Programs; Stata verification and publication belong to export_verify.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Mapping
from uuid import uuid4

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent / "assembly", HERE.parent / "readiness"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import approved_columns
import approved_values
import assembly
import code_built
import code_cards
import constructions
import payload_builder
import preamble as preamble_record
import proposal_executor
import proposal_review
import proposal_runtime
import questionnaire_extract
import rotation_panel
import run_common
import schema_catalog
import survey_paths
import template_adapter
import template_locals

ASSEMBLY_END = "* GLD_EXPORT_ASSEMBLY_END"
FINAL_KEEP_MARKER = "* GLD_EXPORT_FINAL_KEEP"
FINAL_SAVE_MARKER = "* GLD_EXPORT_FINAL_SAVE"
OUTPUT_SETUP_BEGIN = "* GLD_EXPORT_OUTPUT_SETUP_BEGIN"
OUTPUT_SETUP_END = "* GLD_EXPORT_OUTPUT_SETUP_END"

# Added (2026-10-28, readable export): the form of each approved block in the
# do-file. Owner, 2026-10-28: "at the end, when we have the codes ready, we
# would convert them all to a readable code. So rather than the kind of like
# the hardcore coding you did for each variable card, we would convert those
# codes into like a readable format." The export renders each approved block
# again from its approved proposal. FORM_PLAIN: the do-file uses the new
# block. FORM_SAVED: the do-file uses the saved block of the approval, with
# one of the reasons below. The saved approval never changes.
FORM_PLAIN = "plain"
FORM_SAVED = "saved"
# Added (2026-11-14, plain do-file): the plain helper form. The block has
# the compiled lines with plain helper names (template_adapter.
# plain_helper_lines), after one comment with the reason.
FORM_HELPER = "plain helper"
HELPER_FLAG = ("{variable}: {reason}, so the do-file writes the block in the plain "
               "helper form.")
# Added (2026-11-14, plain do-file): one rename step after the assembly
# gives each raw column with a GLD name the name __<name>_raw_<k>. So no
# block copies, holds or restores a raw column. Owner, 2026-11-13: the
# rename formula of the mockup.
RENAME_COMMENT = "* Rename the raw columns that have a GLD name"
RENAMED_LINE = "Renamed {count} with a GLD name: {names}."
SAME_REASON = "the saved block is the new form already"
COMPILED_REASON = "the new block keeps the tempvars"
AUTOMATIC_REASON = "an automatic block of code"
RENDER_REASON = "the new render failed: {reason}"
STATA_REASON = "Stata did not pass the plain form"
RENDER_FLAG = ("{variable}: the new render failed ({reason}), so the do-file keeps "
               "the saved block.")
NOTES_FLAG = ("{variable}: the new block lacks {count} of the saved block, so the "
              "do-file adds {them} after the open tag.")
# The flag of report.md for a variable that keeps its saved block because the
# caller asked (export_run, after a Stata check that did not pass).
KEPT_FLAG = "{variable}: {reason}, so the do-file keeps the saved block."
FORM_HEAD = "Plain form"
# CHANGED (2026-11-14, plain do-file): the line counts the three forms.
FORM_LINE = ("The do-file writes {plain} of the approved blocks in the plain form and "
             "{helper} in the plain helper form. {saved} the saved block. "
             "export.json gives the reason for each one.")
# A note line of a saved block that named the person. The owner removed it
# on 2026-10-27: "Not say or log that it was done by me." The export drops
# it with no flag.
REVIEWER_WORDS = "Coded by the reviewer"
# Added (2026-10-28, readable export): comments of the export in the voice
# of a GLD harmonizer. Owner, 2026-10-28: "Avoid ai sounding comments or
# prose."
AGE_PENDING = "* Education-age correction waits for the approved age and ed_mod_age"
# Added (2026-11-12, no source copies): the do-file makes no copy of a source
# column under a new name. An approved proposal can ask for one
# (preserve_and_compare.preserved_names), and before, its block held
# "clonevar <name> = <source>" and the final keep line kept the name. Two
# approved blocks with one name stopped the export: "Preserved source aliases
# collide across approved blocks: industry_major_source". Owner, 2026-11-12:
# "the final step should only just be consolidating all the code that's
# produced in every variable card. It's that simple." The approvals and their
# saved blocks do not change. export.json names the copies of each block
# with COPIES_REASON, and report.md has COPIES_LINE.
COPIES_REASON = "the final file holds only the GLD variables"
COPIES_LINE = ("The final file holds only the GLD variables. The export left out "
               "{count} of source columns: {names}.")


class ExportError(RuntimeError):
    """The saved survey cannot safely produce an export candidate."""


@dataclass(frozen=True)
class ExportRecord:
    """One approved block of the do-file.

    ``block`` is the saved block of the approval (rendered-block.do). Added
    (2026-10-28, readable export): ``form`` is the form that the do-file
    uses, FORM_PLAIN or FORM_SAVED, with ``form_reason`` for FORM_SAVED.
    ``plain_block`` is the block of the new render for FORM_PLAIN, with the
    notes of the saved block that it lacked. ``render`` holds the inputs of
    the render that the approval used (_current_record)."""
    variable: str
    attempt: Path
    payload: Any
    section: str
    proposal: dict | None
    identity: dict
    block: str
    result_revision: str
    inputs: tuple[str, ...] = ()
    form: str = "saved"
    form_reason: str = ""
    plain_block: str = ""
    render: Mapping[str, Any] | None = None
    # Added (2026-11-12, no source copies): the copies of source columns
    # (name, source column) whose line the do-file leaves out of this block
    # (_without_copies).
    left_out: tuple[tuple[str, str], ...] = ()
    # Added (2026-11-14, plain do-file): the renames of the raw columns that
    # the proposal of this block reads (_used_renames).
    renames: Mapping[str, str] = field(default_factory=dict)

    def do_file_block(self) -> str:
        """The block text that the do-file uses (Added 2026-10-28, readable
        export).

        CHANGED (2026-11-12, no source copies): the text has no line of
        ``left_out``. ``block`` and ``plain_block`` keep their bytes."""
        new = self.form in (FORM_PLAIN, FORM_HELPER)
        text = self.plain_block if new else self.block
        for name, source in self.left_out:
            # CHANGED (2026-11-14, plain do-file): a new block reads the
            # renamed source.
            source = self.renames.get(source, source) if new else source
            text = _copy_line(name, source).sub("", text)
        return text


@dataclass(frozen=True)
class ExportResult:
    path: Path
    report_path: Path
    manifest_path: Path
    included: tuple[str, ...]
    pending: Mapping[str, str]
    status: str
    survey: Path
    dataset_path: Path
    # CHANGED (2026-10-27, check audit): None when the folder names give no
    # standard GLD file name (name_flag), because that draft never goes to
    # Programs.
    programs_path: Path | None
    records: tuple[ExportRecord, ...] = ()
    columns: tuple[str, ...] = ()
    aliases: Mapping[str, str] = field(default_factory=dict)
    row_key: tuple[str, ...] = ()
    plan: Mapping[str, Any] = field(default_factory=dict)
    control_paths: tuple[Path, ...] = ()
    output_dirs: tuple[Path, ...] = ()
    # Added (2026-10-27, do-file notes): the variables whose notes file holds
    # other notes than their decision keeps. The do-file has the notes of the
    # decision, and report.md flags each one.
    notes_changed: tuple[str, ...] = ()
    # Added (2026-10-27, check audit): each stale approval of the do-file
    # with the inputs whose result changed after it. report.md lists them.
    stale: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # Added (2026-10-27, check audit): the flag of a draft whose folder names
    # give no standard GLD file name, or "" for the standard name. A draft
    # with a flag stays in Work, and publication refuses it.
    name_flag: str = ""
    # Added (2026-10-28, readable export): the flag lines of the plain form,
    # for the screen and report.md: a render that failed, and the notes of a
    # saved block that the new block lacked.
    form_flags: tuple[str, ...] = ()
    # Added (2026-10-28, readable export): the helper columns of the export.
    # A repair may not name them. CHANGED (2026-11-14, plain do-file): the
    # export has no helper of its own, so the tuple is empty.
    helpers: tuple[str, ...] = ()
    # Added (2026-11-12, no source copies): the copies of source columns
    # that the approved blocks asked for and the final file does not hold:
    # (variable, name, source column). ``aliases`` is empty from this date,
    # so the Stata check expects no such column.
    copies: tuple[tuple[str, str, str], ...] = ()
    # Added (2026-11-14, plain do-file): the rename step (raw column, new
    # name), for the screen.
    renamed: tuple[tuple[str, str], ...] = ()
    # Added (2026-11-12, saved approved values): the variables whose result
    # came from the saved values, the variables that were computed again,
    # and the dim line of each values file that code could not write. They
    # are for the screen only. export.json and report.md do not have them.
    values_used: tuple[str, ...] = ()
    values_computed: tuple[str, ...] = ()
    values_notes: tuple[str, ...] = ()


def _read(path: Path) -> dict:
    return run_common._read_json(path, path.name)


def _payload(survey: Path, variable: str, current: dict, inputs: Any):
    """Load this attempt's payload, which may differ from another agent's."""
    revision = current.get("payload_revision")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ExportError("The current pointer has no valid payload revision.")
    root = run_common._harmonization_root(survey) / "payloads" / revision
    run_common._reject_link_components(root, run_common._harmonization_root(survey))
    shared = _read(root / payload_builder.SHARED_NAME)
    if shared.get("input_revision") != inputs.input_revision:
        raise ExportError("The approved attempt belongs to an earlier assembly.")
    payload = payload_builder._build_result(
        root, revision, shared, dataset_path=inputs.dataset,
        dataset_stat=inputs.dataset_stat)
    shared, tasks = payload_builder.load_verified_payload_records(payload, [variable])
    task = tasks[variable]
    if shared.get("survey", {}).get("id") != survey.name \
            or task.get("survey_id") != survey.name \
            or task.get("section") != shared.get("section"):
        raise ExportError("The saved payload belongs to another survey or section.")
    return payload, shared, task


def _current_record(survey: Path, variable: str, inputs: Any):
    root = run_common._harmonization_root(survey)
    pointer = root / "variables" / variable / "current.json"
    run_common._reject_link_components(pointer, root)
    if not pointer.is_file():
        return None, "no current approval"
    current = _read(pointer)
    payload, shared, task = _payload(survey, variable, current, inputs)
    attempt = run_common._current_attempt(survey, payload, variable=variable)
    if attempt is None:
        return None, "no current approval"
    state = proposal_review.inspect_attempt(attempt)
    if state.decision == "skip":
        return None, "skipped"
    # CHANGED (2026-10-26, set to missing): a variable that the person set to
    # missing gets the missing placeholder of a variable with no approval,
    # with the reason of the decision. Owner, 2026-10-26: "a s k c and m for
    # missing".
    if state.decision == "missing" and state.next_action == "complete":
        return None, proposal_review.MISSING_REASON
    identity = approved_columns.approval_identity(attempt)
    if identity is None:
        return None, "current attempt is not approved"
    if identity.get("approval_scope") != "complete":
        return None, "approval is incomplete"
    if identity.get("survey_id") != survey.name \
            or identity.get("input_revision") != inputs.input_revision \
            or identity.get("shared_payload_sha256") != run_common._sha256(payload.shared_path):
        raise ExportError("The approval does not match its saved input context.")
    proposal = _read(attempt / "proposal.json")
    validation = run_common._validation_inputs(payload, proposal, shared, task,
                                                variable=variable,
                                                **run_common._batch_dependency_context(
                                                    shared))
    proposal_runtime.validate_submission({"variable": variable, "proposal": proposal},
                                         **validation)
    result = _read(attempt / proposal_review.RESULT_RECORD)
    if result.get("render_note"):
        return None, "approved proposal has no executable Stata block"
    block = proposal_review._verify_pointer(
        attempt, result.get("rendered_block"), proposal_review.RENDERED_BLOCK)
    text = block.read_text(encoding="utf-8")
    if f"*<_{variable}_>" not in text or f"*</_{variable}_>" not in text:
        raise ExportError("The saved block has no matching template tags.")
    # CHANGED (2026-10-28, readable export): the record keeps the inputs of
    # the render, the same that the approval used (section_run._runtime_inputs
    # and _lstatus_runtime_inputs), so the export can render the block again.
    # Owner, 2026-10-28: "we would convert those codes into like
    # a readable format".
    render = {key: validation[key] for key in (
        "available_columns", "expected_survey_id", "expected_input_revision",
        "expected_shared_payload_sha256", "proposal_schema")}
    render["column_types"] = run_common._column_types(shared)
    # CHANGED (2026-11-04, rotation panel): the blocks of pid, hsize and
    # relationharm get the time parts of a rotation panel in
    # render["household_period"]. _export sets them after it reads the
    # assembled columns (_with_period).
    return ExportRecord(variable, attempt, payload, shared["section"], proposal,
                        identity, text, identity["result_revision"],
                        render=render), shared


def _blank_record(survey: Path, variable: str, inputs: Any) -> ExportRecord | None:
    """The record of a variable that the person set to missing, or None for
    another variable (Added 2026-10-26, set to missing).

    The record is never a block of the do-file: the variable keeps its
    missing placeholder. It gives the all-missing column and its identity,
    so an approval that read the variable replays with it, and the automatic
    record of a child finds its folder. It holds no value of a person."""
    root = run_common._harmonization_root(survey)
    pointer = root / "variables" / variable / "current.json"
    run_common._reject_link_components(pointer, root)
    if not pointer.is_file():
        return None
    payload, shared, _task = _payload(survey, variable, _read(pointer), inputs)
    attempt = run_common._current_attempt(survey, payload, variable=variable)
    if attempt is None:
        return None
    found = proposal_review.missing_values(attempt)
    if found is None:
        return None
    _values, identity = found
    if identity.get("survey_id") != survey.name \
            or identity.get("input_revision") != inputs.input_revision \
            or identity.get("shared_payload_sha256") != run_common._sha256(payload.shared_path):
        raise ExportError("The decision to set the variable to missing does not match "
                          "its saved input context.")
    return ExportRecord(variable, attempt, payload, shared["section"], None, identity,
                        "", identity["result_revision"])


def _blank_column(record: ExportRecord) -> list:
    """The all-missing column of a record of _blank_record."""
    found = proposal_review.missing_values(record.attempt)
    if found is None or found[1] != record.identity:
        raise ExportError(f"The decision to set {record.variable} to missing changed.")
    return found[0]


def _automatic_record(survey: Path, variable: str, parents: dict[str, ExportRecord],
                      pending: Mapping[str, str] | None = None):
    rule = code_cards.trusted_record(variable)
    names = rule["parents"]
    if len(names) != 1 or names[0] not in parents:
        parent_name = names[0] if len(names) == 1 else ""
        if (pending or {}).get(parent_name) == "skipped":
            pointer = _read(run_common._harmonization_root(survey) / "variables" /
                            parent_name / "current.json")
            # A skipped unresolved parent gets an unresolved waits card in the
            # run. Its saved decision must name this exact current attempt.
            for decision in ("skipped", "unresolved"):
                state = code_cards.ParentState(parent_name, decision,
                                                pointer["attempt_id"])
                folder = code_cards.waits_folder(survey, variable, state)
                run_common._reject_link_components(folder, run_common._harmonization_root(survey))
                # CHANGED (2026-10-26, set to missing): [m] on the "waits for"
                # card keeps the missing placeholder with its reason.
                if (folder / code_cards.MISSING).is_file():
                    marked = _read(folder / code_cards.MISSING)
                    if (marked.get("decision"), marked.get("variable"),
                            marked.get("waits_for"), marked.get("parent_attempt")) == (
                                "missing", variable, parent_name, pointer["attempt_id"]):
                        return None, proposal_review.MISSING_REASON
                if not (folder / code_cards.SKIP).is_file():
                    continue
                skip = _read(folder / code_cards.SKIP)
                if (skip.get("decision"), skip.get("variable"), skip.get("waits_for"),
                    skip.get("parent_decision"), skip.get("parent_attempt")) == (
                        "skip", variable, parent_name, decision, pointer["attempt_id"]):
                    return None, "skipped"
        return None, "automatic parent is not approved"
    parent = parents[names[0]]
    state = code_cards.ParentState(parent.variable, "approved", parent.attempt.name,
                                    identity=parent.identity)
    folder = code_cards.record_folder(survey, variable, state)
    run_common._reject_link_components(folder, run_common._harmonization_root(survey))
    # CHANGED (2026-11-14, [s] on every card): the record of a map of the
    # talk holds the map in its derivation, and its block has one replace
    # line for each code of the map (code_cards.map_block).
    code_map = code_cards.live_map(survey, variable, state)
    # CHANGED (2026-10-26, set to missing): an automatic card set to missing
    # keeps the missing placeholder, with the reason of the decision.
    if code_cards.decision(folder) == "missing":
        return None, proposal_review.MISSING_REASON
    if not (folder / code_cards.APPROVAL).is_file():
        if (folder / code_cards.SKIP).is_file():
            skip = _read(folder / code_cards.SKIP)
            for key, filename in (("result", code_cards.RESULT), ("checker", code_cards.CHECKER)):
                proposal_review._verify_pointer(folder, skip.get(key), filename)
            if skip.get("decision") != "skip" or skip.get("variable") != variable:
                raise ExportError("The automatic skip is invalid.")
            return None, "skipped"
        return None, "automatic variable is not approved"
    approval = _read(folder / code_cards.APPROVAL)
    for key, filename in (("derivation", code_cards.DERIVATION),
                          ("result", code_cards.RESULT), ("checker", code_cards.CHECKER)):
        proposal_review._verify_pointer(folder, approval.get(key), filename)
    derivation = _read(folder / code_cards.DERIVATION)
    result = _read(folder / code_cards.RESULT)
    checker = _read(folder / code_cards.CHECKER)
    expected = {"schema_version": "1.0", "variable": variable,
                "parent": parent.variable, "parent_result_revision": parent.result_revision,
                "formula_sha256": rule["formula_sha256"], "provenance": rule["provenance"],
                **({"code_map": code_map} if code_map else {})}
    if derivation != expected or approval.get("decision") != "approve" \
            or approval.get("variable") != variable \
            or approval.get("parent") != parent.variable \
            or approval.get("parent_result_revision") != parent.result_revision \
            or checker.get("status") not in {"pass", "review"} \
            or checker.get("variable") != variable or result.get("variable") != variable \
            or approval.get("checker_status") != checker.get("status") \
            or checker.get("report", {}).get("status") != checker.get("status") \
            or (checker.get("status") == "review" and approval.get("review_acknowledged") is not True) \
            or not approval.get("result_revision") \
            or approval["result_revision"] != result.get("result_revision") \
            or result["result_revision"] != checker.get("result_revision"):
        raise ExportError("The automatic approval does not match its derivation and result.")
    proposal_review._verify_pointer(folder, checker.get("result"), code_cards.RESULT)
    block = proposal_review._verify_pointer(folder, result.get("rendered_block"), code_cards.BLOCK)
    text = block.read_text(encoding="utf-8")
    if text != code_cards.map_block(variable, code_map):
        raise ExportError("The automatic block differs from its pinned formula.")
    identity = {**parent.identity, "result_revision": result["result_revision"]}
    return ExportRecord(variable, folder, None, "", None, identity, text,
                        result["result_revision"], (parent.variable,)), None


def _require_inputs(record: ExportRecord,
                    store: approved_columns.ApprovedColumns) -> None:
    """Stop when an approved input of ``record`` is not in the store. The
    two tests were the first lines of _replay_record. They are a function
    now (2026-11-12, saved approved values), because a record that uses its
    saved values must pass them too."""
    if record.proposal is None:
        rule = code_cards.trusted_record(record.variable)
        if store.column(rule["parents"][0]) is None:
            raise ExportError("The automatic parent is missing.")
        return
    missing = store.missing(record.variable, record.proposal)
    if missing:
        raise ExportError("Missing approved inputs: " + ", ".join(missing))


def _replay_record(survey: Path, record: ExportRecord,
                   store: approved_columns.ApprovedColumns, columns: dict):
    _require_inputs(record, store)
    if record.proposal is None:
        rule = code_cards.trusted_record(record.variable)
        parent = store.column(rule["parents"][0])
        values = constructions.automatic_values(record.variable, parent, rule["formula"])
        # CHANGED (2026-11-14, map on replay): the replay applies the map of
        # the talk, as the approval did. _automatic_record checked the map of
        # the derivation against the live map.
        code_map = _read(record.attempt / code_cards.DERIVATION).get("code_map")
        values = code_cards._mapped(values, list(parent), code_map)
        revision = proposal_executor._result_revision(values, record.variable)
        return values, revision
    # CHANGED (2026-10-27, check audit): the pin test is gone. It refused an
    # approval that used an earlier result of a parent (a stale approval,
    # decision D4) before any replay, so the do-file stayed a draft, also
    # when the replay gives the approved result. The callers keep the result
    # test, and the report lists each stale approval (_stale_inputs). Owner,
    # 2026-10-26: "Stop being so anal."
    return approved_columns.replay(survey, record.payload, record.attempt,
                                   store=store, section=record.section,
                                   column_loader=lambda: columns)


def _values_inputs(survey: Path, record: ExportRecord,
                   store: approved_columns.ApprovedColumns,
                   columns: Mapping[str, Any]) -> dict[str, Any]:
    """What the replay of ``record`` reads today apart from the raw data,
    the payload and the proposal (Added 2026-11-12, saved approved values).

    For a proposal: the result revision of each approved column that the
    executor gets (store.inputs_for, the call of approved_columns.replay),
    and for hsize and relationharm the time parts of a rotation panel, from
    the function that the replay reads. For an automatic variable: the
    result revision of its parent."""
    if record.proposal is None:
        parent = code_cards.trusted_record(record.variable)["parents"][0]
        return approved_values.inputs(
            {parent: (store.identity(parent) or {}).get("result_revision")})
    pins = store.inputs_for(record.variable, record.proposal).pins
    period = code_built.household_period_for(
        survey, record.variable, columns, (record.render or {}).get("column_types"))
    return approved_values.inputs(pins, period)


def _approved_values(survey: Path, record: ExportRecord,
                     store: approved_columns.ApprovedColumns, columns: dict,
                     used: list[str], computed: list[str],
                     notes: list[str] | None = None):
    """(the values, the result revision) of one approved record: its saved
    values, or the replay when the saved values are not usable.

    Added (2026-11-12, saved approved values). Owner, 2026-11-12, about the
    skip of the replay of an unchanged variable: "Yes, i tink #1 is an
    important thing to do", and then choice "C": the approval saves the
    values in Work, and the export loads them.

    The saved values are used only when both of these hold. Every other
    case is the replay of before, with the outcome of before.

    - The approval is not stale (_stale_inputs): each approved input pin
      equals the current result of that input in the store.
    - approved_values.load gives the values. Its text lists what it tests:
      the file, the attempt, the approval identity (so assembled.dta and
      the payload), the approved inputs of today, the code of today and
      the approved result_revision.

    A parent with a new result changes the pins, so its children are
    computed again.

    The saved values of a proposal pass one more test before they are used.
    The replay reads the payload files through
    questionnaire_extract._verified_find_inputs, for every proposal but
    lstatus, and a damaged payload file stops the export there. So this
    function makes the same call, and a damaged payload file stops the
    export with the same error.

    ``notes`` is the list for the dim line of a write that failed. With
    ``notes``, a replay that gives the approved result saves its values, so
    the next export of an approval of before this change is fast. A stale
    approval gets no file: its replay runs at each export, as before. The
    name of the variable goes in ``used`` or in ``computed``."""
    _require_inputs(record, store)
    inputs, values = None, None
    try:
        if not _stale_inputs(record, store):
            inputs = _values_inputs(survey, record, store, columns)
            values = approved_values.load(survey, record.variable, record.attempt,
                                          record.identity, inputs)
    except (OSError, ValueError, KeyError, TypeError, run_common.RunError,
            proposal_review.ProposalReviewError,
            proposal_runtime.ProposalRuntimeError):
        inputs, values = None, None
    if values is not None:
        if record.proposal is not None and record.variable != "lstatus":
            questionnaire_extract._verified_find_inputs(record.payload, record.section)
        used.append(record.variable)
        return values, record.result_revision
    computed.append(record.variable)
    values, revision = _replay_record(survey, record, store, columns)
    if notes is not None and inputs is not None and revision == record.result_revision:
        line = approved_values.save(survey, record.variable, record.attempt, values,
                                    record.identity, inputs)
        if line:
            notes.append(line)
    return values, revision


def _stale_inputs(record: ExportRecord,
                  store: approved_columns.ApprovedColumns) -> list[str]:
    """The approved inputs of ``record`` whose current result differs from
    the result that its approval used, in name order. An empty list means
    that the approval is not stale. Added (2026-10-27, check audit)."""
    if record.proposal is None:
        return []
    pins = proposal_review.approved_inputs(record.attempt)
    return sorted(name for name, revision in pins.items()
                  if (store.identity(name) or {}).get("result_revision") != revision)


def replay_export(result: ExportResult) -> dict[str, list]:
    """Recheck selected approvals against the confirmed assembly, without writes."""
    try:
        return _replay_export(result)
    except ExportError:
        raise
    except (OSError, ValueError, KeyError, TypeError, run_common.RunError,
            proposal_review.ProposalReviewError, proposal_runtime.ProposalRuntimeError) as error:
        raise ExportError(f"The saved export inputs changed ({type(error).__name__}).") from error


def _replay_export(result: ExportResult) -> dict[str, list]:
    inputs = payload_builder._assembly_inputs(result.survey)
    if inputs.dataset != result.dataset_path:
        raise ExportError("The confirmed assembly changed after export.")
    first = next((r.payload for r in result.records if r.payload is not None), None)
    if first is None:
        return {}
    if first.input_revision != inputs.input_revision:
        raise ExportError("The assembly revision changed after export.")
    columns = run_common._load_columns(first)
    store = approved_columns.ApprovedColumns()
    values_by_name = {}
    current_records = {}
    manifest = _read(result.manifest_path)
    if control_snapshot(result.control_paths) != manifest.get("control_sha256", {}):
        raise ExportError("A saved survey decision or input changed after export.")
    saved = {item["variable"]: item for item in manifest["records"]}
    # CHANGED (2026-10-26, set to missing): the all-missing column of each
    # variable that the person set to missing, before the approvals that
    # read it.
    for variable, reason in result.pending.items():
        if reason != proposal_review.MISSING_REASON \
                or variable in schema_catalog.catalog_scopes()["automatic"]:
            continue
        blank = _blank_record(result.survey, variable, inputs)
        if blank is None:
            raise ExportError(f"The decision to set {variable} to missing changed after export.")
        store.add(variable, _blank_column(blank), blank.identity)
        current_records[variable] = blank
    for record in result.records:
        if record.proposal is None:
            current, _ = _automatic_record(result.survey, record.variable, current_records)
        else:
            current, _ = _current_record(result.survey, record.variable, inputs)
        if current is None or current.attempt != record.attempt or current.identity != record.identity:
            raise ExportError(f"The current {record.variable} approval changed after export.")
        if run_common._sha256(record.attempt / "approval.json") != saved[record.variable]["approval_sha256"] \
                or run_common._sha256(record.attempt / "rendered-block.do") != saved[record.variable]["block_sha256"]:
            raise ExportError(f"The saved {record.variable} artifacts changed after export.")
        current_records[record.variable] = current
        # CHANGED (2026-11-12, saved approved values): a variable with
        # usable saved values is not computed again. This function still
        # writes no file.
        values, revision = _approved_values(result.survey, record, store, columns,
                                            [], [])
        if revision != record.result_revision:
            raise ExportError(f"The approved {record.variable} result changed.")
        values_by_name[record.variable] = list(values)
        if record.proposal is not None:
            store.add(record.variable, values, record.identity)
    return values_by_name


# CHANGED (2026-10-27, do-file notes): the words of the placeholder of a
# variable that the person set to missing. The saved reason
# (proposal_review.MISSING_REASON) keeps its words, so old decision files
# still export, and only the do-file text changes. Owner, 2026-10-27: "Not
# say or log that it was done by me."
MISSING_WORDS = "set to missing"
# The words of a placeholder reason in the do-file (placeholder_comment).
PLACEHOLDER_WORDS = {
    "outside active scope": "not in the scope of the agents",
    "no current approval": "no approved code yet",
    "current attempt is not approved": "the last proposal is not approved",
    "approval is incomplete": "the approval is not complete",
    "automatic parent is not approved": "its parent variable is not approved",
    "approved proposal has no executable Stata block":
        "the approved proposal has no Stata code",
}
STALE_REASON = "stale or unavailable inputs"
STALE_WORDS = "its inputs changed or cannot be read"
# Added (2026-10-27, do-file notes, check round 1): the report.md section of
# the variables whose notes file holds other notes than their decision.
NOTES_CHANGED_HEAD = "Do-file notes"
NOTES_CHANGED = ("the do-file notes changed after its decision. The do-file has the "
                 "notes of the decision. Open the card again and decide to use the "
                 "new notes.")
# Added (2026-10-27, check audit): the report.md section of the stale
# approvals. A stale approval used an earlier result of an input. Its replay
# gives the approved result, so its block is in the do-file.
STALE_HEAD = "Stale approvals"
STALE_LINE = ("the approval used an earlier result of {inputs}. The replay gives "
              "the approved result, so the do-file has its block.")
# Added (2026-10-27, check audit): the standard GLD file name of the do-file
# is <level_2_harm>_ALL.do. Before, a survey whose folder names do not give
# it (for example no _A_GLD folder and no master folder) stopped the export
# with no draft. Now the draft goes in Work under a fallback name with
# NAME_FLAG, and only a do-file with the standard name goes to Programs
# (export_verify.publish_export). A missing Data/Stata folder still stops
# the export. Owner, 2026-10-26: "checks flag, never block".
STANDARD_NAME = re.compile(r"[A-Za-z0-9_-]+_ALL\.do")
_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9_-]+")
NAME_HEAD = "File name"
NAME_FLAG = ("The folder names do not give the standard GLD file name, which is "
             "the name of the _A_GLD folder with _ALL.do. The draft has the name "
             "{name} and stays in Work.")


def setup_locals(setup: list[str]) -> dict[str, str]:
    """The locals of the lines of sections 1.1 and 1.2
    (template_locals.lines), expanded in order. Added (2026-10-27, check
    audit): the loop of _export, as a function for output_name."""
    found: dict[str, str] = {}
    for line in setup:
        match = re.fullmatch(r'local\s+(\w+)\s+"(.*)"', line)
        if match:
            found[match[1]] = template_locals.expand(match[2], found)
    return found


def output_name(locals_: Mapping[str, str], survey: Path) -> tuple[str, str]:
    """(the file name of the do-file, its flag) from the expanded locals of
    section 1.2 (template_locals.lines).

    Added (2026-10-27, check audit). The flag is "" for the standard GLD
    name, the out_file local with .do, when the do-file also has a
    path_output. Otherwise the name is a fallback: the level_2_harm local,
    or else the survey folder name, with only letters, digits, "_" and "-",
    and then _ALL.do. The flag (NAME_FLAG) names it."""
    name = Path(locals_.get("out_file", "")).stem + ".do"
    if STANDARD_NAME.fullmatch(name) and locals_.get("path_output"):
        return name, ""
    base = (_UNSAFE_NAME.sub("_", locals_.get("level_2_harm", "")).strip("_-")
            or _UNSAFE_NAME.sub("_", survey.name).strip("_-") or "survey")
    fallback = f"{base}_ALL.do"
    return fallback, NAME_FLAG.format(name=fallback)


def _notes(survey: Path, variable: str) -> list[str]:
    """The do-file notes of ``variable`` (proposal_review.read_notes), in
    order. Added (2026-10-27, do-file notes). A notes file that cannot be
    read stops the export, because a caveat must never drop silently.
    CHANGED (2026-10-27, do-file notes, check round 1): the export writes
    this file only for a variable with no decision. For a decided variable,
    a file that cannot be read is a difference that report.md flags."""
    path = proposal_review.variable_notes_path(run_common._harmonization_root(survey),
                                               variable)
    run_common._reject_link_components(path, run_common._harmonization_root(survey))
    try:
        return proposal_review.read_notes(path)
    except proposal_review.ProposalReviewError as error:
        raise ExportError(f"The do-file notes of {variable} cannot be read.") from error


def _decided_notes(survey: Path, variable: str) -> list[str] | None:
    """The do-file notes that the decision of the current attempt of
    ``variable`` keeps (proposal_review.decision_notes), or None when the
    current attempt has no decision that the export reads.

    Added (2026-10-27, do-file notes, check round 1). The export writes the
    notes of the decision into the block of a decided variable, so a note
    that changes after the decision reaches the block only with a new
    decision. A pointer or a decision that cannot be read gives None: the
    variable then has no approved block, and its placeholder gets the notes
    of the notes file."""
    root = run_common._harmonization_root(survey)
    try:
        pointer = root / "variables" / variable / "current.json"
        run_common._reject_link_components(pointer, root)
        if not pointer.is_file():
            return None
        attempt_id = _read(pointer).get("attempt_id")
        if not isinstance(attempt_id, str) or ".." in attempt_id \
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id):
            return None
        attempt = root / "variables" / variable / "attempts" / attempt_id
        run_common._reject_link_components(attempt, root)
        if not attempt.is_dir():
            return None
        return proposal_review.decision_notes(attempt)
    except (proposal_review.ProposalReviewError, run_common.RunError, OSError,
            ValueError):
        return None


def _with_notes(text: str, notes: list[str], indent: str, *, after: int = 1) -> str:
    """``text`` with the "* Note:" lines of ``notes`` after its first
    ``after`` lines (Added 2026-10-27, do-file notes). With no note the text
    keeps its bytes. The lines come from template_adapter.note_lines, so
    they have the fold, the safe text and the form of the limitation
    notes."""
    lines = template_adapter.note_lines(notes)
    if not lines:
        return text
    rows = text.split("\n")
    return "\n".join([*rows[:after], *(indent + line for line in lines),
                      *rows[after:]])


def placeholder_comment(reason: str) -> str:
    """The comment line of a placeholder: "* Set to missing" for a variable
    that the person set to missing, else "* Not harmonized: <reason>", with
    no final period (Added 2026-10-28, readable export). The reason is the
    safe text of a note (template_adapter.safe_note), so an error text with
    a line break or a comment mark cannot end the comment."""
    if reason == proposal_review.MISSING_REASON:
        return "* " + MISSING_WORDS.capitalize()
    # CHANGED (2026-10-28, readable export): the reasons of the code read in
    # plain words in the do-file. The reason strings stay, because the run
    # and the card log read them. Owner, 2026-10-28: "Avoid ai sounding
    # comments or prose."
    words = PLACEHOLDER_WORDS.get(reason, reason)
    if words.startswith(STALE_REASON):
        words = STALE_WORDS + words[len(STALE_REASON):]
    return "* Not harmonized: " + template_adapter.safe_note(words).rstrip(".")


def _placeholder(template: template_adapter.Template, variable: str, reason: str,
                 notes: list[str] | None = None) -> str:
    """The typed missing block of a variable with no approved block.

    CHANGED (2026-10-27, do-file notes): a variable that the person set to
    missing reads "set to missing" (MISSING_WORDS). It read "set to missing
    by the reviewer". The do-file notes of the variable follow the
    placeholder line."""
    block = template.blocks[variable]
    original = template.block(variable)
    slot = template.text[block.slot_start:block.slot_end]
    try:
        string = template_adapter._value_kind(variable) == "string"
    except FileNotFoundError:
        string = bool(re.search(r"\bstr(?:L|[0-9]+)?\b|\bconcat\s*\(", slot)
                      or '"' in slot)
    kind, missing = ("strL", '""') if string else ("double", ".")
    # Keep labels, but no formula or fixed replacement may fill an unapproved output.
    labels = []
    continuation = False
    for line in original.splitlines():
        if continuation or re.match(r"\s*(?:label|la)\s", line):
            labels.append(line)
            continuation = line.rstrip().endswith("///")
    # CHANGED (2026-10-28, readable export): the comment reads like a comment
    # of a GLD harmonizer, "* Not harmonized: <reason>" or "* Set to missing",
    # with no final period (placeholder_comment). It read "* Export
    # placeholder: <reason>." Owner, 2026-10-28: "Avoid ai sounding comments
    # or prose."
    # CHANGED (2026-11-14, plain do-file): no "capture drop" line, because
    # no column has a GLD name after the rename step.
    return _with_notes("\n".join([f"*<_{variable}_>", "\t" + placeholder_comment(reason),
                                  f"\tgen {kind} {variable} = {missing}", *labels,
                                  f"*</_{variable}_>"]),
                       list(notes or []), "\t", after=2)


def _preserved_pairs(record: ExportRecord) -> list[tuple[str, str]]:
    """The copies of source columns that the proposal of ``record`` asks
    for: (name, source column), each one time."""
    entries = (record.proposal or {}).get("preserve_and_compare", {}).get("preserved_names", [])
    return list(dict.fromkeys((entry["name"], entry["source_id"]) for entry in entries))


def _copy_line(name: str, source: str) -> re.Pattern:
    """The line of a block that copies ``source`` to ``name``."""
    return re.compile(rf"(?m)^[ \t]*clonevar[ \t]+{re.escape(name)}[ \t]*=[ \t]*"
                      rf"{re.escape(source)}[ \t]*(?:\r?\n|\Z)")


def _code_names(text: str, name: str) -> bool:
    """True when a code line of ``text`` names the column ``name``."""
    pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")
    return any(pattern.search(line) for line in text.splitlines()
               if not line.lstrip().startswith("*"))


def _without_copies(records: tuple[ExportRecord, ...], raw: tuple[str, ...],
                    template: template_adapter.Template) -> tuple[ExportRecord, ...]:
    """The records, each with the copies of source columns that the do-file
    leaves out of its block (ExportRecord.left_out).

    CHANGED (2026-11-12, no source copies): this takes the place of
    _preservations, which gave the names for the final keep line and stopped
    the export when two approved blocks used one name, or when a name was
    the name of a column of the assembly or of a GLD variable. Now the
    do-file has no "clonevar <name> = <source>" line of a proposal, and the
    final keep line names only the GLD variables. So no such name can
    collide, and nothing stops. Owner, 2026-11-12: "the final step should
    only just be consolidating all the code that's produced in every
    variable card."

    A block whose target has the name of a column of the assembly needs no
    copy to run. The export restores the raw column before the block
    (_compose, "* <name> starts from the raw <name>"), the block builds its
    result from it, and the last lines of the block drop the raw column and
    give the result its name.

    One line stays: a copy whose name a code line of an approved block
    still reads, for example an old saved block of hsize that reads
    year_src. That column is a helper. The final keep line does not name
    it, so the final file does not hold it. This holds only for a name that
    is no column of the assembly and no GLD variable, because any other
    block reads such a name as that column."""
    pairs = {record.variable: _preserved_pairs(record) for record in records}
    if not any(pairs.values()):
        return records
    bare = []
    for record in records:
        text = record.do_file_block()
        for name, source in pairs[record.variable]:
            if record.form in (FORM_PLAIN, FORM_HELPER):
                source = record.renames.get(source, source)
            text = _copy_line(name, source).sub("", text)
        bare.append(text)
    fixed = {*raw, *template.blocks}
    found = []
    for record in records:
        left = tuple((name, source) for name, source in pairs[record.variable]
                     if name in fixed or not any(_code_names(text, name) for text in bare))
        found.append(replace(record, left_out=left) if left else record)
    return tuple(found)


def _copies_line(copies: tuple[tuple[str, str, str], ...]) -> str:
    """The line of report.md about the copies of source columns that the
    final file does not hold (COPIES_LINE)."""
    names = ", ".join(f"{name} ({variable})" for variable, name, _source in copies)
    count = "1 copy" if len(copies) == 1 else f"{len(copies)} copies"
    return COPIES_LINE.format(count=count, names=names)


def output_setup(directories: tuple[Path, ...]) -> str:
    """The exact generated directory block that sandbox verification removes."""
    return "\n".join([OUTPUT_SETUP_BEGIN,
        *[f'capture mkdir "{directory.as_posix()}"' for directory in directories],
        OUTPUT_SETUP_END])


def _tagged_notes(text: str, variable: str, notes: list[str], indent: str) -> str:
    """The approved block ``text`` with the do-file notes after its open tag
    (Added 2026-10-27, do-file notes). The saved block keeps its bytes:
    export.json pins it. CHANGED (2026-10-27, do-file notes, check round
    1): the notes are the notes that the approval keeps, and export.json
    pins approval.json too."""
    if not notes:
        return text
    tag = f"*<_{variable}_>"
    rows = text.split("\n")
    index = next((number for number, row in enumerate(rows) if row.strip() == tag), None)
    if index is None:
        raise ExportError(f"The saved {variable} block has no open tag for its notes.")
    return _with_notes(text, notes, indent, after=index + 1)


# ---------------------------------------------------------------------------
# the plain form of the approved blocks (2026-10-28, readable export)
# ---------------------------------------------------------------------------


def _render_dependencies(record: ExportRecord,
                         store: approved_columns.ApprovedColumns) -> dict[str, dict]:
    """The approved dependencies of the new render of ``record``: one
    identity for each declared dependency, with the result revision that the
    approval used. A real pin of the proposal gives that revision. A DRAFT
    pin gives the revision of result.json (approved_inputs), as
    proposal_runtime.bind_deferred_dependencies bound it at the approval."""
    pins = proposal_review.approved_inputs(record.attempt)
    revisions = record.proposal.get("dependency_revisions") or {}
    deferred = proposal_runtime.deferred_dependency_names(record.proposal)
    found = {}
    for name in approved_columns.declared(record.proposal):
        identity = store.identity(name)
        if identity is None:
            raise ExportError(f"The approved input {name} is missing.")
        pin = pins.get(name, identity["result_revision"]) if name in deferred \
            else revisions.get(name, identity["result_revision"])
        found[name] = {**identity, "result_revision": pin}
    return found


def _render_again(record: ExportRecord,
                  store: approved_columns.ApprovedColumns, helper: bool = False) -> str:
    """The tagged block of the approved proposal of ``record``, rendered
    again with the inputs that the approval used: the bound deferred
    dependencies, the column types of the payload, no crosswalk rows (the
    run gives none) and the labor-age rule of lstatus. The labor-age rule
    holds when result.json pins the approved age and minlaborage, as in
    section_run._execute_lstatus. It writes no file.
    CHANGED (2026-11-14, plain do-file): the block has the do-file form.
    ``helper`` gives the plain helper form."""
    inputs = dict(record.render or {})
    if not inputs:
        raise ExportError("The record has no inputs of its render.")
    dependencies = _render_dependencies(record, store)
    bound = proposal_runtime.bind_deferred_dependencies(
        record.proposal, approved_dependencies=dependencies,
        expected_survey_id=inputs["expected_survey_id"],
        expected_input_revision=inputs["expected_input_revision"])
    labor = record.variable == "lstatus" and {"age", "minlaborage"} <= set(
        proposal_review.approved_inputs(record.attempt))
    # CHANGED (2026-11-14, plain do-file): the render reads each raw column
    # by its new name (record.renames). An approved input of the block
    # (record.inputs) keeps its GLD name, and the raw column of that name
    # is there under its new name too. The do-file form has no tempvar.
    renames = dict(inputs.get("renames") or {})
    kept = set(record.inputs)
    bound = _renamed_proposal(bound, dict(record.renames))
    columns = []
    for column in inputs["available_columns"]:
        if column in renames:
            columns.append(renames[column])
        if column not in renames or column in kept:
            columns.append(column)
    types = {}
    for key, value in (inputs["column_types"] or {}).items():
        if key in renames:
            types[renames[key]] = value
        if key not in renames or key in kept:
            types[key] = value
    period = [(record.renames.get(column, column), width)
              for column, width in _period_of(record)] or None
    return template_adapter.render_proposal(
        bound, available_columns=columns,
        proposal_schema=inputs["proposal_schema"],
        expected_survey_id=inputs["expected_survey_id"],
        expected_input_revision=inputs["expected_input_revision"],
        expected_shared_payload_sha256=inputs["expected_shared_payload_sha256"],
        approved_dependencies=dependencies, column_types=types or None,
        crosswalks=None, labor_age_rule=labor, household_period=period,
        do_file=template_adapter.HELPER_ONLY if helper else True)


_SAFE_REASON = re.compile(r"[A-Za-z][A-Za-z0-9 ,.'()-]{0,79}")


def _short_reason(error: BaseException) -> str:
    """The fixed words of an error before its first colon, or the name of
    its type. The words after a colon can hold a name that a model wrote."""
    text = str(error).split(":", 1)[0].strip().rstrip(".")
    return text if _SAFE_REASON.fullmatch(text) else type(error).__name__


def _note_groups(text: str) -> list[tuple[list[str], str]]:
    """The "* Note:" lines of a block, each with its folded "*   " lines, in
    order: (the lines as they are, the words of the note). The words drop
    "Note:", the words "Applied at your request." at the start
    (template_adapter.do_file_issue) and the extra spaces."""
    rows = text.split("\n")
    groups = []
    index = 0
    while index < len(rows):
        if not rows[index].lstrip().startswith(template_adapter.NOTE_FIRST
                                               + template_adapter.NOTE_WORD):
            index += 1
            continue
        lines = [rows[index]]
        index += 1
        while index < len(rows) and rows[index].lstrip().startswith(
                template_adapter.NOTE_NEXT):
            lines.append(rows[index])
            index += 1
        words = " ".join(line.strip().lstrip("*").strip() for line in lines)
        words = words[len(template_adapter.NOTE_WORD.strip()):].strip()
        words = " ".join(str(template_adapter.do_file_issue(words)).split())
        groups.append((lines, words))
    return groups


def _carry_notes(saved: str, new: str, variable: str) -> tuple[str, int]:
    """``new`` with each "* Note:" of ``saved`` that it lacks, after its open
    tag, in the saved order, and the count of those notes. A note that names
    the person (REVIEWER_WORDS) is dropped with no count."""
    have = {words for _lines, words in _note_groups(new)}
    carried, count = [], 0
    for lines, words in _note_groups(saved):
        if words in have or words.startswith(REVIEWER_WORDS):
            continue
        carried += lines
        count += 1
    if not carried:
        return new, 0
    rows = new.split("\n")
    tag = f"*<_{variable}_>"
    index = next((number for number, row in enumerate(rows) if row.strip() == tag), None)
    if index is None:
        raise ExportError(f"The new {variable} block has no open tag for its notes.")
    return "\n".join([*rows[:index + 1], *carried, *rows[index + 1:]]), count


def _plain_record(record: ExportRecord, store: approved_columns.ApprovedColumns,
                  keep: Mapping[str, str]) -> tuple[ExportRecord, str]:
    """The record with the form of its block in the do-file, and its flag
    line or "".

    The do-file keeps the saved block, with its bytes, for an automatic
    block, for a variable of ``keep`` (with its reason and a flag of
    report.md), when the new render
    fails (with a flag), when the new block is the saved block, and when
    the new block keeps the compiled form. Else it uses the new block with
    each note of the saved block that the new block lacks (with a flag)."""
    if record.proposal is None:
        return replace(record, form=FORM_SAVED, form_reason=AUTOMATIC_REASON), ""
    reason = keep.get(record.variable)
    try:
        # CHANGED (2026-11-14, plain do-file): a variable of ``keep`` gets the
        # plain helper form. Before, it kept the saved block.
        new = (_render_again(record, store) if reason is None
               else _render_again(record, store, helper=True))
    # A render fault never stops the export. It gives the saved block and
    # one flag line.
    except Exception as error:  # noqa: BLE001
        reason = _short_reason(error)
        return (replace(record, form=FORM_SAVED,
                        form_reason=RENDER_REASON.format(reason=reason)),
                RENDER_FLAG.format(variable=record.variable, reason=reason))
    if reason is not None:
        return (replace(record, form=FORM_HELPER, form_reason=reason, plain_block=new),
                HELPER_FLAG.format(variable=record.variable, reason=reason))
    if new == record.block:
        return replace(record, form=FORM_SAVED, form_reason=SAME_REASON), ""
    if template_adapter.keeps_compiled_form(new):
        return replace(record, form=FORM_SAVED, form_reason=COMPILED_REASON), ""
    new, count = _carry_notes(record.block, new, record.variable)
    flag = "" if not count else NOTES_FLAG.format(
        variable=record.variable, count="1 note" if count == 1 else f"{count} notes",
        them="it" if count == 1 else "them")
    head = re.search(r"(?m)^\s*" + re.escape(template_adapter.PLAIN_HELPER_HEAD)
                     + r"(.*)$", new)
    if head:
        return replace(record, form=FORM_HELPER, form_reason=head[1].strip(),
                       plain_block=new), flag
    return replace(record, form=FORM_PLAIN, form_reason="", plain_block=new), flag


def _free_name(stem: str, taken: set[str]) -> str:
    """A helper name that ``taken`` does not hold: ``stem``, or ``stem`` with
    a number, at most 32 characters, as template_adapter._Plain.helper names
    _hh_row2. The name goes into ``taken``."""
    stem = stem[:32]
    found, number = stem, 1
    while found in taken:
        number += 1
        found = stem[:32 - len(str(number))] + str(number)
    taken.add(found)
    return found


def raw_name(name: str, taken: set[str]) -> str:
    """The new name of the raw column ``name``: __<name>_raw_<k>, with the
    first free k from 0 (Added 2026-11-14, plain do-file). A long GLD part
    loses its end, so the name keeps 32 characters, and k goes on past 9.
    The name goes into ``taken``."""
    number = 0
    while True:
        tail = f"_raw_{number}"
        found = "__" + name[:32 - 2 - len(tail)] + tail
        if found not in taken:
            taken.add(found)
            return found
        number += 1


def raw_renames(columns: Iterable[str], template, taken: Iterable[str] = ()
                ) -> dict[str, str]:
    """The new name of each column of the assembly with a GLD name."""
    columns = list(columns)
    found = {*columns, *template.blocks, *taken}
    return {name: raw_name(name, found)
            for name in sorted(set(columns).intersection(template.blocks))}


# The keys of a proposal that name a raw column.
_SOURCE_KEYS = ("source_id", "band_source_id", "exact_source_id", "period_id")


def _walk(node: Any, names: Mapping[str, str]) -> Any:
    if isinstance(node, list):
        return [_walk(item, names) for item in node]
    if isinstance(node, dict):
        found = {}
        for key, value in node.items():
            if key in _SOURCE_KEYS and isinstance(value, str):
                found[key] = names.get(value, value)
            elif key.endswith("source_ids") and isinstance(value, list):
                found[key] = [names.get(item, item) if isinstance(item, str) else item
                              for item in value]
            else:
                found[key] = _walk(value, names)
        return found
    return node


def _renamed_proposal(proposal: dict, names: Mapping[str, str]) -> dict:
    """The proposal with each raw column of ``names`` under its new name. A
    derived source names a GLD variable and keeps its name."""
    if not names:
        return proposal
    found = _walk(proposal, names)
    for source in found.get("sources", []):
        if source.get("kind") != "derived_source" and source.get("id") in names:
            source["id"] = names[source["id"]]
    return found


def _used_renames(record: ExportRecord, renames: Mapping[str, str]) -> dict[str, str]:
    """The renames of the raw columns that the proposal of ``record`` reads:
    its sources that are no derived source, the sources of its preserved
    names and the time parts of a rotation panel. An approved input of the
    block (record.inputs) keeps its GLD name."""
    proposal = record.proposal or {}
    raw = {source.get("id") for source in proposal.get("sources", [])
           if source.get("kind") != "derived_source"}
    raw.update(source for _name, source in _preserved_pairs(record))
    raw.update(str(column) for column, _width in _period_of(record))
    return {old: new for old, new in renames.items()
            if old in raw and old not in record.inputs}


# The blocks that read the time parts of a rotation panel (Added 2026-11-04,
# rotation panel): the check line of pid, the household of one period of
# hsize and of the head rule of relationharm.
PERIOD_BLOCKS = ("pid", "hsize", "relationharm")


def _with_period(survey: Path, record: ExportRecord,
                 columns: Mapping[str, Any]) -> ExportRecord:
    """``record`` with the time parts of a rotation panel in its render
    (Added 2026-11-04, rotation panel).

    CHANGED (2026-11-04, check round 1 of the build): the time parts come
    from code_built.render_period_for, the function that the run, the
    replay and the approval render read. They came from the saved record
    (rotation-panel.json). When code could not write that record, the
    do-file grouped by hhid alone, and Python by hhid and the time part."""
    if record.render is None or record.variable not in PERIOD_BLOCKS:
        return record
    try:
        period = code_built.render_period_for(
            survey, record.variable, columns, record.render.get("column_types"))
    except (OSError, ValueError, rotation_panel.RotationPanelError):
        period = ()
    return replace(record, render={**record.render, "household_period": list(period)})


def _period_of(record: ExportRecord) -> tuple[tuple[str, int], ...]:
    """The trusted time parts (column, width) of the render of ``record``,
    or () (Added 2026-11-04, rotation panel)."""
    found = (record.render or {}).get("household_period") or ()
    try:
        return constructions.period_parts(found)
    except constructions.OperationError:
        return ()


def _block_sha256(text: str, variable: str) -> str | None:
    """The sha256 of the block of ``variable`` in the do-file ``text``: the
    lines from its open tag to its close tag. None when the text has no
    such block."""
    start = re.search(rf"(?m)^[ \t]*\*<_{re.escape(variable)}_>[^\r\n]*$", text)
    if start is None:
        return None
    end = re.compile(rf"(?m)^[ \t]*\*</_{re.escape(variable)}_>[^\r\n]*(?:\r?\n|$)")
    found = end.search(text, start.end())
    if found is None:
        return None
    return hashlib.sha256(text[start.start():found.end()].encode("utf-8")).hexdigest()


# The words of RENDER_REASON before the reason (Added 2026-11-14, plain do-file).
_RENDER_WORDS = RENDER_REASON.split("{", 1)[0]
RESTORE_COMMENT = "* Give the raw columns their names for the saved block"


def _helper_block(text: str, variable: str, taken: set[str]) -> str:
    """The saved block ``text`` with plain helper names in place of its
    tempvars (Added 2026-11-14, plain do-file)."""
    rows = text.split("\n")
    opens = [index for index, row in enumerate(rows)
             if row.strip().startswith(f"*<_{variable}_>")]
    closes = [index for index, row in enumerate(rows)
              if row.strip().startswith(f"*</_{variable}_>")]
    if not opens or not closes or closes[-1] <= opens[0]:
        return text
    inner = rows[opens[0] + 1:closes[-1]]
    indent = re.match(r"[ \t]*", inner[0]).group(0) if inner else "\t"
    bare = [row[len(indent):] if row.startswith(indent) else row for row in inner]
    lines = template_adapter.plain_helper_lines(
        bare, "the new render failed", set(taken))
    return "\n".join([*rows[:opens[0] + 1], *[indent + line for line in lines],
                      *rows[closes[-1]:]])


def _restore_wrapper(record: ExportRecord, name: str, order: list[str],
                     taken: set[str]) -> tuple[list[str], list[str]]:
    """The lines before and after a saved block whose new render failed
    (Added 2026-11-14, plain do-file). The saved block reads the raw
    columns by their old names. A GLD column that an earlier block made
    goes aside for the run of the block."""
    before, after = [], []
    for source, new in sorted(record.renames.items()):
        if source == name:
            before.append(f"clonevar {name} = {new}")
            continue
        made = source in order and name in order and order.index(source) < order.index(name)
        if made:
            aside = _free_name(f"_kept_{source}", taken)
            before.append(f"rename {source} {aside}")
        before.append(f"clonevar {source} = {new}")
        after.append(f"drop {source}")
        if made:
            after.append(f"rename {aside} {source}")
    return ([RESTORE_COMMENT, *before] if before else []), after


def _compose(template, records, pending, columns, setup, assembly_body, aliases,
             notes=None, renames=None):
    """CHANGED (2026-10-27, do-file notes): ``notes`` maps a variable to its
    do-file notes. Each block of the variable gets them: an approved block
    after its open tag, and a placeholder after its placeholder line.

    CHANGED (2026-10-28, readable export): an approved block uses
    ExportRecord.do_file_block, the plain form or the saved block. The raw
    copies and the holds are plain helper columns (restores), with one
    comment above each restore, and the raw copies are dropped before the
    final keep.
    Owner, 2026-10-26: "that's really annoying to have all the
    temp var in there".
    CHANGED (2026-11-14, plain do-file): one rename step follows the
    assembly end (``renames``), so no block copies, holds or restores a raw
    column, and the raw value label step is gone. A saved block whose new
    render failed gets the plain helper names and a restore wrapper: the
    raw columns that it reads get their old names for its run only.
    """
    notes = notes or {}
    selected = {record.variable: record for record in records}
    renames = dict(renames or {})
    order = list(template.blocks)
    taken = {*columns, *template.blocks, *renames.values()}
    clone_lines = ([RENAME_COMMENT, *[f"rename {name} {new}" for name, new in renames.items()]]
                   if renames else [])
    replacements = []
    for name, block in template.blocks.items():
        record = selected.get(name)
        if record is None:
            text = _placeholder(template, name, pending[name], notes.get(name))
        else:
            before, after = [], []
            block_text = record.do_file_block().rstrip()
            if record.form == FORM_SAVED and record.form_reason.startswith(_RENDER_WORDS):
                block_text = _helper_block(block_text, name, taken)
                before, after = _restore_wrapper(record, name, order, taken)
            text = "\n".join([*before, _tagged_notes(block_text, name,
                                                     list(notes.get(name) or []),
                                                     block.indent or "\t"), *after])
        replacements.append((block.start, block.end, text.rstrip() + "\n"))
    text = template.text
    for start, end, value in reversed(replacements):
        text = text[:start] + value + text[end:]
    start = text.index(template_locals.HEAD_11)
    end = text.index("/*%%", text.index(template_locals.HEAD_13))
    text = (text[:start] + "\n".join(setup) + "\n\n" + template_locals.HEAD_13 + "\n\n"
            + assembly_body.rstrip() + "\n" + ASSEMBLY_END + "\n"
            + ("\n".join(clone_lines) + "\n\n" if clone_lines else "\n") + text[end:])
    # The runtime deliberately leaves this optional correction pending until
    # both age inputs are approved; a Stata missing threshold sorts above age.
    # CHANGED (2026-10-28, readable export): the comment reads like a comment
    # of a GLD harmonizer. It read "* Education-age correction awaits approved
    # age and ed_mod_age."
    # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
    if not {"age", "ed_mod_age"}.issubset(selected):
        pattern = r"(\*<_% Correction min age_>)(.*?)(\*</_% Correction min age_>)"
        def pending_age(match):
            if 'local ed_vars ' in match[2]:
                return match[1] + "\n" + AGE_PENDING + "\n" + match[3]
            return match[0]
        text = re.sub(pattern, pending_age, text, flags=re.S)
    # CHANGED (2026-11-12, no source copies): the final keep line and the
    # order line name only the GLD variables. Before, they also named each
    # copy of a source column that a proposal asked for. From 2026-11-14
    # (plain do-file), ``aliases`` is empty, because no block keeps a copy
    # of a raw column.
    text, count = re.subn(r"(?m)^([ \t]*keep countrycode [^\n]+)$",
                         lambda m: FINAL_KEEP_MARKER + "\n" + m[1], text)
    if count != 1:
        raise ExportError("The pinned template has no unique final keep command.")
    save = 'save "`path_output\'/`out_file\'", replace'
    if text.count(save) != 1:
        raise ExportError("The pinned template has no unique final save command.")
    text = text.replace(save, FINAL_SAVE_MARKER + "\n" + save)
    executable = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    executable = "\n".join(line for line in executable.splitlines()
                           if not line.lstrip().startswith("*"))
    if "[Elements]" in executable:
        raise ExportError("An executable template placeholder remains.")
    return text


def _defer_reverse_template_dependencies(selected, pending, template):
    """Exclude blocks whose approved inputs cannot run in template order.

    Replay follows the dependency graph, while the exported do-file keeps the
    pinned GLD template order. A model may therefore propose a valid acyclic
    dependency that points to a later template block. Such a block must stay
    pending until its proposal or the template is revised; otherwise Python
    review can pass while Stata reads the raw or not-yet-created column.
    """
    positions = {name: index for index, name in enumerate(template.blocks)}
    blocked: dict[str, str] = {}
    changed = True
    while changed:
        changed = False
        for variable, record in selected.items():
            if variable in blocked:
                continue
            # ``inputs`` also contains provenance pins that a rendered block
            # does not read (for example icls_v is pinned to lstatus). The
            # same-batch facility applies to declared dependencies, so only
            # those can create this execution-order hazard.
            dependencies = approved_columns.declared(record.proposal)
            unavailable = next(
                (name for name in dependencies if name in blocked), None)
            if unavailable is not None:
                blocked[variable] = (
                    f"approved input {unavailable} cannot be exported in the "
                    "pinned template order"
                )
                changed = True
                continue
            later = next(
                (name for name in dependencies
                 if name in selected
                 and positions.get(name, -1) > positions.get(variable, -1)),
                None,
            )
            if later is not None:
                blocked[variable] = (
                    f"approved input {later} appears after {variable} in the "
                    "pinned template; revise the proposal or template before "
                    "verification"
                )
                changed = True
    for variable, reason in blocked.items():
        selected.pop(variable, None)
        pending[variable] = reason


def plan_reason(inputs) -> str:
    """Why assembly-plan.json does not describe assembled.dta, or "".

    Added (2026-10-30, assembled.dta only). The harmonization checks
    assembled.dta only, so a plan that does not describe the file never
    stops the export. Then the do-file opens the saved file."""
    plan = inputs.plan
    if not plan:
        return "there is no assembly plan"
    stata = plan.get("stata") if isinstance(plan.get("stata"), dict) else {}
    final = stata.get("final_run") if isinstance(stata.get("final_run"), dict) else {}
    if plan.get("status") != "assembled" or final.get("ok") is not True \
            or final.get("saves") is not True:
        return "the assembly plan has no finished prep run"
    try:
        same_plan = final.get("plan_fingerprint") == assembly.plan_fingerprint(plan)
    except (TypeError, ValueError):
        same_plan = False
    if not same_plan:
        return "the assembly plan changed after the last prep run"
    do_file = inputs.prep / assembly.DO_NAME
    if final.get("do_sha256") and do_file.is_file():
        ran = hashlib.sha256(do_file.read_text(encoding="utf-8", errors="replace")
                             .encode("utf-8")).hexdigest()
        if ran != final["do_sha256"]:
            return "assembly.do was changed after the last prep run"
    import plan_page  # noqa: PLC0415 - reads the .dta header only
    counts = final.get("final") if isinstance(final.get("final"), dict) else {}
    rows, columns = plan_page._dta_shape(inputs.dataset)
    if (counts.get("rows") is not None and rows is not None and counts["rows"] != rows) \
            or (counts.get("columns") is not None and columns is not None
                and counts["columns"] != columns):
        return "assembled.dta was changed after the last prep run"
    try:
        at = datetime.fromisoformat(str(final.get("at_utc")).replace("Z", "+00:00"))
        changed = inputs.dataset.stat().st_mtime > at.timestamp() + 120
    except (TypeError, ValueError, OSError):
        changed = False
    if changed:
        return "assembled.dta was changed after the last prep run"
    return ""


def assembly_body(inputs) -> tuple[str, str]:
    """(the assembly part of the do-file, the reason it opens the saved
    assembled.dta or ""). Added (2026-10-30, assembled.dta only).

    When the plan describes assembled.dta, the part is the compact
    assembly, as before. Otherwise the part opens the saved file, so the
    do-file gives the data the harmonization used."""
    reason = plan_reason(inputs)
    if not reason:
        try:
            return assembly.compact_assembly(inputs.plan), ""
        except ValueError:
            reason = "the assembly plan cannot rebuild it"
    folder = inputs.dataset.parent.as_posix()
    return "\n".join([
        f"* {reason[0].upper()}{reason[1:]}, so this file opens the saved "
        "assembled.dta.",
        "* The appends and merges are in assembly.do in Work/harmonization-prep.",
        f'use "{folder}/{inputs.dataset.name}", clear']), reason


def _selection_paths(survey, scopes, inputs, selected):
    """Pin the exact control files, including absent decisions, used by export."""
    root = run_common._harmonization_root(survey)
    paths = {root / "plan.json", inputs.plan_path, template_adapter.DEFAULT_TEMPLATE,
             template_adapter.TEMPLATES / "template-source.json"}
    # CHANGED (2026-10-26, set to missing): and missing.json, so a new
    # decision to set a variable to missing changes the snapshot.
    names = ("task.json", "proposal.json", "acceptance.json", "rendered-block.do",
             "result.json", "checker.json", "approval.json", "skip.json", "retry.json",
             proposal_review.MISSING_RECORD, "local-failure.json", "household-heads.csv")
    current = {}
    # CHANGED (2026-10-27, do-file notes): and the do-file notes file of each
    # variable, so a note that changes after the export fails the replay.
    # CHANGED (2026-10-27, do-file notes, check round 1): only of an active
    # variable. An automatic card has no talk, so it has no note.
    paths.update(proposal_review.variable_notes_path(root, variable)
                 for variable in scopes["active"])
    for variable in scopes["active"]:
        pointer_path = root / "variables" / variable / "current.json"
        paths.add(pointer_path)
        if not pointer_path.is_file():
            continue
        pointer = _read(pointer_path)
        current[variable] = pointer
        attempt_id = pointer.get("attempt_id", "")
        if isinstance(attempt_id, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id) \
                and ".." not in attempt_id:
            attempt = root / "variables" / variable / "attempts" / attempt_id
            paths.update(attempt / name for name in names)
        revision = pointer.get("payload_revision", "")
        if isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{64}", revision):
            folder = root / "payloads" / revision
            manifest = folder / payload_builder.MANIFEST_NAME
            paths.add(manifest)
            if manifest.is_file():
                for ref in _read(manifest).get("artifacts", {}):
                    paths.add(payload_builder._confined_artifact(folder, ref))
    for variable in scopes["automatic"]:
        rule = code_cards.trusted_record(variable)
        parent = rule["parents"][0]
        record = selected.get(parent)
        folders = []
        if record is not None:
            state = code_cards.ParentState(parent, "approved", record.attempt.name,
                                            identity=record.identity)
            folders.append(code_cards.record_folder(survey, variable, state))
        elif parent in current:
            attempt_id = current[parent].get("attempt_id", "")
            if isinstance(attempt_id, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", attempt_id) \
                    and ".." not in attempt_id:
                # CHANGED (2026-10-26, set to missing): a parent set to
                # missing has the identity of its all-missing result in
                # missing.json.
                for name in ("approval.json", proposal_review.MISSING_RECORD):
                    approval = root / "variables" / parent / "attempts" / attempt_id / name
                    if not approval.is_file():
                        continue
                    identity = _read(approval).get("identity", {})
                    if isinstance(identity, dict) and isinstance(identity.get("result_revision"), str) \
                            and re.fullmatch(r"[0-9a-f]{64}", identity["result_revision"]):
                        state = code_cards.ParentState(parent, "approved", attempt_id, identity=identity)
                        folders.append(code_cards.record_folder(survey, variable, state))
        if parent in current:
            for decision in ("skipped", "unresolved"):
                state = code_cards.ParentState(parent, decision, current[parent]["attempt_id"])
                folders.append(code_cards.waits_folder(survey, variable, state))
        for folder in folders:
            paths.update(folder / name for name in ("derivation.json", "rendered-block.do",
                         "result.json", "checker.json", "approval.json", "skip.json",
                         code_cards.MISSING))
    for path in paths:
        if path.is_relative_to(root):
            run_common._reject_link_components(path, root)
    return tuple(sorted(paths, key=str))


def control_snapshot(paths):
    """Hashes and missing states; a new decision also changes the snapshot."""
    return {str(path): run_common._sha256(path) if path.is_file() else "absent"
            for path in paths}


def _candidate_folder(survey: Path, run_dir: Path | None) -> Path:
    """Choose a new iteration directory under this survey's full test runs."""
    harmonization = run_common._harmonization_root(survey)
    root = harmonization / "full-test-run"
    if run_dir is None:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:12]
        folder = root / run_id / "iteration-001"
    else:
        folder = Path(run_dir)
        if not folder.is_absolute() or ".." in folder.parts:
            raise ExportError("run_dir must be an absolute iteration directory without traversal.")
    try:
        relative = folder.relative_to(root)
    except ValueError:
        raise ExportError("run_dir must stay inside this survey's Work/harmonization/full-test-run.") from None
    if len(relative.parts) != 2 or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", part)
            for part in relative.parts):
        raise ExportError("run_dir must name one run and one iteration below full-test-run.")
    # Inspect lexical components before resolving them, including broken links.
    component = harmonization
    for part in folder.relative_to(harmonization).parts:
        component = component / part
        if run_common._link_like(component):
            raise ExportError("The full-test-run output path cannot contain a link or junction.")
    try:
        folder.resolve(strict=False).relative_to(root.resolve(strict=False))
    except ValueError:
        raise ExportError("The iteration directory resolves outside full-test-run.") from None
    if folder.exists():
        raise ExportError("The iteration directory already exists; choose a new iteration.")
    return folder


def export_survey(survey: Path, *, run_dir: Path | None = None,
                  saved: Mapping[str, str] | None = None) -> ExportResult:
    """Write a fresh candidate from current decisions, retaining earlier runs.

    ``run_dir`` is the exact new iteration directory, for example
    ``<Work>/harmonization/full-test-run/<run-id>/iteration-001``. Omitting
    it starts a new run at iteration-001. Existing directories are refused.

    CHANGED (2026-10-28, readable export): each approved block of a proposal
    is rendered again in the plain form (_plain_record). ``saved`` maps a
    variable to the reason that its block keeps the saved block, for example
    after Stata did not pass its plain form (export_run).
    Owner, 2026-10-28: "we would convert those codes into like
    a readable format".
    """
    survey = Path(survey).resolve()
    try:
        return _export(survey, run_dir=run_dir, saved=saved)
    except ExportError:
        raise
    except (OSError, ValueError, KeyError, TypeError, run_common.RunError,
            proposal_review.ProposalReviewError, proposal_runtime.ProposalRuntimeError) as error:
        raise ExportError(f"Export could not read the saved survey ({type(error).__name__}): {error}") from error


def _select(survey: Path, inputs: Any, template: Any, scopes: Mapping[str, Any],
            only: tuple[str, ...] | None = None):
    """Select and replay the current approvals of the survey, in the order
    of their dependencies.

    Added (2026-11-12, preamble): the selection of _export, as a function,
    so that the preamble step reads the same approved columns
    (preamble_facts). The code did not change. ``only`` names the
    variables to select, with the variables that they read. None selects
    every block of the template, as _export does. It returns (pending, the
    raw columns, the store, the selected records, the stale approvals, the
    row key, the shared payload of the first candidate or None, the saved
    values).

    CHANGED (2026-11-12, join of release 24): the last item is the saved
    values of the selection, (values_used, values_computed, values_notes).
    _export gives them to ExportResult (saved approved values)."""
    candidates, pending = {}, {}
    shared_by_name = {}
    for variable in template.blocks:
        if variable not in scopes["active"]:
            continue
        try:
            record, detail = _current_record(survey, variable, inputs)
            if record is None:
                pending[variable] = detail
            else:
                candidates[variable] = record
                shared_by_name[variable] = detail
        except (ExportError, OSError, ValueError, KeyError, TypeError, run_common.RunError,
                proposal_review.ProposalReviewError, proposal_runtime.ProposalRuntimeError) as error:
            pending[variable] = f"invalid or stale approval ({type(error).__name__}): {error}"
    # CHANGED (2026-10-26, set to missing): the variables that the person set
    # to missing. Each keeps its placeholder, and its all-missing column goes
    # in the store when an approval reads it.
    blanks = {}
    for variable, reason in list(pending.items()):
        if reason != proposal_review.MISSING_REASON:
            continue
        try:
            blank = _blank_record(survey, variable, inputs)
        except (ExportError, OSError, ValueError, KeyError, TypeError, run_common.RunError,
                proposal_review.ProposalReviewError, proposal_runtime.ProposalRuntimeError) as error:
            pending[variable] = f"invalid decision to set to missing ({type(error).__name__}): {error}"
            continue
        if blank is not None:
            blanks[variable] = blank
    first = next(iter(candidates.values()), None)
    columns = run_common._load_columns(first.payload) if first else {}
    for variable in PERIOD_BLOCKS:
        if variable in candidates:
            candidates[variable] = _with_period(survey, candidates[variable], columns)
    store = approved_columns.ApprovedColumns()
    selected = {}
    values_used: list[str] = []
    values_computed: list[str] = []
    values_notes: list[str] = []
    stale: dict[str, list[str]] = {}
    row_key = ()
    visiting = set()
    finished = set()

    def select(variable):
        nonlocal row_key
        if variable in finished:
            return
        if variable in visiting:
            raise ExportError("Approved proposals contain a dependency cycle.")
        visiting.add(variable)
        record = candidates.get(variable)
        try:
            if variable in blanks:
                store.add(variable, _blank_column(blanks[variable]), blanks[variable].identity)
                return
            if variable in scopes["automatic"]:
                for parent in code_cards.trusted_record(variable)["parents"]:
                    select(parent)
                record, reason = _automatic_record(survey, variable,
                                                   {**blanks, **selected}, pending)
                if record is None:
                    pending[variable] = reason
                    return
            if record is None:
                pending.setdefault(variable, "outside active scope")
                return
            if record.proposal is not None:
                dependencies = [*store.parents(variable, record.proposal),
                                *proposal_review.approved_inputs(record.attempt)]
                for dependency in dict.fromkeys(dependencies):
                    select(dependency)
            # CHANGED (2026-11-12, saved approved values): a variable with
            # usable saved values is not computed again (_approved_values).
            values, revision = _approved_values(survey, record, store, columns,
                                                values_used, values_computed,
                                                values_notes)
            if revision != record.result_revision:
                raise ExportError("The approved result changed on replay.")
            # CHANGED (2026-10-27, check audit): a stale approval whose replay
            # gives the approved result goes in the do-file, and the report
            # names it with its changed inputs.
            changed = _stale_inputs(record, store)
            if changed:
                stale[variable] = changed
            if record.proposal is not None:
                chosen = store.inputs_for(variable, record.proposal)
                record = ExportRecord(**{**record.__dict__, "inputs": tuple(chosen.pins)})
                store.add(variable, values, record.identity)
                row_key = row_key or tuple(shared_by_name[variable]["scope"]["row_key"])
            selected[variable] = record
        except (ExportError, OSError, ValueError, KeyError, TypeError, run_common.RunError,
                proposal_review.ProposalReviewError, proposal_executor.ProposalExecutionError,
                proposal_runtime.ProposalRuntimeError) as error:
            pending[variable] = f"stale or unavailable inputs: {error}"
        finally:
            visiting.discard(variable)
            finished.add(variable)

    for variable in (template.blocks if only is None else only):
        select(variable)
    return (pending, columns, store, selected, stale, row_key,
            next(iter(shared_by_name.values()), None),
            (values_used, values_computed, values_notes))


def preamble_facts(survey: Path) -> dict[str, Any]:
    """What the preamble step (preamble.py) reads from the saved survey.

    Added (2026-11-12, preamble). "values" holds the approved result column
    of each variable of preamble.VARIABLES that has one, from the selection
    of the export (_select). "rows" is the row count of the assembled data.
    "locals" are the locals of section 1.2, and "name" is the file name of
    the do-file. "shared" is the shared payload of one approved variable,
    for the document list, or None. The values stay in memory. Owner,
    2026-11-12: "The sample size and individual, those are things you can
    get from HHID and PID."."""
    survey = Path(survey).resolve()
    inputs = payload_builder._assembly_inputs(survey)
    _pending, columns, store, selected, _stale, _row_key, shared, _values = _select(
        survey, inputs, template_adapter.Template.from_path(),
        schema_catalog.catalog_scopes(), only=preamble_record.VARIABLES)
    values = {name: list(store.column(name)) for name in preamble_record.VARIABLES
              if name in selected and store.column(name) is not None}
    stata_dir = survey_paths.find_stata_dir(survey)
    locals_ = (setup_locals(template_locals.lines(stata_dir, inputs.dataset.parent)[0])
               if stata_dir is not None else {})
    return {"values": values, "rows": len(next(iter(columns.values()), ())),
            "locals": locals_,
            "name": output_name(locals_, survey)[0] if locals_ else "",
            "shared": shared}


def _export(survey: Path, *, run_dir: Path | None = None,
            saved: Mapping[str, str] | None = None) -> ExportResult:
    folder = _candidate_folder(survey, run_dir)
    inputs = payload_builder._assembly_inputs(survey)
    template = template_adapter.Template.from_path()
    scopes = schema_catalog.catalog_scopes()
    initial_controls = _selection_paths(survey, scopes, inputs, {})
    initial_snapshot = control_snapshot(initial_controls)
    (pending, columns, store, selected, stale, row_key, _shared,
     (values_used, values_computed, values_notes)) = _select(
        survey, inputs, template, scopes)
    _defer_reverse_template_dependencies(selected, pending, template)
    # CHANGED (2026-10-28, readable export): each approved block gets its
    # form in the do-file (_plain_record). The saved approval does not
    # change: the render writes no file. Owner, 2026-10-28: "we would
    # convert those codes into like a readable format".
    form_flags = []
    # CHANGED (2026-11-14, plain do-file): the rename step. Each render reads
    # the new names, and each record holds the renames that it reads.
    copy_names = {name for record in selected.values()
                  for name, _source in _preserved_pairs(record)}
    renames = raw_renames(tuple(columns), template, copy_names)
    for variable, record in list(selected.items()):
        if record.render is not None:
            record = replace(record, render={**record.render, "renames": renames},
                             renames=_used_renames(record, renames))
        record, flag = _plain_record(record, store, dict(saved or {}))
        selected[variable] = record
        if flag:
            form_flags.append(flag)
    records = tuple(selected.values())
    raw_names = tuple(columns)
    # CHANGED (2026-11-12, no source copies): the do-file makes no copy of
    # a source column under a new name, so no name can stop the export
    # (_without_copies). ``aliases`` is empty: the final file holds only the
    # GLD variables, and the Stata check expects no other column.
    # ``read_copies`` holds the names of the copies that a block still
    # reads. They are helpers, and the final keep line drops them.
    records = _without_copies(records, raw_names, template)
    selected = {record.variable: record for record in records}
    aliases: dict[str, str] = {}
    copies = tuple((record.variable, name, source) for record in records
                   for name, source in _preserved_pairs(record))
    read_copies = {name: source for record in records
                   for name, source in _preserved_pairs(record)
                   if (name, source) not in record.left_out}
    helpers: tuple[str, ...] = ()
    stata_dir = survey_paths.find_stata_dir(survey)
    if stata_dir is None:
        raise ExportError("The survey has no raw Data/Stata folder.")
    setup, _prep, _work = template_locals.lines(stata_dir, inputs.dataset.parent)
    locals_ = setup_locals(setup)
    # CHANGED (2026-10-27, check audit): folder names that give no standard
    # GLD file name no longer stop the export. The draft gets a fallback
    # name and the flag, and it has no Programs path. With no path_output,
    # the do-file also creates no output folder. Owner, 2026-10-26: "checks
    # flag, never block".
    name, name_flag = output_name(locals_, survey)
    output = locals_.get("path_output", "")
    output_home = Path(output).parent.parent if output else None
    programs_path = (output_home / "Programs" / name
                     if output_home is not None and not name_flag else None)
    body, body_reason = assembly_body(inputs)
    # CHANGED (2026-10-27, do-file notes): the do-file notes of each
    # variable go into its block. The control snapshot pins each notes file.
    # CHANGED (2026-10-27, do-file notes, check round 1): a variable whose
    # current attempt has a decision gets the notes that the decision keeps
    # (_decided_notes), and only a variable with no decision gets the notes
    # of its notes file. A notes file that holds other notes than the
    # decision does not change the block: report.md flags it
    # (notes_changed). Before, the export read the notes file for every
    # variable, so a note of a reopened card that the person left with no
    # decision went into the old approved block in silence. An automatic
    # card has no talk, so it gets no note.
    # CHANGED (2026-10-27, check audit): the loop variable is "variable".
    # It was "name", so the loop replaced the file name of the do-file with
    # the last template block, for example "laborincome". The draft in Work,
    # its preamble and export.json had that name. Only the Programs path had
    # the GLD name.
    notes, notes_changed = {}, []
    for variable in template.blocks:
        if variable not in scopes["active"]:
            continue
        kept = _decided_notes(survey, variable)
        if kept is None:
            found = _notes(survey, variable)
        else:
            found = kept
            try:
                if _notes(survey, variable) != kept:
                    notes_changed.append(variable)
            except ExportError:
                notes_changed.append(variable)
        if found:
            notes[variable] = found
    text = _compose(template, records, pending, raw_names, setup, body, read_copies, notes,
                    renames=renames)
    output_dirs = ((output_home, output_home / "Data", Path(output))
                   if output_home is not None else ())
    if output_dirs:
        text = text.replace(FINAL_SAVE_MARKER,
                            output_setup(output_dirs) + "\n\n" + FINAL_SAVE_MARKER)
    preamble_end = text.index("/*%%", text.index("/*%%") + 4)
    preamble = text[:preamble_end]
    preamble = preamble.replace("[Name of your do file]", name)
    # CHANGED (2026-10-28, readable export): the field reads "Stata". It read
    # "Stata; version recorded by verification", but no step records the
    # version. Owner, 2026-10-28: "Avoid ai sounding comments or prose."
    preamble = preamble.replace("[Name of your software (STATA) and version]", "Stata")
    preamble = preamble.replace("YYYY-MM-DD", datetime.now(timezone.utc).date().isoformat(), 1)
    for old, value in (("[Country_Name (CCC)]", locals_["country"]),
                       ("[SurveyName]", locals_["survey"]),
                       ("[Year of start of the survey]", locals_["year"])):
        preamble = preamble.replace(old, value)
    # CHANGED (2026-10-28, readable export): the line follows the form of the
    # template, "* Date: [YYYY-MM-DD] - [Description of changes]". It read
    # "* <date>: Exported current approved blocks; see export.json for their
    # source records." Owner, 2026-10-28: "Avoid ai sounding comments or
    # prose."
    preamble = re.sub(r"(<_Version Control_>).*?(</_Version Control_>)",
        lambda m: m[1] + "\n\n* Date: " + datetime.now(timezone.utc).date().isoformat()
        + " - Export of the approved blocks, see export.json\n\n" + m[2],
        preamble, flags=re.S)
    # CHANGED (2026-10-28, readable export): an open field reads "Not filled
    # in". It read "Not populated by exporter".
    # Owner, 2026-10-28: "Avoid ai sounding comments or prose."
    preamble = re.sub(r"\[[^\]\n]*\]", "Not filled in", preamble)
    # CHANGED (2026-11-12, preamble): a survey with a saved preamble
    # (Work/harmonization/preamble.json, preamble.py) gets each field of the
    # record on the line of its tag. A survey with no record keeps the
    # preamble of before. Owner, 2026-11-12: "a stage where it autofills the
    # preamble".
    saved_preamble = preamble_record.load(survey)
    if saved_preamble is not None:
        preamble = preamble_record.write(preamble, saved_preamble)
    text = preamble + text[preamble_end:]
    # CHANGED (2026-10-26, set to missing): a variable set to missing is a
    # decision, as a skip is, so it does not make the candidate a draft.
    decided = {"skipped", "outside active scope", proposal_review.MISSING_REASON}
    status = ("draft" if any(reason not in decided for reason in pending.values())
              else "ready_for_verification")
    harmonization = run_common._harmonization_root(survey)
    _candidate_folder(survey, folder)
    if control_snapshot(initial_controls) != initial_snapshot:
        raise ExportError("A survey decision or input changed while the export was being selected.")
    folder.mkdir(parents=True, exist_ok=False)
    path, manifest_path, report_path = folder / name, folder / "export.json", folder / "report.md"
    control_paths = _selection_paths(survey, scopes, inputs, selected)
    controls = control_snapshot(control_paths)
    if any(controls.get(name) != sha for name, sha in initial_snapshot.items()):
        raise ExportError("A survey decision or input changed while the export was being selected.")
    path.write_text(text, encoding="utf-8")
    manifest = {"schema_version": "1.0", "survey": survey.name, "status": status,
                "candidate": name, "candidate_sha256": run_common._sha256(path),
                "dataset_path": str(inputs.dataset),
                "dataset_sha256": inputs.input_revision["assembled_dataset"]["sha256"],
                "input_revision": inputs.input_revision, "template": dict(template.provenance or {}),
                "control_sha256": controls,
                "programs_path": str(programs_path) if programs_path is not None else None,
                "included": list(selected),
                "pending": pending, "pending_counts": {
                    "skipped": sum(value == "skipped" for value in pending.values()),
                    "deferred": sum(value == "outside active scope" for value in pending.values()),
                    "missing": sum(value == proposal_review.MISSING_REASON
                                   for value in pending.values()),
                    "unresolved": sum(value not in decided for value in pending.values())},
                "preserved_names": aliases, "row_key": list(row_key),
                "records": [_manifest_record(r, harmonization, text) for r in records]}
    # CHANGED (2026-10-27, do-file notes, check round 1): the variables
    # whose notes file holds other notes than their decision keeps, when
    # there are any, so a manifest with none keeps its keys.
    if notes_changed:
        manifest["notes_changed"] = list(notes_changed)
    # CHANGED (2026-10-27, check audit): the stale approvals of the do-file
    # with their changed inputs, when there are any, so a manifest with none
    # keeps its keys.
    stale = {name: stale[name] for name in selected if name in stale}
    if stale:
        manifest["stale"] = stale
    # CHANGED (2026-10-27, check audit): the flag of a fallback name, when
    # there is one, so a manifest with the standard name keeps its keys.
    if name_flag:
        manifest["name_flag"] = name_flag
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report = [f"# {survey.name} do-file export", "", f"Status: **{status}**.", "",
              f"Candidate: `{name}`. Stata verification has not run.", "",
              *([f"## {NAME_HEAD}", "", f"- {name_flag}", ""] if name_flag else []),
              f"Included {len(records)} current approved blocks. Pending variables receive typed missing placeholders.", "",
              "## Included", "", *[f"- {name}" for name in selected], "", "## Pending", "",
              *[f"- {name}: {reason}" for name, reason in pending.items()], "",
              *([f"## {NOTES_CHANGED_HEAD}", "",
                 *[f"- {name}: {NOTES_CHANGED}" for name in notes_changed], ""]
                if notes_changed else []),
              *([f"## {STALE_HEAD}", "",
                 *[f"- {name}: " + STALE_LINE.format(inputs=", ".join(inputs))
                   for name, inputs in stale.items()], ""]
                if stale else []),
              *_form_report(records, form_flags),
              *([_copies_line(copies), ""] if copies else []),
              *([f"The assembly part opens the saved assembled.dta, because {body_reason}.", ""] if body_reason else []),
              "The survey setup and compact assembly precede the approved blocks. The pinned template's final cleanup and save follow them."]
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    return ExportResult(path, report_path, manifest_path, tuple(selected), pending, status,
                        survey, inputs.dataset, programs_path, records, raw_names, aliases,
                        row_key, inputs.plan, control_paths, output_dirs,
                        tuple(notes_changed),
                        {name: tuple(inputs) for name, inputs in stale.items()},
                        name_flag=name_flag, form_flags=tuple(form_flags),
                        helpers=helpers, copies=copies, renamed=tuple(renames.items()),
                        values_used=tuple(values_used),
                        values_computed=tuple(values_computed),
                        values_notes=tuple(values_notes))


def _manifest_record(record: ExportRecord, harmonization: Path, text: str) -> dict:
    """The export.json record of one approved block.

    CHANGED (2026-10-28, readable export): the record also holds the form
    of the block in the do-file ("plain" or "saved"), the reason of a saved
    block (form_reason) and the sha256 of the block in the do-file, from its
    open tag to its close tag (dofile_block_sha256). block_sha256 is still
    the sha256 of rendered-block.do of the approval.
    Owner, 2026-10-28: "we would convert those codes into like
    a readable format".
    """
    item = {"variable": record.variable,
            "attempt": str(record.attempt.relative_to(harmonization)),
            "result_revision": record.result_revision,
            "approval_sha256": run_common._sha256(record.attempt / "approval.json"),
            "block_sha256": run_common._sha256(record.attempt / "rendered-block.do"),
            "form": record.form,
            "dofile_block_sha256": _block_sha256(text, record.variable)}
    if record.form in (FORM_SAVED, FORM_HELPER):
        item["form_reason"] = record.form_reason
    # CHANGED (2026-11-12, no source copies): the copies of source columns
    # whose line the do-file leaves out of this block, with the reason. So
    # a saved block that the do-file writes with no such line says so:
    # block_sha256 is the saved block, and dofile_block_sha256 is the block
    # of the do-file. A block with no such line keeps its keys.
    if record.left_out:
        item["copies_left_out"] = [{"name": name, "source_id": source}
                                   for name, source in record.left_out]
        item["copies_left_out_reason"] = COPIES_REASON
    return item


def _form_report(records: tuple[ExportRecord, ...], flags: list[str]) -> list[str]:
    """The report.md section of the plain form: the count of each form and
    each flag line (Added 2026-10-28, readable export)."""
    plain = sum(record.form == FORM_PLAIN for record in records)
    helper = sum(record.form == FORM_HELPER for record in records)
    saved = len(records) - plain - helper
    kept = ("1 block keeps" if saved == 1 else f"{saved} blocks keep")
    lines = [f"## {FORM_HEAD}", "",
             FORM_LINE.format(plain=plain, helper=helper, saved=kept), ""]
    if flags:
        lines += [*[f"- {flag}" for flag in flags], ""]
    return lines

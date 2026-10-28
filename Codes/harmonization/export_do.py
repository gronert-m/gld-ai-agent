"""Build a reviewable GLD do-file from the current saved approvals.

Export reads existing artifacts only. It neither requests proposals nor publishes
into Programs; Stata verification and publication belong to export_verify.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any, Mapping
from uuid import uuid4

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent / "assembly", HERE.parent / "readiness"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import approved_columns
import assembly
import code_cards
import constructions
import payload_builder
import proposal_executor
import proposal_review
import proposal_runtime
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


class ExportError(RuntimeError):
    """The saved survey cannot safely produce an export candidate."""


@dataclass(frozen=True)
class ExportRecord:
    variable: str
    attempt: Path
    payload: Any
    section: str
    proposal: dict | None
    identity: dict
    block: str
    result_revision: str
    inputs: tuple[str, ...] = ()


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
    return ExportRecord(variable, attempt, payload, shared["section"], proposal,
                        identity, text, identity["result_revision"]), shared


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
                "formula_sha256": rule["formula_sha256"], "provenance": rule["provenance"]}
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
    if text != code_cards.template_block(variable):
        raise ExportError("The automatic block differs from its pinned formula.")
    identity = {**parent.identity, "result_revision": result["result_revision"]}
    return ExportRecord(variable, folder, None, "", None, identity, text,
                        result["result_revision"], (parent.variable,)), None


def _replay_record(survey: Path, record: ExportRecord,
                   store: approved_columns.ApprovedColumns, columns: dict):
    if record.proposal is None:
        rule = code_cards.trusted_record(record.variable)
        parent = store.column(rule["parents"][0])
        if parent is None:
            raise ExportError("The automatic parent is missing.")
        values = constructions.automatic_values(record.variable, parent, rule["formula"])
        revision = proposal_executor._result_revision(values, record.variable)
        return values, revision
    missing = store.missing(record.variable, record.proposal)
    if missing:
        raise ExportError("Missing approved inputs: " + ", ".join(missing))
    # CHANGED (2026-10-27, check audit): the pin test is gone. It refused an
    # approval that used an earlier result of a parent (a stale approval,
    # decision D4) before any replay, so the do-file stayed a draft, also
    # when the replay gives the approved result. The callers keep the result
    # test, and the report lists each stale approval (_stale_inputs). Owner,
    # 2026-10-26: "Stop being so anal."
    return approved_columns.replay(survey, record.payload, record.attempt,
                                   store=store, section=record.section,
                                   column_loader=lambda: columns)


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
        values, revision = _replay_record(result.survey, record, store, columns)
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
    words = MISSING_WORDS if reason == proposal_review.MISSING_REASON else reason
    return _with_notes("\n".join([f"*<_{variable}_>", f"\t* Export placeholder: {words}.",
                                  f"\tcapture drop {variable}",
                                  f"\tgen {kind} {variable} = {missing}", *labels,
                                  f"*</_{variable}_>"]),
                       list(notes or []), "\t", after=2)


def _preservations(records: tuple[ExportRecord, ...], raw: tuple[str, ...],
                   template: template_adapter.Template) -> dict[str, str]:
    result = {}
    for record in records:
        entries = (record.proposal or {}).get("preserve_and_compare", {}).get("preserved_names", [])
        for entry in entries:
            name, source = entry["name"], entry["source_id"]
            if name in raw or name in template.blocks or name in result:
                raise ExportError("Preserved source aliases collide across approved blocks: " + name)
            result[name] = source
    return result


def _raw_labels(template):
    """Move conflicting raw label definitions aside without relabeling sources."""
    names = sorted(set(re.findall(r"(?m)^\s*(?:label|la)\s+(?:define|de)\s+(\w+)",
                                   template.text)))
    return ["* Preserve raw value labels before the GLD label definitions.",
            "foreach gld_export_label in " + " ".join(names) + " {",
            "    capture label list `gld_export_label'",
            "    if _rc == 0 {",
            "        tempname gld_export_saved_label",
            "        label copy `gld_export_label' `gld_export_saved_label'",
            "        foreach gld_export_var of varlist _all {",
            "            local gld_export_attached : value label `gld_export_var'",
            '            if "`gld_export_attached\'" == "`gld_export_label\'" {',
            "                label values `gld_export_var' `gld_export_saved_label'",
            "            }", "        }", "        label drop `gld_export_label'",
            "    }", "}"]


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


def _compose(template, records, pending, columns, setup, assembly_body, aliases,
             notes=None):
    """CHANGED (2026-10-27, do-file notes): ``notes`` maps a variable to its
    do-file notes. Each block of the variable gets them: an approved block
    after its open tag, and a placeholder after its placeholder line."""
    notes = notes or {}
    selected = {record.variable: record for record in records}
    collisions = set(columns).intersection(template.blocks)
    raw_locals = {name: f"gld_export_raw_{i}" for i, name in enumerate(sorted(collisions))}
    clone_lines = _raw_labels(template)

    for name, local in raw_locals.items():
        clone_lines += [f"tempvar {local}", f"clonevar `{local}' = {name}"]
    replacements = []
    for name, block in template.blocks.items():
        record = selected.get(name)
        if record is None:
            text = _placeholder(template, name, pending[name], notes.get(name))
        else:
            before, after = [], []
            if record.proposal is None:
                if name in columns:
                    before.append(f"drop {name}")
            else:
                # Every proposal originally ran on the assembly with its approved
                # inputs overlaid. Restore raw inputs temporarily when an earlier
                # template block has already replaced their names.
                raw_sources = {source["id"] for source in record.proposal.get("sources", [])
                               if source.get("kind") != "derived_source"}
                raw_sources.update(entry["source_id"] for entry in
                    record.proposal.get("preserve_and_compare", {}).get("preserved_names", []))
                for source in sorted((raw_sources & collisions) - set(record.inputs) - {name}):
                    local = raw_locals[source]
                    saved = f"gld_export_hold_{len(before)}"
                    before += [f"tempvar {saved}", f"clonevar `{saved}' = {source}",
                               f"drop {source}", f"clonevar {source} = `{local}'"]
                    after += [f"drop {source}", f"rename `{saved}' {source}"]
                if name in collisions:
                    before += [f"capture drop {name}", f"clonevar {name} = `{raw_locals[name]}'"]
            text = "\n".join([*before, _tagged_notes(record.block.rstrip(), name,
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
            + "\n".join(clone_lines) + "\n\n" + text[end:])
    # The runtime deliberately leaves this optional correction pending until
    # both age inputs are approved; a Stata missing threshold sorts above age.
    if not {"age", "ed_mod_age"}.issubset(selected):
        pattern = r"(\*<_% Correction min age_>)(.*?)(\*</_% Correction min age_>)"
        def pending_age(match):
            if 'local ed_vars ' in match[2]:
                return match[1] + "\n* Education-age correction awaits approved age and ed_mod_age.\n" + match[3]
            return match[0]
        text = re.sub(pattern, pending_age, text, flags=re.S)
    suffix = "" if not aliases else " " + " ".join(aliases)
    text, count = re.subn(r"(?m)^([ \t]*keep countrycode [^\n]+)$",
                         lambda m: FINAL_KEEP_MARKER + "\n" + m[1] + suffix, text)
    if count != 1:
        raise ExportError("The pinned template has no unique final keep command.")
    text = re.sub(r"(?m)^([ \t]*order countrycode [^\n]+)$", lambda m: m[1] + suffix, text)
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


def export_survey(survey: Path, *, run_dir: Path | None = None) -> ExportResult:
    """Write a fresh candidate from current decisions, retaining earlier runs.

    ``run_dir`` is the exact new iteration directory, for example
    ``<Work>/harmonization/full-test-run/<run-id>/iteration-001``. Omitting
    it starts a new run at iteration-001. Existing directories are refused.
    """
    survey = Path(survey).resolve()
    try:
        return _export(survey, run_dir=run_dir)
    except ExportError:
        raise
    except (OSError, ValueError, KeyError, TypeError, run_common.RunError,
            proposal_review.ProposalReviewError, proposal_runtime.ProposalRuntimeError) as error:
        raise ExportError(f"Export could not read the saved survey ({type(error).__name__}): {error}") from error


def _export(survey: Path, *, run_dir: Path | None = None) -> ExportResult:
    folder = _candidate_folder(survey, run_dir)
    inputs = payload_builder._assembly_inputs(survey)
    template = template_adapter.Template.from_path()
    scopes = schema_catalog.catalog_scopes()
    initial_controls = _selection_paths(survey, scopes, inputs, {})
    initial_snapshot = control_snapshot(initial_controls)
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
    store = approved_columns.ApprovedColumns()
    selected = {}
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
            values, revision = _replay_record(survey, record, store, columns)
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

    for variable in template.blocks:
        select(variable)
    _defer_reverse_template_dependencies(selected, pending, template)
    records = tuple(selected.values())
    raw_names = tuple(columns)
    aliases = _preservations(records, raw_names, template)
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
    body = assembly.compact_assembly(inputs.plan)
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
    text = _compose(template, records, pending, raw_names, setup, body, aliases, notes)
    output_dirs = ((output_home, output_home / "Data", Path(output))
                   if output_home is not None else ())
    if output_dirs:
        text = text.replace(FINAL_SAVE_MARKER,
                            output_setup(output_dirs) + "\n\n" + FINAL_SAVE_MARKER)
    preamble_end = text.index("/*%%", text.index("/*%%") + 4)
    preamble = text[:preamble_end]
    preamble = preamble.replace("[Name of your do file]", name)
    preamble = preamble.replace("[Name of your software (STATA) and version]", "Stata; version recorded by verification")
    preamble = preamble.replace("YYYY-MM-DD", datetime.now(timezone.utc).date().isoformat(), 1)
    for old, value in (("[Country_Name (CCC)]", locals_["country"]),
                       ("[SurveyName]", locals_["survey"]),
                       ("[Year of start of the survey]", locals_["year"])):
        preamble = preamble.replace(old, value)
    preamble = re.sub(r"(<_Version Control_>).*?(</_Version Control_>)",
        lambda m: m[1] + "\n\n* " + datetime.now(timezone.utc).date().isoformat()
        + ": Exported current approved blocks; see export.json for their source records.\n\n" + m[2],
        preamble, flags=re.S)
    preamble = re.sub(r"\[[^\]\n]*\]", "Not populated by exporter", preamble)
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
                "records": [{"variable": r.variable,
                             "attempt": str(r.attempt.relative_to(harmonization)),
                             "result_revision": r.result_revision,
                             "approval_sha256": run_common._sha256(r.attempt / "approval.json"),
                             "block_sha256": run_common._sha256(r.attempt / "rendered-block.do")}
                            for r in records]}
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
              "The survey setup and compact assembly precede the approved blocks. The pinned template's final cleanup and save follow them."]
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    return ExportResult(path, report_path, manifest_path, tuple(selected), pending, status,
                        survey, inputs.dataset, programs_path, records, raw_names, aliases,
                        row_key, inputs.plan, control_paths, output_dirs,
                        tuple(notes_changed),
                        {name: tuple(inputs) for name, inputs in stale.items()},
                        name_flag=name_flag)

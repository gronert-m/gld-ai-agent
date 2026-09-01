"""Return blocking conditions for one document-review batch.

A blocking condition is a contract-defined reason a file needs human review or
the whole batch must stop. This module creates the consolidated blocking result
in the nine-stage docreview pipeline: intake, readability, handover, classify,
assemble, blocking, decide, review, filing.

The result records file-level conditions, batch-level conditions, the trigger
for each batch condition, and whether filing must halt. The decision stage uses
the file-level conditions for each recommendation; the review stage writes the
batch stop to the audit; the filing stage receives only ``halt`` and never moves
files when a batch-level stop was raised.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from contracts import Contracts
from handover import parse_folder_year
from intake import IntakeManifest, QUESTIONNAIRES, TECHNICAL


@dataclass
class BlockingResult:
    """All file-level and batch-level conditions raised for one batch.

    ``per_file`` maps every intake filename to its conditions. ``batch`` lists
    conditions that affect the whole run, while ``batch_triggers`` preserves the
    filenames or target names that caused those conditions for the audit trail.
    ``halt`` is true when any raised condition has the contract action
    ``block_batch``.
    """

    per_file: dict[str, list[str]] = field(default_factory=dict)
    batch: list[str] = field(default_factory=list)
    halt: bool = False
    batch_triggers: dict[str, list[str]] = field(default_factory=dict)


def _dest_rel(destination: str | None) -> str | None:
    """Return the manifest key for an allowed destination, or ``None``.

    Callers may provide a bare folder name or a path ending in that name. The
    normalized key is used to find files already present in the destination.
    """
    if destination is None:
        return None
    name = destination.split("/")[-1]
    if name == "Questionnaires":
        return QUESTIONNAIRES
    if name == "Technical":
        return TECHNICAL
    return None


def evaluate(
    manifest: IntakeManifest,
    classify_results: dict[str, Any],
    proposed: dict[str, Any],
    contracts: Contracts,
) -> BlockingResult:
    """Return every contract-defined blocking condition raised for the batch.

    ``classify_results`` contains the normalized answer and its model/schema
    flags for each file. ``proposed`` contains the deterministic naming output:
        {
          'final_names': {file_name: final_name | None},
          'destinations': {file_name: 'Questionnaires'|'Technical'|None},
          'collisions':   [{'name', 'files'}],  # from resolve_batch
          'checks':       {file_name: CheckResult},
        }

    Conditions are de-duplicated and returned in stable order. Their actions
    come from ``contracts``; this function records policy outcomes but does not
    decide whether an individual file should be filed, render the audit, or move
    any files.
    """
    # Read the assemble-stage output as a batch. Duplicate targets and existing
    # filed names can be detected only after all final names and destinations are
    # known together.
    final_names: dict[str, str | None] = proposed.get("final_names", {})
    destinations: dict[str, str | None] = proposed.get("destinations", {})
    collisions: list[dict[str, Any]] = proposed.get("collisions", [])
    checks: dict[str, Any] = proposed.get("checks", {})

    # Start with an entry for every intake file so downstream code can distinguish
    # a clean file from a file omitted from evaluation.
    per_file: dict[str, list[str]] = {rec.name: [] for rec in manifest.files}
    batch: list[str] = []
    batch_triggers: dict[str, list[str]] = {}

    # Conditions may be detected by more than one source. These helpers keep one
    # copy of each code and retain every distinct trigger for the audit.
    def add_file(name: str, code: str) -> None:
        codes = per_file.setdefault(name, [])
        if code not in codes:
            codes.append(code)

    def add_batch(code: str, trigger: str | None = None) -> None:
        if code not in batch:
            batch.append(code)
        if trigger is not None:
            batch_triggers.setdefault(code, [])
            if trigger not in batch_triggers[code]:
                batch_triggers[code].append(trigger)

    # Bring forward flags raised during classification, including unreadable
    # files, model-reported concerns, and schema failures. A flag whose contract
    # action is ``block_batch`` also becomes a batch condition.
    for name, result in classify_results.items():
        for code in getattr(result, "blocking_flags", []):
            add_file(name, code)
            if contracts.blocking_action(code) == "block_batch":
                add_batch(code, name)

    # Derive contract conditions visible in the normalized classifier answer.
    # This keeps safety checks independent of whether the model volunteers the
    # corresponding flag; duplicate flags collapse to one condition.
    for name, result in classify_results.items():
        candidate = getattr(result, "primary_candidate", None)
        outcome = getattr(getattr(result, "review_case", None), "assessment_outcome", None)

        # Record why an unknown classification needs review, even when the model
        # returned the type without also returning its matching blocking flag.
        if outcome == "unknown":
            add_file(name, "classified_unknown")

        # Prefixed types need descriptive text after the prefix. ``other`` is an
        # escape hatch for uncategorized documents and its assigned ``Other-##``
        # number supplies that detail.
        if (
            candidate is not None
            and getattr(candidate, "document_genre", None) != "other"
            and contracts.has_classification_prefix(
                getattr(candidate, "document_genre", None),
                getattr(candidate, "reporting_frequency", "not_applicable"),
                getattr(candidate, "classification_domain", "not_applicable"),
                getattr(candidate, "classification_standard", "not_applicable"),
            )
            and not (getattr(candidate, "descriptor", None) or "").strip()
        ):
            add_file(name, "descriptor_undeterminable")

        # Compare the model's survey-ID echo with intake's folder-derived ID.
        # The manifest still controls naming, but a mismatch signals that the
        # document may belong to another survey.
        echoed = getattr(result, "survey_identifier", None)
        if echoed and manifest.survey_id and echoed != manifest.survey_id:
            add_file(name, "file_unrelated_to_survey")

    # Catch documents from the wrong survey round by comparing the year stated
    # in the document with the folder year withheld from the model. The contract
    # decides whether a mismatch affects one file or halts the full batch.
    folder_year = parse_folder_year(manifest.survey_id)
    if folder_year is not None:
        for name, result in classify_results.items():
            stated = getattr(result, "document_year_stated", None)
            if stated is None:
                continue
            try:
                stated_year = int(stated)
            except (TypeError, ValueError):
                # Invalid year types are already covered by schema validation, so
                # they cannot support a separate mismatch finding.
                continue
            if stated_year == folder_year:
                continue
            add_file(name, "document_year_mismatch")
            if contracts.blocking_action("document_year_mismatch") == "block_batch":
                add_batch("document_year_mismatch", name)

    # A malformed survey folder cannot supply a trusted naming prefix. Attach the
    # condition to every intake file so none can be filed under an invented ID.
    if not manifest.survey_identifier_ok:
        for rec in manifest.files:
            add_file(rec.name, "survey_identifier_unparseable")

    # Reject destinations outside the contract's filing folders before any path
    # reaches the write stage.
    for name, dest in destinations.items():
        if dest is not None and dest not in contracts.destinations():
            add_file(name, "destination_outside_allowed")

    # A duplicate target within this batch would make two source files compete
    # for one name. Mark every source involved and record the target name as the
    # batch trigger.
    for collision in collisions:
        for name in collision.get("files", []):
            add_file(name, "duplicate_proposed_filename")
        add_batch("duplicate_proposed_filename", trigger=collision.get("name"))

    # Compare each proposed target with the intake inventory of already filed
    # names. Existing targets halt the batch because filing never overwrites.
    for name, final in final_names.items():
        if not final:
            continue
        dest_rel = _dest_rel(destinations.get(name))
        if dest_rel is None:
            continue
        existing = manifest.subfolder_files.get(dest_rel, [])
        if final in existing:
            add_file(name, "target_filename_exists")
            add_batch("target_filename_exists", trigger=name)

    # Protect the mandatory provenance ReadMe, which documents where the survey
    # data came from. Its absence is a batch condition; if a same-named loose
    # file enters intake, also ensure it cannot be renamed.
    readme = contracts.readme_filename()
    if not manifest.readme_present:
        add_batch("readme_missing", trigger=readme)
    for name, final in final_names.items():
        if name == readme and final and final != readme:
            add_file(name, "readme_would_be_renamed")
            add_batch("readme_would_be_renamed", trigger=name)

    # A master/harmonized conflict cannot be evaluated until a later workstream
    # adds the copy step that creates both sides of that comparison.
    # TODO(Workstream 3+): add ``master_harmonized_conflict`` with that write path.

    # Derive the run-level stop independently of per-file recommendations. Scan
    # every raised code so a contract action changed to ``block_batch`` is
    # honored even when the condition was first recorded only on a file.
    all_codes = set(batch)
    for codes in per_file.values():
        all_codes.update(codes)
    halt = any(contracts.blocking_action(code) == "block_batch" for code in all_codes)

    # Sort condition lists so review and audit output remain deterministic.
    for name in per_file:
        per_file[name] = sorted(per_file[name])
    batch = sorted(batch)

    return BlockingResult(per_file=per_file, batch=batch, halt=halt, batch_triggers=batch_triggers)

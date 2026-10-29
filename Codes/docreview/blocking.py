"""Step 2.5 - Blocking evaluator.

Produces the code-raised and batch-level blocking conditions that the model
cannot see, and folds in the per-file model/schema/id conditions so the decision
gate sees ONE list of codes per file. Every code is tagged by its action via
``contracts.blocking_action``; ``halt`` is True when any ``block_batch`` code
fired anywhere in the batch.

Several conditions are raised HERE rather than trusted to the model, because a
frozen contract states them and they are decidable from the answer alone:
``classified_unknown``, ``descriptor_undeterminable`` and
``file_unrelated_to_survey``. The model may volunteer the same codes; the codes
de-duplicate, so agreeing costs nothing and staying silent costs nothing either.

One condition is computed here and nowhere else: ``document_year_mismatch``.
The model reads the year the document states about itself and never sees the
folder year, so only this module holds both halves of that comparison.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from contracts import Contracts
from handover import parse_folder_year
from intake import IntakeManifest, QUESTIONNAIRES, TECHNICAL


@dataclass
class BlockingResult:
    per_file: dict[str, list[str]] = field(default_factory=dict)
    batch: list[str] = field(default_factory=list)
    halt: bool = False
    # Which file, if any, triggered each batch-level code (for the audit trail).
    batch_triggers: dict[str, list[str]] = field(default_factory=dict)
    # Codes that WOULD have fired but were suppressed by a deterministic
    # exception, per file: [{"code": ..., "why": ...}]. Today the only
    # exception is name_already_aligned on descriptor_undeterminable. The
    # record is what lets a reviewer see why the code did not fire.
    suppressed_per_file: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    # Added 2026-10-27 (check audit): the codes whose contract action is
    # "flag", per file and for the batch. A flag code is shown on the screen
    # and in the doc record. It holds no file and stops no batch, so it is
    # never in per_file or batch. The owner: "checks flag, never block".
    flags_per_file: dict[str, list[str]] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)


def _dest_rel(destination: str | None) -> str | None:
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
    """Evaluate all blocking conditions.

    ``proposed`` carries the deterministic naming outputs:
        {
          'final_names': {file_name: final_name | None},
          'destinations': {file_name: 'Questionnaires'|'Technical'|None},
          'collisions':   [{'name', 'files'}],  # from resolve_batch
          'checks':       {file_name: CheckResult},
          'name_already_aligned': {file_name: bool},  # optional
        }
    """
    final_names: dict[str, str | None] = proposed.get("final_names", {})
    destinations: dict[str, str | None] = proposed.get("destinations", {})
    collisions: list[dict[str, Any]] = proposed.get("collisions", [])
    checks: dict[str, Any] = proposed.get("checks", {})
    # {file_name: True} for files whose ORIGINAL name already follows the
    # GFFS for their classified type (assemble.name_already_aligned). For
    # such a file the kept name IS the descriptor, so a null model
    # descriptor is not a finding. This is a deterministic exception,
    # documented here and in the CHANGELOG, never in the prompt: a prompt
    # edit bumps prompt_version and would invalidate the answer cache.
    aligned: dict[str, bool] = proposed.get("name_already_aligned", {})

    per_file: dict[str, list[str]] = {rec.name: [] for rec in manifest.files}
    batch: list[str] = []
    batch_triggers: dict[str, list[str]] = {}
    suppressed_per_file: dict[str, list[dict[str, str]]] = {}
    flags_per_file: dict[str, list[str]] = {}
    flags: list[str] = []

    def action_of(code: str) -> str:
        try:
            return contracts.blocking_action(code)
        except Exception:  # noqa: BLE001 - an unknown code holds its file
            return "route_to_human_review"

    def add_file(name: str, code: str) -> None:
        # CHANGED (2026-10-27, check audit): a code whose action is "flag"
        # goes to flags_per_file, so it does not hold the file.
        target = flags_per_file if action_of(code) == "flag" else per_file
        codes = target.setdefault(name, [])
        if code not in codes:
            codes.append(code)

    def suppress(name: str, code: str) -> None:
        entries = suppressed_per_file.setdefault(name, [])
        if not any(e.get("code") == code for e in entries):
            entries.append({"code": code, "why": "name_already_aligned"})

    def add_batch(code: str, trigger: str | None = None) -> None:
        # CHANGED (2026-10-27, check audit): only a block_batch code stops
        # the batch. A flag code is a batch flag, and a per-file code is not
        # a batch code at all. Before, the duplicate name, the target name
        # and the missing ReadMe always went into the batch list.
        action = action_of(code)
        if action == "flag":
            if code not in flags:
                flags.append(code)
            return
        if action != "block_batch":
            return
        if code not in batch:
            batch.append(code)
        if trigger is not None:
            batch_triggers.setdefault(code, [])
            if trigger not in batch_triggers[code]:
                batch_triggers[code].append(trigger)

    # --- per-file model / schema / short-circuit flags (from 2.3) --------
    for name, result in classify_results.items():
        for code in getattr(result, "blocking_flags", []):
            # One rule covers BOTH sources of descriptor_undeterminable:
            # this branch filters the model-volunteered flag, the branch
            # below skips the code-raised one, and the suppression is
            # recorded either way.
            if code == "descriptor_undeterminable" and aligned.get(name):
                suppress(name, code)
                continue
            add_file(name, code)
            # schema_validation_failed carries a block_batch action.
            if contracts.blocking_action(code) == "block_batch":
                add_batch(code, name)

    # --- code-raised per-file conditions the model may not volunteer -----
    # Each of these is stated by a frozen contract and is decidable from the
    # answer alone, so the deterministic layer raises it rather than trusting
    # the model to flag itself. The model MAY also raise them; add_file
    # de-duplicates, so a volunteered flag and a code-raised one are one entry.
    for name, result in classify_results.items():
        type_code = getattr(result, "type_code", None)

        # classified_unknown: blocking_conditions.yaml defines it as "the file
        # is classified as Unknown because its purpose cannot be determined".
        # Without this, an Unknown file still routes to a human (the name checks
        # fail), but the review table and the audit record no REASON, which is
        # the one thing the reviewer needs.
        if type_code == "unknown":
            add_file(name, "classified_unknown")

        # descriptor_undeterminable: the schema says outright that "a required
        # descriptor that cannot be found maps to the blocking condition
        # descriptor_undeterminable", and gffs_folder_schema requires free text
        # after the prefix. A null descriptor on a prefixed type assembles to
        # GEO_2024_LFS_AR- , which passes the well-formed pattern and files
        # itself. 'other' is excluded: its Other-## number IS the detail part
        # and it never takes a descriptor.
        if (
            type_code
            and type_code != "other"
            and contracts.has_prefix(type_code)
            and not (getattr(result, "descriptor", None) or "").strip()
        ):
            # Descriptor rescue: for a name-aligned file the kept name IS
            # the descriptor. The name the NSO shipped is evidence enough
            # to keep it. The certainty gate is untouched: a high-risk
            # aligned file on "review" certainty still routes to a person.
            if aligned.get(name):
                suppress(name, "descriptor_undeterminable")
            else:
                add_file(name, "descriptor_undeterminable")

        # file_unrelated_to_survey: the schema requires the model to ECHO the
        # folder's survey identifier back and says it "must not invent or change
        # it". Deterministic code builds the filename from the manifest, so a
        # wrong echo can never reach a filename - but it is a free, high-signal
        # symptom that the model was reading a different survey's document, and
        # throwing it away wastes the only cross-check the echo can buy.
        echoed = getattr(result, "survey_identifier", None)
        if echoed and manifest.survey_id and echoed != manifest.survey_id:
            add_file(name, "file_unrelated_to_survey")

    # --- document year mismatch (the wrong-round trap) ------------------
    # The model reports the year the DOCUMENT states about itself, never the
    # folder year (the folder year is deliberately withheld from it, see
    # handover.model_context). Here, and only here, the two meet.
    #
    # This is the failure nothing else catches: a statistics office reuses the
    # same questionnaire for years, someone hands us the 2019 form for the 2023
    # round, and the filename takes the FOLDER year - so the wrong instrument
    # gets a perfectly correct-looking name and is never questioned again.
    #
    # The action is read from the contract, not decided here. CHANGED
    # (2026-10-27, check audit): the contract said route_to_human_review, and
    # the file waited for a person. It says flag now: the file is filed under
    # the folder year, and the screen and the doc record say "the document
    # says <year>". If that ever becomes block_batch, the branch below picks
    # it up without an edit.
    folder_year = parse_folder_year(manifest.survey_id)
    if folder_year is not None:
        for name, result in classify_results.items():
            stated = getattr(result, "document_year_stated", None)
            if stated is None:
                continue
            try:
                stated_year = int(stated)
            except (TypeError, ValueError):
                # The schema constrains this to integer-or-null, so a
                # non-integer means the object never passed validation and
                # schema_validation_failed already fired. Nothing to add.
                continue
            if stated_year == folder_year:
                continue
            add_file(name, "document_year_mismatch")
            if contracts.blocking_action("document_year_mismatch") == "block_batch":
                add_batch("document_year_mismatch", name)

    # --- survey identifier unparseable (route_to_human, no halt) ---------
    if not manifest.survey_identifier_ok:
        for rec in manifest.files:
            add_file(rec.name, "survey_identifier_unparseable")

    # --- destination outside allowed (route_to_human) -------------------
    for name, dest in destinations.items():
        if dest is not None and dest not in contracts.destinations():
            add_file(name, "destination_outside_allowed")

    # --- duplicate proposed filename (the contract decides) --------------
    # CHANGED (2026-10-27, check audit): the contract action was block_batch,
    # and no file was filed. It is route_to_human_review now: only the files
    # that collide wait, and add_batch adds nothing for it.
    for collision in collisions:
        for name in collision.get("files", []):
            add_file(name, "duplicate_proposed_filename")
        add_batch("duplicate_proposed_filename", trigger=collision.get("name"))

    # --- target filename exists (the contract decides) ------------------
    # CHANGED (2026-10-27, check audit): route_to_human_review now, as for
    # the duplicate name. The file that is there is never overwritten.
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

    # --- ReadMe checks (the contract decides) ---------------------------
    # CHANGED (2026-10-27, check audit): readme_missing is a flag now, and
    # the other documents are filed. readme_would_be_renamed stays
    # block_batch: the protected ReadMe is never renamed.
    readme = contracts.readme_filename()
    # Missing means missing. A ReadMe at the top of Doc, or in the wrong
    # subfolder, is not missing: it exists, it is never renamed, and filing
    # moves it to Doc/Technical under its own name in this same run.
    # Blocking the batch over it used to stop every other document too, and
    # sent a person off to write a file the folder already had.
    if manifest.readme_location is None:
        add_batch("readme_missing", trigger=readme)
    # Hook: the mandatory ReadMe must never be renamed. It is never part of the
    # intake set in WS2 (it lives in Doc/Technical), but guard the case where a
    # ReadMe-named file sits directly in Doc/ and would be given a new name.
    for name, final in final_names.items():
        if name == readme and final and final != readme:
            add_file(name, "readme_would_be_renamed")
            add_batch("readme_would_be_renamed", trigger=name)

    # --- master/harmonized conflict (block_batch) -----------------------
    # TODO(Workstream 3+): there is no copy step in WS2, so this cannot be
    # computed here without fabricating it. The hook is intentionally left
    # inert until the write path exists.

    # --- halt if any block_batch code fired anywhere --------------------
    all_codes = set(batch)
    for codes in per_file.values():
        all_codes.update(codes)
    halt = any(contracts.blocking_action(code) == "block_batch" for code in all_codes)

    # stable ordering
    for name in per_file:
        per_file[name] = sorted(per_file[name])
    for name in flags_per_file:
        flags_per_file[name] = sorted(flags_per_file[name])
    batch = sorted(batch)

    return BlockingResult(
        per_file=per_file,
        batch=batch,
        halt=halt,
        batch_triggers=batch_triggers,
        suppressed_per_file=suppressed_per_file,
        flags_per_file=flags_per_file,
        flags=sorted(flags),
    )

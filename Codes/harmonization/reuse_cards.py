"""The reused cards of the harmonization run: code builds the card of a
variable from the reuse plan of harmonize-compare.

Added (2026-10-07, harmonize-compare, part B). The owner's go-ahead,
2026-10-06: "it only needs the one that are not recyclable, and it creates
the variable cards built by the harmonization from there". The skeptic's
verdict limits the reused cards to the closed forms of compare_translate
(a constant, a copy, or a recode or a chain of one raw input, with a scope
that reads only GLD variables), behind the fidelity gate of compare_gate.

The plan is <Work>/harmonization/reuse/plan.json of the survey. With no plan
file, nothing here runs, and the run is the run of before.

For each agent, after the code attempts and before the pre-pass
(section_run.run_agent), ``build_attempts`` writes one attempt with the
origin ``reused`` for each variable of the agent whose plan entry has the
card source ``code`` and that has no current attempt. The attempt holds a
normal proposal: code_built.proposal_frame with the parts of the draft
(compare_translate.proposal_parts) and the assembled column of the new raw
name. It validates like any proposal (code_built.write_code_attempt). The
run then executes, checks and shows it like any card. A reused card has the
keys [a] [s] [k] [c]; [s] opens the conversation with the agent (paid, as on
any card).

A variable whose card code cannot build gets no attempt. It goes to its
agent as before, and the run says why in one line. The reasons: the plan is
out of date, the assembled data has no column with the new raw name, a GLD
variable of the scope has no approved result, or the proposal does not
validate.

A plan is current when the sha256 of each raw file of the new year and of
the reference do-file match the plan. Else the run says "The reuse plan is
out of date. Run harmonize-compare again." once, and builds no reused card.

CHANGED (2026-10-22, reuse review fix): that rule is for the free plan of
--local. A plan with a paid assessment follows its files: a changed input
gives one flag line, a flag in the REUSE block of each variable that cites
the input, and no code card for that variable. The plan still loads.
"""
from __future__ import annotations

import hashlib
import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import code_built
import compare_translate
import proposal_executor
import proposal_review
import proposal_transport
import questionnaire_extract
import run_common
import schema_catalog

REUSED = proposal_review.REUSED
PLAN_SCHEMA = "gld-reuse-plan/1"
REUSE_DIRNAME = "reuse"
PLAN_NAME = "plan.json"
STALE_LINE = "The reuse plan is out of date. Run harmonize-compare again."
UNREADABLE_LINE = ("The reuse plan cannot be read. Run harmonize-compare "
                   "again.")
# Added (2026-10-22, reuse review fix): the LOGIC line of the unresolved
# card of an assessed variable with no source to use. No Find runs for it.
NO_SOURCE_LOGIC = {
    "unavailable": "the reuse assessment found no usable source, and no Find ran",
    "unresolved": "the reuse assessment needs more evidence, and no Find ran",
}
# The sha256 of a file by (path, size, mtime), so a whole run hashes each
# raw file once.
_HASHES: dict[tuple[str, int, int], str] = {}


@dataclass
class Plan:
    """The current plan of a survey: its code cards by variable."""

    path: Path
    reference: str
    cards: dict[str, dict[str, Any]] = field(default_factory=dict)
    assessed: dict[str, dict[str, Any]] = field(default_factory=dict)
    source_inventory: dict[str, list[str]] = field(default_factory=dict)
    documents: list[dict[str, Any]] = field(default_factory=list)
    # The lines that the run shows once: ("flag", text) or ("dim", text).
    notes: list[tuple[str, str]] = field(default_factory=list)
    made: str = ""


def plan_path(survey: Path) -> Path:
    """<Work>/harmonization/reuse/plan.json of the survey."""
    return run_common._harmonization_root(Path(survey)) / REUSE_DIRNAME / PLAN_NAME


def _sha256(path: Path) -> str:
    stat = path.stat()
    key = (str(path), int(stat.st_size), int(stat.st_mtime_ns))
    if key not in _HASHES:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        _HASHES[key] = digest.hexdigest()
    return _HASHES[key]


def _inside(root: Path, relative: Any) -> Path | None:
    """The file of a relative plan path under ``root``, or None when the
    path leaves the root or is not a file."""
    if not isinstance(relative, str) or not relative:
        return None
    path = (root / relative)
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (OSError, ValueError):
        return None
    return path if path.is_file() else None


def load_plan(survey: Path) -> tuple[Plan | None, str | None]:
    """The current plan of the survey and None, or None and the one line
    that says why no reused card is built. (None, None) when the survey has
    no plan file."""
    survey = Path(survey)
    try:
        path = plan_path(survey)
    except run_common.RunError:
        return None, None
    if not path.is_file():
        return None, None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, UNREADABLE_LINE
    if not isinstance(document, Mapping) or document.get("schema") != PLAN_SCHEMA:
        return None, UNREADABLE_LINE
    new = document.get("new") if isinstance(document.get("new"), Mapping) else {}
    reference = document.get("reference") \
        if isinstance(document.get("reference"), Mapping) else {}
    if new.get("survey") != survey.name:
        return None, (f"The reuse plan is for {new.get('survey')}, not "
                      f"{survey.name}. Run harmonize-compare again.")
    root = survey.parent
    # CHANGED (2026-10-22, reuse review fix): a plan with a paid assessment
    # follows its files. A changed or missing input gives one flag line, a
    # flag in the REUSE block of each variable that cites it, and no code
    # card for that variable. The plan still loads. A free plan of --local
    # keeps the rule of before: a change makes it out of date, and a free
    # rerun of harmonize-compare makes it again.
    assessed = isinstance(document.get("assessment"), Mapping)
    changed: list[tuple[str, str]] = []
    files = new.get("raw_files") if isinstance(new.get("raw_files"), list) else []
    if not files and not assessed:
        return None, STALE_LINE
    for item in files:
        relative = item.get("path") if isinstance(item, Mapping) else None
        held = _inside(root, relative)
        if held is None or _sha256(held) != item.get("sha256"):
            if not assessed:
                return None, STALE_LINE
            changed.append(("target", str(relative)))
    reference_root, note = _reference_root(path, document, reference, root)
    held = _inside(reference_root, reference.get("path"))
    if held is None or _sha256(held) != reference.get("sha256"):
        if not assessed:
            return None, STALE_LINE
        changed.append(("reference", str(reference.get("path"))))
    assessment_inputs = document.get("assessment_inputs")
    for item in (assessment_inputs.get("files") or []) \
            if isinstance(assessment_inputs, Mapping) else []:
        if not isinstance(item, Mapping):
            continue
        side = "reference" if item.get("side") == "reference" else "target"
        held = _inside(reference_root if side == "reference" else root, item.get("path"))
        if held is None or _sha256(held) != item.get("sha256"):
            changed.append((side, str(item.get("path"))))
    changed = list(dict.fromkeys(changed))
    label = " ".join(str(part) for part in (
        str(reference.get("survey") or "").replace("_", " ").rsplit(" ", 1)[0],
        reference.get("version") or "") if part)
    plan = Plan(path=path, reference=label,
                source_inventory=dict(document.get("target_source_inventory") or {}),
                documents=list(document.get("assessment_documents") or []),
                made=str(document.get("made") or ""))
    if note:
        plan.notes.append(("dim", note))
    if changed:
        plan.notes.append(("flag", "The inputs of the reuse assessment changed after "
                           "harmonize-compare: " + ", ".join(
                               f"the {side} file {name}" for side, name in changed)
                           + ". The cards that use them show a flag, and Fill checks them."))
    for entry in document.get("variables") or []:
        if not isinstance(entry, Mapping):
            continue
        card = entry.get("card")
        moved: list[tuple[str, str]] = []
        if isinstance(entry.get("assessment"), Mapping) and isinstance(entry.get("variable"), str):
            entry = copy.deepcopy(dict(entry))
            cited = entry.get("cited_inputs")
            cited = {(item.get("side"), item.get("path")) for item in cited
                     if isinstance(item, Mapping)} if isinstance(cited, list) else None
            moved = [item for item in changed if cited is None or item in cited]
            if moved:
                flags = entry["assessment"].get("flags")
                entry["assessment"]["flags"] = list(dict.fromkeys([
                    *(flags if isinstance(flags, list) else []),
                    *(f"The {side} file {name} changed after the reuse assessment."
                      for side, name in moved)]))
            plan.assessed[entry["variable"]] = entry
        if isinstance(card, Mapping) and card.get("source") == "code" \
                and isinstance(card.get("draft"), Mapping) \
                and isinstance(entry.get("variable"), str) and not moved:
            plan.cards[entry["variable"]] = dict(entry)
    return plan, None


def _write_json(path: Path, value: Any) -> None:
    """Write a JSON file whole: a temporary file, then a replace with the
    short retries of file_retry (a synced folder can hold a file)."""
    import tempfile

    import file_retry

    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                                             dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(value, indent=1, ensure_ascii=False, default=str) + "\n")
        file_retry.replace(temporary, path)
    except BaseException:
        file_retry.remove(temporary)
        raise


def _reference_root(path: Path, document: Mapping[str, Any],
                    reference: Mapping[str, Any], root: Path) -> tuple[Path, str | None]:
    """The folder of the reference survey and the line of a found folder.

    Added (2026-10-22, reuse review fix). The plan holds the folder relative
    to the target's folder. When the do-file is not under that folder with
    its sha256, the run tries the target's folder. A match there is used:
    the plan file then records that folder, and one dim line says so. A
    plan with no folder uses the target's folder, as before."""
    stored = reference.get("root")
    if not isinstance(stored, str) or not stored:
        return root, None
    first = root / stored
    for candidate in dict.fromkeys([first, root]):
        held = _inside(candidate, reference.get("path"))
        if held is None or _sha256(held) != reference.get("sha256"):
            continue
        if candidate == first:
            return candidate, None
        try:
            text = Path(os.path.relpath(candidate.resolve(), root.resolve())).as_posix()
        except ValueError:
            text = str(candidate.resolve())
        record = copy.deepcopy(dict(document))
        record["reference"] = {**reference, "root": text}
        try:
            _write_json(path, record)
            saved = "The plan file now records that folder."
        except OSError:
            saved = "The plan file could not record that folder."
        return candidate, (f"The reuse plan found the reference survey in {candidate}. {saved}")
    return first, None


ASSESSMENT_NAME = "reuse-assessment.json"


# CHANGED (2026-10-22, reuse review fix): the reuse record is for the card
# only. Its write uses section_session._atomic_json (the file retry of a
# synced folder and the check that the path stays in the attempt). A write
# that still fails returns False: the caller shows one dim line and the run
# goes on. A rerun writes a missing record again (record_missing). Before,
# a short file hold stopped the run after the paid Fill and lost the record.
#
# CHANGED (2026-10-22, reuse review fix): the record holds what the run did
# with the assessment ("run", one of RUN_LINES), and for Fill the assembled
# columns of the assessed sources ("assessed_columns"). The REUSE block shows
# the run line, and a flag when the proposal reads other columns. The run
# writes a record only when it used the assessment (section_run.reuse_run).
# Before, a card whose source Find chose showed the assessed mapping.
RUN_LINES = {
    "code": "Code built this card from the previous construction.",
    "fill": "Fill got the assessed sources, and Find did not run.",
    "no_source": "No Find and no Fill ran for this variable.",
    "find": "Find chose the sources, as the assessment recommends.",
    "find_none": "Find ran, as the assessment recommends, and found no source.",
}


def save_assessment(attempt: Path, entry: Mapping[str, Any], reference: str, *,
                    run: str | None = None, columns: Sequence[str] | None = None) -> bool:
    """Keep the rationale beside the resulting card, independently of approval.
    False when the file cannot be written."""
    if not isinstance(entry.get("assessment"), Mapping):
        return True
    record = {"reference": reference, "assessment": entry["assessment"],
              "execution_route": entry.get("execution_route"),
              "execution_reason": (entry.get("card") or {}).get("why"),
              "plan_entry_sha256": entry.get("entry_sha256"),
              **({"run": run} if run else {}),
              **({"assessed_columns": list(columns)} if columns is not None else {})}
    target = attempt / ASSESSMENT_NAME
    if target.exists():
        return True
    import section_session

    try:
        section_session._atomic_json(target, record, root=attempt)
    except OSError:
        return False
    return True


def copy_assessment(source: Path, target: Path) -> bool:
    """Copy the reuse record of one attempt to the next. False when the copy
    cannot be written."""
    path = source / ASSESSMENT_NAME
    if not path.is_file():
        return True
    import section_session

    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        section_session._atomic_json(target / ASSESSMENT_NAME, record, root=target)
    except (OSError, ValueError):
        return False
    return True


def _moment(text: Any) -> Any:
    from datetime import datetime, timezone

    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def record_missing(attempt: Path, plan: Plan, variable: str) -> bool:
    """True when the current attempt of an assessed variable has no reuse
    record and was made from this plan: its task names the plan entry, or it
    started after the plan was made."""
    entry = plan.assessed.get(variable)
    if entry is None or (attempt / ASSESSMENT_NAME).exists():
        return False
    try:
        task = json.loads((attempt / "task.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(task, Mapping):
        return False
    if task.get("plan_entry_sha256"):
        return task["plan_entry_sha256"] == entry.get("entry_sha256")
    started, made = _moment(task.get("started_at_utc")), _moment(plan.made)
    return started is not None and made is not None and started >= made


def _prep_names(assembly: Mapping[str, Any], names: Sequence[str]) -> dict[str, str]:
    """The file that prep reads for each compared file name: the same name
    when prep reads it, else the one file of prep with the same stem (a
    compared persons.sav and the persons.dta of prep). A name with no such
    file, or two compared names for one file of prep, keeps its own name.

    Added (2026-10-22, reuse review fix)."""
    read = [assembly.get("master"), *(step.get("input") for step in assembly.get("steps") or []
                                      if isinstance(step, Mapping))]
    read = [item for item in read if isinstance(item, str) and item]
    found: dict[str, str] = {}
    for name in names:
        if name in read:
            continue
        same = [item for item in read if Path(item).stem.casefold() == Path(name).stem.casefold()]
        if len(same) == 1:
            found[name] = same[0]
    taken = [*found.values(), *(name for name in names if name in read)]
    return {name: item for name, item in found.items() if taken.count(item) == 1}


def _assembled_sources(survey: Path, payload: Any, plan: Plan,
                       targets: Sequence[Mapping[str, Any]]) -> list[str]:
    """Resolve qualified raw sources through prep's lineage, or an exact unique name.

    A name shared by two raw modules is never enough to select an assembled
    column. Transformed columns also need a fresh Find decision.
    """
    import column_lineage

    available = set(payload.available_columns)
    inventory = plan.source_inventory
    by_name: dict[str, list[str]] = {}
    for dataset in inventory:
        by_name.setdefault(Path(dataset).name, []).append(dataset)
    lineage: Mapping[str, Any] = {}
    # CHANGED (2026-10-22, reuse review fix): the compared file names map to
    # the files that prep reads before the lineage lookup (_prep_names), for
    # example a compared Data/Original .sav to the .dta of prep. Before, the
    # lineage named no compared file, so the column went back to Find.
    prep_name: dict[str, str] = {}
    try:
        prep = run_common._harmonization_root(survey).parent / "harmonization-prep"
        assembly = json.loads((prep / "assembly-plan.json").read_text(encoding="utf-8"))
        prep_name = _prep_names(assembly, [name for name, paths in by_name.items()
                                           if len(paths) == 1])
        source_columns = {prep_name.get(name, name): inventory[paths[0]]
                          for name, paths in by_name.items() if len(paths) == 1}
        lineage = column_lineage.inspect_column_lineage(
            assembly, source_columns, available).mapping
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass

    def read_as(dataset: str) -> str:
        name = Path(dataset).name
        return prep_name.get(name, name)

    selected = {(read_as(item["dataset"]), item["variable"]) for item in targets}
    result: list[str] = []
    for item in targets:
        dataset, variable = item["dataset"], item["variable"]
        if variable not in inventory.get(dataset, []):
            raise ReuseRefused(f"the assessed source {variable} is no longer in the source inventory")
        if len(by_name.get(Path(dataset).name, [])) != 1:
            raise ReuseRefused(f"the source dataset for {variable} is ambiguous")
        origins = (read_as(dataset), variable)
        matches = [column for column, rows in lineage.items()
                   if origins in {(row["dataset"], row["variable"]) for row in rows}]
        exact = [column for column in matches
                 if all((row["dataset"], row["variable"]) in selected
                        and row.get("value_identity") != "transformed"
                        for row in lineage[column])]
        if len(exact) == 1:
            name = exact[0]
        elif matches:
            raise ReuseRefused(f"the assembled source of {variable} has changed or overlapping origins")
        elif variable in available and sum(variable in names for names in inventory.values()) == 1:
            name = variable
        else:
            raise ReuseRefused(f"the assessed source {variable} has no unique assembled column")
        if name not in result:
            result.append(name)
    return result


def assessed_find(survey: Path, payload: Any, plan: Plan,
                  variables: Sequence[str]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """The trusted sources already found by the assessment, for Fill and chat.

    This is an internal Find-shaped packet, not a model Find submission. Its
    reuse_context is retained by the existing fill evidence builder.
    """
    shortlist: dict[str, Any] = {}
    refused: list[tuple[str, str]] = []

    def cited_documents(value: Any) -> set[str]:
        if isinstance(value, Mapping):
            return ({str(value["ref"])} if value.get("kind") == "questionnaire" and value.get("ref") else set()) \
                | set().union(*(cited_documents(item) for item in value.values()))
        if isinstance(value, list):
            return set().union(*(cited_documents(item) for item in value))
        return set()

    for variable in variables:
        entry = plan.assessed.get(variable)
        if entry is None:
            continue
        assessment = entry["assessment"]
        route = entry.get("execution_route")
        if route in {"unavailable", "unresolved"}:
            # CHANGED (2026-10-22, reuse review fix): the card gets the LOGIC
            # line of the assessment. It said "the find found no column", but
            # no Find runs for this variable.
            shortlist[variable] = {"no_source": True, "reason": assessment["reason"],
                                   "logic": NO_SOURCE_LOGIC[route]}
            continue
        if route not in {"fill", "code"}:
            continue
        targets = [target for alignment in assessment.get("source_alignments", [])
                   for target in alignment.get("target", [])]
        targets = list({(item["dataset"], item["variable"]): item for item in targets}.values())
        try:
            columns = _assembled_sources(survey, payload, plan, targets)
        except ReuseRefused as error:
            refused.append((variable, str(error)))
            continue
        # No source can be legitimate for a fixed metadata value; Fill has
        # the assessed evidence and the complete reference block to decide.
        shortlist[variable] = {
            "columns": columns, "question_ids": [],
            "reuse_context": {
                "reference": plan.reference,
                "recommendation": copy.deepcopy(assessment),
                "document_references": [copy.deepcopy(document) for document in plan.documents
                                        if document.get("id") in cited_documents(assessment)],
                "reference_logic": copy.deepcopy(entry.get("reference_logic")),
                "dependencies": list(entry.get("depends_on") or []),
                "helpers": copy.deepcopy(entry.get("helpers") or {}),
                "lookups": copy.deepcopy(entry.get("lookups") or []),
                "instruction": "Use these assessed sources and the reference construction. "
                "Apply the listed edits, verify current meaning, and submit a normal proposal. "
                "Read the relevant documents when evidence is incomplete. Do not repeat source "
                "discovery unless the evidence proves a source unsuitable. "
                "Comparison evidence references are hints: use the current Fill document IDs "
                "when citing source evidence in the proposal. "
                "The recommendation is not an approval.",
            },
        }
    return {"questions": [], "shortlist": shortlist}, refused


def merge_find(found: Mapping[str, Any] | None, assessed: Mapping[str, Any]) -> dict[str, Any]:
    """Combine newly found sources with assessed ones without losing either."""
    result = copy.deepcopy(dict(found or {"questions": [], "shortlist": {}}))
    result["shortlist"] = {**dict(result.get("shortlist") or {}),
                           **copy.deepcopy(assessed.get("shortlist") or {})}
    return result


class ReuseRefused(Exception):
    """Code cannot build one reused card. The text is one clause."""


def proposal_for(payload: Any, variable: str, entry: Mapping[str, Any], *,
                 section: str) -> dict[str, Any]:
    """The reused proposal of one variable, or ReuseRefused."""
    draft = entry["card"]["draft"]
    shared = questionnaire_extract._verified_find_inputs(payload, section)[0]
    columns = set(payload.available_columns)
    types = run_common._column_types(shared)
    source = draft.get("new_source")
    if draft.get("form") != "constant":
        if not isinstance(source, str) or source not in columns:
            raise ReuseRefused(f"the assembled data has no column {source}")
    approved = shared.get("approved_dependencies") or {}
    dependencies = list(draft.get("dependencies") or [])
    # CHANGED (2026-10-26, cards at the end): a dependency that the payload
    # of the whole run lists as deferred (a proposal of an earlier agent
    # with no approval yet) gets the pin DRAFT, as a fill proposal does.
    # Code binds it to the approval at the card. A tier 1 payload has no
    # such field, so its reused cards do not change.
    deferred = shared.get("deferred_dependencies") if shared.get("section") != "TIER1" \
        else None
    deferred = set(deferred) if isinstance(deferred, list) else set()
    missing = [name for name in dependencies
               if name not in approved and name not in deferred]
    if missing:
        raise ReuseRefused(f"{', '.join(missing)} "
                           f"{'has' if len(missing) == 1 else 'have'} no "
                           "approved result")
    try:
        parts = compare_translate.proposal_parts(
            variable, draft, source_column=source,
            source_kind=types.get(source) if source else None,
            target_kind=proposal_executor._target_kind(variable),
            revisions={name: (str(approved[name]["result_revision"])
                              if name in approved
                              else proposal_transport.DRAFT_DEPENDENCY_REVISION)
                       for name in dependencies},
            reference=str(draft.get("reference") or "the reference do-file"),
            unmapped=schema_catalog.recode_unmapped_rule(variable))
    except (compare_translate.NotTranslatable, KeyError, TypeError) as error:
        raise ReuseRefused(f"the draft is not complete ({type(error).__name__})") \
            from None
    proposal = compare_translate.apply_parts(
        code_built.proposal_frame(payload, variable, section=section), parts)
    kept = code_built.keep_assembled(proposal, columns)
    if kept is None:
        raise ReuseRefused(f"the assembled data holds {variable} and "
                           f"{variable}_src")
    return kept


def basis_text(entry: Mapping[str, Any]) -> str:
    draft = entry["card"]["draft"]
    return f"Reused from {draft.get('reference') or 'the reference do-file'}."


def build_attempts(survey: Path, payload: Any, *, section: str,
                   variables: Sequence[str], has_attempt
                   ) -> tuple[list[str], list[tuple[str, str]], str | None]:
    """Write the reused attempts of one agent.

    It returns the variables with a new reused attempt, the variables that
    go to their agent with the reason, and the line of a plan that is not
    used (None when the plan is used or there is none). ``has_attempt(name)``
    is True when the variable has a current attempt; such a variable keeps
    it."""
    plan, problem = load_plan(survey)
    if plan is None:
        return [], [], problem
    built: list[str] = []
    refused: list[tuple[str, str]] = []
    for variable in variables:
        entry = plan.cards.get(variable)
        if entry is None or has_attempt(variable):
            continue
        try:
            if entry.get("assessment") and entry["card"]["draft"].get("form") != "constant":
                entry = copy.deepcopy(entry)
                raw_source = entry["card"]["draft"].get("new_source")
                targets = [target for alignment in entry["assessment"].get("source_alignments", [])
                           for target in alignment.get("target", []) if target["variable"] == raw_source]
                resolved = _assembled_sources(survey, payload, plan, targets)
                if len(resolved) != 1:
                    raise ReuseRefused("the source cannot be resolved to one assembled column")
                entry["card"]["draft"]["new_source"] = resolved[0]
            proposal = proposal_for(payload, variable, entry, section=section)
            attempt = code_built.write_code_attempt(
                survey, payload, variable, proposal, section=section,
                basis=basis_text(entry), origin=REUSED,
                fields={"reused_from": plan.reference,
                        "reference_lines": entry["card"]["draft"].get("reference"),
                        "plan_class": entry.get("class"),
                        "plan_entry_sha256": entry.get("entry_sha256"),
                        "renames": list(entry.get("renames") or [])})
            # The run writes the reuse record of this attempt next
            # (section_run.reuse_attempts, record_missing).
        except ReuseRefused as error:
            refused.append((variable, str(error)))
            continue
        except (ValueError, run_common.RunError) as error:
            refused.append((variable, "the proposal does not validate "
                                      f"({type(error).__name__})"))
            continue
        built.append(variable)
    return built, refused, None

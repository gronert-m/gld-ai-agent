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

CHANGED (2026-10-27, from the comparison to the run): four additions.
Owner, 2026-10-26: the reused variables are "approved in the end", with "an
option to just inspect".

* A plan entry with new_source true gets the new column of its new
  opportunity or better source among its assessed sources (assessed_find).
* summary gives the reuse plan in the groups of the plan page (GROUPS), with
  the requests that the plan expects. It writes no file and imports no
  model module, so the heavy modules load in the functions that use them.
* code_reason, save_code_approval and code_approval are the approval of a
  reused card by code in the card pass of the whole run (section_run). The
  record code-approval.json goes beside the normal approval.json.
* keep_code_approval copies that record to a copy whose approval code kept.
"""
from __future__ import annotations

import hashlib
import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

# CHANGED (2026-10-27, from the comparison to the run): code_built,
# questionnaire_extract and run_common load in the functions that use them.
# They import the model modules, and the plan page reads the reuse plan
# (summary) with no model module.
import compare_translate
import proposal_executor
import proposal_review
import proposal_transport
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
    # Added (2026-10-27, from the comparison to the run): every variable
    # entry of the plan, in plan order, for the reuse block of the plan page
    # (summary), and whether the plan holds a paid assessment.
    entries: list[dict[str, Any]] = field(default_factory=list)
    assessed_plan: bool = False


def plan_path(survey: Path) -> Path:
    """<Work>/harmonization/reuse/plan.json of the survey."""
    import run_common  # noqa: PLC0415

    return run_common._harmonization_root(Path(survey)) / REUSE_DIRNAME / PLAN_NAME


def page_plan_path(survey: Path) -> Path:
    """The same file for the plan page, with no model module (Added
    2026-10-27, from the comparison to the run): plan_choices.plan_file
    names the Work/harmonization folder. The page only reads the file, and
    the run checks the folder again with plan_path."""
    import plan_choices  # noqa: PLC0415

    return Path(plan_choices.plan_file(Path(survey))).parent / REUSE_DIRNAME / PLAN_NAME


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


def load_plan(survey: Path, *, path: Path | None = None,
              record: bool = True) -> tuple[Plan | None, str | None]:
    """The current plan of the survey and None, or None and the one line
    that says why no reused card is built. (None, None) when the survey has
    no plan file.

    CHANGED (2026-10-27, from the comparison to the run): ``path`` names
    the plan file (the plan page gives page_plan_path), and ``record`` False
    writes no file: a reference folder that the plan names in another place
    is used for this read only. The run calls it with neither, as before."""
    survey = Path(survey)
    if path is None:
        import run_common  # noqa: PLC0415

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
    reference_root, note = _reference_root(path, document, reference, root,
                                           record=record)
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
                made=str(document.get("made") or ""), assessed_plan=assessed)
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
        if isinstance(entry.get("variable"), str):
            plan.entries.append(dict(entry))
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


# Added (2026-10-27, from the comparison to the run): the groups of the
# reuse block of the plan page, in the order of the page. Each variable of
# the plan is in one group only.
CODE_COPIES = "code copies"
FILL_ONLY = "Fill only"
FIND_AND_FILL = "Find and Fill"
NEW_SOURCE = "new source"
NO_SOURCE = "no source"
CODE_BUILDS = "code builds"
GROUPS = (CODE_COPIES, FILL_ONLY, FIND_AND_FILL, NEW_SOURCE, NO_SOURCE, CODE_BUILDS)


@dataclass
class Summary:
    """The reuse plan of a survey in the words of the plan page (Added
    2026-10-27, from the comparison to the run).

    ``groups`` maps each group of GROUPS to its variables in plan order.
    ``expected`` is the most requests that the plan needs: a find for each
    agent with a variable of Find and Fill, and a fill for each agent with a
    variable that Fill writes. ``ceiling`` is the most requests of a first
    run (session_limits.max_requests).

    CHANGED (2026-10-28, second look): each fill of ``expected`` also counts
    the user lens and one second look (session_limits.after_fill_requests)."""

    reference: str
    made: str
    assessed: bool
    groups: dict[str, list[str]]
    expected: int
    ceiling: int


def group_of(entry: Mapping[str, Any], plan: Plan) -> str:
    """The group of one plan entry on the plan page. A variable that the
    plan names with no rule of its own goes to Find and Fill, as the run of
    before sends it."""
    variable = entry.get("variable")
    if entry.get("class") == "built_by_code":
        return CODE_BUILDS
    if variable in plan.cards:
        return CODE_COPIES
    if entry.get("new_source") is True:
        return NEW_SOURCE
    if isinstance(entry.get("assessment"), Mapping):
        route = entry.get("execution_route")
        if route in {"unavailable", "unresolved"}:
            return NO_SOURCE
        if route in {"fill", "code"}:
            return FILL_ONLY
    return FIND_AND_FILL


def summary(survey: Path) -> tuple[Summary | None, str | None]:
    """The reuse plan of the survey for the plan page, or None with the
    line of load_plan (None and None with no plan file). It reads the file
    of page_plan_path, hashes the raw files once in a process (_sha256),
    writes no file and imports no model module."""
    import session_limits  # noqa: PLC0415

    plan, problem = load_plan(survey, path=page_plan_path(survey), record=False)
    if plan is None:
        return None, problem
    groups: dict[str, list[str]] = {name: [] for name in GROUPS}
    by_variable: dict[str, str] = {}
    for entry in plan.entries:
        group = group_of(entry, plan)
        if entry["variable"] not in by_variable:
            by_variable[entry["variable"]] = group
            groups[group].append(entry["variable"])
    expected = 0
    for agent in schema_catalog.AGENTS:
        held = [by_variable.get(name, FIND_AND_FILL) for name in agent.variables]
        if FIND_AND_FILL in held:
            expected += session_limits.find_requests(agent.code)
            if getattr(agent, "extract_find", False):
                expected += session_limits.find_requests(agent.code)
        writes = {name for name in agent.variables
                  if by_variable.get(name, FIND_AND_FILL) in (FILL_ONLY, NEW_SOURCE,
                                                              FIND_AND_FILL)}
        # CHANGED (2026-10-28, second look): each fill also counts the user
        # lens and one second look (session_limits.after_fill_requests), as
        # the ceiling counts them. The page said "at most 270" against a
        # ceiling of 418, and the gap was mostly these requests.
        expected += (session_limits.fill_requests(agent.code)
                     + session_limits.after_fill_requests(agent.code)) * sum(
            1 for group in session_limits._fill_groups(agent)
            if any(name in writes for name in group))
    return Summary(reference=plan.reference, made=plan.made, assessed=plan.assessed_plan,
                   groups=groups, expected=expected,
                   ceiling=session_limits.max_requests(schema_catalog.AGENTS)), None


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
                    reference: Mapping[str, Any], root: Path, *,
                    record: bool = True) -> tuple[Path, str | None]:
    """The folder of the reference survey and the line of a found folder.

    Added (2026-10-22, reuse review fix). The plan holds the folder relative
    to the target's folder. When the do-file is not under that folder with
    its sha256, the run tries the target's folder. A match there is used:
    the plan file then records that folder, and one dim line says so. A
    plan with no folder uses the target's folder, as before.

    CHANGED (2026-10-27, from the comparison to the run): ``record`` False
    (the plan page) uses the found folder and writes nothing."""
    stored = reference.get("root")
    if not isinstance(stored, str) or not stored:
        return root, None
    first = root / stored
    for candidate in dict.fromkeys([first, root]):
        held = _inside(candidate, reference.get("path"))
        if held is None or _sha256(held) != reference.get("sha256"):
            continue
        if candidate == first or not record:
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


# Added (2026-10-27, from the comparison to the run): the approval of a
# reused card by code. Owner, 2026-10-26: the reused variables are
# "approved in the end", with "an option to just inspect". The record goes
# beside approval.json, which is the normal approval of the runtime, so the
# do-file, the resume and the counts treat it as an approval. The record
# says that code approved the card from the reuse plan, with the reference
# survey and the gate. It holds names, counts and shares, never a data
# value of one person.
CODE_APPROVAL_NAME = "code-approval.json"
CODE_APPROVAL_SCHEMA = "1.0"


def code_reason(attempt: Path, plan: Plan, variable: str, *,
                copies: Sequence[str] = (), checked: bool = True) -> str | None:
    """None when code may approve the reused card of ``attempt``, else the
    short reason why the card shows for the person.

    The card qualifies when all of these hold: its origin is reused, it is
    no copy of another attempt (``copies`` are the task.json fields of a
    copy), its task names the plan entry, the plan entry passed the
    fidelity gate, the REUSE block has no flag, no new-source finding names
    the variable, the checker status is pass, and the stored benchmark rows
    have no year flag and no gap over benchmark_tools.GAP_FLAG_POINTS.
    ``checked`` False skips the checks of the result (the checker and the
    benchmark rows), for a card whose result is not checked yet."""
    task = proposal_review._task_record(attempt)
    if task.get("origin") != REUSED:
        return "not a reused card"
    if any(task.get(field) for field in copies):
        return "a copy of another card"
    entry = plan.cards.get(variable)
    if entry is None or not task.get("plan_entry_sha256") \
            or task.get("plan_entry_sha256") != entry.get("entry_sha256"):
        return "no current plan entry"
    gate = (entry.get("card") or {}).get("gate")
    if not isinstance(gate, Mapping) or gate.get("status") != "pass":
        return "no passed fidelity gate"
    if entry.get("new_source") is True:
        return "a new source"
    for assessment in _assessments(attempt, entry):
        if assessment.get("flags"):
            return "a flag in REUSE"
        if assessment.get("new_sources"):
            return "a new-source finding"
    if not checked:
        return None
    try:
        checker = proposal_review._read_checker(attempt)
    except (proposal_review.ProposalReviewError, OSError, ValueError):
        checker = None
    if not isinstance(checker, Mapping) or checker.get("status") != "pass":
        return "a checker status other than pass"
    return _benchmark_reason(attempt, variable)


def _assessments(attempt: Path, entry: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The assessment of the plan entry and the one of the reuse record of
    the attempt (the REUSE block), when they exist."""
    held = [entry["assessment"]] if isinstance(entry.get("assessment"), Mapping) else []
    try:
        record = json.loads((attempt / ASSESSMENT_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = None
    if isinstance(record, Mapping) and isinstance(record.get("assessment"), Mapping):
        held.append(record["assessment"])
    return held


# Added (2026-11-04, benchmark weights): the reasons of a card whose stored
# benchmark rows have no weighted figure of ours. Code then does not approve
# the card, and the COMPARE block of the card shows the flag with the reason.
# Before, a row with no figure of ours had no gap, so code approved the card.
# Owner, 2026-11-04: "Yes please do the weights fix adn the spacing".
NO_WEIGHT_REASON = "no benchmark comparison, because the weight is missing"
NO_FIGURE_REASON = "a benchmark row with no weighted figure"


def _benchmark_reason(attempt: Path, variable: str) -> str | None:
    """None when the stored benchmark rows of the card have no year flag
    and no gap over benchmark_tools.GAP_FLAG_POINTS, else the reason. A card
    with no stored rows has neither.

    CHANGED (2026-11-04, benchmark weights): a published row with no figure
    of ours is a reason too: NO_WEIGHT_REASON when the weight is missing or
    blank in every row, else NO_FIGURE_REASON. Code never approves a card
    from a benchmark that it did not compare with a weighted figure."""
    import benchmark_tools  # noqa: PLC0415
    import stored_compare  # noqa: PLC0415

    record = benchmark_tools.read_record(attempt)
    stored = record.get(stored_compare.STORED) if isinstance(record, Mapping) else None
    if not isinstance(stored, Mapping) or stored.get("variable") != variable:
        return None
    unweighted = False
    for group in stored.get("groups") or []:
        if not isinstance(group, Mapping):
            continue
        if group.get("year_flag"):
            return "a benchmark year flag"
        for row in group.get("rows") or []:
            gap = row.get("gap") if isinstance(row, Mapping) else None
            if isinstance(gap, (int, float)) and not isinstance(gap, bool) \
                    and abs(gap) > benchmark_tools.GAP_FLAG_POINTS:
                return "a benchmark gap over the flag"
            if isinstance(row, Mapping) and row.get("published") is not None \
                    and row.get("ours") is None:
                unweighted = True
    if unweighted:
        return NO_WEIGHT_REASON if stored.get("no_weight") else NO_FIGURE_REASON
    return None


def save_code_approval(attempt: Path, plan: Plan, variable: str) -> dict[str, Any]:
    """Write the record of a code approval in ``attempt`` and return it.
    The caller saves approval.json after it."""
    import section_session  # noqa: PLC0415

    entry = plan.cards[variable]
    gate = (entry.get("card") or {}).get("gate") or {}
    record = {
        "schema_version": CODE_APPROVAL_SCHEMA,
        "variable": variable,
        "approved_by": "code",
        "rule": "reuse plan",
        "reference": plan.reference,
        "reference_lines": ((entry.get("card") or {}).get("draft") or {}).get("reference"),
        "gate": {key: gate.get(key) for key in ("status", "rows", "agree", "share", "text")},
        "plan_entry_sha256": entry.get("entry_sha256"),
        "plan_made": plan.made,
        "checker_status": "pass",
        "decided_at_utc": proposal_review._utc_now(),
    }
    section_session._atomic_json(attempt / CODE_APPROVAL_NAME, record, root=attempt)
    return record


def code_approval(attempt: Path | None) -> dict[str, Any] | None:
    """The record of a code approval of ``attempt`` when the attempt holds
    an approval too, else None."""
    if attempt is None or not (Path(attempt) / proposal_review.APPROVAL_RECORD).is_file():
        return None
    try:
        record = json.loads((Path(attempt) / CODE_APPROVAL_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("approved_by") != "code":
        return None
    return record


def keep_code_approval(source: Path, target: Path) -> bool:
    """Copy the record of a code approval to a copy of the attempt whose
    approval code kept (the same numbers after a parent changed). False
    when the copy cannot be written. Nothing happens for another approval."""
    record = code_approval(source)
    if record is None:
        return True
    import section_session  # noqa: PLC0415

    try:
        section_session._atomic_json(target / CODE_APPROVAL_NAME,
                                     {**record, "kept_from": Path(source).name},
                                     root=target)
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
    import run_common  # noqa: PLC0415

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
        # CHANGED (2026-10-27, from the comparison to the run): the new
        # column of a new opportunity or a better source joins the assessed
        # sources of a variable whose entry holds new_source. When prep did
        # not assemble it, the variable is refused here, so the flag line
        # shows and Find runs for it.
        if entry.get("new_source") is True:
            import compare_plan  # noqa: PLC0415 - only for a new source

            targets += compare_plan.new_columns(assessment)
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
    import code_built  # noqa: PLC0415
    import questionnaire_extract  # noqa: PLC0415
    import run_common  # noqa: PLC0415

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
    import code_built  # noqa: PLC0415
    import run_common  # noqa: PLC0415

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

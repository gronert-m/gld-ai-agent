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
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import code_built
import compare_translate
import proposal_executor
import proposal_review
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
# The sha256 of a file by (path, size, mtime), so a whole run hashes each
# raw file once.
_HASHES: dict[tuple[str, int, int], str] = {}


@dataclass
class Plan:
    """The current plan of a survey: its code cards by variable."""

    path: Path
    reference: str
    cards: dict[str, dict[str, Any]] = field(default_factory=dict)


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
    files = new.get("raw_files") if isinstance(new.get("raw_files"), list) else []
    if not files:
        return None, STALE_LINE
    for item in [*files, reference]:
        held = _inside(root, item.get("path") if isinstance(item, Mapping) else None)
        if held is None or _sha256(held) != item.get("sha256"):
            return None, STALE_LINE
    label = " ".join(str(part) for part in (
        str(reference.get("survey") or "").replace("_", " ").rsplit(" ", 1)[0],
        reference.get("version") or "") if part)
    plan = Plan(path=path, reference=label)
    for entry in document.get("variables") or []:
        if not isinstance(entry, Mapping):
            continue
        card = entry.get("card")
        if isinstance(card, Mapping) and card.get("source") == "code" \
                and isinstance(card.get("draft"), Mapping) \
                and isinstance(entry.get("variable"), str):
            plan.cards[entry["variable"]] = dict(entry)
    return plan, None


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
    missing = [name for name in dependencies if name not in approved]
    if missing:
        raise ReuseRefused(f"{', '.join(missing)} "
                           f"{'has' if len(missing) == 1 else 'have'} no "
                           "approved result")
    try:
        parts = compare_translate.proposal_parts(
            variable, draft, source_column=source,
            source_kind=types.get(source) if source else None,
            target_kind=proposal_executor._target_kind(variable),
            revisions={name: str(approved[name]["result_revision"])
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
            proposal = proposal_for(payload, variable, entry, section=section)
            code_built.write_code_attempt(
                survey, payload, variable, proposal, section=section,
                basis=basis_text(entry), origin=REUSED,
                fields={"reused_from": plan.reference,
                        "reference_lines": entry["card"]["draft"].get("reference"),
                        "plan_class": entry.get("class"),
                        "plan_entry_sha256": entry.get("entry_sha256"),
                        "renames": list(entry.get("renames") or [])})
        except ReuseRefused as error:
            refused.append((variable, str(error)))
            continue
        except (ValueError, run_common.RunError) as error:
            refused.append((variable, "the proposal does not validate "
                                      f"({type(error).__name__})"))
            continue
        built.append(variable)
    return built, refused, None


"""The ILO approach of the second look: the way ILOSTAT codes a variable.

Added (2026-11-14, ILO approach). Owner, 2026-11-13: "Every set aside, call
it ILO approach in card, only when we decide not to use the ilo approach".
The owner approved the mockup ilo-approach-MOCKUP.md.

A keep of the second look can give the field ilo_approach: the words of the
approach, a patch of the fill's proposal, and the GLD rule or the question
that it goes against. This module checks the patch as the transport checks
a draft, and it never accepts it. It runs the patched proposal in memory,
with no attempt folder and no write to the draft store. Then code computes
each figure with the weight. The model never types a figure.

The module gives the record value, the do-file note "ILO approach not used"
and the lines of the block ILO of the card. The block shows only for a
set-aside approach. After the person picks the approach in the talk, the
patch changes nothing in the accepted proposal, so the block goes.
"""

from __future__ import annotations

import copy
from pathlib import Path
import sys
import textwrap
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import draft_results  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_runtime  # noqa: E402
import proposal_transport  # noqa: E402

FIELD = "ilo_approach"
KEPT = "kept"
# The words of a fault. Each names no value of a respondent.
NO_TABLE = ("No ILOSTAT table of {variable} for the year of the survey, so code "
            "computes no figure of the ILO approach.")
# CHANGED (2026-11-14, final join): the fault names no Python class. A person
# reads the line on the card.
REFUSED = "The check refused the patch of the ILO approach, so code computes no figure."
FAILED = ("The draft of the ILO approach stopped on an error of code, so code "
          "computes no figure.")
WAITS = "The draft of the ILO approach waits for {names}, so code computes no figure."
# The words of the block ILO and the note (the approved mockup).
HEAD = "approach set aside, not used. "
USE = "To use it, tell the card agent. It explains the change first and applies it when you pick it."
OURS = ("ours: the result of this card with {weight}, {people}. The ILO approach column "
        "is computed by code on the same people.")
HIDDEN = "hidden: a group of fewer than {count} people. Code hides its figures."
NOTE = "ILO approach not used. {words} {coding} {not_used}"
CLOSES = "That coding moves {moves} and closes the gap of {gap} points in {row}."
MOVES = "That coding moves {moves}."
# The columns of the table: the label column, then five figures.
LABEL_WIDTH = 34
FIGURES = (("ours", 6), ("ILO approach", 14), ("ILOSTAT", 10), ("gap now", 9),
           ("gap after", 11))
# Added (2026-11-14, lstatus candidates): the codings of lstatus that the
# second look tests. Owner, 2026-11-13: "whichever one of those can
# replicate the closest should be used". Code computes the figures of each
# coding with the weight and ranks the codings. A coding that goes against
# the GLD definitions never wins. The record keeps them as "candidates".
CANDIDATES = "candidates"
CANDIDATE_VARIABLES = ("lstatus",)
MAX_CANDIDATES = 6
# Two defensible codings are close when their distances differ by less than
# CLOSE. The card flags them, and the person decides. The limit is an
# ESTIMATE.
CLOSE = 1.0
FILL_CODING = "the coding of the fill"
# Added (2026-11-14, lstatus candidates): the table of the tested codings in
# the block ILO, with the counts and the gaps of code. No line holds a
# respondent value.
TESTED_HEAD = "codings of {variable} tested on the second look, closest first:"
TESTED_LABEL = 14
TESTED_FIGURES = (("employed", 12), ("unemployed", 12), ("outside", 12), ("distance", 10))
TESTED_SET_ASIDE = " Set aside: {against}."
TESTED_USED = " Used."
TESTED_DISTANCE = ("distance: the sum of the gaps of the three counts, in percent, and of "
                   "the three rates, in points. Code uses the defensible coding with the "
                   "smallest distance.")
TESTED_OURS = "ours: the counts of each coding with {weight}, {people}. Code computes each figure."
TESTED_STOPPED = "The second look stopped before it chose a coding. The coding of the fill stays."
TESTED_NOT_USED = ("Coding {number} is defensible and closer to ILOSTAT, but the second look "
                   "did not use it.")
# CHANGED (2026-11-14, a stopped look names no used coding, and the look chose it, not code).
TESTED_CLOSE = ("Codings {numbers} are close to ILOSTAT. The second look used coding {used}. "
                "You decide: tell the card agent which coding to use.")
TESTED_CLOSE_STOPPED = ("Codings {numbers} are close to ILOSTAT. You decide: tell the card "
                        "agent which coding to use.")
TESTED_ICLS = ("Coding {number} counts own-use production as work, but icls_v is {icls}. "
               "Check icls_v and lstatus together.")


def field_schema(limit: int) -> dict[str, Any]:
    """The schema of the field ilo_approach of keep_proposal. The patch has
    the form of the patch of repair_variable_proposal."""
    patch = proposal_transport.repair_tool_schema(["lstatus"])["input_schema"]["properties"][
        "patch"]
    text = {"type": "string", "minLength": 1, "maxLength": limit}
    return {
        "type": "object",
        "description": (
            "The ILOSTAT approach that this keep sets aside. words: the way ILOSTAT "
            "codes the variable. patch: a patch of the fill's proposal that codes it "
            "that way. not_used: the GLD rule or the question that it goes against. "
            "Code computes every figure. Give no figure."),
        "properties": {"words": dict(text), "patch": copy.deepcopy(patch),
                       "not_used": dict(text)},
        "required": ["words", "patch", "not_used"],
        "additionalProperties": False,
    }


def spec_of(value: Any, limit: int) -> dict[str, Any] | None:
    """The words, the patch and not_used of a field ilo_approach, or None
    when the field does not have the form of field_schema."""
    if not isinstance(value, Mapping) or set(value) != {"words", "patch", "not_used"}:
        return None
    found: dict[str, Any] = {}
    for key in ("words", "not_used"):
        text = value.get(key)
        text = " ".join(text.split()) if isinstance(text, str) else ""
        if not text or len(text) > limit:
            return None
        found[key] = text
    patch = value.get("patch")
    if not isinstance(patch, list) or not patch \
            or len(patch) > proposal_transport.DEFAULT_MAX_PATCH_OPERATIONS:
        return None
    for operation in patch:
        if not isinstance(operation, Mapping) or not isinstance(operation.get("path"), str) \
                or operation.get("op") not in {"add", "replace", "remove"} \
                or (operation["op"] != "remove" and "value" not in operation):
            return None
    found["patch"] = copy.deepcopy(patch)
    return found


def checked_proposal(slot: Any, proposal: Mapping[str, Any],
                     patch: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The fill's proposal with the patch, after the check that the
    transport runs on a draft. It raises when the check refuses it. It never
    goes through the slot, so no session accepts it."""
    candidate = proposal_transport._apply_patch(proposal, list(patch))
    draft = getattr(slot, "draft", slot)
    proposal_transport._validate_candidate(
        candidate,
        available_columns=draft._available_columns,
        proposal_schema=draft._proposal_schema,
        require_questionnaire_evidence=draft._require_questionnaire_evidence,
        expected_dependency_revisions=draft._expected_dependency_revisions,
        allowed_batch_variables=draft._allowed_batch_variables,
        deferred_dependencies=draft._deferred_dependencies,
        batch_proposals=draft._batch_proposals,
        semantic_check=draft._semantic_check,
        person_basis=bool(getattr(draft, "person_basis", False)),
        route_rule=getattr(draft, "route_rule", None),
    )
    return candidate


def draft_column(drafter: Any, variable: str, proposal: Mapping[str, Any]) -> list[Any]:
    """The column of ``proposal``, run in memory with the inputs of
    second_look._Drafter.run. It writes nothing to the draft store."""
    drafts = drafter.drafts
    missing = [name for name in drafts.parents(variable, proposal) if name not in drafts]
    if missing:
        raise _Waits(missing)
    chosen = drafts.inputs_for(variable, proposal)
    execution_proposal = dict(proposal)
    if approved_columns.declared(proposal):
        execution_proposal = proposal_runtime.bind_draft_dependencies(
            proposal, approved_dependencies=drafts.complete(),
            draft_revisions=drafts.draft_revisions(approved_columns.declared(proposal)),
            expected_survey_id=drafter.survey.name,
            expected_input_revision=drafter.payload.input_revision)
    before = proposal_executor.columns_for_block(
        drafter.column_loader(), chosen.approved_columns,
        dependency_columns=chosen.dependency_columns)
    import code_built  # noqa: PLC0415 - it imports modules that import this one

    execution = proposal_executor.execute_variable(
        execution_proposal, before, dependency_columns=chosen.dependency_columns,
        dependency_revisions=chosen.dependency_revisions, copy_inputs=False,
        column_types=drafter.types, categorical_profiles=drafter.categorical,
        approved_columns=chosen.approved_columns, column_formats=drafter.formats,
        household_period=code_built.household_period_for(
            drafter.survey, variable, drafter.column_loader(), drafter.types))
    return list(execution.result.after[variable])


class _Waits(Exception):
    def __init__(self, names: Sequence[str]) -> None:
        super().__init__("waits")
        self.names = list(names)


def _code(value: Any) -> Any:
    """A code of a column as JSON: a whole float becomes an int, and a
    blank becomes None."""
    if value is None or (isinstance(value, float) and value != value):
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _percent(part: Any, whole: Any) -> float | None:
    if not isinstance(part, (int, float)) or not isinstance(whole, (int, float)) or not whole:
        return None
    return part * 100.0 / whole


def _shares(variable: str, part: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rows of one ILOSTAT part: each rate of lstatus, else each row of
    the count table as a share of its total, else each rate of a group."""
    counts = part.get("counts")
    if isinstance(counts, Mapping) and variable == "lstatus":
        return [{"key": item.get("key"), "label": item.get("label"), "codes": None,
                 "ours": item.get("ours"), "ilostat": item.get("ilo")}
                for item in counts.get("shares") or []]
    if isinstance(counts, Mapping):
        total = counts.get("total") or {}
        return [{"key": row.get("key"), "label": row.get("label"), "codes": row.get("shown"),
                 "ours": _percent(row.get("ours"), total.get("ours")),
                 "ilostat": _percent(row.get("ilo"), total.get("ilo"))}
                for row in counts.get("rows") or []]
    return [{"key": row.get("key"), "label": row.get("label"), "codes": None,
             "ours": row.get("ours"), "ilostat": row.get("published")}
            for group in part.get("groups") or [] if not group.get("counts")
            for row in group.get("rows") or []]


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def figures(variable: str, ours: Sequence[Any], approach: Sequence[Any], drafts: Any, *,
            year: int | None, cache: Mapping[str, Any] | None) -> dict[str, Any]:
    """The five figures of each row: ours, the ILO approach, ILOSTAT, the
    gap now and the gap after, with the weight of ``drafts``. A row of
    fewer than MIN_PEOPLE people has no figure of ours or of the approach
    (draft_results.ilostat_part hides it). "moves" lists each pair of codes
    that the approach changes, with no count."""
    first = draft_results.ilostat_part(variable, ours, drafts, year=year, cache=cache,
                                         exact_shares=True)
    second = draft_results.ilostat_part(variable, approach, drafts, year=year, cache=cache,
                                          exact_shares=True)
    if not first or not second or not first.get("held") or not second.get("held"):
        return {"fault": NO_TABLE.format(variable=variable)}
    after = {row["key"]: row for row in _shares(variable, second)}
    rows = []
    for row in _shares(variable, first):
        mine, theirs = row["ours"], (after.get(row["key"]) or {}).get("ours")
        published = row["ilostat"]
        shown = mine is not None and theirs is not None
        rows.append({
            "key": row["key"], "label": row["label"], "codes": row["codes"],
            "ours": _round(mine) if shown else None,
            "approach": _round(theirs) if shown else None,
            "ilostat": _round(published),
            "gap_now": _round(mine - published) if shown and published is not None else None,
            "gap_after": (_round(theirs - published)
                          if shown and published is not None else None)})
    if not rows:
        return {"fault": NO_TABLE.format(variable=variable)}
    moves = sorted({(_code(old), _code(new)) for old, new in zip(ours, approach)
                    if _code(old) != _code(new)}, key=lambda pair: (str(pair[0]), str(pair[1])))
    return {"rows": rows, "moves": [list(pair) for pair in moves],
            "people": str((first.get("counts") or {}).get("people") or "the people of the table"),
            "weight": _weight_words(drafts)}


def _weight_words(drafts: Any) -> str:
    import benchmark_tools  # noqa: PLC0415

    return benchmark_tools.weight_words(drafts)


def compute(drafter: Any, slot: Any, variable: str, proposal: Mapping[str, Any] | None,
            spec: Mapping[str, Any]) -> dict[str, Any]:
    """The record value of one ILO approach: the spec, then the figures of
    code or one fault line. The draft store and the fill's proposal do not
    change."""
    value = copy.deepcopy(dict(spec))
    drafts = getattr(drafter, "drafts", None)
    if proposal is None or drafts is None or drafts.column(variable) is None:
        value["fault"] = NO_TABLE.format(variable=variable)
        return value
    try:
        candidate = checked_proposal(slot, proposal, spec["patch"])
    except Exception:  # noqa: BLE001 - the keep stays, with a fault line
        value["fault"] = REFUSED
        return value
    try:
        column = draft_column(drafter, variable, candidate)
    except _Waits as waits:
        value["fault"] = WAITS.format(names=approved_columns.names_text(waits.names))
        return value
    except Exception:  # noqa: BLE001 - the keep stays, with a fault line
        value["fault"] = FAILED
        return value
    value.update(figures(variable, list(drafts.column(variable)), column, drafts,
                         year=drafter.year, cache=drafter.cache))
    return value


def _known(*values: Any) -> bool:
    return all(isinstance(value, (int, float)) for value in values)


def candidate_figures(variable: str, column: Sequence[Any], drafts: Any, *,
                      year: int | None, cache: Mapping[str, Any] | None) -> dict[str, Any]:
    """The figures of one coding, with the weight of ``drafts``: ours,
    ILOSTAT and the gap of each count (also in percent of the ILOSTAT
    count), the same of each rate, and the distance to ILOSTAT.

    Added (2026-11-14, lstatus candidates). The distance is the sum of the
    gaps of the counts in percent and of the gaps of the rates in points,
    so a match of one count is not enough. A hidden figure gives no
    distance. With no ILOSTAT count table, the value has one fault line."""
    part = draft_results.ilostat_part(variable, column, drafts, year=year, cache=cache,
                                      exact_shares=True)
    counts = part.get("counts") if part and part.get("held") else None
    if not isinstance(counts, Mapping):
        return {"fault": NO_TABLE.format(variable=variable)}
    rows, rates = [], []
    for row in counts.get("rows") or []:
        mine, published = row.get("ours"), row.get("ilo")
        known = _known(mine, published) and published > 0
        rows.append({"key": row.get("key"), "label": row.get("label"), "ours": mine,
                     "ilostat": published, "gap": mine - published if known else None,
                     "percent": (_round(100.0 * (mine - published) / published)
                                 if known else None)})
    for share in counts.get("shares") or []:
        mine, published = share.get("ours"), share.get("ilo")
        rates.append({"key": share.get("key"), "label": share.get("label"),
                      "ours": _round(mine) if _known(mine) else None,
                      "ilostat": _round(published) if _known(published) else None,
                      "gap": _round(mine - published) if _known(mine, published) else None})
    gaps = [row["percent"] for row in rows] + [rate["gap"] for rate in rates]
    distance = (_round(sum(abs(gap) for gap in gaps))
                if gaps and None not in gaps else None)
    return {"counts": rows, "rates": rates, "distance": distance,
            "people": str(counts.get("people") or "the people of the table"),
            "weight": _weight_words(drafts)}


def rank(candidates: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The choice of code among the tested codings (Added 2026-11-14,
    lstatus candidates). "winner" is the number of the defensible coding
    with the smallest distance, or None. "close" lists each other
    defensible coding whose distance is less than CLOSE above it. A coding
    that is not defensible never wins. With equal distances, the coding
    that came first wins."""
    ranked = sorted((item for item in candidates
                     if item.get("defensible") is True and item.get("distance") is not None),
                    key=lambda item: item["distance"])
    if not ranked:
        return {"winner": None, "close": []}
    best = ranked[0]["distance"]
    return {"winner": ranked[0]["number"],
            "close": [item["number"] for item in ranked[1:]
                      if item["distance"] - best < CLOSE]}


def _codes_text(value: Any) -> str:
    return "blank" if value is None else str(value)


def note_text(variable: str, value: Mapping[str, Any]) -> str | None:
    """The do-file note of a set-aside approach, or None when code computed
    no figure. Code writes each figure."""
    if value.get("fault") or not value.get("rows"):
        return None
    moves = value.get("moves") or []
    moved = (f"{variable} " + ", ".join(f"{_codes_text(old)} to {_codes_text(new)}"
                                        for old, new in moves)) if moves else "no person"
    best = None
    for row in value["rows"]:
        now, after = row.get("gap_now"), row.get("gap_after")
        if now is None or after is None or abs(after) >= abs(now):
            continue
        if best is None or abs(now) - abs(after) > abs(best["gap_now"]) - abs(best["gap_after"]):
            best = row
    coding = (CLOSES.format(moves=moved, gap=f"{abs(best['gap_now']):.1f}", row=best["label"])
              if best is not None else MOVES.format(moves=moved))
    words = str(value["words"]).rstrip(".") + "."
    return NOTE.format(words=words, coding=coding, not_used=value["not_used"])


def shown(record: Mapping[str, Any] | None,
          proposal: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The ILO approach of a card when the card shows the block: a keep with
    figures of code, whose patch still changes the construction of the
    accepted proposal. With no proposal, the block shows."""
    if not isinstance(record, Mapping) or record.get("outcome") != KEPT:
        return None
    value = record.get(FIELD)
    if not isinstance(value, Mapping) or value.get("fault") or not value.get("rows"):
        return None
    if proposal is not None:
        try:
            patched = proposal_transport._apply_patch(proposal, list(value.get("patch") or []))
        except Exception:  # noqa: BLE001 - a patch that no longer applies shows no block
            return None
        if patched.get("construction") == proposal.get("construction"):
            return None
    return dict(value)


def _fold(text: str, room: int) -> list[str]:
    return textwrap.wrap(text, room, subsequent_indent="  ", break_on_hyphens=False) or [text]


def _figure(value: Any, gap: bool = False) -> str:
    """One figure of the table: a gap has its sign, and a zero has none."""
    if value is None:
        return "hidden"
    if round(value, 1) == 0:
        return "0.0"
    return f"{value:+.1f}" if gap else f"{value:.1f}"


def _count(value: Any) -> str:
    return "hidden" if value is None else f"{round(value):,}"


def _gap_percent(value: Any) -> str:
    if value is None:
        return "hidden"
    return "0.0%" if round(value, 1) == 0 else f"{value:+.1f}%"


def _numbers_text(numbers: Sequence[Any]) -> str:
    names = [str(number) for number in numbers]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def candidate_lines(screen: Any, record: Mapping[str, Any] | None) -> list[str]:
    """The table of the codings that the second look tested, or [] when the
    record holds none (Added 2026-11-14, lstatus candidates). Each coding
    has its words, its counts with the weight, the gaps to ILOSTAT and the
    distance. A flag line marks two close codings, a closer coding that the
    second look did not use, and a used coding that disagrees with icls_v."""
    value = record.get(CANDIDATES) if isinstance(record, Mapping) else None
    if not isinstance(value, Mapping) or not value.get("rows"):
        return []
    import proposal_review  # noqa: PLC0415 - it imports this module

    room = proposal_review.TABLE_TEXT_WIDTH
    flag = str((getattr(screen, "marks", None) or {}).get("flag") or "!") + " "
    variable = str(record.get("variable") or "")
    used, winner = value.get("used"), value.get("winner")
    close = list(value.get("close") or [])
    rows = sorted(value["rows"], key=lambda item: (item.get("distance") is None,
                                                   item.get("distance") or 0.0))
    first = value["rows"][0]
    counts = first.get("counts") or []
    lines = [*_fold(TESTED_HEAD.format(variable=variable), room), "",
             " " * TESTED_LABEL + "".join(f"{name:>{size}}" for name, size in TESTED_FIGURES),
             f"{'ILOSTAT':<{TESTED_LABEL}}" + "".join(
                 f"{_count(row.get('ilostat')):>{size}}"
                 for row, (_name, size) in zip(counts, TESTED_FIGURES))]
    for item in rows:
        words = str(item.get("words") or "").rstrip(".") + "."
        if item.get("defensible") is not True:
            words += TESTED_SET_ASIDE.format(against=str(item.get("against") or "").rstrip("."))
        if item.get("number") == used:
            words += TESTED_USED
        distance = item.get("distance")
        far = "hidden" if distance is None else f"{distance:.1f}"
        found = item.get("counts") or []
        lines += ["", *_fold(f"{item.get('number')}  {words}", room),
                  f"{'  ours':<{TESTED_LABEL}}" + "".join(
                      f"{_count(row.get('ours')):>{size}}"
                      for row, (_name, size) in zip(found, TESTED_FIGURES)),
                  f"{'  gap':<{TESTED_LABEL}}" + "".join(
                      f"{_gap_percent(row.get('percent')):>{size}}"
                      for row, (_name, size) in zip(found, TESTED_FIGURES))
                  + f"{far:>{TESTED_FIGURES[-1][1]}}"]
    lines += ["", *_fold(TESTED_DISTANCE, room),
              *_fold(TESTED_OURS.format(weight=first.get("weight") or "the weight",
                                        people=first.get("people") or "the people of the table"),
                     room)]
    if used is None:
        lines += _fold(TESTED_STOPPED, room)
    elif winner is not None and used != winner and used not in close:
        lines += _fold(flag + TESTED_NOT_USED.format(number=winner), room)
    if winner is not None and close:
        # CHANGED (2026-11-14, a stopped look used no coding, so the line names none).
        numbers = _numbers_text([winner, *close])
        words = (TESTED_CLOSE_STOPPED.format(numbers=numbers) if used is None
                 else TESTED_CLOSE.format(numbers=numbers, used=used))
        lines += _fold(flag + words, room)
    if value.get("icls_v"):
        lines += _fold(flag + TESTED_ICLS.format(number=used, icls=value["icls_v"]), room)
    return lines


def card_lines(screen: Any, root: Path | str,
               proposal: Mapping[str, Any] | None = None) -> list[str]:
    """The lines of the block ILO of a card, or [] when the card has no
    set-aside approach. ``proposal`` is the accepted proposal of the card;
    with None, code reads it from ``root``."""
    import proposal_review  # noqa: PLC0415 - it imports this module

    record = proposal_review.second_look_record(root)
    if proposal is None:
        try:
            proposal = proposal_review._accepted_proposal(Path(root))
        except Exception:  # noqa: BLE001 - with no proposal, the block shows
            proposal = None
    value = shown(record, proposal)
    # CHANGED (2026-11-14, lstatus candidates): the table of the tested
    # codings comes after the set-aside approach, or alone.
    tested = candidate_lines(screen, record)
    if value is None:
        return tested
    room = proposal_review.TABLE_TEXT_WIDTH
    numbers = sum(width for _name, width in FIGURES)
    variable = str(record.get("variable") or "")
    labels, named = [], False
    for row in value["rows"]:
        label = str(row.get("label") or row.get("key") or "")
        if row.get("codes"):
            label += f" ({variable} {row['codes']})" if not named else f" ({row['codes']})"
            named = True
        labels.append(label)
    width = min(max([LABEL_WIDTH, *[len(label) + 2 for label in labels]]), room - numbers)
    lines = [*_fold(HEAD + str(value["words"]), room), "",
             " " * width + "".join(f"{name:>{size}}" for name, size in FIGURES)]
    hidden = False
    for label, row in zip(labels, value["rows"]):
        cells = (_figure(row.get("ours")), _figure(row.get("approach")),
                 _figure(row.get("ilostat")), _figure(row.get("gap_now"), True),
                 _figure(row.get("gap_after"), True))
        hidden = hidden or row.get("ours") is None
        if len(label) + 1 > width:
            lines += textwrap.wrap(label, room, break_on_hyphens=False)
            label = ""
        lines.append(f"{label:<{width}}" + "".join(
            f"{cell:>{size}}" for cell, (_name, size) in zip(cells, FIGURES)))
    lines += ["", *_fold("not used: " + str(value["not_used"]), room), *_fold(USE, room),
              *_fold(OURS.format(weight=value.get("weight") or "the weight",
                                 people=value.get("people") or "the people of the table"),
                     room)]
    if hidden:
        lines += _fold(HIDDEN.format(count=draft_results.MIN_PEOPLE), room)
    return lines + (["", *tested] if tested else [])

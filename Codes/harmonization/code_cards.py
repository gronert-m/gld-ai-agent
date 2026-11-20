"""The cards of the automatic variables (build B2, S4).

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve". Spec S4: "Code computes educat4 and educat5 from
the approved educat7, industrycat4 from the approved industrycat10, and
occup_skill from the approved occup, with the recodes of the official
template ... No model call. Each gets the normal card, marked "computed by
code", after the card of its parent. A parent that is skipped or unresolved
makes it unresolved ("waits for educat7")."

An automatic variable has no contract and no payload task, so it has no
proposal attempt (decision B2-D13). Its records go in
Work/harmonization/variables/<v>/automatic/<id>/: derivation.json,
rendered-block.do (the template block), result.json (counts by code) and
checker.json. The id is the SHA-256 of the parent result_revision and the
formula_sha256, so a new parent result gives a new record and the card
opens again. The decision files approval.json and skip.json are in the same
folder. The "waits for" card writes its skip.json in
variables/<v>/automatic/waits-<parent state id>/.

CHANGED (2026-10-27, the review of an automatic card): the review at the
end of the run can open an approved card, or a card set to missing, again.
A new decision there moves the old decision records into the subfolder
replaced/<n> of the same folder, and saves the new record (_replace).

Stage 1 builds this library and its tests. The run loop calls
automatic_step() from stage 2. No record holds a data value: names, labels,
codes and counts only.

CHANGED (2026-10-01, B2 new constructions, stage 2): the two group cards of
SUR (B2 plan, section 1.3). The constants card shows the six survey
constants with their values and bases (spec S1), and the keys card shows the
parts of hhid and pid (spec S2). Each is one card with one decision:
[a] approve all, [k] skip, [c] code, and no [s], because no model is
involved. A decision saves one approval.json or skip.json in the attempt of
each member, with proposal_review.save_approval and save_skip. A survey
constant is a setting of the survey, not an answer, so the constants card
shows its value (CARD-RULES.md section 3).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_values  # noqa: E402
import checker_layer  # noqa: E402
import code_built  # noqa: E402
import constructions  # noqa: E402
import run_common  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import section_session  # noqa: E402
import template_adapter  # noqa: E402

FOLDER = "automatic"
DERIVATION = "derivation.json"
RESULT = "result.json"
CHECKER = "checker.json"
BLOCK = proposal_review.RENDERED_BLOCK
APPROVAL = proposal_review.APPROVAL_RECORD
SKIP = proposal_review.SKIP_RECORD
# CHANGED (2026-10-26, set to missing): the record of [m] in a record
# folder or a "waits for" folder. Owner, 2026-10-26: "a s k c and m for
# missing".
MISSING = proposal_review.MISSING_RECORD
# CHANGED (2026-10-27, the review of an automatic card): the decision
# records of a record folder, and the folder of the records that a later
# decision replaced (_replace). Owner, 2026-10-26: "if I approve the
# harmonization, then I realize I made a mistake. Can't I go back to it?".
DECISIONS = (APPROVAL, MISSING, SKIP)
REPLACED = "replaced"
WAITS_PREFIX = "waits-"
NEEDED = "An approved result of the parent variable."
_LABEL_VAR = re.compile(r'\s*label\s+var(?:iable)?\s+\w+\s+"(?P<label>[^"]*)"')


class CodeCardsError(run_common.RunError):
    """An automatic card cannot be made or saved. The message is value-free."""


@dataclass(frozen=True)
class ParentState:
    """The decision of the parent of one automatic variable.

    ``decision`` is "approved", "skipped", "unresolved" or "open".
    ``attempt`` is the id of the parent attempt that holds the decision.
    An approved parent gives its result column (``values``) and its approval
    identity (``identity``). ``proposal`` and ``diagnostics`` are the
    parent's proposal and the diagnostics of its result.json, for the
    universe block of the card."""

    name: str
    decision: str
    attempt: str | None = None
    values: Sequence[Any] | None = None
    identity: Mapping[str, Any] | None = None
    proposal: Mapping[str, Any] | None = None
    diagnostics: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class AutomaticInputs:
    """The trusted context of the automatic check: the survey, the input
    revision, the row keys and their columns."""

    survey_id: str
    input_revision: Mapping[str, Any]
    row_keys: tuple[str, ...]
    key_columns: Mapping[str, Sequence[Any]] = field(default_factory=dict)
    row_count: int = 0


def _sha256(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def trusted_record(variable: str) -> dict[str, Any]:
    """The pinned registry record of one automatic variable."""
    parent = constructions.AUTOMATIC_PARENT.get(variable)
    if parent is None:
        raise CodeCardsError(f"{variable} is not an automatic variable.")
    record = template_adapter.automatic_derivatives().get(variable)
    if not isinstance(record, Mapping) or record.get("parents") != [parent]:
        raise CodeCardsError(f"The pinned {variable} formula has another parent.")
    return dict(record)


def template_block(variable: str) -> str:
    return template_adapter.Template.from_path().block(variable)


def template_labels(variable: str) -> dict[int, str]:
    """The value labels of the template block of an automatic variable.

    CHANGED (2026-11-12, section 10): the block of industrycat4_2 has no
    `la de` line. Its `label values` line names the labels of the block of
    industrycat4, so the labels come from the block of the primary
    counterpart."""
    try:
        return constructions.automatic_labels(template_block(variable))
    except constructions.OperationError:
        primary = _PRIMARY_AUTOMATIC.get(variable)
        if primary is None:
            raise
        return constructions.automatic_labels(template_block(primary))


# The automatic variable of the primary job whose block defines the value
# labels that the block of a second-job automatic variable uses.
_PRIMARY_AUTOMATIC = {"industrycat4_2": "industrycat4", "occup_skill_2": "occup_skill"}


def variable_label(variable: str) -> str:
    """The `label var` text of the template block."""
    for line in template_block(variable).splitlines():
        found = _LABEL_VAR.fullmatch(line.rstrip())
        if found:
            return found["label"].strip()
    return variable


def record_id(parent_revision: str, formula_sha256: str) -> str:
    """The id of the records of one parent result and one pinned formula."""
    return hashlib.sha256(f"{parent_revision}:{formula_sha256}".encode(
        "utf-8")).hexdigest()


# Added (2026-11-14, [s] on every card): the talk on an automatic card
# gives a map from the parent codes to the codes of the card. The marker in
# the automatic folder names the parent result of the map. While the parent
# keeps that result, the card shows the record of the map. The record id
# then holds the sha256 of the map in place of the sha256 of the formula.
MAP_MARKER = "talk-map.json"
MAP_AGAIN_FLAG = ("Code computed {variable} again from the template after a "
                  "new approved result of {parent}. Your change of {variable} "
                  "in the talk is not in this result. [s] opens the talk to make "
                  "the change again.")


def code_key(value: Any) -> str:
    """The text of one parent code in a map: an integer code without ".0"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def map_marker(survey: Path, variable: str) -> dict[str, Any] | None:
    """The marker of the last accepted map of the talk, or None."""
    path = _folder(survey, variable, MAP_MARKER)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("map"), dict) \
        else None


def live_map(survey: Path, variable: str, parent: ParentState) -> dict[str, Any] | None:
    """The map of the talk while the parent keeps the result of the map."""
    marker = map_marker(survey, variable)
    revision = (parent.identity or {}).get("result_revision")
    if marker is None or parent.decision != "approved" \
            or marker.get("parent_result_revision") != revision:
        return None
    return dict(marker["map"])


def save_map(survey: Path, variable: str, parent: ParentState,
             code_map: Mapping[str, Any]) -> None:
    """Write the marker of a map that the talk accepted. A parent with no
    approval refuses the map."""
    revision = (parent.identity or {}).get("result_revision")
    if parent.decision != "approved" or not isinstance(revision, str):
        raise CodeCardsError(f"{parent.name} has no approved result.")
    path = _folder(survey, variable, MAP_MARKER)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema_version": "1.0", "variable": variable, "parent": parent.name,
        "parent_result_revision": revision, "map": dict(code_map["map"])},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")


_CODE_TEXT = re.compile(r"-?[0-9]+")


def map_block(variable: str, code_map: Mapping[str, Any] | None) -> str:
    """The template block, with one replace line after the recode line for
    each parent code of the map. With no map, the template block."""
    block = template_block(variable)
    if not code_map:
        return block
    parent = constructions.AUTOMATIC_PARENT[variable]
    lines = block.split("\n")
    at = _map_line(variable, lines)
    extra = []
    for key, code in code_map.items():
        if not _CODE_TEXT.fullmatch(str(key)) \
                or (code is not None and not _CODE_TEXT.fullmatch(str(code))):
            raise CodeCardsError(f"The map of {variable} holds a code that is not a number.")
        extra.append(f"\treplace {variable} = {'.' if code is None else code} "
                     f"if {parent} == {key}")
    return "\n".join(lines[:at] + extra + lines[at:])


def _map_line(variable: str, lines: Sequence[str]) -> int:
    """The index where the replace lines of a map go. CHANGED (2026-11-14,
    a block with no recode line): the lines go after the recode line, else
    after the last line that sets the variable, else before the labels."""
    words = [line.strip().split() for line in lines]
    for index, word in enumerate(words):
        if word[:1] == ["recode"]:
            return index + 1
    sets = [index for index, word in enumerate(words)
            if word[:1] in (["gen"], ["replace"]) and variable in word[1:3]]
    if sets:
        return sets[-1] + 1
    for index, word in enumerate(words):
        if word[:1] in (["la"], ["label"]):
            return index
    raise CodeCardsError(f"The block of {variable} has no place for the map.")


def _mapped(values: Sequence[Any], parents: Sequence[Any],
            code_map: Mapping[str, Any] | None) -> list[Any]:
    """``values`` with the code of the map for each parent code that the map
    names. A null code of the map gives missing."""
    if not code_map:
        return list(values)
    result = []
    for value, parent in zip(values, parents):
        key = None if checker_layer.missing(parent) else code_key(parent)
        if key in code_map:
            value = None if code_map[key] is None else int(code_map[key])
        result.append(value)
    return result


def waits_id(parent: ParentState) -> str:
    """The id of the "waits for" record of one parent decision."""
    return WAITS_PREFIX + _sha256([parent.name, parent.decision,
                                   parent.attempt or ""])[:24]


def _root(survey: Path) -> Path:
    return run_common._harmonization_root(Path(survey))


def _folder(survey: Path, variable: str, name: str) -> Path:
    root = _root(survey)
    folder = root / "variables" / variable / FOLDER / name
    section_session._assert_confined_output(folder, root)
    return folder


def record_folder(survey: Path, variable: str, parent: ParentState) -> Path:
    """The record folder of the automatic card of an approved parent."""
    revision = (parent.identity or {}).get("result_revision")
    if parent.decision != "approved" or not isinstance(revision, str):
        raise CodeCardsError(f"{parent.name} has no approved result.")
    record = trusted_record(variable)
    # CHANGED (2026-11-14, [s] on every card): the record of the map of the
    # talk while the parent keeps the result of the map.
    code_map = live_map(survey, variable, parent)
    return _folder(survey, variable, record_id(
        revision, _sha256(code_map) if code_map else record["formula_sha256"]))


def waits_folder(survey: Path, variable: str, parent: ParentState) -> Path:
    return _folder(survey, variable, waits_id(parent))


# The field of a copied "waits for" skip: the waits folder of the skip that
# the person typed (Added 2026-10-16, resume change, check round 1).
CARRIED_FROM = "carried_from"


def carry_waits(survey: Path, variable: str, old: ParentState,
                new: ParentState) -> bool:
    """Copy the skip of the "waits for" card of ``variable`` from the parent
    attempt ``old`` to the carried parent attempt ``new`` (Added 2026-10-16,
    resume change, check round 1). Free: no model call.

    The waits id holds the parent attempt (waits_id), and a yes to the
    resume question gives the parent a carried attempt. Without the copy,
    the card asks again for a decision that the person made. The copy names
    the new parent attempt, as the export check of export_do wants. True
    when the new folder holds a skip."""
    kinds = ("skipped", "unresolved")
    if old.decision not in kinds or new.decision not in kinds \
            or old.name != new.name or not old.attempt or not new.attempt:
        return False
    source = waits_folder(survey, variable, old)
    target = waits_folder(survey, variable, new)
    if decision(target) == "skip":
        return True
    if not (source / SKIP).is_file():
        return False
    record = _read(source / SKIP)
    if (record.get("decision"), record.get("variable"), record.get("waits_for"),
            record.get("parent_attempt")) != ("skip", variable, old.name, old.attempt):
        return False
    _save(target, SKIP, {**record, "parent_decision": new.decision,
                         "parent_attempt": new.attempt,
                         CARRIED_FROM: source.name})
    return True


def _codes_summary(values: Sequence[Any], labels: Mapping[int, str]) -> dict[str, Any]:
    """The counts by code with the template labels, then Missing, and the
    rows with a value outside the codes."""
    total = len(values)
    counts = {code: 0 for code in labels}
    missing = unexpected = 0
    for value in values:
        if checker_layer.missing(value):
            missing += 1
        elif isinstance(value, (int, float)) and not isinstance(value, bool) \
                and float(value).is_integer() and int(value) in counts:
            counts[int(value)] += 1
        else:
            unexpected += 1

    def share(count: int) -> float:
        return round(100 * count / total, 1) if total else 0.0

    distribution = [{"code": code, "label": labels[code], "rows": counts[code],
                     "percent": share(counts[code])} for code in sorted(labels)]
    distribution.append({"code": None, "label": "Missing", "rows": missing,
                         "percent": share(missing)})
    return {"form": "codes", "total_rows": total, "distribution": distribution,
            "unexpected_rows": unexpected}


def compute(variable: str, parent: ParentState,
            inputs: AutomaticInputs,
            code_map: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Compute and check one automatic variable from its approved parent.

    The executed values come from the parsed pinned formula and the
    expected values from the hand maps of the official template, so the
    mapping check compares two independent forms. The check also gets the
    trusted revision and row-key context, the approval identity of the
    parent, the universe of the parent (its nonmissing rows) and the codes
    of the template block. The result holds no data value."""
    if parent.decision != "approved" or parent.values is None \
            or not isinstance(parent.identity, Mapping):
        raise CodeCardsError(f"{parent.name} has no approved result.")
    record = trusted_record(variable)
    parents = list(parent.values)
    # CHANGED (2026-11-14, [s] on every card): a map of the talk changes the
    # codes that it names, in the values and in the expected values.
    values = _mapped(constructions.automatic_values(variable, parents,
                                                    record["formula"]),
                     parents, code_map)
    expected = _mapped(constructions.automatic_expected(variable, parents),
                       parents, code_map)
    labels = template_labels(variable)
    keys = list(inputs.row_keys)
    before = {**{name: inputs.key_columns[name] for name in keys},
              parent.name: parents}
    after = {**before, variable: values}
    identity = dict(parent.identity)
    context = {
        "expected_revision": inputs.input_revision,
        "actual_revision": inputs.input_revision,
        "row_keys": keys,
        "row_key_receipt": {"input_revision": inputs.input_revision,
                            "row_keys": keys, "row_count": len(parents)},
        "expected_survey_id": inputs.survey_id,
        "approved_dependencies": {parent.name: identity},
        "actual_dependency_revisions": {parent.name: identity.get("result_revision")},
        "derivation": dict(record),
        "trusted_derivation_registry": {variable: dict(record)},
        "expected_values": expected,
        "universe_mask": [not checker_layer.missing(value) for value in parents],
        "automatic_codes": sorted(labels),
    }
    report = checker_layer.check_result(variable, before, after, proposal=None,
                                        context=context)
    return {
        "record": record,
        "values": values,
        "result_revision": proposal_executor._result_revision(values, variable),
        "summary": _codes_summary(values, labels),
        "outside_with_value": sum(
            checker_layer.missing(parent_value) and not checker_layer.missing(value)
            for parent_value, value in zip(parents, values)),
        "report": report,
    }


def _pointer(path: Path) -> dict[str, str]:
    return {"ref": path.name, "sha256": proposal_review._sha256(path)}


def write_records(survey: Path, variable: str, parent: ParentState,
                  inputs: AutomaticInputs) -> Path:
    """Write the records of the automatic card of an approved parent, or
    verify the records of an earlier run. Returns the record folder."""
    folder = record_folder(survey, variable, parent)
    code_map = live_map(survey, variable, parent)
    computed = compute(variable, parent, inputs, code_map)
    record = computed["record"]
    folder.mkdir(parents=True, exist_ok=True)
    section_session._assert_confined_output(folder, _root(survey))
    try:
        proposal_review._write_json_immutable(folder / DERIVATION, {
            "schema_version": "1.0",
            "variable": variable,
            "parent": parent.name,
            "parent_result_revision": parent.identity["result_revision"],
            "formula_sha256": record["formula_sha256"],
            "provenance": record["provenance"],
            **({"code_map": code_map} if code_map else {}),
        })
        proposal_review._write_immutable(folder / BLOCK,
                                         map_block(variable, code_map).encode("utf-8"))
        # The record depends on the parent result and the pinned formula
        # only, so a later run writes the same bytes. The universe words of
        # the card come from the parent at render time.
        proposal_review._write_json_immutable(folder / RESULT, {
            "schema_version": "1.0",
            "variable": variable,
            "result_revision": computed["result_revision"],
            "rendered_block": _pointer(folder / BLOCK),
            "summary": computed["summary"],
            "outside_with_value": computed["outside_with_value"],
        })
        proposal_review._write_json_immutable(folder / CHECKER, {
            "schema_version": "1.0",
            "variable": variable,
            "result_revision": computed["result_revision"],
            "status": computed["report"]["status"],
            "result": _pointer(folder / RESULT),
            "report": computed["report"],
        })
    except proposal_review.ProposalReviewError as error:
        raise CodeCardsError(f"The {variable} records of an earlier run differ "
                             f"({type(error).__name__}).") from None
    return folder


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise CodeCardsError(f"{path.name} is not a readable record.") from None
    if not isinstance(value, dict):
        raise CodeCardsError(f"{path.name} is not a readable record.")
    return value


def decision(folder: Path) -> str | None:
    """"approve", "missing", "skip" or None for one record folder.

    CHANGED (2026-10-26, set to missing): "missing" for a missing.json. An
    approval or a missing.json is final; a skip before it stays as its audit
    record.

    CHANGED (2026-10-27, the review of an automatic card): the review at the
    end of the run can replace an approval or a missing.json. The old
    records then go to replaced/<n> (_replace), so this function reads the
    new decision only."""
    if (folder / APPROVAL).is_file():
        return "approve"
    if (folder / MISSING).is_file():
        return "missing"
    if (folder / SKIP).is_file():
        return "skip"
    return None


def automatic_outcome(survey: Path, variable: str, parent: ParentState) -> str:
    """The class of one automatic variable for the counts: approved,
    skipped, unresolved or open. A skip of a "waits for" card is
    unresolved (decision B1-19 of the run counts).

    CHANGED (2026-10-26, set to missing): "missing" for a card that the
    person set to missing, the "waits for" card included."""
    if parent.decision == "approved":
        found = decision(record_folder(survey, variable, parent))
        return {"approve": "approved", "missing": "missing",
                "skip": "skipped"}.get(found or "", "open")
    if parent.decision in ("skipped", "unresolved"):
        found = decision(waits_folder(survey, variable, parent))
        return {"missing": "missing", "skip": "unresolved"}.get(found or "", "open")
    return "open"


def _what(variable: str, parent: str) -> list[str]:
    labels = template_labels(variable)
    codes = ", ".join(f"{code} {label}" for code, label in sorted(labels.items()))
    return proposal_review._fold(
        f"{variable_label(variable)} (GLD: {codes}), computed by code from the "
        f"approved {parent}")


# The widest stored column of the recode table of an automatic card: the
# cut width of before, 34, and two spaces (Added 2026-10-27, card no cuts).
STORED_WIDEST = 36


def _logic(variable: str, parent: str,
           code_map: Mapping[str, Any] | None = None) -> list[str]:
    """The recode table: each parent code with its contract label, to the
    GLD code with its template label.

    CHANGED (2026-10-27, card no cuts): the code with its label and the GLD
    value are whole, and each wraps inside its column
    (proposal_review._recode_row). They were cut with "..."."""
    record = trusted_record(variable)
    labels = template_labels(variable)
    knowledge = proposal_review._knowledge(parent)
    rows = []
    for item in knowledge.get("value_labels") or []:
        if not isinstance(item, Mapping):
            continue
        code = item.get("value")
        result = _mapped(constructions.automatic_values(
            variable, [code], record["formula"]), [code], code_map)[0]
        stored = (f"{proposal_review._scalar_text(code)} "
                  f"{proposal_review._terminal_text(item.get('label')).strip()}").strip()
        target = ("missing" if result is None
                  else f"{result} ({labels.get(int(result), 'no label')})")
        rows.append((stored, target))
    width = min(max([len("missing"), *(len(stored) for stored, _ in rows)]) + 2,
                STORED_WIDEST)
    room = proposal_review.LINE_LIMIT - proposal_review.CARD_LABEL - 2 - width - 4
    lines = [f"recode {parent} to {variable} (the official template block)"
             if not code_map else
             f"recode {parent} to {variable} (the template with your change)"]
    lines += [line for stored, target in rows
              for line in proposal_review._recode_row(stored, width, target, room)]
    lines.append(f"  {'missing':<{width}}-> missing")
    return lines


def _numbers(screen: plan_page.Screen, parent: ParentState,
             result: Mapping[str, Any]) -> list[str]:
    summary = result["summary"]
    proposal = parent.proposal if isinstance(parent.proposal, Mapping) \
        else {"scope": {"applies_if": {"always": True}}}
    categories = [(f"{item['code']} {item['label']}", item["rows"])
                  for item in summary["distribution"] if item["code"] is not None]
    missing = sum(item["rows"] for item in summary["distribution"]
                  if item["code"] is None)
    diagnostics = dict(parent.diagnostics) if isinstance(parent.diagnostics, Mapping) \
        else {}
    # The people outside the universe of the parent (a blank parent) with a
    # value: the trusted_universe check counts them, and the result keeps it.
    diagnostics["answered_anyway_rows"] = result.get("outside_with_value", 0)
    # CHANGED (2026-10-08, the lstatus universe, check round 2): the card
    # copies the counts of the parent, so it takes the universe words of the
    # parent card too. When the parent result holds the template universe
    # (industrycat10 or occup with the approved lstatus), the people outside
    # the group count with "not asked", and the universe line names the
    # group, for example "employed (lstatus = 1)". Else the card keeps its
    # lines. The pending line stays on the card of the parent, because the
    # card has only the diagnostics of the parent result. Owner, 2026-10-08:
    # "the universe for potential_lf and nlfreason should be the out of
    # labor force".
    # CHANGED (2026-10-09, the lstatus group): the people of the parent
    # outside the group who answered the parent's source are not this
    # card's people, so the card shows no flag of them (group_answers).
    status, words, shown = proposal_review.lstatus_universe(
        proposal, {"diagnostics": diagnostics}, stata=True)
    applied = status == "applied"
    # CHANGED (2026-11-04, benchmark weights): code computes no weighted
    # share for the card of an automatic variable yet, so the card says
    # that its shares count rows (proposal_review._weighted_lines).
    return proposal_review._universe_numbers(
        screen, shown if applied else proposal, total=summary["total_rows"],
        diagnostics=diagnostics, categories=categories,
        other=summary["unexpected_rows"], missing=missing, blank_label="Blank",
        universe=words if applied else None, group_answers=False,
        weighted=proposal_review.NOT_COMPUTED_NUMBERS)


def render_automatic(screen: plan_page.Screen, survey_id: str, variable: str,
                     parent: ParentState, folder: Path,
                     code_map: Mapping[str, Any] | None = None,
                     notes: Sequence[str] = ()) -> str:
    """Print the card of one automatic variable. Returns the checker status."""
    result = _read(folder / RESULT)
    checker = _read(folder / CHECKER)
    # CHANGED (2026-10-02, card titles): the survey box shows once, and the
    # title box names the template section and the agent of the parent.
    proposal_review.card_box(screen, survey_id, [variable])
    proposal_review._block(screen, "WHAT", _what(variable, parent.name))
    proposal_review._block(screen, "SOURCE", [
        f"{'source variable':<16}{'kind':<16}",
        f"{parent.name:<16}{'approved GLD':<16}"])
    proposal_review._block(screen, "LOGIC", _logic(variable, parent.name, code_map))
    proposal_review._block(screen, "NUMBERS", _numbers(screen, parent, result))
    if notes:
        proposal_review._block(screen, "NOTES",
                               proposal_review.notes_lines(screen, notes))
    # CHANGED (2026-10-01, B4b item 15): no CHECKER block. The verdict prints
    # the check lines. Owner, 2026-10-01: "Can we also remove the checker in
    # the output? we dont need that".
    screen.rule("")
    proposal_review._verdict(screen, checker)
    return str(checker.get("status"))


def render_waits(screen: plan_page.Screen, survey_id: str, variable: str,
                 parent: ParentState) -> None:
    """Print the "waits for <parent>" card, in the layout of the B1
    unresolved card."""
    # CHANGED (2026-10-02, card titles): the short title.
    proposal_review.card_box(screen, survey_id, [variable])
    proposal_review._block(screen, "WHAT", _what(variable, parent.name)
                           + ["proposal: unresolved"])
    proposal_review._block(screen, "LOGIC", [f"waits for {parent.name}"])
    # CHANGED (2026-10-26, screen layout): the NOTES bullets of the mockup.
    proposal_review._block(screen, "NOTES", proposal_review.notes_lines(screen, [
        "needed: " + NEEDED, f"limit: {parent.name} has no approved result."]))
    screen.rule("")
    screen.mark("flag", proposal_review.UNRESOLVED_FLAG, whole=True)


def _save(folder: Path, name: str, record: Mapping[str, Any]) -> Path:
    path = folder / name
    folder.mkdir(parents=True, exist_ok=True)
    proposal_review._write_json_immutable(path, record)
    return path


def _replace(folder: Path) -> Path | None:
    """Move the decision records of one record folder into a new folder
    replaced/<n>, before a new decision replaces them. n counts from 1.
    It returns the new folder, or None when the folder holds no decision.

    Added (2026-10-27, the review of an automatic card). The review at the
    end of the run opens an approved card, or a card set to missing, again.
    Owner, 2026-10-26: "if I approve the harmonization, then I realize I
    made a mistake. Can't I go back to it?". A new decision there replaces
    the old one. The old records keep their bytes in replaced/<n>, so the
    card log still reads them, and every other reader of the folder sees
    the new decision only."""
    found = [folder / name for name in DECISIONS if (folder / name).is_file()]
    if not found:
        return None
    number = 1
    while (folder / REPLACED / str(number)).exists():
        number += 1
    target = folder / REPLACED / str(number)
    section_session._assert_confined_output(target, folder)
    target.mkdir(parents=True)
    for path in found:
        path.replace(target / path.name)
    return target


def _save_missing(folder: Path, variable: str, fields: Mapping[str, Any]) -> Path:
    """The missing.json of one automatic card or "waits for" card (Added
    2026-10-26, set to missing)."""
    return _save(folder, MISSING, {
        "schema_version": "1.0", "decision": "missing",
        "decided_at_utc": proposal_review._utc_now(), "variable": variable,
        **fields, "reason": proposal_review.MISSING_REASON})


def _save_values(survey: Path, variable: str, parent: ParentState, folder: Path,
                 revision: str, screen: plan_page.Screen) -> None:
    """Write the values file of an approved automatic variable, so the
    export does not compute it again (Added 2026-11-12, saved approved
    values; approved_values.py has the choice of the owner).

    The values come from the pinned formula and the approved parent, as in
    compute(). The file is written only when they give the approved
    result_revision. The identity is the one that the export builds for an
    automatic variable. The records of the card still hold no data value. A
    write that fails gives one dim line and the approval stays."""
    if parent.values is None or not isinstance(parent.identity, Mapping):
        return
    try:
        values = _mapped(constructions.automatic_values(
            variable, list(parent.values), trusted_record(variable)["formula"]),
            list(parent.values), live_map(survey, variable, parent))
    except Exception:  # noqa: BLE001 - the export computes the values again
        return
    line = approved_values.save(
        survey, variable, folder, values,
        {**parent.identity, "result_revision": revision},
        approved_values.inputs({parent.name: parent.identity.get("result_revision")}),
        rewrite=False)
    if line:
        screen.dim(line)


def automatic_step(survey: Path, variable: str, parent: ParentState, *,
                   inputs: AutomaticInputs, screen: plan_page.Screen,
                   again: bool = False,
                   converse: Callable[[Path], bool] | None = None,
                   lister: bool = False) -> str:
    """Show the card of one automatic variable and save one decision.

    An approved parent gives the automatic card with the keys [a] [k] [c]
    and no [s]. A skipped or unresolved parent gives the "waits for
    <parent>" card with the key [k] only. A decision of an earlier run
    counts only for the same parent result (the record id), so the step
    returns "done" with no card. End of input returns "paused". The parent
    must have a decision; an open parent raises CodeCardsError.

    CHANGED (2026-10-26, set to missing): [m] follows [k] on both cards and
    saves missing.json in the folder of the card. ``again`` shows a card
    with a skip again (the review at the end of the run); [k] then keeps
    the skip.

    CHANGED (2026-10-27, the review of an automatic card): ``again`` shows
    the card whatever its decision, with all its keys. Before, a card with
    an approval or a missing.json did not show again, so a typed name at
    the review question opened no card. Owner, 2026-10-26: "if I approve
    the harmonization, then I realize I made a mistake. Can't I go back to
    it?". The same decision keeps its record. Another decision moves the
    approval or the missing.json, with a skip before it, into replaced/<n>
    (_replace) and saves the new record. A skip stays as the audit record
    of a later approval or missing.json, as before. The end of input saves
    nothing, so the decision of before stays.

    CHANGED (2026-11-14, [s] on every card): ``converse`` is the talk of the
    card. With it, both cards show "[s] spawn agent (billable)", and [s]
    calls it with the folder of the card. A map that the talk accepted
    gives the card of the map with no decision. After a new parent result,
    the template card shows MAP_AGAIN_FLAG.

    CHANGED (2026-11-20, the review key): with ``lister``, both cards end
    their keys with "[r] review the cards". The answer r saves nothing and
    returns proposal_review.LIST_OUTCOME. False changes nothing."""
    if parent.name != constructions.AUTOMATIC_PARENT.get(variable):
        raise CodeCardsError(f"{parent.name} is not the parent of {variable}.")
    prompt = proposal_review._key_prompt(screen, variable)
    if parent.decision in ("skipped", "unresolved"):
        folder = waits_folder(survey, variable, parent)
        found = decision(folder)
        if found is not None and not again:
            return "done"
        render_waits(screen, inputs.survey_id, variable, parent)
        keys = proposal_review._key_row(screen, approvable=False, code=False,
                                        spawn=converse is not None,
                                        lister=lister)
        while True:
            screen.blank()
            screen.line(keys)
            answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
            if answer is None:
                screen.end_prompt_line()
                screen.dim("No review decision was saved.")
                return "paused"
            folded = answer.strip().casefold()
            if lister and folded in proposal_review.LIST_ANSWERS:
                return proposal_review.LIST_OUTCOME
            if folded in {"a", "approve"}:
                screen.mark("fail", "An unresolved card cannot be approved.",
                            whole=True)
                continue
            if folded in {"s", "spawn"} and converse is not None:
                converse(folder)
                continue
            if folded in {"k", "skip", "skip for now"}:
                if found == "missing":
                    _replace(folder)
                if not (folder / SKIP).is_file():
                    _save(folder, SKIP, {
                        "schema_version": "1.0", "decision": "skip",
                        "decided_at_utc": proposal_review._utc_now(),
                        "variable": variable, "waits_for": parent.name,
                        "parent_decision": parent.decision,
                        "parent_attempt": parent.attempt})
                approved_values.forget_variable(survey, variable)
                screen.mark("flag", f"{variable} skipped for now", whole=True)
                return "done"
            if folded in {"m", "missing", "set to missing"}:
                if found != "missing":
                    _save_missing(folder, variable, {
                        "waits_for": parent.name, "parent_decision": parent.decision,
                        "parent_attempt": parent.attempt})
                approved_values.forget_variable(survey, variable)
                screen.mark("done", proposal_review.MISSING_DONE.format(
                    variable=variable), whole=True)
                return "done"
    if parent.decision != "approved":
        raise CodeCardsError(f"{parent.name} has no decision yet.")
    found = decision(record_folder(survey, variable, parent))
    if found is not None and not again:
        return "done"
    folder = write_records(survey, variable, parent, inputs)
    code_map = live_map(survey, variable, parent)
    marker = map_marker(survey, variable)
    notes = ([proposal_review.FlagNote(MAP_AGAIN_FLAG.format(
        variable=variable, parent=parent.name))]
        if marker is not None and code_map is None else [])
    status = render_automatic(screen, inputs.survey_id, variable, parent, folder,
                              code_map, notes)
    keys = proposal_review._key_row(screen, approvable=status in {"pass", "review"},
                                    code=True, spawn=converse is not None,
                                    lister=lister)
    while True:
        screen.blank()
        screen.line(keys)
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            screen.dim("No review decision was saved.")
            return "paused"
        folded = answer.strip().casefold()
        if lister and folded in proposal_review.LIST_ANSWERS:
            return proposal_review.LIST_OUTCOME
        if folded in {"c", "code"}:
            for line in map_block(variable, code_map).rstrip("\n").splitlines():
                screen.line(proposal_review._code_line(screen, line))
            continue
        if folded in {"s", "spawn"}:
            if converse is None:
                screen.mark("fail", proposal_review.CODE_BUILT_NO_SPAWN, whole=True)
            elif converse(folder):
                return automatic_step(survey, variable, parent, inputs=inputs,
                                      screen=screen, again=again,
                                      converse=converse, lister=lister)
            continue
        if folded in {"k", "skip", "skip for now"}:
            if found in {"approve", "missing"}:
                _replace(folder)
            if not (folder / SKIP).is_file():
                _save(folder, SKIP, {
                    "schema_version": "1.0", "decision": "skip",
                    "decided_at_utc": proposal_review._utc_now(),
                    "variable": variable,
                    "result": _pointer(folder / RESULT),
                    "checker": _pointer(folder / CHECKER)})
            # A decision with no result: the values of the approval of
            # before do not stay on the disk (2026-11-12).
            approved_values.forget_variable(survey, variable)
            screen.mark("flag", f"{variable} skipped for now", whole=True)
            return "done"
        if folded in {"m", "missing", "set to missing"}:
            if found == "approve":
                _replace(folder)
            if found != "missing":
                _save_missing(folder, variable, {
                    "parent": parent.name, "result": _pointer(folder / RESULT),
                    "checker": _pointer(folder / CHECKER)})
            approved_values.forget_variable(survey, variable)
            screen.mark("done", proposal_review.MISSING_DONE.format(variable=variable),
                        whole=True)
            return "done"
        if folded in {"a", "approve"}:
            if status not in {"pass", "review"}:
                screen.mark("fail", f"A {status} result cannot be approved.",
                            whole=True)
                continue
            # CHANGED (2026-10-01, B4b item 15): no "Type reviewed" prompt.
            # [a] is the acknowledgement of a review result. The spec: "The
            # "Type reviewed" prompt goes away."
            acknowledged = status == "review"
            result = _read(folder / RESULT)
            if found == "missing":
                _replace(folder)
            if found != "approve":
                _save(folder, APPROVAL, {
                    "schema_version": "1.0", "decision": "approve",
                    "decided_at_utc": proposal_review._utc_now(),
                    "variable": variable, "review_acknowledged": acknowledged,
                    "checker_status": status,
                    "result_revision": result["result_revision"],
                    "parent": parent.name,
                    "parent_result_revision": parent.identity["result_revision"],
                    "derivation": _pointer(folder / DERIVATION),
                    "result": _pointer(folder / RESULT),
                    "checker": _pointer(folder / CHECKER)})
            _save_values(survey, variable, parent, folder,
                         result["result_revision"], screen)
            screen.mark("done", f"{variable} approved", whole=True)
            return "done"


# ---------------------------------------------------------------------------
# the group cards of SUR (2026-10-01, B2 stage 2)
# ---------------------------------------------------------------------------

CONSTANTS_TITLE = "survey constants"
KEYS_TITLE = "hhid and pid"
CONSTANTS_WHAT = ("The survey constants, by code from the folder names. No "
                  "model call.")
CONSTANTS_NOTE = ("A wrong value means a wrong folder name. Rename the folder "
                  "and run again.")
KEYS_WHAT = ("The household and person keys, by code from the confirmed key "
             "of harmonization-prep. No model call.")
# CHANGED (2026-11-04, rotation panel): the answer of review_group when the
# person presses [t] on the keys card. section_run saves the choice and
# writes new attempts of hhid and pid.
TIME_PART = "time_part"
# The NOTES lines of a rotation panel (ROTATION-PANEL.md, section c.4).
PANEL_NOTES = ("pid links the periods only through the key of the NSO.",
               "A person who moves to another household gets a new pid.")
_STATUS_ORDER = ("pass", "review", "blocked", "fail")


def worst_status(statuses: Sequence[str]) -> str:
    """The worst checker status of the members: fail, blocked, review, pass."""
    found = [status if status in _STATUS_ORDER else "fail" for status in statuses]
    return max(found, key=_STATUS_ORDER.index) if found else "fail"


def _group_records(roots: Sequence[Path]) -> list[tuple[str, Path, dict, dict, dict]]:
    """(variable, root, proposal, result, checker) of each member."""
    records = []
    for root in roots:
        root = proposal_review._attempt_root(root)
        proposal, result, checker = proposal_review._display_records(root)
        records.append((proposal_review._attempt_variable(root), root, proposal,
                        result, checker))
    return records


def _group_blocking_lines(screen: plan_page.Screen,
                          records: Sequence[tuple[str, Path, dict, dict, dict]]
                          ) -> list[str]:
    """One check line for each failed or blocked check of a member, with
    the name of the member first: "<member>: <check words>: <message>".

    CHANGED (2026-10-01, B4b item 15): this replaces the CHECKER block of the
    group card, with its member status line. Owner, 2026-10-01: "Can we also
    remove the checker in the output? we dont need that". A review or pass
    finding gives no line (the approved default: the review lines do not
    move to NOTES).

    CHANGED (2026-10-09, the lstatus group): a long line wraps at words
    (proposal_review.fail_lines), in place of a cut with "...". Owner rule
    since 2026-10-08: "we don't like trunctation.... dont put ..."."""
    return [line for name, _root, _proposal, _result, checker in records
            for text in proposal_review.check_line_texts(checker)
            for line in proposal_review.fail_lines(screen, f"{name}: {text}")]


def _review_flag_lines(screen: plan_page.Screen,
                       records: Sequence[tuple[str, Path, dict, dict, dict]],
                       *, skip: Sequence[str] = ()) -> list[str]:
    """One flag line for each review of a content check of a member, with
    the name of the member first, for example "year: differs from the
    documented value 2023: 4 people" (proposal_review.content_review_text).
    ``skip`` names the checks whose count another line of the card shows.

    Added (2026-10-27, check audit). These checks gave fail, and the verdict
    printed their lines. They give review now, so [a] stays open, and this
    line shows the count in NUMBERS. Owner, 2026-10-17: "checks flag, never
    block"."""
    lines: list[str] = []
    for name, _root, proposal, _result, checker in records:
        report = checker.get("report") if isinstance(checker, Mapping) else None
        for finding in (report if isinstance(report, Mapping) else {}).get(
                "findings") or []:
            if not isinstance(finding, Mapping) or finding.get("check") in skip:
                continue
            text = proposal_review.content_review_text(finding, proposal)
            if text is not None:
                lines += proposal_review.flag_fold(
                    screen, "flag", f"{name}: {text}",
                    proposal_review.LINE_LIMIT - proposal_review.CARD_LABEL - 8)
    return lines


def _summary_rows(result: Mapping[str, Any]) -> tuple[int, int, int | None]:
    """(rows, blank rows, distinct values) of a result summary."""
    summary = result.get("summary") if isinstance(result, Mapping) else None
    summary = summary if isinstance(summary, Mapping) else {}
    total = proposal_review._count(summary.get("total_rows"))
    # CHANGED (2026-10-01, B2 new constructions, stage 3): a number (year)
    # has the numbers form, with the same two counts (spec S6).
    if summary.get("form") in ("counts", "numbers"):
        return (total, proposal_review._count(summary.get("missing_rows")),
                proposal_review._count(summary.get("distinct_values")))
    if summary.get("form") == "codes":
        blank = sum(proposal_review._count(item.get("rows"))
                    for item in summary.get("distribution") or []
                    if isinstance(item, Mapping) and item.get("code") is None)
        values = sum(1 for item in summary.get("distribution") or []
                     if isinstance(item, Mapping) and item.get("code") is not None
                     and proposal_review._count(item.get("rows")))
        return total, blank, values
    return total, proposal_review._count(summary.get("missing_rows")), None


def render_constants_card(screen: plan_page.Screen,
                          records: Sequence[tuple[str, Path, dict, dict, dict]]
                          ) -> None:
    """The constants card: one table of variable, value and basis (spec S1).

    The value of a survey constant is a setting of the survey, so the card
    shows it. A constant whose folder name does not fit is not a member:
    NOTES names it, and the SUR fill proposes it."""
    # CHANGED (2026-10-02, card titles): the title holds the places and the
    # names of the members, for example "Survey & ID (SUR) 1-6/14 ·
    # harmonization, countrycode, ...", cut to the box width.
    # CHANGED (2026-10-27, card no cuts): a long title wraps inside the box
    # (proposal_review.title_lines).
    proposal_review.card_box(screen, records[0][2].get("survey_id") or "survey",
                             [name for name, *_rest in records])
    # CHANGED (2026-10-02, card cuts): WHAT says "computed by code", with
    # no "proposal: proposed" (proposal_review.proposal_lines). Owner,
    # 2026-10-02: "Yes to the four options in screen report".
    proposal_review._block(screen, "WHAT", proposal_review._fold(CONSTANTS_WHAT)
                           + proposal_review.proposal_lines(
                               {"status": "proposed"}, by_code=True))
    rows = []
    for name, _root, proposal, _result, _checker in records:
        construction = proposal.get("construction") or {}
        rows.append((name, proposal_review._scalar_text(construction.get("value")),
                     proposal_review._terminal_text(
                         construction.get("context_basis")).strip()))
    room = proposal_review.LINE_LIMIT - proposal_review.CARD_LABEL - 4 - 16 - 14
    # CHANGED (2026-10-27, card no cuts): a long value and a long basis wrap
    # inside their columns (proposal_review._cell). They were cut with
    # "..." at 12 columns and at the line end.
    proposal_review._block(screen, "LOGIC", [
        f"{'variable':<16}{'value':<14}basis",
        *(line for name, value, basis in rows
          for line in proposal_review._cell_row([
              ([name], 16), (proposal_review._cell(value, 12), 14),
              (proposal_review._cell(basis, room), None)]))])
    # CHANGED (2026-10-01, B3 short fixes, F5): a count of one says "1 row".
    # Owner: "On the short-fix: yes do them".
    numbers = []
    total = 0
    for name, _root, _proposal, result, _checker in records:
        rows_count, blank, distinct = _summary_rows(result)
        total = max(total, rows_count)
        if blank or distinct not in (None, 1):
            numbers.append(proposal_review._flagged(
                screen, "flag", f"{name}: {proposal_review._rows(blank, 'blank')}, "
                f"{distinct if distinct is not None else 'unknown'} distinct values"))
    if not numbers:
        numbers = [f"{proposal_review._rows(total)}; each constant has one value and "
                   "no blank row"]
    # CHANGED (2026-10-27, check audit): the flag line of a value that
    # differs from its documented value (metadata_value gives review now).
    numbers += _review_flag_lines(screen, records)
    proposal_review._block(screen, "NUMBERS", numbers)
    # CHANGED (2026-10-26, screen layout): one bullet for each note.
    notes = [CONSTANTS_NOTE]
    members = {name for name, *_rest in records}
    absent = [name for name in code_built.CONSTANTS if name not in members]
    if absent:
        notes.append(f"Not on this card: {', '.join(absent)}. The folder name gives no "
                     "valid value, or the value has its own card.")
    proposal_review._block(screen, "NOTES", proposal_review.notes_lines(screen, notes))
    screen.rule("")
    # CHANGED (2026-10-01, B4b item 15): no CHECKER block; the verdict prints
    # one check line for each failed or blocked check of a member.
    proposal_review._verdict(screen, {"status": worst_status(
        [checker["status"] for *_rest, checker in records])},
        blocking=_group_blocking_lines(screen, records))


def _prep_roles(root: Path) -> dict[str, str]:
    roles = proposal_review._task_record(root).get("prep_roles")
    return {str(key): str(value) for key, value in roles.items()} \
        if isinstance(roles, Mapping) else {}


def _finding(checker: Mapping[str, Any], name: str) -> Mapping[str, Any] | None:
    report = checker.get("report") if isinstance(checker, Mapping) else None
    for item in (report or {}).get("findings") or []:
        if isinstance(item, Mapping) and item.get("check") == name:
            return item
    return None


def _blank_flagged(checker: Mapping[str, Any]) -> bool:
    """True when the keys card shows the flag line of identifier_blank for
    this member, with its count (proposal_review.content_review_text). Added
    (2026-10-28, one place for each count)."""
    found = _finding(checker, "identifier_blank")
    return found is not None and proposal_review.content_review_text(found, {}) is not None


def panel_info(records: Sequence[tuple[str, Path, dict, dict, dict]]
               ) -> tuple[dict[str, Any] | None, bool]:
    """The rotation panel part of the keys card, and True when it comes from
    the saved record and not from the attempt (Added 2026-11-04, rotation
    panel). An attempt of an earlier run has no such field in its task.json;
    the card then reads Work/harmonization/rotation-panel.json."""
    for _name, root, *_rest in records:
        found = proposal_review._task_record(root).get("rotation_panel")
        if isinstance(found, Mapping):
            return dict(found), False
    for _name, root, *_rest in records:
        try:
            path = Path(root).parents[3] / code_built.rotation_panel.RECORD_FILE
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, IndexError):
            continue
        if isinstance(record, Mapping) \
                and record.get("record") == code_built.rotation_panel.RECORD_NAME:
            return code_built.panel_fields(record), True
    return None, False


def built_parts(root: Path | str) -> list[str]:
    """The parts of the key proposal of an attempt, in order, or [] when it
    has none (Added 2026-11-04, rotation panel, check round 3 of the
    build)."""
    try:
        proposal = json.loads((Path(root) / "proposal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    parts = construction.get("parts") if isinstance(construction, Mapping) else None
    return [str(part.get("source_id")) for part in parts or []
            if isinstance(part, Mapping)]


def earlier_form_text(forms: Sequence[tuple[str, Sequence[str], Sequence[str]]]
                      ) -> str | None:
    """One flag line when a key keeps the form of an earlier run, or None
    (Added 2026-11-04, rotation panel, check round 3 of the build).

    ``forms`` holds (name, parts of the approved key, parts of the rule of
    now). The lead's decision 4: a survey in progress keeps the approved form
    of hhid and pid and shows one flag line. Before, the card gave one line
    for each key. Names only."""
    differ = [(str(name), list(built), list(want)) for name, built, want in forms
              if built and want and list(built) != list(want)]
    if not differ:
        return None
    names = " and ".join(name for name, _built, _want in differ)
    verb = "keeps" if len(differ) == 1 else "keep"
    extra = list(dict.fromkeys(part for _name, built, want in differ
                               for part in built if part not in want))
    added = [part for _name, built, want in differ for part in want if part not in built]
    if extra and not added:
        words = code_built.rotation_panel.names_text(extra)
        return (f"{names} {verb} the form of an earlier run, with {words}. The "
                f"rotation panel rule now leaves out {words}. Code keeps this form.")
    old = ", ".join(f"{name} = {code_built.SEPARATOR.join(built)}"
                    for name, built, _want in differ)
    new = ", ".join(f"{name} = {code_built.SEPARATOR.join(want)}"
                    for name, _built, want in differ)
    return (f"{names} {verb} the form of an earlier run: {old}. The rotation panel "
            f"rule now gives {new}. Code keeps this form.")


def earlier_flags(records: Sequence[tuple[str, Path, dict, dict, dict]]) -> list[str]:
    """The flag lines that the carry wrote in task.json (the field flag) of
    the members of the keys card, each line once (Added 2026-11-04, check
    round 4 of the build). The carry writes the line of earlier_form_text
    there, and the single card of proposal_review shows the same field."""
    found: list[str] = []
    for _name, root, *_rest in records:
        text = proposal_review._terminal_text(
            proposal_review._task_record(root).get("flag")).strip()
        if text and text not in found:
            found.append(text)
    return found


# Added (2026-11-04, card spacing): the columns of the counts of PANEL: the
# label, the count and the share. The count and the share stand right-aligned
# in their own columns. A longer label or count makes its column wider.
PANEL_LABEL = 38
PANEL_COUNT = 18
PANEL_SHARE = 9


def _share(numbers: Mapping[str, Any], count: str, total: str,
           share: str) -> tuple[str, str] | None:
    """The count and the share of one count line of PANEL, for example
    ("24,004 of 33,542", "71.6%"), or None.

    CHANGED (2026-11-04, card spacing): the share is a separate cell, so it
    gets its own column (panel_rows). It was one text, "24,004 of 33,542
    (71.6%)"."""
    found, whole = numbers.get(count), numbers.get(total)
    if not isinstance(found, int) or not isinstance(whole, int):
        return None
    part = numbers.get(share)
    return (f"{found:,} of {whole:,}",
            f"{part * 100:.1f}%" if isinstance(part, (int, float)) else "")


def panel_rows(rows: Sequence[tuple[str, str, str]]) -> list[str]:
    """The count lines of PANEL: the label, then the count and the share in
    their own right-aligned columns (Added 2026-11-04, card spacing). Owner,
    2026-11-04: "Need more white space in that card. Its all packed
    text"."""
    label_width = max([PANEL_LABEL, *(len(label) + 2 for label, _count, _share in rows)])
    count_width = max([PANEL_COUNT, *(len(count) + 2 for _label, count, _share in rows)])
    share_width = max([PANEL_SHARE, *(len(share) + 2 for _label, _count, share in rows)])
    return [f"{label:<{label_width}}{count:>{count_width}}{share:>{share_width}}".rstrip()
            for label, count, share in rows]


def panel_lines(screen: plan_page.Screen, info: Mapping[str, Any], *,
                earlier: bool = False) -> list[str]:
    """The PANEL block of the keys card: the verdict in plain words, the
    counts of the rule and its flags (Added 2026-11-04, rotation panel).
    The lead's decision 6: any repeat counts, and the card shows the
    share.

    CHANGED (2026-11-04, check round 3 of the build): with ``earlier``, the
    keys keep the form of an earlier run, so the block leaves out the line
    "hhid and pid leave out ...". The flag line of the earlier form says
    what the keys hold."""
    verdict = info.get("verdict")
    times = [str(item.get("column")) for item in info.get("time_parts") or []
             if isinstance(item, Mapping)]
    named = code_built.rotation_panel.names_text(times) or "the time column"
    columns = [str(name) for name in info.get("time_columns") or []]
    listed = code_built.rotation_panel.names_text(columns) or "the time column"
    keep = info.get("time_part_in_ids") == code_built.rotation_panel.KEEP
    numbers = info.get("measures") or {}
    fold = proposal_review._fold
    lines: list[str] = []
    # CHANGED (2026-11-04, check round 2 of the build): with no household
    # part in the key, [t] keeps the time part in pid only (key_ids_words).
    ids = key_ids_words(info)
    # CHANGED (2026-11-04, card spacing): a blank line separates the groups
    # of the block: the verdict, the counts, the keys that leave out the
    # time part, the caution about hhid, and each flag. The counts and the
    # shares stand in their own right-aligned columns (panel_rows). The two
    # sentences about the keys are two lines. Owner, 2026-11-04: "Need more
    # white space in that card. Its all packed text."
    if verdict == code_built.rotation_panel.ROTATION_PANEL:
        lines += fold("The file is a rotation panel. You kept "
                      f"{named} in {ids}." if keep else
                      "The file is a rotation panel. The same household or person "
                      "key comes back in a later period.")
        rows = [(f"periods ({named})", f"{numbers.get('periods') or 0:,}", "")]
        for label, count, total, share in (
                ("person keys in more than one period", "person_keys_in_more_than_one_period",
                 "person_keys", "person_share_in_more_than_one_period"),
                ("households in more than one period", "households_in_more_than_one_period",
                 "households", "household_share_in_more_than_one_period")):
            cells = _share(numbers, count, total, share)
            if cells is not None:
                rows.append((label, *cells))
        lines += ["", *panel_rows(rows)]
        if not keep and not earlier:
            record_key = code_built.rotation_panel.names_text(info.get("record_key") or [])
            lines += ["", *fold(f"hhid and pid leave out {named}."),
                      *fold(f"{record_key} identify one row.")]
        # CHANGED (2026-11-04, check round 2 of the build): the line shows
        # whenever hsize and the head group by hhid and the time part, also
        # after [t] keep on a key with no household part.
        if len(info.get("household_grain") or []) > 1:
            lines += ["", *fold("One hhid in two periods can be another family in the "
                                "same dwelling. So code counts hsize and the head of the "
                                "household in each period.")]
    elif keep:
        lines += fold(f"You kept {named} in {ids}.")
    elif verdict == code_built.rotation_panel.TIME_PART_NOT_NEEDED:
        # CHANGED (2026-11-04, check round 1 of the build): the verb and the
        # pronoun agree with the number of time parts.
        one = len(times) < 2
        lines += fold(f"{named} {'is' if one else 'are'} not needed: no household or "
                      "person key comes back in another period. hhid and pid leave "
                      f"{'it' if one else 'them'} out."
                      if info.get("key_has_time_part") else
                      f"{listed} {'is' if len(columns) < 2 else 'are'} not in the key, "
                      f"and no pid comes back in another period of {listed}. hhid and "
                      "pid are as before.")
    elif verdict == code_built.rotation_panel.SINGLE_PERIOD:
        # CHANGED (2026-11-04, check round 1 of the build): a time column
        # outside the key was never in hhid and pid, so they stay as before.
        shown = named if times else listed
        one = len(times if times else columns) < 2
        lines += fold("The data has no row with a complete key, so code cannot count "
                      "the periods." if not numbers.get("periods") else
                      f"{shown} {'has' if one else 'have'} one value, so the file holds "
                      "one period. "
                      + (f"hhid and pid leave {'it' if one else 'them'} out."
                         if info.get("key_has_time_part") else "hhid and pid are as before."))
    else:
        lines += fold("The key has no part with a time role, so hhid and pid are as "
                      "before. The SOURCE block shows the role of each part.")
    for text in info.get("flags") or []:
        lines += ["", *proposal_review.flag_fold(
            screen, "flag", str(text),
            proposal_review.LINE_LIMIT - proposal_review.CARD_LABEL - 8)]
    return lines


def render_keys_card(screen: plan_page.Screen,
                     records: Sequence[tuple[str, Path, dict, dict, dict]]) -> None:
    """The keys card: the parts with their prep roles and widths, the
    separator, the household count, the uniqueness of pid and the blank
    keys (spec S2). Names, roles, widths and counts only.

    CHANGED (2026-11-04, rotation panel): the PANEL block gives the verdict
    of the rotation panel rule and its counts (panel_lines). SOURCE lists
    the time parts with what they key, and LOGIC gives the record key and
    the household key. Owner, 2026-11-03: "if rotation panel, we need to
    code hhid and pid without the time component." An attempt of an earlier
    run keeps its form, and one flag line says so (the lead's decision 4)."""
    # CHANGED (2026-10-02, card titles): "Survey & ID (SUR) 7-8/14 · hhid,
    # pid".
    proposal_review.card_box(screen, records[0][2].get("survey_id") or "survey",
                             [name for name, *_rest in records])
    # CHANGED (2026-10-02, card cuts): "computed by code", with no
    # "proposal: proposed".
    proposal_review._block(screen, "WHAT", proposal_review._fold(KEYS_WHAT)
                           + proposal_review.proposal_lines(
                               {"status": "proposed"}, by_code=True))
    info, _from_record = panel_info(records)
    # CHANGED (2026-11-04, rotation panel): an attempt of an earlier run
    # keeps its form (the lead's decision 4), and one flag line says so.
    # CHANGED (2026-11-04, check round 4 of the build): the line comes from
    # the field flag of task.json, which the carry writes (earlier_flags).
    # The single card of a reopen reads the same field. Before, only this
    # card made the line, and a reopen never reached it.
    earlier = earlier_flags(records)
    if info is not None:
        lines = panel_lines(screen, info, earlier=bool(earlier))
        # CHANGED (2026-11-04, card spacing): a blank line comes before each
        # flag, as in panel_lines.
        for line in earlier:
            lines += ["", *proposal_review.flag_fold(
                screen, "flag", line,
                proposal_review.LINE_LIMIT - proposal_review.CARD_LABEL - 8)]
        proposal_review._block(screen, "PANEL", lines)
    parts: dict[str, dict[str, Any]] = {}
    joins = []
    for name, root, proposal, _result, _checker in records:
        construction = proposal.get("construction") or {}
        roles = _prep_roles(root)
        names = []
        for part in construction.get("parts") or []:
            column = str(part.get("source_id"))
            names.append(column)
            entry = parts.setdefault(column, {
                "role": roles.get(column) or str(part.get("role")),
                "width": part.get("width"), "in": []})
            entry["in"].append(name)
        joins.append(f"{name:<5}= {code_built.SEPARATOR.join(names)}")
    # CHANGED (2026-11-04, rotation panel): the time parts that hhid and pid
    # leave out still key the rows and the households of one period.
    panel = info is not None and info.get("verdict") == code_built.rotation_panel.ROTATION_PANEL \
        and info.get("time_part_in_ids") != code_built.rotation_panel.KEEP
    if info is not None:
        for item in info.get("time_parts") or []:
            if not isinstance(item, Mapping) or str(item.get("column")) in parts:
                continue
            parts[str(item.get("column"))] = {
                "role": str(item.get("prep_role")), "width": item.get("width"),
                "in": ["record key", "household key"] if panel else ["prep key"]}
        if panel:
            for column, entry in parts.items():
                if "hhid" in entry["in"] and "household key" not in entry["in"]:
                    entry["in"].append("household key")
    width = max([len("part"), *(len(column) for column in parts)]) + 2
    # CHANGED (2026-10-27, card no cuts): a long prep role wraps inside its
    # column (proposal_review._cell). It was cut with "..." at 15 columns.
    # The part column is as wide as its longest name, so no part wraps.
    proposal_review._block(screen, "SOURCE", [
        f"{'part':<{width}}{'prep role':<16}{'width':>5}  in",
        *(line for column, entry in parts.items()
          for line in proposal_review._cell_row([
              (proposal_review._cell(column, width - 1), width),
              (proposal_review._cell(entry["role"], 15), 16),
              ([f"{entry['width']!s:>5}  {', '.join(entry['in'])}"], None)]))])
    logic = list(joins)
    if info is not None and info.get("record_key"):
        logic.append(f"record key = {', '.join(info.get('record_key') or [])}")
        grain = list(info.get("household_grain") or [])
        if len(grain) > 1:
            logic += proposal_review._fold(
                f"household key = {code_built.SEPARATOR.join(grain)} (for hsize "
                "and the head)")
        elif grain:
            logic.append("household key = hhid")
    proposal_review._block(screen, "LOGIC", [
        *logic, f'each part padded on the left with 0 to its width, joined with '
        f'"{code_built.SEPARATOR}"'])
    # CHANGED (2026-10-01, B3 short fixes, F5): a count of one says "1 row".
    numbers = []
    by_name = {name: (result, checker) for name, _root, _p, result, checker in records}
    # CHANGED (2026-10-28, one place for each count): the row "blank hhid" or
    # "blank pid" shows only when the flag line of identifier_blank does not
    # show the same count ("hhid: a blank identifier: 2 people"). The flag
    # carries the count, the unit and the mark, so it stays. A count of 0
    # has no flag line, so its row stays.
    if "hhid" in by_name:
        rows, blank, distinct = _summary_rows(by_name["hhid"][0])
        numbers.append(f"{'households (distinct hhid)':<34}{distinct or 0:>10,}")
        if not _blank_flagged(by_name["hhid"][1]):
            numbers.append(f"{'blank hhid':<34}{blank:>10,}")
    if "pid" in by_name:
        rows, blank, distinct = _summary_rows(by_name["pid"][0])
        found = _finding(by_name["pid"][1], "pid_unique")
        repeated = proposal_review._count(((found or {}).get("metrics") or {})
                                          .get("affected_rows"))
        numbers.append(f"{'people (distinct pid)':<34}{distinct or 0:>10,}"
                       f"  of {proposal_review._rows(rows)}")
        if not _blank_flagged(by_name["pid"][1]):
            numbers.append(f"{'blank pid':<34}{blank:>10,}")
        # CHANGED (2026-11-04, rotation panel): in a rotation panel the line
        # names the record key, for example "pid and QuarterNo are unique".
        record_key = [str(name) for name in (info or {}).get("record_key") or []]
        subject, verb = ("pid", "is")
        if len(record_key) > 1 and record_key[0] == "pid" and panel:
            subject = code_built.rotation_panel.names_text(record_key)
            verb = "are"
        if found is None:
            numbers.append(proposal_review._flagged(
                screen, "flag", f"{subject} uniqueness: not checked"))
        elif repeated:
            # CHANGED (2026-10-27, check audit): pid_unique gives review, so
            # the line has the flag mark. A saved fail keeps the fail mark.
            numbers.append(proposal_review._flagged(
                screen, "fail" if found.get("status") == "fail" else "flag",
                f"{subject} {verb} not unique: "
                f"{proposal_review._rows(repeated, 'repeated')}"))
        else:
            numbers.append(f"{subject} {verb} unique")
    # CHANGED (2026-10-27, check audit): the flag lines of the key checks
    # that give review now (identifier_blank, hhid_household, person_key).
    # The line of pid_unique is above.
    numbers += _review_flag_lines(screen, records, skip=("pid_unique",))
    proposal_review._block(screen, "NUMBERS", numbers)
    notes = []
    for name, root, *_rest in records:
        basis = proposal_review._terminal_text(
            proposal_review._task_record(root).get("basis")).strip()
        if basis:
            notes.append("basis: " + basis)
    # CHANGED (2026-11-04, rotation panel): the NOTES of a rotation panel say
    # what pid can link.
    # CHANGED (2026-11-04, check round 4 of the build): a pid that keeps the
    # form of an earlier run holds the time part, so these notes do not
    # apply. With no PANEL block, the line of the earlier form goes here.
    if panel and not earlier:
        notes += list(PANEL_NOTES)
    if info is None:
        notes += [proposal_review.FlagNote(line) for line in earlier]
    # CHANGED (2026-10-26, screen layout): one bullet for each note.
    if notes:
        proposal_review._block(screen, "NOTES", proposal_review.notes_lines(screen, notes))
    screen.rule("")
    # CHANGED (2026-10-01, B4b item 15): no CHECKER block; the verdict prints
    # one check line for each failed or blocked check of a member.
    proposal_review._verdict(screen, {"status": worst_status(
        [checker["status"] for *_rest, checker in records])},
        blocking=_group_blocking_lines(screen, records))


def time_key_words(info: Mapping[str, Any] | None) -> str | None:
    """The words of [t] on the keys card, or None when the card has no [t]
    (Added 2026-11-04, rotation panel). [t] shows only when the key holds a
    time part or the verdict is rotation_panel."""
    if not isinstance(info, Mapping):
        return None
    times = [str(item.get("column")) for item in info.get("time_parts") or []
             if isinstance(item, Mapping)]
    if not times or not (info.get("key_has_time_part")
                         or info.get("verdict") == code_built.rotation_panel.ROTATION_PANEL):
        return None
    named = code_built.rotation_panel.names_text(times)
    ids = key_ids_words(info)
    if info.get("time_part_in_ids") == code_built.rotation_panel.KEEP:
        return f"leave out {named} from {ids}"
    return f"keep {named} in {ids}"


def key_ids_words(info: Mapping[str, Any] | None) -> str:
    """"hhid and pid", or "pid" when the key has no household part (Added
    2026-11-04, check round 2 of the build). hhid then comes from its own
    card, so [t] keeps or leaves out the time part of pid only."""
    if isinstance(info, Mapping) and info.get("key_has_household_part") is False:
        return "pid"
    return "hhid and pid"


def _group_key_row(screen: plan_page.Screen, *, approvable: bool,
                   time_words: str | None = None, spawn: bool = False,
                   lister: bool = False) -> str:
    """[a] approve all (when every member can be approved), [k] skip and
    [c] show the harmonization code.

    CHANGED (2026-11-04, rotation panel): the keys card adds [t], which keeps
    or leaves out the time part of hhid and pid (``time_words``).

    CHANGED (2026-11-14, [s] on every card): [s] follows [a] when the card
    has a talk (``spawn``).

    CHANGED (2026-11-20, the review key): ``lister`` adds "[r] review the
    cards" as the last key, as on the card of one variable."""
    keys = [("a", "approve all")] if approvable else []
    if spawn:
        keys.append(("s", "spawn agent (billable)"))
    # CHANGED (2026-10-26, set to missing): [m] follows [k], as on every card.
    keys += [("k", "skip"), ("m", "set to missing")]
    if time_words:
        keys.append(("t", time_words))
    keys.append(("c", "show the harmonization code"))
    return proposal_review.list_key_lines(
        screen, [screen.c("b", f"[{key}]") + " " + words for key, words in keys],
        lister)


# Added (2026-11-14, [s] on every card): the answer of review_group after a
# talk that changed one member. The changed member then shows its own card.
TALKED = "talked"


def review_group(roots: Sequence[Path], *, screen: plan_page.Screen,
                 converse: Callable[[Sequence[Path]], bool] | None = None,
                 lister: bool = False) -> str:
    """Show one group card and save one decision for every member.

    Returns "done" after a decision and "paused" at the end of input. [a]
    is available only when every member is pass or review. "s" asks again,
    because no model made these results.

    CHANGED (2026-10-01, B4b item 15): [a] approves at once. The "Type
    reviewed" prompt of decision B2-D15 is gone; the [a] answer is the
    acknowledgement of a review member. The spec: "The "Type reviewed"
    prompt goes away."

    CHANGED (2026-11-14, [s] on every card): ``converse`` is the talk of the
    group. [s] calls it with the roots of the members. After a change that
    the runtime accepted, the step returns TALKED.

    CHANGED (2026-11-20, the review key): with ``lister``, the keys end with
    "[r] review the cards". The answer r saves nothing for any member and
    returns proposal_review.LIST_OUTCOME. False changes nothing.
    """
    records = _group_records(roots)
    names = [name for name, *_rest in records]
    keys_card = set(names) <= set(code_built.KEYS)
    if keys_card:
        render_keys_card(screen, records)
    else:
        render_constants_card(screen, records)
    statuses = [checker["status"] for *_rest, checker in records]
    approvable = all(status in {"pass", "review"} for status in statuses)
    # CHANGED (2026-11-04, rotation panel): [t] on the keys card. An attempt
    # of an earlier run (the saved record, not its task.json) has no [t].
    info, from_record = panel_info(records) if keys_card else (None, False)
    time_words = None if from_record else time_key_words(info)
    row = _group_key_row(screen, approvable=approvable, time_words=time_words,
                         spawn=converse is not None, lister=lister)
    prompt = proposal_review._key_prompt(screen, KEYS_TITLE if keys_card
                                         else CONSTANTS_TITLE)
    while True:
        screen.blank()
        screen.line(row)
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            screen.dim("No review decision was saved.")
            return "paused"
        folded = answer.strip().casefold()
        if lister and folded in proposal_review.LIST_ANSWERS:
            return proposal_review.LIST_OUTCOME
        if folded in {"c", "code"}:
            for _name, root, *_rest in records:
                proposal_review._show_code(screen, root)
            continue
        if folded in {"s", "spawn"}:
            if converse is None:
                screen.mark("fail", proposal_review.CODE_BUILT_NO_SPAWN, whole=True)
            elif converse(list(roots)):
                return TALKED
            continue
        if time_words and folded in {"t", "time"}:
            return TIME_PART
        if folded in {"k", "skip", "skip for now"}:
            for name, root, *_rest in records:
                proposal_review.save_skip(root)
                screen.mark("flag", f"{name} skipped for now", whole=True)
            return "done"
        # CHANGED (2026-10-26, set to missing): [m] saves one missing.json in
        # the attempt of each member.
        if folded in {"m", "missing", "set to missing"}:
            for name, root, *_rest in records:
                proposal_review.save_missing(root)
                screen.mark("done", proposal_review.MISSING_DONE.format(variable=name),
                            whole=True)
            return "done"
        if folded in {"a", "approve"}:
            if not approvable:
                screen.mark("fail", f"A {worst_status(statuses)} result cannot be "
                            "approved.", whole=True)
                continue
            # CHANGED (2026-10-01, B4b item 15): no "Type reviewed" prompt.
            acknowledged = "review" in statuses
            for name, root, *_rest in records:
                proposal_review.save_approval(root, review_acknowledged=acknowledged)
                screen.mark("done", f"{name} approved", whole=True)
            return "done"

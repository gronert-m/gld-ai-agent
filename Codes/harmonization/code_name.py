"""The rule "code - name" of subnatid1.

Added (2026-10-05, the subnatid1 rule "code - name"). A run gave "Western"
where the earlier runs gave "1 - Western". Owner, 2026-10-05, on the rule
"code - name": "ok add it in the next things to do". The rule: when the
source of subnatid1 has a code and a name, the value is "<code> - <name>",
for example "1 - Western". The agent chooses the source column and the
construction. Code writes the text, so the agent cannot drop the code.

Code writes the text in a meaning recode of subnatid1 (strategy
recode_or_standardize, no operation, unmapped missing_and_flag) in which
each row has one source code. The name of a code is its value label in the
data, else the label of its code label source (source_labels.label_source).
The code is the stored code: the digits of a whole number, or a text code
with no outer spaces. A code part with more leading zeros that the agent or
the label writes shows the documented width ("01"), and every code of digits
gets that width. Code never removes a zero. Three kinds of rows do not
change:

- A recode with a row of two or more codes groups the codes into larger
  areas, so none of its rows changes.
- A row whose target starts with another number maps the code to another
  code, so it does not change.
- A row whose code has no name does not change. A copy of the codes or the
  recode label rule (source_labels) decides it.

A direct copy of a code column with a value label for every observed code
drops the names, so the fill refuses it with a repair that names the rule.
A column with a code that has no value label may stay a copy.

subnatid1 is the only geography variable with a contract. subnatid2 and the
lower levels are not in the catalog, and subnatidsurvey is deferred, so the
rule holds for subnatid1 only.

The functions are pure. They make no model call and read no data row. A
message holds column names only, never a label text.
"""
from __future__ import annotations

import copy
import json
import math
from numbers import Real
import re
from typing import Any, Mapping

try:
    from . import schema_catalog, source_labels
except ImportError:  # Direct script/test execution from Codes/harmonization.
    import schema_catalog
    import source_labels


VARIABLES = ("subnatid1",)
SEPARATOR = " - "
RULE = "code - name"
_EXACT_WHOLE = 2 ** 53
_DIGITS = re.compile(r"[0-9]+")
# A code at the start of a text, then a separator: "1 - ", "01. ", "1) ",
# "1: ", "1 ". The dash class holds the hyphen, the en dash and the em dash
# that a label can hold.
_PREFIX = re.compile(r"(?P<code>[0-9A-Za-z]+)(?:\s*[-.:)\u2013\u2014]\s*|\s+)"
                     r"(?P<rest>\S.*)\Z", re.S)
# The part of a target that starts with another number.
_OTHER = object()


def code_text(code: Any) -> str | None:
    """The text of one stored code in "<code> - <name>": the digits of a
    whole number below 2**53, or a text code with no outer spaces. Another
    value (a fraction, a bool, a blank text) gives None."""
    if isinstance(code, bool):
        return None
    if isinstance(code, str):
        return code.strip() or None
    if isinstance(code, Real):
        number = float(code)
        if not math.isfinite(number) or not number.is_integer() \
                or abs(number) >= _EXACT_WHOLE:
            return None
        return str(int(number))
    return None


def _same_code(written: str, code: str) -> bool:
    """True when ``written`` is ``code``, or the same digits with other
    leading zeros."""
    return written == code or (
        bool(_DIGITS.fullmatch(written)) and bool(_DIGITS.fullmatch(code))
        and int(written) == int(code))


def _parts(text: str, code: str) -> tuple[Any, str]:
    """(the code part, the rest) of a target or a label.

    The code part is the start of the text when it is the same code as
    ``code`` (with any leading zeros), else None. A text that starts with
    another number and a separator gives _OTHER. A text that is only the
    code gives (the code, "")."""
    stripped = text.strip()
    if _same_code(stripped, code):
        return stripped, ""
    found = _PREFIX.match(stripped)
    if found is not None:
        if _same_code(found["code"], code):
            return found["code"], found["rest"].strip()
        if _DIGITS.fullmatch(found["code"]):
            return _OTHER, stripped
    return None, stripped


def _name(proposal: Mapping[str, Any], column: str, code: Any, text: str,
          observed: Mapping[str, str] | None, kind: Any) -> tuple[str, str | None] | None:
    """(the name, the code part of the label) of one stored code, or None
    when the code has no name.

    The name is the value label of the code in the data, else the label of
    its code label source. A label that is only the code is no name. A
    label that starts with the same code ("01. Western") gives the rest as
    the name and its code part as a width."""
    key = source_labels.stored_key(code, kind)
    label = observed.get(key, "") if observed is not None else ""
    if not label:
        source = source_labels.label_source(proposal, column, key, kind)
        label = source.label if source is not None else ""
    if not isinstance(label, str) or not label.strip():
        return None
    part, rest = _parts(label, text)
    if part is _OTHER or part is None:
        return label.strip(), None
    return (rest, part) if rest else None


def _row(proposal: Mapping[str, Any], column: str, row: Mapping[str, Any],
         observed: Mapping[str, str] | None, kind: Any) -> tuple[str, str, str] | None:
    """(the code part, the name, the stored code) of one row, or None when
    the row stays.

    The code part is the longest form of the same code: the stored code, or
    a code with more leading zeros from the target or the label."""
    codes = row.get("source_codes") or []
    target = row.get("target")
    if len(codes) != 1 or not isinstance(target, str):
        return None
    text = code_text(codes[0])
    if text is None:
        return None
    found = _name(proposal, column, codes[0], text, observed, kind)
    if found is None:
        return None
    name, label_part = found
    written, _rest = _parts(target, text)
    if written is _OTHER:
        return None
    part = max((item for item in (text, written, label_part)
                if isinstance(item, str) and _same_code(item, text)),
               key=len)
    return part, name, text


def _applies(proposal: Mapping[str, Any]) -> bool:
    """True when the rule holds for the proposal.

    CHANGED (2026-10-27, the card agent marks): a construction that the
    person directed keeps its own form, so code neither refuses its copy nor
    writes its targets. Owner, 2026-10-26: "Don't add a check on what I'm
    saying." """
    return (isinstance(proposal, Mapping)
            and proposal.get("variable") in VARIABLES
            and proposal.get("status") in ("proposed", "partial")
            and isinstance(proposal.get("construction"), Mapping)
            and not schema_catalog.directed(
                schema_catalog.person_parts(dict(proposal)), "/construction"))


def written_targets(proposal: Mapping[str, Any],
                    observed: Mapping[str, str] | None) -> dict[str, Any] | None:
    """The proposal with the "<code> - <name>" targets that code writes, or
    None when no target changes.

    ``observed`` is the observed labels of the recoded column
    (source_labels.observed_labels), or None when its profile is withheld.
    Then only a code label source names a code."""
    if not _applies(proposal):
        return None
    construction = proposal["construction"]
    if not source_labels.gated(construction):
        return None
    column = construction.get("source_id")
    mapping = construction.get("mapping")
    if not isinstance(column, str) or not isinstance(mapping, list):
        return None
    if any(not isinstance(row, Mapping) or len(row.get("source_codes") or []) != 1
           for row in mapping):
        return None
    kind = getattr(observed, "kind", None)
    found = [_row(proposal, column, row, observed, kind) for row in mapping]
    # A code part with more leading zeros than its stored code shows the
    # documented width. Every code of digits gets that width, so the codes
    # of one variable have one form.
    width = max((len(item[0]) for item in found
                 if item is not None and _DIGITS.fullmatch(item[0])
                 and len(item[0]) > len(item[2])), default=0)
    written = copy.deepcopy(dict(proposal))
    changed = False
    # CHANGED (2026-10-27, the card agent marks): a mapping row that the
    # person directed keeps its target.
    parts = schema_catalog.person_parts(dict(proposal))
    for index, (row, item) in enumerate(zip(written["construction"]["mapping"], found)):
        if item is None or schema_catalog.directed(parts,
                                                   f"/construction/mapping/{index}"):
            continue
        part, name, _stored = item
        if _DIGITS.fullmatch(part):
            part = part.zfill(width)
        target = f"{part}{SEPARATOR}{name}"
        if target != row.get("target"):
            row["target"] = target
            changed = True
    return written if changed else None


def _key_text(key: str) -> str:
    """The code text of an observed key: a text code has the JSON form."""
    if key.startswith('"'):
        try:
            value = json.loads(key)
        except ValueError:
            return key
        return value.strip() if isinstance(value, str) else key
    return key


def has_names(observed: Mapping[str, str] | None,
              missing_codes: Any = ()) -> bool:
    """True when every observed code of the column has a name: a value
    label that is more than the code. A declared missing code does not
    count. Then a recode can name every code, so a copy that drops the
    names is wrong. A column with a code that has no name may stay a copy,
    because a recode would leave that code missing."""
    if not observed:
        return False
    kind = getattr(observed, "kind", None)
    declared = {source_labels.stored_key(code, kind)
                for code in missing_codes or [] if code is not None}
    counted = 0
    for key, label in observed.items():
        if key in declared:
            continue
        counted += 1
        if not isinstance(label, str) or not label.strip():
            return False
        part, rest = _parts(label, _key_text(key))
        if part is not None and part is not _OTHER and not rest:
            return False
    return counted > 0


def copy_refusal(proposal: Mapping[str, Any],
                 observed: Mapping[str, str] | None) -> tuple[str, tuple[str, ...]] | None:
    """The repair message and its locations for a copy of a code column
    with a name for every observed code (has_names), or None."""
    if not _applies(proposal):
        return None
    construction = proposal["construction"]
    if construction.get("strategy") != "direct_copy" \
            or construction.get("operation") is not None:
        return None
    column = construction.get("source_id")
    if not isinstance(column, str):
        return None
    source = next((item for item in proposal.get("sources") or []
                   if isinstance(item, Mapping) and item.get("id") == column), {})
    if not has_names(observed, source.get("missing_codes")):
        return None
    shown = source_labels._cut(column, 40)
    return (f'{proposal["variable"]} follows the rule "{RULE}": the column '
            f"{shown} has value labels, so a copy drops the names. Send a recode "
            f"of {shown} with one row for each code. Code writes each value as "
            '"<code> - <name>" from the labels (CodeNameError at '
            "proposal:/construction)", ("/construction",))


def apply(proposal: Mapping[str, Any], observed: Mapping[str, str] | None
          ) -> tuple[dict[str, Any] | None, tuple[str, tuple[str, ...]] | None]:
    """The rule for one valid proposal: (the proposal with the targets that
    code writes or None, a refusal or None). At most one of the two is set."""
    refusal = copy_refusal(proposal, observed)
    if refusal is not None:
        return None, refusal
    return written_targets(proposal, observed), None

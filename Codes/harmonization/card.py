"""Build, check and render the variable card of design note section 7.

``build_card`` assembles a card from its parts and refuses a card that
does not fit variable-card.schema.json, the duty tables, or
VALID_PAIRS. The duty tables compose, as section 8 of the note says:
SOURCE_REQUIREMENTS holds what each source case owes, and
TRANSFORM_REQUIREMENTS holds what each transform type owes, whatever
the source. A card missing a duty is refused with the duty named.

``render_card`` draws the card for the terminal exactly as the three
approved screens of note section 7.1 show it: the header line, the
block order, one blank line between blocks, the fixed table columns,
and the key row. Rendering is report-by-exception: an empty universe
row, a null benchmark and an empty transform list print nothing.

Two renderer facts the approved screens pin down:

* The blocks run WHAT, SOURCE, UNIVERSE, LOGIC, MAP, NUMBERS,
  TRANSFORM, CHECKER, then the key row. The TRANSFORM block prints
  only when the transform list is non-empty, above the CHECKER block
  and the key row, as the approved lookup screen shows.
* The imputation sentence of the TRANSFORM block wraps as prose; the
  lookup lines carry file names and never wrap, and tables never wrap
  either. Too-long table cells truncate, and a MAP over MAP_MAX_ROWS
  rows truncates to the biggest rows plus a count line.

No model call and no file write happens in this module.
"""
from __future__ import annotations

import json
import re
import sys
import textwrap
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import classification  # noqa: E402
import enumeration  # noqa: E402

CARD_SCHEMA_PATH = HERE / "schemas" / "variable-card.schema.json"

# The screen geometry the approved renderings fix. WIDTH is the right
# edge of the header and of the SOURCE table. BODY is the column where
# every block's content starts. HEADER_DASHES is the smallest dash run
# of the header line; a short head pads its dashes out to WIDTH.
WIDTH = 68
BODY = 13
HEADER_DASHES = 14

# The MAP table shows at most this many rows on the screen. The whole
# map lives in the card file.
MAP_MAX_ROWS = 15

# What a SOURCE row shows on an empty side.
NO_VARIABLE = "(none)"
NO_DATASET = "-"
NOT_ASKED = "(not asked: NSO-derived)"

# The key rows, letter for letter from the approved screens.
KEY_ROW = "  [a]pprove     [s]pawn agent with a note     [k]skip"
KEY_ROW_IMPUTATION = ("  [a]pprove (this accepts the stated assumption)"
                      "   [s]pawn   [k]skip")

# A template marker line inside a stata_block, like *<_age_> or
# *</_age_>. The screen skips it; the card file keeps it.
_MARKER = re.compile(r"^\*</?_[^>]*_>\*?\s*$")

# ---------------------------------------------------------------------------
# the duty tables
# ---------------------------------------------------------------------------

# What each source case owes in case_evidence, from note section 8.
# One row per case, nine rows. "member" names the case_evidence member
# the case must fill; "fields" must be present and not null inside it;
# "nonempty" must also be a non-empty list; "empty" must be an empty
# list; "true" must be exactly true. A and H owe nothing extra.
SOURCE_REQUIREMENTS = (
    {"case": "A", "duty": "", "member": None, "fields": ()},
    {"case": "B1", "duty": "the provided-versus-rebuilt comparison",
     "member": "comparison",
     "fields": ("provided", "rebuilt_from", "agreement_share",
                "who_differs", "choice", "why"),
     "nonempty": ("rebuilt_from",)},
    {"case": "B2", "duty": "the no-rebuild statement",
     "member": "comparison",
     "fields": ("provided", "rebuilt_from", "choice", "why"),
     "empty": ("rebuilt_from",)},
    {"case": "C", "duty": "the construction order",
     "member": "construction",
     "fields": ("order", "rule", "components_missing_handling"),
     "nonempty": ("order",)},
    {"case": "D", "duty": "the searched lists",
     "member": "not_captured",
     "fields": ("searched", "note"),
     "nonempty": ("searched",)},
    {"case": "E", "duty": "the derived reason",
     "member": "derived",
     "fields": ("accepted_because",)},
    {"case": "F", "duty": "the index-searched evidence",
     "member": "absent",
     "fields": ("index_searched", "candidates_rejected"),
     "true": ("index_searched",)},
    {"case": "H", "duty": "", "member": None, "fields": ()},
    {"case": "I", "duty": "the twins with measured disagreement",
     "member": "twins",
     "fields": ("candidates", "disagreement_share", "winner", "why"),
     "nonempty": ("candidates",)},
)

# What each transform type owes in its detail, whatever the source.
# Three rows. "subfields" must be present inside the named field.
TRANSFORM_REQUIREMENTS = (
    {"type": "arithmetic", "duty": "the formula",
     "fields": ("formula",), "subfields": {}},
    {"type": "lookup", "duty": "the crosswalk file and the unmatched counts",
     "fields": ("crosswalk", "unmatched"),
     "subfields": {"unmatched": ("codes", "rows")}},
    {"type": "imputation",
     "duty": ("the assumption sentence, the three-point sensitivity and "
              "the top-bracket rule"),
     "fields": ("assumption", "sensitivity", "top_bracket"),
     "subfields": {"sensitivity": ("statistic", "lower", "midpoint",
                                   "upper"),
                   "top_bracket": ("rule", "share")}},
)


def load_card_schema() -> dict[str, Any]:
    return json.loads(CARD_SCHEMA_PATH.read_text(encoding="utf-8"))


_SOURCE_BY_CASE = {row["case"]: row for row in SOURCE_REQUIREMENTS}
_TRANSFORM_BY_TYPE = {row["type"]: row for row in TRANSFORM_REQUIREMENTS}


def _missing(value: Any) -> bool:
    return value is None


def check_source_duty(card: dict) -> None:
    """Raise when the card's case_evidence misses its case's duty."""
    case = card.get("case")
    row = _SOURCE_BY_CASE.get(case)
    if row is None:
        raise ValueError(f"{case!r} is not a source case. The cases are "
                         + ", ".join(classification.CASES) + ".")
    if not row["member"]:
        return
    said = (f"the case {case} card owes {row['duty']}: "
            f"case_evidence.{row['member']}")
    evidence = (card.get("case_evidence") or {}).get(row["member"])
    if not isinstance(evidence, dict):
        raise ValueError(said + " is missing")
    for field in row["fields"]:
        if field not in evidence or _missing(evidence[field]):
            raise ValueError(said + f" is missing {field}")
    for field in row.get("nonempty", ()):
        if not evidence.get(field):
            raise ValueError(said + f".{field} must not be empty")
    for field in row.get("empty", ()):
        if evidence.get(field):
            raise ValueError(said + f".{field} must be empty: the case "
                             f"{case} states that no rebuild is possible")
    for field in row.get("true", ()):
        if evidence.get(field) is not True:
            raise ValueError(said + f".{field} must be true")


def check_transform_duties(card: dict) -> None:
    """Raise when any transform entry misses its type's duty."""
    for number, transform in enumerate(card.get("transforms") or [], 1):
        kind = transform.get("type")
        row = _TRANSFORM_BY_TYPE.get(kind)
        if row is None:
            raise ValueError(f"{kind!r} is not a transform type. The types "
                             "are " + ", ".join(classification.TRANSFORM_TYPES)
                             + ".")
        said = f"transform {number} ({kind}) owes {row['duty']}: detail"
        detail = transform.get("detail")
        if not isinstance(detail, dict):
            raise ValueError(said + " is missing")
        for field in row["fields"]:
            if field not in detail or _missing(detail[field]):
                raise ValueError(said + f" is missing {field}")
        for field, subfields in row["subfields"].items():
            inside = detail.get(field)
            if not isinstance(inside, dict):
                continue
            for sub in subfields:
                if sub not in inside or _missing(inside[sub]):
                    raise ValueError(said + f".{field} is missing {sub}")


def check_code_agrees(card: dict) -> None:
    """The free code cross-check of note section 8.

    A Stata block that contains a crosswalk merge while the transform
    list carries no lookup fails the card before review.
    """
    block = str((card.get("logic") or {}).get("stata_block") or "")
    has_merge = any(line.strip().startswith("merge ")
                    for line in block.splitlines())
    has_lookup = any(t.get("type") == "lookup"
                     for t in card.get("transforms") or [])
    if has_merge and not has_lookup:
        raise ValueError("the Stata block contains a merge, but the "
                         "transform list carries no lookup. A crosswalk "
                         "join is the transform lookup.")


def check_card(card: dict) -> None:
    """Every check on one assembled card: the schema, VALID_PAIRS, the
    duty tables and the code cross-check. Raises ValueError."""
    import jsonschema  # noqa: PLC0415

    try:
        jsonschema.validate(card, load_card_schema())
    except jsonschema.ValidationError as exc:
        where = ".".join(str(part) for part in exc.absolute_path) or "card"
        raise ValueError("the card does not fit variable-card.schema.json "
                         f"at {where}: {exc.message}") from exc
    classification.check_transforms_allowed(card["case"],
                                            card.get("transforms"))
    check_source_duty(card)
    check_transform_duties(card)
    check_code_agrees(card)


# ---------------------------------------------------------------------------
# building
# ---------------------------------------------------------------------------


def transform_word(transform: dict) -> str:
    """One transform as the display case spells it: the type, with the
    component in parentheses when the entry names one."""
    component = str(transform.get("component") or "").strip()
    word = str(transform.get("type") or "")
    return f"{word}({component})" if component else word


def display_case(card: dict) -> str:
    """The header string, for example "B2 + imputation". A fixed
    function writes it, never the agent."""
    parts = [str(card.get("case") or "")]
    parts += [transform_word(t) for t in card.get("transforms") or []]
    return " + ".join(parts)


def build_card(*, survey: str, section: str, variable: str, definition: str,
               case: str, transforms: list[dict], mapping: dict,
               case_evidence: dict, logic: dict, numbers: dict,
               checker: dict | None = None,
               review: dict | None = None,
               agent_flags: list[dict] | None = None) -> dict:
    """Assemble one card from its parts, check it, and return it.

    ``display_case`` is written here, by the fixed function, never
    taken from a caller. A card that misses a duty, breaks the schema
    or pairs a transform with case D, F or H raises ValueError with
    the fault named.
    """
    card = {
        "survey": survey,
        "section": section,
        "variable": variable,
        "definition": definition,
        "case": case,
        "transforms": list(transforms or []),
        "display_case": "",
        "mapping": mapping,
        "case_evidence": case_evidence if case_evidence is not None else {},
        "logic": logic,
        # The card is a persisted output, so the writer itself passes
        # the numbers through the enumeration allow-list.
        "numbers": enumeration.clean_numbers(numbers),
        "agent_flags": list(agent_flags or []),
        "checker": checker if checker is not None
        else {"verdict": "not_run", "flags": []},
        "review": review if review is not None
        else {"state": "pending", "history": [],
              "approved_by": None, "approved_at": None},
    }
    card["display_case"] = display_case(card)
    check_card(card)
    return card


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------


def _label(name: str) -> str:
    """The block label, padded so the content column starts at BODY.
    A name that fills the label field, such as AGENT NOTES, still gets
    one separating space before its content."""
    held = "  " + name.ljust(11)
    if not held.endswith(" "):
        held += " "
    return held


def _body(text: str) -> str:
    return " " * BODY + text


def _block(name: str, lines: list[str]) -> list[str]:
    """One block: the label carries the first line, the rest indent to
    BODY, and an empty line inside a block stays truly empty."""
    return [_label(name) + lines[0]] \
        + [_body(line) if line else "" for line in lines[1:]]


def _fit(text: str, width: int) -> str:
    """One table cell, truncated to its column. Tables never wrap."""
    text = str(text)
    if len(text) <= width:
        return text
    return text[: max(0, width - 3)] + "..."


def _num(value: Any) -> str:
    """A count or a statistic with thousands separators, whole numbers
    without a decimal point."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,}"


def _header(card: dict, place: dict) -> str:
    """The header line. A short head pads its dashes out to WIDTH; the
    dash run never falls under HEADER_DASHES."""
    head = (f"-- {place['section']} {place['n']} of {place['of']}: "
            f"{card['variable']} ")
    tail = f"[ {card['display_case']} ]--[card {place['card']}]--"
    dashes = max(HEADER_DASHES, WIDTH - len(head) - len(tail))
    return head + "-" * dashes + tail


def _question_cell(source: dict) -> str:
    """The question column of one SOURCE row. A pairing with a printed
    question shows it as '<id> "<text>"', with the id's underscores
    shown as spaces. A row with no question shows its note, or the
    NSO-derived sentence when the note is empty too."""
    question = source.get("question")
    if question:
        label = str(question.get("id") or "").replace("_", " ")
        return label.ljust(6) + " " + '"' + str(question.get("text") or "") \
            + '"'
    return str(source.get("note") or "") or NOT_ASKED


def _source_lines(card: dict, legend: dict) -> list[str]:
    base = "variable".ljust(9) + "  " + "in".ljust(4) + "  "
    lines = [base + "question" + "page".rjust(WIDTH - BODY - len(base) - 8),
             "-" * 8 + "   " + "-" * 2 + "    " + "-" * 30 + "   " + "-" * 4]
    for source in (card.get("mapping") or {}).get("sources") or []:
        name = _fit(str(source.get("variable") or NO_VARIABLE), 9)
        dataset = source.get("dataset")
        handle = _fit(str((legend or {}).get(dataset, dataset)
                          if dataset else NO_DATASET), 4)
        question = source.get("question")
        page = question.get("page") if question else None
        page_text = str(page) if page is not None else NO_DATASET
        cell = _fit(_question_cell(source),
                    WIDTH - BODY - len(base) - len(page_text) - 1)
        lines.append(name.ljust(9) + "  " + handle.ljust(4) + "  " + cell
                     + page_text.rjust(WIDTH - BODY - len(base) - len(cell)))
    rejected = (card.get("mapping") or {}).get("alternatives_rejected") or []
    if rejected:
        lines.append("")
        lines.append("rejected: " + "; ".join(
            f"{r.get('id')} ({r.get('why')})" for r in rejected))
    return lines


def _logic_lines(card: dict) -> list[str]:
    block = str((card.get("logic") or {}).get("stata_block") or "")
    return [line for line in block.splitlines()
            if line.strip() and not _MARKER.match(line.strip())]


def _map_rows(card: dict) -> list[dict]:
    """The MAP rows: the response map joined with the engine's counts,
    plus one '?? unmapped' row per observed raw code the map does not
    handle."""
    logic = card.get("logic") or {}
    numbers = card.get("numbers") or {}
    source = numbers.get("source_counts") or {}
    counts = {**(source.get("by_category") or {}),
              **(source.get("missing_codes") or {})}
    if not source and not (numbers.get("engine") or {}).get("statistics_version"):
        # Old cards remain readable, but fidelity refuses their ambiguous
        # statistics contract until they have been recomputed.
        counts = (numbers.get("engine") or {}).get("by_category") or {}
    rows = []
    seen = set()
    for entry in logic.get("response_map") or []:
        raw = str(entry.get("raw"))
        seen.add(raw)
        rows.append({"raw": raw,
                     "raw_label": str(entry.get("raw_label") or ""),
                     "gld": entry.get("gld"),
                     "gld_label": str(entry.get("gld_label") or ""),
                     "rows": int(counts.get(raw, 0)),
                     "unmapped": False})
    for raw, count in counts.items():
        if str(raw) in seen:
            continue
        rows.append({"raw": str(raw), "raw_label": "", "gld": None,
                     "gld_label": "", "rows": int(count), "unmapped": True})
    return rows


def _map_row_line(row: dict) -> str:
    """One MAP table row. The rows count is right-anchored so the
    numbers line up under the header's rows column."""
    raw = _fit(row["raw"], 3).ljust(3) + "   "
    raw_label = _fit(row["raw_label"], 24).ljust(26)
    if row["unmapped"]:
        middle = "?? unmapped"
    else:
        gld = row["gld"]
        gld_text = _num(gld) if isinstance(gld, (int, float)) \
            else str(gld if gld is not None else ".")
        middle = _fit(gld_text, 3).ljust(3) + "   " \
            + _fit(row["gld_label"], 16)
    count = _num(row["rows"])
    return raw + raw_label + middle \
        + count.rjust(WIDTH + 7 - BODY - len(raw) - len(raw_label)
                      - len(middle))


def _map_lines(card: dict) -> list[str] | None:
    logic = card.get("logic") or {}
    note = str(logic.get("map_note") or "")
    if note:
        return [note]
    rows = _map_rows(card)
    if not rows:
        return None
    lines = ["raw   raw label            ->   gld   gld label          rows",
             "---   ------------------        ---   --------------  -------"]
    if len(rows) > MAP_MAX_ROWS:
        rest = len(rows) - MAP_MAX_ROWS
        rows = sorted(rows, key=lambda r: -r["rows"])[:MAP_MAX_ROWS]
        lines += [_map_row_line(row) for row in rows]
        lines.append(f"({rest} more rows in the card file)")
    else:
        lines += [_map_row_line(row) for row in rows]
    return lines


def _numbers_lines(card: dict) -> list[str]:
    numbers = card.get("numbers") or {}
    engine = numbers.get("engine") or {}
    parts = [f"n {_num(engine.get('n', 0))}",
             f"missing {_num(engine.get('missing', 0))}"]
    if engine.get("min") is not None or engine.get("max") is not None:
        parts.append(f"min {_num(engine.get('min'))}  "
                     f"max {_num(engine.get('max'))}")
    agrees = numbers.get("stata_agrees")
    if agrees is True:
        parts.append("Stata agrees")
    elif agrees is False:
        parts.append("Stata differs")
    if numbers.get("prior_year") is not None:
        parts.append(f"prior year {numbers['prior_year']}")
    if numbers.get("benchmark") is not None:
        parts.append(f"benchmark {numbers['benchmark']}")
    lines = ["   ".join(parts)]
    for transform in card.get("transforms") or []:
        if transform.get("type") != "imputation":
            continue
        felt = (transform.get("detail") or {}).get("sensitivity")
        if felt:
            lines.append(f"{felt.get('statistic')} under lower bound "
                         f"{_num(felt.get('lower'))} | midpoint "
                         f"{_num(felt.get('midpoint'))} | upper "
                         f"{_num(felt.get('upper'))}")
    return lines


def _transform_lines(card: dict) -> list[str]:
    lines: list[str] = []
    for transform in card.get("transforms") or []:
        kind = transform.get("type")
        detail = transform.get("detail") or {}
        if kind == "arithmetic":
            lines.append(f"arithmetic: {detail.get('formula')}")
        elif kind == "lookup":
            head = "lookup: "
            if detail.get("from") and detail.get("to"):
                head += f"{detail['from']} -> {detail['to']} through "
            lines.append(head + str(detail.get("crosswalk")))
            unmatched = detail.get("unmatched") or {}
            line = (f"unmatched: {unmatched.get('codes')} codes, "
                    f"{unmatched.get('rows')} rows -> "
                    f"{unmatched.get('to', 'unverified')}")
            if unmatched.get("listed"):
                line += "   [listed in the card]"
            lines.append(line)
        elif kind == "imputation":
            sentence = (f"imputation: {detail.get('assumption')}; "
                        f"top bracket = "
                        f"{(detail.get('top_bracket') or {}).get('rule')} "
                        f"({(detail.get('top_bracket') or {}).get('share')} "
                        "of earners sit there)")
            lines += textwrap.wrap(sentence, WIDTH - BODY)
        if detail.get("note"):
            lines.append(f"note: {detail['note']}")
    return lines


def _checker_lines(card: dict) -> list[str]:
    checker = card.get("checker") or {}
    flags = checker.get("flags") or []
    verdict = checker.get("verdict", "not_run")
    lines = ["Review has not run"] if verdict == "not_run" else []
    if not flags and not lines:
        return ["ok" if verdict == "ok" else "Review flagged this variable"]
    for flag in flags:
        kind = str(flag.get("kind") or "flag")
        lines.append(f"FLAG ({kind}): {flag.get('text')}")
        if flag.get("suggestion"):
            lines.append(f"suggestion: {flag['suggestion']}")
    return lines


def render_card(card: dict, legend: dict, place: dict) -> str:
    """The card as the terminal shows it, one text.

    ``legend`` maps a source row's dataset name to its D-handle for
    the section screen; a name the legend does not hold shows as it
    is. ``place`` carries the section name, the position ("n" of
    "of") and the card number, for the header line.

    The screen is a persisted output, so the renderer passes the
    card's numbers through the enumeration allow-list, even for an
    old card written before the allow-list existed.
    """
    card = dict(card)
    card["numbers"] = enumeration.clean_numbers(card.get("numbers"))
    blocks: list[tuple[str, list[str] | None]] = []
    blocks.append(("WHAT", [str(card.get("definition") or "")]))
    blocks.append(("SOURCE", _source_lines(card, legend)))
    universe = str((card.get("logic") or {}).get("universe") or "")
    blocks.append(("UNIVERSE", [universe] if universe else None))
    logic_lines = _logic_lines(card)
    blocks.append(("LOGIC", logic_lines or None))
    blocks.append(("MAP", _map_lines(card)))
    blocks.append(("NUMBERS", _numbers_lines(card)))
    transform_lines = _transform_lines(card)
    blocks.append(("TRANSFORM", transform_lines or None))
    notes = [f"{f['about']}: {f['reason']}" for f in card.get("agent_flags") or []]
    blocks.append(("AGENT NOTES", notes or None))
    blocks.append(("CHECKER", _checker_lines(card)))

    lines = [_header(card, place)]
    for name, content in blocks:
        if content is None:
            continue
        lines.append("")
        lines += _block(name, content)
    lines.append("")
    imputed = any(t.get("type") == "imputation"
                  for t in card.get("transforms") or [])
    lines.append(KEY_ROW_IMPUTATION if imputed else KEY_ROW)
    return "\n".join(lines)

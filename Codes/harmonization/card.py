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

The renderer facts the approved screens pin down (with the owner's
2026-09-23 rulings):

* The blocks run WHAT, SOURCE, UNIVERSE, LOGIC, MAP, NUMBERS,
  BENCHMARK, TRANSFORM, CHECKER, then the key row. The TRANSFORM
  block prints only when the transform list is non-empty, above the
  CHECKER block and the key row, as the approved lookup screen shows.
  The BENCHMARK block prints only on a card that carries one, after
  NUMBERS and before TRANSFORM, as the owner approved on 2026-09-23
  through the GEO 2024 mock (design note section 7.2). Its content
  passes through the allow-list gate in benchmarks.py.
* The imputation sentence of the TRANSFORM block wraps as prose; the
  lookup lines carry file names and never wrap, and tables never wrap
  either. Too-long table cells truncate.
* The LOGIC block always prints every line. The owner rejected logic
  truncation on 2026-09-23.
* A MAP over MAP_MAX_ROWS rows truncates, but the truncation protects
  the exceptions: every "?? unmapped" row and every missing-code row
  always shows. The remaining slots go to the biggest mapped rows,
  and the count line says "all mapped" only when that is true of the
  hidden rows.
* The NUMBERS block shows the missing share next to the missing
  count, one decimal, computed as missing over n plus missing.
* The UNIVERSE line names logic.depends_on by exception, with the
  dependency's card number when ``place["cards"]`` carries one.
* Three approve-key rows exist: plain, imputation, and open flag.
  When a card has both an imputation and an open flag, the flag
  wording wins, because an unresolved objection outranks a stated
  assumption.

The owner's rulings of 2026-09-25 (the mock of the redesigned run,
version 3) add four facts:

* A card whose checker did not run says "not run in this version" in
  the CHECKER block.
* The benchmark flags of a card print as one CHECKER line, for example
  "FLAG (benchmark): 2 rates are more than 1.5 points from the
  benchmark. See BENCHMARK." The card file keeps one flag for each
  breached row (decision 5 of the mock; it changes section 7.2 of the
  design note, which printed one line for each row).
* The AGENT NOTES, the notes of the SOURCE rows and the reasons of the
  rejected sources are model text. ``plain_words`` replaces the exact
  internal phrases of the mock's word table (NOTE_WORDS) when the card
  prints them. The card file keeps the model's words (decision 10).
* A note and a rejected source wrap at NOTE_WIDTH columns, with a
  hanging indent. Each rejected source starts its own line.

``colorize`` styles a rendered text at print time only. The renderer
stays pure text and the goldens stay plain. ANSI codes are emitted
only for a real terminal, and Windows terminals get VT processing
enabled first, in the pattern of Codes/readiness's ui module (plain
everywhere styling cannot be proven safe, and GLD_PLAIN forces plain).

No model call and no file write happens in this module.
"""
from __future__ import annotations

import json
import math
import re
import sys
import textwrap
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import benchmarks  # noqa: E402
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
KEY_ROW_FLAG = ("  [a]pprove (this overrides the open flag)"
                "   [s]pawn   [k]skip")

# The CHECKER content of a card whose checker did not run (the mock of
# 2026-09-25, screen 7).
CHECKER_NOT_RUN = "not run in this version"

# The right edge of the prose on a card: the AGENT NOTES and the
# rejected sources. The mock assumes a window of 100 columns. Tables
# keep WIDTH and never wrap.
NOTE_WIDTH = 100

# The on-screen word map of the mock (decision 10). The left phrase is
# an internal word that a model note can use. The right phrase is the
# word a person reads. Only exact phrases change. A general word of
# the table, such as "paid" or "request", stays, because the notes use
# it in its normal sense ("paid employee" is a GLD category). The
# longer phrase wins, so "the engine subset has" changes as one unit
# and the verb agrees with its new subject.
NOTE_WORDS = (
    ("the engine subset has", "the Stata commands that a card may use have"),
    ("the engine subset", "the Stata commands that a card may use"),
    ("engine subset", "Stata commands that a card may use"),
    ("the candidates entry", "the source list"),
    ("the candidates file", "the source list"),
    ("candidates entry", "source list"),
    ("candidates file", "source list"),
    ("section candidates", "source search"),
    ("the session frame", "the data the agent reads"),
    ("session frame", "data the agent reads"),
    ("the template pass", "the template step"),
    ("template pass", "template step"),
    ("the question index", "the encoded questionnaire"),
    ("question index", "encoded questionnaire"),
    ("the Stata fidelity run", "the Stata check"),
    ("Stata fidelity run", "Stata check"),
    ("the fidelity run", "the Stata check"),
    ("Stata fidelity", "Stata check"),
    ("the review loop", "the review"),
    ("review loop", "review"),
    ("the prep-2 classification", "the data preparation"),
    ("the prep-2 assembly", "the data preparation"),
    ("prep-2 classification", "the data preparation"),
    ("prep-2 assembly", "the data preparation"),
    ("the prep-2", "the data preparation"),
    ("prep-2", "the data preparation"),
    ("the wb_gateway", "the World Bank gateway"),
    ("wb_gateway", "the World Bank gateway"),
    ("provider-email", "email to the NSO"),
)

# The "about" field of a note is a short label. These whole labels
# change as one word.
ABOUT_WORDS = {"candidates": "source list", "candidate": "source list",
               "candidates entry": "source list",
               "candidates file": "source list"}

_NOTE_MAP = {old.casefold(): new for old, new in NOTE_WORDS}
_NOTE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    + "|".join(re.escape(old) for old, _ in
               sorted(NOTE_WORDS, key=lambda pair: -len(pair[0])))
    + r")(?![A-Za-z0-9_])", re.IGNORECASE)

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


def _block(name: str, lines: list[str]) -> list[str]:
    """One block: the label carries the first line, the rest indent to
    the column where the first line starts (BODY, or one more for the
    11-character AGENT NOTES label), and an empty line inside a block
    stays truly empty."""
    label = _label(name)
    pad = " " * len(label)
    return [label + lines[0]] \
        + [pad + line if line else "" for line in lines[1:]]


def plain_words(text: Any) -> str:
    """Model text with the internal phrases of NOTE_WORDS replaced by
    the words a person reads. A phrase at the start of a sentence keeps
    its capital letter. The card file keeps the model's words; only the
    screen changes."""
    def swap(found: re.Match) -> str:
        said = found.group(0)
        new = _NOTE_MAP[said.casefold()]
        if said[:1].isupper() and new[:1].islower():
            new = new[:1].upper() + new[1:]
        return new

    return _NOTE_PATTERN.sub(swap, str(text if text is not None else ""))


def about_words(about: Any) -> str:
    """The label of one note as the screen shows it."""
    text = str(about if about is not None else "").strip()
    return ABOUT_WORDS.get(text.casefold(), plain_words(text))


def note_texts(card: dict) -> list[tuple[str, str]]:
    """The AGENT NOTES as the screen shows them: (label, reason) pairs,
    with the word map applied."""
    return [(about_words(flag.get("about")), plain_words(flag.get("reason")))
            for flag in card.get("agent_flags") or []
            if isinstance(flag, dict)]


def _wrap(text: str, width: int) -> list[str]:
    """Prose wrapped at ``width``. A long word (a file name, a variable
    name) is never cut."""
    return textwrap.wrap(text, max(width, 20), break_long_words=False,
                         break_on_hyphens=False) or [text]


def _notes_lines(card: dict) -> list[str]:
    """The AGENT NOTES body: one note after another, each wrapped at
    NOTE_WIDTH with the label column as its hanging indent."""
    width = NOTE_WIDTH - len(_label("AGENT NOTES"))
    lines: list[str] = []
    for about, reason in note_texts(card):
        lines += _wrap(f"{about}: {reason}", width)
    return lines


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


def _stat(value: Any) -> str:
    """A statistic of a continuous variable for the screen: a whole
    number as ``_num`` prints it, else at most 4 decimals (4 significant
    digits below 1), with no trailing zero. The card file keeps the full
    number; only the screen rounds it."""
    if (isinstance(value, bool) or not isinstance(value, float)
            or value.is_integer() or not math.isfinite(value)):
        return _num(value)
    size = abs(value)
    places = 4 if size >= 1 else min(12, 3 - math.floor(math.log10(size)))
    text = f"{value:,.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    # A number too small for 12 decimals keeps its own form.
    return _num(value) if text in ("0", "-0") else text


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
    return plain_words(source.get("note") or "") or NOT_ASKED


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
        # One rejected source per line, as the mock shows it. The
        # first line carries "rejected: ", and every other line indents
        # under the first name.
        lines.append("")
        head = "rejected: "
        width = NOTE_WIDTH - BODY - len(head)
        for number, row in enumerate(rejected):
            item = f"{row.get('id')} ({plain_words(row.get('why'))})"
            wrapped = _wrap(item, width)
            lines.append((head if number == 0 else " " * len(head))
                         + wrapped[0])
            lines += [" " * len(head) + part for part in wrapped[1:]]
    return lines


def _logic_lines(card: dict) -> list[str]:
    block = str((card.get("logic") or {}).get("stata_block") or "")
    return [line for line in block.splitlines()
            if line.strip() and not _MARKER.match(line.strip())]


def _map_rows(card: dict) -> list[dict]:
    """The MAP rows: the response map joined with the engine's counts,
    plus one '?? unmapped' row per observed raw code the map does not
    handle. Each row says whether it is an exception: an unmapped row,
    or a missing-code row (the raw code is a missing token, the source
    counted it as a missing code, or its gld value is the dot)."""
    logic = card.get("logic") or {}
    numbers = card.get("numbers") or {}
    source = numbers.get("source_counts") or {}
    counts = {**(source.get("by_category") or {}),
              **(source.get("missing_codes") or {})}
    if not source and not (numbers.get("engine") or {}).get("statistics_version"):
        # Old cards remain readable, but fidelity refuses their ambiguous
        # statistics contract until they have been recomputed.
        counts = (numbers.get("engine") or {}).get("by_category") or {}
    missing_raws = {str(token) for token in logic.get("missing_tokens") or []}
    missing_raws |= {str(raw) for raw in (source.get("missing_codes")
                                          or {})}
    rows = []
    seen = set()
    for entry in logic.get("response_map") or []:
        raw = str(entry.get("raw"))
        seen.add(raw)
        gld = entry.get("gld")
        rows.append({"raw": raw,
                     "raw_label": str(entry.get("raw_label") or ""),
                     "gld": gld,
                     "gld_label": str(entry.get("gld_label") or ""),
                     "rows": int(counts.get(raw, 0)),
                     "unmapped": False,
                     "exception": raw in missing_raws or gld is None
                     or str(gld) == "."})
    for raw, count in counts.items():
        if str(raw) in seen:
            continue
        rows.append({"raw": str(raw), "raw_label": "", "gld": None,
                     "gld_label": "", "rows": int(count), "unmapped": True,
                     "exception": True})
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
        # The truncation protects the exceptions (the owner, 2026-09-23):
        # every unmapped row and every missing-code row always shows.
        # The remaining slots go to the biggest mapped rows. The count
        # line proves the absence of hidden exceptions.
        protected = [row for row in rows if row["exception"]]
        mapped = sorted((row for row in rows if not row["exception"]),
                        key=lambda r: -r["rows"])
        slots = max(0, MAP_MAX_ROWS - len(protected))
        shown = protected + mapped[:slots]
        hidden = mapped[slots:]
        shown = sorted(shown, key=lambda r: -r["rows"])
        lines += [_map_row_line(row) for row in shown]
        tail = ", all mapped" if all(not row["exception"]
                                     for row in hidden) else ""
        lines.append(f"({len(hidden)} more rows in the card file{tail})")
    else:
        lines += [_map_row_line(row) for row in rows]
    return lines


def _missing_share(engine: dict) -> str:
    """The missing share, one decimal, missing over n plus missing.
    The rows with a value and the missing rows together are the
    denominator. A card without countable numbers shows no share."""
    n = engine.get("n", 0)
    missing = engine.get("missing", 0)
    for value in (n, missing):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return ""
    total = n + missing
    if total <= 0:
        return ""
    return f" ({missing / total * 100:.1f}%)"


def _universe_line(card: dict, place: dict) -> str:
    """The UNIVERSE content: the universe sentence, and the
    dependencies by exception. A non-empty logic.depends_on adds
    "  (uses lstatus, card 33)", with the card number when
    ``place["cards"]`` maps the dependency to one, and the bare name
    otherwise. An empty depends_on adds nothing."""
    logic = card.get("logic") or {}
    universe = str(logic.get("universe") or "")
    depends = [str(name) for name in logic.get("depends_on") or []]
    if not depends:
        return universe
    numbers = (place or {}).get("cards") or {}
    said = []
    for name in depends:
        number = numbers.get(name)
        said.append(f"{name}, card {number}" if number is not None else name)
    tail = "(uses " + "; ".join(said) + ")"
    return universe + "  " + tail if universe else tail


def _numbers_lines(card: dict) -> list[str]:
    numbers = card.get("numbers") or {}
    engine = numbers.get("engine") or {}
    parts = [f"n {_num(engine.get('n', 0))}",
             f"missing {_num(engine.get('missing', 0))}"
             + _missing_share(engine)]
    if engine.get("min") is not None or engine.get("max") is not None:
        parts.append(f"min {_stat(engine.get('min'))}  "
                     f"max {_stat(engine.get('max'))}")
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


# The BENCHMARK table geometry: the label column, then one column per
# source, separated by three spaces. The columns run ours, WDI,
# ILOSTAT, report, as the owner approved on 2026-09-23 through the
# GEO 2024 mock.
BENCH_LABEL_WIDTH = 25
BENCH_COLUMNS = (("ours", 5), ("WDI", 4), ("ILOSTAT", 7), ("report", 6))
BENCH_GAP = "   "
BENCH_HEAD = "weighted, age 15+"


def _bench_cell(value: Any, width: int) -> str:
    """One BENCHMARK value cell: one decimal, or the dash of an honest
    hole. A missing source is never a zero."""
    if value is None:
        return "-".rjust(width)
    return f"{value:.1f}".rjust(width)


def _benchmark_lines(card: dict) -> list[str] | None:
    """The BENCHMARK block body, or None when the card has no block.

    The block passes through the allow-list gate, so the screen only
    ever shows numbers and the labels of ROW_DEFINITIONS. A breached
    row carries the leading "⚠ " mark. The counts note prints once,
    as the trailing line, when any counts-derived row is present.
    """
    if card.get("benchmark") is None:
        return None
    block = benchmarks.clean_benchmark(card.get("benchmark"))
    if not block["rows"]:
        return None
    head = BENCH_HEAD.ljust(BENCH_LABEL_WIDTH) \
        + "".join(BENCH_GAP + name.rjust(width)
                  for name, width in BENCH_COLUMNS)
    rule = "-" * BENCH_LABEL_WIDTH \
        + "".join(BENCH_GAP + "-" * width for _, width in BENCH_COLUMNS)
    lines = [head, rule]
    for row in block["rows"]:
        label = ("⚠ " if row["breach"] else "") + row["label"]
        cells = (_bench_cell(row["ours"], BENCH_COLUMNS[0][1]),
                 _bench_cell(row["wdi"], BENCH_COLUMNS[1][1]),
                 _bench_cell(row["ilostat"], BENCH_COLUMNS[2][1]),
                 _bench_cell(row["report"], BENCH_COLUMNS[3][1]))
        lines.append(_fit(label, BENCH_LABEL_WIDTH).ljust(BENCH_LABEL_WIDTH)
                     + "".join(BENCH_GAP + cell for cell in cells))
    if block["note"]:
        lines.append(f"({block['note']})")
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


_BAND = re.compile(r"\bband (\d+(?:\.\d+)?)\b")


def _benchmark_flag_line(flags: list[dict], card: dict) -> str:
    """The one CHECKER line for the benchmark flags of a card.

    The band comes from the flag texts, which state it, or else from
    the card's BENCHMARK block. Without a band the line says "outside
    the band", so no number is invented.
    """
    bands = set()
    for flag in flags:
        found = _BAND.search(str(flag.get("text") or ""))
        if found:
            bands.add(float(found.group(1)))
    band = bands.pop() if len(bands) == 1 else None
    if band is None and not bands:
        block = card.get("benchmark")
        held = block.get("band") if isinstance(block, dict) else None
        if isinstance(held, (int, float)) and not isinstance(held, bool) \
                and held > 0:
            band = float(held)
    rates = "1 rate is" if len(flags) == 1 else f"{len(flags)} rates are"
    if band is not None:
        return (f"FLAG (benchmark): {rates} more than {band:g} points from "
                "the benchmark. See BENCHMARK.")
    return (f"FLAG (benchmark): {rates} outside the band of the "
            "benchmark. See BENCHMARK.")


def _checker_lines(card: dict) -> list[str]:
    checker = card.get("checker") or {}
    flags = checker.get("flags") or []
    verdict = checker.get("verdict", "not_run")
    lines = [CHECKER_NOT_RUN] if verdict == "not_run" else []
    if not flags and not lines:
        return ["ok" if verdict == "ok" else "Review flagged this variable"]
    # The benchmark flags print as one line, at the place of the first
    # one (decision 5 of the mock). The card file keeps each flag.
    benchmark = [flag for flag in flags
                 if str(flag.get("kind") or "") == "benchmark"]
    said = False
    for flag in flags:
        kind = str(flag.get("kind") or "flag")
        if kind == "benchmark":
            if not said:
                lines.append(_benchmark_flag_line(benchmark, card))
                said = True
            continue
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
    universe = _universe_line(card, place)
    blocks.append(("UNIVERSE", [universe] if universe else None))
    logic_lines = _logic_lines(card)
    blocks.append(("LOGIC", logic_lines or None))
    blocks.append(("MAP", _map_lines(card)))
    blocks.append(("NUMBERS", _numbers_lines(card)))
    blocks.append(("BENCHMARK", _benchmark_lines(card)))
    transform_lines = _transform_lines(card)
    blocks.append(("TRANSFORM", transform_lines or None))
    notes = _notes_lines(card)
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
    flagged = (card.get("checker") or {}).get("verdict") == "flag"
    # When both variants apply, the flag wording wins, because an
    # unresolved objection outranks a stated assumption (the owner,
    # 2026-09-23).
    if flagged:
        lines.append(KEY_ROW_FLAG)
    elif imputed:
        lines.append(KEY_ROW_IMPUTATION)
    else:
        lines.append(KEY_ROW)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# the colorizer (print time only; the renderer and the goldens stay plain)
# ---------------------------------------------------------------------------

# The scheme the owner delegated on 2026-09-23. RED marks a
# contradiction or a stoppage. YELLOW marks a judgment call. GREEN
# marks exactly one thing, the section-complete summary line.
_ANSI_RED = "\x1b[31m"
_ANSI_YELLOW = "\x1b[33m"
_ANSI_GREEN = "\x1b[32m"
_ANSI_RESET = "\x1b[0m"

_RED_MARKS = ("Stata differs", "RED:", "agent_failed")
_YELLOW_MARKS = ("FLAG (", "?? unmapped", "doubtful", "⚠")
_GREEN_LINE = re.compile(r"^\s*section \S+ complete:")
_SKIPPED_COUNT = re.compile(r"\b([1-9][0-9,]*) skipped\b")


def _vt_ready(stream: Any) -> bool:
    """True when the stream is a terminal that renders ANSI codes.

    This mirrors the plain-mode triggers of Codes/readiness's ui
    module: piped output, GLD_PLAIN and a missing terminal all stay
    plain. On Windows, VT processing is enabled first, the way rich
    does for that ui module; when enabling fails, the text stays
    plain rather than printing raw escapes into PowerShell.
    """
    import os  # noqa: PLC0415

    if os.environ.get("GLD_PLAIN", "").strip():
        return False
    try:
        if not stream.isatty():
            return False
    except Exception:
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes  # noqa: PLC0415

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        # 0x0004 is ENABLE_VIRTUAL_TERMINAL_PROCESSING.
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def _colorize_line(line: str) -> str:
    if _GREEN_LINE.match(line):
        return _ANSI_GREEN + line + _ANSI_RESET
    if any(mark in line for mark in _RED_MARKS):
        return _ANSI_RED + line + _ANSI_RESET
    if any(mark in line for mark in _YELLOW_MARKS):
        return _ANSI_YELLOW + line + _ANSI_RESET
    return _SKIPPED_COUNT.sub(_ANSI_YELLOW + r"\1 skipped" + _ANSI_RESET,
                              line)


def colorize(text: str, stream: Any = None) -> str:
    """The rendered text with print-time colors, or unchanged.

    RED: a contradiction or a stoppage ("Stata differs", the gate's
    "RED:", "agent_failed"). YELLOW: a judgment call ("FLAG (",
    "?? unmapped", "doubtful", a breached benchmark row's "⚠", and a
    nonzero skipped count in a summary). GREEN: only the section-complete summary line. Nothing
    else is colored. ANSI codes are emitted only when ``stream`` (the
    default is sys.stdout) is a terminal that renders them.
    """
    if stream is None:
        stream = sys.stdout
    if not _vt_ready(stream):
        return text
    return "\n".join(_colorize_line(line) for line in text.split("\n"))

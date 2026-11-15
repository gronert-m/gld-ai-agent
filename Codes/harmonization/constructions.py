"""The closed operations of build B2 and the automatic variables.

Added (2026-10-01, B2 new constructions). The owner approved the B2 spec on
2026-09-30: "Yes approve", and for the derivations of S7: "yes!
industrycag10 can be derived deterministically form _isic... it should also
use the letters mapped to cat10 correctly... Make sure that p and q letters
are industrycat10 == 10".

Decision E1: "The new constructions are a closed set of operations that
code runs. The model only picks one and fills its fields." The registry is
schema_catalog.OPERATIONS. This module holds the Python form of each
operation (one function per row) and its Stata form (stata_lines). The
executor and the checker replay call the same Python functions, so the
independent proofs of each rule are the Python-Stata parity tests and the
test of the maps against the contract table.

The module also holds the library of the four automatic variables (S4):
the parser of the pinned template formula, the hand maps of the official
template and the value labels of each template block.

No function here returns or prints a data value in a message. Messages
hold names and fixed text only.

CHANGED (2026-10-01, B4b items 16 and 17): two more operations of the closed
set. divide_by_periods gives weight = source / k (owner, 2026-10-01: "a
period weight gives weight_q = source and weight = source / k"). band_midpoint
gives wage_no_compen from earnings bands (owner, 2026-10-01: "Ok if no exact
amount then lets impute the wage_no_compen using the midpoint, for the top
band, just use the minimum"), with 0 for a non-paid worker (approved empstat
2).

CHANGED (2026-10-04, build D2b): one more operation of the closed set.
crosswalk maps each source code of industrycat_isic or occup_isco through a
bundled correspondence table (Codes/tools/resources). Owner, 2026-10-04: "1 2
6 7 ... I think pretty much they are all important" (item 7 of BUILD-PLAN.md
section D: "The crosswalk step (four-digit NACE to ISIC)").

CHANGED (2026-10-04, build D2a): the code-only operation household_count
gives hsize, the number of person records with the same approved hhid
(owner, 2026-10-04: "1 2 6 7"; build D, item 2: "hsize: a count per
household").

CHANGED (2026-10-05, the minimum ages from the data): the code-only
operation data_minimum gives minlaborage or ed_mod_age, the youngest
approved age with an answer to the question (owner, 2026-10-05: "we just
look at the minimum value where the education or labor questona are non
missing", and the choice "Use the data minimum").

CHANGED (2026-10-08, the arithmetic operation): one more operation of the
closed set. arithmetic computes whours, unempldur_l, unempldur_u or
wage_no_compen from number columns with a formula of ten node forms (owner,
2026-10-08: "We should expouse artihmetic operations for the variables
involving numbers, like wage, like unempldur_l, whours. etc...", and the
choice "Ten parts"). A declared missing code of a formula column gives a
blank result, and a row with every formula column blank stays blank (the
choice "Per column, codes blank").

The same arithmetic operation supports weight and weight_q for documented
scale conversions and survey-design calculations.

CHANGED (2026-11-04, rotation panel): household_period_key gives the
household of one period, the approved hhid and the time parts of a rotation
panel. household_count counts it, and period_key_lines is its Stata form.
Owner, 2026-11-03: "if rotation panel, we need to code hhid and pid without
the time component." Each period then counts alone, so hsize and the head
rule keep the values of before.
"""
from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction
import math
from numbers import Real
from pathlib import Path
import re
import sys
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
# Codes/tools holds classifications.py and its code lists. It goes at the
# end of the path, so a module of the harmonization folder keeps its name.
_TOOLS = HERE.parent / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.append(str(_TOOLS))

import checker_layer  # noqa: E402
import classifications  # noqa: E402
import schema_catalog  # noqa: E402


class OperationError(ValueError):
    """An operation cannot run on the given inputs. The message names
    columns and variables only, never a value."""


DATE_OPERATIONS = ("date_year", "date_month")
DERIVED_OPERATIONS = ("isic_broad_group", "isco_major_group")
# Stata's daily dates run from 01jan0100 to 31dec9999.
STATA_DAY_MIN = -679350
STATA_DAY_MAX = 2936549
MS_PER_DAY = 86_400_000
_DAY_ZERO = date(1960, 1, 1)
# A Stata daily date (%td) or datetime (%tc) format, with or without the
# left-align sign. The test is case-sensitive, as Stata's regexm is, so the
# leap-second format %tC is refused (B2 plan, section 2.2).
_DATE_FORMAT = re.compile(r"%-?t(?P<kind>[dc])")
# A whole number below this limit has the same text in Python
# (str(int(x))) and in Stata (strofreal(x, "%24.17g")).
EXACT_WHOLE = 2 ** 53
_DIGITS = re.compile(r"[0-9]+")
_FOUR_DIGITS = re.compile(r"[0-9]{4}")
_LETTER = re.compile(r"[A-Z]")
MAX_KEY_WIDTH = 32


def operation_of(construction: Any) -> str | None:
    """The operation of a construction, or None."""
    if not isinstance(construction, Mapping):
        return None
    name = construction.get("operation")
    return name if isinstance(name, str) else None


def not_a_date(column: str) -> str:
    """The reason of the unresolved card for a date column of another form."""
    return f"{column} is not a Stata daily date or datetime (%td or %tc)"


def code_only_reason(operation: str) -> str:
    """The reason of the unresolved card for a code-only operation."""
    return f"the operation {operation} is built by code only"


def date_kind(display_format: Any) -> str | None:
    """"td", "tc" or None for the trusted display format of a column."""
    if not isinstance(display_format, str):
        return None
    found = _DATE_FORMAT.match(display_format)
    return f"t{found['kind']}" if found else None


def _declared_missing(value: Any, codes: Sequence[Any]) -> bool:
    """True for a value that equals a declared missing code. A text compares
    exactly with a text code, as Stata does."""
    for code in codes or ():
        if code is None:
            continue
        if isinstance(value, str) != isinstance(code, str):
            continue
        if checker_layer.equal(value, code):
            return True
    return False


# ---------------------------------------------------------------------------
# date_year and date_month
# ---------------------------------------------------------------------------

def date_part(operation: str, value: Any, kind: str,
              missing_codes: Sequence[Any] = ()) -> tuple[Any, bool]:
    """The year or the month of one Stata date value, and True when the
    value cannot be read as a date (it counts as an unmapped row).

    %td: whole days since 01jan1960. %tc: milliseconds since 01jan1960
    00:00, and the day is floor(value / 86,400,000). A day outside 01jan0100
    to 31dec9999 gives missing and counts. A blank or a declared missing
    code gives missing and does not count."""
    if operation not in DATE_OPERATIONS or kind not in ("td", "tc"):
        raise OperationError("The date operation or the date form is unknown")
    if checker_layer.missing(value) or _declared_missing(value, missing_codes):
        return None, False
    if isinstance(value, bool) or not isinstance(value, Real) \
            or not math.isfinite(value):
        return None, True
    if kind == "td":
        if not float(value).is_integer():
            return None, True
        day = int(value)
    else:
        day = math.floor(Fraction(float(value)) / MS_PER_DAY)
    if not STATA_DAY_MIN <= day <= STATA_DAY_MAX:
        return None, True
    found = _DAY_ZERO + timedelta(days=day)
    return (found.year if operation == "date_year" else found.month), False


# ---------------------------------------------------------------------------
# pad_two_digit
# ---------------------------------------------------------------------------

def code_text(value: Any) -> str | None:
    """The text of one classification code, or None when it is not a code.

    A text is stripped of spaces, as Stata's strtrim() does. A number must
    be finite, whole and below 2**53; it gives str(int(value)), which is the
    text of strofreal(value, "%24.17g")."""
    if isinstance(value, str):
        return value.strip(" ")
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    number = float(value)
    if not math.isfinite(number) or not number.is_integer() \
            or abs(number) >= EXACT_WHOLE:
        return None
    return str(int(number))


def pad_two_digit(value: Any, width: int,
                  missing_codes: Sequence[Any] = ()) -> tuple[Any, bool]:
    """The two-digit code of one source value, and True when the value is
    not a code that the rule can format (it counts).

    The text must hold digits only and be at most ``width`` long. Then it
    is padded on the left to the width, and the first two digits with "00"
    are the result (classifications.two_digit_code)."""
    if checker_layer.missing(value) or _declared_missing(value, missing_codes):
        return None, False
    text = code_text(value)
    if text is None or not _DIGITS.fullmatch(text) or len(text) > width:
        return None, True
    return classifications.two_digit_code(text, width), False


def pad_full(value: Any, width: int,
             missing_codes: Sequence[Any] = ()) -> tuple[Any, bool]:
    """The full code of one source value, and True when the value is not a
    code that the rule can format (it counts).

    Added (2026-10-01, B3, R1). Owner: "Yes, they should keep to 4 digits,
    if only the 0 is missing in the beginning, and everything matches then
    lets keep it to four digits." The input rule is the rule of
    pad_two_digit. The text is padded on the left to the width, and every
    digit stays (classifications.left_pad)."""
    if checker_layer.missing(value) or _declared_missing(value, missing_codes):
        return None, False
    text = code_text(value)
    if text is None or not _DIGITS.fullmatch(text) or len(text) > width:
        return None, True
    return classifications.left_pad(text, width), False


# The Python form of each padding operation.
PAD_OPERATIONS = {"pad_two_digit": pad_two_digit, "pad_full": pad_full}


def join_text(texts: Sequence[str | None], separator: str) -> str | None:
    """The texts joined by the separator, with no width and no padding.

    Added (2026-11-14, flag and do not block). A blank part gives a blank
    result, as concatenate_padded does and as the Stata form does."""
    if any(text is None for text in texts):
        return None
    return separator.join(texts)


def _join_separator(construction: Mapping[str, Any]) -> str:
    """The separator of join_text. A separator outside the safe set raises
    OperationError, because Stata writes it inside a string literal."""
    separator = construction.get("separator", "")
    if not isinstance(separator, str) \
            or not re.fullmatch(schema_catalog.JOIN_SEPARATOR, separator):
        raise OperationError("The separator of the text join holds a character "
                             "that Stata cannot write")
    return separator


# ---------------------------------------------------------------------------
# concatenate_padded
# ---------------------------------------------------------------------------

def key_part_text(value: Any, column: str, noun: str = "key column") -> str | None:
    """The text of one key part, or None for a blank part.

    A text stays as stored; only "" is blank, as Stata's missing() reads a
    text. A number must be whole and below 2**53. Another value raises
    OperationError. CHANGED (2026-11-14, flag and do not block): ``noun``
    names the column in the error. The text join passes "source column"."""
    if isinstance(value, str):
        return value if value != "" else None
    if checker_layer.stata_missing(value):
        return None
    if isinstance(value, bool) or not isinstance(value, Real):
        raise OperationError(f"A part of the {noun} {column} is not a code")
    number = float(value)
    if not math.isfinite(number) or not number.is_integer():
        raise OperationError(f"The {noun} {column} holds a number with a fraction")
    if abs(number) >= EXACT_WHOLE:
        raise OperationError(f"The {noun} {column} holds a number that is too large")
    return str(int(number))


def concatenate_padded(texts: Sequence[str | None], widths: Sequence[int],
                       columns: Sequence[str], separator: str = "-") -> str | None:
    """The parts padded on the left with "0" to their widths and joined.

    A blank part gives a blank result. A part longer than its width raises
    OperationError. The zeros go before a sign, as Stata's substr() form
    puts them, so str.zfill is not used."""
    padded = []
    for text, width, column in zip(texts, widths, columns):
        if text is None:
            return None
        if len(text) > width:
            raise OperationError(f"A part of the key column {column} is wider "
                                 f"than its width {width}")
        padded.append("0" * (width - len(text)) + text)
    return separator.join(padded)


# ---------------------------------------------------------------------------
# isic_broad_group and isco_major_group
# ---------------------------------------------------------------------------
#
# The maps come from the contract table of contract_industrycat10.json
# (guidance "ISIC-to-industrycat10 crosswalk"), which is the GLD definition
# of industrycat10 for each ISIC version. The division to letter step is the
# ISIC structure of each version (the letter rows and the 4-digit codes of
# Codes/tools/resources/isic_codes.txt). One documented difference: the
# table lists P as "division 95" for Rev. 3 and 3.1, and ISIC Rev. 3.1 adds
# the divisions 96 and 97 to P. The contract says "A section letter is
# sufficient when it maps uniquely below", and P maps uniquely to 10.

_ISIC_3_SECTIONS = {
    "A": (1, 2), "B": (5, 5), "C": (10, 14), "D": (15, 37), "E": (40, 41),
    "F": (45, 45), "G": (50, 52), "H": (55, 55), "I": (60, 64), "J": (65, 67),
    "K": (70, 74), "L": (75, 75), "M": (80, 80), "N": (85, 85), "O": (90, 93),
    "P": (95, 95), "Q": (99, 99),
}
# The division range of each section letter, for each version with letters.
ISIC_SECTIONS = {
    "isic_3": dict(_ISIC_3_SECTIONS),
    "isic_3.1": {**_ISIC_3_SECTIONS, "P": (95, 97)},
    "isic_4": {
        "A": (1, 3), "B": (5, 9), "C": (10, 33), "D": (35, 35), "E": (36, 39),
        "F": (41, 43), "G": (45, 47), "H": (49, 53), "I": (55, 56), "J": (58, 63),
        "K": (64, 66), "L": (68, 68), "M": (69, 75), "N": (77, 82), "O": (84, 84),
        "P": (85, 85), "Q": (86, 88), "R": (90, 93), "S": (94, 96), "T": (97, 98),
        "U": (99, 99),
    },
}
_ISIC_3_GROUPS = {
    "A": 1, "B": 1, "C": 2, "D": 3, "E": 4, "F": 5, "G": 6, "H": 6, "I": 7,
    "J": 8, "K": 8, "L": 9, "M": 10, "N": 10, "O": 10, "P": 10, "Q": 10,
}
# The industrycat10 group of each section letter. P and Q give 10 in every
# version with letters (owner, 2026-09-30: "Then yes it should be 10").
INDUSTRYCAT10 = {
    "isic_3": dict(_ISIC_3_GROUPS),
    "isic_3.1": dict(_ISIC_3_GROUPS),
    "isic_4": {
        "A": 1, "B": 2, "C": 3, "D": 4, "E": 4, "F": 5, "G": 6, "I": 6, "H": 7,
        "J": 7, "K": 8, "L": 8, "M": 8, "N": 8, "O": 9, "P": 10, "Q": 10,
        "R": 10, "S": 10, "T": 10, "U": 10,
    },
}


def isic_section(code: str, version: str) -> str | None:
    """The section letter of the division of a 4-digit code, or None."""
    division = int(code[:2])
    for letter, (low, high) in ISIC_SECTIONS[version].items():
        if low <= division <= high:
            return letter
    return None


def _isic_2_group(code: str) -> int | None:
    """ISIC Rev. 2 has no letters. The first digit is the major division:
    1 to 8 give the group of that digit. Division 91 gives 9, the divisions
    92 to 96 give 10 and division 00 gives 10. Division 90 is the whole
    major division 9, so it is ambiguous and gives None. Another division
    with the first digit 0 or 9 gives None (decision B2-D12)."""
    first, division = code[0], int(code[:2])
    if first in "12345678":
        return int(first)
    if division == 91:
        return 9
    if 92 <= division <= 96 or division == 0:
        return 10
    return None


def isic_broad_group(code: Any, version: str) -> tuple[Any, bool]:
    """The industrycat10 group of one approved industrycat_isic code, and
    True when the code gives no group (it counts)."""
    if version not in schema_catalog.ISIC_VERSIONS:
        raise OperationError("The ISIC version is not known")
    if checker_layer.missing(code):
        return None, False
    if not isinstance(code, str):
        return None, True
    if _FOUR_DIGITS.fullmatch(code):
        if version == "isic_2":
            group = _isic_2_group(code)
        else:
            letter = isic_section(code, version)
            group = INDUSTRYCAT10[version][letter] if letter else None
    elif _LETTER.fullmatch(code) and version != "isic_2":
        group = INDUSTRYCAT10[version].get(code)
    else:
        group = None
    return (group, False) if group is not None else (None, True)


def isco_major_group(code: Any, version: str) -> tuple[Any, bool]:
    """The occup group of one approved occup_isco code: the first digit 1
    to 9 gives 1 to 9, and 0 gives 10 (armed forces). Another code gives
    None and counts."""
    if version not in schema_catalog.ISCO_DERIVED_VERSIONS:
        raise OperationError("The first-digit rule holds for ISCO-88 and ISCO-08 only")
    if checker_layer.missing(code):
        return None, False
    if not isinstance(code, str) or not _FOUR_DIGITS.fullmatch(code):
        return None, True
    first = int(code[0])
    return (first if first else 10), False


# ---------------------------------------------------------------------------
# divide_by_periods (2026-10-01, B4b item 16)
# ---------------------------------------------------------------------------

def period_count(values: Sequence[Any]) -> int:
    """k: the number of distinct nonblank values of a period column over all
    rows. A text of spaces is blank, as checker_layer.missing reads it
    (CHECKER K3)."""
    seen: set[Any] = set()
    for value in values:
        if checker_layer.missing(value):
            continue
        seen.add(value)
    return len(seen)


def divide_by_periods(value: Any, k: int,
                      missing_codes: Sequence[Any] = ()) -> tuple[Any, bool]:
    """The weight of one row: the source weight divided by k, and True when
    the value is not a number (it counts).

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "a period weight
    gives weight_q = source and weight = source / k". A blank and a declared
    missing code stay missing and do not count."""
    if checker_layer.missing(value) or _declared_missing(value, missing_codes):
        return None, False
    if not checker_layer.numeric(value):
        return None, True
    return value / k, False


# ---------------------------------------------------------------------------
# band_midpoint (2026-10-01, B4b item 17)
# ---------------------------------------------------------------------------

# The OperationError text of each band problem (schema_catalog.band_problem).
_BAND_ERRORS = {
    "two_bands": "A band code of {source} is in two bands",
    "reversed": "A band of {source} has its upper bound below its lower bound",
    "two_open": "The bands of {source} have more than one open top band",
    "open_not_top": "The open band of {source} is not the top band",
}
# The empstat code of a non-paid worker. The contract of wage_no_compen:
# "Assign wage_no_compen = 0 to every non-paid employee with empstat = 2."
NON_PAID = 2


def band_number(band: Mapping[str, Any]) -> float:
    """The value of one band: the midpoint of a closed band, the lower bound
    of the open top band (upper null)."""
    lower, upper = band["lower"], band["upper"]
    return float(lower) if upper is None else (lower + upper) / 2


def band_value(value: Any, bands: Sequence[Mapping[str, Any]], empstat: Any,
               missing_codes: Sequence[Any] = ()) -> tuple[Any, bool]:
    """wage_no_compen of one row from its band code, and True when the code
    is in no band (it counts).

    Added (2026-10-01, B4b item 17). Owner, 2026-10-01: "Ok if no exact
    amount then lets impute the wage_no_compen using the midpoint, for the
    top band, just use the minimum". A non-paid worker (approved empstat 2)
    gets 0, also with a blank band code. A blank and a declared missing code
    stay missing. A band code matches with the equality of the recode replay
    (checker_layer._has)."""
    if checker_layer.equal(empstat, NON_PAID):
        return 0.0, False
    if checker_layer.missing(value) or _declared_missing(value, missing_codes):
        return None, False
    for band in bands:
        if checker_layer._has(value, band["source_codes"]):
            return band_number(band), False
    return None, True


# ---------------------------------------------------------------------------
# crosswalk (2026-10-04, build D2b)
# ---------------------------------------------------------------------------
#
# Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important"
# (item 7 of BUILD-PLAN.md section D: "The crosswalk step (four-digit NACE to
# ISIC)"). The agent names a bundled correspondence table, and code maps
# each source code through it. The tables hold no weights, so a code with
# two or more targets (a split code) stays missing and counts (the split
# rule "unresolved"). A code that is not in the table stays missing and
# counts. The functions hold names, codes and counts only.

# The width of the codes of every bundled table.
CROSSWALK_WIDTH = 4


def crosswalk_code(value: Any) -> str | None:
    """The 4-digit source code of one value, or None when the value is not a
    code that the tables can hold.

    A text is stripped of spaces, as Stata's strtrim() does, and its first
    dot goes (the NACE class 01.11 is 0111). A number must be whole and
    below 2**53 (code_text); it keeps no dot, so 1.5 is not a code. The
    code must hold 1 to 4 digits, and it is padded on the left to 4."""
    if isinstance(value, str):
        text: str | None = value.strip(" ").replace(".", "", 1)
    else:
        text = code_text(value)
    if text is None or not _DIGITS.fullmatch(text) or len(text) > CROSSWALK_WIDTH:
        return None
    return classifications.left_pad(text, CROSSWALK_WIDTH)


def crosswalk_links(construction: Mapping[str, Any],
                    variable: Any) -> Mapping[str, tuple[str, ...]]:
    """The links of the table of one crosswalk construction.

    The table must be a bundled table of the variable
    (schema_catalog.CROSSWALK_TABLES), and the split rule must be
    "unresolved". OperationError names the problem with names only."""
    name = construction.get("table")
    table = schema_catalog.CROSSWALK_TABLES.get(name) if isinstance(name, str) else None
    if table is None or table.variable != schema_catalog.primary_of(variable):
        raise OperationError(f"The crosswalk table is not a table of {variable}")
    if construction.get("split_rule") != schema_catalog.CROSSWALK_SPLIT_RULE:
        raise OperationError("The crosswalk split rule is not unresolved")
    try:
        return classifications.crosswalk_links(name)
    except (OSError, ValueError, UnicodeError):
        raise OperationError(f"The crosswalk table {name} does not read") from None


def crosswalk_value(value: Any, links: Mapping[str, Sequence[str]],
                    missing_codes: Sequence[Any] = ()) -> tuple[Any, bool]:
    """The target code of one source value, and True when the value is not a
    code, is not in the table or is a split code (it counts).

    A blank and a declared missing code stay missing and do not count."""
    if checker_layer.missing(value) or _declared_missing(value, missing_codes):
        return None, False
    code = crosswalk_code(value)
    targets = links.get(code) if code is not None else None
    if not targets or len(targets) != 1:
        return None, True
    return targets[0], False


def _listed(counts: Mapping[str, int], links: Mapping[str, Sequence[str]] | None
            ) -> list[dict[str, Any]]:
    ordered = sorted(counts, key=lambda code: (-counts[code], code))
    return [{"code": code, "rows": counts[code],
             **({"targets": len(links[code])} if links is not None else {})}
            for code in ordered]


def crosswalk_summary(proposal: Mapping[str, Any], before: Mapping[str, Sequence[Any]],
                      rows: Sequence[bool]) -> dict[str, Any] | None:
    """The counts of a crosswalk result for the card, or None for another
    construction.

    Only the in-scope rows count, and a blank or a declared missing code
    does not count. Each group gives its distinct codes and its rows: one
    target, split (two or more targets) and not in the table, with every
    code of the last two. A value that is not a code is counted and
    never named, so no free text reaches the card.

    CHANGED (2026-11-14, card text is never cut). Owner, 2026-11-14: "Card
    text should flow to no limit." The last two groups list every code.
    They listed 12 codes."""
    construction = proposal.get("construction")
    if operation_of(construction) != "crosswalk":
        return None
    source = construction.get("source_id")
    values = before.get(source) if isinstance(source, str) else None
    if values is None:
        return None
    try:
        links = crosswalk_links(construction, proposal.get("variable"))
    except OperationError:
        return None
    declared = next((item.get("missing_codes") or [] for item in proposal.get("sources") or []
                     if isinstance(item, Mapping) and item.get("id") == source), [])
    one: dict[str, int] = {}
    split: dict[str, int] = {}
    absent: dict[str, int] = {}
    not_a_code = 0
    for row, value in enumerate(values):
        if row >= len(rows) or not rows[row]:
            continue
        if checker_layer.missing(value) or _declared_missing(value, declared):
            continue
        code = crosswalk_code(value)
        if code is None:
            not_a_code += 1
            continue
        targets = links.get(code)
        bucket = absent if not targets else one if len(targets) == 1 else split
        bucket[code] = bucket.get(code, 0) + 1
    return {
        "table": construction["table"],
        "split_rule": construction["split_rule"],
        "one_target": {"codes": len(one), "rows": sum(one.values())},
        "split": {"codes": len(split), "rows": sum(split.values()),
                  "listed": _listed(split, links)},
        "not_in_table": {"codes": len(absent), "rows": sum(absent.values()),
                         "listed": _listed(absent, None)},
        "not_a_code": not_a_code,
    }


# ---------------------------------------------------------------------------
# household_count (2026-10-04, build D2a)
# ---------------------------------------------------------------------------

def household_sizes(keys: Sequence[Any]) -> list[Any]:
    """hsize of each row: the number of rows with the same household key,
    or None for a row with a blank key.

    Added (2026-10-04, build D2a). Owner, 2026-10-04: "1 2 6 7" (build D,
    item 2: "hsize: a count per household"). Every person record counts
    (VAR-hsize.md: "Household size must equal the number of person records
    in each household"). The key compares as Stata's ``bysort hhid``
    compares it: a text exactly, a number by value. A blank is Stata's
    missing(): None, NaN or exactly "" (checker_layer.stata_missing), so a
    text of spaces is a key, as in Stata."""
    counts: dict[tuple, int] = {}
    parts: list[tuple | None] = []
    for key in keys:
        if checker_layer.stata_missing(key):
            parts.append(None)
            continue
        part = checker_layer._household_part(key)
        parts.append(part)
        counts[part] = counts.get(part, 0) + 1
    return [None if part is None else counts[part] for part in parts]


def household_period_key(hhid: Sequence[Any], before: Mapping[str, Sequence[Any]],
                         parts: Sequence[Sequence[Any]]) -> list[str | None]:
    """The household of one period: the approved hhid, then each time part
    of ``parts`` (column, width) padded on the left with 0 to its width,
    joined with "-". A row with a blank hhid or a blank time part gets None.

    Added (2026-11-04, rotation panel). hsize and the head rule of
    relationharm group by this key in a rotation panel, where hhid leaves
    out the time part. The key holds the text of the hhid of before when the
    time part was in the key, so the sizes stay. hhid is not padded again,
    so the key never merges two values of hhid. The Stata form is
    period_key_lines."""
    import rotation_panel  # noqa: PLC0415 - it imports this module

    try:
        return rotation_panel.household_period_key(
            hhid, before, [(str(column), int(width)) for column, width in parts])
    except (rotation_panel.RotationPanelError, OperationError) as error:
        raise OperationError(str(error)) from None


def period_parts(value: Any) -> tuple[tuple[str, int], ...]:
    """The trusted time parts (column, width) of the household of one
    period, or () (Added 2026-11-04, rotation panel). A part needs a column
    name and a width from 1 to MAX_KEY_WIDTH."""
    found: list[tuple[str, int]] = []
    for item in value or ():
        if isinstance(item, Mapping):
            column, width = item.get("column"), item.get("width")
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            column, width = item
        else:
            raise OperationError("A time part of the household key is not a column and a width")
        if not isinstance(column, str) or not column or isinstance(width, bool) \
                or not isinstance(width, int) or not 1 <= width <= MAX_KEY_WIDTH:
            raise OperationError("A time part of the household key is not a column and a width")
        found.append((column, width))
    return tuple(found)


# ---------------------------------------------------------------------------
# data_minimum (2026-10-05, the minimum ages from the data)
# ---------------------------------------------------------------------------

def answered(value: Any, missing_codes: Sequence[Any] = ()) -> bool:
    """True for an answer: a value that is not blank and not a declared
    missing code. A text of spaces is blank (checker_layer.missing), and a
    text compares exactly with a text code, as in Stata.

    Added (2026-10-05, the minimum ages from the data). The card of the
    data minimum (proposal_executor.data_minimum) and the operation
    data_minimum use this one rule, so the card and the value agree."""
    return not checker_layer.missing(value) and not _declared_missing(value, missing_codes)


def answer_ages(values: Sequence[Any], ages: Sequence[Any],
                missing_codes: Sequence[Any] = ()) -> dict[float, int]:
    """The people with an answer in ``values`` at each approved age, as
    {age: people}. A row with no numeric age does not count. Ages and counts
    only (Added 2026-10-05, the minimum ages from the data)."""
    counts: dict[float, int] = {}
    for value, years in zip(values, ages):
        if not answered(value, missing_codes) or not checker_layer.numeric(years):
            continue
        counts[float(years)] = counts.get(float(years), 0) + 1
    return counts


def youngest_answer_age(values: Sequence[Any], ages: Sequence[Any],
                        missing_codes: Sequence[Any] = ()) -> int | float | None:
    """The youngest approved age with an answer in ``values``, or None when
    nobody has an answer. A whole age is an int.

    Added (2026-10-05, the minimum ages from the data). Owner, 2026-10-05:
    "we just look at the minimum value where the education or labor
    questona are non missing"."""
    counts = answer_ages(values, ages, missing_codes)
    if not counts:
        return None
    youngest = min(counts)
    return int(youngest) if youngest.is_integer() else youngest


# ---------------------------------------------------------------------------
# arithmetic (2026-10-08, the arithmetic operation)
# ---------------------------------------------------------------------------
#
# Owner, 2026-10-08: "We should expouse artihmetic operations for the
# variables involving numbers, like wage, like unempldur_l, whours. etc...",
# and "we need to be able to combine months and years ... Then we need to be
# able to convert this". The owner chose the ten node forms ("Ten parts") and
# the blank rule "Per column, codes blank". The rules of the Python half
# follow the Stata probes of arithmetic-DESIGN.md and arithmetic-CHALLENGE.md:
# round is floor(x / to + 0.5) * to (Python round() rounds a half to even);
# add and multiply go left to right, one step at a time (Stata computes
# (a + b) + c); a value above c(maxdouble) is a Stata missing value, but a
# large negative value is a value; a blank term of minimum or maximum gives
# a blank (Stata's min() and max() skip a missing argument, so the Stata
# form guards each term); each column value is a float before the first
# step; and -0.0 is 0.0.

# c(maxdouble) of Stata 19 MP: +1.fffffffffffffX+3fe. A larger double is a
# Stata missing value.
STATA_MAX_DOUBLE = float.fromhex("0x1.fffffffffffffp+1022")
# The outcome of one row: a value, or the reason of a blank result.
VALUE = "value"
ARITHMETIC_BLANKS = ("missing_code", "every_blank", "part_blank", "zero_divisor",
                     "too_large")
MISSING_CODE, EVERY_BLANK, PART_BLANK, ZERO_DIVISOR, TOO_LARGE = ARITHMETIC_BLANKS
# The key of the people that the fixed template lines cleared, and of the
# people whose blank zero column counted as 0.
TEMPLATE_LINE = "template_line"
COUNTED_AS_ZERO = "counted_as_zero"
_SYMBOLS = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}


class _Blank(Exception):
    """A step of a formula gives a blank result (ZERO_DIVISOR or TOO_LARGE)."""

    def __init__(self, outcome: str) -> None:
        super().__init__(outcome)
        self.outcome = outcome


def _checked(number: float) -> float:
    # One-sided, as in Stata: a value above c(maxdouble) and a value that is
    # not finite are missing values. A finite negative value is a value.
    if not math.isfinite(number) or number > STATA_MAX_DOUBLE:
        raise _Blank(TOO_LARGE)
    return number


def formula_columns(formula: Any) -> list[Mapping[str, Any]]:
    """The column nodes of a formula in tree order. OperationError for a
    node outside the ten forms."""
    try:
        return schema_catalog.formula_columns(formula)
    except ValueError:
        raise OperationError("A formula node is not one of the ten forms") from None


def number_codes(source: str, codes: Sequence[Any]) -> tuple[float, ...]:
    """The declared missing codes of a formula column, as floats. A code
    that is not a finite number raises OperationError, because the Stata
    half refuses it too (template_adapter validate_literal)."""
    found = []
    for code in codes or ():
        if code is None:
            continue
        if isinstance(code, (bool, str)) or not isinstance(code, Real) \
                or not math.isfinite(code):
            raise OperationError(f"A missing code of {source} is not a number")
        found.append(float(code))
    return tuple(found)


class Formula:
    """One formula of the operation arithmetic with the declared missing
    codes of its columns (Added 2026-10-08, the arithmetic operation)."""

    def __init__(self, formula: Any, codes: Mapping[str, Sequence[Any]]) -> None:
        columns = formula_columns(formula)
        self.tree = formula
        self.names = list(dict.fromkeys(node["source_id"] for node in columns))
        self.rules: dict[str, str] = {}
        for node in columns:
            self.rules.setdefault(node["source_id"], node["if_blank"])
        self.codes = {name: number_codes(name, codes.get(name, ())) for name in self.names}
        self.zero = [name for name in self.names if self.rules[name] == "zero"]

    def state(self, name: str, value: Any) -> str:
        """"blank", "code" or "known" for the value of one column."""
        if checker_layer.missing(value):
            return "blank"
        if any(float(value) == code for code in self.codes[name]):
            return "code"
        return "known"

    def value(self, record: Mapping[str, Any]) -> tuple[Any, str]:
        """(value or None, outcome) of one row. The rules, in this order: a
        declared missing code in any column gives a blank; every column
        blank gives a blank; a blank column of the rule blank gives a blank;
        a blank column of the rule zero counts as 0; a step above the Stata
        limit, or a division by 0, gives a blank."""
        states = {name: self.state(name, record[name]) for name in self.names}
        if "code" in states.values():
            return None, MISSING_CODE
        if all(state == "blank" for state in states.values()):
            return None, EVERY_BLANK
        if any(states[name] == "blank" and self.rules[name] == "blank"
               for name in self.names):
            return None, PART_BLANK
        try:
            result = self._evaluate(self.tree, record)
        except _Blank as blank:
            return None, blank.outcome
        return (0.0 if result == 0 else result), VALUE

    def _evaluate(self, node: Mapping[str, Any], record: Mapping[str, Any]) -> float:
        kind = schema_catalog.formula_kind(node)
        if kind == "column":
            value = record[node["source_id"]]
            if checker_layer.missing(value):
                return 0.0           # only a column of the rule zero comes here
            return _checked(float(value))
        if kind == "number":
            return float(node["number"])
        if kind == "floor":
            return _checked(float(math.floor(self._evaluate(node["floor"], record))))
        if kind == "round":
            step = float(node["to"])
            # Stata's round(x, y) is floor(x / y + 0.5) * y. x / y may lie
            # above c(maxdouble) inside round() and still give a value, so
            # only a step that is not finite gives a blank (probe_round.py).
            share = self._evaluate(node["round"], record) / step
            if not math.isfinite(share):
                raise _Blank(TOO_LARGE)
            return _checked(math.floor(share + 0.5) * step)
        terms = [self._evaluate(term, record) for term in node[kind]]
        if kind == "minimum":
            return min(terms)
        if kind == "maximum":
            return max(terms)
        total = terms[0]
        for term in terms[1:]:
            if kind == "add":
                total = _checked(total + term)
            elif kind == "subtract":
                total = _checked(total - term)
            elif kind == "multiply":
                total = _checked(total * term)
            else:
                if term == 0:
                    raise _Blank(ZERO_DIVISOR)
                total = _checked(total / term)
        return total


# Added (2026-11-14, text weight): the reason of a refusal of a text column
# in a formula or as a weight source. The words are fixed. The column name
# before them is a trusted name only when the caller checks it
# (proposal_runtime.construction_reason).
TEXT_REASON = ". It is a text column."


def formula_value(formula: Any, values: Mapping[str, Any],
                  codes: Mapping[str, Sequence[Any]]) -> tuple[Any, str]:
    """(value or None, outcome) of one row of a formula. ``values`` maps
    each formula column to its value in the row, and ``codes`` maps a column
    to its declared missing codes."""
    return Formula(formula, codes).value(values)


def _source_codes(proposal: Mapping[str, Any]) -> dict[str, list[Any]]:
    return {item.get("id"): list(item.get("missing_codes") or [])
            for item in proposal.get("sources") or [] if isinstance(item, Mapping)}


def arithmetic_summary(proposal: Mapping[str, Any], before: Mapping[str, Sequence[Any]],
                       in_scope: Sequence[bool], values: Sequence[Any],
                       cleared_rows: Sequence[tuple[Any, Sequence[int]]]
                       ) -> dict[str, Any] | None:
    """The counts of an arithmetic result for the card, or None for another
    construction.

    Only the rows in the scope count. Each blank outcome of the formula
    (ARITHMETIC_BLANKS) gives its people. ``template_line`` counts the
    people that the fixed template lines cleared (``cleared_rows`` of the
    executor). ``counted_as_zero`` holds one item for each column of the
    rule zero, in formula order: the people with a value after the template
    lines whose column was blank. The counts and the five blank outcomes and
    the template line add up to the Blank row. Counts and column names
    only, never a data value."""
    construction = proposal.get("construction")
    if operation_of(construction) != "arithmetic":
        return None
    try:
        formula = Formula(construction.get("formula"), _source_codes(proposal))
    except OperationError:
        return None
    if any(name not in before for name in formula.names):
        return None
    counts = {name: 0 for name in ARITHMETIC_BLANKS}
    zero = {name: 0 for name in formula.zero}
    for row, inside in enumerate(in_scope):
        if not inside:
            continue
        record = {name: before[name][row] for name in formula.names}
        _value, outcome = formula.value(record)
        if outcome != VALUE:
            counts[outcome] += 1
        elif row < len(values) and values[row] is not None:
            for name in formula.zero:
                zero[name] += int(checker_layer.missing(record[name]))
    return {**counts,
            TEMPLATE_LINE: sum(len(rows) for _rule, rows in cleared_rows),
            COUNTED_AS_ZERO: [{"source_id": name, "rows": zero[name]}
                              for name in formula.zero]}


def _formula_column_check(name: str, values: Sequence[Any],
                          types: Mapping[str, str]) -> None:
    """A formula column is a number column: its trusted kind is numeric, or,
    with no trusted kinds (the checker replay), each value is blank or a
    number."""
    if types:
        number = types.get(name) == "numeric"
        text = types.get(name) == "string"
    else:
        number = all(checker_layer.missing(value)
                     or (isinstance(value, Real) and not isinstance(value, bool))
                     for value in values)
        text = any(isinstance(value, str) for value in values)
    if not number:
        # CHANGED (2026-11-14, text weight): the error keeps its first
        # sentence and adds the reason in fixed words (TEXT_REASON).
        raise OperationError(f"The formula column {name} is not a number column"
                             + (TEXT_REASON if text else ""))


# ---------------------------------------------------------------------------
# one operation over the rows
# ---------------------------------------------------------------------------

def row_function(
    proposal: Mapping[str, Any],
    before: Mapping[str, Sequence[Any]],
    *,
    column_types: Mapping[str, str] | None = None,
    column_formats: Mapping[str, str] | None = None,
    approved_columns: Mapping[str, Sequence[Any]] | None = None,
    household_period: Sequence[Any] | None = None,
) -> Callable[[int], tuple[Any, bool]]:
    """Check the inputs of one operation and return its function of a row.

    The function gives (value, counted) for one row. ``column_types`` gives
    the trusted kind of a source column (string or numeric); without it,
    the kind of each value decides. ``column_formats`` gives the trusted
    display format of each column. A derived operation reads its detailed
    variable from ``approved_columns`` only. OperationError names the
    problem with names only.

    CHANGED (2026-11-04, rotation panel): ``household_period`` holds the
    trusted time parts (column, width) of a rotation panel. household_count
    then counts the people with the same hhid in each period
    (household_period_key)."""
    construction = proposal.get("construction")
    name = operation_of(construction)
    variable = proposal.get("variable")
    operation = schema_catalog.OPERATIONS.get(name)
    if operation is None \
            or not schema_catalog.operation_supports(name, variable, directed=True) \
            or construction.get("strategy") != operation.strategy:
        raise OperationError(f"The operation of the {variable} proposal is not "
                             "registered for it")
    sources = {item.get("id"): item for item in proposal.get("sources") or []
               if isinstance(item, Mapping)}
    types = dict(column_types or {})

    def column(source: str) -> Sequence[Any]:
        if source not in before:
            raise OperationError(f"The source column {source} is unavailable")
        return before[source]

    def codes(source: str) -> list[Any]:
        return list((sources.get(source) or {}).get("missing_codes") or [])

    if name in DATE_OPERATIONS:
        source = construction["source_id"]
        values = column(source)
        if types and types.get(source) != "numeric":
            raise OperationError(not_a_date(source))
        kind = date_kind((column_formats or {}).get(source))
        if kind is None:
            raise OperationError(not_a_date(source))
        missing = codes(source)
        return lambda row: date_part(name, values[row], kind, missing)
    # CHANGED (2026-10-01, B3, R1): pad_full uses the same branch as
    # pad_two_digit, with its own Python form.
    if name in PAD_OPERATIONS:
        source = construction["source_id"]
        values = column(source)
        if types and types.get(source) not in ("string", "numeric"):
            raise OperationError(f"The source column {source} has no trusted kind")
        width = int(construction["width"])
        missing = codes(source)
        rule = PAD_OPERATIONS[name]
        return lambda row: rule(values[row], width, missing)
    if name == "concatenate_padded":
        parts = list(construction["parts"])
        names = [part["source_id"] for part in parts]
        widths = [int(part["width"]) for part in parts]
        columns = [column(source) for source in names]
        if any(codes(source) for source in names):
            raise OperationError("A key column of the join has declared missing codes")
        separator = construction.get("separator", "-")

        def joined(row: int) -> tuple[Any, bool]:
            texts = [key_part_text(values[row], source)
                     for values, source in zip(columns, names)]
            return concatenate_padded(texts, widths, names, separator), False

        return joined
    if name == "join_text":
        # Added (2026-11-14, flag and do not block): the text join.
        names = [part["source_id"] for part in construction["parts"]]
        columns = [column(source) for source in names]
        if any(codes(source) for source in names):
            raise OperationError("A column of the text join has declared missing codes")
        separator = _join_separator(construction)

        def joined_text(row: int) -> tuple[Any, bool]:
            texts = [key_part_text(values[row], source, "source column")
                     for values, source in zip(columns, names)]
            return join_text(texts, separator), False

        return joined_text
    if name == "divide_by_periods":
        # CHANGED (2026-10-01, B4b item 16): the weight rule.
        source = construction["source_id"]
        period = construction["period_id"]
        values = column(source)
        periods = column(period)
        if types:
            numeric = types.get(source) == "numeric"
            text = types.get(source) == "string"
        else:
            numeric = not any(isinstance(value, str) and not checker_layer.missing(value)
                              for value in values)
            text = not numeric
        if not numeric:
            # CHANGED (2026-11-14, text weight): and the reason (TEXT_REASON).
            raise OperationError(f"The weight source {source} is not numeric"
                                 + (TEXT_REASON if text else ""))
        k = period_count(periods)
        if not k:
            raise OperationError(f"The period column {period} has no value")
        missing = codes(source)
        return lambda row: divide_by_periods(values[row], k, missing)
    if name == "band_midpoint":
        # CHANGED (2026-10-01, B4b item 17): wage_no_compen from bands.
        source = construction["source_id"]
        values = column(source)
        bands = list(construction["bands"])
        found = schema_catalog.band_problem(bands)
        if found is not None:
            raise OperationError(_BAND_ERRORS[found[0]].format(source=source))
        # CHANGED (2026-11-12, section 10): wage_no_compen_2 reads the
        # approved empstat_2, the status of the second job.
        inputs = schema_catalog.operation_inputs(name, variable)
        approved = approved_columns or {}
        if any(item not in approved for item in inputs):
            raise OperationError(f"The approved {inputs[0]} column is unavailable")
        empstat = approved[inputs[0]]
        missing = codes(source)
        return lambda row: band_value(values[row], bands, empstat[row], missing)
    if name == "crosswalk":
        # CHANGED (2026-10-04, build D2b): the crosswalk step. Owner,
        # 2026-10-04: "1 2 6 7 ... I think pretty much they are all
        # important".
        source = construction["source_id"]
        values = column(source)
        if types and types.get(source) not in ("string", "numeric"):
            raise OperationError(f"The source column {source} has no trusted kind")
        links = crosswalk_links(construction, variable)
        missing = codes(source)
        return lambda row: crosswalk_value(values[row], links, missing)
    if name == "household_count":
        # CHANGED (2026-10-04, build D2a): hsize from the approved hhid.
        key = construction["key_variable"]
        if key != schema_catalog.CODE_COUNTED.get(variable):
            raise OperationError(f"The key of {variable} is not known")
        approved = approved_columns or {}
        if key not in approved:
            raise OperationError(f"The approved {key} column is unavailable")
        # CHANGED (2026-11-04, rotation panel): in a rotation panel the
        # household is the hhid of one period.
        parts = period_parts(household_period)
        keys = household_period_key(approved[key], before, parts) if parts \
            else approved[key]
        sizes = household_sizes(keys)
        return lambda row: (sizes[row], False)
    if name == "data_minimum":
        # CHANGED (2026-10-05, the minimum ages from the data): every row
        # gets the youngest approved age with an answer in the column of the
        # question. Owner, 2026-10-05: "Use the data minimum".
        source = construction["source_id"]
        age = construction.get("age_variable")
        if age != schema_catalog.DATA_MINIMUM_AGE:
            raise OperationError(f"The age of {variable} is not known")
        approved = approved_columns or {}
        if age not in approved:
            raise OperationError(f"The approved {age} column is unavailable")
        youngest = youngest_answer_age(column(source), approved[age], codes(source))
        if youngest is None:
            raise OperationError(f"Nobody has an answer to {source}")
        return lambda row: (youngest, False)
    if name == "arithmetic":
        # CHANGED (2026-10-08, the arithmetic operation): the formula of
        # number columns. Owner, 2026-10-08: "we need to be able to combine
        # months and years ... Then we need to be able to convert this". A
        # row is never counted, so unmapped_rows stays 0 and the card never
        # says "Observed source code was not mapped".
        formula_tree = construction.get("formula")
        problem = schema_catalog.formula_problem(formula_tree, sources)
        if problem is not None:
            raise OperationError(problem[0])
        names = list(dict.fromkeys(node["source_id"]
                                   for node in formula_columns(formula_tree)))
        columns = {source: column(source) for source in names}
        for source in names:
            _formula_column_check(source, columns[source], types)
        formula = Formula(formula_tree, {source: codes(source) for source in names})
        return lambda row: (formula.value({source: columns[source][row]
                                           for source in names})[0], False)
    detail = construction["detail_variable"]
    if detail != schema_catalog.CODE_INPUTS.get(variable):
        raise OperationError(f"The detailed variable of {variable} is not known")
    approved = approved_columns or {}
    if detail not in approved:
        raise OperationError(f"The approved {detail} column is unavailable")
    details = approved[detail]
    version = construction["version"]
    rule = isic_broad_group if name == "isic_broad_group" else isco_major_group
    return lambda row: rule(details[row], version)


def pad_direction(proposal: Mapping[str, Any], before: Mapping[str, Sequence[Any]],
                  rows: Sequence[bool]) -> dict[str, Any] | None:
    """The codes whose division depends on the pad direction, for a
    pad_two_digit proposal whose width no evidence decides.

    Added (2026-10-01, B2 new constructions). Spec S7: "When no evidence
    decides, the card flags the codes of the pad-direction warning." Only
    the in-scope rows count. The result holds every code with its count,
    and the totals.

    CHANGED (2026-11-14, card text is never cut). Owner, 2026-11-14: "Card
    text should flow to no limit." The result holds every code. It held
    20 codes."""
    construction = proposal.get("construction")
    if operation_of(construction) != "pad_two_digit" \
            or construction.get("width_basis") != "undecided":
        return None
    source = construction.get("source_id")
    values = before.get(source) if isinstance(source, str) else None
    if values is None:
        return None
    counts: dict[str, int] = {}
    for row, value in enumerate(values):
        if row >= len(rows) or not rows[row] or checker_layer.missing(value):
            continue
        text = code_text(value)
        if text is None or not _DIGITS.fullmatch(text):
            continue
        counts[text] = counts.get(text, 0) + 1
    shifted = classifications.pad_direction_shift(counts, int(construction["width"]))
    if not shifted:
        return None
    ordered = sorted(shifted, key=lambda code: (-shifted[code], code))
    return {"distinct_codes": len(shifted), "cases": sum(shifted.values()),
            "codes": [{"code": code, "cases": shifted[code]}
                      for code in ordered]}


# ---------------------------------------------------------------------------
# the Stata forms
# ---------------------------------------------------------------------------

# One inlist() takes 9 strings in Stata (template_adapter._INLIST_STRINGS).
_INLIST_STRINGS = 9


def _local(compiler: Any, purpose: str) -> str:
    compiler.serial += 1
    return f"gld_{purpose}{compiler.serial}"


def _chunks(items: Sequence[str], size: int = _INLIST_STRINGS) -> list[list[str]]:
    return [list(items[index:index + size]) for index in range(0, len(items), size)]


def _quoted(texts: Sequence[str]) -> str:
    return ", ".join(f'"{text}"' for text in texts)


def _date_lines(compiler: Any, name: str, source: str, target: str,
                guard: str) -> list[str]:
    known = compiler.known(source)
    part = "year" if name == "date_year" else "month"
    fmt = _local(compiler, "fmt")
    return [
        f"confirm numeric variable {source}",
        f"local {fmt} : format {source}",
        f'if regexm("`{fmt}\'", "^%-?td") {{',
        f"    replace {target} = {part}({source}) if ({guard}) & {known} "
        f"& {source} == floor({source}) & inrange({source}, {STATA_DAY_MIN}, "
        f"{STATA_DAY_MAX})",
        "}",
        f'else if regexm("`{fmt}\'", "^%-?tc") {{',
        f"    replace {target} = {part}(dofc({source})) if ({guard}) & {known} "
        f"& inrange(dofc({source}), {STATA_DAY_MIN}, {STATA_DAY_MAX})",
        "}",
        "else {",
        f'    display as error "{source} is not a Stata date column"',
        "    exit 459",
        "}",
    ]


def _pad_lines(compiler: Any, source: str, width: int, target: str,
               guard: str, *, keep_all: bool = False) -> list[str]:
    """The Stata lines of pad_two_digit, or of pad_full with ``keep_all``.

    CHANGED (2026-10-01, B3, R1): with ``keep_all`` the last line keeps
    every digit of the padded code in place of the first two digits and
    "00"."""
    known = compiler.known(source)
    local = _local(compiler, "code")
    code = f"`{local}'"
    zeros = "0" * width
    return [
        f"tempvar {local}",
        f"capture confirm string variable {source}",
        "if _rc == 0 {",
        f"    generate strL {code} = strtrim({source}) if {known}",
        "}",
        "else {",
        f'    generate strL {code} = strtrim(strofreal({source}, "%24.17g")) if {known}',
        "}",
        f'replace {code} = "" if !regexm({code}, "^[0-9]+$") | strlen({code}) > {width}',
        f'replace {code} = substr("{zeros}", 1, {width} - strlen({code})) + {code} '
        f'if {code} != ""',
        (f'replace {target} = {code} if ({guard}) & {code} != ""' if keep_all else
         f'replace {target} = substr({code}, 1, 2) + "00" if ({guard}) & {code} != ""'),
    ]


def _join_lines(compiler: Any, parts: Sequence[Mapping[str, Any]], separator: str,
                target: str, guard: str) -> list[str]:
    lines: list[str] = []
    names: list[str] = []
    zeros = "0" * MAX_KEY_WIDTH
    for part in parts:
        source = part["source_id"]
        width = int(part["width"])
        if not 1 <= width <= MAX_KEY_WIDTH:
            raise OperationError("A key part width must be from 1 to 32")
        if (compiler.sources.get(source) or {}).get("missing_codes"):
            raise OperationError("A key column of the join has declared missing codes")
        local = _local(compiler, "part")
        name = f"`{local}'"
        names.append(name)
        lines += [
            f"tempvar {local}",
            f"capture confirm string variable {source}",
            "if _rc == 0 {",
            f"    generate strL {name} = {source}",
            "}",
            "else {",
            f"    assert {source} == floor({source}) & abs({source}) < 2^53 "
            f"if !missing({source})",
            f'    generate strL {name} = strtrim(strofreal({source}, "%24.17g")) '
            f"if !missing({source})",
            "}",
            f"assert ustrlen({name}) <= {width}",
            f'replace {name} = substr("{zeros}", 1, {width} - ustrlen({name})) '
            f'+ {name} if {name} != ""',
        ]
    glue = f' + "{separator}" + '
    present = " & ".join(f'{name} != ""' for name in names)
    lines.append(f"replace {target} = {glue.join(names)} if ({guard}) & {present}")
    return lines


def _join_text_lines(compiler: Any, parts: Sequence[Mapping[str, Any]], separator: str,
                     target: str, guard: str) -> list[str]:
    """The Stata form of join_text. Added (2026-11-14, flag and do not
    block). Each part is the text of its column, as _join_lines reads it,
    with no width and no padding. A blank part leaves the target blank."""
    lines: list[str] = []
    names: list[str] = []
    for part in parts:
        source = part["source_id"]
        if (compiler.sources.get(source) or {}).get("missing_codes"):
            raise OperationError("A column of the text join has declared missing codes")
        local = _local(compiler, "part")
        name = f"`{local}'"
        names.append(name)
        lines += [
            f"tempvar {local}",
            f"capture confirm string variable {source}",
            "if _rc == 0 {",
            f"    generate strL {name} = {source}",
            "}",
            "else {",
            f"    assert {source} == floor({source}) & abs({source}) < 2^53 "
            f"if !missing({source})",
            f'    generate strL {name} = strtrim(strofreal({source}, "%24.17g")) '
            f"if !missing({source})",
            "}",
        ]
    glue = f' + "{separator}" + '
    present = " & ".join(f'{name} != ""' for name in names)
    lines.append(f"replace {target} = {glue.join(names)} if ({guard}) & {present}")
    return lines


def _isic_lines(detail: str, version: str, target: str, guard: str) -> list[str]:
    four = f'regexm({detail}, "^[0-9][0-9][0-9][0-9]$")'
    lines = [f"confirm string variable {detail}"]
    if version == "isic_2":
        return lines + [
            f'replace {target} = real(substr({detail}, 1, 1)) if ({guard}) '
            f'& regexm({detail}, "^[1-8][0-9][0-9][0-9]$")',
            f'replace {target} = 9 if ({guard}) & regexm({detail}, "^91[0-9][0-9]$")',
            f'replace {target} = 10 if ({guard}) & regexm({detail}, "^9[2-6][0-9][0-9]$")',
            f'replace {target} = 10 if ({guard}) & regexm({detail}, "^00[0-9][0-9]$")',
        ]
    groups = INDUSTRYCAT10[version]
    for group in sorted(set(groups.values())):
        letters = [letter for letter, value in groups.items() if value == group]
        divisions = [f"{division:02d}" for letter in letters
                     for division in range(ISIC_SECTIONS[version][letter][0],
                                           ISIC_SECTIONS[version][letter][1] + 1)]
        for chunk in _chunks(divisions):
            lines.append(f"replace {target} = {group} if ({guard}) & {four} "
                         f"& inlist(substr({detail}, 1, 2), {_quoted(chunk)})")
        for chunk in _chunks(letters):
            lines.append(f"replace {target} = {group} if ({guard}) "
                         f"& inlist({detail}, {_quoted(chunk)})")
    return lines


def _isco_lines(detail: str, target: str, guard: str) -> list[str]:
    return [
        f"confirm string variable {detail}",
        f"replace {target} = real(substr({detail}, 1, 1)) if ({guard}) "
        f'& regexm({detail}, "^[1-9][0-9][0-9][0-9]$")',
        f'replace {target} = 10 if ({guard}) & regexm({detail}, "^0[0-9][0-9][0-9]$")',
    ]


def _period_lines(compiler: Any, source: str, period: str, target: str,
                  guard: str) -> list[str]:
    """The Stata lines of divide_by_periods.

    Added (2026-10-01, B4b item 16). k counts the distinct nonblank values
    of the period column over all rows. A text of spaces is blank, as in
    Python (CHECKER K3: without the strtrim test Stata counted it as a
    period). No period value stops the do-file with exit 459, as Python
    raises OperationError."""
    nonblank = _local(compiler, "nb")
    tag = _local(compiler, "tag")
    k = _local(compiler, "k")
    known = compiler.known(source)
    return [
        f"tempvar {nonblank} {tag}",
        f"capture confirm string variable {period}",
        "if _rc == 0 {",
        f'    generate byte `{nonblank}\' = strtrim({period}) != ""',
        "}",
        "else {",
        f"    generate byte `{nonblank}\' = !missing({period})",
        "}",
        f"egen byte `{tag}\' = tag({period}) if `{nonblank}\'",
        f"quietly count if `{tag}\' == 1",
        "if r(N) == 0 {",
        f'    display as error "The period column {period} has no value"',
        "    exit 459",
        "}",
        f"local {k} = r(N)",
        f"replace {target} = {source} / `{k}\' if ({guard}) & {known}",
    ]


def _band_lines(compiler: Any, source: str, bands: Sequence[Mapping[str, Any]],
                target: str, guard: str) -> list[str]:
    """The Stata lines of band_midpoint.

    Added (2026-10-01, B4b item 17). One replace for each band, with the
    known test of the source, so a declared missing code stays missing as in
    Python (CHECKER K3). Then a non-paid worker gets 0. The GLD column
    empstat exists, because the template block of empstat comes before the
    block of wage_no_compen."""
    found = schema_catalog.band_problem(list(bands))
    if found is not None:
        raise OperationError(_BAND_ERRORS[found[0]].format(source=source))
    known = compiler.known(source)
    lines: list[str] = []
    for band in bands:
        codes = list(band["source_codes"])
        for code in codes:
            compiler.validate_literal(source, code)
        test = compiler.test({"source_id": source}, "in", codes)
        lines.append(f"replace {target} = {repr(band_number(band))} if ({guard}) "
                     f"& {known} & ({test}) == 1")
    lines.append(f"replace {target} = 0 if ({guard}) & empstat == {NON_PAID}")
    return lines


def _stata_number(value: Any) -> str:
    """A number of a formula in the do-file: the repr of its float, written
    by code. A whole number up to 1e15 is exact."""
    return repr(float(value))


def _stata_formula(node: Mapping[str, Any]) -> str:
    """The Stata expression of one formula node.

    Added (2026-10-08, the arithmetic operation). A column of the rule zero
    is cond(!missing(c), c, 0); a column of the rule blank is c, and the
    guard of the line tests it. min() and max() skip a missing argument in
    Stata, so each term gets the test ">= ." (Stata refuses missing() in
    missing()), and a blank term gives a blank, as in Python."""
    kind = schema_catalog.formula_kind(node)
    if kind == "column":
        column = node["source_id"]
        if node["if_blank"] == "zero":
            return f"cond(!missing({column}), {column}, 0)"
        return column
    if kind == "number":
        return _stata_number(node["number"])
    if kind == "floor":
        return f"floor({_stata_formula(node['floor'])})"
    if kind == "round":
        return f"round({_stata_formula(node['round'])}, {_stata_number(node['to'])})"
    if kind is None:
        raise OperationError("A formula node is not one of the ten forms")
    parts = [_stata_formula(term) for term in node[kind]]
    if kind in ("minimum", "maximum"):
        blank = " | ".join(f"(({part}) >= .)" for part in parts)
        call = "min" if kind == "minimum" else "max"
        return f"cond({blank}, ., {call}({', '.join(parts)}))"
    return "(" + f" {_SYMBOLS[kind]} ".join(parts) + ")"


def _arithmetic_lines(compiler: Any, formula: Any, target: str,
                      guard: str) -> list[str]:
    """The Stata line of arithmetic: one replace with the formula and its
    guard.

    Added (2026-10-08, the arithmetic operation). The guard holds the scope,
    then (c != k) for each declared missing code k of each column, then
    !missing(c) for each column of the rule blank, then at least one column
    that is not missing. (. != 99) is 1 in Stata, so the blank rule decides
    a blank. Each column name and its kind go through the compiler, and each
    code through validate_literal, as in Python (number_codes). The unit
    text never reaches the do-file."""
    problem = schema_catalog.formula_problem(formula, compiler.sources)
    if problem is not None:
        raise OperationError(problem[0])
    columns = formula_columns(formula)
    names = list(dict.fromkeys(node["source_id"] for node in columns))
    rules: dict[str, str] = {}
    for node in columns:
        rules.setdefault(node["source_id"], node["if_blank"])
    for name in names:
        kind = compiler.source_kind(name)
        if kind != "numeric":
            # CHANGED (2026-11-14, text weight): and the reason (TEXT_REASON).
            raise OperationError(f"The formula column {name} is not a number column"
                                 + (TEXT_REASON if kind == "string" else ""))
    terms = [f"({guard})"]
    for name in names:
        for code in (compiler.sources.get(name) or {}).get("missing_codes") or []:
            if code is None:
                continue
            compiler.validate_literal(name, code)
            terms.append(f"({name} != {number_codes(name, [code])[0]!r})")
    terms += [f"!missing({name})" for name in names if rules[name] == "blank"]
    terms.append("(" + " | ".join(f"!missing({name})" for name in names) + ")")
    return [f"replace {target} = {_stata_formula(formula)} if " + " & ".join(terms)]


def _crosswalk_lines(compiler: Any, source: str, links: Mapping[str, Sequence[str]],
                     target: str, guard: str) -> list[str]:
    """The Stata lines of crosswalk: a recode list of the table.

    Added (2026-10-04, build D2b). The code rule is the rule of
    crosswalk_code: a text is trimmed and loses its first dot, a number
    keeps its digits (so 1.5 fails the digit test), and a code of 1 to 4
    digits is padded on the left to 4. Then one line for each target code,
    with its source codes in inlist chunks of 9 texts. Only the codes with
    one target are listed, so a split code and a code that is not in the
    table stay missing, as in Python. The do-file needs no table file."""
    known = compiler.known(source)
    local = _local(compiler, "code")
    code = f"`{local}'"
    width = CROSSWALK_WIDTH
    lines = [
        f"tempvar {local}",
        f"capture confirm string variable {source}",
        "if _rc == 0 {",
        f"    generate strL {code} = strtrim({source}) if {known}",
        f'    replace {code} = subinstr({code}, ".", "", 1)',
        "}",
        "else {",
        f'    generate strL {code} = strtrim(strofreal({source}, "%24.17g")) if {known}',
        "}",
        f'replace {code} = "" if !regexm({code}, "^[0-9]+$") | strlen({code}) > {width}',
        f'replace {code} = substr("{"0" * width}", 1, {width} - strlen({code})) + {code} '
        f'if {code} != ""',
    ]
    by_target: dict[str, list[str]] = {}
    for source_code, targets in links.items():
        if len(targets) == 1:
            by_target.setdefault(targets[0], []).append(source_code)
    for target_code in sorted(by_target):
        for chunk in _chunks(sorted(by_target[target_code])):
            lines.append(f'replace {target} = "{target_code}" if ({guard}) '
                         f"& inlist({code}, {_quoted(chunk)})")
    return lines


def period_key_lines(compiler: Any, parts: Sequence[Sequence[Any]], key: str,
                     hhid: str = "hhid", *, local: bool = True) -> list[str]:
    """The Stata lines that make the household of one period in ``key``:
    hhid, then each time part padded on the left with 0 to its width,
    joined with "-" (Added 2026-11-04, rotation panel).

    It is the Stata form of household_period_key. Each part takes the lines
    of _join_lines, so a number gives its whole digits and a text stays as
    stored. A blank hhid or a blank time part gives a blank key. With
    ``local`` the names are temporary names of the compiled form; else
    ``key`` and the part names are helper names of the readable form.

    CHANGED (2026-11-04, check round 1 of the build): each part is read by
    its raw name. An earlier block of the same GLD name (year, int_month,
    wave, panel or visit_no, for example) can replace that column. The
    export then restores the raw column around the block, as it does for a
    raw source of the block. Before, the lines read <name>_src for a
    code-built constant, a name that exists only when code built that
    constant. CHANGED (2026-11-14, plain do-file): export_do._raw_sources
    is gone. The export renames each raw column with a GLD name after the
    assembly (export_do.raw_renames), and the block reads the new name."""
    lines: list[str] = []
    names: list[str] = []
    zeros = "0" * MAX_KEY_WIDTH
    for index, (column, width) in enumerate(period_parts(parts), start=1):
        source = column
        if local:
            part = _local(compiler, "hhpart")
            name = f"`{part}'"
            lines.append(f"tempvar {part}")
        else:
            name = f"{key}_part{index}"
        names.append(name)
        lines += [
            f"capture confirm string variable {source}",
            "if _rc == 0 {",
            f"    generate strL {name} = {source}",
            "}",
            "else {",
            f'    generate strL {name} = strtrim(strofreal({source}, "%24.17g")) '
            f"if !missing({source})",
            "}",
            f'replace {name} = substr("{zeros}", 1, {width} - ustrlen({name})) '
            f'+ {name} if {name} != "" & ustrlen({name}) < {width}',
        ]
    present = " & ".join([f'{hhid} != ""', *(f'{name} != ""' for name in names)])
    glue = ' + "-" + '.join([hhid, *names])
    target = f"`{key}'" if local else key
    if local:
        lines.append(f"tempvar {key}")
    lines.append(f"generate strL {target} = {glue} if {present}")
    return lines


def _count_lines(compiler: Any, key: str, target: str, guard: str) -> list[str]:
    """The Stata lines of household_count.

    Added (2026-10-04, build D2a). ``bysort`` counts the rows of each key,
    and the sort on the row number gives back the order of the data, so the
    next blocks see the rows as before. A row with a missing key gets no
    count, as in Python (household_sizes). The GLD column hhid exists,
    because the hhid block comes before the hsize block in the template.

    CHANGED (2026-11-04, rotation panel): in a rotation panel the key is the
    household of one period (period_key_lines), from the trusted time parts
    of the compiler (``household_period``)."""
    parts = period_parts(getattr(compiler, "household_period", ()))
    prefix: list[str] = []
    if parts:
        name = _local(compiler, "hhperiod")
        prefix = period_key_lines(compiler, parts, name, key)
        key = f"`{name}'"
    row = _local(compiler, "row")
    size = _local(compiler, "size")
    return [
        *prefix,
        f"tempvar {row} {size}",
        f"generate long `{row}' = _n",
        f"bysort {key}: generate double `{size}' = _N if !missing({key})",
        f"sort `{row}'",
        f"replace {target} = `{size}' if ({guard}) & !missing({key})",
    ]


def _minimum_lines(compiler: Any, source: str, age: str, target: str,
                   guard: str) -> list[str]:
    """The Stata lines of data_minimum.

    Added (2026-10-05, the minimum ages from the data). An answer is a
    known value (not missing and not a declared missing code), and a text
    answer needs a character that is not a space, as in Python (answered).
    The youngest approved age of the people with an answer goes to every row
    in scope. Nobody with an answer stops the do-file with exit 459, as
    Python raises OperationError. The GLD column age exists, because the age
    block comes before the blocks of minlaborage and ed_mod_age."""
    known = compiler.known(source)
    answer = _local(compiler, "answer")
    return [
        f"tempvar {answer}",
        f"capture confirm string variable {source}",
        "if _rc == 0 {",
        f'    generate byte `{answer}\' = {known} & strtrim({source}) != ""',
        "}",
        "else {",
        f"    generate byte `{answer}' = {known}",
        "}",
        f"quietly summarize {age} if `{answer}' == 1 & !missing({age})",
        "if r(N) == 0 {",
        f'    display as error "Nobody has an answer to {source}"',
        "    exit 459",
        "}",
        f"replace {target} = r(min) if ({guard})",
    ]


def stata_lines(compiler: Any, construction: Mapping[str, Any], target: str,
                guard: str) -> list[str]:
    """The Stata lines of one operation, for template_adapter._Compiler.

    ``target`` is the temporary result variable and ``guard`` the scope
    test. The compiler gives the declared missing codes (known), the source
    kinds and the serial of the temporary names. A derived operation reads
    the GLD column of its detailed variable by name: in the template the
    detailed block comes first, so the column exists."""
    name = operation_of(construction)
    if name in DATE_OPERATIONS:
        source = construction["source_id"]
        if compiler.source_kind(source) != "numeric":
            raise OperationError(not_a_date(source))
        return _date_lines(compiler, name, source, target, guard)
    if name in PAD_OPERATIONS:
        source = construction["source_id"]
        compiler.source_kind(source)
        return _pad_lines(compiler, source, int(construction["width"]), target, guard,
                          keep_all=name == "pad_full")
    if name == "concatenate_padded":
        return _join_lines(compiler, construction["parts"],
                           construction.get("separator", "-"), target, guard)
    if name == "join_text":
        # Added (2026-11-14, flag and do not block).
        return _join_text_lines(compiler, construction["parts"],
                                _join_separator(construction), target, guard)
    if name == "divide_by_periods":
        # CHANGED (2026-10-01, B4b item 16).
        source = construction["source_id"]
        kind = compiler.source_kind(source)
        if kind != "numeric":
            # CHANGED (2026-11-14, text weight): and the reason (TEXT_REASON).
            raise OperationError(f"The weight source {source} is not numeric"
                                 + (TEXT_REASON if kind == "string" else ""))
        return _period_lines(compiler, source, construction["period_id"], target, guard)
    if name == "band_midpoint":
        # CHANGED (2026-10-01, B4b item 17).
        source = construction["source_id"]
        compiler.source_kind(source)
        return _band_lines(compiler, source, construction["bands"], target, guard)
    if name == "crosswalk":
        # CHANGED (2026-10-04, build D2b): the crosswalk step.
        source = construction["source_id"]
        compiler.source_kind(source)
        links = crosswalk_links(construction, compiler.variable)
        return _crosswalk_lines(compiler, source, links, target, guard)
    if name == "household_count":
        # CHANGED (2026-10-04, build D2a): hsize from the approved hhid.
        key = construction["key_variable"]
        if key not in schema_catalog.CODE_COUNTED.values():
            raise OperationError("The key of the count is not known")
        return _count_lines(compiler, key, target, guard)
    if name == "data_minimum":
        # CHANGED (2026-10-05, the minimum ages from the data).
        source = construction["source_id"]
        compiler.source_kind(source)
        age = construction.get("age_variable")
        if age != schema_catalog.DATA_MINIMUM_AGE:
            raise OperationError("The age of the minimum is not known")
        return _minimum_lines(compiler, source, age, target, guard)
    if name == "arithmetic":
        # CHANGED (2026-10-08, the arithmetic operation).
        return _arithmetic_lines(compiler, construction.get("formula"), target, guard)
    if name == "isic_broad_group":
        version = construction["version"]
        if version not in schema_catalog.ISIC_VERSIONS:
            raise OperationError("The ISIC version is not known")
        return _isic_lines(construction["detail_variable"], version, target, guard)
    if name == "isco_major_group":
        if construction["version"] not in schema_catalog.ISCO_DERIVED_VERSIONS:
            raise OperationError("The first-digit rule holds for ISCO-88 and ISCO-08 only")
        return _isco_lines(construction["detail_variable"], target, guard)
    raise OperationError("The operation is not in the closed set")


# ---------------------------------------------------------------------------
# the automatic variables (S4)
# ---------------------------------------------------------------------------
#
# Spec S4: "Code computes educat4 and educat5 from the approved educat7,
# industrycat4 from the approved industrycat10, and occup_skill from the
# approved occup, with the recodes of the official template". The executed
# values come from the parsed pinned formula, and the expected values from
# the hand maps below, so the mapping check compares two independent forms
# (decision B2-D13).

AUTOMATIC_PARENT = {
    "educat5": "educat7",
    "educat4": "educat7",
    "industrycat4": "industrycat10",
    "occup_skill": "occup",
    # CHANGED (2026-11-12, section 10): the automatic variables of the
    # second job.
    "industrycat4_2": "industrycat10_2",
    "occup_skill_2": "occup_2",
}
# The hand maps of templates/GLD_Harmonization_Template.do: educat5 at line
# 570, educat4 at 579, industrycat4 at 796 and occup_skill at 837. "keep":
# Stata's recode keeps an unlisted value. "missing": the block starts from
# a missing value, so an unlisted parent value gives missing.
AUTOMATIC_EXPECTED = {
    "educat5": ({1: 1, 2: 2, 3: 3, 4: 3, 5: 4, 6: 5, 7: 5}, "keep"),
    "educat4": ({1: 1, 2: 2, 3: 2, 4: 2, 5: 3, 6: 4, 7: 4}, "keep"),
    "industrycat4": ({1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3, 8: 3, 9: 3, 10: 4},
                     "keep"),
    "occup_skill": ({1: 3, 2: 3, 3: 3, 4: 2, 5: 2, 6: 2, 7: 2, 8: 2, 9: 1},
                    "missing"),
}
# CHANGED (2026-11-12, section 10): the second-job blocks have the same
# recodes (industrycat4_2 at line 987, occup_skill_2 at 1014).
AUTOMATIC_EXPECTED["industrycat4_2"] = AUTOMATIC_EXPECTED["industrycat4"]
AUTOMATIC_EXPECTED["occup_skill_2"] = AUTOMATIC_EXPECTED["occup_skill"]

_NUMBER = r"-?\d+(?:\.\d+)?"
_AUTO_COPY = re.compile(
    r"gen(?:erate)?\s+(?:(?:byte|int|long|float|double)\s+)?"
    r"(?P<target>[A-Za-z_]\w*)\s*=\s*(?P<parent>[A-Za-z_]\w*)")
_AUTO_BLANK = re.compile(
    r"gen(?:erate)?\s+(?:(?:byte|int|long|float|double)\s+)?"
    r"(?P<target>[A-Za-z_]\w*)\s*=\s*\.")
_AUTO_RECODE = re.compile(r"recode\s+(?P<target>[A-Za-z_]\w*)\s+(?P<rules>(?:\([^()]*\)\s*)+)")
_AUTO_RULE = re.compile(r"\(\s*(?P<codes>(?:" + _NUMBER + r"\s+)*" + _NUMBER
                        + r")\s*=\s*(?P<value>" + _NUMBER + r")\s*\)")
_AUTO_RANGE = re.compile(
    r"replace\s+(?P<target>[A-Za-z_]\w*)\s*=\s*(?P<value>" + _NUMBER + r")\s+if\s+"
    r"inrange\(\s*(?P<parent>[A-Za-z_]\w*)\s*,\s*(?P<low>" + _NUMBER + r")\s*,\s*"
    r"(?P<high>" + _NUMBER + r")\s*\)")
_AUTO_EQUAL = re.compile(
    r"replace\s+(?P<target>[A-Za-z_]\w*)\s*=\s*(?P<value>" + _NUMBER + r")\s+if\s+"
    r"(?P<parent>[A-Za-z_]\w*)\s*==\s*(?P<code>" + _NUMBER + r")")
_LABEL_LINE = re.compile(r"\s*la(?:bel)?\s+de(?:fine)?\s+\w+\s+(?P<pairs>.*)")
_LABEL_PAIR = re.compile(r'(?P<code>-?\d+)\s+"(?P<label>[^"]*)"')


def _number(text: str) -> int | float:
    value = float(text)
    return int(value) if value.is_integer() else value


def _plain(number: float) -> int | float:
    return int(number) if number.is_integer() else number


def _number_of(value: Any) -> float | None:
    """A parent value as a number, or None when it is missing."""
    if checker_layer.missing(value) or isinstance(value, bool) \
            or not isinstance(value, Real) or not math.isfinite(value):
        return None
    return float(value)


def parse_formula(variable: str, formula: str) -> list[tuple]:
    """The steps of one pinned automatic formula, as data.

    The parser accepts only `gen[erate] [type] X = P`, `gen X = .`,
    `recode X (a b = c) ...` and `replace X = n if inrange(P, a, b)` or
    `if P == n`. Any other line raises OperationError, so Python never
    differs from the template in silence."""
    parent = AUTOMATIC_PARENT.get(variable)
    if parent is None:
        raise OperationError(f"{variable} is not an automatic variable")
    steps: list[tuple] = []
    for raw in str(formula).splitlines():
        line = raw.strip()
        if not line:
            continue
        if (found := _AUTO_COPY.fullmatch(line)) is not None:
            if found["target"] != variable or found["parent"] != parent or steps:
                raise OperationError(f"The {variable} formula has a line that the "
                                     "run cannot apply")
            steps.append(("copy",))
        elif (found := _AUTO_BLANK.fullmatch(line)) is not None:
            if found["target"] != variable or steps:
                raise OperationError(f"The {variable} formula has a line that the "
                                     "run cannot apply")
            steps.append(("blank",))
        elif (found := _AUTO_RECODE.fullmatch(line)) is not None:
            if found["target"] != variable or not steps:
                raise OperationError(f"The {variable} formula has a line that the "
                                     "run cannot apply")
            rules = {}
            text = found["rules"]
            matched = list(_AUTO_RULE.finditer(text))
            if "".join(item.group(0) for item in matched).replace(" ", "") \
                    != text.replace(" ", ""):
                raise OperationError(f"The {variable} recode has a rule that the "
                                     "run cannot apply")
            for item in matched:
                for code in item["codes"].split():
                    if float(code) in rules:
                        raise OperationError(f"The {variable} recode lists a code twice")
                    rules[float(code)] = _number(item["value"])
            steps.append(("recode", rules))
        elif (found := _AUTO_RANGE.fullmatch(line)) is not None:
            if found["target"] != variable or found["parent"] != parent or not steps:
                raise OperationError(f"The {variable} formula has a line that the "
                                     "run cannot apply")
            steps.append(("range", float(found["low"]), float(found["high"]),
                          _number(found["value"])))
        elif (found := _AUTO_EQUAL.fullmatch(line)) is not None:
            if found["target"] != variable or found["parent"] != parent or not steps:
                raise OperationError(f"The {variable} formula has a line that the "
                                     "run cannot apply")
            steps.append(("equal", float(found["code"]), _number(found["value"])))
        else:
            raise OperationError(f"The {variable} formula has a line that the run "
                                 "cannot apply")
    if not steps:
        raise OperationError(f"The {variable} formula is empty")
    return steps


def automatic_values(variable: str, parent_values: Sequence[Any],
                     formula: str) -> list[Any]:
    """The values of one automatic variable from the parsed pinned formula.

    Stata's recode maps each original value once and keeps an unlisted
    value. A missing parent stays missing. inrange() of a missing parent is
    false."""
    steps = parse_formula(variable, formula)
    parents = [_number_of(value) for value in parent_values]
    values: list[Any] = [None] * len(parents)
    for step in steps:
        kind = step[0]
        if kind == "copy":
            values = [None if value is None else _plain(value) for value in parents]
        elif kind == "blank":
            values = [None] * len(parents)
        elif kind == "recode":
            rules = step[1]
            values = [value if value is None else rules.get(float(value), value)
                      for value in values]
        elif kind == "range":
            _kind, low, high, result = step
            values = [result if parent is not None and low <= parent <= high
                      else value for value, parent in zip(values, parents)]
        else:
            _kind, code, result = step
            values = [result if parent is not None and parent == code else value
                      for value, parent in zip(values, parents)]
    return values


def automatic_expected(variable: str, parent_values: Sequence[Any]) -> list[Any]:
    """The values of one automatic variable from the hand map of the
    official template, for the checker's mapping check."""
    if variable not in AUTOMATIC_EXPECTED:
        raise OperationError(f"{variable} is not an automatic variable")
    mapping, unlisted = AUTOMATIC_EXPECTED[variable]
    result: list[Any] = []
    for value in parent_values:
        number = _number_of(value)
        if number is None:
            result.append(None)
        elif number.is_integer() and int(number) in mapping:
            result.append(mapping[int(number)])
        else:
            result.append(_plain(number) if unlisted == "keep" else None)
    return result


def automatic_labels(block: str) -> dict[int, str]:
    """The value labels of the `la de` line of one template block."""
    for line in str(block).splitlines():
        found = _LABEL_LINE.fullmatch(line.rstrip())
        if found is None:
            continue
        pairs = {int(item["code"]): item["label"].strip()
                 for item in _LABEL_PAIR.finditer(found["pairs"])}
        if pairs:
            return pairs
    raise OperationError("The template block has no value labels")

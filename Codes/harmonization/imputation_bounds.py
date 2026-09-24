"""Ground declared imputation intervals in printed metadata.

This checks bounds for an already selected source variable. It never chooses
variables or infers intervals from observed values. Unrecognized wording needs
clarified questionnaire evidence before it can certify a sensitivity calculation.
"""
from __future__ import annotations

import math
import re


_NUMBER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_RANGE = re.compile(
    rf"(?<![\w.,])(?P<low>{_NUMBER})\s*(?:[-–—]|\bto\b)\s*"
    rf"(?P<high>{_NUMBER})(?![\w.,])", re.IGNORECASE)
_OPEN_AFTER = re.compile(
    rf"(?<![\w.,])(?P<low>{_NUMBER})\s*"
    rf"(?:\+(?!\d)|(?:years?\s+)?(?:and|or)\s+"
    rf"(?:over|more|above|older)\b)", re.IGNORECASE)
_OPEN_BEFORE = re.compile(
    rf"(?:>=|≥|\bat\s+least\b)\s*(?P<low>{_NUMBER})(?![\w.,])",
    re.IGNORECASE)
_OPEN_LOWER = re.compile(
    rf"(?:"
    rf"(?:^|\b)(?:under|below|less\s+than|younger\s+than|"
    rf"at\s+most|up\s+to|no\s+more\s+than)\s*"
    rf"(?P<word_high>{_NUMBER})(?![\w.,])"
    rf"|(?<![<>=])(?:<=?|≤)\s*(?P<symbol_high>{_NUMBER})(?![\w.,])"
    rf"|(?<![\w.,])(?P<tail_high>{_NUMBER})\s*(?:years?\s+)?"
    rf"(?:and|or)\s+(?:under|below|less|younger)\b"
    rf")", re.IGNORECASE)


def _number(text):
    return float(str(text).replace(",", ""))


def _code(value, source_kind):
    """Return one type-preserving category identity.

    Numeric Stata codes still have one identity across JSON and metadata, so
    ``1``, ``1.0`` and the JSON object key ``"1"`` agree.  A string source is
    different: its category text is the code and must match exactly.  In
    particular, a string ``"1"`` never borrows evidence attached to numeric
    code 1.
    """
    if source_kind == "str":
        if not isinstance(value, str):
            raise ValueError(
                f"imputation bracket code {value!r} is not an exact string code")
        return "str", value
    if source_kind != "num":
        raise ValueError("imputation source_kind must be 'num' or 'str'")
    if isinstance(value, bool):
        raise ValueError("imputation bracket codes must be finite numbers")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"imputation bracket code {value!r} is not numeric") from None
    if not math.isfinite(number):
        raise ValueError(f"imputation bracket code {value!r} is not finite")
    return "num", format(number, ".17g")


def printed_bounds(text):
    """Return one clear printed interval, None, or raise on ambiguity."""
    text = str(text).strip()
    matches = []
    for match in _RANGE.finditer(text):
        matches.append((match.start(), match.end(),
                        (_number(match['low']), _number(match['high']))))
    for pattern in (_OPEN_AFTER, _OPEN_BEFORE):
        for match in pattern.finditer(text):
            # A suffix on a range, such as "20-100 and over", is ambiguous;
            # do not silently choose either the closed or open interpretation.
            matches.append((match.start(), match.end(), (_number(match['low']), None)))
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("more than one interval or conflicting interval wording")
    low, high = matches[0][2]
    if not math.isfinite(low) or (high is not None and
                                (not math.isfinite(high) or high < low)):
        raise ValueError("printed bounds are not finite and ordered")
    return low, high


def open_lower_bound(text):
    """Return the printed one-sided upper bound, or None.

    These categories have no printed lower bound. A variable contract can
    therefore refuse them instead of letting a plain response map disguise
    the missing assumption.
    """
    match = _OPEN_LOWER.search(str(text).strip())
    if match is None:
        return None
    held = (match.group("word_high") or match.group("symbol_high")
            or match.group("tail_high"))
    return float(held)


def verify_brackets(bounds, *, labels: dict, question_options: list,
                    observed_codes=None, source_kind: str = "num") -> None:
    """Require every declared bracket to match clear printed source bounds.

    Either a raw value label or a linked question option can provide the
    evidence. Conflicting printed intervals refuse rather than picking whichever
    agrees with the model. When observed_codes is supplied, every observed code
    whose printed metadata is a clear interval must be declared. This keeps an
    omitted band from disappearing as missing while leaving genuine unknown and
    nonresponse codes, whose labels are not intervals, alone. For a numeric
    source, code identities 1, 1.0 and the JSON key "1" are equivalent. For a
    string source, category codes match exactly and retain their string type.
    """
    if not isinstance(bounds, dict) or not bounds:
        raise ValueError("imputation needs declared bracket bounds")
    printed = {}
    for code, text in (labels or {}).items():
        try:
            key = _code(code, source_kind)
        except ValueError:
            continue  # An unrelated special missing code cannot ground a bracket.
        printed.setdefault(key, []).append(text)
    for option in question_options or []:
        if not isinstance(option, dict) or 'code' not in option:
            continue
        try:
            key = _code(option['code'], source_kind)
        except ValueError:
            continue
        printed.setdefault(key, []).append(option.get('label') or '')

    seen = set()
    declared: list[tuple[object, float, float | None]] = []
    for code, pair in bounds.items():
        key = _code(code, source_kind)
        if key in seen:
            raise ValueError(f"imputation bracket code {code!r} is declared more than once")
        seen.add(key)
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                or isinstance(pair[0], bool) or isinstance(pair[1], bool)
                or not isinstance(pair[0], (int, float))
                or (pair[1] is not None and not isinstance(pair[1], (int, float)))
                or not math.isfinite(pair[0])
                or (pair[1] is not None and (not math.isfinite(pair[1]) or pair[1] < pair[0]))):
            raise ValueError(f"imputation bracket {code!r} needs finite ordered numeric bounds")
        declared.append((code, float(pair[0]),
                         None if pair[1] is None else float(pair[1])))
        evidence = []
        for label in printed.get(key, []):
            try:
                found = printed_bounds(label)
            except ValueError as exc:
                raise ValueError(f"cannot verify bracket code {code!r}: {exc}; "
                                 "clarify the indexed questionnaire evidence") from None
            if found is not None:
                evidence.append(found)
        if not evidence:
            raise ValueError(f"cannot verify bracket code {code!r} from its value label "
                             "or linked question options; clarify the indexed questionnaire evidence")
        if any(found != tuple(pair) for found in evidence):
            raise ValueError(f"declared bounds for bracket code {code!r} disagree with "
                             "printed source bounds; use the value label or clarified questionnaire evidence")

    open_upper = [(code, low) for code, low, high in declared
                  if high is None]
    if len(open_upper) > 1:
        raise ValueError("imputation brackets may contain only one open upper interval")
    if open_upper:
        code, low = open_upper[0]
        closed_highs = [high for _, _, high in declared if high is not None]
        if closed_highs and low < max(closed_highs):
            raise ValueError(f"open upper bracket {code!r} is not the highest interval")

    omitted = []
    ambiguous = []
    observed_values = () if observed_codes is None else observed_codes
    for observed in observed_values:
        key = _code(observed, source_kind)
        if key in seen:
            continue
        is_interval = False
        if source_kind == "str":
            # A text category such as ``25-34`` or ``85+`` is not enough to
            # prove its own bounds, but it is enough to prevent that observed
            # band from disappearing as if it were an ordinary DK token.  If
            # the agent declares it, the earlier evidence check still requires
            # a value label or linked questionnaire option to ground the
            # bounds.
            try:
                is_interval = (printed_bounds(observed) is not None
                               or open_lower_bound(observed) is not None)
            except ValueError:
                ambiguous.append(repr(observed))
                continue
        for label in printed.get(key, []):
            try:
                is_interval = (is_interval
                               or printed_bounds(label) is not None
                               or open_lower_bound(label) is not None)
            except ValueError:
                ambiguous.append(repr(observed))
                break
            if is_interval:
                break
        if is_interval:
            omitted.append(repr(observed))
    if ambiguous:
        raise ValueError("observed source code(s) have ambiguous interval "
                         "metadata that needs clarification: "
                         + ", ".join(sorted(set(ambiguous))))
    if omitted:
        raise ValueError("observed source interval code(s) are missing from "
                         "the declared brackets: " + ", ".join(sorted(set(omitted))))

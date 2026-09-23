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
    rf"(?:\+(?!\d)|(?:and|or)\s+(?:over|more|above)\b)", re.IGNORECASE)
_OPEN_BEFORE = re.compile(
    rf"(?:>=|≥|\bat\s+least\b)\s*(?P<low>{_NUMBER})(?![\w.,])",
    re.IGNORECASE)


def _number(text):
    return float(str(text).replace(",", ""))


def _code(value):
    """Numeric source codes have one identity across JSON and Stata metadata."""
    if isinstance(value, bool):
        raise ValueError("imputation bracket codes must be finite numbers")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"imputation bracket code {value!r} is not numeric") from None
    if not math.isfinite(number):
        raise ValueError(f"imputation bracket code {value!r} is not finite")
    return format(number, ".17g")


def _printed_bounds(text):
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


def verify_brackets(bounds, *, labels: dict, question_options: list) -> None:
    """Require every declared bracket to match clear printed source bounds.

    Either a raw value label or a linked question option can provide the
    evidence. Conflicting printed intervals refuse rather than picking whichever
    agrees with the model. Code identities 1, 1.0 and "1" are equivalent.
    """
    if not isinstance(bounds, dict) or not bounds:
        raise ValueError("imputation needs declared bracket bounds")
    printed = {}
    for code, text in (labels or {}).items():
        try:
            key = _code(code)
        except ValueError:
            continue  # An unrelated special missing code cannot ground a bracket.
        printed.setdefault(key, []).append(text)
    for option in question_options or []:
        if not isinstance(option, dict) or 'code' not in option:
            continue
        try:
            key = _code(option['code'])
        except ValueError:
            continue
        printed.setdefault(key, []).append(option.get('label') or '')

    seen = set()
    for code, pair in bounds.items():
        key = _code(code)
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
        evidence = []
        for label in printed.get(key, []):
            try:
                found = _printed_bounds(label)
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

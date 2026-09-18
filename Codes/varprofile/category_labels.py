"""The rule that says when a category label is not a label.

A string-coded categorical variable used to read as labelled when its
label was only its own value written again: the category with the value
"01" carried the label "01". That count was wrong. It told a person the
categories were described when nothing described them, and it hid a real
gap from the label report.

So a label that repeats its own value is not a label. The comparison
strips the white space at both ends, ignores capitals, and reads both
sides as numbers when both sides are numbers. That last part makes the
value "01" and the label "1" equal, and the value 1 and the label "1.0"
equal too, because a leading zero and a trailing zero carry no meaning.

This module has no dependencies, so both the completeness check and the
Python profiler can use the same rule.
"""
from __future__ import annotations

from typing import Any


def _as_number(text: str) -> float | None:
    """The text as a float, or None when it is not a plain number."""
    try:
        number = float(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def is_value_as_label(value: Any, label: Any) -> bool:
    """True when the label only repeats its own value.

    An empty label is already missing, so it returns False: there is
    nothing to take away.
    """
    text_label = str("" if label is None else label).strip()
    if not text_label:
        return False
    text_value = str("" if value is None else value).strip()
    if text_value.casefold() == text_label.casefold():
        return True
    left = _as_number(text_value)
    right = _as_number(text_label)
    return left is not None and right is not None and left == right


def keep_real_labels(mapping: dict) -> dict:
    """The mapping without the entries whose label repeats its own key."""
    return {key: text for key, text in (mapping or {}).items()
            if not is_value_as_label(key, text)}

"""The one allow-list for persisted category enumerations.

The boundary rule (Angelo, 2026-09-23): the data environment is
sandboxed, so a model prompt or a tool answer may carry raw data rows
and distinct values. Every PERSISTED output stays free of raw values:
the saved cards, the rendered screens, the reports, the logs and the
do-files. The writers make that true by construction. Each persisted
field that could enumerate a column's values passes through
``allow_counts`` here. A scanner never cleans an output after the
fact; the sentinel tests remain only as a backstop.

The rule is the variable agent's enumeration rule: a persisted field
lists a column's distinct values only when the column is a coded
categorical. That means at most MAX_ENUMERATED_VALUES distinct
nonmissing values, and every value an integer code, a digit-like
text, or a key of the column's value-label map. Any other column
persists the withheld form instead: the distinct count and the
reason, exactly as the variable agent's tool answers spell it.

This module reads only the counts mapping, never a data frame. The
keys of a ``by_category`` mapping are the distinct values as code
texts, so the judgment needs nothing else.
"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Iterable

# The enumeration cap, shared with variable_agent.py.
MAX_ENUMERATED_VALUES = 40

# A value text that is a code, not free text.
CODE_TEXT = re.compile(r"[+-]?\d+")


def counts_fault(keys: Iterable[Any], labeled: Iterable[str] = ()) -> str:
    """Empty when the category keys may persist; else the reason.

    ``keys`` are the distinct values as the counts mapping spells
    them. ``labeled`` holds the value-label keys of the column as
    code texts.
    """
    keys = [str(key) for key in keys]
    labeled = {str(key) for key in labeled}
    if len(keys) > MAX_ENUMERATED_VALUES:
        return (f"the column has {len(keys)} distinct values, over "
                f"the cap of {MAX_ENUMERATED_VALUES}")
    for key in keys:
        if key in labeled or CODE_TEXT.fullmatch(key.strip()):
            continue
        return "the values are not integer codes or labeled codes"
    return ""


def allow_counts(found: Any, labeled: Iterable[str] = ()) -> Any:
    """One counts object as a writer may persist it.

    A dict with ``by_category`` keeps its enumeration only when
    ``counts_fault`` allows it. Otherwise the copy drops
    ``by_category`` and ``labels`` and carries ``categories_withheld``
    with the distinct count and the reason. Any other value passes
    through unchanged.
    """
    if not isinstance(found, dict) or "by_category" not in found:
        return deepcopy(found)
    labeled = set(str(key) for key in labeled)
    labeled.update(str(key) for key in (found.get("labels") or {}))
    by_category = found.get("by_category") or {}
    why = counts_fault(by_category.keys(), labeled)
    if not why:
        return deepcopy(found)
    held = {key: deepcopy(value) for key, value in found.items()
            if key not in ("by_category", "labels")}
    held["categories_withheld"] = {
        "distinct_values": len(by_category), "reason": why}
    return held


def clean_numbers(numbers: Any, labeled: Iterable[str] = ()) -> Any:
    """A card's ``numbers`` member as a writer may persist it.

    ``numbers.engine`` and ``numbers.source_counts`` pass through
    ``allow_counts``. The other members copy unchanged.
    """
    if not isinstance(numbers, dict):
        return deepcopy(numbers)
    held = deepcopy(numbers)
    if "engine" in held:
        held["engine"] = allow_counts(held.get("engine"), labeled)
    if held.get("source_counts") is not None:
        held["source_counts"] = allow_counts(held.get("source_counts"))
    return held
